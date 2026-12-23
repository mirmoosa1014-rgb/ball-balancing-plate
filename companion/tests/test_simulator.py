import unittest
from math import cos, hypot, pi, sin

from balancer.firmware import CFG
from balancer.hub import NUDGE_SPEED
from balancer.simulator import GRAVITY, ROLLING, Simulator
from balancer.trajectories import PATHS, SET_INTERVAL


def balanced(seed=1):
    sim = Simulator(seed)
    sim.command("PID")
    sim.advance(1)
    return sim


class PlantTest(unittest.TestCase):
    def tilted(self, pitch, roll):
        """Hold a fixed tilt by bypassing the controller."""
        sim = Simulator(1)
        sim._control = lambda: None
        from balancer.control import servo_pulses

        sim.pulses = servo_pulses(pitch, roll)
        sim.advance(0.5)
        sim.drop(0, 0)
        sim.advance(0.5)
        return sim

    def test_positive_pitch_rolls_toward_plus_x(self):
        sim = self.tilted(1, 0)
        ideal = 0.5 * ROLLING * GRAVITY * sin(pi / 180) * 0.5**2
        self.assertAlmostEqual(sim.x, ideal, delta=0.1 * ideal)
        self.assertAlmostEqual(sim.y, 0, delta=1)

    def test_positive_roll_rolls_toward_minus_y(self):
        self.assertLess(self.tilted(0, 1).y, -10)

    def test_ball_stays_put_on_a_level_plate(self):
        sim = Simulator(1)
        sim.drop(20, 10)
        sim.advance(2)
        self.assertEqual((sim.x, sim.y), (20, 10))

    def test_ball_leaves_at_the_edge_and_the_plate_levels(self):
        sim = balanced()
        sim.nudge(600, 0)
        sim.advance(3)
        self.assertFalse(sim.on_plate)
        self.assertFalse(sim.sample().ball)
        self.assertEqual((sim.pitch, sim.roll), (0, 0))


class ControlLoopTest(unittest.TestCase):
    def test_runs_at_50_hz_with_limited_tilt(self):
        sim = Simulator(1)
        sim.drop(-60, 30)
        sim.command("PID")
        samples = sim.advance(4)
        self.assertEqual(len(samples), 200)
        self.assertAlmostEqual(samples[1].t - samples[0].t, CFG.DT)
        for a, b in zip(samples, samples[1:]):
            self.assertLessEqual(abs(b.pitch - a.pitch), CFG.STEP_DEG + 1e-9)
            self.assertLessEqual(max(abs(b.pitch), abs(b.roll)), CFG.TILT_LIMIT)

    def test_reaches_the_setpoint_on_both_axes(self):
        sim = balanced()
        sim.command("SET 25 -15")
        sim.advance(6)
        self.assertLess(hypot(sim.x - 25, sim.y + 15), 2.5)

    def test_recovers_from_the_dashboard_nudge_in_every_direction(self):
        for k in range(12):
            sim = balanced(k)
            sim.nudge(NUDGE_SPEED * cos(k * pi / 6), NUDGE_SPEED * sin(k * pi / 6))
            sim.advance(6)
            self.assertTrue(sim.on_plate, k)
            self.assertLess(hypot(sim.x, sim.y), 3, k)

    def test_circle_mode_moves_the_goal_on_a_25_mm_radius(self):
        sim = balanced()
        sim.command("CIRCLE")
        for s in sim.advance(20):
            self.assertAlmostEqual(hypot(s.set_x, s.set_y), CFG.CIRCLE_MM)
        self.assertTrue(sim.on_plate)

    def test_short_dropout_holds_tilt_and_long_dropout_levels(self):
        sim = balanced()
        sim.command("SET 40 0")
        sim.advance(0.2)
        held = sim.pitch
        self.assertGreater(held, 0.3)
        sim.on_plate = False
        sim.advance(0.1)
        self.assertEqual(sim.pitch, held)
        self.assertGreater(sim.missed, 0)
        sim.advance(1)
        self.assertEqual((sim.pitch, sim.missed), (0, 0))


class TrajectoryTest(unittest.TestCase):
    def run_path(self, name, interval):
        path, period = PATHS[name]
        sim = balanced()
        for i in range(int(2 * period / interval)):
            self.assertEqual(sim.command("SET {:.2f} {:.2f}".format(*path(i * interval / period % 1))), ["OK"])
            sim.advance(interval)
        return sim

    def test_paths_stay_on_the_plate_at_the_chosen_rate(self):
        for name in PATHS:
            self.assertTrue(self.run_path(name, SET_INTERVAL).on_plate, name)

    def test_streaming_set_too_fast_loses_the_ball(self):
        """Documents why SET_INTERVAL exists: each SET clears the D term's history."""
        self.assertFalse(self.run_path("square", 0.05).on_plate)


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.sim = Simulator(1)

    def test_accepts_every_documented_command(self):
        for line in ("HOME", "SWEEP", "TOUCH", "PID", "CIRCLE", "P 0.05", "I 0", "D 10",
                     "TRIM 1 -0.5", "SET 5 -3", "SET 76 -45.5"):
            self.assertEqual(self.sim.command(line), ["OK"], line)
        self.assertEqual(
            self.sim.command("STATUS"),
            ["CIRCLE P I D=0.05000 0.00000 10.00000 TRIM=-0.50 0.00 0.00 SET=76.00 -45.50"],
        )

    def test_rejects_what_the_firmware_rejects(self):
        for line in ("home", "P", "P 11", "P -1", "P nan", "TRIM 4 0", "TRIM 1.5 0", "TRIM 1 11",
                     "SET 77 0", "SET 0 46", "SET 1 2 3", "SET 1 x", "PID 1", "SET 1 " + "0" * 48):
            self.assertEqual(self.sim.command(line), ["ERR"], line)
        self.assertEqual(self.sim.command(""), [])

    def test_changes_reset_controller_history_and_status_does_not(self):
        for line, resets in (("SET 1 1", True), ("P 0.05", True), ("TRIM 1 0", True), ("PID", True),
                             ("STATUS", False), ("SET 99 0", False)):
            self.sim.cx.velocity, self.sim.cx.integral, self.sim.cx.ready = 5.0, 0.5, True
            self.sim.command(line)
            self.assertEqual(self.sim.cx.ready, not resets, line)
            self.assertEqual(self.sim.cx.velocity, 0 if resets else 5, line)


if __name__ == "__main__":
    unittest.main()
