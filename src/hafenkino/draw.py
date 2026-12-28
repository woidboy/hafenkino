# SPDX-License-Identifier: GPL-3.0-or-later
"""Drawing helpers on top of Gtk.Snapshot. Map geometry is in metres, y down."""
import math

from gi.repository import Gdk, Graphene, Gsk

from .boats import outline

FILL = Gsk.FillRule.WINDING


def rgba(text, alpha=None):
    c = Gdk.RGBA()
    c.parse(text)
    if alpha is not None:
        c.alpha = alpha
    return c


def pt(x, y):
    return Graphene.Point().init(x, y)


def box(x, y, w, h):
    return Graphene.Rect().init(x, y, w, h)


def polygon(points, closed=True):
    b = Gsk.PathBuilder()
    b.move_to(*points[0])
    for p in points[1:]:
        b.line_to(*p)
    if closed:
        b.close()
    return b.to_path()


def circles(items):
    b = Gsk.PathBuilder()
    for x, y, r in items:
        b.add_circle(pt(x, y), r)
    return b.to_path()


def rounded(x, y, w, h, r):
    rr = Gsk.RoundedRect()
    rr.init_from_rect(box(x, y, w, h), r)
    b = Gsk.PathBuilder()
    b.add_rounded_rect(rr)
    return b.to_path()


def stroke(width, dash=None, cap=Gsk.LineCap.ROUND):
    s = Gsk.Stroke.new(width)
    s.set_line_cap(cap)
    s.set_line_join(Gsk.LineJoin.ROUND)
    if dash:
        s.set_dash(dash)
    return s


def smooth(points):
    """Closed path through the points, corners kept only at the transom."""
    b = Gsk.PathBuilder()
    n = len(points)
    b.move_to(*points[0])
    for i in range(1, n):
        p0, p1 = points[i - 1], points[i]
        a = points[i - 2] if i >= 2 else p0
        c = points[i + 1] if i + 1 < n else p1
        flat = p0[1] == p1[1] and p0[0] == -p1[0]          # straight transom
        if flat:
            b.line_to(*p1)
            continue
        if i >= 2 and a[1] == p0[1]:
            a = p0
        if i + 1 < n and c[1] == p1[1]:
            c = p1
        b.cubic_to(p0[0] + (p1[0] - a[0]) / 6, p0[1] + (p1[1] - a[1]) / 6,
                   p1[0] - (c[0] - p0[0]) / 6, p1[1] - (c[1] - p0[1]) / 6, *p1)
    b.close()
    return b.to_path()


class Palette:
    def __init__(self, dark):
        d = dark
        self.water = rgba("#16303d" if d else "#a9cfd8")
        self.grid = rgba("#ffffff", 0.055) if d else rgba("#ffffff", 0.35)
        self.quay = rgba("#5b5f63" if d else "#c9c5bb")
        self.quay_edge = rgba("#80858a" if d else "#8f8a7e")
        self.pontoon = rgba("#6e5f4c" if d else "#c2a57c")
        self.plank = rgba("#54483a" if d else "#a68a62")
        self.pile = rgba("#a98d63" if d else "#5d4526")
        self.pile_edge = rgba("#2c2418" if d else "#33240f")
        self.metal = rgba("#d5dade" if d else "#2f3437")
        self.other = rgba("#8d979c" if d else "#e9ecec")
        self.other_deck = rgba("#77828a" if d else "#d3d9da")
        self.other_edge = rgba("#4b565c" if d else "#87959b")
        self.hull = rgba("#f4f3ee" if d else "#ffffff")
        self.hull_edge = rgba("#0b1c26" if d else "#1c3d4f")
        self.deck = rgba("#dcc9a2" if d else "#e6d3ab")
        self.house = rgba("#ffffff" if d else "#f3f6f7")
        self.glass = rgba("#27495b" if d else "#33586b")
        self.goal = rgba("#57e389" if d else "#1a7f46")
        self.under = rgba("#c01c28")
        self.line = rgba("#ffd75e" if d else "#7a3b00")
        self.foam = "#ffffff"


# Colours of the force arrows; the legend in the window uses the same table.
FORCES = {
    "thrust": ("#1a5fb4", "#99c1f1"),
    "walk": ("#a51d2d", "#ff7b7b"),
    "rudder": ("#813d9c", "#dc8add"),
    "wind": ("#4a4a4a", "#f0f0f0"),
    "thruster": ("#a04a00", "#ffbe6f"),
}


class BoatArt:
    """Top view of a boat, bow towards -y, drawn once and replayed."""

    def __init__(self, length, beam, style):
        self.length, self.beam, self.style = length, beam, style
        L, B = length / 2, beam / 2
        # (forward, starboard) -> screen metres
        def s(points):
            return [(y, -x) for x, y in points]
        w = 0.09
        self.parts = []
        if style == "cat":
            hb = 0.27 * B                               # half beam of one hull
            c = B - hb
            for side in (-1, 1):
                hull = [(x * L, y * hb) for x, y in
                        ((1, 0.08), (0.7, 0.62), (0.3, 0.95), (-0.2, 1), (-0.7, 0.95), (-1, 0.8))]
                pts = hull + [(x, -y) for x, y in reversed(hull)]
                self.parts.append((smooth([(c * side + y, -x) for x, y in pts]), "hull", w))
            self.parts.append((rounded(-c, -0.30 * L, 2 * c, 1.12 * L, 0.3), "hull", 0))
            self.parts.append((rounded(-c + hb, -0.78 * L, 2 * (c - hb), 0.48 * L, 0.1), "net", 0.04))
            self.parts.append((rounded(-c + 0.1, -0.24 * L, 2 * c - 0.2, 0.52 * L, 0.7), "house", 0.05))
            self.parts.append((rounded(-c + 0.45, -0.19 * L, 2 * c - 0.9, 0.12 * L, 0.3), "glass", 0))
            self.parts.append((rounded(-c + 0.3, 0.34 * L, 2 * c - 0.6, 0.38 * L, 0.2), "deck", 0))
            mast, boom = -0.28 * L, 0.42 * L
        else:
            self.parts.append((smooth(s(outline(length, beam, style))), "hull", w))
            inner = [(x * 0.93, y * 0.87) for x, y in outline(length, beam, style)]
            self.parts.append((smooth(s(inner)), "deck", 0))
            if style == "motor":
                self.parts.append((rounded(-0.72 * B, -0.42 * L, 1.44 * B, 0.98 * L, 0.6), "house", 0.05))
                self.parts.append((rounded(-0.6 * B, -0.36 * L, 1.2 * B, 0.18 * L, 0.35), "glass", 0))
                self.parts.append((rounded(-0.5 * B, 0.02 * L, 1.0 * B, 0.34 * L, 0.3), "deck", 0.04))
                mast = None
            else:
                self.parts.append((rounded(-0.46 * B, -0.42 * L, 0.92 * B, 0.68 * L, 0.55), "house", 0.05))
                self.parts.append((rounded(-0.3 * B, -0.34 * L, 0.6 * B, 0.09 * L, 0.2), "glass", 0))
                self.parts.append((rounded(-0.5 * B, 0.36 * L, 1.0 * B, 0.5 * L, 0.2), "cockpit", 0.04))
                mast, boom = -0.16 * L, 0.45 * L
        if mast is not None:
            self.boom = polygon([(0, mast), (0, boom)], False)
            self.mast = circles([(0, mast, 0.14)])
        else:
            self.boom = None

    def draw(self, snap, pal, own):
        colors = {
            "hull": pal.hull if own else pal.other,
            "deck": pal.deck if own else pal.other_deck,
            "house": pal.house if own else pal.other,
            "cockpit": pal.house if own else pal.other,
            "glass": pal.glass if own else pal.other_edge,
            "net": rgba("#ffffff", 0.35),
        }
        edge = pal.hull_edge if own else pal.other_edge
        for path, key, w in self.parts:
            snap.append_fill(path, FILL, colors[key])
            if w:
                snap.append_stroke(path, stroke(w), edge)
        if self.boom:
            snap.append_stroke(self.boom, stroke(0.13), edge)
            snap.append_fill(self.mast, FILL, edge)


def arrow(snap, x, y, dx, dy, color, width):
    ln = math.hypot(dx, dy)
    ux, uy = dx / ln, dy / ln
    head = min(ln * 0.5, width * 3.2)
    b = Gsk.PathBuilder()
    b.move_to(x, y)
    b.line_to(x + dx - ux * head * 0.8, y + dy - uy * head * 0.8)
    snap.append_stroke(b.to_path(), stroke(width, cap=Gsk.LineCap.BUTT), color)
    hx, hy = x + dx, y + dy
    snap.append_fill(polygon([
        (hx, hy),
        (hx - ux * head - uy * head * 0.55, hy - uy * head + ux * head * 0.55),
        (hx - ux * head + uy * head * 0.55, hy - uy * head - ux * head * 0.55)]), FILL, color)
