"""Target practice: shows how fast and accurate you are. Sends nothing to Windows."""
import random

import cv2
import numpy as np

W, H, RADIUS, ROUND, KEYS = 1280, 720, 38, 20, 8  # KEYS: abilities and items per round
LABELS = {"right_click": "RIGHT", "left_click": "LEFT"}
COLOURS = {"right_click": (80, 80, 240), "left_click": (240, 170, 60)}  # BGR
WHITE, GREY = (255, 255, 255), (150, 150, 150)


class Practice:
    def __init__(self, clicks, keys, seed=None):
        """clicks: actions to practise on targets. keys: {action: how to do it}."""
        self.clicks, self.keys = clicks, keys
        self.rng = random.Random(seed)
        self.previous = set()
        self.result = ""
        self._new_round()

    def _new_round(self):
        # Mostly clicks, as in a real match.
        keys = self.rng.sample(sorted(self.keys), min(KEYS, len(self.keys)))
        self.queue = [self.clicks[i % len(self.clicks)] for i in range(ROUND - len(keys))] + keys
        self.rng.shuffle(self.queue)
        self.times, self.wrong, self.shown = [], 0, None
        self._place()

    def _place(self):
        self.target = (self.rng.uniform(.08, .92), self.rng.uniform(.15, .92))

    def update(self, now, cursor, actions):
        pressed, self.previous = actions - self.previous, set(actions)
        if cursor is None and self.shown is None:
            return
        if self.shown is None:
            self.shown = now
        want = self.queue[0]
        for action in pressed:
            on_target = want in self.keys or (cursor and np.hypot(
                (cursor[0] - self.target[0]) * W, (cursor[1] - self.target[1]) * H) <= RADIUS)
            if action != want or not on_target:
                self.wrong += 1
                continue
            self.times.append(now - self.shown)
            self.shown = now
            self.queue.pop(0)
            self._place()
            if not self.queue:
                self.result = (f"Last round: {sum(self.times) / len(self.times):.1f} s per target, "
                               f"{self.wrong} mistakes")
                self._new_round()
            return

    def draw(self, cursor, actions, camera_view, message):
        view = np.full((H, W, 3), 28, np.uint8)
        h, w = camera_view.shape[:2]
        view[H - h:, (W - w) // 2:(W + w) // 2] = cv2.convertScaleAbs(camera_view, alpha=0.75)
        want = self.queue[0]
        x, y = int(self.target[0] * W), int(self.target[1] * H)
        if want not in self.keys:
            cv2.circle(view, (x, y), RADIUS, COLOURS[want], -1, cv2.LINE_AA)
            centred(view, LABELS[want], (x, y), 0.55)
        else:
            centred(view, want.upper(), (W // 2, 230), 5, 10)
            centred(view, self.keys[want], (W // 2, 370), 0.9)
        if cursor:
            at = int(cursor[0] * W), int(cursor[1] * H)
            cv2.drawMarker(view, at, (0, 255, 255) if actions else WHITE, cv2.MARKER_CROSS, 34, 3, cv2.LINE_AA)
        cv2.putText(view, f"{ROUND - len(self.queue)} / {ROUND}   mistakes: {self.wrong}", (20, 36),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, WHITE, 2, cv2.LINE_AA)
        cv2.putText(view, self.result, (20, 70), cv2.FONT_HERSHEY_SIMPLEX, 0.7, GREY, 1, cv2.LINE_AA)
        cv2.putText(view, "Esc to stop", (W - 150, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.7, GREY, 1, cv2.LINE_AA)
        if message:
            centred(view, message, (W // 2, 120), 1.2)
        return view


def centred(view, text, at, scale, thick=2, colour=WHITE):
    (w, h), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
    cv2.putText(view, text, (at[0] - w // 2, at[1] + h // 2), cv2.FONT_HERSHEY_SIMPLEX, scale, colour, thick, cv2.LINE_AA)
