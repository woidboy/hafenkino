# SPDX-License-Identifier: GPL-3.0-or-later
"""Main window and start page."""
from gi.repository import Adw, Gio, Gtk

from .boats import BOATS, rotations
from .draw import BoatArt, Palette, pt
from .i18n import _
from .scenarios import EXERCISES
from .setup import (combo, conditions_rows, current_boat, current_rotation, save_conditions,
                    saved_conditions)
from .simpage import SimPage, clock


class BoatPicture(Gtk.Widget):
    """The chosen boat from above, bow to the right."""
    __gtype_name__ = "HafenkinoBoatPicture"

    def __init__(self):
        super().__init__(accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.set_size_request(-1, 116)
        self.art = None

    def show_boat(self, b):
        self.art = BoatArt(b.length, b.beam, b.style)
        self.queue_draw()

    def do_snapshot(self, snap):
        if not self.art:
            return
        w, h = self.get_width(), self.get_height()
        k = min((w - 32) / 13, (h - 16) / 6.8)
        snap.translate(pt(w / 2, h / 2))
        snap.rotate(90)
        snap.scale(k, k)
        self.art.draw(snap, Palette(Adw.StyleManager.get_default().get_dark()), True)


class Window(Adw.ApplicationWindow):
    __gtype_name__ = "HafenkinoWindow"

    def __init__(self, settings, **kw):
        super().__init__(title=_("Hafenkino"), default_width=420, default_height=780, **kw)
        self.set_size_request(320, 280)
        self.settings = settings
        self.nav = Adw.NavigationView()
        self.nav.add(self._home())
        self.nav.connect("popped", lambda *_a: self._show_results())
        self.set_content(self.nav)

    def _home(self):
        st = self.settings
        view = Adw.ToolbarView()
        bar = Adw.HeaderBar()
        menu = Gio.Menu()
        menu.append(_("Keyboard Shortcuts"), "app.shortcuts")
        menu.append(_("About Hafenkino"), "app.about")
        bar.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu,
                                    tooltip_text=_("Main Menu"), primary=True))
        view.add_top_bar(bar)
        page = Adw.PreferencesPage()
        view.set_content(page)

        # Boat
        top = Adw.PreferencesGroup()
        self.picture = BoatPicture()
        self.about_boat = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, margin_top=6)
        top.add(self.picture)
        top.add(self.about_boat)
        page.add(top)
        boat_group = Adw.PreferencesGroup()
        self.boat_row = combo(_("Boat"), [b.name for b in BOATS], BOATS.index(current_boat(st)),
                              use_subtitle=True)
        self.boat_row.connect("notify::selected", self._boat_changed)
        boat_group.add(self.boat_row)
        self.spin_row = Adw.ComboRow(title=_("Propeller"), use_subtitle=True)
        self.spin_row.connect("notify::selected", self._spin_changed)
        boat_group.add(self.spin_row)
        prop_hint = Adw.ActionRow(css_classes=["dimmed"])
        boat_group.add(prop_hint)
        self.bow_row = Adw.SwitchRow(title=_("Bow Thruster"))
        self.stern_row = Adw.SwitchRow(title=_("Stern Thruster"))
        for end, row in (("bow", self.bow_row), ("stern", self.stern_row)):
            row.connect("notify::active", lambda r, _p, end=end: self._loading or
                        st.set_thruster(current_boat(st), end, r.get_active()))
            boat_group.add(row)
        page.add(boat_group)
        self.prop_hint = prop_hint

        # Exercises
        group = Adw.PreferencesGroup(title=_("Exercises"))
        self.rows = {}
        for ex in EXERCISES:
            row = Adw.ActionRow(title=ex.name, subtitle=ex.summary, activatable=True)
            result = Gtk.Label(css_classes=["caption", "dimmed", "numeric"], justify=Gtk.Justification.RIGHT)
            row.add_suffix(result)
            row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
            row.connect("activated", lambda _r, ex=ex: self.nav.push(SimPage(ex, st)))
            group.add(row)
            self.rows[ex.id] = result
        page.add(group)

        # Sound
        sg = Adw.PreferencesGroup()
        self.sound_row = Adw.SwitchRow(title=_("Engine Sound"), active=st["sound"])
        self.sound_row.connect("notify::active", lambda r, _p: st.__setitem__("sound", r.get_active()))
        sg.add(self.sound_row)

        # Conditions
        cond = saved_conditions(st)
        cg = Adw.PreferencesGroup(title=_("Wind and Current"))
        own = Adw.SwitchRow(title=_("Suggested for Each Exercise"), active=st["own_conditions"])
        cg.add(own)
        rows = conditions_rows(cond, lambda: save_conditions(st, cond))
        for r in rows:
            cg.add(r)

        def toggle(*_a):
            st["own_conditions"] = own.get_active()
            for r in rows:
                r.set_visible(not own.get_active())
        own.connect("notify::active", toggle)
        for r in rows:
            r.set_visible(not own.get_active())
        page.add(cg)
        page.add(sg)

        self._loading = False
        self._boat_changed()
        return Adw.NavigationPage(title=_("Hafenkino"), child=view, tag="home")

    def _boat_changed(self, *_a):
        st, boat = self.settings, BOATS[self.boat_row.get_selected()]
        if st["boat"] != boat.id:
            st["boat"] = boat.id
        self._loading = True
        self.about_boat.set_label(boat.summary)
        self.picture.show_boat(boat)
        self.spin_row.set_title(_("Propellers") if boat.twin else _("Propeller"))
        self.spin_row.set_model(Gtk.StringList.new([r[1] for r in rotations(boat)]))
        self.spin_row.set_selected(current_rotation(st, boat)[0])
        self.bow_row.set_active(st.thruster(boat, "bow"))
        self.stern_row.set_active(st.thruster(boat, "stern"))
        self._loading = False
        self._spin_changed()
        self._show_results()

    def _spin_changed(self, *_a):
        if self._loading:
            return
        boat = current_boat(self.settings)
        rid = rotations(boat)[self.spin_row.get_selected()][0]
        self.settings["spin_twin" if boat.twin else "spin_single"] = rid
        hint = {
            "right": _("Going astern pulls the stern to port"),
            "left": _("Going astern pulls the stern to starboard"),
            "outward": _("Helps when turning on the spot"),
            "inward": _("Works against turning on the spot"),
            "both-right": _("Stern goes to port with both astern"),
            "both-left": _("Stern goes to starboard with both astern"),
        }[rid]
        self.prop_hint.set_title(hint)

    def _show_results(self):
        self.sound_row.set_active(self.settings["sound"])     # may have changed during the exercise
        boat = current_boat(self.settings)
        for eid, label in self.rows.items():
            best = self.settings.best(eid, boat.id)
            label.set_label("★" * best[0] + "\n" + clock(best[1]) if best else "")
            label.set_visible(bool(best))
