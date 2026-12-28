# SPDX-License-Identifier: GPL-3.0-or-later
"""The harbour seen from above, and the clock that drives the simulation."""
import math
import random

from gi.repository import Adw, GObject, Gsk, Gtk

from .draw import (FILL, FORCES, BoatArt, Palette, arrow, box, circles, polygon, pt, rgba,
                   stroke)
from .sim import DT


class MapView(Gtk.Widget):
    __gtype_name__ = "HafenkinoMapView"
    __gsignals__ = {
        "ticked": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "view-moved": (GObject.SignalFlags.RUN_FIRST, None, (bool,)),
        "line-failed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    TOP = 28                       # the picture is centred this far below the middle

    def __init__(self, sim, forces=True, heading_up=False):
        super().__init__(hexpand=True, vexpand=True, overflow=Gtk.Overflow.HIDDEN)
        self.set_size_request(160, 160)
        self.sim = sim
        self.paused = False
        self.forces, self.heading_up = forces, heading_up
        self.art = BoatArt(sim.boat.length, sim.boat.beam, sim.boat.style)
        self.scale = None
        self.manual_scale = None
        self.cam = None
        self.pan = [0.0, 0.0]
        self.rot = 0.0
        self.foam = []
        self.trail = []
        self.rng = random.Random(1)
        self._last = None
        self._acc = 0.0
        self._scene = {}
        self._drag_cleat = None
        self._drag_pos = None

        self.style = Adw.StyleManager.get_default()
        self._dark_id = self.style.connect("notify::dark", lambda *_a: self.queue_draw())
        self.add_tick_callback(self._tick)

        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self._drag_begin)
        drag.connect("drag-update", self._drag_update)
        drag.connect("drag-end", self._drag_end)
        drag.connect("cancel", self._drag_cancel)
        self.add_controller(drag)
        self.drag = drag
        zoom = Gtk.GestureZoom()
        zoom.connect("begin", self._zoom_begin)
        zoom.connect("scale-changed", lambda _g, f: self._set_zoom(self._zoom0 * f))
        self.add_controller(zoom)
        drag.group(zoom)
        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect("scroll", self._scroll)
        self.add_controller(scroll)

    # --- Clock --------------------------------------------------------------
    def _tick(self, _w, clock):
        now = clock.get_frame_time() / 1e6
        dt = min(0.1, now - self._last) if self._last else 0.0
        self._last = now
        if not self.paused:
            self._acc += dt
            while self._acc >= DT:
                self.sim.step()
                self._acc -= DT
            self._step_foam(dt)
            self.emit("ticked")
        self._move_camera(dt)
        self.queue_draw()
        return True

    def restart(self):
        self.sim.reset()
        self.foam.clear()
        self.trail.clear()
        self._acc = 0.0
        self.recenter()

    def _step_foam(self, dt):
        """Bubbles that make the prop wash visible and drift with the current."""
        s = self.sim
        cx, cy = s.current()
        for f in self.foam:
            k = math.exp(-0.9 * dt)
            f[2] *= k
            f[3] *= k
            f[0] += (f[2] + cx) * dt
            f[1] += (f[3] + cy) * dt
            f[4] += dt
        self.foam = [f for f in self.foam if f[4] < 3.0]
        (fx, fy), (sx, sy) = s.axes()
        gx, gy = s.ground_velocity()
        for (px, py), e in zip(s.boat.props, s.engines):
            if abs(e.n) > 0.1 and self.rng.random() < dt * (8 + 26 * abs(e.n)) and len(self.foam) < 110:
                back = -4.2 * e.n
                side = self.rng.uniform(-0.35, 0.35)
                if e.n > 0 and s.boat.wash:                 # the rudder deflects the stream
                    side -= back * math.tan(-s.rudder) * 0.8 * min(1, s.boat.wash * 2)
                x, y = s.to_world(px + (-0.5 if e.n > 0 else 0.5), py + self.rng.uniform(-0.2, 0.2))
                self.foam.append([x, y, back * fx + side * sx + gx * 0.2,
                                  back * fy + side * sy + gy * 0.2, 0.0])
        for t, tx in ((s.bow, 0.40), (s.stern, -0.43)):
            if t and abs(t.power) > 0.3 and self.rng.random() < dt * 25:
                d = -1 if t.power > 0 else 1
                x, y = s.to_world(tx * s.boat.length, d * 0.35 * s.boat.beam)
                self.foam.append([x, y, d * 3 * sx, d * 3 * sy, 0.4])
        if not self.trail or math.hypot(s.x - self.trail[-1][0], s.y - self.trail[-1][1]) > 1.0:
            self.trail.append((s.x, s.y))
            del self.trail[:-160]

    # --- Camera -------------------------------------------------------------
    def _move_camera(self, dt):
        w, h = self.get_width(), self.get_height()
        if not w or not h:
            return
        s = self.sim
        h = max(120, h - 2 * self.TOP)                      # keep clear of the instruments
        want_rot = -s.psi if self.heading_up else 0.0
        goal = s.scenario.goal
        lo = min(w, h) / (6.0 * s.boat.length)
        hi = min(w, h) / (2.4 * s.boat.length)
        tx, ty, scale = s.x, s.y, (lo * hi) ** 0.5
        if goal:
            # Keep boat and berth in one picture when they fit.
            x0, y0, x1, y1 = goal.zone
            if goal.wide:                                   # nearest part of a large area
                x0 = x1 = max(x0, min(x1, s.x))
                y0 = y1 = max(y0, min(y1, s.y))
            r = s.radius * 1.15
            left, right = min(x0, s.x - r), max(x1, s.x + r)
            low, high = min(y0, s.y - r), max(y1, s.y + r)
            gx, gy = left + right - s.x, low + high - s.y
            spanx, spany = right - left + 2, high - low + 2
            if self.heading_up:
                spanx = spany = math.hypot(spanx, spany)
            fit = min(w / spanx, h / spany)
            scale = max(lo, min(hi, fit))
            if self.manual_scale:
                scale = self.manual_scale
            # Lean towards the berth as far as the boat stays visible.
            room = max(0.0, 1 - max(0.0, scale / fit - 1) * 2.2)
            tx += (gx - s.x) * 0.5 * room
            ty += (gy - s.y) * 0.5 * room
        if self.manual_scale:
            scale = self.manual_scale
        if self.cam is None:
            self.cam, self.scale, self.rot = [tx, ty], scale, want_rot
            return
        k = 1 - math.exp(-3 * dt)
        self.cam[0] += (tx - self.cam[0]) * k
        self.cam[1] += (ty - self.cam[1]) * k
        self.scale += (scale - self.scale) * (1 if self.manual_scale else k)
        d = (want_rot - self.rot + math.pi) % (2 * math.pi) - math.pi
        self.rot += d * k

    def recenter(self):
        self.pan = [0.0, 0.0]
        self.manual_scale = None
        self.emit("view-moved", False)

    def _set_zoom(self, scale):
        w = min(self.get_width(), self.get_height()) or 300
        self.manual_scale = max(w / 120, min(w / 12, scale))
        self.emit("view-moved", True)

    def zoom_by(self, factor):
        self._set_zoom((self.manual_scale or self.scale or 8) * factor)

    def _zoom_begin(self, g, _s):
        g.set_state(Gtk.EventSequenceState.CLAIMED)
        self._zoom0 = self.scale or 8
        self._drag_cleat = None

    def _scroll(self, _c, _dx, dy):
        self.zoom_by(0.9 ** dy)
        return True

    def to_screen(self, x, y):
        dx, dy = x - self.cam[0] - self.pan[0], -(y - self.cam[1] - self.pan[1])
        c, s = math.cos(self.rot), math.sin(self.rot)
        return (self.get_width() / 2 + self.scale * (dx * c - dy * s),
                self.get_height() / 2 + self.TOP + self.scale * (dx * s + dy * c))

    # --- Touch: pan, or lead a line -----------------------------------------
    def _nearest(self, items, x, y, reach):
        best = min(((math.hypot(sx - x, sy - y), i) for i, (sx, sy) in enumerate(items)),
                   default=(1e9, 0))
        return best[1] if best[0] <= reach else None

    def _bollard_at(self, x, y, reach=26):
        bol = self.sim.scenario.bollards
        i = self._nearest([self.to_screen(*b) for b in bol], x, y, reach)
        return None if i is None else bol[i]

    def _drag_begin(self, g, x, y):
        if self.scale is None:
            return
        g.set_state(Gtk.EventSequenceState.CLAIMED)
        self._start = (x, y)
        self._pan0 = list(self.pan)
        self._moved = False
        self._drag_cleat = None
        if any(self.sim.reachable(b) for b in self.sim.scenario.bollards) and not self._bollard_at(x, y, 14):
            pts = [self.to_screen(*self.sim.to_world(cx, cy)) for _n, cx, cy in self.sim.cleats]
            self._drag_cleat = self._nearest(pts, x, y, 20)
        self._drag_pos = None

    def _drag_update(self, _g, dx, dy):
        if self.scale is None or not self._moved and math.hypot(dx, dy) < 8:
            return
        self._moved = True
        if self._drag_cleat is not None:
            self._drag_pos = (self._start[0] + dx, self._start[1] + dy)
            return
        c, s = math.cos(-self.rot), math.sin(-self.rot)
        mx, my = (dx * c - dy * s) / self.scale, (dx * s + dy * c) / self.scale
        self.pan = [self._pan0[0] - mx, self._pan0[1] + my]
        self.emit("view-moved", True)

    def _drag_end(self, _g, dx, dy):
        if self.scale is None:
            return
        x, y = self._start[0] + dx, self._start[1] + dy
        bollard = self._bollard_at(x, y)
        if self._drag_cleat is not None and self._moved:
            if bollard and not self.sim.attach(bollard, self._drag_cleat):
                self.emit("line-failed")
        elif not self._moved and bollard:
            if not self.sim.release(bollard) and not self.sim.attach(bollard):
                self.emit("line-failed")
        self._drag_cancel()

    def _drag_cancel(self, *_a):
        self._drag_cleat = self._drag_pos = None

    # --- Drawing ------------------------------------------------------------
    def _static_scene(self, dark):
        """Quays, pontoons and other boats never change, so record them once."""
        if dark in self._scene:
            return self._scene[dark]
        pal = Palette(dark)
        snap = Gtk.Snapshot()
        arts = {}
        for ob in self.sim.scenario.obstacles:
            if ob.kind in ("quay", "pontoon"):
                path = polygon([(x, -y) for x, y in ob.points])
                snap.append_fill(path, FILL, pal.quay if ob.kind == "quay" else pal.pontoon)
                if ob.kind == "pontoon":
                    x0, x1 = ob.points[0][0], ob.points[1][0]
                    y0, y1 = ob.points[0][1], ob.points[2][1]
                    if x1 - x0 > y1 - y0:
                        for i in range(1, int((x1 - x0) / 1.5) + 1):
                            snap.append_color(pal.plank, box(x0 + i * 1.5 - 0.03, -y1, 0.06, y1 - y0))
                    else:
                        for i in range(1, int((y1 - y0) / 1.5) + 1):
                            snap.append_color(pal.plank, box(x0, -y0 - i * 1.5 + 0.03, x1 - x0, 0.06))
                snap.append_stroke(path, stroke(0.18), pal.quay_edge if ob.kind == "quay" else pal.plank)
            elif ob.kind == "boat":
                x, y, hdg, L, B, style = ob.pose
                art = arts.setdefault((L, B, style), BoatArt(L, B, style))
                snap.save()
                snap.translate(pt(x, -y))
                snap.rotate(hdg)
                art.draw(snap, pal, False)
                snap.restore()
            else:
                path = circles([(ob.cx, -ob.cy, ob.radius)])
                buoy = ob.kind == "buoy"
                snap.append_fill(path, FILL, rgba("#ff7800") if buoy else pal.pile)
                snap.append_stroke(path, stroke(0.08), pal.pile_edge)
        self._scene[dark] = (pal, snap.to_node())
        return self._scene[dark]

    def do_snapshot(self, snap):
        w, h = self.get_width(), self.get_height()
        dark = self.style.get_dark()
        pal, scene = self._static_scene(dark)
        snap.append_color(pal.water, box(0, 0, w, h))
        if self.scale is None:
            return
        s, sc = self.sim, self.scale
        cx, cy = self.cam[0] + self.pan[0], self.cam[1] + self.pan[1]
        px = 1 / sc                                            # one pixel in metres
        snap.save()
        snap.translate(pt(w / 2, h / 2 + self.TOP))
        snap.rotate(math.degrees(self.rot))
        snap.scale(sc, sc)
        snap.translate(pt(-cx, cy))

        # 10 m grid
        reach = (math.hypot(w, h) / 2 + self.TOP) * px
        x = math.ceil((cx - reach) / 10) * 10
        while x < cx + reach:
            snap.append_color(pal.grid, box(x, -cy - reach, px, 2 * reach))
            x += 10
        y = math.ceil((-cy - reach) / 10) * 10
        while y < -cy + reach:
            snap.append_color(pal.grid, box(cx - reach, y, 2 * reach, px))
            y += 10

        if s.scenario.goal:
            x0, y0, x1, y1 = s.scenario.goal.zone
            path = polygon([(x0, -y0), (x1, -y0), (x1, -y1), (x0, -y1)])
            inside = s.in_position()
            snap.append_fill(path, FILL, rgba(pal.goal.to_string(), 0.38 if inside else 0.16))
            snap.append_stroke(path, stroke(2 * px, [7 * px, 6 * px]), pal.goal)
        if len(self.trail) > 2:
            snap.append_stroke(polygon([(a, -b) for a, b in self.trail], False),
                               stroke(1.5 * px, [0.01, 5 * px]), rgba(pal.hull_edge.to_string(), 0.45)
                               if not dark else rgba("#ffffff", 0.35))
        for lo, hi, a in ((0, 0.8, 0.6), (0.8, 1.8, 0.35), (1.8, 3, 0.16)):
            dots = [(f[0], -f[1], 0.13 + 0.12 * f[4]) for f in self.foam if lo <= f[4] < hi]
            if dots:
                snap.append_fill(circles(dots), FILL, rgba(pal.foam, a))
        if scene:
            snap.append_node(scene)
        self._draw_bollards(snap, pal, px)
        self._draw_boat(snap, pal, dark, px)
        self._draw_lines(snap, pal, px)
        snap.restore()

        if self._drag_cleat is not None and self._drag_pos:
            a = self.to_screen(*s.to_world(*s.cleats[self._drag_cleat][1:]))
            snap.append_stroke(polygon([a, self._drag_pos], False), stroke(2.5, [6, 5]), pal.line)
        self._draw_goal_arrow(snap, pal, w, h)

    def _draw_bollards(self, snap, pal, px):
        s = self.sim
        used = {l.bollard for l in s.lines}
        r = max(0.22, 3 * px)
        snap.append_fill(circles([(x, -y, r) for x, y in s.scenario.bollards]) if s.scenario.bollards
                         else circles([(0, 0, 0.001)]), FILL, pal.metal)
        near = [b for b in s.scenario.bollards if b in used or s.reachable(b)]
        if near:
            snap.append_stroke(circles([(x, -y, r + 4 * px) for x, y in near]), stroke(2.5 * px),
                               pal.line)

    def _draw_boat(self, snap, pal, dark, px):
        s, b = self.sim, self.sim.boat
        snap.save()
        snap.translate(pt(s.x, -s.y))
        snap.rotate(math.degrees(s.psi))
        self.art.draw(snap, pal, True)
        # Rudders and propellers, as if the hull were transparent
        size = 0.09 * b.length if len(b.rudders) == 1 else 0.075 * b.length
        for rx, ry in b.rudders:
            dx, dy = math.sin(s.rudder) * size, math.cos(s.rudder) * size
            path = polygon([(ry - 0.25 * dx, -rx - 0.25 * dy), (ry + dx, -rx + dy)], False)
            snap.append_stroke(path, stroke(max(0.2, 2.5 * px)), pal.under)
        for (qx, qy), e in zip(b.props, s.engines):
            half = 0.32
            snap.append_stroke(polygon([(qy - half, -qx), (qy + half, -qx)], False),
                               stroke(max(0.14, 2 * px)), pal.under if e.gear else pal.hull_edge)
        near = any(s.reachable(k) for k in s.scenario.bollards)
        if near:
            snap.append_fill(circles([(y, -x, max(0.13, 2.4 * px)) for _n, x, y in s.cleats]),
                             FILL, pal.line)
        if self.forces:
            for kind, x, y, X, Y in s.forces:
                f = math.hypot(X, Y)
                if f < 12:
                    continue
                ln = 0.12 * math.sqrt(f)
                if kind == "walk":              # beside the propeller, so it is not hidden
                    x -= 0.35
                arrow(snap, y, -x, Y / f * ln, -X / f * ln,
                      rgba(FORCES[kind][1 if dark else 0]), max(0.16, 2.6 * px))
        snap.restore()

    def _draw_lines(self, snap, pal, px):
        s = self.sim
        for l in s.lines:
            _n, cx, cy = s.cleats[l.cleat]
            x, y = s.to_world(cx, cy)
            tight = l.tension > 20
            b = Gsk.PathBuilder()
            b.move_to(x, -y)
            bx, by = l.bollard[0], -l.bollard[1]
            if tight:
                b.line_to(bx, by)
            else:
                slack = 0.3 * max(0.3, l.length - math.hypot(bx - x, by + y))
                nx, ny = -(by + y), bx - x
                d = math.hypot(nx, ny) or 1
                b.quad_to((x + bx) / 2 + nx / d * slack, (by - y) / 2 + ny / d * slack, bx, by)
            snap.append_stroke(b.to_path(), stroke((3 if tight else 2) * px), pal.line)

    def _draw_goal_arrow(self, snap, pal, w, h):
        """Points to the berth while it is outside the picture."""
        g = self.sim.scenario.goal
        if not g:
            return
        x0, y0, x1, y1 = g.zone
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if g.wide:
            cx, cy = max(x0, min(x1, self.sim.x)), max(y0, min(y1, self.sim.y))
        gx, gy = self.to_screen(cx, cy)
        if -10 < gx < w + 10 and -10 < gy < h + 10:
            return
        dx, dy = gx - w / 2, gy - h / 2
        k = min((w / 2 - 26) / (abs(dx) or 1), (h / 2 - 26) / (abs(dy) or 1))
        x, y = w / 2 + dx * k, h / 2 + dy * k
        d = math.hypot(dx, dy)
        arrow(snap, x - dx / d * 14, y - dy / d * 14, dx / d * 30, dy / d * 30, pal.goal, 6)
