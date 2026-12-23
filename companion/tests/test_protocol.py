import unittest

from balancer import protocol
from balancer.firmware import MAX_LINE
from balancer.protocol import Ack, Sample, Status, Touch, parse_line


class ParseTest(unittest.TestCase):
    # The next three lines were captured from the compiled firmware running in simavr.
    def test_telemetry(self):
        line = "t=11969 mm=-14.31,20.52 set=-19.88,15.16 tilt=0.02,0.09 ball=1\r\n"
        self.assertEqual(
            parse_line(line), Sample(11.969, -14.31, 20.52, -19.88, 15.16, 0.02, 0.09, True)
        )

    def test_status(self):
        line = "HOME P I D=0.05500 0.00200 0.02600 TRIM=0.00 0.00 0.00 SET=0.00 0.00"
        self.assertEqual(
            parse_line(line), Status("HOME", (0.055, 0.002, 0.026), (0, 0, 0), (0, 0))
        )

    def test_touch(self):
        self.assertEqual(
            parse_line("raw=-1,-1 mm=20.41,-10.01 ball=0"), Touch((-1, -1), 20.41, -10.01, False)
        )

    def test_replies(self):
        self.assertEqual(parse_line("OK\r"), Ack(True))
        self.assertEqual(parse_line("ERR"), Ack(False))

    def test_torn_or_garbled_lines_are_ignored(self):
        good = "t=500 mm=1.00,2.00 set=0.00,0.00 tilt=0.10,-0.20 ball=1"
        self.assertIsNotNone(parse_line(good))
        for bad in ("", good[4:], good[:-1], good[:20] + good, good.replace("1.00", "nan"),
                    good.replace("ball=1", "ball=2"), "\ufffd\ufffd"):
            self.assertIsNone(parse_line(bad), bad)

    def test_format_round_trip(self):
        s = Sample(12.34, -76, 45.5, 25, -25, -5, 5, False)
        self.assertEqual(parse_line(protocol.format_telemetry(s)), s)


class CommandTest(unittest.TestCase):
    def test_builds_firmware_syntax(self):
        self.assertEqual(protocol.set_command(5, -3), "SET 5.00 -3.00")
        self.assertEqual(protocol.gain_command("P", 0.055), "P 0.05500")
        self.assertEqual(protocol.trim_command(1, -0.5), "TRIM 1 -0.50")

    def test_longest_commands_fit_the_line_buffer(self):
        for line in (protocol.set_command(-76, -45.5), protocol.gain_command("D", 10),
                     protocol.trim_command(3, -10)):
            self.assertLessEqual(len(line), MAX_LINE)

    def test_rejects_bad_values_before_they_reach_the_wire(self):
        for build, args in ((protocol.set_command, (77, 0)), (protocol.set_command, (float("nan"), 0)),
                            (protocol.gain_command, ("P", 11)), (protocol.gain_command, ("X", 1)),
                            (protocol.trim_command, (4, 0)), (protocol.mode_command, ("PID\nHOME",))):
            with self.assertRaises(ValueError):
                build(*args)


if __name__ == "__main__":
    unittest.main()
