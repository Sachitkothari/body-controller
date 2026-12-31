"""Simulated hands. Run: .venv/Scripts/python -m unittest discover hand_mouse/tests"""
import random
import statistics
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT.parent)]
import winput  # noqa: E402
from controller import Controller, Hand, assign  # noqa: E402
from hand_mouse import load_settings  # noqa: E402
from practice import ROUND, Practice  # noqa: E402

ASPECT, SIZE = 16 / 9, .15
L, R = (.55, .55), (1.25, .55)
OPEN = {"index": 1.0, "middle": 1.1}


class Sim:
    def __init__(self, fps=30, noise=0.0):
        self.c = Controller(load_settings(), ASPECT)
        self.now, self.dt, self.noise, self.rng = 0.0, 1 / fps, noise, random.Random(1)
        self.l, self.r, self.pinch = L, R, OPEN
        self.seen = "lr"
        self.presses, self.held = [], set()

    def step(self, seconds=None):
        for _ in range(max(1, round((seconds or self.dt) / self.dt))):
            self.now += self.dt
            j = lambda: self.rng.gauss(0, self.noise)
            found = [Hand(p[0] + j(), p[1] + j(), SIZE, self.pinch if s == "l" else OPEN, s)
                     for s, p in (("l", self.l), ("r", self.r)) if s in self.seen]
            self.s = self.c.update(self.now, found)
            self.presses += sorted(self.s.held - self.held)
            self.held = set(self.s.held)
        return self.s

    def start(self):
        self.step(1.5)
        assert self.s.mode == "active", self.s
        return self

    def push(self, dx, dy):
        self.l = (L[0] + dx * SIZE, L[1] + dy * SIZE)
        self.step(.3)
        self.l = L
        self.step(.3)


class Tests(unittest.TestCase):
    def test_nothing_is_sent_before_ready(self):
        s = Sim()
        s.pinch = {"index": .1, "middle": 1}
        s.step(.5)
        self.assertEqual((s.s.mode, s.s.cursor, s.presses), ("starting", None, []))

    def test_cursor_reaches_middle_and_all_edges(self):
        s = Sim().start()
        s.step(.3)
        self.assertAlmostEqual(s.s.cursor[0], .5, 2)
        for dx, dy, want in ((-1.5, -.9, (0, 0)), (1.5, .9, (1, 1))):
            s.r = (R[0] + dx * SIZE, R[1] + dy * SIZE)
            s.step(1.5)
            for got, w in zip(s.s.cursor, want):
                self.assertAlmostEqual(got, w, 2)

    def test_steady_when_still_and_quick_when_moving(self):
        s = Sim(noise=.0008).start()
        xs = []
        for _ in range(90):
            xs.append(s.step().cursor[0])
        self.assertLess(statistics.pstdev(xs) * 1920, 4)
        s = Sim().start()
        s.step(.3)
        s.r = (R[0] + SIZE, R[1])
        target = .5 + 1 / 2.8
        s.step(.2)
        self.assertGreater(s.s.cursor[0], .5 + .85 * (target - .5))

    def test_each_touch_clicks_once(self):
        s = Sim().start()
        for finger, other in (("index", "middle"), ("middle", "index")):
            for _ in range(3):
                for d in (.3, .2, .3, .22, .35):  # wobble around the threshold
                    s.pinch = {finger: d, other: d + .1}
                    s.step()
                s.pinch = OPEN
                s.step(.1)
        self.assertEqual(s.presses, ["index"] * 3 + ["middle"] * 3)

    def test_clicking_does_not_move_the_cursor(self):
        s = Sim().start()
        s.step(.5)
        before = s.s.cursor
        s.pinch = {"index": .1, "middle": .8}
        self.assertEqual(s.step(.2).cursor, before)

    def test_pushes(self):
        s = Sim().start()
        for d in ((-1.1, 0), (1.1, 0), (0, -1.1), (0, 1.1)):
            s.push(*d)
        self.assertEqual(s.presses, ["left", "right", "up", "down"])

    def test_tracking_blink_keeps_click_but_lost_hand_releases(self):
        s = Sim().start()
        s.pinch = {"index": .1, "middle": .8}
        s.step(.1)
        s.seen = "r"
        s.step(.1)
        self.assertEqual(s.s.held, {"index"})
        s.step(.2)
        self.assertEqual(s.s.held, set())

    def test_hand_coming_back_away_from_the_middle_does_not_cast(self):
        s = Sim().start()
        s.seen = "r"
        s.step(.6)
        s.seen, s.l = "lr", (L[0], L[1] + 1.2 * SIZE)
        s.step(.3)
        self.assertEqual(s.presses, [])

    def test_lowered_right_hand_leaves_mouse_alone(self):
        s = Sim().start()
        s.seen = "l"
        self.assertIsNone(s.step(.2).cursor)

    def test_both_hands_down_finds_new_middle(self):
        s = Sim().start()
        s.seen = ""
        s.step(2.2)
        self.assertEqual(s.s.mode, "starting")
        s.seen, s.r = "lr", (R[0] - .1, R[1])
        s.start().step(.3)
        self.assertAlmostEqual(s.s.cursor[0], .5, 2)

    def test_start_warns_when_there_is_no_room(self):
        for where, word in (((1.7, .55), "middle"), ((1.25, .9), "Raise"), ((1.25, .1), "Lower")):
            s = Sim()
            s.r = where
            self.assertIn(word, s.step(2).message)
            self.assertEqual(s.s.mode, "starting")

    def test_one_hand_keeps_its_side_even_if_mislabelled(self):
        last = {"l": Hand(*L, SIZE, OPEN), "r": Hand(*R, SIZE, OPEN)}
        self.assertEqual(list(assign([Hand(R[0] - .05, R[1], SIZE, OPEN, "l")], last)), ["r"])

    def test_output_sends_only_changes(self):
        sent, real = [], winput.user32.SendInput
        winput.user32.SendInput = lambda n, batch, size: sent.append(
            [(i.type, i.u.mouse.flags if i.type == 0 else i.u.key.flags) for i in batch]) or n
        try:
            o = winput.Output()
            o.send((.5, .5), {"right_click"})
            o.send(None, {"right_click"})
            o.send(None, {"q"})
            o.release()
        finally:
            winput.user32.SendInput = real
        self.assertEqual(sent, [[(0, 0x8001), (0, 8)], [(0, 0x10), (1, 8)], [(1, 10)]])
        self.assertEqual(winput.ctypes.sizeof(winput.Input), 40)

    def test_practice_round(self):
        p = Practice(["right_click", "left_click", "q", "w", "e", "r"], seed=1)
        t = 0.0
        p.update(t, (.0, .0), {"right_click"})
        self.assertEqual(p.wrong, 1)
        for _ in range(ROUND):
            t += .5
            p.update(t, p.target, set())
            t += .5
            p.update(t, p.target, {p.queue[0]})
        self.assertIn("1.0 s per target, 1 mistakes", p.result)


if __name__ == "__main__":
    unittest.main()
