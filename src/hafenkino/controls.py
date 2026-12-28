# SPDX-License-Identifier: GPL-3.0-or-later
"""Touch controls: engine lever, wheel, thruster pad and wind gauge.

Each one owns its own drag gesture, so several can be used at the same time
with different fingers. All of them claim the touch, otherwise a sideways drag
on the wheel would be taken for the back-swipe of the navigation view.
"""
import math

from gi.repository import Adw, GLib, Gtk, Pango

from .draw import FILL, arrow, box, circles, polygon, pt, rgba, rounded, stroke
from .i18n import _


def fade(c, a):
    out = c.copy()
    out.alpha = c.alpha * a
    return out


def accent():
    m = Adw.StyleManager.get_default()
    return m.get_accent_color().to_standalone_rgba(m.get_dark())


class Control(Gtk.Widget):
    ROLE = Gtk.AccessibleRole.SLIDER

    def __init__(self, label, w, h, **kw):
        super().__init__(accessible_role=self.ROLE, **kw)
        self.set_size_request(w, h)
        self.label = label
        self.update_property([Gtk.AccessibleProperty.LABEL], [label])
        g = Gtk.GestureDrag()
        g.connect("drag-begin", self._begin)
        g.connect("drag-update", self._update)
        g.connect("drag-end", lambda *_a: self.lift())
        g.connect("cancel", lambda *_a: self.lift())
        self.add_controller(g)

    def _begin(self, g, x, y):
        g.set_state(Gtk.EventSequenceState.CLAIMED)
        self._at = (x, y)
        self.touch(x, y)

    def _update(self, _g, dx, dy):
        self.touch(self._at[0] + dx, self._at[1] + dy)

    def touch(self, x, y):
        pass

    def lift(self):
        pass

    def text(self, snap, text, cx, cy, color, size=11, bold=False):
        lay = self.create_pango_layout(text)
        d = self.get_pango_context().get_font_description().copy()
        d.set_absolute_size(size * Pango.SCALE)
        d.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.MEDIUM)
        lay.set_font_description(d)
        w, h = lay.get_pixel_size()
        snap.save()
        snap.translate(pt(cx - w / 2, cy - h / 2))
        snap.append_layout(lay, color)
        snap.restore()


class Lever(Control):
    """Engine lever: up is ahead, down is astern, with a detent in neutral."""
    __gtype_name__ = "HafenkinoLever"

    def __init__(self, label, changed):
        super().__init__(label, 58, 150, vexpand=True)
        self.value, self.changed = 0.0, changed
        self.engine = None

    def set_value(self, v, notify=True):
        v = max(-1.0, min(1.0, v))
        if abs(v) < 0.07:
            v = 0.0
        if v != self.value:
            self.value = v
            word = _("Neutral") if not v else (_("Ahead {n} %") if v > 0 else _("Astern {n} %")).format(
                n=round(abs(v) * 100))
            self.update_property([Gtk.AccessibleProperty.VALUE_TEXT], [word])
            if notify:
                self.changed(v)
            self.queue_draw()

    def touch(self, x, y):
        h = self.get_height()
        self.set_value((h / 2 - y) / (h / 2 - 24))

    def do_snapshot(self, snap):
        w, h, fg, ac = self.get_width(), self.get_height(), self.get_color(), accent()
        cx, mid, run = w / 2, h / 2, h / 2 - 24
        snap.append_fill(rounded(1, 1, w - 2, h - 2, 14), FILL, fade(fg, 0.08))
        for i in range(-4, 5):
            half = 9 if i % 4 == 0 else 5
            snap.append_color(fade(fg, 0.35), box(cx - half, mid - run * i / 4 - 0.5, 2 * half, 1))
        if self.engine and abs(self.engine.n) > 0.02:       # shaft speed follows the lever
            ln = run * abs(self.engine.n)
            snap.append_fill(rounded(cx - 3, mid - ln if self.engine.n > 0 else mid, 6, ln, 3), FILL, ac)
        self.text(snap, _("Ahead"), cx, 11, fade(fg, 0.75), 10.5)
        self.text(snap, _("Astern"), cx, h - 11, fade(fg, 0.75), 10.5)
        y = mid - run * self.value
        knob = rounded(5, y - 13, w - 10, 26, 13)
        dark = Adw.StyleManager.get_default().get_dark()
        snap.append_fill(knob, FILL, ac if self.value else rgba("#5e5c64" if dark else "#ffffff"))
        snap.append_stroke(knob, stroke(1), fade(fg, 0.3))
        on = rgba("#1d1d20" if dark else "#ffffff") if self.value else fg
        self.text(snap, _("N") if not self.value else str(round(abs(self.value) * 100)), cx, y, on, 13, True)


class Wheel(Control):
    """Rudder control. It stays where you leave it; double-tap for amidships."""
    __gtype_name__ = "HafenkinoWheel"

    def __init__(self, changed):
        super().__init__(_("Rudder"), 150, 64, hexpand=True)
        self.value, self.actual, self.changed = 0.0, 0.0, changed
        self._tapped = 0
        self._centred = False

    def lift(self):
        self._centred = False

    def set_value(self, v, notify=True):
        v = max(-1.0, min(1.0, v))
        if abs(v) < 0.06:
            v = 0.0
        if v != self.value:
            self.value = v
            deg = round(abs(v) * 35)
            word = _("Amidships") if not v else (
                _("{n}° to starboard") if v > 0 else _("{n}° to port")).format(n=deg)
            self.update_property([Gtk.AccessibleProperty.VALUE_TEXT], [word])
            if notify:
                self.changed(v)
            self.queue_draw()

    def _begin(self, g, x, y):
        g.set_state(Gtk.EventSequenceState.CLAIMED)
        # Relative drag: touching the bar does not make the rudder jump.
        self._at = (x, y)
        self._from = self.value
        now = GLib.get_monotonic_time()
        if now - self._tapped < 350_000:
            self._centred = True
            self.set_value(0)
        self._tapped = now

    def _update(self, _g, dx, _dy):
        if abs(dx) > 8:
            self._tapped = 0                     # that was a drag, not a tap
        if not self._centred and abs(dx) > 3:
            self.set_value(self._from + dx / (self.get_width() / 2 - 26))

    def do_snapshot(self, snap):
        w, h, fg, ac = self.get_width(), self.get_height(), self.get_color(), accent()
        cx, run, bar = w / 2, w / 2 - 26, h - 24
        port, star = rgba("#c01c28"), rgba("#26a269")
        snap.append_fill(rounded(1, 1, w - 2, bar, 14), FILL, fade(fg, 0.08))
        for i in range(-7, 8):
            x = cx + run * i / 7
            half = 9 if i % 7 == 0 else 5
            c = fade(fg, 0.5) if not i else fade(star if i > 0 else port, 0.9)
            snap.append_color(c, box(x - 0.75, bar / 2 + 1 - half, 1.5, 2 * half))
        ax = cx + run * self.actual                          # where the blade really is
        if abs(ax - cx) > 1:
            snap.append_fill(rounded(min(ax, cx), bar / 2 - 2, abs(ax - cx), 6, 3), FILL,
                             star if ax > cx else port)
        kx = cx + run * self.value
        kh = min(bar - 6, 64)
        knob = rounded(kx - 24, bar / 2 + 1 - kh / 2, 48, kh, min(24, kh / 2))
        dark = Adw.StyleManager.get_default().get_dark()
        snap.append_fill(knob, FILL, rgba("#5e5c64" if dark else "#ffffff"))
        snap.append_stroke(knob, stroke(1), fade(fg, 0.3))
        self.text(snap, f"{round(abs(self.value) * 35)}°", kx, bar / 2 + 1, fg, 13, True)
        self.text(snap, _("Port"), 24, h - 10, fade(fg, 0.75), 11)
        self.text(snap, _("Rudder"), cx, h - 10, fade(fg, 0.75), 11)
        self.text(snap, _("Starboard"), w - 32, h - 10, fade(fg, 0.75), 11)


class ThrusterPad(Control):
    """Hold the left or right half to push that way."""
    __gtype_name__ = "HafenkinoThrusterPad"
    ROLE = Gtk.AccessibleRole.GROUP

    def __init__(self, label, thruster, wide=True):
        super().__init__(label, 96, 48, hexpand=True)
        self.thruster = thruster
        self.keys = 0

    def touch(self, x, _y):
        self.press(-1 if x < self.get_width() / 2 else 1)

    def press(self, d):
        if d != self.thruster.command:
            self.thruster.command = d
            self.queue_draw()

    def lift(self):
        self.press(0)

    def do_snapshot(self, snap):
        w, h, fg, ac = self.get_width(), self.get_height(), self.get_color(), accent()
        t = self.thruster
        dark = Adw.StyleManager.get_default().get_dark()
        snap.append_fill(rounded(1, 1, w - 2, h - 2, 14), FILL, fade(fg, 0.08))
        if t.command and not t.tripped:
            snap.append_fill(rounded(1 if t.command < 0 else w / 2 + 28, 1, w / 2 - 29, h - 2, 14), FILL, ac)
        for d in (-1, 1):
            hot = t.command == d and not t.tripped
            c = rgba("#1d1d20" if dark else "#ffffff") if hot else fade(fg, 0.3 if t.tripped else 0.9)
            x = w / 2 + d * (w / 2 - 15)
            snap.append_stroke(polygon([(x - 3.5 * d, h / 2 - 7), (x + 3.5 * d, h / 2), (x - 3.5 * d, h / 2 + 7)],
                                       False), stroke(2.5), c)
        self.text(snap, _("Too hot") if t.tripped else self.label, w / 2, h / 2 - 3,
                  rgba("#c01c28" if not dark else "#ff7b63") if t.tripped else fg, 12, True)
        # Heat bar under the label
        snap.append_fill(rounded(w / 2 - 20, h - 12, 40, 3, 1.5), FILL, fade(fg, 0.18))
        if t.heat > 0.02:
            snap.append_fill(rounded(w / 2 - 20, h - 12, max(3, 40 * t.heat), 3, 1.5), FILL,
                             rgba("#e66100") if t.heat > 0.6 else fade(fg, 0.6))


CURRENT = ("#00707a", "#62dbe8")          # light, dark


class WindGauge(Control):
    """Wind and current on the map. Both arrows sit on the side the flow comes
    from and point the way it goes; the numbers are knots."""
    __gtype_name__ = "HafenkinoWindGauge"
    ROLE = Gtk.AccessibleRole.IMG
    SIZE = 76

    def __init__(self):
        super().__init__(_("Wind and current"), self.SIZE, self.SIZE, can_target=False)
        self.knots = self.frm = self.current = self.to = 0.0
        self._side = 1

    def show_flows(self, knots, frm, current, to):
        self.knots, self.frm, self.current, self.to = knots, frm, current, to
        self.queue_draw()

    def _flow(self, snap, frm, shift, color):
        c, a = self.SIZE / 2, math.radians(frm)
        x, y = math.sin(a), -math.cos(a)
        arrow(snap, c + (c - 2) * x - shift * y, c + (c - 2) * y + shift * x, -16 * x, -16 * y, color, 3.2)

    def do_snapshot(self, snap):
        fg = self.get_color()
        water = rgba(CURRENT[1 if Adw.StyleManager.get_default().get_dark() else 0])
        c = self.SIZE / 2
        snap.append_stroke(circles([(c, c, c - 3)]), stroke(1.5), fade(fg, 0.25))
        flowing, blowing = self.current >= 0.05, self.knots >= 0.5
        # Side by side when wind and current come from about the same direction.
        gap = (self.to + 180 - self.frm + 180) % 360 - 180
        shift = 6 if flowing and blowing and abs(gap) < 32 else 0
        if abs(gap) > 10:                       # keep the order while gusts swing the wind
            self._side = 1 if gap > 0 else -1
        shift *= self._side
        if blowing:
            self._flow(snap, self.frm, -shift, fg)
        if flowing:
            self._flow(snap, self.to + 180, shift, water)
            self.text(snap, str(round(self.knots)), c, c - 9, fg, 15, True)
            self.text(snap, f"{self.current:.1f}", c, c + 5, water, 13, True)
            self.text(snap, _("kn"), c, c + 17, fade(fg, 0.75), 9)
        else:
            self.text(snap, str(round(self.knots)), c, c - 4, fg, 17, True)
            self.text(snap, _("kn"), c, c + 11, fade(fg, 0.75), 10)
