# SPDX-License-Identifier: GPL-3.0-or-later
"""The page with the harbour and the controls."""
import copy
import math

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from .controls import Lever, ThrusterPad, Wheel, WindGauge
from .draw import FORCES
from .i18n import _
from .mapview import MapView
from .setup import (conditions_rows, current_boat, current_rotation, save_conditions,
                    saved_conditions)
from .sim import KN, RUDDER_MAX, Simulation
from .sound import EngineSound

FORCE_NAMES = {"thrust": _("Thrust"), "walk": _("Prop walk"), "rudder": _("Rudder"),
               "wind": _("Wind"), "thruster": _("Thruster")}


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


class SimPage(Adw.NavigationPage):
    __gtype_name__ = "HafenkinoSimPage"

    def __init__(self, exercise, settings):
        boat = current_boat(settings)
        super().__init__(title=exercise.name, can_pop=False)
        self.exercise, self.settings, self.boat = exercise, settings, boat
        _i, rot_name, self.spins = current_rotation(settings, boat)
        own = settings["own_conditions"]
        cond = copy.copy(exercise.conditions) if own else saved_conditions(settings)
        self.sim = Simulation(boat, exercise.build(boat), cond, self.spins,
                              settings.thruster(boat, "bow"), settings.thruster(boat, "stern"))
        self.sound = EngineSound(boat, settings["sound"])
        self.map = MapView(self.sim, settings["forces"], settings["heading_up"])
        self.map.connect("ticked", self._ticked)
        self.map.connect("view-moved", lambda _m, moved: self.recenter.set_visible(moved))
        self.map.connect("line-failed", lambda *_a: self.toast(_("Too far away for a line")))
        self._keys = set()

        self._actions()
        self.toasts = Adw.ToastOverlay()
        view = Adw.ToolbarView(content=self._layouts())
        view.add_top_bar(self._header())
        self.toasts.set_child(view)

        # On a phone held sideways the controls move to both sides of the map.
        self.bin = Adw.BreakpointBin(child=self.toasts)
        self.bin.set_size_request(320, 280)
        wide = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-height: 500px"))
        wide.add_setter(self.multi, "layout-name", "landscape")
        self.bin.add_breakpoint(wide)
        self.set_child(self.bin)

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key, True)
        keys.connect("key-released", self._key, False)
        self.add_controller(keys)
        self.connect("hiding", lambda *_a: self._set_paused(True))
        self.connect("hidden", lambda *_a: self.sound.close())
        self._refresh()

    # --- Building -----------------------------------------------------------
    def _actions(self):
        group = Gio.SimpleActionGroup()

        def add(name, fn, state=None):
            if state is None:
                a = Gio.SimpleAction.new(name, None)
                a.connect("activate", lambda *_a: fn())
            else:
                a = Gio.SimpleAction.new_stateful(name, None, GLib.Variant("b", state))
                a.connect("change-state", lambda act, v: (act.set_state(v), fn(v.get_boolean())))
            group.add_action(a)
        add("tips", self._show_tips)
        add("conditions", self._show_conditions)
        add("restart", self.restart)
        add("pause", lambda: self._set_paused(not self.map.paused))
        add("recenter", self.map.recenter)
        add("forces", self._set_forces, self.settings["forces"])
        add("heading-up", self._set_heading_up, self.settings["heading_up"])
        add("sound", self._set_sound, self.settings["sound"] and self.sound.available)
        group.lookup_action("sound").set_enabled(self.sound.available)
        self.actions = group
        self.insert_action_group("sim", group)

    def _header(self):
        bar = Adw.HeaderBar(title_widget=Adw.WindowTitle(title=self.exercise.name, subtitle=self.boat.name))
        # The page cannot be swiped away by accident, so it brings its own back button.
        bar.pack_start(Gtk.Button(icon_name="go-previous-symbolic", tooltip_text=_("Back to the Exercises"),
                                  action_name="navigation.pop"))
        menu = Gio.Menu()
        a, b, c = Gio.Menu(), Gio.Menu(), Gio.Menu()
        a.append(_("How to Do It"), "sim.tips")
        a.append(_("Wind and Current"), "sim.conditions")
        b.append(_("Show Forces"), "sim.forces")
        b.append(_("Turn Map With Boat"), "sim.heading-up")
        c.append(_("Keyboard Shortcuts"), "app.shortcuts")
        for m in (a, b, c):
            menu.append_section(None, m)
        bar.pack_end(Gtk.MenuButton(icon_name="view-more-symbolic", menu_model=menu,
                                    tooltip_text=_("Menu"), primary=True))
        bar.pack_end(Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text=_("Start Over"),
                                action_name="sim.restart"))
        self.pause = Gtk.Button(icon_name="media-playback-pause-symbolic", tooltip_text=_("Pause"),
                                action_name="sim.pause")
        bar.pack_end(self.pause)
        return bar

    def _layouts(self):
        # Map with the instruments on top
        over = Gtk.Overlay(child=self.map, hexpand=True, vexpand=True)
        self.speed = Gtk.Label(xalign=0, css_classes=["title-3", "numeric"])
        self.detail = Gtk.Label(xalign=0, css_classes=["caption", "numeric"])
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.START,
                       valign=Gtk.Align.START, css_classes=["readout"], can_target=False)
        info.append(self.speed)
        info.append(self.detail)
        over.add_overlay(info)
        self.wind = WindGauge()
        self.wind.set_halign(Gtk.Align.END)
        self.wind.set_valign(Gtk.Align.START)
        self.wind.set_margin_top(10)
        self.wind.set_margin_end(10)
        self.wind.add_css_class("gauge")
        over.add_overlay(self.wind)
        self.speaker = Gtk.Button(halign=Gtk.Align.END, valign=Gtk.Align.START, margin_top=98,
                                  margin_end=28, css_classes=["osd", "circular"],
                                  action_name="sim.sound", visible=self.sound.available)
        over.add_overlay(self.speaker)
        self._show_sound(self.settings["sound"])
        self.legend = Gtk.Label(halign=Gtk.Align.START, valign=Gtk.Align.END, xalign=0, wrap=True,
                                css_classes=["readout", "legend", "caption"], can_target=False)
        over.add_overlay(self.legend)
        self.recenter = Gtk.Button(icon_name="find-location-symbolic", halign=Gtk.Align.END,
                                   valign=Gtk.Align.END, css_classes=["osd", "circular"],
                                   margin_end=12, margin_bottom=12, visible=False,
                                   tooltip_text=_("Follow the Boat"), action_name="sim.recenter")
        over.add_overlay(self.recenter)
        self.goal = Gtk.Label(label=self.exercise.goal, wrap=True, justify=Gtk.Justification.CENTER,
                              max_width_chars=34, halign=Gtk.Align.CENTER, valign=Gtk.Align.END,
                              css_classes=["readout", "goal"], can_target=False)
        over.add_overlay(self.goal)
        over.add_overlay(self._result_card())
        self.legend.set_visible(False)
        Adw.StyleManager.get_default().connect("notify::dark", self._draw_legend)

        # Wheel and thrusters
        helm = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True, vexpand=True,
                       valign=Gtk.Align.FILL)
        self.pads = {}
        for key, label, t in (("bow", _("Bow"), self.sim.bow), ("stern", _("Stern"), self.sim.stern)):
            if t:
                self.pads[key] = ThrusterPad(label, t)
        self.wheel = Wheel(lambda v: self._steer(v))
        self.wheel.set_vexpand(True)
        if "bow" in self.pads:
            helm.append(self.pads["bow"])
        helm.append(self.wheel)
        if "stern" in self.pads:
            helm.append(self.pads["stern"])

        # Engine levers
        engine = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        row = Gtk.Box(spacing=6, vexpand=True, homogeneous=True)
        self.levers = []
        self.link = None
        names = [_("Port engine"), _("Starboard engine")] if self.boat.twin else [_("Engine")]
        for i, name in enumerate(names):
            lv = Lever(name, lambda v, i=i: self._throttle(i, v))
            self.levers.append(lv)
            row.append(lv)
        engine.append(row)
        if self.boat.twin:
            self.link = Gtk.ToggleButton(label=_("Link"), tooltip_text=_("Move Both Levers Together"))
            engine.append(self.link)

        # The same three parts in an upright and a sideways arrangement
        self.multi = Adw.MultiLayoutView()
        for name in ("portrait", "landscape"):
            slots = {k: Adw.LayoutSlot.new(k) for k in ("map", "helm", "engine")}
            if name == "portrait":
                outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                panel = Gtk.Box(spacing=12, margin_start=12, margin_end=12, margin_top=10, margin_bottom=10)
                panel.set_size_request(-1, 196)
                slots["helm"].set_hexpand(True)
                panel.append(slots["helm"])
                panel.append(slots["engine"])
                outer.append(slots["map"])
                panel.set_vexpand(False)
                outer.append(Adw.Clamp(child=panel, maximum_size=620, vexpand=False))
            else:
                outer = Gtk.Box()
                for k in ("helm", "map", "engine"):
                    if k != "map":
                        slots[k].set_margin_start(10)
                        slots[k].set_margin_end(10)
                        slots[k].set_margin_top(8)
                        slots[k].set_margin_bottom(8)
                    outer.append(slots[k])
                slots["helm"].set_size_request(200, -1)
                slots["helm"].set_hexpand(False)
            slots["map"].set_hexpand(True)
            slots["map"].set_vexpand(True)
            layout = Adw.Layout.new(outer)
            layout.set_name(name)
            self.multi.add_layout(layout)
        helm.set_hexpand(False)
        self.multi.set_child("map", over)
        self.multi.set_child("helm", helm)
        self.multi.set_child("engine", engine)
        self.multi.set_layout_name("portrait")
        for lv, e in zip(self.levers, self.sim.engines):
            lv.engine = e
        return self.multi

    # --- Controls -----------------------------------------------------------
    def _begin_sailing(self):
        if self.goal.get_visible():
            self.goal.set_visible(False)
            self._draw_legend()

    def _steer(self, v):
        self.sim.wheel = v
        self._begin_sailing()

    def _throttle(self, i, v):
        self.sim.engines[i].lever = v
        if self.link and self.link.get_active():
            other = self.levers[1 - i]
            other.set_value(v, False)
            self.sim.engines[1 - i].lever = other.value
        self._begin_sailing()

    def _key(self, _c, val, _code, state, down):
        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):
            return False
        name = Gdk.keyval_name(val).lower()
        if name in ("a", "d", "q", "e"):
            pad = self.pads.get("bow" if name in "ad" else "stern")
            d = -1 if name in "aq" else 1
            if pad and (down or pad.thruster.command == d):
                pad.press(d if down else 0)
            return bool(pad)
        if not down:
            return False
        if name in ("left", "right"):
            self.wheel.set_value(round(self.wheel.value * 7 + (1 if name == "right" else -1)) / 7)
        elif name in ("up", "down", "w", "s", "i", "k"):
            step = 0.1 if name in ("up", "w", "i") else -0.1
            for i, lv in enumerate(self.levers):
                if name in ("up", "down") or (i == 0) == (name in "ws"):
                    lv.set_value(round(lv.value * 10 + step * 10) / 10)
        elif name == "home":
            self.wheel.set_value(0)
        elif name == "n":
            for lv in self.levers:
                lv.set_value(0)
        elif name in ("plus", "minus", "equal", "kp_add", "kp_subtract"):
            self.map.zoom_by(0.83 if "minus" in name or "sub" in name else 1.2)
        elif name == "m":
            self.actions.activate_action("sound", None)
        elif name == "p":
            self._set_paused(not self.map.paused)
        elif name == "r":
            self.restart()
        else:
            return False
        return True

    def restart(self):
        self.result.set_visible(False)
        self.map.restart()
        self.wheel.set_value(0, False)
        for lv, e in zip(self.levers, self.sim.engines):
            lv.set_value(0, False)
            lv.engine = e
        self.goal.set_visible(True)
        self.legend.set_visible(False)
        self._set_paused(False)
        self._refresh()

    def _set_paused(self, on):
        if not on:
            self.result.set_visible(False)
        self.map.paused = on
        if on:
            self.sound.pause()
        self.pause.set_icon_name("media-playback-start-symbolic" if on else "media-playback-pause-symbolic")
        self.pause.set_tooltip_text(_("Continue") if on else _("Pause"))

    def _set_forces(self, on):
        self.settings["forces"] = self.map.forces = on
        self._draw_legend()

    def _set_sound(self, on):
        self.settings["sound"] = on
        self.sound.set_on(on)
        self._show_sound(on)

    def _show_sound(self, on):
        self.speaker.set_icon_name("audio-volume-high-symbolic" if on else "audio-volume-muted-symbolic")
        self.speaker.set_tooltip_text(_("Turn Engine Sound Off") if on else _("Turn Engine Sound On"))

    def _set_heading_up(self, on):
        self.settings["heading_up"] = self.map.heading_up = on

    # --- Instruments --------------------------------------------------------
    def _draw_legend(self, *_a):
        dark = Adw.StyleManager.get_default().get_dark()
        kinds = [k for k in FORCES if k != "thruster" or self.pads]
        self.legend.set_markup("  ".join(
            f'<span foreground="{FORCES[k][1 if dark else 0]}">●</span>\u00a0'
            + GLib.markup_escape_text(FORCE_NAMES[k]).replace(" ", "\u00a0")
            for k in kinds))
        self.legend.set_visible(self.map.forces and not self.goal.get_visible()
                                and not self.result.get_visible())

    def _refresh(self):
        s = self.sim
        gx, gy = s.ground_velocity()
        (fx, fy), (sx, sy) = s.axes()
        ahead, side = (gx * fx + gy * fy) / KN, (gx * sx + gy * sy) / KN
        if abs(ahead) < 0.05:
            self.speed.set_label(_("0.0 kn"))
        else:
            self.speed.set_label((_("{v} kn ahead") if ahead > 0 else _("{v} kn astern")).format(
                v=f"{abs(ahead):.1f}"))
        drift = "" if abs(side) < 0.1 else (
            _(" · {v} kn to starboard") if side > 0 else _(" · {v} kn to port")).format(v=f"{abs(side):.1f}")
        self.detail.set_label(f"{round(math.degrees(s.psi)) % 360:03d}°{drift}")
        kn, frm = s.wind_now()
        turn = math.degrees(self.map.rot)
        self.wind.show_flows(kn, frm + turn, s.cond.current, s.cond.current_to + turn)

    def _ticked(self, _m):
        s = self.sim
        self.sound.update(s.engines)
        self._refresh()
        shown = s.rudder / RUDDER_MAX
        if abs(shown - self.wheel.actual) > 0.004:
            self.wheel.actual = shown
            self.wheel.queue_draw()
        for lv in self.levers:
            if abs(lv.engine.n - lv.engine.lever) > 0.01 or lv.engine.n:
                lv.queue_draw()
        for p in self.pads.values():
            if p.thruster.heat:
                p.queue_draw()
        if self.goal.get_visible() and s.time > 6:
            self._begin_sailing()
        if self.goal.get_visible() and any(t and t.command for t in (s.bow, s.stern)):
            self._begin_sailing()
        while s.events:
            kind, value = s.events.pop(0)
            if kind == "bump":
                self.toast(_("Hard contact at {v} kn").format(v=f"{value:.1f}"))
            elif kind == "tripped":
                self.toast(_("Thruster overheated. It needs a minute to cool down."))
            elif kind == "done":
                self._finished()

    def toast(self, text):
        self.toasts.dismiss_all()
        self.toasts.add_toast(Adw.Toast(title=text, timeout=2))

    # --- Dialogs ------------------------------------------------------------
    def _finished(self):
        s = self.sim
        self._set_paused(True)
        stars = s.stars()
        better = self.settings.record(self.exercise.id, self.boat.id, stars, s.time)
        if s.bumps:
            worst = f"{s.worst / KN:.1f}"
            what = (_("One hard contact, at {v} kn.") if s.bumps == 1 else
                    _("{n} hard contacts, the worst at {v} kn.")).format(n=s.bumps, v=worst)
        elif s.touches:
            what = _("Only gentle contact with the fenders.")
        else:
            what = _("You touched nothing.")
        body = _("Time {t}.").format(t=clock(s.time)) + " " + what
        if better:
            body += "\n" + _("Your best result with this boat.")
        self.stars.set_label("★" * stars + "☆" * (3 - stars))
        self.verdict.set_label(body)
        self.goal.set_visible(False)
        self.legend.set_visible(False)
        self.result.set_visible(True)
        # The boat may still be under way with fingers on the screen: ignore the first moment.
        self.answers.set_sensitive(False)
        GLib.timeout_add(800, lambda: self.answers.set_sensitive(True))

    def _result_card(self):
        """Result shown on the map, never on top of the wheel, lever or thrusters."""
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.CENTER,
                       valign=Gtk.Align.END, visible=False, css_classes=["result"])
        self.stars = Gtk.Label(css_classes=["title-1"])
        self.verdict = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=32)
        self.answers = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER, margin_top=4)

        def choose(answer):
            card.set_visible(False)
            if answer == "again":
                self.restart()
            elif answer == "leave":
                self.activate_action("navigation.pop", None)
            else:
                self._set_paused(False)
                self._draw_legend()
        for key, label in (("leave", _("Exercises")), ("stay", _("Keep Going")), ("again", _("Again"))):
            b = Gtk.Button(label=label)
            if key == "again":
                b.add_css_class("suggested-action")
            b.connect("clicked", lambda _b, key=key: choose(key))
            self.answers.append(b)
        for w in (self.stars, self.verdict, self.answers):
            card.append(w)
        self.result = card
        return card

    def _dialog(self, title, child, done=None):
        """Dialog that pauses the boat while it is open."""
        was = self.map.paused
        self._set_paused(True)
        view = Adw.ToolbarView(content=child)
        view.add_top_bar(Adw.HeaderBar())
        d = Adw.Dialog(title=title, child=view, content_width=420, follows_content_size=False)
        d.set_content_height(560)

        def closed(*_a):
            if done:
                done()
            self._set_paused(was)
        d.connect("closed", closed)
        d.present(self)

    def _show_tips(self):
        page = Adw.PreferencesPage()
        intro = Adw.PreferencesGroup(title=_("Goal"), description=self.exercise.goal)
        page.add(intro)
        group = Adw.PreferencesGroup(title=_("With This Boat"))
        for t in self.exercise.tips(self.boat, self.spins[0]):
            group.add(Adw.ActionRow(title=t, use_markup=False))
        page.add(group)
        lines = Adw.PreferencesGroup(title=_("Mooring Lines"))
        for t in (_("Tap a highlighted bollard to lead a line to the nearest cleat. Tap it again to let go."),
                  _("For a spring, drag from the cleat you want to the bollard.")):
            lines.add(Adw.ActionRow(title=t, use_markup=False))
        page.add(lines)
        self._dialog(_("How to Do It"), page)

    def _show_conditions(self):
        c = self.sim.cond
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(description=_("Changes apply to this run straight away."))
        changed = []
        for r in conditions_rows(c, lambda: changed.append(1)):
            group.add(r)
        page.add(group)

        def done():
            if changed and not self.settings["own_conditions"]:
                save_conditions(self.settings, c)
            self._refresh()
        self._dialog(_("Wind and Current"), page, done)
