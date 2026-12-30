# SPDX-License-Identifier: GPL-3.0-or-later
"""Checks that the boats behave the way seamanship books say they do.

Run with: python3 -m unittest discover tests
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from hafenkino.boats import BOATS, BY_ID, rotations            # noqa: E402
from hafenkino.scenarios import EXERCISES, Scenario            # noqa: E402
from hafenkino.sim import KN, Conditions, Engine, Simulation           # noqa: E402
from hafenkino.sound import STEPS, Diesel                      # noqa: E402


def sim(boat="fin", spin=None, cond=None, **kw):
    b = BY_ID[boat]
    return Simulation(b, Scenario((0, 0, 0), []), cond or Conditions(),
                      spin or rotations(b)[0][2], seed=1, **kw)


def run(s, seconds, levers=None, wheel=None):
    if levers is not None:
        for e, l in zip(s.engines, levers):
            e.lever = l
    if wheel is not None:
        s.wheel = wheel
    turned = 0.0
    for _ in range(int(seconds * 60)):
        s.step()
        turned += math.degrees(s.r) / 60
    return turned


class Physics(unittest.TestCase):
    def test_speeds(self):
        for b in BOATS:
            s = sim(b.id)
            run(s, 90, [0.07] * 2)
            idle = s.u / KN
            run(s, 90, [1] * 2)
            top = s.u / KN
            print(f"{b.id:11} idle {idle:.1f} kn, full {top:.1f} kn")
            self.assertTrue(1.3 < idle < 3.6, idle)
            self.assertTrue(5.5 < top < 9.5, top)

    def test_prop_walk_follows_rotation(self):
        for b in ("fin", "long", "twinrudder"):
            right = run(sim(b, (1,)), 6, [-0.5])
            left = run(sim(b, (-1,)), 6, [-0.5])
            print(f"{b:11} astern 6 s: right-handed {right:+.1f} deg, left-handed {left:+.1f} deg")
            self.assertGreater(right, 0)        # stern to port = bow to starboard
            self.assertAlmostEqual(right, -left, places=6)
        self.assertGreater(run(sim("long"), 6, [-0.5]), 3 * run(sim("twinrudder"), 6, [-0.5]))

    def test_wash_kicks_stern_only_with_rudder_in_it(self):
        fin = run(sim("fin"), 3, [0.6], 1)
        twin = run(sim("twinrudder"), 3, [0.6], 1)
        print(f"kick ahead, wheel to starboard, 3 s: fin {fin:.1f} deg, twin rudder {twin:.1f} deg")
        self.assertGreater(fin, 3 * abs(twin))

    def test_rudder_reverses_astern(self):
        s = sim("fin", (-1,))
        run(s, 15, [-0.6], 0)
        s.r = 0
        self.assertLess(run(s, 10, None, 1), -10)   # stern goes to starboard

    def test_rudder_beats_prop_walk_astern(self):
        def takeover(boat):
            """Speed in knots at which the stern starts to follow the wheel, and seconds."""
            s = sim(boat, (1,))
            s.wheel, s.engines[0].lever = 1, -0.5
            run(s, 3)
            self.assertGreater(s.r, 0)           # first the prop walk wins
            while s.r > 0 and s.time < 60:
                s.step()
            return -s.u / KN, s.time
        for b, limit in (("fin", 1.5), ("long", 1.8)):
            kn, sec = takeover(b)
            print(f"{b:11} astern against the prop walk: rudder takes over at {kn:.1f} kn, {sec:.0f} s")
            self.assertTrue(1.0 < kn < limit, kn)
        self.assertGreater(takeover("long")[1], takeover("fin")[1])

    def test_steers_astern_soon_after_starting(self):
        """From rest, half astern, wheel against the prop walk: turned after 20 s."""
        for b, least in (("fin", 30), ("twinrudder", 25), ("motor", 30), ("cat", 18)):
            s = sim(b, None if BY_ID[b].twin else (1,))
            turned = -run(s, 20, [-0.5] * 2, 1)
            print(f"{b:11} astern from rest, 20 s: turned {turned:.0f} deg")
            self.assertGreater(turned, least)

    def test_turning_circle(self):
        for b in BOATS:
            s = sim(b.id)
            run(s, 40, [0.25] * 2)
            run(s, 25, None, 1)
            d = 2 * math.hypot(s.u, s.v) / s.r / b.length
            print(f"{b.id:11} turning circle {d:.1f} boat lengths")
            self.assertTrue(1.0 < d < 6.5, d)

    def test_tight_turn_has_a_good_side(self):
        def seconds(boat, hand, side):
            s = sim(boat, (hand,))
            s.wheel, ahead, turned = side, True, 0.0
            while turned * side < 150 and s.time < 200:
                ahead = s.u < 0.45 if ahead else s.u < -0.2
                s.engines[0].lever = 0.5 if ahead else -0.5
                s.step()
                turned += math.degrees(s.r) / 60
            return s.time
        for b in ("fin", "long", "twinrudder"):
            good, bad = seconds(b, 1, 1), seconds(b, 1, -1)
            print(f"{b:11} right-handed, 150 deg: to starboard {good:.0f} s, to port {bad:.0f} s")
            self.assertLess(good, bad)
            self.assertAlmostEqual(good, seconds(b, -1, -1), places=6)

    def test_twins_turn_on_the_spot(self):
        for b in ("cat", "motor"):
            s = sim(b)
            a = run(s, 30, [0.35, -0.5])
            print(f"{b:11} engines opposed, 30 s: {a:.0f} deg, moved {math.hypot(s.x, s.y):.1f} m")
            self.assertGreater(a, 70)
            self.assertLess(math.hypot(s.x, s.y), 8)
        # Outward-turning props help the pivot, inward-turning ones work against it.
        out, inn = (run(sim("motor", sp), 15, [0.35, -0.5]) for sp in ((-1, 1), (1, -1)))
        self.assertGreater(out, inn)

    def test_bow_thruster(self):
        s = sim("fin", bow=True)
        s.bow.command = 1
        self.assertGreater(run(s, 8), 8)
        run(s, 200)
        self.assertTrue(s.bow.heat > 0.5)
        fast = sim("fin", bow=True)
        run(fast, 60, [0.7])
        fast.bow.command = 1
        self.assertLess(run(fast, 8), 8)

    def test_wind(self):
        for b in BOATS:
            s = sim(b.id, cond=Conditions(15, 270))
            turned = run(s, 60)
            gx, gy = s.ground_velocity()
            print(f"{b.id:11} 15 kn abeam: drifts {math.hypot(gx, gy) / KN:.1f} kn, bow falls off {turned:.0f} deg")
            self.assertTrue(0.3 < math.hypot(gx, gy) / KN < 2)
            self.assertGreater(turned, 3)

    def test_current_only_drifts(self):
        s = sim(cond=Conditions(current=1, current_to=90))
        run(s, 60)
        self.assertAlmostEqual(s.x, KN * 60, delta=4)

    def test_every_harbour_starts_clear_and_stays_finite(self):
        import random
        rng = random.Random(4)
        for ex in EXERCISES:
            for b in BOATS:
                sc = ex.build(b)
                s = Simulation(b, sc, ex.conditions, rotations(b)[0][2], True, True, seed=3)
                run(s, 2)
                self.assertEqual(s.bumps, 0, (ex.id, b.id))
                if ex.id != "spring":       # starts lying on its fenders
                    self.assertEqual(s.touches, 0, (ex.id, b.id))
                for _ in range(12):
                    s.bow.command = rng.choice((-1, 0, 1))
                    run(s, 5, [rng.uniform(-1, 1) for _ in s.engines], rng.uniform(-1, 1))
                    self.assertTrue(math.hypot(s.x, s.y) < 900 and abs(s.r) < 2 and abs(s.v) < 5,
                                    (ex.id, b.id, s.u, s.v, s.r))

    def test_every_berth_can_be_completed(self):
        for ex in EXERCISES:
            for b in BOATS:
                sc = ex.build(b)
                if not sc.goal:
                    continue
                L, B = b.length, b.beam
                poses = {
                    "alongside": [(0, -B / 2 - 0.1, 90), (0, -B / 2 - 0.4, 270)],
                    "box": [(0, -L / 2 - 0.4, 0), (0, -L / 2 - 0.4, 180)],
                    "finger": [(sc.goal.zone[0] + 0.3 + B / 2, -L / 2 - 0.5, 0)],
                    "med": [(0, -L / 2 - 0.7, 180)],
                    "turn": [(0, 0, 270)],
                    "spring": [(0, -3 * L, 45)],
                }[ex.id]
                for pose in poses:
                    s = Simulation(b, sc, Conditions(), rotations(b)[0][2])
                    s.x, s.y, s.psi = pose[0], pose[1], math.radians(pose[2])
                    s.u = 0
                    s.lines = []
                    run(s, 4)
                    self.assertTrue(s.done, (ex.id, b.id, pose))
                    self.assertEqual(s.touches, 0, (ex.id, b.id, pose))

    def test_tight_turn_can_be_finished_in_a_current(self):
        ex = next(e for e in EXERCISES if e.id == "turn")
        s = Simulation(BY_ID["fin"], ex.build(BY_ID["fin"]), Conditions(current=2, current_to=90), (1,))
        s.x, s.y, s.psi, s.u, s.v = -10, 0, math.radians(270), 0, 0
        run(s, 3)
        self.assertTrue(s.done)

    def test_tight_turn_ends_when_the_boat_points_west(self):
        ex = next(e for e in EXERCISES if e.id == "turn")
        for b in BOATS:
            for way in (1, -1):
                s = Simulation(b, ex.build(b), Conditions(current=1), rotations(b)[0][2])
                s.x, s.y = 0, 0
                s.psi, s.r = math.radians(270 - 60 * way), 0.15 * way     # still turning briskly
                while not s.done and s.time < 30:
                    s.r = 0.15 * way
                    s.step()
                self.assertTrue(s.done, (b.id, way))
                self.assertLess(abs(math.degrees(s.psi) - 270), 10.5)

    def test_quay_stops_the_boat(self):
        ex = next(e for e in EXERCISES if e.id == "alongside")
        for b in BOATS:
            s = Simulation(b, ex.build(b), Conditions(), rotations(b)[0][2])
            s.x, s.y, s.psi, s.u = 0, -b.length, 0, 1.5
            run(s, 15)
            self.assertLess(s.to_world(b.length / 2, 0)[1], 0.6)
            self.assertEqual(s.events[0][0], "bump")

    def test_spring_swings_the_stern_out(self):
        ex = next(e for e in EXERCISES if e.id == "spring")
        for b in BOATS:
            s = Simulation(b, ex.build(b), Conditions(14, 180), rotations(b)[0][2], seed=2)
            sc = s.scenario
            run(s, 3)
            s.release(sc.bollards[2])
            s.release(sc.bollards[0])
            self.assertEqual(len(s.lines), 1)
            turned = run(s, 45, [0, 0.4] if b.twin else [0.4], -1)
            print(f"{b.id:11} steaming into the spring: stern out {-turned:.0f} deg")
            self.assertLess(turned, -15)



class Sound(unittest.TestCase):
    def test_engine_gets_faster_and_louder(self):
        for b in BOATS:
            d = Diesel(b.cylinders, *b.revs)
            last = (10 ** 9, 0.0)
            for step in range(STEPS + 1):
                data = d.cycle(step)
                bass = heard = 0.0
                for v in list(data) * 2:     # what a phone speaker can play: no deep bass
                    bass += Diesel.BASS * (v - bass)
                    heard += (v - bass) ** 2
                loud = math.sqrt(heard / len(data))
                self.assertLessEqual(len(data), last[0], (b.id, step))
                self.assertGreater(loud, last[1], (b.id, step))
                self.assertLess(max(map(abs, data)), 32767, (b.id, step))
                last = len(data), loud

    def test_steps_cover_the_lever(self):
        self.assertEqual(Diesel.step(0.0, 0), 0)
        self.assertEqual(Diesel.step(Engine.IDLE, 1), 1)
        self.assertEqual(Diesel.step(-1.0, -1), STEPS)


if __name__ == "__main__":
    unittest.main()
