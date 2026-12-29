# SPDX-License-Identifier: GPL-3.0-or-later
"""Small key file in the user's config directory: setup and best results."""
import os

from gi.repository import GLib

DEFAULTS = {
    "boat": "fin", "spin_single": "right", "spin_twin": "outward",
    "own_conditions": True, "wind": 8.0, "wind_from": 270.0, "gusts": 0.3,
    "current": 0.0, "current_to": 90.0,
    "forces": True, "heading_up": False, "sound": True,
}


class Settings:
    def __init__(self, path=None):
        self.path = path or os.path.join(GLib.get_user_config_dir(), "hafenkino", "settings.ini")
        self.file = GLib.KeyFile()
        try:
            self.file.load_from_file(self.path, GLib.KeyFileFlags.NONE)
        except GLib.Error:
            pass

    def _get(self, group, key, default):
        try:
            raw = self.file.get_string(group, key)
            if isinstance(default, bool):
                return raw == "true"
            return type(default)(raw)
        except (GLib.Error, ValueError):
            return default

    def _set(self, group, key, value):
        self.file.set_string(group, key, str(value).lower() if isinstance(value, bool) else str(value))
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            self.file.save_to_file(self.path)
        except (OSError, GLib.Error) as e:
            print("Could not save settings:", e)

    def __getitem__(self, key):
        return self._get("setup", key, DEFAULTS[key])

    def __setitem__(self, key, value):
        self._set("setup", key, value)

    def thruster(self, boat, end):
        return self._get("setup", f"{end}_{boat.id}", boat.has_bow if end == "bow" else False)

    def set_thruster(self, boat, end, on):
        self._set("setup", f"{end}_{boat.id}", on)

    def best(self, exercise, boat):
        """(stars, seconds) or None."""
        stars = self._get("results", f"{exercise}_{boat}_stars", 0)
        return (stars, self._get("results", f"{exercise}_{boat}_time", 0.0)) if stars else None

    def record(self, exercise, boat, stars, seconds):
        """Store the result if it beats the old one; returns True then."""
        old = self.best(exercise, boat)
        if old and (old[0], -old[1]) >= (stars, -seconds):
            return False
        self._set("results", f"{exercise}_{boat}_stars", stars)
        self._set("results", f"{exercise}_{boat}_time", round(seconds, 1))
        return True
