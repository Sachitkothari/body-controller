"""Turns body landmarks into controller state. No camera or driver code here.

Coordinates are mirrored (your right hand has the larger x), y grows downward,
and both axes use the same scale. Distances are measured in shoulder widths, so
the thresholds work at any distance from the camera.
"""
import math
from dataclasses import dataclass, field

POINTS = ("nose", "l_ear", "r_ear", "l_shoulder", "r_shoulder", "l_wrist", "r_wrist",
          "l_index", "r_index", "l_eye", "r_eye",
          "l_knee", "r_knee", "l_ankle", "r_ankle")
BODY = ("nose", "l_shoulder", "r_shoulder")


@dataclass
class Pad:
    buttons: set = field(default_factory=set)  # A B X Y LB RB LT RT START BACK L3 R3 UP DOWN LEFT RIGHT
    left: tuple = (0.0, 0.0)  # x right, y up
    right: tuple = (0.0, 0.0)
    gestures: tuple = ()
    mode: str = "calibrating"
    progress: float = 0.0  # calibration or pause-hold progress, 0..1
    knees_seen: bool = True  # walking in place needs them
    stick_centre: tuple = None  # hand joystick's middle, in picture coordinates
    dpad_centre: tuple = None  # the same for the right hand while it is the D-pad


class OneEuro:
    """Smooths jitter when still, and follows closely when moving fast."""

    def __init__(self, min_cutoff, beta):
        self.min_cutoff, self.beta = min_cutoff, beta
        self.x = None
        self.dx = 0.0

    def __call__(self, x, dt):
        if self.x is None:
            self.x = x
            return x
        self.dx += self._alpha(1.0, dt) * ((x - self.x) / dt - self.dx)
        cutoff = self.min_cutoff + self.beta * abs(self.dx)
        self.x += self._alpha(cutoff, dt) * (x - self.x)
        return self.x

    @staticmethod
    def _alpha(cutoff, dt):
        r = 2 * math.pi * cutoff * dt
        return r / (r + 1)


class Engine:
    def __init__(self, cfg):
        self.move, self.cam = cfg["move"], cfg["camera_look"]
        self.t, self.actions = cfg["tuning"], cfg["actions"]
        self.mode = "calibrating"
        self.home = None  # your chosen joystick centre, relative to the shoulder
        self.centring_since = 0.0
        self.rest_up = None  # height of the resting left hand; higher when sitting
        self._reset_tracking()

    def _reset_tracking(self):
        self.filters = {}
        self.last_t = self.last_seen = None
        self.prev_wrist = {}
        self.zone = {"l": "rest", "r": "rest"}
        self.zone_since = {"l": 0.0, "r": 0.0}
        self.used = {"l": False, "r": False}
        self.started = {}
        self.samples = []
        self.ducking = self.guarding = False
        self.head_since = None
        self.head_done = False
        self.path = []  # recent right-hand positions, relative to the shoulder
        self.swing_at = -9.0
        self.step_side, self.step_at, self.walking = 0, -9.0, False
        self.jumping = False
        self.tilt = None
        self.live = {}  # which stick directions are currently pushed
        self.hand_path = []  # recent left-hand positions, relative to the shoulder
        self.hand_centre = None  # set while the left hand is being a joystick
        self.hand_push = (0.0, 0.0)
        self.hand_seen = -9.0
        self.dpad_path = []
        self.dpad_centre = None  # set while the right hand is the D-pad
        self.dpad = None
        self.layer_used = False
        self.pulses = {}  # buttons sent just after a pose ends

    def recalibrate(self):
        self.mode = "calibrating"
        self._reset_tracking()

    # ---- main entry point ----
    def update(self, now, points):
        """points: {name: (x, y, visibility)}, or None when nobody is seen."""
        if points is None or min(points[n][2] for n in BODY) < self.t["min_visibility"]:
            if self.last_seen is not None and now - self.last_seen > self.t["lost_seconds"]:
                self._reset_tracking()
            # Release everything right away: a stuck button is worse than a gap.
            self.started = {}
            return Pad(mode=self.mode if self.mode == "paused" else "no body")
        dt = max(1e-3, now - self.last_t) if self.last_t is not None else 1 / 30
        self.last_t = self.last_seen = now
        self.dt = dt
        p = self._smooth(points, dt)

        ls, rs = p["l_shoulder"], p["r_shoulder"]
        width = max(1e-3, math.dist(ls, rs))
        mid = ((ls[0] + rs[0]) / 2, (ls[1] + rs[1]) / 2)
        for side in "lr":
            self._update_zone(side, p, points, width, now, dt)

        toggled, hold = self._pause_toggle(now)
        if toggled:
            if self.mode == "active":
                self.mode, self.started = "paused", {}
            else:
                self.mode, self.samples = "calibrating", []
        if self.mode == "paused":
            return Pad(mode="paused", progress=hold)
        if self.mode == "calibrating":
            return self._calibrate(now, mid, width, p, points)
        if self.mode == "centring":
            return self._centre_hand(now, p, points, width)

        self._update_walk(now, p, points, width)
        self._update_hand(now, p, points, width)
        self._update_dpad(now, p, points, width)
        gestures = self._gestures(now, p, width, mid, points)
        pad = Pad(mode="active", gestures=tuple(gestures), progress=hold,
                  knees_seen=self._visible(points, "l_knee", "r_knee"))
        self._press(now, gestures, pad)
        if self.hand_centre:
            pad.stick_centre = (ls[0] - self.hand_centre[0] * width, ls[1] - self.hand_centre[1] * width)
        if self.dpad_centre:
            pad.dpad_centre = (rs[0] + self.dpad_centre[0] * width, rs[1] - self.dpad_centre[1] * width)
        self._sticks(p, width, mid, pad)
        return pad

    # ---- steps ----
    def _smooth(self, points, dt):
        out = {}
        for name in POINTS:
            fast = "wrist" in name or "index" in name
            fx, fy = self.filters.setdefault(name, [
                OneEuro(self.t["wrist_smooth"] if fast else self.t["body_smooth"], self.t["smooth_beta"])
                for _ in range(2)])
            out[name] = (fx(points[name][0], dt), fy(points[name][1], dt))
        return out

    def _update_zone(self, side, p, raw, width, now, dt):
        t, name = self.t, side + "_wrist"
        wrist, shoulder = p[name], p[side + "_shoulder"]
        prev = self.prev_wrist.get(side, wrist)
        self.prev_wrist[side] = wrist
        speed = math.dist(wrist, prev) / dt / width
        up = (shoulder[1] - wrist[1]) / width
        out = (wrist[0] - shoulder[0]) / width * (1 if side == "r" else -1)

        # "By the head" follows the head itself, so it still works when it is tilted.
        # The wrist hangs lower than the hand, so measure from the palm.
        current = self.zone[side]
        joystick = side == "l" and self.hand_centre is not None
        palm = [(a + b) / 2 for a, b in zip(wrist, p[side + "_index"])]
        reach = t["head_reach"] + (t["slack"] if current == "head" and not joystick else 0.0)
        near_head = math.dist(palm, p[side + "_ear"]) / width < reach

        def classify(slack):
            # Slack widens a zone you're already in, so its edges don't flicker.
            if raw[name][2] < t["min_visibility"]:
                return "rest"
            if up > t["up_height"] - slack:
                return "up"
            if out > t["out_reach"] - slack and up > -t["out_drop"] - slack:
                return "out"
            if near_head or (up > t["head_height"] + slack and not joystick):
                return "head"
            if up > -t["raised_drop"] - slack:
                return "raised"
            return "rest"

        new = classify(0.0)
        if new != current and classify(t["slack"]) == current:
            new = current
        # A hand just passing through a zone shouldn't trigger it.
        if new in ("raised", "out") and new != current and speed > t["settle_speed"]:
            new = "rest"
        if new != current:
            self.zone[side], self.zone_since[side], self.used[side] = new, now, False

    def _pause_toggle(self, now):
        if self.dpad_centre or not (self.zone["l"] == self.zone["r"] == "head"):
            self.head_since, self.head_done = None, False
            return False, 0.0
        if self.head_since is None:
            self.head_since = now
        progress = min(1.0, (now - self.head_since) / self.t["pause_hold"])
        if progress >= 1.0 and not self.head_done:
            self.head_done = True
            return True, 1.0
        return False, 0.0 if self.head_done else progress

    def _calibrate(self, now, mid, width, p, raw):
        if self.zone["l"] != "rest" or self.zone["r"] != "rest":
            self.samples = []
            return Pad()
        feet = max(p["l_ankle"][1], p["r_ankle"][1])
        self.samples.append((now, mid[0], mid[1], width, self._yaw(p, width), feet,
                             self._face_drop(p, width), self._face_span(p, width), self._pitch(p, width),
                             (p["l_shoulder"][1] - p["l_wrist"][1]) / width))
        if math.dist(self.samples[0][1:3], mid) > self.t["still_range"] * width:
            self.samples = [self.samples[-1]]
        span = now - self.samples[0][0]
        if span >= self.t["calibrate_seconds"]:
            n = len(self.samples)
            (self.x0, self.y0, self.w0, self.yaw0, self.feet0, self.tilt0, self.span0, self.pitch0,
             self.rest_up) = (sum(s[i] for s in self.samples) / n for i in range(1, 10))
            if not self._visible(raw, "l_wrist"):
                self.rest_up = None
            self.samples, self.mode = [], "active"
            self.ducking = self.guarding = False
            if self.move["style"] == "hand" and self.move["centre_wait"] > 0:
                self.mode, self.centring_since, self.hand_path = "centring", now, []
            return Pad(mode=self.mode)
        return Pad(progress=span / self.t["calibrate_seconds"])

    def _centre_hand(self, now, p, raw, width):
        """Hold the left hand still where the joystick's middle should be."""
        if now - self.centring_since > self.move["centre_wait"]:
            self.mode, self.hand_path = "active", []  # skipped: keep the old or automatic middle
            return Pad(mode="active")
        out = (p["l_shoulder"][0] - p["l_wrist"][0]) / width
        up = (p["l_shoulder"][1] - p["l_wrist"][1]) / width
        if raw["l_wrist"][2] < self.t["min_visibility"] or not (-0.95 < up < 0.2 and -0.6 < out < 0.8):
            self.hand_path = []
            return Pad(mode="centring")
        self.hand_path.append((now, out, up))
        if math.dist(self.hand_path[0][1:], (out, up)) > 0.15:
            self.hand_path = self.hand_path[-1:]
        held = now - self.hand_path[0][0]
        if held < self.move["centre_hold"]:
            return Pad(mode="centring", progress=held / self.move["centre_hold"])
        n = len(self.hand_path)
        self.home = tuple(sum(s[i] for s in self.hand_path) / n for i in (1, 2))
        self.mode, self.hand_path = "active", []
        return Pad(mode="active")

    def _visible(self, raw, *names):
        return all(raw[n][2] >= self.t["min_visibility"] for n in names)

    def _update_walk(self, now, p, raw, width):
        """Walking in place: the knees take turns being the higher one."""
        w = self.move
        if w["style"] not in ("walk", "both") or not self._visible(raw, "l_knee", "r_knee"):
            self.walking = False
            return
        lift = (p["l_knee"][1] - p["r_knee"][1]) / width
        side = (lift > w["knee_lift"]) - (lift < -w["knee_lift"])
        if side and side != self.step_side:
            # The first knee only arms it; the second one starts the walk.
            if self.step_side and now - self.step_at < w["step_timeout"]:
                self.walking = True
            self.step_side, self.step_at = side, now
        if now - self.step_at > w["step_timeout"]:
            self.walking, self.step_side = False, 0
        closer = width / self.w0 - 1
        leaning = w["style"] == "both" and (closer > w["forward_dead"] or closer < -w["back_dead"])
        if self.walking and not leaning:
            # People drift while walking in place, so let the neutral distance follow.
            # Not during a lean, or the lean or step back would cancel itself out.
            self.w0 += 0.03 * (width - self.w0)

    def _update_hand(self, now, p, raw, width):
        """Left hand as a joystick: hold it up in front, then move it from there."""
        h = self.move
        if h["style"] != "hand":
            return
        if raw["l_wrist"][2] < self.t["min_visibility"]:
            # Ride out a short tracking dropout instead of stuttering.
            if now - self.hand_seen > h["hand_grace"]:
                self.hand_centre, self.hand_path = None, []
            return
        self.hand_seen = now
        out = (p["l_shoulder"][0] - p["l_wrist"][0]) / width
        up = (p["l_shoulder"][1] - p["l_wrist"][1]) / width
        if self.hand_centre is None:
            self.hand_path.append((now, out, up))
            while len(self.hand_path) > 1 and now - self.hand_path[1][0] >= h["hand_settle"]:
                self.hand_path.pop(0)
            lowest = min(h["hand_start"], self.home[1] - 0.2) if self.home else h["hand_start"]
            if self.rest_up is not None:  # a hand on an armrest must not start it
                lowest = max(lowest, min(self.rest_up + 0.2, (self.home[1] if self.home else -0.2) - 0.1))
            in_front = (lowest < up < self.t["head_height"] and -0.6 < out < 0.8
                        and self.zone["l"] != "head")
            settled = (now - self.hand_path[0][0] >= h["hand_settle"]
                       and all(math.dist(s[1:], (out, up)) < 0.15 for s in self.hand_path))
            if not (in_front and settled):
                return
            # Without a chosen middle, use where the hand settles, within a comfortable
            # range, so raising it straight to shoulder height already means forward.
            self.hand_centre = self.home or (min(0.4, max(-0.1, out)), min(-0.25, max(-0.6, up)))
        elif up < self._release_height():
            self.hand_centre, self.hand_path = None, []
            return
        self.hand_push = (self.hand_centre[0] - out, up - self.hand_centre[1])

    def _release_height(self):
        """Lowering the left hand below this lets go of the joystick."""
        centre = self.hand_centre[1]
        height = max(-1.25, min(self.move["hand_release"], centre - 0.5))
        if self.rest_up is not None:
            # Sitting, the hand rests on your lap or an armrest and can't go as low.
            height = max(height, min(self.rest_up + 0.12, centre - 0.3))
        return height

    def _extra(self):
        """Left hand by the head, not steering: the right hand and head tilts change meaning."""
        return self.zone["l"] == "head" and self.hand_centre is None

    def _update_dpad(self, now, p, raw, width):
        """Right hand as a D-pad: hold it still in front, then push up, down, left or right."""
        t = self.t
        if not self._extra() or raw["r_wrist"][2] < t["min_visibility"]:
            self.dpad_centre, self.dpad_path, self.dpad = None, [], None
            return
        out = (p["r_wrist"][0] - p["r_shoulder"][0]) / width
        up = (p["r_shoulder"][1] - p["r_wrist"][1]) / width
        self.dpad_path.append((now, out, up))
        while len(self.dpad_path) > 1 and now - self.dpad_path[1][0] >= t["dpad_settle"]:
            self.dpad_path.pop(0)
        if self.dpad_centre is None:
            if (now - self.dpad_path[0][0] >= t["dpad_settle"] and -0.8 < up < 0.3 and -0.8 < out < 0.8
                    and all(math.dist(s[1:], (out, up)) < 0.15 for s in self.dpad_path)):
                self.dpad_centre = (out, up)
            return
        x, y = out - self.dpad_centre[0], up - self.dpad_centre[1]
        if y < -0.65:  # hand lowered: finished
            self.dpad_centre, self.dpad_path, self.dpad = None, [], None
            return
        way = ("right" if x > 0 else "left") if abs(x) > abs(y) else ("up" if y > 0 else "down")
        size = max(abs(x), abs(y))
        if way == self.dpad:
            if size < t["dpad_push"] * 0.7:
                self.dpad = None
            return
        # Only a hand that has slowed down counts, so lowering it isn't "down".
        recent = [s for s in self.dpad_path if now - s[0] <= 0.1]
        steady = math.dist(recent[0][1:], (out, up)) < 0.12
        self.dpad = way if size > t["dpad_push"] and steady else None

    def _update_jump(self, p, raw, width, mid):
        """Both feet and the shoulders must leave the ground together."""
        if not self._visible(raw, "l_knee", "r_knee", "l_ankle", "r_ankle"):
            self.jumping = False
            return
        scale = width / self.w0
        rises = [(0.5 + (self.y0 - 0.5) * scale - mid[1]) / width]
        rises += [(0.5 + (self.feet0 - 0.5) * scale - p[n][1]) / width for n in ("l_ankle", "r_ankle")]
        self.jumping = min(rises) > self.t["jump_rise"] * (0.5 if self.jumping else 1.0)

    def _swing(self, now, p, width):
        """A fast sideways slash of the right hand. Raising or lowering it doesn't count."""
        t = self.t
        hand = ((p["r_wrist"][0] - p["r_shoulder"][0]) / width,
                (p["r_shoulder"][1] - p["r_wrist"][1]) / width)
        self.path = [s for s in self.path if now - s[0] <= t["swing_window"]] + [(now, *hand)]
        dx, dy = hand[0] - self.path[0][1], hand[1] - self.path[0][2]
        # From your lap, reaching out to the side is flatter and mustn't look like a swing.
        sitting = self.rest_up is not None and self.rest_up > -1.2
        if (now - self.swing_at > t["swing_gap"] and hand[1] > -1.1
                and abs(dx) > t["swing_distance"] and abs(dx) > (2.0 if sitting else 1.5) * abs(dy)):
            self.swing_at, self.path = now, self.path[-1:]
        return now - self.swing_at < t["tap_seconds"]

    def _gestures(self, now, p, width, mid, raw):
        t, found = self.t, []
        # Stepping closer also moves the shoulders in the picture; allow for that.
        expected_y = 0.5 + (self.y0 - 0.5) * width / self.w0
        drop = (mid[1] - expected_y) / width
        self.ducking = drop > t["duck_drop"] * (0.7 if self.ducking else 1.0)
        if self.ducking:
            found.append("duck")
        self._update_tilt(p, width)
        extra = self._extra()
        if self.tilt:
            found.append("extra_" + self.tilt if extra else self.tilt)
        self._update_jump(p, raw, width, mid)
        if self.jumping:
            found.append("jump")
        swinging = self._swing(now, p, width) and raw["r_wrist"][2] >= t["min_visibility"]

        lz, rz = self.zone["l"], self.zone["r"]
        gap = math.dist(p["l_wrist"], p["r_wrist"]) / width
        chest = all(-t["guard_drop"] < (mid[1] - p[w][1]) / width < t["head_height"]
                    for w in ("l_wrist", "r_wrist"))
        self.guarding = not extra and chest and gap < t["guard_gap"] * (1.4 if self.guarding else 1.0)
        both = "hands_together" if self.guarding else {
            ("up", "up"): "both_up", ("out", "out"): "both_out"}.get((lz, rz))
        if both:
            # Lowering one hand first must not fire that hand's own action.
            self.used = {"l": True, "r": True}
            return found + [both]
        if lz == rz == "head" and not self.dpad_centre:  # the pause pose, not the right hand's own action
            self.used = {"l": True, "r": True}
            self.layer_used = True
            return found
        if extra:
            if "left_head" not in self.started:
                self.layer_used = False
            if rz != "rest" or self.tilt or self.dpad_centre:
                self.layer_used = True
            self.used["r"] = True  # its normal action waits until it moves again
            self.path = []
            swinging = False
            if self.dpad:
                found.append("dpad_" + self.dpad)
        elif self.hand_centre and self.hand_push[1] > self.move["far_push"]:
            found.append("stick_far")
        for side, word in (("l", "left"), ("r", "right")):
            zone = self.zone[side]
            if zone == "rest" or self.used[side]:
                continue
            if side == "l" and self.hand_centre:
                continue  # it is the joystick until it is lowered
            # Leave a moment for the other hand to join a two-handed gesture.
            wait = t["pair_wait"] if zone in ("up", "out") else 0.0
            if now - self.zone_since[side] >= wait:
                found.append(f"{word}_{zone}")
        if swinging:
            found.append("right_swing")
        return found

    def _press(self, now, gestures, pad):
        for g, since in self.started.items():
            action = self.actions.get(g, {})
            if (g not in gestures and action.get("mode") == "release"
                    and now - since >= action.get("wait", 0.0) and not self.layer_used):
                self.pulses[g] = now + self.t["tap_seconds"]
        self.pulses = {g: end for g, end in self.pulses.items() if now < end}
        for g in self.pulses:
            pad.buttons.update(self.actions[g]["buttons"])
        self.started = {g: self.started.get(g, now) for g in gestures}
        for g in gestures:
            action = self.actions.get(g)
            if not action:
                continue
            held = now - self.started[g] - action.get("wait", 0.0)
            mode = action.get("mode", "hold")
            if held < 0 or mode == "release":
                continue
            if mode == "tap":
                on = held < self.t["tap_seconds"]
            elif mode == "repeat":
                on = (held * self.t["repeat_per_second"]) % 1.0 < 0.5
            elif mode == "long":
                on = self.t["long_hold"] <= held < self.t["long_hold"] + self.t["tap_seconds"]
            else:
                on = True
            if on:
                pad.buttons.update(action["buttons"])

    @staticmethod
    def _face_drop(p, width):
        """How much lower the left ear and eye are than the right ones."""
        return (p["l_ear"][1] - p["r_ear"][1] + p["l_eye"][1] - p["r_eye"][1]) / width

    @staticmethod
    def _face_span(p, width):
        return (math.dist(p["l_ear"], p["r_ear"]) + math.dist(p["l_eye"], p["r_eye"])) / width

    def _update_tilt(self, p, width):
        """Ear towards shoulder. Positive is towards your left shoulder."""
        need = math.sin(math.radians(self.t["head_tilt"]))
        drop = self._face_drop(p, width)
        head = (drop - self.tilt0) / max(0.1, self.span0)
        if not self.tilt and abs(head) < need / 2:
            # Follow slow posture changes, so both sides stay equally easy.
            self.tilt0 += min(1.0, 0.3 * self.dt) * (drop - self.tilt0)
        own = head
        if not self.hand_centre:
            # Leaning the whole body steers while the joystick is off, so then the
            # head must also tilt relative to the shoulders.
            own -= (p["l_shoulder"][1] - p["r_shoulder"][1]) / width
        if self.tilt:
            # Easier to keep than to start, more so when a hand partly hides the face.
            need *= 0.3 if self.zone["r"] == "head" else 0.6
        self.tilt = ("tilt_left" if min(head, own) > need else
                     "tilt_right" if max(head, own) < -need else None)

    def _yaw(self, p, width):
        return (p["nose"][0] - (p["l_ear"][0] + p["r_ear"][0]) / 2) / width

    @staticmethod
    def _pitch(p, width):
        """Height of the nose above the ears, along the head, so a tilted head doesn't count."""
        l, r, nose = p["l_ear"], p["r_ear"], p["nose"]
        span = max(1e-3, math.dist(l, r))
        x, y = nose[0] - (l[0] + r[0]) / 2, nose[1] - (l[1] + r[1]) / 2
        return (x * (r[1] - l[1]) - y * (r[0] - l[0])) / span / width

    def _axis(self, name, value, dead, full, floor):
        """Offset -> -1..1. Starts at `floor`, because games ignore small stick
        movements, and lets go a little later than it starts, so it doesn't flicker."""
        low = dead * 0.7
        self.live[name] = abs(value) > (low if self.live.get(name) else dead)
        if not self.live[name]:
            return 0.0
        size = min(1.0, (abs(value) - low) / (full - low))
        return math.copysign(floor + (1 - floor) * size, value)

    def _hand_stick(self):
        x, y = self.hand_push
        m, ax, ay = self.move, abs(x), abs(y)
        # Steering is boosted, so tilting a raised hand sideways turns you clearly
        # without lowering it. A small wobble still goes straight.
        x = math.copysign(max(0.0, ax - m["steer_dead"]) * m["steer"], x)
        # A mostly sideways push ignores a little height.
        y = math.copysign(max(0.0, ay - 0.3 * max(0.0, ax - ay)), y)
        size = math.hypot(x, y)
        push = self._axis("hand", size, m["hand_dead"], m["hand_full"], m["min_push"])
        return (x / size * push, y / size * push) if push else (0.0, 0.0)

    def _sticks(self, p, width, mid, pad):
        m = self.move
        if self.cam["enabled"]:
            yaw = self._yaw(p, width) - self.yaw0
            across = self._axis("yaw", yaw, self.cam["dead"], self.cam["full"], self.cam["min_push"])
            up = 0.0
            # A hand by the face or a knee bend also moves the nose, so ignore those.
            if self.cam["up_down"] and not self.ducking and "head" not in (self.zone["r"], self.zone["l"]):
                up = self._axis("pitch", self._pitch(p, width) - self.pitch0, self.cam["up_dead"],
                                self.cam["up_full"], self.cam["min_push"])
            pad.right = (across * self.cam["speed"],
                         up * self.cam["speed"] * (-1 if self.cam["invert_up_down"] else 1))
        if self.hand_centre:
            busy = self.guarding or {"both_up", "both_out"} & set(pad.gestures) or self.zone["l"] == self.zone["r"] == "head"
            pad.left = (0.0, 0.0) if busy else self._hand_stick()
            return
        # Remove the sideways drift caused only by getting closer to the camera.
        centre = m["frame_centre"]
        expected_x = centre + (self.x0 - centre) * width / self.w0
        x = self._axis("side", (mid[0] - expected_x) / width, m["side_dead"], m["side_full"], m["min_push"])
        closer = width / self.w0 - 1
        if m["style"] == "hand":
            y = 0.0
        elif closer > 0:
            y = self._axis("depth", closer, m["forward_dead"], m["forward_full"], m["min_push"])
        else:
            y = self._axis("depth", closer, m["back_dead"], m["back_full"], m["min_push"])
        if m["style"] == "walk":
            # Forward comes from your feet; stepping back still walks backwards.
            y = 1.0 if self.walking else min(0.0, y)
        elif m["style"] == "both" and self.walking and y == 0:
            y = 1.0
        length = max(1.0, math.hypot(x, y))
        pad.left = (x / length, y / length)
