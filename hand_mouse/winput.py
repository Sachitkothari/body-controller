"""Mouse and keyboard output through the normal Windows SendInput call."""
import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
MOVE, ABSOLUTE = 0x0001, 0x8000
MOUSE = {"left_click": (0x0002, 0x0004), "right_click": (0x0008, 0x0010)}  # down, up
KEY_UP, SCANCODE = 0x0002, 0x0008


class MouseInput(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class KeyInput(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Union(ctypes.Union):
    _fields_ = [("mouse", MouseInput), ("key", KeyInput)]


class Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _Union)]


def valid(action):
    return action in MOUSE or action == "ctrl" or (len(action) == 1 and action.isascii() and action.isalnum())


class Output:
    def __init__(self):
        self.down = set()
        self.blocked = False  # Windows refused the last input

    def send(self, cursor, wanted):
        """Move to cursor (0..1, or None) first, so a click lands where you are pointing."""
        events = []
        if cursor:
            x, y = (round(v * 65535) for v in cursor)
            events.append(Input(0, _Union(mouse=MouseInput(x, y, 0, MOVE | ABSOLUTE, 0, 0))))
        events += [self._event(a, False) for a in sorted(self.down - wanted)]
        events += [self._event(a, True) for a in sorted(wanted - self.down)]
        self.down = set(wanted)
        if events:
            batch = (Input * len(events))(*events)
            self.blocked = user32.SendInput(len(events), batch, ctypes.sizeof(Input)) != len(events)

    def release(self):
        self.send(None, set())

    @staticmethod
    def _event(action, down):
        if action in MOUSE:
            return Input(0, _Union(mouse=MouseInput(0, 0, 0, MOUSE[action][not down], 0, 0)))
        # Games read scan codes, not letters.
        scan = user32.MapVirtualKeyW(0x11 if action == "ctrl" else ord(action.upper()), 0)
        return Input(1, _Union(key=KeyInput(0, scan, SCANCODE | (0 if down else KEY_UP), 0, 0)))
