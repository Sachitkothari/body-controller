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
PAUSE_HOLD = 1.0     # seconds to hold the pause touch
RESET_HOLD = 5.0     # keep holding this long to find new middle positions
LEVEL_WAIT = 5.0     # seconds to choose which ability to level up
TAP, GAP = 0.08, 0.03  # seconds a key is down, and that Ctrl is down before and after it
FINGERS = {"l": ("index", "middle", "ring"), "r": ("index", "middle", "ring")}
CLEARLY = 0.08       # palm lengths
PUSHES = ("left", "up", "right", "down")
SETS = ("abilities", "more_abilities", "items", "more_items")


@dataclass
class Hand:
    x: float
    y: float
    size: float  # palm length in the picture
    pinch: dict  # finger -> distance from thumb tip to fingertip, in palm lengths
    label: str = ""  # which hand the tracker thinks it is: "l" or "r"


@dataclass
class State:
    mode: str = "starting"  # starting, active, paused
    cursor: tuple = None  # 0..1 across and down the screen; None = leave the mouse alone
    actions: set = field(default_factory=set)  # clicks and keys that are down now
    pushed: str = ""  # what the left hand is pushed out to, for showing on screen
    levelling: bool = False  # the next ability push levels it up
    chosen: str = "abilities"  # which of SETS a push would use now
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


class Thumb:
    """Which fingertip the thumb is touching, if any. Reacts to the very first picture of a tap."""

    def __init__(self, fingers, cfg):
        self.fingers, self.cfg = fingers, cfg
        self.held = None

    def reset(self):
        self.held = None

    def update(self, pinch):
        # Fingertips sit close together, so a neighbour must be clearly nearer to win:
        # the ring finger over a click, and any finger over the one already held.
        favourite = self.held or min(("index", "middle"), key=pinch.get)
        name = min(self.fingers, key=lambda f: pinch[f] - (CLEARLY if f == favourite else 0))
        if pinch[name] < self.cfg["touch"]:
            self.held = name
        elif self.held and pinch[self.held] > self.cfg["let_go"]:
            self.held = None


class Sides:
    """Remembers which hand is which from one picture to the next."""

    def __init__(self):
        self.last, self.seen = {}, {}

    def update(self, now, found):
        hands = assign(found, {s: h for s, h in self.last.items() if now - self.seen[s] < 0.5})
        for side, hand in hands.items():
            self.last[side], self.seen[side] = hand, now
        return hands


class Controller:
    def __init__(self, cfg, aspect, screen_aspect=16 / 9):
        self.cfg, self.cur, self.pushes = cfg, cfg["cursor"], cfg["pushes"]
        self.aspect, self.screen_aspect = aspect, screen_aspect
        self.thumbs = {side: Thumb(FINGERS[side], cfg["taps"]) for side in "lr"}
        self.sides = Sides()
        self.last_t = None
        self.pause_since, self.pause_step = None, 0
        self._restart()

    def _restart(self):
        self.mode, self.centre, self.samples = "starting", {}, []
        self.filters = None
        self._let_go()

    def _let_go(self):
        self.pushed = ""  # the action chosen by the current push
        self.keys = []  # what to send, one step at a time: [keys down, for how long]
        self.key_since = 0.0
        self.level_until = 0.0
        self.ready = False  # the left hand must be in the middle before it can push
        for thumb in self.thumbs.values():
            thumb.reset()

    def update(self, now, found):
        dt = max(1e-3, now - self.last_t) if self.last_t is not None else 1 / 30
        self.last_t = now
        hands, seen = self.sides.update(now, found), self.sides.seen
        if self.mode == "starting":
            return self._start(now, hands)
        for side, thumb in self.thumbs.items():
            if side in hands:
                thumb.update(hands[side].pinch)
            elif now - seen[side] > GRACE:
                thumb.reset()
        progress = self._pause(now)
        if self.mode == "starting":
            return self._start(now, hands)
        if self.mode == "paused":
            return State("paused", message="Paused. Hold right thumb + ring finger", progress=progress)
        chosen = self._chosen()
        if "l" in hands:
            self._push(now, hands["l"], chosen)
        elif now - seen["l"] > GRACE:
            self.pushed, self.ready = "", False
        actions = {self.cfg["clicks"].get(self.thumbs["l"].held, "")} - {""} | self._keys_down(now)
        cursor = self._aim(hands["r"], dt) if "r" in hands else None
        missing = [n for s, n in (("r", "right"), ("l", "left")) if now - seen[s] > 0.5]
        levelling = now < self.level_until
        message = (f"Can't see your {' or '.join(missing)} hand" if missing else
                   "Level up: push to an ability" if levelling else "")
        return State("active", cursor, actions, self.pushed, levelling, chosen, message, progress)

    def _pause(self, now):
        """Right thumb held on the ring fingertip pauses or continues. Returns how far along that is."""
        if self.thumbs["r"].held != "ring":
            self.pause_since, self.pause_step = None, 0
            return 0.0
        if self.pause_since is None:
            self.pause_since = now
        held = now - self.pause_since
        if self.pause_step == 0 and held >= PAUSE_HOLD:
            self.pause_step = 1
            self.mode = "active" if self.mode == "paused" else "paused"
            self._let_go()
            self.ready = False
        elif self.pause_step == 1 and held >= RESET_HOLD:
            self.pause_step = 2
            self._restart()
        return min(1.0, held / (RESET_HOLD if self.pause_step else PAUSE_HOLD))

    def _keys_down(self, now):
        """Each step lasts for at least one picture, so a game can't miss it."""
        if self.keys and now - self.key_since >= self.keys[0][1]:
            self.keys.pop(0)
            self.key_since = now
        return set(self.keys[0][0]) if self.keys else set()

    def _chosen(self):
        if self.thumbs["l"].held == "ring":
            return "more_abilities"
        return {"index": "items", "middle": "more_items"}.get(self.thumbs["r"].held, "abilities")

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
        across = (self.cur["reach"] if side == "r" else self.pushes["push"]) * hand.size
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
        return self.filters[0](x, dt), self.filters[1](y, dt)

    def _push(self, now, hand, chosen):
        cx, cy, size = self.centre["l"]
        dx, dy = (hand.x - cx) / size, (hand.y - cy) / size
        distance = max(abs(dx), abs(dy))
        if distance < self.pushes["push_back"]:
            self.pushed, self.ready = "", True
        elif self.ready and distance > self.pushes["push"]:
            self.ready = False  # one press per push, even if the thumb moves afterwards
            way = ("right" if dx > 0 else "left") if abs(dx) > abs(dy) else ("down" if dy > 0 else "up")
            self.pushed = key = self.cfg[chosen][way]
            if key == "ctrl":  # goes with the next ability instead of being pressed alone
                self.level_until = now + LEVEL_WAIT
            elif key:
                # A quick tap, not a hold, so clicks work normally while the hand is still out.
                self.keys = [({key}, TAP)]
                if now < self.level_until and chosen in ("abilities", "more_abilities"):
                    self.keys = [({"ctrl"}, GAP), ({"ctrl", key}, TAP), ({"ctrl"}, GAP)]
                    self.level_until = 0.0
                self.key_since = now
