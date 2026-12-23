import random
import re
import shutil
import subprocess
import tempfile
import unittest
from math import degrees
from pathlib import Path

from balancer.control import HOME_CRANK, Controller, plate_pose, servo_angles, servo_pulses
from balancer.firmware import CFG, CONFIG_H, MAX_LINE, MODES, parse_config

FIRMWARE = CONFIG_H.parent
SHIM = Path(__file__).parent / "shim"
COMPILER = shutil.which("g++") or shutil.which("c++") or shutil.which("clang++")


class ConfigTest(unittest.TestCase):
    def test_reads_the_documented_constants(self):
        self.assertEqual((CFG.WIDTH_MM, CFG.HEIGHT_MM), (152, 91))
        self.assertEqual((CFG.R_base, CFG.R_plate, CFG.L_crank, CFG.L_link), (55, 55, 35, 60))
        self.assertEqual((CFG.KP, CFG.KI, CFG.KD), (0.055, 0.002, 0.026))
        self.assertEqual((CFG.TILT_LIMIT, CFG.STEP_DEG, CFG.LIMIT_DEG), (5, 0.2, 28))
        self.assertAlmostEqual(CFG.DT, 0.02)
        self.assertAlmostEqual(CFG.US_PER_DEG, 1000 / 180)
        self.assertEqual(CFG.AZIMUTH, (0, 120, 240))
        self.assertEqual(CFG.DIR_SIGN, (1, 1, 1))

    def test_handles_comments_and_expressions(self):
        cfg = parse_config("constexpr float A=.5f, B=A*4e1f; // C=1\nconstexpr int D[]={1,-2};")
        self.assertEqual((cfg.A, cfg.B, cfg.D), (0.5, 20, (1, -2)))

    def test_mode_names_and_line_length_match_the_sketch(self):
        sketch = (FIRMWARE / "ball_balancer.ino").read_text()
        names = re.search(r"names\[\]=\{([^}]*)\}", sketch)[1]
        self.assertEqual(tuple(re.findall(r'"(\w+)"', names)), MODES)
        self.assertEqual(int(re.search(r"char line\[(\d+)\]", sketch)[1]) - 1, MAX_LINE)


@unittest.skipUnless(COMPILER, "needs a C++ compiler")
class CompiledParityTest(unittest.TestCase):
    """Compiles the real pid.h and kinematics.h and compares them with the Python port."""

    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        cls.binary = Path(cls.directory.name) / "parity"
        command = [COMPILER, "-std=c++17", "-w", f"-I{SHIM}", f"-I{FIRMWARE}"]
        subprocess.run([*command, SHIM / "parity.cpp", "-o", cls.binary], check=True)

    def firmware(self, lines):
        run = subprocess.run(
            [self.binary], input="\n".join(lines), capture_output=True, text=True, check=True
        )
        return run.stdout.splitlines()

    def test_controller(self):
        rng = random.Random(1)
        controller, lines, expected = Controller(), [], []
        measured = 0.0
        for i in range(3000):
            if i % 300 == 0:
                lines.append("r")
                controller.reset()
                gains = [rng.uniform(0, 0.2), rng.uniform(0, 0.05), rng.uniform(0, 0.1)]
            goal = 50.0 if i % 200 < 100 else -20.0
            measured = max(-76.0, min(76.0, measured + rng.uniform(-3, 3)))
            dt = CFG.DT * rng.choice((1, 1, 1, 3))
            lines.append(f"u {goal} {measured!r} {dt} {' '.join(map(repr, gains))}")
            expected.append(controller.update(goal, measured, dt, gains))
        for got, want in zip(self.firmware(lines), expected, strict=True):
            self.assertAlmostEqual(float(got), want, delta=2e-4)

    def test_servo_pulses(self):
        rng = random.Random(2)
        lines, expected = [], []
        for _ in range(2000):
            pitch, roll = rng.uniform(-5, 5), rng.uniform(-5, 5)
            trim = [rng.uniform(-10, 10) for _ in range(3)]
            lines.append(f"m {pitch!r} {roll!r} {' '.join(map(repr, trim))}")
            expected.append(servo_pulses(pitch, roll, trim))
        differing = 0
        for got, want in zip(self.firmware(lines), expected, strict=True):
            for a, b in zip(map(int, got.split()), want):
                self.assertLessEqual(abs(a - b), 1)  # float vs double at a rounding edge
                differing += a != b
        self.assertLess(differing, 10)


class KinematicsTest(unittest.TestCase):
    def test_neutral_crank_matches_the_readme(self):
        self.assertAlmostEqual(degrees(HOME_CRANK), -0.056, places=3)
        self.assertEqual(servo_pulses(0, 0), [1500, 1500, 1500])

    def test_forward_kinematics_inverts_the_firmware_solution(self):
        for pitch in (-5, -1.5, 0, 2, 5):
            for roll in (-5, 0, 0.7, 5):
                got = plate_pose(servo_angles(pitch, roll))
                for a, b in zip(got, (pitch, roll, CFG.Z_neutral)):
                    self.assertAlmostEqual(a, b, places=5)

    def test_sign_conventions(self):
        self.assertLess(servo_angles(2, 0)[0], 0)  # positive pitch lowers +X, where S1 sits
        s2, s3 = servo_angles(0, 2)[1:]
        self.assertGreater(s2, 0)  # positive roll raises +Y
        self.assertLess(s3, 0)


if __name__ == "__main__":
    unittest.main()
