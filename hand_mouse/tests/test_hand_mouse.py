"""Simulated hands. Run: .venv/Scripts/python -m unittest discover hand_mouse/tests"""
import random
import statistics
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT.parent)]
import winput  # noqa: E402
from controller import Controller, Hand, assign  # noqa: E402
from hand_mouse import load_settings, practice_for, pinches, squares  # noqa: E402
from practice import ROUND  # noqa: E402

ASPECT, SIZE = 16 / 9, .15
L, R = (.55, .55), (1.25, .55)
# Modelled on photos: touches read up to about .19, open fingers from about .33.
RELAXED = {"index": .45, "middle": .65, "ring": .8}
PLACE = {None: RELAXED, "index": {"index": .14, "middle": .35, "ring": .55},
         "middle": {"index": .33, "middle": .14, "ring": .19}, "ring": {"index": .55, "middle": .3, "ring": .14}}


class Sim:
    def __init__(self, fps=30, noise=0.0, wobble=0.0):
        self.c = Controller(load_settings(), ASPECT)
        self.now, self.dt, self.noise, self.wobble, self.rng = 0.0, 1 / fps, noise, wobble, random.Random(1)
        self.l, self.r = L, R
        self.thumb = {"l": RELAXED, "r": RELAXED}
        self.seen = "lr"
        self.presses, self.held, self.down_at_once = [], set(), 0

    def step(self, seconds=None):
        for _ in range(max(1, round((seconds or self.dt) / self.dt))):
            self.now += self.dt
            j = lambda: self.rng.gauss(0, self.noise)
            found = [Hand(p[0] + j(), p[1] + j(), SIZE,
                          {f: v + self.rng.gauss(0, self.wobble) for f, v in self.thumb[s].items()}, s)
                     for s, p in (("l", self.l), ("r", self.r)) if s in self.seen]
            self.s = self.c.update(self.now, found)
            self.presses += sorted(self.s.actions - self.held)
            self.held = set(self.s.actions)
            self.down_at_once = max(self.down_at_once, len(self.held))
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
            self.thumb[side] = {f: start[f] + (end[f] - start[f]) * i / n for f in start}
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
        s = Sim(wobble=.03).start()
        s.step(60)
        self.assertEqual(s.presses, [])

    def test_tap_seen_in_a_single_picture_counts(self):
        s = Sim().start()
        for finger in ("index", "middle"):
            s.thumb["l"] = PLACE[finger]
            s.step()
            s.thumb["l"] = RELAXED
            s.step(.1)
        self.assertEqual(s.presses, ["right_click", "left_click"])

    def test_all_thirteen_buttons_and_teleport(self):
        s = Sim(wobble=.03).start()
        for side, finger in (("l", None), ("l", "ring"), ("r", "index"), ("r", "middle")):
            s.move_thumb(side, finger)
            s.step(.2)
            for way in WAYS:
                s.push(*way)
            s.move_thumb(side, None)
            s.step(.2)
        self.assertEqual("".join(s.presses), "qwer" + "d" + "ctrlf" + "zxcv" + "bn0t")  # up with ring = level up
        self.assertEqual(s.down_at_once, 2)  # only Ctrl + F

    def test_can_cast_while_holding_right_click(self):
        s = Sim().start()
        s.move_thumb("l", "index")
        s.step(.2)
        s.push(-1.1, 0)
        self.assertEqual(s.presses, ["right_click", "q"])

    def test_push_is_a_quick_tap_and_clicks_work_while_pushed(self):
        for fps in (10, 30, 60):
            for way in WAYS:
                s = Sim(fps).start()
                s.l = (L[0] + way[0] * SIZE, L[1] + way[1] * SIZE)
                s.step(.5)
                self.assertEqual((len(s.presses), s.s.actions), (1, set()))
                for finger in ("index", "middle"):
                    s.move_thumb("l", finger)
                    s.step(.2)
                    s.move_thumb("l", None)
                    s.step(.2)
                self.assertEqual(s.presses[1:], ["right_click", "left_click"])

    def level(self, fps, way, finger=None):
        s = Sim(fps).start()
        s.move_thumb("l", "ring")
        s.step(.2)
        s.push(0, -1.1)
        self.assertEqual((s.presses, s.s.levelling), ([], True))
        if not finger:
            s.move_thumb("l", None)
        s.step(.2)
        s.l = (L[0] + way[0] * SIZE, L[1] + way[1] * SIZE)
        seen = []
        for _ in range(fps):
            s.step()
            if not seen or seen[-1] != s.s.actions:
                seen.append(s.s.actions)
        self.assertFalse(s.s.levelling)
        return [a for a in seen if a]

    def test_level_up_presses_ctrl_around_the_ability(self):
        for fps in (10, 30, 60):
            for way, key in zip(WAYS, "qwer"):
                self.assertEqual(self.level(fps, way), [{"ctrl"}, {"ctrl", key}, {"ctrl"}])
            self.assertEqual(self.level(fps, WAYS[0], "ring"), [{"ctrl"}, {"ctrl", "d"}, {"ctrl"}])

    def test_level_up_expires(self):
        s = Sim().start()
        s.move_thumb("l", "ring")
        s.step(.2)
        s.push(0, -1.1)
        s.move_thumb("l", None)
        s.step(5)
        s.push(*WAYS[0])
        self.assertEqual(s.presses, ["q"])

    def pause_touch(self, s, seconds=1.2):
        s.move_thumb("r", "ring")
        s.step(seconds)
        s.move_thumb("r", None)
        s.step(.2)

    def test_pause_and_continue_without_finding_the_middle_again(self):
        s = Sim().start()
        s.step(.3)
        middle = dict(s.c.centre)
        self.pause_touch(s)
        self.assertEqual(s.s.mode, "paused")
        s.move_thumb("l", "index")
        s.push(*WAYS[0])
        s.move_thumb("l", None)
        self.assertEqual((s.presses, s.s.cursor), ([], None))
        s.seen = ""
        s.step(60)  # hands can rest for as long as you like
        s.seen = "lr"
        s.step(.2)
        self.assertEqual(s.s.mode, "paused")
        self.pause_touch(s)
        self.assertEqual((s.s.mode, s.c.centre), ("active", middle))
        s.push(*WAYS[0])
        self.assertEqual(s.presses, ["q"])

    def test_short_ring_touch_does_not_pause(self):
        s = Sim().start()
        self.pause_touch(s, .5)
        self.assertEqual(s.s.mode, "active")

    def test_holding_pause_longer_finds_new_middle(self):
        s = Sim().start()
        s.r = (R[0] - .1, R[1])
        self.pause_touch(s, 6.8)
        s.step(.3)
        self.assertEqual(s.s.mode, "active")
        self.assertAlmostEqual(s.s.cursor[0], .5, 2)

    def test_pinches_ignore_direction_distance_and_picture_shape(self):
        rng = np.random.default_rng(1)
        hand = rng.normal(size=(21, 3))
        c, s = np.cos(2), np.sin(2)
        turned = hand @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]]) * .5 + 3
        as_points = lambda a, aspect: [SimpleNamespace(x=p[0] / aspect, y=p[1], z=p[2] / aspect) for p in a]
        one, two = pinches(as_points(hand, 1), 1), pinches(as_points(turned, 1.5), 1.5)
        for finger in one:
            self.assertAlmostEqual(one[finger], two[finger])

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

    def test_lowering_both_hands_keeps_the_middle(self):
        s = Sim().start()
        s.step(.3)
        middle = dict(s.c.centre)
        s.seen = ""
        s.step(20)
        self.assertEqual((s.s.cursor, s.s.actions), (None, set()))
        s.seen = "lr"
        s.step(.3)
        self.assertEqual((s.s.mode, s.c.centre), ("active", middle))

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
            o.send(None, {"ctrl"})
            ctrl = winput.Output._event("ctrl", True).u.key.scan
        finally:
            winput.user32.SendInput = real
        self.assertEqual(sent, [[(0, 0x8001), (0, 8)], [(0, 0x10), (1, 8)], [(1, 10)], [(1, 8)]])
        self.assertEqual(ctrl, 0x1D)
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
