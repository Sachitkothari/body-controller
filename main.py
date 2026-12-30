"""Play with your body: webcam -> pose tracking -> virtual Xbox controller."""
import argparse
import sys
import threading
import time
import tomllib
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

from engine import Engine

# In the downloadable version, the settings sit next to the .exe.
HERE = Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent
LANDMARKS = {"nose": 0, "l_ear": 7, "r_ear": 8, "l_shoulder": 11, "r_shoulder": 12,
             "l_wrist": 15, "r_wrist": 16, "l_index": 19, "r_index": 20, "l_eye": 3, "r_eye": 6,
             "l_knee": 25, "r_knee": 26, "l_ankle": 27, "r_ankle": 28}
DRIVER_URL = "https://github.com/nefarius/ViGEmBus/releases"
WINDOW = "Body controller"
BUTTONS = {"A": "A", "B": "B", "X": "X", "Y": "Y", "LB": "LEFT_SHOULDER", "RB": "RIGHT_SHOULDER",
           "START": "START", "BACK": "BACK", "L3": "LEFT_THUMB", "R3": "RIGHT_THUMB", "UP": "DPAD_UP",
           "DOWN": "DPAD_DOWN", "LEFT": "DPAD_LEFT", "RIGHT": "DPAD_RIGHT"}  # LT and RT are triggers
MODES = {"hold", "tap", "repeat", "long", "release"}


def load_profile(path):
    """Settings from demon_slayer.toml, with whatever the chosen profile changes on top."""
    try:
        cfg = tomllib.loads((HERE / "demon_slayer.toml").read_text(encoding="utf-8"))
        for section, values in tomllib.loads(path.read_text(encoding="utf-8")).items():
            cfg[section] = values if section == "actions" else cfg.get(section, {}) | values
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise RuntimeError(f"Could not read the settings: {e}") from e
    for name, action in cfg["actions"].items():
        wrong = set(action["buttons"]) - BUTTONS.keys() - {"LT", "RT"}
        if wrong or action.get("mode", "hold") not in MODES:
            raise RuntimeError(f"{path.name}: '{name}' has an unknown button or mode.\n"
                               f"Buttons: {' '.join(BUTTONS)} LT RT\nModes: {' '.join(sorted(MODES))}")
    return cfg


class Camera:
    """Reads on its own thread so we always process the newest frame."""

    def __init__(self, cfg):
        self.cap = cv2.VideoCapture(cfg["index"], cv2.CAP_DSHOW)
        if not self.cap.isOpened():
            raise RuntimeError(f"No camera found at index {cfg['index']}. Plug in a webcam, "
                               "or change 'index' in the .toml file.")
        self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg["width"])
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg["height"])
        self.cap.set(cv2.CAP_PROP_FPS, cfg["fps"])
        self.item, self.failed, self.closing = None, False, False
        self.ready = threading.Condition()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _loop(self):
        while not self.closing:
            ok, frame = self.cap.read()
            with self.ready:
                self.item, self.failed = (frame, time.perf_counter()) if ok else None, not ok
                self.ready.notify()
            if not ok:
                return

    def read(self):
        """Newest (frame, capture time), or None if no new frame came in time."""
        with self.ready:
            self.ready.wait_for(lambda: self.item or self.failed, timeout=0.3)
            if self.failed:
                raise RuntimeError("The camera stopped sending pictures.")
            item, self.item = self.item, None
            return item

    def close(self):
        self.closing = True
        self.thread.join(timeout=2)
        self.cap.release()


class Tracker:
    def __init__(self):
        # Passed as bytes so folder names with unusual characters are no problem.
        model = (HERE / "models" / "pose_landmarker_full.task").read_bytes()
        self.landmarker = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=model),
            running_mode=vision.RunningMode.VIDEO))
        self.last_ms = -1

    def __call__(self, frame, now):
        self.last_ms = max(self.last_ms + 1, int(now * 1000))
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        result = self.landmarker.detect_for_video(
            mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), self.last_ms)
        if not result.pose_landmarks:
            return None
        marks = result.pose_landmarks[0]
        aspect = frame.shape[1] / frame.shape[0]
        return {name: ((1 - marks[i].x) * aspect, marks[i].y, marks[i].visibility)
                for name, i in LANDMARKS.items()}


class VirtualPad:
    def __init__(self):
        try:
            import vgamepad as vg
            self.pad = vg.VX360Gamepad()
        except Exception as e:
            raise RuntimeError(f"The virtual controller could not start ({e}).\nInstall the ViGEmBus "
                               f"driver from {DRIVER_URL} and restart your PC.\n"
                               "To test tracking without it, run practice.bat.") from e
        self.codes = {name: vg.XUSB_BUTTON["XUSB_GAMEPAD_" + code] for name, code in BUTTONS.items()}

    def send(self, state):
        self.pad.reset()
        for name in state.buttons & self.codes.keys():
            self.pad.press_button(self.codes[name])
        self.pad.left_trigger_float(float("LT" in state.buttons))
        self.pad.right_trigger_float(float("RT" in state.buttons))
        self.pad.left_joystick_float(*state.left)
        self.pad.right_joystick_float(*state.right)
        self.pad.update()

    def release(self):
        self.pad.reset()
        self.pad.update()


sent = {"text": "", "until": 0.0}  # last buttons sent, shown long enough to read


def draw(frame, points, state, actions, note):
    view = cv2.resize(cv2.flip(frame, 1), (640, round(640 * frame.shape[0] / frame.shape[1])))
    h = view.shape[0]
    for name, (x, y, seen) in (points or {}).items():
        colour = (0, 255, 0) if seen >= 0.5 else (0, 0, 255)
        cv2.circle(view, (int(x * h), int(y * h)), 9 if "wrist" in name else 5, colour, -1)
    text = {"calibrating": "Stand or sit relaxed, hands down, hold still",
            "centring": "Hold LEFT hand at your joystick centre",
            "paused": "PAUSED - hands on head to resume",
            "no body": "Can't see you - step into view"}.get(state.mode)
    if text is None:
        text = " + ".join(actions[g]["label"] for g in state.gestures if g in actions) or "Ready"
        if text == "Ready":
            x, y = state.left
            if x or y:
                text = "Moving " + ("forward" if y > abs(x) else "back" if -y > abs(x)
                                    else "right" if x > 0 else "left")
            elif state.stick_centre:
                text = "Joystick hand ready"
            elif state.dpad_centre:
                text = "D-pad hand ready"
    cv2.rectangle(view, (0, 0), (640, 44), (0, 0, 0), -1)
    cv2.putText(view, text, (10, 31), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2, cv2.LINE_AA)
    if state.progress:
        cv2.rectangle(view, (0, 44), (int(640 * state.progress), 52), (0, 200, 255), -1)
    now = time.perf_counter()
    if state.buttons:
        sent.update(text="Pressed " + " + ".join(sorted(state.buttons)), until=now + 1.0)
    if now < sent["until"]:
        cv2.putText(view, sent["text"], (10, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2, cv2.LINE_AA)
    for centre, wrist in ((state.stick_centre, "l_wrist"), (state.dpad_centre, "r_wrist")):
        if centre:
            middle = tuple(int(v * h) for v in centre)
            cv2.circle(view, middle, 30, (0, 200, 255), 2)
            if points:
                cv2.line(view, middle, tuple(int(v * h) for v in points[wrist][:2]), (0, 200, 255), 2)
    cv2.circle(view, (580, h - 60), 45, (255, 255, 255), 1)  # camera stick
    cv2.circle(view, (int(580 + state.right[0] * 45), int(h - 60 - state.right[1] * 45)), 9, (255, 200, 0), -1)
    cx, cy = 60, h - 60
    cv2.circle(view, (cx, cy), 45, (255, 255, 255), 1)
    cv2.circle(view, (int(cx + state.left[0] * 45), int(cy - state.left[1] * 45)), 9, (0, 200, 255), -1)
    cv2.putText(view, note, (125, h - 15), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.imshow(WINDOW, view)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--profile", default=HERE / "demon_slayer.toml", type=Path)
    args.add_argument("--practice", action="store_true", help="show gestures, send nothing to the game")
    args.add_argument("--check", action="store_true", help="test everything except the camera, then stop")
    args = args.parse_args()
    cfg = load_profile(args.profile)

    pad = None if args.practice else VirtualPad()
    if args.check:
        Tracker()(np.zeros((480, 640, 3), np.uint8), 0.0)
        print("Settings, body tracking" + (" and virtual controller" if pad else "") + " are working.")
        return
    camera = tracker = None
    try:
        camera = Camera(cfg["camera"])
        tracker, engine = Tracker(), None
        fps, delay, last = 0.0, 0.0, time.perf_counter()
        cv2.namedWindow(WINDOW, cv2.WINDOW_AUTOSIZE)
        cv2.setWindowProperty(WINDOW, cv2.WND_PROP_TOPMOST, 1)
        while True:
            item = camera.read()
            if item is None:
                if pad:
                    pad.release()
            else:
                frame, taken = item
                if engine is None:
                    cfg["move"]["frame_centre"] = frame.shape[1] / frame.shape[0] / 2
                    engine = Engine(cfg)
                points = tracker(frame, taken)
                state = engine.update(taken, points)
                if pad:
                    pad.send(state)
                now = time.perf_counter()
                fps += 0.1 * (1 / max(1e-3, now - last) - fps)
                delay += 0.1 * ((now - taken) * 1000 - delay)
                last = now
                draw(frame, points, state, cfg["actions"],
                     f"{'PRACTICE  ' if not pad else ''}{fps:.0f} fps  {delay:.0f} ms processing")
            key = cv2.waitKey(1)
            if key == 27 or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break
    finally:
        if pad:
            pad.release()
        if camera:
            camera.close()
        if tracker:
            tracker.landmarker.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except RuntimeError as e:
        sys.exit(f"\n{e}\n")
