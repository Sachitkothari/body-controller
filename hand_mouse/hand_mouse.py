"""Hand Mouse: webcam -> hand tracking -> mouse and keyboard, for Dota 2."""
import argparse
import ctypes
import math
import sys
import time
import tomllib
from ctypes import wintypes
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

if not getattr(sys, "frozen", False):
    sys.path.append(str(Path(__file__).resolve().parent.parent))
from controller import FINGERS, PUSHES, Controller, Hand  # noqa: E402
from main import Camera  # noqa: E402  (shared with Body Controller)
from practice import Practice  # noqa: E402
from winput import Output, user32, valid  # noqa: E402

HERE = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
WINDOW = "Hand Mouse"
VIEW = 400, 225  # camera preview size at 1080p
PALM = (0, 5, 9, 13, 17)  # wrist and knuckles: these stay put when fingers move
TIPS = {"index": 8, "middle": 12}


def load_settings():
    path = HERE / "settings.toml"
    try:
        cfg = tomllib.loads(path.read_text(encoding="utf-8"))
        actions = cfg["actions"]
        for name in FINGERS + PUSHES:
            if not valid(actions[name]):
                raise RuntimeError(f"settings.toml: '{name}' must be right_click, left_click, "
                                   "or a single letter or number.")
        for section, keys in (("camera", ("index", "width", "height", "fps")),
                              ("cursor", ("reach", "smooth", "follow")),
                              ("left_hand", ("touch", "let_go", "push", "push_back"))):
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


class HandTracker:
    def __init__(self):
        # Passed as bytes so folder names with unusual characters are no problem.
        model = (HERE / "models" / "hand_landmarker.task").read_bytes()
        self.landmarker = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=model),
            running_mode=vision.RunningMode.VIDEO, num_hands=2))
        self.last_ms = -1

    def __call__(self, mirrored, now):
        self.last_ms = max(self.last_ms + 1, int(now * 1000))
        rgb = cv2.cvtColor(mirrored, cv2.COLOR_BGR2RGB)
        result = self.landmarker.detect_for_video(
            mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), self.last_ms)
        aspect = mirrored.shape[1] / mirrored.shape[0]
        hands = []
        for flat, solid, side in zip(result.hand_landmarks, result.hand_world_landmarks, result.handedness):
            # Knuckle width keeps the size sensible when the palm is tipped towards the camera.
            at = lambda i: (flat[i].x * aspect, flat[i].y)
            size = max(math.dist(at(0), at(9)), 1.2 * math.dist(at(5), at(17)), 0.02)
            # Real-world 3D distances, so a pinch still reads right from any angle.
            deep = lambda i: (solid[i].x, solid[i].y, solid[i].z)
            palm = max(math.dist(deep(0), deep(9)), 1e-3)
            hands.append(Hand(x=sum(at(i)[0] for i in PALM) / 5, y=sum(at(i)[1] for i in PALM) / 5, size=size,
                              pinch={f: math.dist(deep(4), deep(tip)) / palm for f, tip in TIPS.items()},
                              # The tracker names hands as if the picture were not mirrored.
                              label="l" if side[0].category_name == "Right" else "r"))
        return hands


def draw_camera(mirrored, hands, controller, state, actions, note, size):
    view = cv2.resize(mirrored, size, interpolation=cv2.INTER_AREA)
    w, h = size
    s = h / 225
    px = lambda x, y: (int(x * h), int(y * h))
    for side, (cx, cy, palm) in controller.centre.items():
        if side == "r":  # the area that covers your screen
            dx = controller.cur["reach"] * palm
            dy = dx / controller.screen_aspect
            cv2.rectangle(view, px(cx - dx, cy - dy), px(cx + dx, cy + dy), (0, 200, 255), 1)
        else:
            d = controller.left["push"] * palm
            cv2.rectangle(view, px(cx - d, cy - d), px(cx + d, cy + d), (255, 200, 0), 1)
    for hand in hands:
        cv2.circle(view, px(hand.x, hand.y), int(6 * s), (0, 255, 0), -1)
    if state.progress:
        cv2.rectangle(view, (0, h - int(6 * s)), (int(w * state.progress), h), (0, 200, 255), -1)
    text = state.message or " + ".join(sorted(a.replace("_", " ").upper() for a in actions)) or note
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


def run(cfg, practising):
    screen = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    output = None if practising else Output()
    camera = tracker = on_close = None
    if output:
        # Closing the black window skips the cleanup below, so let go of everything here too.
        on_close = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)(lambda _: output.release() or False)
        ctypes.windll.kernel32.SetConsoleCtrlHandler(on_close, True)
    try:
        tracker, camera = HandTracker(), Camera(cfg["camera"])
        game = Practice([cfg["actions"][n] for n in FINGERS + PUSHES]) if practising else None
        scale = max(1.0, screen[1] / 1080)
        size = (320, 180) if practising else tuple(int(v * scale) for v in VIEW)
        cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
        cv2.setWindowProperty(WINDOW, cv2.WND_PROP_TOPMOST, 1)
        if practising:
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
                if controller is None:
                    controller = Controller(cfg, frame.shape[1] / frame.shape[0], screen[0] / screen[1])
                hands = tracker(mirrored, taken)
                state = controller.update(taken, hands)
                actions = {cfg["actions"][name] for name in state.held}
                if output:
                    output.send(state.cursor, actions)
                now = time.perf_counter()
                fps += 0.1 * (1 / max(1e-3, now - last) - fps)
                delay += 0.1 * ((now - taken) * 1000 - delay)
                last = now
                note = f"{fps:.0f} fps  {delay:.0f} ms"
                if "l" in controller.last:
                    note += "  fingers " + " / ".join(f"{controller.last['l'].pinch[f]:.2f}" for f in FINGERS)
                if output and output.blocked:
                    state.message = "Windows is blocking the mouse"
                view = draw_camera(mirrored, hands, controller, state, actions, note, size)
                if game:
                    if state.mode == "active":
                        game.update(now, state.cursor, actions)
                    view = game.draw(state.cursor, actions, view, state.message)
                cv2.imshow(WINDOW, view)
            if cv2.waitKey(1) == 27 or stop_keys() or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break
    finally:
        if output:
            output.release()
            ctypes.windll.kernel32.SetConsoleCtrlHandler(on_close, False)
        if camera:
            camera.close()
        if tracker:
            tracker.landmarker.close()
        cv2.destroyAllWindows()


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--practice", action="store_true", help="target practice, sends nothing to Windows")
    args.add_argument("--check", action="store_true", help="test everything except the camera, then stop")
    args = args.parse_args()
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except OSError:
        pass
    cfg = load_settings()
    if args.check:
        HandTracker()(np.zeros((480, 640, 3), np.uint8), 0.0)
        print("Settings and hand tracking are working.")
        return
    print("Practice: press Esc to stop." if args.practice else
          "Hand Mouse is running. Press Ctrl + Alt + Q, or close this window, to stop.")
    run(cfg, args.practice)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except RuntimeError as e:
        sys.exit(f"\n{e}\n")
