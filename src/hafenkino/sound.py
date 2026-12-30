# SPDX-License-Identifier: GPL-3.0-or-later
"""Engine sound: a diesel whose pitch and loudness follow the shaft speed.

The sound is made here, not recorded. Every firing of a cylinder is the same short
knock; the faster the engine turns, the closer the knocks move together. One engine
cycle per speed step is prepared in advance, so while the engine runs Python only
hands ready-made pieces of sound to GStreamer.

Without GStreamer the app simply stays silent. Diesel itself does not need it, which
keeps it testable.
"""
import atexit
import math
import random
import threading
import time
from array import array

RATE = 22050
IDLE = 0.35                    # shaft speed when idling in gear, as in sim.Engine
STEPS = 28                     # speed steps between idling in gear and full power
VARIANTS = 3                   # slightly different cycles, so that it does not buzz


class Diesel:
    """Sound of one engine as 16-bit samples. Step 0 is neutral, STEPS full power."""

    # Frequency, decay time and strength of the tones in one firing
    TONES = ((37, 0.072, 0.4), (64, 0.054, 0.7), (100, 0.038, 0.8), (160, 0.029, 1.0),
             (234, 0.022, 1.1), (328, 0.014, 0.8))
    BASS = 0.055               # filter that splits off what is below some 200 Hz
    DULL = 0.07                # how much of the noise is left above some 250 Hz

    def __init__(self, cylinders=3, idle=520, full=1520, detune=1.0, seed=1):
        self.cylinders, self.idle, self.full, self.detune = cylinders, idle, full, detune
        self.rng = random.Random(seed)
        self.even = [1.0] + [self.rng.uniform(0.62, 0.92) for _ in range(cylinders - 1)]
        self.cycles = {}
        self.lock = threading.Lock()
        # One firing: a deep thump, and just enough above it for a phone speaker, which
        # has no bass. From the slow rhythm of the overtones the ear fills in the rest.
        self.knock = []
        low = 0.0
        for i in range(int(0.25 * RATE)):
            t = i / RATE
            v = sum(a * math.exp(-t / d) * math.sin(2 * math.pi * f * t) for f, d, a in self.TONES)
            low += self.DULL * (self.rng.uniform(-1, 1) - low)
            v += 1.2 * math.exp(-t / 0.018) * low
            self.knock.append(v * min(1.0, t / 0.003))
        self.clunk = [9000 * math.exp(-i / RATE / 0.030) * (
            math.sin(2 * math.pi * 75 * i / RATE) + 0.5 * math.sin(2 * math.pi * 240 * i / RATE))
            for i in range(int(0.09 * RATE))]

    @staticmethod
    def step(n, gear):
        """Speed step for a shaft speed n (-1 to 1)."""
        if not gear:
            return 0
        return 1 + round(max(0.0, min(1.0, (abs(n) - IDLE) / (1 - IDLE))) * (STEPS - 1))

    def rpm(self, step):
        return self.idle + (self.full - self.idle) * max(0, step - 1) / (STEPS - 1)

    def cycle(self, step, variant=0):
        """One four-stroke cycle (two turns) that joins up with itself."""
        key = step, variant % VARIANTS
        with self.lock:
            if key not in self.cycles:
                self.cycles[key] = self._make(step)
            return self.cycles[key]

    def _make(self, step):
        power = max(0, step - 1) / (STEPS - 1)
        n = int(RATE * 120 / (self.rpm(step) * self.detune))
        out = [0.0] * n
        for c in range(self.cylinders):
            at = int(n * c / self.cylinders)
            gain = self.even[c] * self.rng.uniform(0.93, 1.05)
            for i, v in enumerate(self.knock):
                out[(at + i) % n] += gain * v
        # The propeller adds a rush of water once the engine is in gear.
        rush, low = (0.10 + 0.70 * power) if step else 0.0, 0.0
        for i, v in enumerate(out):
            low += self.DULL * (self.rng.uniform(-1, 1) - low)
            out[i] = math.tanh(0.55 * v + rush * low)
        # Thumps and tones add up differently at every speed: set the loudness outright. It is
        # measured above some 200 Hz, because a phone plays hardly anything below; otherwise
        # full power could sound quieter than half.
        bass = 0.0
        for v in out:                         # one round for the filter to settle
            bass += self.BASS * (v - bass)
        heard = 0.0
        for v in out:
            bass += self.BASS * (v - bass)
            heard += (v - bass) ** 2
        loud = (0.07 if step == 0 else 0.08 * 2.6 ** power) / math.sqrt(heard / n)
        return array("h", (int(32000 * math.tanh(loud * v)) for v in out))

    def prepare(self):
        for variant in range(VARIANTS):
            for step in range(STEPS + 1):
                self.cycle(step, variant)


class Voice:
    """Plays one engine. GStreamer asks for more sound from its own thread."""
    SINKS = ("pulsesink buffer-time=90000 latency-time=15000", "autoaudiosink")

    def __init__(self, gst, diesel, side):
        self.gst, self.diesel = gst, diesel
        self.step = self.gear = self.count = self.pos = 0
        self.clunk = False
        self.alive = 0.0
        self.pipe = None
        for sink in self.SINKS:
            try:
                self.pipe = gst.parse_launch(
                    "appsrc name=src format=time is-live=false max-bytes=2000 "
                    f"caps=audio/x-raw,format=S16LE,rate={RATE},channels=1,layout=interleaved "
                    f"! audioconvert ! audioresample ! audiopanorama panorama={side} ! {sink}")
                break
            except Exception:                 # that output is not installed
                continue
        if self.pipe is None:
            raise RuntimeError("no audio output")
        self.pipe.get_by_name("src").connect("need-data", self._feed)

    def update(self, engine):
        self.alive = time.monotonic()
        if engine.gear != self.gear:
            self.gear = engine.gear
            self.clunk = bool(self.gear)
        self.step = Diesel.step(engine.n, engine.gear)

    def _feed(self, src, _length):
        # When the picture stands still (screen off, window hidden) the clock of the
        # simulation stops, and so does the engine.
        if time.monotonic() - self.alive > 0.7:
            data = array("h", bytes(2 * (RATE // 20)))
        else:
            # One firing at a time, so that a new speed is heard at once.
            d = self.diesel
            turn, c = divmod(self.count, d.cylinders)
            data = d.cycle(self.step, turn)
            data = data[len(data) * c // d.cylinders:len(data) * (c + 1) // d.cylinders]
            self.count += 1
            if self.clunk:
                self.clunk = False
                data = array("h", data)
                for i in range(min(len(data), len(self.diesel.clunk))):
                    data[i] = int(max(-32767, min(32767, data[i] + self.diesel.clunk[i])))
        buf = self.gst.Buffer.new_wrapped(data.tobytes())
        buf.pts = self.pos * self.gst.SECOND // RATE
        self.pos += len(data)
        buf.duration = self.pos * self.gst.SECOND // RATE - buf.pts
        src.emit("push-buffer", buf)


class EngineSound:
    """All engines of a boat. Does nothing when there is no way to play sound."""

    def __init__(self, boat, on=True):
        self.voices = []
        self.on, self.running = on, False
        self.available = False
        try:
            import gi
            gi.require_version("Gst", "1.0")
            from gi.repository import Gst
            Gst.init(None)
            for i in range(len(boat.props)):
                diesel = Diesel(boat.cylinders, *boat.revs, detune=1 + 0.017 * i, seed=i + 1)
                side = 0.0 if not boat.twin else (-0.7, 0.7)[i]
                self.voices.append(Voice(Gst, diesel, side))
        except Exception as e:                # no GStreamer, or a part of it is missing
            print("Engine sound is not available:", e)
            self.voices = []
            return
        self.gst = Gst
        self.available = True
        atexit.register(self.close)           # quitting with the engine running
        threading.Thread(target=self._prepare, daemon=True).start()

    def _prepare(self):
        for v in self.voices:
            v.diesel.prepare()

    def update(self, engines):
        for v, e in zip(self.voices, engines):
            v.update(e)
        if self.on and not self.running:
            self._state(True)

    def _state(self, running):
        self.running = running
        for v in self.voices:
            v.alive = time.monotonic()
            v.pipe.set_state(self.gst.State.PLAYING if running else self.gst.State.PAUSED)

    def pause(self):
        if self.running:
            self._state(False)

    def set_on(self, on):
        self.on = on
        if not on:
            self.pause()

    def close(self):
        atexit.unregister(self.close)
        for v in self.voices:
            v.pipe.set_state(self.gst.State.NULL)
        self.voices, self.running = [], False
