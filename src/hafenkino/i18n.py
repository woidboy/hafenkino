# SPDX-License-Identifier: GPL-3.0-or-later
"""Translation hook: every visible string goes through _()."""
import gettext
import os

DOMAIN = "hafenkino"
_ = gettext.translation(DOMAIN, os.environ.get("HAFENKINO_LOCALEDIR"), fallback=True).gettext
