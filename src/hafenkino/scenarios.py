# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercises. Every harbour is sized to the boat that is going to use it."""
import math
from dataclasses import dataclass, field

from .boats import outline
from .i18n import _
from .sim import Conditions


@dataclass
class Obstacle:
    kind: str                  # quay | pontoon | boat | pile | buoy
    points: tuple = ()
    cx: float = 0.0
    cy: float = 0.0
    radius: float = 0.0
    pose: tuple = ()           # boats only: x, y, heading, length, beam, style

    def __post_init__(self):
        if self.points:
            xs, ys = [p[0] for p in self.points], [p[1] for p in self.points]
            self.cx, self.cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            self.radius = max(math.hypot(x - self.cx, y - self.cy) for x, y in self.points)


@dataclass
class Goal:
    zone: tuple                # x0, y0, x1, y1: the whole hull has to be inside
    heading: float = None
    either_way: bool = False
    tolerance: float = 12.0
    max_speed: float = 0.12
    hold: float = 2.0
    lines_off: bool = False
    wide: bool = False         # an area to reach rather than a berth
    in_passing: bool = False   # done as soon as the heading is right, still moving or not


@dataclass
class Scenario:
    start: tuple               # x, y, heading
    obstacles: list
    bollards: list = field(default_factory=list)
    goal: Goal = None
    lines: list = field(default_factory=list)      # (cleat index, bollard index)
    start_speed: float = 0.0


def rect(kind, x0, y0, x1, y1):
    return Obstacle(kind, ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))


def moored(x, y, heading, length=10.0, beam=3.3, style="sail"):
    a = math.radians(heading)
    s, c = math.sin(a), math.cos(a)
    pts = tuple((x + px * s + py * c, y + px * c - py * s)
                for px, py in outline(length, beam, style))
    return Obstacle("boat", pts, pose=(x, y, heading, length, beam, style))


def pile(x, y):
    return Obstacle("pile", cx=x, cy=y, radius=0.22)


def free(b):
    L = b.length
    obs = [rect("quay", -60, 32, 60, 40), rect("pontoon", 20, 2, 22.4, 32)]
    obs += [Obstacle("buoy", cx=x, cy=y, radius=0.4)
            for x, y in ((-24, 0), (-24 + 2.2 * L, 0), (-24, 2.2 * L), (-24 + 2.2 * L, 2.2 * L))]
    bol = [(x, 32.5) for x in range(-50, 51, 6)] + [(20.3, y) for y in range(4, 32, 5)]
    return Scenario((-24 + 1.1 * L, -1.4 * L, 0), obs, bol)


def alongside(b):
    L, B = b.length, b.beam
    g = 0.8 * L
    obs = [rect("quay", -48, 0, 48, 8)]
    for x in (-g - 5.2, -g - 16.2, g + 5.2, g + 16.2):
        obs.append(moored(x, -1.95, 90))
    bol = [(-g + 0.8 + i * (2 * g - 1.6) / 4, 0.5) for i in range(5)]
    return Scenario((-1.9 * L, -1.7 * L, 90), obs, bol,
                    Goal((-g + 0.1, -B - 1.1, g - 0.1, 0.2), 90, True, 8), start_speed=0.6)


def _box_rows(b, piles):
    L, B = b.length, b.beam
    w = B * 1.22 + 0.5
    depth = L * 1.1 + 0.8
    lane = 2.1 * L
    return L, B, w, depth, lane


def box(b):
    L, B, w, depth, lane = _box_rows(b, True)
    n = 3
    ys = -depth
    yo = ys - lane
    span = (n + 0.5) * w
    obs = [rect("pontoon", -span - 6, 0, span + 6, 2.4),
           rect("pontoon", -span - 6, yo - depth - 2.4, span + 6, yo - depth)]
    bol = []
    for i in range(-n, n + 2):
        x = (i - 0.5) * w
        obs += [pile(x, ys), pile(x, yo)]
    for i in range(-n, n + 1):
        k = 0.9 + 0.07 * ((i * 7) % 3 - 1)
        if i:
            obs.append(moored(i * w, -0.5 - L * k / 2, 0 if i % 2 else 180, L * k, B * 0.95, b.style))
        obs.append(moored(i * w, yo - depth + 0.5 + L * k / 2, 180 if i % 3 else 0,
                          L * k, B * 0.95, b.style))
    bol += [(-w / 2 + 0.5, 0.4), (w / 2 - 0.5, 0.4), (-w / 2, ys), (w / 2, ys)]
    return Scenario((-span + 0.2 * L, ys - lane / 2, 90), obs, bol,
                    Goal((-w / 2 - 0.05, ys - 0.4, w / 2 + 0.05, 0.1), 0, True, 8), start_speed=0.6)


def finger(b):
    L, B = b.length, b.beam
    bay = 2 * B + 1.8                 # two boats share the bay between fingers
    pitch = bay + 0.9
    flen = 0.8 * L
    obs = [rect("pontoon", -2.2 * pitch, 0, 2.2 * pitch, 2.4)]
    for i in range(-1, 3):
        x = (i - 0.5) * pitch
        obs.append(rect("pontoon", x - 0.45, -flen, x + 0.45, 0))
    left, right = -pitch / 2 + 0.45, pitch / 2 - 0.45
    for i in (-1, 0, 1):
        obs.append(moored(i * pitch + right - B / 2 - 0.15, -0.6 - L * 0.475, 0,
                          L * 0.95, B * 0.95, b.style))
        if i:
            obs.append(moored(i * pitch + left + B / 2 + 0.15, -0.6 - L * 0.475, 180,
                              L * 0.95, B * 0.95, b.style))
    ys = -flen - 2.3 * L
    obs.append(rect("quay", -2.2 * pitch, ys - 5, 2.2 * pitch, ys))
    bol = [(left - 0.3, -flen + 0.6), (left - 0.3, -flen / 2), (left - 0.3, -0.8), (left + B, 0.4)]
    return Scenario((-1.55 * pitch, -flen - 1.15 * L, 90), obs, bol,
                    Goal((left - 0.1, -L - 1.4, left + B + 0.95, 0.1), 0, True, 8), start_speed=0.6)


def med(b):
    L, B = b.length, b.beam
    w = B + 0.9
    half = B / 2 + 0.9
    obs = [rect("quay", -40, 0, 40, 8)]
    for i in range(3):
        for s in (-1, 1):
            obs.append(moored(s * (half + B / 2 + i * w), -0.7 - L / 2, 180, L, B, b.style))
    bol = [(-B / 2 + 0.2, 0.5), (B / 2 - 0.2, 0.5)]
    return Scenario((-1.5 * L, -2.5 * L, 90), obs, bol,
                    Goal((-half - 0.05, -L - 1.7, half + 0.05, 0.1), 180, False, 8), start_speed=0.6)


def turn(b):
    L = b.length
    w = 1.75 * L
    obs = [rect("quay", -46, w / 2 + 3.6, 46, w / 2 + 11), rect("quay", -46, -w / 2 - 8, 46, -w / 2)]
    for x in range(-39, 40, 11):
        obs.append(moored(x, w / 2 + 1.8, 90 if x % 2 else 270))
    return Scenario((-1.2 * L, -0.15 * L, 90), obs, [(x, -w / 2 - 0.5) for x in range(-42, 43, 7)],
                    # Slightly larger than the water, so that touching the quay does not block it.
                    Goal((-46, -w / 2 - 0.5, 46, w / 2 + 0.5), 270, False, 10, hold=0.3,
                         wide=True, in_passing=True),
                    start_speed=0.6)


def spring(b):
    L, B = b.length, b.beam
    g = 0.64 * L
    obs = [rect("quay", -48, 0, 48, 8)]
    for x in (-g - 5.2, -g - 16.2, g + 5.2, g + 16.2):
        obs.append(moored(x, -1.95, 90))
    bol = [(-0.42 * L, 0.5), (-0.05 * L, 0.5), (0.42 * L, 0.5)]
    # Heading east, quay to port: even cleat indices are port. Bow line, spring, stern line.
    return Scenario((0, -B / 2 - 0.05, 90), obs, bol,
                    Goal((-2.6 * L, -4.6 * L, 2.6 * L, -1.3 * L), None, False, 0, 3.0, 1.0, True, True),
                    lines=[(0, 2), (0, 1), (4, 0)])


@dataclass
class Exercise:
    id: str
    name: str
    summary: str
    goal: str
    build: object
    conditions: Conditions
    tips: object               # (boat, hand) -> list of strings


def _sides(hand):
    """Which side the stern walks to astern, and the tighter turning direction."""
    return (_("port"), _("starboard")) if hand > 0 else (_("starboard"), _("port"))


def _tips_free(b, hand):
    stern, tight = _sides(hand)
    if b.twin:
        return [_("Leave the rudder amidships. Put one engine ahead and the other astern: the boat turns on the spot."),
                _("Astern thrust is weaker than ahead, so give the astern engine a little more to stay in place."),
                _("Try the same turn with outward- and inward-turning propellers and compare the turn rate.")]
    out = [_("From standstill, go astern with the rudder amidships. The stern walks to {side} before the rudder bites.").format(side=stern),
           _("Now change the direction of rotation and do it again.")]
    if b.wash:
        out.append(_("With the boat stopped, turn the wheel hard over and give a short burst ahead. The wash on the rudder kicks the stern round."))
    else:
        out.append(_("A burst ahead does not kick the stern here: the wash passes between the rudders. This boat has to be moving before it steers."))
    out.append(_("Going astern, wait for about 2 knots, then the rudder takes over. Half wheel does most of the work and slows the boat less than hard over. In neutral there is no prop walk at all."))
    return out


def _tips_alongside(b, hand):
    out = [_("Approach at 20 to 30 degrees to the quay, slowly. You need just enough speed to steer."),
           _("About half a boat length off, turn parallel, then stop with a touch astern.")]
    if b.twin:
        out.append(_("Going astern on the engine away from the quay pulls the stern in and takes off speed."))
    elif hand > 0:
        out.append(_("Quay to port with a right-handed propeller is your good side: going astern pulls the stern in."))
    else:
        out.append(_("Quay to port with a left-handed propeller is the awkward side: going astern pushes the stern off. Come in a little flatter."))
    out.append(_("Tap a highlighted bollard to put a line ashore."))
    return out


def _tips_box(b, hand):
    stern, tight = _sides(hand)
    out = [_("Pass close enough to judge the wind, and start the turn when your pivot point, near the mast, is level with the box."),
           _("With wind across the box, aim for the windward pile and get a line on it first.")]
    if b.twin:
        out.append(_("Turn with the engines, not the rudder: outer engine ahead, inner engine astern."))
    else:
        out.append(_("Going in astern works too. The stern will walk to {side}, so line up with that in mind.").format(side=stern))
    return out


def _tips_finger(b, hand):
    return [_("The finger is on your port side going in bow first. Your neighbour is to starboard."),
            _("Turn wide so the boat is straight before the bow passes the end of the finger."),
            _("The midships line is the one that matters: with it on, the boat stays put.")]


def _tips_med(b, hand):
    stern, tight = _sides(hand)
    if b.twin:
        out = [_("Stop in front of the gap, turn on the spot until the stern points at the quay, then back in."),
               _("Correct with the engines. The stern moves towards the side whose engine pulls less.")]
    else:
        out = [_("Start backing well away from the gap. The boat steers astern only once it has some speed."),
               _("The stern first walks to {side}. Start with the stern pointing slightly the other way.").format(side=stern),
               _("Once it steers, shift to neutral now and then: the walk stops and the rudder keeps working.")]
    out.append(_("There is no bow anchor in this exercise. Hold the boat in place with the engine and stern lines."))
    return out


def _tips_turn(b, hand):
    stern, tight = _sides(hand)
    if b.twin:
        return [_("Stop, rudder amidships, one engine ahead and one astern."),
                _("Watch the drift: correct by moving both levers a little the same way.")]
    out = [_("Turn to {side}. Going astern then pulls the stern to {stern}, which helps the turn.").format(side=tight, stern=stern)]
    if b.wash:
        out.append(_("Keep the wheel hard to {side} throughout. Alternate short bursts ahead with short bursts astern.").format(side=tight))
    else:
        out.append(_("Without wash on the rudders, bursts ahead do little at standstill. Use the bow thruster, or carry some speed into the turn."))
    return out


def _tips_spring(b, hand):
    out = [_("The wind pins you to the quay. Tap the bollards of the bow and stern lines to let them go, but keep the spring that leads from the bow to the middle bollard."),
           _("Turn the wheel to port, towards the quay, and go gently ahead. The boat pushes into the spring and the stern swings out."),
           _("At 40 degrees or more, straighten up, go astern with some power and let go of the spring.")]
    if b.twin:
        out[1] = _("Go gently ahead on the starboard engine, the one away from the quay. The boat pushes into the spring and the stern swings out.")
    return out


EXERCISES = [
    Exercise("free", _("Open Water"), _("Get to know the boat, no target"),
             _("Try the controls. There is no target here."), free, Conditions(), _tips_free),
    Exercise("alongside", _("Alongside"), _("Berth between two boats on a quay"),
             _("Stop alongside inside the marked berth."), alongside, Conditions(6, 200, 0.3), _tips_alongside),
    Exercise("box", _("Box Berth"), _("Between piles, bow or stern first"),
             _("Get into the marked box, bow or stern first."), box, Conditions(7, 270, 0.3), _tips_box),
    Exercise("finger", _("Finger Pontoon"), _("Share a bay with a neighbour"),
             _("Berth alongside the finger pontoon."), finger, Conditions(7, 290, 0.3), _tips_finger),
    Exercise("med", _("Stern-to Mooring"), _("Back into a gap at the town quay"),
             _("Back into the gap, stern to the quay."), med, Conditions(6, 60, 0.3), _tips_med),
    Exercise("turn", _("Tight Turn"), _("Turn round in a narrow channel"),
             _("Turn the boat round until it points west."), turn, Conditions(4, 0, 0.2), _tips_turn),
    Exercise("spring", _("Leave on a Spring"), _("Get off the quay against an onshore wind"),
             _("Leave the quay and reach the marked water. Let go of all lines."), spring,
             Conditions(14, 180, 0.3), _tips_spring),
]
EX_BY_ID = {e.id: e for e in EXERCISES}
