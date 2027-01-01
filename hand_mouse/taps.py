"""Thumb taps, recognised by comparing your thumb with examples you taught the app.

A thumb position is (x, y, z) in palm lengths, measured relative to the palm
itself, so it stays the same whichever way the hand points.
"""
import json
import math
from statistics import fmean, median

FINGERS = {"l": ("index", "middle", "ring"), "r": ("index", "middle")}
GET_READY, RECORD, MIN_SAMPLES = 2.5, 1.5, 15
LET_GO = 0.12  # extra movement needed to release, so a tap doesn't flicker
APART = 3.0    # taught positions closer than this are too alike to tell apart
NAMES = {"l": "LEFT", "r": "RIGHT"}


def distance(a, b, scale):
    return math.dist([v / s for v, s in zip(a, scale)], [v / s for v, s in zip(b, scale)])


class Thumb:
    def __init__(self, taught, cfg):
        self.scale = taught["scale"]
        self.places = {name: place for name, place in taught.items() if name not in ("scale", "relaxed")}
        self.relaxed = taught["relaxed"]
        self.ease, self.settle = cfg["ease"], cfg["settle"]
        self.reset()

    def reset(self):
        self.held = self.maybe = None
        self.since = 0.0

    def _share(self, name, thumb):
        """0 = exactly on this finger, 1 = exactly relaxed."""
        near = distance(thumb, self.places[name], self.scale)
        return near / (near + distance(thumb, self.relaxed, self.scale) + 1e-9)

    def update(self, now, thumb):
        if self.held:
            if self._share(self.held, thumb) > self.ease + LET_GO:
                self.held = self.maybe = None
            return self.held
        name = min(self.places, key=lambda n: distance(thumb, self.places[n], self.scale))
        if self._share(name, thumb) > self.ease:
            self.maybe = None
        elif name != self.maybe:  # may be just passing over on the way to another finger
            self.maybe, self.since = name, now
        elif now - self.since >= self.settle:
            self.held = name
        return self.held


class Teacher:
    """Asks for each tap in turn and remembers where your thumb was."""

    def __init__(self):
        self.taught, self.problem = {}, ""
        self._hand("l")

    def _hand(self, side):
        self.side, self.steps = side, ("relaxed",) + FINGERS[side]
        self.records = {}
        self._next()

    def _next(self):
        self.ready_for, self.samples, self.last = 0.0, [], None

    @property
    def done(self):
        return self.side is None

    @property
    def text(self):
        if self.done:
            return "All done!"
        step = self.steps[len(self.records)]
        return f"{NAMES[self.side]} hand: " + (
            "relax, thumb away from your fingers" if step == "relaxed"
            else f"rest your thumb at the base of your {step.upper()} finger")

    @property
    def progress(self):
        return 0.0 if self.done or not self.samples else min(1.0, (self.last - self.samples[0][0]) / RECORD)

    def update(self, now, hands):
        """hands: {side: thumb position} for the hands in view."""
        if self.done:
            return
        if self.side not in hands:
            # Start this step again, so a half-seen tap is never learned. Brief blinks are fine.
            if self.last is not None and now - self.last > 0.3:
                self._next()
            return
        if self.last is not None:
            self.ready_for += now - self.last
        self.last = now
        if self.ready_for < GET_READY:
            return
        self.samples.append((now, hands[self.side]))
        if self.progress < 1 or len(self.samples) < MIN_SAMPLES:
            return
        self.records[self.steps[len(self.records)]] = [thumb for _, thumb in self.samples]
        self._next()
        if len(self.records) == len(self.steps):
            self._finish_hand()

    def _finish_hand(self):
        places = {n: [median(axis) for axis in zip(*rows)] for n, rows in self.records.items()}
        # Directions where your thumb wobbles more count for less.
        scale = [max(0.04, math.sqrt(fmean((row[i] - places[n][i]) ** 2
                                           for n, rows in self.records.items() for row in rows)))
                 for i in range(3)]
        names = list(places)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                if distance(places[a], places[b], scale) < APART:
                    self.problem = f"'{a}' and '{b}' looked too alike. Let's try that hand again."
                    self._hand(self.side)
                    return
        self.problem = ""
        self.taught[self.side] = {"scale": scale, **places}
        if self.side == "l":
            self._hand("r")
        else:
            self.side = None


def load(path):
    """What you taught the app, or None if that hasn't happened yet."""
    try:
        taught = json.loads(path.read_text(encoding="utf-8"))
        for side, fingers in FINGERS.items():
            for name in ("scale", "relaxed") + fingers:
                if len([float(v) for v in taught[side][name]]) != 3:
                    return None
        return taught
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save(path, taught):
    path.write_text(json.dumps(taught, indent=1), encoding="utf-8")
