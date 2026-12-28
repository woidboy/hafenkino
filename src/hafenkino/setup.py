# SPDX-License-Identifier: GPL-3.0-or-later
"""Rows for boat and conditions, shared by the start page and the in-game dialog."""
from gi.repository import Adw, Gtk

from .boats import BOATS, BY_ID, rotations
from .i18n import _
from .sim import Conditions

DIRECTIONS = [_("North"), _("North-east"), _("East"), _("South-east"),
              _("South"), _("South-west"), _("West"), _("North-west")]


def spin(title, subtitle, lo, hi, step, value, digits=0):
    row = Adw.SpinRow(title=title, subtitle=subtitle, digits=digits,
                      adjustment=Gtk.Adjustment(lower=lo, upper=hi, step_increment=step,
                                                page_increment=step * 5, value=value))
    return row


def combo(title, names, selected, use_subtitle=False):
    row = Adw.ComboRow(title=title, use_subtitle=use_subtitle, model=Gtk.StringList.new(names))
    row.set_selected(selected)
    return row


def conditions_rows(cond, changed):
    """Rows bound to a Conditions object. changed() runs after every edit."""
    wind = spin(_("Wind"), _("Knots"), 0, 35, 1, cond.wind)
    frm = combo(_("Wind From"), DIRECTIONS, round(cond.wind_from / 45) % 8)
    gust = Adw.SwitchRow(title=_("Gusts and Shifts"), active=cond.gusts > 0)
    cur = spin(_("Current"), _("Knots"), 0, 3, 0.1, cond.current, 1)
    to = combo(_("Current Sets Towards"), DIRECTIONS, round(cond.current_to / 45) % 8)

    def edit(*_a):
        cond.wind, cond.current = wind.get_value(), round(cur.get_value(), 1)
        cond.gusts = 0.4 if gust.get_active() else 0.0
        # A suggested direction such as 200 degrees stays exact until the row is changed.
        for row, name in ((frm, "wind_from"), (to, "current_to")):
            if round(getattr(cond, name) / 45) % 8 != row.get_selected():
                setattr(cond, name, row.get_selected() * 45.0)
        changed()
    wind.connect("notify::value", edit)
    cur.connect("notify::value", edit)
    gust.connect("notify::active", edit)
    frm.connect("notify::selected", edit)
    to.connect("notify::selected", edit)
    return [wind, frm, gust, cur, to]


def saved_conditions(st):
    return Conditions(st["wind"], st["wind_from"], st["gusts"], st["current"], st["current_to"])


def save_conditions(st, c):
    for k in ("wind", "wind_from", "gusts", "current", "current_to"):
        st[k] = getattr(c, k)


def current_boat(st):
    return BY_ID.get(st["boat"], BOATS[0])


def current_rotation(st, boat):
    """(index, label, spin per propeller) of the chosen rotation."""
    key = st["spin_twin" if boat.twin else "spin_single"]
    rows = rotations(boat)
    for i, (rid, name, spins) in enumerate(rows):
        if rid == key:
            return i, name, spins
    return 0, rows[0][1], rows[0][2]
