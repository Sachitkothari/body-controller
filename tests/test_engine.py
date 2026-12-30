"""Simulated-player tests. Run: .venv/Scripts/python -m unittest discover tests"""
import math
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from engine import Engine  # noqa: E402
from main import load_profile  # noqa: E402

# Wrist offsets from its own shoulder, in shoulder widths: (outward, up)
REST, RAISED, OUT, UP, HEAD, CHEST = (.1, -1.4), (.1, 0), (1.4, 0), (.1, 1.5), (-.1, .75), (-.42, -.2)


class Player:
    def __init__(self, noise=0.0, fps=30, style="hand", centre_wait=0, profile="demon_slayer.toml",
                 rest=REST, legs=.99):
        cfg = load_profile(ROOT / profile)
        cfg["move"]["frame_centre"] = 16 / 18
        cfg["move"]["style"] = style
        cfg["move"]["centre_wait"] = centre_wait
        self.e, self.now, self.dt, self.noise = Engine(cfg), 0.0, 1 / fps, noise
        self.rng = random.Random(1)
        self.l = self.r = rest
        self.x, self.size, self.drop, self.yaw = 16 / 18, 1.0, 0.0, 0.0
        self.hop, self.lk, self.rk, self.legs = 0.0, 0.0, 0.0, legs
        self.tilt = self.lean = self.shrug = self.pitch = 0.0
        self.log = []

    def points(self):
        w = 0.16 * self.size
        y = 0.5 + (0.40 - 0.5) * self.size + (self.drop - self.hop) * w
        ground = 0.5 + 0.4 * self.size
        leg = lambda up, lift: ground - (up + lift + self.hop) * w
        pts = {"l_shoulder": (self.x - w / 2, y), "r_shoulder": (self.x + w / 2, y),
               "l_ear": (self.x - .2 * w, y - .7 * w), "r_ear": (self.x + .2 * w, y - .7 * w),
               "nose": (self.x + self.yaw * w, y - .65 * w),
               "l_wrist": (self.x - w / 2 - self.l[0] * w, y - self.l[1] * w),
               "r_wrist": (self.x + w / 2 + self.r[0] * w, y - self.r[1] * w),
               "l_knee": (self.x - w / 3, leg(1.2, self.lk)), "r_knee": (self.x + w / 3, leg(1.2, self.rk)),
               "l_ankle": (self.x - w / 3, leg(0, self.lk)), "r_ankle": (self.x + w / 3, leg(0, self.rk))}
        # Tilting (degrees, + = left) swings the whole head around the neck.
        angle = math.radians(self.tilt + self.lean)
        for name, (a, b) in {"l_ear": (-.2, .7), "r_ear": (.2, .7), "l_eye": (-.12, .75),
                             "r_eye": (.12, .75), "nose": (self.yaw, .65 + self.pitch)}.items():
            pts[name] = (self.x + (a * math.cos(angle) - b * math.sin(angle)) * w,
                         y - (a * math.sin(angle) + b * math.cos(angle)) * w)
        shoulder = math.sin(math.radians(self.lean)) / 2 - self.shrug / 2  # shrug = left one higher
        for side, sign in (("l", 1), ("r", -1)):
            a, b = pts[side + "_shoulder"]
            pts[side + "_shoulder"] = a, b + sign * shoulder * w
            a, b = pts[side + "_wrist"]
            pts[side + "_index"] = a, b - (.25 if (self.l if side == "l" else self.r)[1] > -1 else -.25) * w
        n = lambda: self.rng.gauss(0, self.noise * w)
        return {k: (a + n(), b + n(), self.legs if "knee" in k or "ankle" in k else .99) for k, (a, b) in pts.items()}

    def go(self, seconds, **target):
        """Glide to the target pose over `seconds`, returning the controller states."""
        start = {k: getattr(self, k) for k in target}
        out, steps = [], max(1, round(seconds / self.dt))
        for i in range(1, steps + 1):
            f = i / steps
            for k, v in target.items():
                s = start[k]
                setattr(self, k, tuple(a + (b - a) * f for a, b in zip(s, v))
                        if isinstance(v, tuple) else s + (v - s) * f)
            self.now += self.dt
            out.append(self.e.update(self.now, self.points()))
        self.log += out
        return out

    def march(self, steps, **extra):
        out = []
        for i in range(steps):
            knee = "lk" if i % 2 else "rk"
            out += self.go(.22, **{knee: .6}, **(extra if i == 0 else {})) + self.go(.22, **{knee: 0.0})
        return out

    def ready(self):
        self.go(2.5)
        assert self.e.mode == "active", self.e.mode
        self.log = []
        return self


def pressed(states):
    return set().union(*(s.buttons for s in states))


def presses(states, button):
    on = [button in s.buttons for s in states]
    return sum(b and not a for a, b in zip([False] + on, on))


class Tests(unittest.TestCase):
    def test_idle_is_silent_with_noise(self):
        p = Player(noise=.03).ready()
        s = p.go(20)
        self.assertEqual(pressed(s), set())
        self.assertTrue(all(x.left == (0, 0) for x in s))

    def pose(self, expect, **target):
        for noise in (0, .03):
            p = Player(noise=noise).ready()
            p.go(.25, **target)
            p.go(1.0)
            p.go(.25, l=REST, r=REST, drop=0.0, tilt=0.0, lean=0.0)
            p.go(.5)
            self.assertEqual(pressed(p.log), expect, f"noise={noise}")
            self.assertEqual(p.log[-1].buttons, set())

    def test_right_raised(self): self.pose({"X"}, r=RAISED)
    def test_right_out(self): self.pose({"Y"}, r=OUT)
    def test_right_up(self): self.pose({"A"}, r=UP)
    def test_right_head(self): self.pose({"B"}, r=HEAD)
    def test_left_head(self): self.pose({"BACK"}, l=HEAD)
    def test_tilt_left(self): self.pose({"LB"}, tilt=18)
    def test_tilt_right(self): self.pose({"RB"}, tilt=-18)
    def test_whole_body_lean_is_not_a_tilt(self): self.pose(set(), lean=18)
    def test_left_raised_has_no_button(self): self.pose(set(), l=RAISED)
    def test_left_out(self): self.pose({"LB"}, l=OUT)
    def test_left_up(self): self.pose({"LT"}, l=UP)
    def test_guard(self): self.pose({"RB"}, l=CHEST, r=CHEST)
    def test_duck(self): self.pose({"RB"}, drop=.7)
    def test_both_up(self): self.pose({"RT"}, l=UP, r=UP)
    def test_both_out(self): self.pose({"START"}, l=OUT, r=OUT)

    def test_uneven_two_hand_release(self):
        p = Player().ready()
        p.go(.25, l=UP, r=UP)
        p.go(.5)
        p.go(.25, l=REST)
        p.go(.5)
        self.assertEqual(pressed(p.log), {"RT"})

    def test_attack_repeats_and_skill_taps_once(self):
        p = Player().ready()
        p.go(.2, r=RAISED)
        self.assertGreaterEqual(presses(p.go(2), "X"), 10)
        p.go(.2, r=REST)
        p.go(.2, r=OUT)
        p.go(2)
        self.assertEqual(presses(p.log, "Y"), 1)

    def test_duck_plus_skill(self):
        p = Player().ready()
        p.go(.3, drop=.7)
        p.go(.2, r=OUT)
        self.assertTrue(any(s.buttons == {"RB", "Y"} for s in p.go(.5)))

    def test_movement(self):
        for change, want in (({"x": 16 / 18 + .11}, (1, 0)), ({"x": 16 / 18 - .11}, (-1, 0)),
                             ({"size": .84}, (0, -1))):
            p = Player(style="both").ready()
            p.go(.4, **change)
            left = p.go(1)[-1].left
            for got, expected in zip(left, want):
                self.assertAlmostEqual(got, expected, delta=.05, msg=str(change))
            self.assertEqual(pressed(p.log), set(), str(change))

    def test_walk_in_place(self):
        for noise in (0, .03):
            p = Player(noise=noise, style="both").ready()
            s = p.march(12)
            self.assertTrue(all(x.left[1] > .9 for x in s[len(s) // 4:]), noise)
            self.assertEqual(pressed(s), set())
            self.assertEqual(p.go(1.2)[-1].left, (0, 0))

    def test_walk_steers_with_lean_and_survives_drift(self):
        p = Player(style="walk").ready()
        s = p.march(6, x=16 / 18 + .11)
        self.assertGreater(s[-1].left[0], .5)
        self.assertGreater(s[-1].left[1], .5)
        p = Player(style="walk").ready()
        for size in (.95, .9, .85, .8):
            p.march(4, size=size)
        self.assertEqual(p.go(1.5)[-1].left, (0, 0))

    def test_lean_forward_walks_even_without_legs(self):
        for noise in (0, .03):
            p = Player(noise=noise, style="both").ready()
            p.legs = .1
            p.go(.4, size=1.14, drop=.2)
            self.assertGreater(p.go(1)[-1].left[1], .8)
            p.go(.4, size=1.0, drop=0.0)
            self.assertEqual(p.go(1)[-1].left, (0, 0))
            self.assertEqual(pressed(p.log), set())

    def test_lean_while_marching_then_stand_up(self):
        p = Player(style="both").ready()
        p.march(4)
        p.march(8, size=1.14)
        p.go(.4, size=1.0)
        self.assertEqual(p.go(1.5)[-1].left, (0, 0))

    def test_one_knee_or_hidden_legs_do_not_walk(self):
        p = Player(style="both").ready()
        p.go(.2, rk=.6)
        p.go(.2, rk=0.0)
        p.go(1)
        self.assertTrue(all(x.left[1] == 0 for x in p.log))
        p.legs = .1
        self.assertTrue(all(x.left[1] == 0 for x in p.march(6)))

    def test_real_jump(self):
        for noise in (0, .03):
            p = Player(noise=noise).ready()
            p.go(.15, hop=.5)
            p.go(.15, hop=0.0)
            p.go(.5)
            self.assertEqual(pressed(p.log), {"A"}, noise)
            self.assertEqual(presses(p.log, "A"), 1)

    def test_each_swing_is_one_attack(self):
        for noise in (0, .03):
            p = Player(noise=noise).ready()
            p.go(.3, r=(.7, -.6))
            p.log = []
            for _ in range(3):
                p.go(.16, r=(-.8, -.6))
                p.go(.25)
                p.go(.16, r=(.7, -.6))
                p.go(.25)
            self.assertEqual(pressed(p.log), {"X"}, noise)
            self.assertEqual(presses(p.log, "X"), 6, noise)

    def test_walking_arm_sway_does_not_attack(self):
        p = Player(noise=.03).ready()
        for i in range(10):
            p.go(.4, r=(.3 if i % 2 else -.1, -1.2), l=(-.1 if i % 2 else .3, -1.2))
        self.assertEqual(pressed(p.log), set())

    def test_head_turn_moves_camera(self):
        p = Player().ready()
        for yaw, sign in ((.13, 1), (-.13, -1)):  # a comfortable, small turn
            p.go(.3, yaw=yaw)
            p.go(.3)
            held = p.go(5)
            self.assertTrue(all(s.right[0] * sign > .5 for s in held))
            p.go(.3, yaw=0.0)
            self.assertEqual(p.go(.8)[-1].right, (0, 0))

    def test_hand_joystick_holds_every_direction(self):
        mid = (.2, -.45)
        for noise in (0, .03):
            for hand, want in (((.2, 0), (0, 1)), ((.2, -.9), (0, -1)), ((.65, -.45), (-1, 0)),
                               ((-.25, -.45), (1, 0)), ((-.15, -.1), (.7, .7))):
                p = Player(noise=noise).ready()
                p.go(.3, l=mid)
                self.assertEqual(p.go(.6)[-1].left, (0, 0))
                p.go(.2, l=hand)
                p.go(.3)
                for s in p.go(5):  # never lets go while the hand is held there
                    for got, expected in zip(s.left, want):
                        self.assertAlmostEqual(got, expected, delta=.3, msg=f"{hand} {noise} {s.left}")
                p.go(.3, l=REST)
                self.assertEqual(p.go(.5)[-1].left, (0, 0))
                self.assertEqual(pressed(p.log), set())

    def test_steering_while_going_forward(self):
        for noise in (0, .03):
            p = Player(noise=noise).ready()
            p.go(.3, l=(.2, -.45))
            p.go(.4)
            turns = []
            for side in (0, .1, .2, .3, .4):  # hand stays up and tilts to the right
                p.go(.2, l=(.2 - side, 0))
                p.go(.4)
                s = p.go(1)
                turns.append(sum(x.left[0] for x in s) / len(s))
                self.assertTrue(all(x.left[1] > .4 for x in s), side)
            self.assertLess(abs(turns[0]), .1)
            self.assertGreater(turns[2], .3)
            self.assertGreater(turns[4], .7)
            steps = [b - a for a, b in zip(turns, turns[1:])]
            self.assertTrue(all(0 < d < .4 for d in steps), turns)  # gradual, no jumps
            p.go(.2, l=(.4, 0))
            p.go(.4)
            self.assertLess(p.go(.5)[-1].left[0], -.25)

    def test_chosen_centre_is_used_and_remembered(self):
        for noise in (0, .03):
            for centre in ((.35, -.15), (0, -.8)):  # outside the automatic range
                p = Player(noise=noise, centre_wait=8)
                p.go(2.5)
                self.assertEqual(p.e.mode, "centring")
                p.go(.4, l=centre)
                p.go(2)
                self.assertEqual(p.e.mode, "active")
                self.assertEqual(p.go(1)[-1].left, (0, 0))
                p.go(.3, l=REST)
                p.go(.5)
                up = (centre[0], centre[1] + .4)
                p.go(.3, l=up)  # straight to forward, without stopping in the middle
                p.go(.6)
                self.assertTrue(all(s.left[1] > .8 for s in p.go(1)))
                p.go(.3, l=(centre[0], centre[1] - .33))
                p.go(.3)
                self.assertTrue(all(s.left[1] < -.5 for s in p.go(1)))
                self.assertEqual(pressed(p.log), set())

    def test_centre_step_can_be_skipped(self):
        p = Player(centre_wait=8)
        p.go(11)
        self.assertEqual(p.e.mode, "active")
        p.go(.3, l=(.2, .05))
        self.assertGreater(p.go(.6)[-1].left[1], .6)

    def test_combos_while_moving(self):
        for hand, button in ((RAISED, "X"), (OUT, "Y"), (UP, "A"), (HEAD, "B")):
            for tilt, held in ((18, "LB"), (-18, "RB")):
                p = Player(noise=.03).ready()
                p.go(.3, l=(.2, -.45))
                p.go(.4)
                p.go(.2, l=(.2, 0), tilt=tilt)
                p.go(.4)
                s = p.go(.2, r=hand) + p.go(1)
                self.assertTrue(any(x.buttons == {held, button} for x in s), (held, button))
                self.assertTrue(all(held in x.buttons and x.left[1] > .7 for x in s), (held, button))

    def test_small_tilts_work_equally_with_joystick_shoulder_raised(self):
        for tilt, button in ((15, "LB"), (-15, "RB")):
            for noise in (0, .03):
                p = Player(noise=noise).ready()
                p.go(.3, l=(.2, -.45), shrug=.15)
                p.go(1)
                p.go(.2, l=(.2, 0), tilt=tilt)
                p.go(.4)
                self.assertTrue(all(s.buttons == {button} for s in p.go(3)), (button, noise))

    def test_tilt_with_low_hand_on_head_is_b_and_never_x(self):
        for noise in (0, .03):
            for hand in ((-.1, .35), (.05, .4), (.1, .5), (-.2, .6)):  # wrist at jaw height
                p = Player(noise=noise).ready()
                p.go(.3, l=(.2, -.45))
                p.go(.4)
                p.go(.2, l=(.2, 0), tilt=-18)
                p.go(.3)
                s = p.go(.3, r=hand) + p.go(2)
                self.assertNotIn("X", pressed(s), (hand, noise))
                self.assertTrue(all(x.buttons == {"RB", "B"} and x.left[1] > .7 for x in s[-45:]), (hand, noise))

    def test_high_joystick_hand_neither_stops_nor_pauses(self):
        p = Player().ready()
        p.go(.3, l=(.35, -.45))
        p.go(.4)
        p.go(.3, l=(.35, .5), r=HEAD)
        p.go(.3)
        self.assertTrue(all(s.left[1] > .7 and s.mode == "active" for s in p.go(2)))

    def test_raising_hand_straight_to_shoulder_goes_forward(self):
        p = Player().ready()
        p.go(.3, l=(.2, .05))
        self.assertGreater(p.go(.6)[-1].left[1], .6)

    def test_move_and_attack_together(self):
        p = Player(noise=.03).ready()
        p.go(.3, l=(.2, -.45))
        p.go(.4)
        p.go(.2, l=(.2, 0), r=RAISED)
        p.go(.5)
        s = p.go(2)
        self.assertTrue(all(x.left[1] > .7 for x in s))
        self.assertEqual(pressed(s), {"X"})

    def test_pause_and_resume(self):
        p = Player().ready()
        p.go(.4, l=HEAD, r=HEAD)
        p.go(1.5)
        p.go(.4, l=REST, r=REST)
        self.assertEqual(p.e.mode, "paused")
        self.assertEqual(pressed(p.go(.5, r=RAISED)), set())
        p.go(.4, l=HEAD, r=HEAD)
        p.go(1.5)
        p.go(.4, l=REST, r=REST)
        p.go(2)
        self.assertEqual(p.e.mode, "active")
        self.assertEqual(pressed(p.log), set())

    def test_lost_body_releases_everything(self):
        p = Player().ready()
        p.go(.3, r=HEAD)
        self.assertIn("B", p.go(.3)[-1].buttons)
        self.assertEqual(p.e.update(p.now + .03, None).buttons, set())


    def test_nod_looks_up_and_down(self):
        for noise in (0, .03):
            for pitch, sign in ((.15, 1), (-.15, -1)):
                p = Player(noise=noise).ready()
                p.go(.3, pitch=pitch)
                p.go(.3)
                held = p.go(3)
                self.assertTrue(all(s.right[1] * sign > .4 and s.right[0] == 0 for s in held))
                p.go(.3, pitch=0.0)
                self.assertEqual(p.go(.8)[-1].right, (0, 0))
                self.assertEqual(pressed(p.log), set())

    def test_tilting_does_not_look_up_or_down(self):
        for tilt in (20, -20):
            p = Player(noise=.02).ready()
            p.go(.3, tilt=tilt)
            self.assertTrue(all(s.right[1] == 0 for s in p.go(2)))

    def test_dpad(self):
        mid = (.1, -.3)
        for noise in (0, .03):
            for hand, button in (((.1, .05), "UP"), ((.1, .7), "UP"), ((.1, -.65), "DOWN"),
                                 ((-.3, -.3), "LEFT"), ((.5, -.3), "RIGHT")):
                p = Player(noise=noise).ready()
                p.go(.3, l=HEAD)
                p.go(.6)
                p.go(.3, r=mid)
                p.go(.6)
                self.assertEqual(pressed(p.log), set())
                p.go(.2, r=hand)
                p.go(.3)
                self.assertTrue(all(s.buttons == {button} for s in p.go(1.5)), (hand, noise))
                p.go(.2, r=mid)
                p.go(.4)
                p.go(.3, r=REST)
                p.go(.5)
                p.go(.3, l=REST)
                p.go(1)
                self.assertEqual(pressed(p.log), {button}, (hand, noise))
                self.assertEqual(presses(p.log, button), 1)
                self.assertEqual(p.e.mode, "active")

    def test_dpad_ends_cleanly_when_left_hand_drops_first(self):
        p = Player(noise=.03).ready()
        p.go(.3, l=HEAD)
        p.go(.3, r=(.1, -.2))
        p.go(.6)
        p.go(.3, l=REST)
        p.go(1)
        p.go(.3, r=REST)
        p.go(.5)
        self.assertEqual(pressed(p.log), set())

    def test_stick_clicks(self):
        for tilt, button in ((18, "L3"), (-18, "R3")):
            for noise in (0, .03):
                p = Player(noise=noise).ready()
                p.go(.3, l=HEAD)
                p.go(.3)
                p.go(.2, tilt=tilt)
                p.go(1)
                p.go(.2, tilt=0.0)
                p.go(.3)
                p.go(.3, l=REST)
                p.go(.5)
                self.assertEqual(pressed(p.log), {button}, noise)
                self.assertEqual(presses(p.log, button), 1)

    def test_other_games_profile(self):
        for target, button in (({"r": RAISED}, "RT"), ({"tilt": 18}, "LT")):
            p = Player(noise=.03, profile="any_game.toml").ready()
            p.go(.3, l=(.2, -.45))
            p.go(.4)
            p.go(.2, l=(.2, 0), **target)
            p.go(.5)
            self.assertTrue(all(s.buttons == {button} and s.left[1] > .7 for s in p.go(2)), button)
        p = Player(noise=.03, profile="any_game.toml").ready()
        p.go(.3, l=(.2, -.45))
        p.go(.4)
        p.go(.3, l=(.2, .8))
        s = p.go(1.5)
        self.assertTrue(all(x.left[1] > .7 for x in s))
        self.assertEqual(presses(p.log, "L3"), 1)

    def test_sitting(self):
        """Same settings, calibrated in a chair: hands on lap or armrests, legs seen or not."""
        for rest in ((.1, -1.05), (.2, -.85)):
            for legs in (.1, .99):
                for noise in (0, .03):
                    where = (rest, legs, noise)
                    p = Player(noise=noise, rest=rest, legs=legs).ready()
                    s = p.go(10)
                    self.assertEqual(pressed(s), set(), where)
                    self.assertTrue(all(x.left == (0, 0) and not x.stick_centre for x in s), where)
                    p.go(.3, l=(.2, -.4))
                    p.go(.4)
                    p.go(.2, l=(.2, 0))
                    p.go(.3)
                    self.assertTrue(all(x.left[1] > .7 for x in p.go(1)), where)
                    p.go(.2, l=(.2, -.65))
                    p.go(.3)
                    self.assertTrue(all(x.left[1] < -.4 for x in p.go(1)), where)
                    p.go(.3, l=rest)
                    p.go(.4)
                    self.assertTrue(all(x.left == (0, 0) for x in p.go(1)), where)
                    self.assertEqual(pressed(p.log), set(), where)
                    for hand, button in ((RAISED, "X"), (OUT, "Y"), (UP, "A"), (HEAD, "B")):
                        p.log = []
                        p.go(.25, r=hand)
                        p.go(.6)
                        p.go(.25, r=rest)
                        p.go(.4)
                        self.assertEqual(pressed(p.log), {button}, where)

    def test_sitting_down_needs_recalibrating(self):
        p = Player().ready()
        p.go(1, drop=1.0)
        self.assertEqual(p.go(1)[-1].buttons, {"RB"})  # looks like a duck
        p.go(.4, l=HEAD, r=HEAD)
        p.go(1.5)
        p.go(.4, l=REST, r=REST)
        p.go(.4, l=HEAD, r=HEAD)
        p.go(1.5)
        p.go(.4, l=REST, r=REST)
        p.go(2)
        self.assertEqual(p.e.mode, "active")
        self.assertEqual(p.go(1)[-1].buttons, set())


if __name__ == "__main__":
    unittest.main()
