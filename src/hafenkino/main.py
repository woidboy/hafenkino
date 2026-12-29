# SPDX-License-Identifier: GPL-3.0-or-later
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, Gtk  # noqa: E402

from . import APP_ID                           # noqa: E402
from .i18n import _                            # noqa: E402
from .settings import Settings                 # noqa: E402

CSS = """
.readout {
  margin: 10px; padding: 6px 12px; border-radius: 12px;
  background: alpha(var(--window-bg-color), 0.85); color: var(--window-fg-color);
}
.readout.legend { padding: 6px 9px; }
.readout.goal { margin-bottom: 14px; padding: 10px 16px; }
.result {
  margin: 10px; padding: 12px 14px 14px; border-radius: 18px;
  background: var(--window-bg-color); color: var(--window-fg-color);
  box-shadow: 0 2px 10px alpha(black, 0.3);
}
.result button { padding: 8px 11px; }
.gauge {
  border-radius: 99px;
  background: alpha(var(--window-bg-color), 0.85); color: var(--window-fg-color);
}
"""


class App(Adw.Application):
    def __init__(self, version="git"):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.version = version
        for name, fn in (("about", self._about), ("shortcuts", self._shortcuts), ("quit", self.quit)):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda *_a, fn=fn: fn())
            self.add_action(a)
        self.set_accels_for_action("app.quit", ["<Control>q"])
        self.set_accels_for_action("app.shortcuts", ["<Control>question"])

    def do_startup(self):
        Adw.Application.do_startup(self)
        css = Gtk.CssProvider()
        css.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def do_activate(self):
        from .window import Window
        win = self.get_active_window() or Window(Settings(), application=self)
        win.present()

    def _about(self):
        Adw.AboutDialog(
            application_name=_("Hafenkino"), application_icon=APP_ID,
            developer_name="woidboy", version=self.version,
            comments=_("Rehearse harbour manoeuvres under engine, without an audience. The boats are simplified models: "
                       "use them to learn the principles, then try your own boat with room to spare."),
            website="https://github.com/woidboy/hafenkino",
            issue_url="https://github.com/woidboy/hafenkino/issues",
            license_type=Gtk.License.GPL_3_0,
        ).present(self.get_active_window())

    def _shortcuts(self):
        d = Adw.ShortcutsDialog()
        for title, items in (
            (_("Boat"), ((_("Rudder"), "Left Right"), (_("Rudder amidships"), "Home"),
                         (_("Engine, or both engines"), "Up Down"), (_("Port engine"), "w s"),
                         (_("Starboard engine"), "i k"), (_("Neutral"), "n"),
                         (_("Bow thruster"), "a d"), (_("Stern thruster"), "q e"))),
            (_("Exercise"), ((_("Pause"), "p"), (_("Start over"), "r"), (_("Engine sound"), "m"), (_("Zoom"), "plus minus"))),
            (_("General"), ((_("Keyboard shortcuts"), "<Control>question"), (_("Quit"), "<Control>q"))),
        ):
            sec = Adw.ShortcutsSection.new(title)
            for name, keys in items:
                sec.add(Adw.ShortcutsItem.new(name, keys))
            d.add(sec)
        d.present(self.get_active_window())


def main(version="git"):
    return App(version).run(sys.argv)
