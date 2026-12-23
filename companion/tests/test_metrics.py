import unittest
from math import exp, log, pi, sqrt

from balancer.metrics import Metrics, StepResponse
from balancer.protocol import Sample

DT = 0.02


def sample(t, x, y=0.0, target=(0.0, 0.0), ball=True):
    return Sample(t, x, y, *target, 0.0, 0.0, ball)


def second_order(t, zeta, omega):
    """Unit step response of an underdamped second-order system."""
    from math import atan2, sin

    damped = omega * sqrt(1 - zeta**2)
    return 1 - exp(-zeta * omega * t) / sqrt(1 - zeta**2) * sin(
        damped * t + atan2(sqrt(1 - zeta**2), zeta)
    )


class StepResponseTest(unittest.TestCase):
    def test_matches_second_order_theory(self):
        zeta, omega, size = 0.5, 3.0, 50.0
        step = StepResponse(0, (-25, 0), (25, 0))
        times = [i * DT for i in range(600)]
        for t in times:
            step.feed(sample(t, -25 + size * second_order(t, zeta, omega), target=(25, 0)))
        overshoot = 100 * exp(-zeta * pi / sqrt(1 - zeta**2))
        settling = max(t for t in times if abs(second_order(t, zeta, omega) - 1) > 0.05)
        self.assertEqual(step.state, "done")
        self.assertAlmostEqual(step.overshoot, overshoot, delta=0.1)
        self.assertAlmostEqual(step.settling, settling, delta=DT)
        self.assertLess(step.steady_error, 1)

    def test_first_order_has_no_overshoot_and_keeps_its_offset(self):
        step = StepResponse(0, (0, 0), (0, 40))
        for i in range(600):
            step.feed(sample(i * DT, 0, 39 * (1 - exp(-i * DT / 0.5)), target=(0, 40)))
        self.assertEqual(step.overshoot, 0)
        # HOLD ends about 3.8 s in, while the 1 mm offset is still approaching.
        self.assertAlmostEqual(step.steady_error, 1, delta=0.1)
        # 5 % of 40 mm is a 2 mm band, reached when 39*exp(-t/0.5) = 1
        self.assertAlmostEqual(step.settling, 0.5 * log(39), delta=DT)

    def test_leaving_the_band_restarts_settling(self):
        step = StepResponse(0, (0, 0), (20, 0))
        for i in range(300):
            t = i * DT
            step.feed(sample(t, 20 if t < 1 or t > 1.5 else 30, target=(20, 0)))
        self.assertAlmostEqual(step.settling, 1.5, delta=2 * DT)

    def test_reports_timeout_and_loss(self):
        step = StepResponse(0, (0, 0), (20, 0))
        for i in range(1100):
            step.feed(sample(i * DT, 0, target=(20, 0)))
        self.assertEqual((step.state, step.settling), ("timeout", None))
        step = StepResponse(0, (0, 0), (20, 0))
        step.feed(sample(0.1, 1, ball=False))
        self.assertEqual(step.state, "running")  # shorter than the firmware's own dropout limit
        step.feed(sample(0.3, 1, ball=False))
        self.assertEqual(step.state, "lost")


class MetricsTest(unittest.TestCase):
    def test_setpoint_change_starts_a_measurement_from_the_previous_sample(self):
        metrics = Metrics()
        metrics.feed(sample(1.0, 2))
        self.assertIsNone(metrics.report())
        metrics.feed(sample(1.05, 2.5, target=(30, 0)))
        self.assertEqual((metrics.current.t0, metrics.current.start), (1.0, (2, 0)))

    def test_finished_result_survives_until_the_next_step(self):
        metrics = Metrics()
        metrics.feed(sample(0, 0))
        for i in range(1, 200):
            metrics.feed(sample(i * DT, 30, target=(30, 0)))
        done = metrics.report()
        self.assertEqual(done["state"], "done")
        metrics.feed(sample(5, 60, target=(30, 0)))
        self.assertEqual(metrics.report(), done)
        metrics.feed(sample(5.1, 60, target=(0, 0)))
        self.assertEqual(metrics.report()["state"], "running")

    def test_tracking_reports_rms_instead_of_steps(self):
        metrics = Metrics()
        metrics.track()
        for i in range(100):
            metrics.feed(sample(i * DT, i + 3, 4, target=(i, 0)))
        self.assertEqual(metrics.report()["kind"], "tracking")
        self.assertAlmostEqual(metrics.report()["rms"], 5)

    def test_nudge_measures_recovery_from_the_setpoint(self):
        metrics = Metrics()
        metrics.feed(sample(0, 0))
        metrics.nudge()
        for i in range(1, 300):
            metrics.feed(sample(i * DT, 25 if i < 50 else 0))
        report = metrics.report()
        self.assertEqual((report["kind"], report["state"], report["peak"]), ("nudge", "done", 25))
        self.assertAlmostEqual(report["settling"], 49 * DT)

    def test_new_ball_after_a_loss_is_measured(self):
        metrics = Metrics()
        metrics.arm()
        metrics.feed(sample(0, 30))
        metrics.feed(sample(1, 30, ball=False))
        self.assertEqual(metrics.report()["state"], "lost")
        metrics.feed(sample(2, -20))
        self.assertEqual(metrics.current.start, (-20, 0))


if __name__ == "__main__":
    unittest.main()
