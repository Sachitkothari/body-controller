"""Hand Mouse: webcam -> hand tracking -> mouse and keyboard, for Dota 2."""
import argparse
import ctypes
import math
import sys
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

if not getattr(sys, "frozen", False):
    sys.path.append(str(Path(__file__).resolve().parent.parent))
import taps  # noqa: E402
from controller import PUSHES, SETS, Controller, Hand, Sides, State  # noqa: E402
from main import Camera  # noqa: E402  (shared with Body Controller)
from practice import H, W, Practice, centred  # noqa: E402
from winput import Output, user32, valid  # noqa: E402

HERE = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
WINDOW = "Hand Mouse"
VIEW = 400, 225  # camera preview size at 1080p
PALM = (0, 5, 9, 13, 17)  # wrist and knuckles: these stay put when fingers move
HOW = {"abilities": "", "more_abilities": "LEFT thumb on RING finger, then ",
       "items": "RIGHT thumb on INDEX finger, then ", "more_items": "RIGHT thumb on MIDDLE finger, then "}
TAUGHT = HERE / "my_taps.json"


def load_settings():
    path = HERE / "settings.toml"
    try:
        cfg = tomllib.loads(path.read_text(encoding="utf-8"))
        for section, names in (("clicks", ("index", "middle")), *((s, PUSHES) for s in SETS)):
            for name in names:
                if cfg[section][name] != "" and not valid(cfg[section][name]):
                    raise RuntimeError(f"settings.toml: '{name}' in [{section}] must be right_click, "
                                       "left_click, a single letter or number, or \"\".")
        for section, keys in (("camera", ("index", "width", "height", "fps")),
                              ("cursor", ("reach", "smooth", "follow")),
                              ("taps", ("ease", "settle")), ("pushes", ("push", "push_back"))):
            for key in keys:
                if not isinstance(cfg[section][key], (int, float)) or cfg[section][key] < 0:
                    raise RuntimeError(f"settings.toml: '{key}' must be a number.")
        if cfg["cursor"]["reach"] <= 0:
            raise RuntimeError("settings.toml: 'reach' must be bigger than 0.")
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise RuntimeError(f"Could not read settings.toml: {e}") from e
    except (KeyError, TypeError) as e:
        raise RuntimeError(f"settings.toml is missing {e}") from e
    return cfg


def squares(width, height):
    """Left edges of overlapping square parts that cover the picture.

    The tracker shrinks whatever it is given, so squares keep far-away hands big
    enough to find. The overlap means a hand is always whole in at least one.
    """
    if width <= height * 1.2:
        return [0], width
    return [0, (width - height) // 2, width - height], height


def thumb_position(points):
    """Thumb tip relative to the palm, so it doesn't matter which way the hand points."""
    p = np.array([(q.x, q.y, q.z) for q in points])
    up = p[9] - p[0]
    palm = max(np.linalg.norm(up), 1e-3)
    up = up / palm
    across = p[17] - p[5]
    across = across - across.dot(up) * up
    across = across / max(np.linalg.norm(across), 1e-6)
    thumb = (p[4] - (p[5] + p[17]) / 2) / palm
    return tuple(float(thumb.dot(axis)) for axis in (across, up, np.cross(across, up)))


class HandTracker:
    def __init__(self):
        # Passed as bytes so folder names with unusual characters are no problem.
        self.model = (HERE / "models" / "hand_landmarker.task").read_bytes()
        self.parts = []
        self.pool = ThreadPoolExecutor(3)
        self.last_ms = -1

    def _landmarker(self):
        return vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=self.model),
            running_mode=vision.RunningMode.VIDEO, num_hands=2))

    def __call__(self, mirrored, now):
        self.last_ms = max(self.last_ms + 1, int(now * 1000))
        height, width = mirrored.shape[:2]
        rgb = cv2.cvtColor(mirrored, cv2.COLOR_BGR2RGB)
        lefts, part = squares(width, height)
        while len(self.parts) < len(lefts):
            self.parts.append(self._landmarker())

        def look(landmarker, left):
            image = mp.Image(image_format=mp.ImageFormat.SRGB,
                             data=np.ascontiguousarray(rgb[:, left:left + part]))
            return self._hands(landmarker.detect_for_video(image, self.last_ms), left, part, height)

        found = [h for hands in self.pool.map(look, self.parts, lefts) for h in hands]
        # The same hand may be in several parts: trust the one where it is nearest the middle.
        hands = []
        for _, hand in sorted(found, key=lambda item: item[0]):
            if all(math.hypot(hand.x - h.x, hand.y - h.y) > 0.6 * max(hand.size, h.size) for h in hands):
                hands.append(hand)
        return sorted(hands, key=lambda h: -h.size)[:2]  # ignore people further back

    @staticmethod
    def _hands(result, left, part, height):
        hands = []
        for flat, solid, side in zip(result.hand_landmarks, result.hand_world_landmarks, result.handedness):
            at = lambda i: ((flat[i].x * part + left) / height, flat[i].y)
            # Knuckle width keeps the size sensible when the palm is tipped towards the camera.
            size = max(math.dist(at(0), at(9)), 1.2 * math.dist(at(5), at(17)), 0.02)
            x, y = (sum(at(i)[k] for i in PALM) / 5 for k in (0, 1))
            # The tracker names hands as if the picture were not mirrored.
            label = "l" if side[0].category_name == "Right" else "r"
            hands.append((abs(x - (left + part / 2) / height), Hand(x, y, size, thumb_position(solid), label)))
        return hands

    def close(self):
        self.pool.shutdown()
        for landmarker in self.parts:
            landmarker.close()


def draw_camera(mirrored, hands, controller, state, note, size):
    view = cv2.resize(mirrored, size, interpolation=cv2.INTER_AREA)
    w, h = size
    s = h / 225
    px = lambda x, y: (int(x * h), int(y * h))
    for side, (cx, cy, palm) in (controller.centre if controller else {}).items():
        if side == "r":  # the area that covers your screen
            dx = controller.cur["reach"] * palm
            dy = dx / controller.screen_aspect
            cv2.rectangle(view, px(cx - dx, cy - dy), px(cx + dx, cy + dy), (0, 200, 255), 1)
        else:
            d = controller.pushes["push"] * palm
            cv2.rectangle(view, px(cx - d, cy - d), px(cx + d, cy + d), (255, 200, 0), 1)
            for way, (dx, dy) in zip(PUSHES, ((-d, 0), (0, -d), (d, 0), (0, d))):  # what a push does now
                centred(view, controller.cfg[state.chosen][way].upper()[:1], px(cx + dx, cy + dy), 0.6 * s,
                        max(1, round(1.5 * s)))
    for hand in hands:
        cv2.circle(view, px(hand.x, hand.y), int(6 * s), (0, 255, 0), -1)
    if state.progress:
        cv2.rectangle(view, (0, h - int(6 * s)), (int(w * state.progress), h), (0, 200, 255), -1)
    text = state.message or " + ".join(sorted(a.replace("_", " ").upper() for a in state.actions)) or note
    cv2.rectangle(view, (0, 0), (w, int(26 * s)), (0, 0, 0), -1)
    cv2.putText(view, text, (int(8 * s), int(18 * s)), cv2.FONT_HERSHEY_SIMPLEX, 0.5 * s, (255, 255, 255),
                max(1, round(s)), cv2.LINE_AA)
    return view


def let_clicks_through():
    """Keep the preview above the game without it ever catching a click."""
    user32.FindWindowW.restype = wintypes.HWND
    hwnd = wintypes.HWND(user32.FindWindowW(None, WINDOW))
    get, put = user32.GetWindowLongPtrW, user32.SetWindowLongPtrW
    get.restype = put.restype = ctypes.c_ssize_t
    put.argtypes = wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t
    put(hwnd, -20, get(hwnd, -20) | 0x80000 | 0x20 | 0x08000000)  # layered, transparent, never focused
    user32.SetLayeredWindowAttributes(hwnd, 0, 210, 2)


def stop_keys():
    return all(user32.GetAsyncKeyState(k) & 0x8000 for k in (0x11, 0x12, ord("Q")))


def draw_teaching(teacher, view):
    page = np.full((H, W, 3), 28, np.uint8)
    h, w = view.shape[:2]
    page[H - h - 30:H - 30, (W - w) // 2:(W + w) // 2] = view
    centred(page, teacher.problem, (W // 2, 50), 0.7)
    centred(page, teacher.text, (W // 2, 120), 1)
    centred(page, "Hold your hand the way you will when playing. Small movements are good.", (W // 2, 175), 0.7, 1)
    if teacher.progress:
        cv2.rectangle(page, (W // 2 - 300, 205), (W // 2 - 300 + int(600 * teacher.progress), 225), (0, 200, 255), -1)
    elif not teacher.done:
        centred(page, "Get ready..." if teacher.ready_for else "Show this hand to the camera", (W // 2, 215), 0.7, 1)
    return page


def practice_for(cfg):
    clicks = [a for a in cfg["clicks"].values() if a]
    keys = {cfg[s][way]: f"{HOW[s]}push {way.upper()}" for s in SETS for way in PUSHES if cfg[s][way]}
    return Practice(clicks, keys)


def run(cfg, mode):
    """mode: teach, practice or play. Returns True if teaching was completed."""
    screen = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    full = mode != "play"
    output = None if full else Output()
    camera = tracker = on_close = None
    if output:
        # Closing the black window skips the cleanup below, so let go of everything here too.
        on_close = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)(lambda _: output.release() or False)
        ctypes.windll.kernel32.SetConsoleCtrlHandler(on_close, True)
    try:
        tracker, camera = HandTracker(), Camera(cfg["camera"])
        game = practice_for(cfg) if mode == "practice" else None
        teacher, sides, finished = taps.Teacher() if mode == "teach" else None, Sides(), None
        scale = max(1.0, screen[1] / 1080)
        size = {"teach": (720, 405), "practice": (320, 180)}.get(mode) or tuple(int(v * scale) for v in VIEW)
        cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
        cv2.setWindowProperty(WINDOW, cv2.WND_PROP_TOPMOST, 1)
        if full:
            cv2.setWindowProperty(WINDOW, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
        else:
            cv2.resizeWindow(WINDOW, *size)
            cv2.moveWindow(WINDOW, screen[0] - size[0] - int(20 * scale), int(60 * scale))
            cv2.imshow(WINDOW, np.zeros((size[1], size[0], 3), np.uint8))
            cv2.waitKey(1)
            let_clicks_through()
        controller = None
        fps, delay, last = 0.0, 0.0, time.perf_counter()
        while True:
            item = camera.read()
            if item is None:
                if output:
                    output.release()
            else:
                frame, taken = item
                mirrored = cv2.flip(frame, 1)
                hands = tracker(mirrored, taken)
                if teacher:
                    teacher.update(taken, {s: h.thumb for s, h in sides.update(taken, hands).items()})
                    view = draw_teaching(teacher, draw_camera(mirrored, hands, None, State(), "", size))
                    if teacher.done:
                        if finished is None:
                            finished = taken
                            taps.save(TAUGHT, teacher.taught)
                        elif taken - finished > 1.5:
                            return True
                else:
                    if controller is None:
                        controller = Controller(cfg, taps.load(TAUGHT), frame.shape[1] / frame.shape[0],
                                                screen[0] / screen[1])
                    state = controller.update(taken, hands)
                    if output:
                        output.send(state.cursor, state.actions)
                        if output.blocked:
                            state.message = "Windows is blocking the mouse"
                    now = time.perf_counter()
                    fps += 0.1 * (1 / max(1e-3, now - last) - fps)
                    delay += 0.1 * ((now - taken) * 1000 - delay)
                    last = now
                    view = draw_camera(mirrored, hands, controller, state, f"{fps:.0f} fps  {delay:.0f} ms", size)
                    if game:
                        if state.mode == "active":
                            game.update(now, state.cursor, state.actions)
                        view = game.draw(state.cursor, state.actions, view, state.message)
                cv2.imshow(WINDOW, view)
            if cv2.waitKey(1) == 27 or stop_keys() or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                return finished is not None
    finally:
        if output:
            output.release()
            ctypes.windll.kernel32.SetConsoleCtrlHandler(on_close, False)
        if camera:
            camera.close()
        if tracker:
            tracker.close()
        cv2.destroyAllWindows()


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--teach", action="store_true", help="learn how your thumb taps look")
    args.add_argument("--practice", action="store_true", help="target practice, sends nothing to Windows")
    args.add_argument("--check", action="store_true", help="test everything except the camera, then stop")
    args = args.parse_args()
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except OSError:
        pass
    cfg = load_settings()
    if args.check:
        tracker = HandTracker()
        tracker(np.zeros((720, 1280, 3), np.uint8), 0.0)
        tracker.close()
        print("Settings and hand tracking are working.")
        return
    if args.teach or taps.load(TAUGHT) is None:
        print("Teaching your thumb taps. Press Esc to stop.")
        if not run(cfg, "teach") or args.teach:
            return
    print("Practice: press Esc to stop." if args.practice else
          "Hand Mouse is running. Press Ctrl + Alt + Q, or close this window, to stop.")
    run(cfg, "practice" if args.practice else "play")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except RuntimeError as e:
        sys.exit(f"\n{e}\n")
