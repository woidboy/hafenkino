# SPDX-License-Identifier: GPL-3.0-or-later
"""Boat definitions.

Body axes: x forward, y to starboard, origin amidships. SI units throughout.
The numbers are plausible values for the type, not measurements of one model.
"""
from dataclasses import dataclass

from .i18n import _


@dataclass(frozen=True)
class Boat:
    id: str
    name: str
    summary: str
    length: float
    beam: float
    mass: float
    style: str                 # sail | cat | motor: outline and drawing
    # Underwater hull
    canoe_draft: float         # depth of the hull body without keel
    hulls: int
    keels: tuple               # (x, area) of each lateral foil
    drag: float                # N per (m/s)^2 going ahead
    hull_speed: float          # m/s
    # Propulsion
    props: tuple               # (x, y) of each propeller
    thrust: float              # N per propeller, full ahead, boat stopped
    astern: float              # astern thrust as a share of ahead thrust
    walk: float                # prop walk force astern, share of thrust
    prop_area: float
    # Steering
    rudders: tuple             # (x, y)
    rudder_area: float         # each
    wash: float                # share of the slipstream that hits the rudder
    rudder_astern: float       # rudder effectiveness when going astern
    # Windage
    wind_side: float           # m^2 including drag coefficient
    wind_front: float
    wind_x: float              # centre of windage, ahead of midships
    # Thrusters
    thruster: float            # N
    has_bow: bool = False      # fitted by default
    # Engine sound
    cylinders: int = 3
    revs: tuple = (520, 1520)  # rpm at idle and full power; low, for a deep sound

    @property
    def twin(self):
        return len(self.props) == 2


BOATS = [
    Boat("fin", _("Fin-keel yacht, 34 ft"),
         _("Single rudder behind a shaft-driven propeller"),
         10.3, 3.4, 6000, "sail", 0.55, 1, ((0.15, 1.5),), 70, 3.4,
         ((-3.3, 0.0),), 3000, 0.60, 0.20, 0.14,
         ((-4.4, 0.0),), 0.60, 0.42, 0.65,
         11, 5, 0.75, 550),
    Boat("long", _("Long-keel classic, 31 ft"),
         _("Strong prop walk, hardly steers astern"),
         9.5, 2.9, 6500, "sail", 0.6, 1, ((1.0, 1.2), (-0.8, 1.7), (-2.4, 1.7)), 80, 3.2,
         ((-3.5, 0.0),), 2600, 0.55, 0.30, 0.13,
         ((-3.9, 0.0),), 0.65, 0.42, 0.35,
         9, 4.5, 0.6, 450, cylinders=2, revs=(420, 1280)),
    Boat("twinrudder", _("Twin-rudder cruiser, 40 ft"),
         _("Saildrive between two rudders, so no prop wash to steer with"),
         12.3, 4.2, 9500, "sail", 0.55, 1, ((0.2, 1.9),), 90, 3.7,
         ((-1.8, 0.0),), 4000, 0.60, 0.06, 0.17,
         ((-5.4, -1.25), (-5.4, 1.25)), 0.46, 0.0, 0.65,
         15, 7, 0.9, 800, True),
    Boat("cat", _("Catamaran, 40 ft"),
         _("Two engines set wide apart, a lot of windage"),
         11.7, 6.6, 10000, "cat", 0.6, 2, ((-0.4, 1.4), (-0.4, 1.4)), 130, 3.9,
         ((-4.3, -2.65), (-4.3, 2.65)), 2300, 0.60, 0.08, 0.14,
         ((-5.0, -2.65), (-5.0, 2.65)), 0.42, 0.12, 0.6,
         26, 15, 0.45, 800),
    Boat("motor", _("Twin-screw motor yacht, 39 ft"),
         _("Shaft drives close together, small rudders, no keel"),
         11.9, 4.0, 11000, "motor", 0.75, 1, ((-0.5, 0.5),), 110, 4.5,
         ((-4.0, -0.95), (-4.0, 0.95)), 4500, 0.65, 0.14, 0.2,
         ((-4.9, -0.95), (-4.9, 0.95)), 0.20, 0.35, 0.5,
         23, 11, 0.8, 900, True, cylinders=6, revs=(360, 1080)),
]
BY_ID = {b.id: b for b in BOATS}

# Direction of rotation seen from astern when driving ahead: +1 = clockwise.
SINGLE_ROTATIONS = [("right", _("Right-handed"), (1,)), ("left", _("Left-handed"), (-1,))]
TWIN_ROTATIONS = [
    ("outward", _("Outward-turning pair"), (-1, 1)),
    ("inward", _("Inward-turning pair"), (1, -1)),
    ("both-right", _("Both right-handed"), (1, 1)),
    ("both-left", _("Both left-handed"), (-1, -1)),
]


def rotations(boat):
    return TWIN_ROTATIONS if boat.twin else SINGLE_ROTATIONS


def outline(length, beam, style):
    """Convex deck outline as (x forward, y starboard) points, bow first, clockwise."""
    h, b = length / 2, beam / 2
    side = {
        "sail": [(1.0, 0.03), (0.86, 0.27), (0.68, 0.53), (0.45, 0.77), (0.18, 0.94),
                 (-0.1, 1.0), (-0.45, 0.97), (-0.75, 0.88), (-1.0, 0.75)],
        "motor": [(1.0, 0.05), (0.9, 0.36), (0.75, 0.62), (0.55, 0.84), (0.3, 0.97),
                  (0.0, 1.0), (-0.4, 1.0), (-0.75, 0.97), (-1.0, 0.92)],
        "cat": [(1.0, 0.78), (0.93, 0.88), (0.75, 0.96), (0.4, 1.0), (0.0, 1.0),
                (-0.4, 1.0), (-0.75, 0.98), (-1.0, 0.94)],
    }[style]
    star = [(x * h, y * b) for x, y in side]
    return star + [(x, -y) for x, y in reversed(star)]


def cleats(boat):
    """Mooring cleats: bow, midships and stern on both sides."""
    out = []
    for name, x, frac in (("bow", 0.80, 0.86 if boat.style == "cat" else 0.30),
                          ("mid", 0.05, 0.97), ("stern", -0.93, 0.74)):
        for s in (-1, 1):
            out.append((name, x * boat.length / 2, s * frac * boat.beam / 2))
    return out
