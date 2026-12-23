import csv
import io
import sys
import time
import unittest

from balancer.hub import CSV_HEADER, Hub
from balancer.trajectories import SET_INTERVAL

if sys.platform != "win32":
    from .fake_uno import FakeUno


@unittest.skipIf(sys.platform == "win32", "needs pseudo-terminals")
class LiveTest(unittest.TestCase):
    def connect(self, **options):
        self.uno = FakeUno(**options)
        self.hub = Hub()
        self.hub.connect(self.uno.port)
        self.addCleanup(self.uno.close)
        self.addCleanup(self.hub.close)
        self.assertTrue(self.until(lambda: self.hub.connected), self.hub.note)

    def until(self, condition, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.hub.tick()
            if condition():
                return True
            time.sleep(0.005)
        return False

    def commands(self):
        return [c for _, c in self.uno.received]

    def test_balances_and_records_telemetry(self):
        self.connect()
        self.uno.sim.drop(20, 10)
        self.hub.set_target(0, 0)
        self.assertTrue(self.until(lambda: len(self.hub.history) > 20))
        self.assertEqual(self.commands(), ["SET 0.00 0.00", "PID"])
        self.assertEqual(self.hub.mode, "PID")
        times = [row[0].t for row in self.hub.history]
        self.assertEqual(times, sorted(times))
        rows = list(csv.reader(io.StringIO(self.hub.csv())))
        self.assertEqual(rows[0], CSV_HEADER)
        self.assertEqual(rows[1][1:3], ["live", "PID"])
        self.assertEqual(len(rows), len(self.hub.history) + 1)

    def test_state_follows_acknowledged_commands_only(self):
        self.connect(mute=("I 0.01000",))
        self.hub.set_gain("P", 0.08)
        self.assertEqual(self.hub.gains[0], 0.055)
        self.assertTrue(self.until(lambda: self.hub.gains[0] == 0.08))
        self.hub.set_gain("I", 0.01)
        self.assertTrue(self.until(lambda: "No reply" in self.hub.note))
        self.assertEqual(self.hub.gains[1], 0.002)
        self.hub.set_trim(2, -1.5)
        self.assertTrue(self.until(lambda: self.hub.trim[1] == -1.5))

    def test_queue_keeps_the_newest_value_and_home_comes_first(self):
        self.connect()
        self.hub.set_gain("P", 0.01)
        for i in range(20):
            self.hub.link.send(f"SET {i}.00 0.00")
        self.assertTrue(self.until(self.hub.link.idle))
        self.assertLessEqual(len([c for c in self.commands() if c.startswith("SET")]), 2)
        self.assertEqual(self.commands()[-1], "SET 19.00 0.00")
        self.hub.set_gain("P", 0.02)
        self.hub.set_target(1, 1)
        self.hub.set_mode("HOME")
        self.assertTrue(self.until(self.hub.link.idle))
        self.assertNotIn("PID", self.commands())
        self.assertEqual(self.commands()[-1], "HOME")

    def test_figure8_streams_at_the_safe_rate(self):
        self.connect()
        self.hub.run_preset("figure8")
        self.until(lambda: False, timeout=3)
        times = [t for t, c in self.uno.received if c.startswith("SET")]
        self.assertGreaterEqual(len(times), 5)
        gaps = [b - a for a, b in zip(times, times[1:])]
        self.assertGreater(min(gaps), SET_INTERVAL - 0.12)  # the fake UNO polls every 50 ms
        self.assertEqual(self.hub.state()["metrics"]["kind"], "tracking")

    def test_touch_mode_and_board_reset(self):
        self.connect()
        self.uno.sim.drop(20, 10)
        self.hub.set_mode("TOUCH")
        self.assertTrue(self.until(lambda: self.hub.history and self.hub.history[-1][0].ball))
        self.assertGreater(self.hub.raw[0], 512)
        self.uno.reboot()
        self.assertTrue(self.until(lambda: self.hub.mode == "HOME"))
        self.assertIn("restarted", self.hub.note)

    def test_refuses_commands_when_not_connected(self):
        hub = Hub()
        hub.use_live()
        with self.assertRaises(ValueError):
            hub.set_mode("PID")
        with self.assertRaises(ValueError):
            hub.nudge()
        hub.connect("/dev/does-not-exist")
        self.assertIn("Could not open", hub.note)
        self.assertFalse(hub.connected)


if __name__ == "__main__":
    unittest.main()
