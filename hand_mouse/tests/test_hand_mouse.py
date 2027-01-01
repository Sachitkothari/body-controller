"""Simulated hands. Run: .venv/Scripts/python -m unittest discover hand_mouse/tests"""
import random
import statistics
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT.parent)]
import winput  # noqa: E402
import taps  # noqa: E402
from controller import Controller, Hand, assign  # noqa: E402
from hand_mouse import load_settings, practice_for, squares, thumb_position  # noqa: E402
from practice import ROUND  # noqa: E402

ASPECT, SIZE = 16 / 9, .15
L, R = (.55, .55), (1.25, .55)
RELAXED = (-.75, -.25, .15)
PLACE = {None: RELAXED, "index": (-.3, .05, .15), "middle": (-.05, .1, .17), "ring": (.15, .05, .18)}


def teach(rng, noise=.03, places=PLACE):
    teacher, now = taps.Teacher(), 0.0
    while not teacher.done and now < 60:
        now += 1 / 30
        step = teacher.steps[len(teacher.records)]
        place = places[None if step == "relaxed" else step]
        teacher.update(now, {teacher.side: tuple(v + rng.gauss(0, noise) for v in place)})
    return teacher


TAUGHT = teach(random.Random(5)).taught


class Sim:
    def __init__(self, fps=30, noise=0.0, wobble=0.0):
        self.c = Controller(load_settings(), TAUGHT, ASPECT)
        self.now, self.dt, self.noise, self.wobble, self.rng = 0.0, 1 / fps, noise, wobble, random.Random(1)
        self.l, self.r = L, R
        self.thumb = {"l": RELAXED, "r": RELAXED}
        self.seen = "lr"
        self.presses, self.held = [], set()

    def step(self, seconds=None):
        for _ in range(max(1, round((seconds or self.dt) / self.dt))):
            self.now += self.dt
            j = lambda: self.rng.gauss(0, self.noise)
            found = [Hand(p[0] + j(), p[1] + j(), SIZE,
                          tuple(v + self.rng.gauss(0, self.wobble) for v in self.thumb[s]), s)
                     for s, p in (("l", self.l), ("r", self.r)) if s in self.seen]
            self.s = self.c.update(self.now, found)
            self.presses += sorted(self.s.actions - self.held)
            self.held = set(self.s.actions)
        return self.s

    def start(self):
        self.step(1.5)
        assert self.s.mode == "active", self.s
        return self

    def move_thumb(self, side, finger, seconds=.1):
        """Slide the thumb there, as a real one does, instead of jumping."""
        start, end = self.thumb[side], PLACE[finger]
        n = max(1, round(seconds / self.dt))
        for i in range(1, n + 1):
            self.thumb[side] = tuple(a + (b - a) * i / n for a, b in zip(start, end))
            self.step()

    def push(self, dx, dy):
        self.l = (L[0] + dx * SIZE, L[1] + dy * SIZE)
        self.step(.3)
        self.l = L
        self.step(.3)


WAYS = ((-1.1, 0), (0, -1.1), (1.1, 0), (0, 1.1))


class Tests(unittest.TestCase):
    def test_nothing_is_sent_before_ready(self):
        s = Sim()
        s.thumb["l"] = PLACE["index"]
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

    def test_each_tap_clicks_once_even_when_wobbly(self):
        for fps in (30, 60):
            s = Sim(fps, wobble=.03).start()
            for finger in ("index", "middle"):
                for _ in range(20):
                    s.move_thumb("l", finger)
                    s.step(.15)
                    s.move_thumb("l", None)
                    s.step(.15)
            self.assertEqual(s.presses, ["right_click"] * 20 + ["left_click"] * 20)

    def test_relaxed_thumb_never_clicks(self):
        s = Sim(wobble=.05).start()
        s.step(60)
        self.assertEqual(s.presses, [])

    def test_all_thirteen_buttons_and_teleport(self):
        s = Sim(wobble=.03).start()
        for side, finger in (("l", None), ("l", "ring"), ("r", "index"), ("r", "middle")):
            s.move_thumb(side, finger)
            s.step(.2)
            for way in WAYS:
                s.push(*way)
            s.move_thumb(side, None)
            s.step(.2)
        self.assertEqual("".join(s.presses), "qwer" + "df" + "zxcv" + "bn0t")

    def test_can_cast_while_holding_right_click(self):
        s = Sim().start()
        s.move_thumb("l", "index")
        s.step(.2)
        s.push(-1.1, 0)
        self.assertEqual(s.presses, ["right_click", "q"])

    def test_letting_go_early_does_not_change_the_button(self):
        s = Sim().start()
        s.move_thumb("r", "index")
        s.step(.2)
        s.l = (L[0] - 1.1 * SIZE, L[1])
        s.step(.2)
        s.move_thumb("r", None)
        s.step(.3)
        self.assertEqual((s.presses, s.s.actions), (["z"], {"z"}))

    def test_teaching_rejects_taps_that_look_alike(self):
        same = PLACE | {"middle": PLACE["index"]}
        teacher = teach(random.Random(2), places=same)
        self.assertFalse(teacher.done)
        self.assertIn("too alike", teacher.problem)

    def test_teaching_waits_while_the_hand_is_hidden(self):
        teacher = taps.Teacher()
        for i in range(300):
            teacher.update(i / 30, {"r": RELAXED})
        self.assertEqual((teacher.side, teacher.records), ("l", {}))

    def test_taught_taps_are_saved_and_damage_is_noticed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "taps.json"
            self.assertIsNone(taps.load(path))
            taps.save(path, TAUGHT)
            self.assertEqual(taps.load(path), TAUGHT)
            path.write_text('{"l": {}}')
            self.assertIsNone(taps.load(path))

    def test_thumb_position_ignores_rotation_and_size(self):
        rng = np.random.default_rng(1)
        hand = rng.normal(size=(21, 3))
        turn, _ = np.linalg.qr(rng.normal(size=(3, 3)))
        turn *= np.sign(np.linalg.det(turn))
        as_points = lambda a: [SimpleNamespace(x=p[0], y=p[1], z=p[2]) for p in a]
        np.testing.assert_allclose(thumb_position(as_points(hand)),
                                   thumb_position(as_points(hand @ turn.T * 2 + 3)), atol=1e-9)

    def test_picture_parts_cover_everything(self):
        self.assertEqual(squares(1280, 720), ([0, 280, 560], 720))
        self.assertEqual(squares(640, 480), ([0, 80, 160], 480))
        self.assertEqual(squares(480, 480), ([0], 480))

    def test_clicking_does_not_move_the_cursor(self):
        s = Sim().start()
        s.step(.5)
        before = s.s.cursor
        s.move_thumb("l", "index")
        self.assertEqual(s.step(.2).cursor, before)

    def test_tracking_blink_keeps_click_but_lost_hand_releases(self):
        s = Sim().start()
        s.move_thumb("l", "index")
        s.step(.2)
        s.seen = "r"
        s.step(.1)
        self.assertEqual(s.s.actions, {"right_click"})
        s.step(.2)
        self.assertEqual(s.s.actions, set())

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
        last = {"l": Hand(*L, SIZE, RELAXED), "r": Hand(*R, SIZE, RELAXED)}
        self.assertEqual(list(assign([Hand(R[0] - .05, R[1], SIZE, RELAXED, "l")], last)), ["r"])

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
        p = practice_for(load_settings())
        self.assertEqual(len(p.keys), 14)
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
