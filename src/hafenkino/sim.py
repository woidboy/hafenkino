# SPDX-License-Identifier: GPL-3.0-or-later
"""Low-speed manoeuvring model. No GTK in here, so it can be tested on its own.

World axes: x east, y north. Heading is clockwise from north.
Speeds u (ahead), v (to starboard) are relative to the water; the current is
added when the position is advanced. r is the turn rate, clockwise positive.
"""
import math
import random
from dataclasses import dataclass

from .boats import cleats, outline

RHO, RHO_AIR = 1025.0, 1.225
KN = 0.514444
RUDDER_MAX = math.radians(35)
DT = 1 / 60
WALK_FADE = 0.45            # m/s of sternway that halves the prop walk


@dataclass
class Conditions:
    wind: float = 0.0          # knots
    wind_from: float = 0.0     # degrees
    gusts: float = 0.0         # 0..1
    current: float = 0.0       # knots
    current_to: float = 90.0   # degrees


@dataclass
class Line:
    cleat: int
    bollard: tuple
    length: float
    tension: float = 0.0


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def foil(area, vc, vn, reverse=1.0):
    """Force normal to a foil moving at vc along its chord and vn across it."""
    sq = vc * vc + vn * vn
    if sq < 1e-8:
        return 0.0
    s = abs(vn) / math.sqrt(sq)
    if vc >= 0:
        stall, slope = 0.42, 3.4
    else:
        stall, slope = 0.30, 3.4 * reverse
    # Attached flow up to the stall, then blend to a flat plate.
    attached = slope * min(s, stall)
    # A rudder in reversed flow is stalled nearly all the time, yet keeps pushing like a
    # tilted plate, which peaks earlier than its angle suggests.
    plate = 1.15 * s if vc >= 0 else 1.15 * s * (2 - s)
    t = clamp((s - stall) / 0.35, 0, 1)
    cn = attached * (1 - t) + plate * t
    return -math.copysign(0.5 * RHO * area * cn * sq, vn)


class Engine:
    """Lever -> gearbox -> shaft speed. n runs from -1 to 1."""
    # Tick-over as a share of the revs reached at full lever. A propeller holds the engine
    # back when the boat is slow, so this is more than the rev counter alone suggests.
    IDLE = 0.35

    def __init__(self):
        self.lever = 0.0
        self.n = 0.0
        self.gear = 0
        self._shift = 0.0

    def step(self, dt):
        want = 0 if abs(self.lever) < 0.06 else (1 if self.lever > 0 else -1)
        if want != self.gear:
            self._shift += dt
            # Neutral is instant; engaging takes a moment and waits for low revs.
            if want == 0 or (self._shift > 0.5 and abs(self.n) < 0.12):
                self.gear, self._shift = want, 0.0
        else:
            self._shift = 0.0
        if self.gear == want and want:
            goal = want * (self.IDLE + (1 - self.IDLE) * (abs(self.lever) - 0.06) / 0.94)
        else:
            goal = 0.0
        self.n += (goal - self.n) * min(1, dt / (0.6 if goal else 0.3))


class Thruster:
    """Electric tunnel thruster with a thermal cut-out."""
    RUN, COOL = 150.0, 60.0

    def __init__(self):
        self.command = 0
        self.power = 0.0
        self.heat = 0.0
        self.tripped = False

    def step(self, dt):
        on = 0 if self.tripped else self.command
        self.power += (on - self.power) * min(1, dt / 0.25)
        self.heat = clamp(self.heat + (dt / self.RUN if on else -dt / (4 * self.RUN)), 0, 1)
        if self.heat >= 1:
            self.tripped = True
        elif self.tripped and self.heat < 1 - self.COOL / (4 * self.RUN):
            self.tripped = False


class Simulation:
    def __init__(self, boat, scenario, conditions, spin=(1,), bow=False, stern=False, seed=None):
        self.boat, self.scenario, self.cond = boat, scenario, conditions
        self.spin = spin
        self.hull = outline(boat.length, boat.beam, boat.style)
        self.cleats = cleats(boat)
        self.radius = math.hypot(boat.length, boat.beam) / 2
        self.bow = Thruster() if bow else None
        self.stern = Thruster() if stern else None
        self.rng = random.Random(seed)

        m, L = boat.mass, boat.length
        self.mu = m * 1.06
        self.mv = m * (1.55 if boat.keels[0][1] > 0.8 else 1.4)
        k = (0.30 if boat.style == "cat" else 0.25) * L
        self.iz = m * k * k * 1.25
        # Strips for cross-flow drag of the hull body.
        n = 9
        self.strips = []
        for i in range(n):
            f = (i + 0.5) / n * 2 - 1
            area = boat.canoe_draft * (1 - f ** 2) * 1.2 * L / n * (1 + 0.7 * (boat.hulls - 1))
            self.strips.append((f * L / 2, 0.5 * RHO * 0.9 * area))
        self.reset()

    def reset(self):
        s = self.scenario
        self.x, self.y, self.psi = s.start[0], s.start[1], math.radians(s.start[2])
        self.u = self.v = self.r = 0.0
        self.engines = [Engine() for _ in self.boat.props]
        self.wheel = 0.0
        self.rudder = 0.0
        for t in (self.bow, self.stern):
            if t:
                t.__init__()
        self.lines = []
        for cleat, bollard in s.lines:
            self._rig(cleat, s.bollards[bollard])
        self.time = 0.0
        self.hold = 0.0
        self.done = False
        self.touches = self.bumps = 0
        self.worst = 0.0
        self._touching = -9.0
        self.events = []
        self.forces = []
        self._gust = self._gust_dir = 0.0
        if s.start_speed:
            # Start with way on relative to the ground, not the water.
            cx, cy = self.current()
            f, st = self.axes()
            self.u = s.start_speed - (cx * f[0] + cy * f[1])
            self.v = -(cx * st[0] + cy * st[1])

    # --- Geometry -----------------------------------------------------------
    def axes(self):
        s, c = math.sin(self.psi), math.cos(self.psi)
        return (s, c), (c, -s)

    def to_world(self, bx, by):
        s, c = math.sin(self.psi), math.cos(self.psi)
        return self.x + bx * s + by * c, self.y + bx * c - by * s

    def to_body(self, wx, wy):
        s, c = math.sin(self.psi), math.cos(self.psi)
        dx, dy = wx - self.x, wy - self.y
        return dx * s + dy * c, dx * c - dy * s

    def current(self):
        a, k = math.radians(self.cond.current_to), self.cond.current * KN
        return k * math.sin(a), k * math.cos(a)

    def ground_velocity(self):
        (fx, fy), (sx, sy) = self.axes()
        cx, cy = self.current()
        return self.u * fx + self.v * sx + cx, self.u * fy + self.v * sy + cy

    def wind_now(self):
        """(knots, degrees it blows from), gusts included."""
        return (max(0.0, self.cond.wind * (1 + self._gust)),
                self.cond.wind_from + math.degrees(self._gust_dir))

    # --- Mooring lines ------------------------------------------------------
    def reachable(self, bollard):
        bx, by = self.to_body(*bollard)
        return polygon_distance(self.hull, bx, by)[0] < 3.0

    def _rig(self, cleat, bollard):
        _n, cx, cy = self.cleats[cleat]
        wx, wy = self.to_world(cx, cy)
        self.lines.append(Line(cleat, bollard, math.hypot(bollard[0] - wx, bollard[1] - wy) + 0.05))

    def attach(self, bollard, cleat=None):
        """Lead a line ashore. Without a cleat, the nearest one is used."""
        if not self.reachable(bollard):
            return False

        def dist(i):
            wx, wy = self.to_world(*self.cleats[i][1:])
            return math.hypot(bollard[0] - wx, bollard[1] - wy)
        if cleat is None:
            cleat = min(range(len(self.cleats)), key=dist)
        if dist(cleat) > 1.3 * self.boat.length:
            return False
        self.lines = [l for l in self.lines if not (l.cleat == cleat and l.bollard == bollard)]
        self._rig(cleat, bollard)
        return True

    def release(self, bollard):
        before = len(self.lines)
        self.lines = [l for l in self.lines if l.bollard != bollard]
        return len(self.lines) < before

    # --- Dynamics -----------------------------------------------------------
    def step(self, dt=DT):
        b = self.boat
        self.time += dt
        for e in self.engines:
            e.step(dt)
        for t in (self.bow, self.stern):
            if t:
                was = t.tripped
                t.step(dt)
                if t.tripped and not was:
                    self.events.append(("tripped", 0))
        goal = self.wheel * RUDDER_MAX
        self.rudder += clamp(goal - self.rudder, -0.6 * dt, 0.6 * dt)

        u, v, r = self.u, self.v, self.r
        X = Y = N = 0.0
        forces = []

        # Hull resistance, rising steeply towards hull speed.
        X -= b.drag * u * abs(u) * (1 + (u / b.hull_speed) ** 6 if u > 0 else 1.35) + 6 * u
        for sx, k in self.strips:
            w = v + r * sx
            f = -k * w * abs(w) - 0.04 * k * w
            Y += f
            N += f * sx
        for kx, area in b.keels:
            f = foil(area, u, v + r * kx, 0.8)
            Y += f
            N += f * kx
        N -= 0.4 * (self.mv - self.mu) * u * v          # Munk moment, partly cancelled by the keel
        if b.hulls == 2:
            N -= b.drag * b.props[1][1] ** 2 * r * (abs(u) + 0.3)

        # Propellers: thrust, prop walk and the slipstream for the rudder behind.
        wash = []
        for (px, py), e, spin in zip(b.props, self.engines, self.spin):
            n = e.n
            adv = u - py * r
            T = b.thrust * (n * abs(n) - abs(n) * adv / 7.0)
            if n < 0:
                T *= b.astern
            if abs(n) < 0.02:
                T = 0.0
            X += T
            N -= py * T
            # A right-handed prop pushes the stern to port astern, a little to starboard ahead.
            # It is a standstill effect: as the boat gathers sternway it fades and the rudder
            # takes over, just above 1 knot in a fin-keeler.
            fade = WALK_FADE if n < 0 and u < 0 else 2.0
            side = spin * T * (b.walk * 0.2 if n > 0 else b.walk) / (1 + (u / fade) ** 2)
            Y += side
            N += px * side
            forces.append(("thrust", px, py, T, 0.0))
            forces.append(("walk", px, py, 0.0, side))
            jet = 2 * T / (RHO * b.prop_area) if n > 0 and T > 0 else 0.0
            wash.append(math.sqrt(max(0.0, adv) ** 2 + jet))

        # Rudders: one part in the open flow, one part in the slipstream.
        sd, cd = math.sin(self.rudder), math.cos(self.rudder)
        for i, (rx, ry) in enumerate(b.rudders):
            fx = fy = 0.0
            blown = b.wash * b.prop_area
            ur, vr = u - ry * r, v + r * rx
            jet = wash[min(i, len(wash) - 1)]
            if blown:
                parts = ((b.rudder_area - blown, ur), (blown, jet if jet > ur > -0.5 else ur))
            else:
                parts = ((b.rudder_area, ur),)
            for area, us in parts:
                f = foil(area, us * cd - vr * sd, us * sd + vr * cd, b.rudder_astern)
                fx += f * sd
                fy += f * cd
            X += fx
            Y += fy
            N += rx * fy - ry * fx
            forces.append(("rudder", rx, ry, fx, fy))

        # Wind on hull, coachroof and rig.
        self._step_gust(dt)
        kn, frm = self.wind_now()
        a = math.radians(frm + 180)
        gx, gy = self.ground_velocity()
        wx, wy = kn * KN * math.sin(a) - gx, kn * KN * math.cos(a) - gy
        (fx_, fy_), (sx_, sy_) = self.axes()
        wu, wv = wx * fx_ + wy * fy_, wx * sx_ + wy * sy_
        ws = math.hypot(wu, wv)
        fx, fy = 0.5 * RHO_AIR * b.wind_front * ws * wu, 0.5 * RHO_AIR * b.wind_side * ws * wv
        X += fx
        Y += fy
        # The centre of pressure moves towards the end the wind comes from, which is
        # why a drifting boat settles roughly beam-on.
        cp = b.wind_x - 0.15 * b.length * (wu / ws if ws > 0.01 else 0.0)
        N += cp * fy
        forces.append(("wind", cp, 0.0, fx, fy))

        # Tunnel thrusters fade out as the boat gathers way.
        for t, tx in ((self.bow, 0.40 * b.length), (self.stern, -0.43 * b.length)):
            if t and abs(t.power) > 0.02:
                f = b.thruster * t.power * clamp(1 - (u / 2.2) ** 2, 0.1, 1)
                Y += f
                N += tx * f
                forces.append(("thruster", tx, 0.0, 0.0, f))
        self.forces = forces

        cX, cY, cN = self._contacts()
        lX, lY, lN = self._line_forces()
        X += cX + lX
        Y += cY + lY
        N += cN + lN

        self.u += dt * (X + self.mv * v * r) / self.mu
        self.v += dt * (Y - self.mu * u * r) / self.mv
        self.r += dt * N / self.iz
        gx, gy = self.ground_velocity()
        self.x += gx * dt
        self.y += gy * dt
        self.psi = (self.psi + self.r * dt) % (2 * math.pi)
        self._check_goal(dt)

    def _step_gust(self, dt):
        g = self.cond.gusts
        self._gust += -self._gust * dt / 5 + g * 0.20 * math.sqrt(dt) * self.rng.gauss(0, 1)
        self._gust = clamp(self._gust, -0.6, 0.8)
        self._gust_dir += -self._gust_dir * dt / 8 + g * 0.09 * math.sqrt(dt) * self.rng.gauss(0, 1)

    def _push(self, wx, wy, nx, ny, depth):
        """Fender contact at a world point, normal pointing towards the boat."""
        (fx, fy), (sx, sy) = self.axes()
        bx, by = self.to_body(wx, wy)
        gx, gy = self.ground_velocity()
        # Velocity of that point of the boat over ground.
        vx = gx + self.r * (bx * sx - by * fx)
        vy = gy + self.r * (bx * sy - by * fy)
        vn, vt = vx * nx + vy * ny, -vx * ny + vy * nx
        m = self.boat.mass
        f = max(0.0, 25 * m * depth - 4 * m * vn)
        t = -0.2 * f * math.tanh(vt / 0.05)
        Fx, Fy = f * nx - t * ny, f * ny + t * nx
        X, Y = Fx * fx + Fy * fy, Fx * sx + Fy * sy
        return X, Y, bx * Y - by * X, -vn

    def _contacts(self):
        X = Y = N = 0.0
        impact = None
        hull = None
        for ob in self.scenario.obstacles:
            if math.hypot(ob.cx - self.x, ob.cy - self.y) > ob.radius + self.radius:
                continue
            hits = []
            if ob.points:
                if hull is None:
                    hull = [self.to_world(px, py) for px, py in self.hull]
                for wx, wy in hull:
                    d, nx, ny = polygon_distance(ob.points, wx, wy)
                    if d < 0:
                        hits.append((wx, wy, nx, ny, -d))
                corners, r = ob.points, 0.0
            else:
                corners, r = ((ob.cx, ob.cy),), ob.radius
            for wx, wy in corners:
                bx, by = self.to_body(wx, wy)
                if abs(bx) > self.radius or abs(by) > self.radius:
                    continue
                d, nbx, nby = polygon_distance(self.hull, bx, by)
                if d < r:
                    (fx, fy), (sx, sy) = self.axes()
                    hits.append((wx, wy, -(nbx * fx + nby * sx), -(nbx * fy + nby * sy), r - d))
            for h in hits:
                fX, fY, fN, speed = self._push(*h)
                # Several points share one flat contact; keep the sum stiff but bounded.
                X += fX / len(hits) ** 0.5
                Y += fY / len(hits) ** 0.5
                N += fN / len(hits) ** 0.5
                impact = speed if impact is None else max(impact, speed)
        if impact is not None:
            if self.time - self._touching > 1.0 and self.time > 0.5:
                self.touches += 1
                self.worst = max(self.worst, impact)
                if impact > 0.35:
                    self.bumps += 1
                    self.events.append(("bump", impact / KN))
            self._touching = self.time
        return X, Y, N

    def _line_forces(self):
        X = Y = N = 0.0
        (fx, fy), (sx, sy) = self.axes()
        gx, gy = self.ground_velocity()
        k = 1.6 * self.boat.mass
        for l in self.lines:
            _n, cx, cy = self.cleats[l.cleat]
            wx, wy = self.to_world(cx, cy)
            dx, dy = l.bollard[0] - wx, l.bollard[1] - wy
            d = math.hypot(dx, dy) or 1e-6
            l.tension = 0.0
            if d > l.length:
                vx = gx + self.r * (cx * sx - cy * fx)
                vy = gy + self.r * (cx * sy - cy * fy)
                rate = -(vx * dx + vy * dy) / d
                l.tension = max(0.0, k * (d - l.length) + 0.9 * self.boat.mass * rate)
                Fx, Fy = l.tension * dx / d, l.tension * dy / d
                fX, fY = Fx * fx + Fy * fy, Fx * sx + Fy * sy
                X += fX
                Y += fY
                N += cx * fY - cy * fX
        return X, Y, N

    # --- Goal ---------------------------------------------------------------
    def in_position(self):
        g = self.scenario.goal
        if not g:
            return False
        x0, y0, x1, y1 = g.zone
        for px, py in self.hull:
            wx, wy = self.to_world(px, py)
            if not (x0 <= wx <= x1 and y0 <= wy <= y1):
                return False
        if g.heading is not None:
            off = abs((math.degrees(self.psi) - g.heading + 180) % 360 - 180)
            if g.either_way:
                off = min(off, 180 - off)
            if off > g.tolerance:
                return False
        return True

    def _check_goal(self, dt):
        if self.done or not self.scenario.goal:
            return
        g = self.scenario.goal
        # In open areas only the speed through the water counts: nobody can stop a current.
        speed = math.hypot(self.u, self.v) if g.wide else math.hypot(*self.ground_velocity())
        slow = g.in_passing or speed < g.max_speed and abs(self.r) < 0.06
        if self.in_position() and slow and not (g.lines_off and self.lines):
            self.hold += dt
            if self.hold >= g.hold:
                self.done = True
                self.events.append(("done", 0))
        else:
            self.hold = 0.0

    def stars(self):
        """3 = clean, 2 = one hard bump or a firm touch, 1 = arrived anyway."""
        if self.bumps == 0:
            return 3
        return 2 if self.bumps == 1 and self.worst < 0.8 else 1


def polygon_distance(pts, x, y):
    """Signed distance to a convex clockwise-or-not polygon and the outward normal."""
    area = 0.0
    n = len(pts)
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        area += ax * by - bx * ay
    sign = 1.0 if area > 0 else -1.0
    best = (-1e9, 0.0, 0.0)
    near = (1e18, 0.0, 0.0)
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        ex, ey = bx - ax, by - ay
        ln = math.hypot(ex, ey)
        if ln < 1e-9:
            continue
        nx, ny = sign * ey / ln, -sign * ex / ln
        d = (x - ax) * nx + (y - ay) * ny
        if d > best[0]:
            best = (d, nx, ny)
        t = clamp(((x - ax) * ex + (y - ay) * ey) / (ln * ln), 0, 1)
        qx, qy = x - ax - t * ex, y - ay - t * ey
        q = qx * qx + qy * qy
        if q < near[0]:
            near = (q, qx, qy)
    if best[0] <= 0:
        return best
    d = math.sqrt(near[0])
    return (d, near[1] / d, near[2] / d) if d > 1e-9 else best
