"""Turns two tracked hands into a cursor position and held actions. No camera or Windows code here.

Positions are mirrored (your right hand has the larger x), y grows downward, and
both axes are in picture heights. Distances are measured in palm lengths, so the
settings work at any distance from the camera.
"""
import math
from dataclasses import dataclass, field

from engine import OneEuro

HOLD_STILL = 1.2     # seconds both hands must be still to set their middle positions
STILL = 0.35         # palm lengths a hand may drift during that time
GRACE = 0.15         # a hand missing for less than this is a tracking blink
RESET_AFTER = 2.0    # both hands gone this long: find the middle positions again
FINGERS = ("index", "middle")
PUSHES = ("left", "right", "up", "down")


@dataclass
class Hand:
    x: float
    y: float
    size: float  # palm length in the picture
    pinch: dict  # finger -> distance from thumb tip, in palm lengths
    label: str = ""  # which hand the tracker thinks it is: "l" or "r"


@dataclass
class State:
    mode: str = "starting"  # starting, active
    cursor: tuple = None  # 0..1 across and down the screen; None = leave the mouse alone
    held: set = field(default_factory=set)  # names from FINGERS and PUSHES
    message: str = ""
    progress: float = 0.0


def assign(found, last):
    """Decide which hand is which. last: {side: Hand} seen very recently."""
    found = list(found)
    if len(found) == 2:
        a, b = sorted(found, key=lambda h: h.x)
        if math.hypot(a.x - b.x, a.y - b.y) > 0.6 * max(a.size, b.size):
            return {"l": a, "r": b}
        found = [a]  # the same hand, found twice
    if not found:
        return {}
    hand = found[0]
    gap = {side: math.hypot(hand.x - h.x, hand.y - h.y) / h.size for side, h in last.items()}
    side = min(gap, key=gap.get) if gap else None
    if side is None or gap[side] > 1.5:
        side = hand.label or ("r" if hand.x > 0.9 else "l")
    return {side: hand}


class Controller:
    def __init__(self, cfg, aspect, screen_aspect=16 / 9):
        self.cur, self.left = cfg["cursor"], cfg["left_hand"]
        self.aspect, self.screen_aspect = aspect, screen_aspect
        self.last, self.seen = {}, {}
        self.cursor = None
        self.last_t = None
        self._restart()

    def _restart(self):
        self.mode, self.centre, self.samples = "starting", {}, []
        self.filters = None
        self.finger = self.pushed = None
        self.ready = False  # the left hand must be in the middle before it can push

    def update(self, now, found):
        dt = max(1e-3, now - self.last_t) if self.last_t is not None else 1 / 30
        self.last_t = now
        recent = {s: h for s, h in self.last.items() if now - self.seen[s] < 0.5}
        hands = assign(found, recent)
        for side, hand in hands.items():
            self.last[side], self.seen[side] = hand, now
        if self.mode == "starting":
            return self._start(now, hands)
        if now - max(self.seen.values()) > RESET_AFTER:
            self._restart()
            return self._start(now, hands)
        cursor = self._aim(hands["r"], dt) if "r" in hands else None
        held = self._left(now, hands.get("l"))
        missing = [n for s, n in (("r", "right"), ("l", "left")) if now - self.seen[s] > 0.5]
        return State("active", cursor, held, f"Can't see your {' or '.join(missing)} hand" if missing else "")

    def _start(self, now, hands):
        if len(hands) < 2:
            self.samples = []
            return State(message="Hold up both hands")
        for side, name in (("l", "left"), ("r", "right")):
            if problem := self._too_close(side, name, hands[side]):
                self.samples = []
                return State(message=problem)
        self.samples.append((now, hands))
        first = self.samples[0][1]
        if any(math.hypot(hands[s].x - first[s].x, hands[s].y - first[s].y) > STILL * first[s].size
               for s in "lr"):
            self.samples = [(now, hands)]
        progress = (now - self.samples[0][0]) / HOLD_STILL
        if progress < 1:
            return State(message="Keep both hands still", progress=progress)
        n = len(self.samples)
        self.centre = {s: tuple(sum(getattr(h[s], k) for _, h in self.samples) / n for k in ("x", "y", "size"))
                       for s in "lr"}
        self.mode, self.samples = "active", []
        return State("active", message="Ready")

    def _too_close(self, side, name, hand):
        """Would this hand leave the picture before reaching the end of its movement?"""
        across = (self.cur["reach"] if side == "r" else self.left["push"]) * hand.size
        down = across / self.screen_aspect if side == "r" else across
        edge = 0.5 * hand.size  # enough of the hand must stay visible to be tracked
        if across + edge > self.aspect / 2 or down + edge > 0.5:
            return "Move further from the camera"
        if hand.x - across < edge or hand.x + across > self.aspect - edge:
            return f"Move your {name} hand closer to the middle"
        if hand.y - down < edge:
            return f"Lower your {name} hand a little"
        if hand.y + down > 1 - edge:
            return f"Raise your {name} hand a little"
        return ""

    def _aim(self, hand, dt):
        cx, cy, size = self.centre["r"]
        across = 2 * self.cur["reach"] * size
        x = 0.5 + (hand.x - cx) / across
        y = 0.5 + (hand.y - cy) / across * self.screen_aspect
        # Clamped before smoothing, so coming back from beyond the edge is instant.
        x, y = min(1.0, max(0.0, x)), min(1.0, max(0.0, y))
        if self.filters is None:
            self.filters = [OneEuro(self.cur["smooth"], self.cur["follow"]) for _ in range(2)]
        self.cursor = self.filters[0](x, dt), self.filters[1](y, dt)
        return self.cursor

    def _left(self, now, hand):
        if hand is None:
            if now - self.seen["l"] > GRACE:
                self.finger = self.pushed = None
                self.ready = False
        else:
            self._pinch(hand)
            self._push(hand)
        return {name for name in (self.finger, self.pushed) if name}

    def _pinch(self, hand):
        if self.finger:
            if hand.pinch[self.finger] > self.left["let_go"]:
                self.finger = None
        else:
            nearest = min(FINGERS, key=hand.pinch.get)
            if hand.pinch[nearest] < self.left["touch"]:
                self.finger = nearest

    def _push(self, hand):
        cx, cy, size = self.centre["l"]
        dx, dy = (hand.x - cx) / size, (hand.y - cy) / size
        distance = max(abs(dx), abs(dy))
        if distance < self.left["push_back"]:
            self.pushed, self.ready = None, True
        elif self.ready and distance > self.left["push"]:
            self.ready = False  # one press per push
            self.pushed = (("right" if dx > 0 else "left") if abs(dx) > abs(dy)
                           else ("down" if dy > 0 else "up"))
