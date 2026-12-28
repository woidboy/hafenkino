#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Print the GitHub release notes for a tag, taken from the metainfo file.

Usage: python3 build-aux/release-notes.py v0.1.0
"""
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP_ID = "io.github.woidboy.Hafenkino"
INSTALL = f"""
## Install

Download the bundle for your device: `hafenkino-aarch64.flatpak` for phones,
`hafenkino-x86_64.flatpak` for PCs. Then:

```sh
flatpak install --user ./hafenkino-aarch64.flatpak
flatpak run {APP_ID}
```

It needs the GNOME 51 runtime, which Flatpak downloads from Flathub if it is missing."""


def text(node):
    return " ".join("".join(node.itertext()).split())


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    version = sys.argv[1].removeprefix("v")
    meson = re.search(r"^\s*version: '([^']+)'", (ROOT / "meson.build").read_text(), re.M).group(1)
    if meson != version:
        sys.exit(f"The tag says {version}, but meson.build says {meson}.")
    tree = ET.parse(ROOT / "data" / f"{APP_ID}.metainfo.xml")
    release = tree.find(f"releases/release[@version='{version}']")
    if release is None:
        sys.exit(f"The metainfo file has no release entry for {version}.")
    for node in release.findall("description/*"):
        if node.tag == "p":
            print(text(node) + "\n")
        else:
            for item in node:
                print("- " + text(item))
            print()
    print(INSTALL.strip())


if __name__ == "__main__":
    main()
