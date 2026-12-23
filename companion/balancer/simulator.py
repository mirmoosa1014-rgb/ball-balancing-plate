"""Real-time plant model driven by a port of ball_balancer.ino.

The controller side (commands, panel filter, dropout handling, PID, slew limit, pulse
rounding) follows the firmware. The plant side (servo lag, touch noise, rolling
resistance) uses the assumed values below; they are estimates until measured on hardware.
"""

import random
import re
from math import cos, floor, hypot, pi, radians, sin

from .control import Controller, constrain, plate_pose, servo_pulses
from .firmware import CFG, MAX_LINE, MODES
from .protocol import Sample

STEP_US = 1000
PANEL_US = 8800  # four touch.h phases: 1.5 ms settle plus six ADC reads each
SERVO_FRAME_US = 20000
GRAVITY = 9806.65  # mm/s^2
ROLLING = 5 / 7  # solid sphere rolling without slip

# Assumed plant values.
SERVO_TAU = 0.03  # s
SERVO_RATE = 300.0  # deg/s, MG996R class at 5 V
ROLLING_RESISTANCE = 0.0005  # steel ball on the panel's film surface
ADC_NOISE = 0.7  # counts, standard deviation

_NUMBER = re.compile(r"[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?")


class Simulator:
    def __init__(self, seed=None):
        self.random = random.Random(seed)
        self.us = 0
        self.mode = "HOME"
        self.gains = [CFG.KP, CFG.KI, CFG.KD]
        self.trim = [CFG.TRIM_S1, CFG.TRIM_S2, CFG.TRIM_S3]
        self.sx = self.sy = self.goal_x = self.goal_y = 0.0
        self.pitch = self.roll = 0.0  # commanded, as in the firmware
        self.epoch = 0
        self.missed = 0
        self.cx, self.cy = Controller(), Controller()

        self.panel_x = self.panel_y = 0.0
        self.raw = (-1, -1)
        self.contact = self.seeded = False
        self.lost = True
        self.last_contact = 0

        self.pulses = servo_pulses(0, 0, self.trim)
        self.frame = self.pulses
        self.angles = [self._angle(p) for p in self.pulses]
        self.pose = plate_pose(self.angles)
        self._solved = self.angles[:]

        self.x = self.y = self.vx = self.vy = 0.0
        self.on_plate = True

    # Disturbances

    def nudge(self, vx, vy):
        """Add an instant velocity change in mm/s."""
        self.vx += vx
        self.vy += vy

    def drop(self, x, y):
        self.x, self.y = x, y
        self.vx = self.vy = 0.0
        self.on_plate = True

    # Serial commands, mirroring command() in the sketch

    def command(self, line):
        """Handle one line and return the firmware's reply lines."""
        if len(line) > MAX_LINE:
            return ["ERR"]
        op, *tokens = line.split() or [""]
        if not op:
            return []
        if len(tokens) > 2 or not all(_NUMBER.fullmatch(t) for t in tokens):
            return ["ERR"]
        args = [float(t) for t in tokens]
        if op == "STATUS" and not args:
            return [self.status()]
        if op in MODES and not args:
            self.mode = op
            self.epoch = self.us // 1000
        elif op in ("P", "I", "D") and len(args) == 1 and 0 <= args[0] <= 10:
            self.gains["PID".index(op)] = args[0]
        elif (
            op == "TRIM"
            and len(args) == 2
            and args[0] in (1, 2, 3)
            and abs(args[1]) <= CFG.TRIM_LIMIT
        ):
            self.trim[int(args[0]) - 1] = args[1]
        elif (
            op == "SET"
            and len(args) == 2
            and abs(args[0]) <= CFG.WIDTH_MM / 2
            and abs(args[1]) <= CFG.HEIGHT_MM / 2
        ):
            self.sx, self.sy = args
        else:
            return ["ERR"]
        self._reset_control()
        return ["OK"]

    def status(self):
        gains = " ".join(f"{g:.5f}" for g in self.gains)
        trim = " ".join(f"{t:.2f}" for t in self.trim)
        return f"{self.mode} P I D={gains} TRIM={trim} SET={self.sx:.2f} {self.sy:.2f}"

    # Time stepping

    def advance(self, seconds):
        """Run the model forward and return one Sample per 50 Hz control tick."""
        samples = []
        for _ in range(round(seconds * 1e6 / STEP_US)):
            self.us += STEP_US
            self._physics(STEP_US * 1e-6)
            if self.us // PANEL_US != (self.us - STEP_US) // PANEL_US:
                self._read_panel()
            if self.us - self.last_contact > CFG.LOSS_US:
                self.lost = True
            if self.us % CFG.PERIOD_US == 0:
                self._control()
                samples.append(self.sample())
        return samples

    def sample(self):
        tracking = self.mode in ("PID", "CIRCLE")
        return Sample(
            self.us / 1e6,
            self.panel_x,
            self.panel_y,
            self.goal_x if tracking else self.sx,
            self.goal_y if tracking else self.sy,
            self.pitch,
            self.roll,
            self.contact,
        )

    # Firmware side

    def _reset_control(self):
        self.cx.reset()
        self.cy.reset()
        self.missed = 0

    def _control(self):
        px = py = 0.0
        phase = 2 * pi * ((self.us // 1000 - self.epoch) % CFG.TOUR_MS) / CFG.TOUR_MS
        if self.mode == "SWEEP":
            px, py = CFG.SWEEP_DEG * cos(phase), CFG.SWEEP_DEG * sin(phase)
        elif self.mode in ("PID", "CIRCLE"):
            circle = self.mode == "CIRCLE"
            self.goal_x = CFG.CIRCLE_MM * cos(phase) if circle else self.sx
            self.goal_y = CFG.CIRCLE_MM * sin(phase) if circle else self.sy
            if self.lost:
                self._reset_control()
            elif not self.contact:
                self.missed += 1
                return
            if self.contact:
                self.lost = False
                dt = CFG.DT * (1 + self.missed)
                self.missed = 0
                px = self.cx.update(self.goal_x, self.panel_x, dt, self.gains)
                py = -self.cy.update(self.goal_y, self.panel_y, dt, self.gains)
        self.pitch += constrain(px - self.pitch, -CFG.STEP_DEG, CFG.STEP_DEG)
        self.roll += constrain(py - self.roll, -CFG.STEP_DEG, CFG.STEP_DEG)
        self.pulses = servo_pulses(self.pitch, self.roll, self.trim)

    def _read_panel(self):
        if not self.on_plate:
            self.contact = self.seeded = False
            self.raw = (-1, -1)
            return
        alpha = CFG.EMA if self.seeded else 1.0
        rx, mx = self._axis(self.x, CFG.WIDTH_MM, CFG.RAW_X_MIN, CFG.RAW_X_MAX, CFG.INVERT_X)
        ry, my = self._axis(self.y, CFG.HEIGHT_MM, CFG.RAW_Y_MIN, CFG.RAW_Y_MAX, CFG.INVERT_Y)
        self.raw = (rx, ry)
        self.panel_x += alpha * (mx - self.panel_x)
        self.panel_y += alpha * (my - self.panel_y)
        self.contact = self.seeded = True
        self.last_contact = self.us

    def _axis(self, position, size, low, high, invert):
        """Position -> noisy ADC count -> mm, using the panel calibration from config.h."""
        sign = -1 if invert else 1
        ideal = low + (sign * position / size + 0.5) * (high - low)
        raw = constrain(floor(ideal + self.random.gauss(0.5, ADC_NOISE)), low, high)
        return raw, sign * ((raw - low) * size / (high - low) - size / 2)

    # Plant side

    @staticmethod
    def _angle(pulse):
        return (pulse - CFG.MID_US) / CFG.US_PER_DEG

    def _physics(self, dt):
        if self.us % SERVO_FRAME_US == 0:
            self.frame = self.pulses
        limit = SERVO_RATE * dt
        for i, pulse in enumerate(self.frame):
            step = (self._angle(pulse) - self.angles[i]) * dt / SERVO_TAU
            self.angles[i] += constrain(step, -limit, limit)
        if max(abs(a - b) for a, b in zip(self.angles, self._solved)) > 1e-3:
            self.pose = plate_pose(self.angles, self.pose)
            self._solved = self.angles[:]
        if not self.on_plate:
            return

        # Positive pitch lowers +X; positive roll raises +Y.
        ax = ROLLING * GRAVITY * sin(radians(self.pose[0]))
        ay = -ROLLING * GRAVITY * sin(radians(self.pose[1]))
        self.vx += ax * dt
        self.vy += ay * dt
        speed = hypot(self.vx, self.vy)
        drag = ROLLING * GRAVITY * ROLLING_RESISTANCE * dt
        scale = 1 - drag / speed if speed > drag else 0.0
        self.vx *= scale
        self.vy *= scale
        self.x += self.vx * dt
        self.y += self.vy * dt
        if abs(self.x) > CFG.WIDTH_MM / 2 or abs(self.y) > CFG.HEIGHT_MM / 2:
            self.on_plate = False
            self.vx = self.vy = 0.0
