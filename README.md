<p align="center">
  <img src="data/icons/hicolor/scalable/apps/io.github.woidboy.Hafenkino.svg" width="128" alt="Hafenkino icon: a yacht moored to a quay, seen from above">
</p>

# Hafenkino

A harbour manoeuvre trainer for Linux phones and desktops, written with GTK 4 and
libadwaita for GNOME 51. *Hafenkino*, "harbour cinema", is what German sailors call
the show when a docking manoeuvre goes wrong in front of the whole marina. Here you
can rehearse without an audience.

<p align="center">
  <img src="data/screenshots/box.png" width="200" alt="Turning into a box berth, with arrows for the forces on the boat">
  <img src="data/screenshots/spring.png" width="200" alt="Steaming into a spring to swing the stern off the quay">
  <img src="data/screenshots/catamaran.png" width="200" alt="Turning a catamaran on the spot with one engine ahead and one astern">
  <img src="data/screenshots/start.png" width="200" alt="Choosing a boat and an exercise">
</p>

## Features

- **Five boats:** fin-keel yacht, long-keel classic, twin-rudder cruiser, catamaran
  and twin-screw motor yacht
- **Propellers:** right- or left-handed; boats with two engines can have them turning
  outward, inward or both the same way
- **Prop walk and prop wash:** going astern pulls the stern to one side, and a burst
  ahead on the rudder turns the boat even without way on. With twin rudders the wash
  misses the blades, as it does on the real thing
- **Bow and stern thrusters** for every boat. They fade as the boat gathers way, and
  overheat if you hold them too long
- **Wind, gusts and current**, suggested for each exercise or set by hand
- **Mooring lines and springs** that you can steam into
- **Engine sound** that follows the revs, with a clunk when the gear engages. With two
  engines, port and starboard come from the left and the right
- **Force arrows** for thrust, prop walk, rudder, wind and thrusters
- **Seven exercises**, sized to the chosen boat, with tips that adapt to its propeller:
  open water, alongside, box berth, finger pontoon, stern-to mooring, tight turn and
  leaving on a spring
- Works upright, sideways and on the desktop, in light and dark style

## Controls

| | Touch | Keyboard |
| --- | --- | --- |
| Engine | Drag the lever; `N` is neutral | Up / Down for all engines, W / S port, I / K starboard, N neutral |
| Rudder | Drag sideways, it stays where you leave it; double-tap for amidships | Left / Right, Home for amidships |
| Thrusters | Hold the left or right half | A / D bow, Q / E stern |
| Mooring lines | Tap a highlighted bollard to attach or let go; drag from a cleat to a bollard for a spring | |
| Map | Drag, pinch | + / - |
| Exercise | Header bar | P pause, R start over |
| Engine sound | Speaker button on the map, or the switch on the start page | M on or off |

The red bar at the stern is the rudder blade. In the round gauge, the black arrow and
number are the wind and the turquoise ones the current, both in knots.

## Build and run with Flatpak

```sh
flatpak install flathub org.gnome.Sdk//51 org.gnome.Platform//51
flatpak-builder --user --install --force-clean _build build-aux/flatpak/io.github.woidboy.Hafenkino.yml
flatpak run io.github.woidboy.Hafenkino
```

To build an aarch64 bundle for a phone on an x86_64 machine, install
`qemu-user-static` and add `--arch=aarch64`. Then make a single-file bundle:

```sh
flatpak-builder --arch=aarch64 --repo=repo --force-clean _build-arm build-aux/flatpak/io.github.woidboy.Hafenkino.yml
flatpak build-bundle --arch=aarch64 --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo \
  repo hafenkino-aarch64.flatpak io.github.woidboy.Hafenkino
```

The GitHub Actions workflow in `.github/workflows/flatpak.yml` runs the physics tests
and builds the bundles for phones (aarch64) and PCs (x86_64) on every push, and uploads
them as artifacts.

## Develop without Flatpak

Requires Python 3, PyGObject, GTK 4 and libadwaita 1.8 or newer. The engine sound also
needs GStreamer with its base and good plugins; without them the app is silent. Nothing needs
compiling, so the app runs straight from the source folder:

```sh
cd src
python3 -m hafenkino
```

To install it:

```sh
meson setup _build --prefix="$PWD/_install"
meson install -C _build
XDG_DATA_DIRS="$PWD/_install/share:$XDG_DATA_DIRS" _install/bin/hafenkino
```

Physics tests: `python3 -m unittest discover tests`. They need nothing but Python, and
print speeds, turning circles and drift for every boat.

## Layout

| File | Purpose |
| --- | --- |
| `src/hafenkino/sim.py` | The physics: hull, keel, rudder, propellers, wind, contacts, lines. No GTK in here |
| `src/hafenkino/boats.py` | The boats, each one a block of numbers |
| `src/hafenkino/scenarios.py` | Harbours, goals, tips and suggested wind |
| `src/hafenkino/mapview.py` | The harbour from above, camera, touch on the map |
| `src/hafenkino/controls.py` | Lever, wheel, thruster pad, wind and current gauge |
| `src/hafenkino/sound.py` | Engine sound, made from the shaft speed and played with GStreamer |
| `src/hafenkino/simpage.py`, `window.py` | Exercise page and start page |
| `tests/test_physics.py` | Checks that the boats behave as seamanship books say |
| `build-aux/flatpak/` | Flatpak manifest (GNOME 51 runtime) |
| `build-aux/release-notes.py` | Turns the release entry in the metainfo file into the text of the GitHub release |

## Making a release

1. Set the new version in `meson.build`.
2. Add a `<release>` entry with the changes to `data/io.github.woidboy.Hafenkino.metainfo.xml`.
   It becomes the text of the GitHub release.
3. Commit, then tag and push:

```sh
git tag -a v0.2.0 -m "Hafenkino 0.2.0"
git push origin main v0.2.0
```

The workflow then builds both bundles and publishes the release. It stops if the tag, the
version in `meson.build` and the release entry don't match.

## Adding your own boat

Copy a block in `src/hafenkino/boats.py` and adjust length, beam, mass, thrust, prop
walk (`walk`), prop wash on the rudder (`wash`), rudder area and windage. The harbours
adapt to its size.

## How realistic is it?

The model is simplified, and its values are plausible for each type of boat, not
measured on a real one. Use it to learn the principles, then try your own boat with
room to spare.

## Credits

Hafenkino was developed with the help of
[Claude](https://claude.ai), an AI assistant by [Anthropic](https://www.anthropic.com):
from the physics model and the interface to the icon, the tests and the Flatpak
packaging.

## License

GPL-3.0-or-later
