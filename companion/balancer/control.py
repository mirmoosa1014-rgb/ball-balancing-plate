"""Ports of pid.h and kinematics.h, plus the forward kinematics the simulator needs."""

from math import acos, atan2, cos, degrees, hypot, radians, sin, sqrt

from .firmware import CFG

AXES = [(cos(radians(a)), sin(radians(a))) for a in CFG.AZIMUTH]


def constrain(value, low, high):
    return low if value < low else high if value > high else value


def arduino_round(value):
    """Arduino's round(): halves go away from zero, unlike Python's."""
    return int(value + 0.5) if value >= 0 else int(value - 0.5)


class Controller:
    """One axis of pid.h: derivative on measurement, clamped conditional integration."""

    def __init__(self):
        self.previous = 0.0
        self.reset()

    def reset(self):
        self.integral = self.velocity = 0.0
        self.ready = False

    def update(self, goal, measured, dt, gains):
        kp, ki, kd = gains
        rate = (measured - self.previous) / dt if self.ready else 0.0
        self.ready = True
        self.previous = measured
        self.velocity += CFG.D_ALPHA * (rate - self.velocity)
        error = goal - measured
        candidate = constrain(self.integral + ki * error * dt, -CFG.I_LIMIT, CFG.I_LIMIT)
        pd = kp * error - kd * self.velocity
        if abs(pd + candidate) <= CFG.TILT_LIMIT or (pd + candidate) * error < 0:
            self.integral = candidate
        return constrain(pd + self.integral, -CFG.TILT_LIMIT, CFG.TILT_LIMIT)


def crank(r, z):
    c = (r * r + z * z + CFG.L_crank**2 - CFG.L_link**2) / (2 * CFG.L_crank * hypot(r, z))
    return atan2(z, r) - acos(constrain(c, -1.0, 1.0))


HOME_CRANK = crank(CFG.R_plate - CFG.R_base, CFG.Z_neutral)


def plate_joints(pitch, roll, height=CFG.Z_neutral):
    """Radial offset from the base pivot and height of each plate joint, in mm."""
    p, r = radians(pitch), radians(roll)
    theta = sqrt(p * p + r * r)
    s = sin(theta) / theta if theta > 0 else 1.0
    k = s * s / (1 + cos(theta))
    a, b, d = 1 - k * p * p, k * p * r, 1 - k * r * r
    tx, ty = CFG.R_plate * (a - d) / 2, -CFG.R_plate * b
    return [
        (
            x * tx + y * ty + CFG.R_plate * (a * x * x + 2 * b * x * y + d * y * y) - CFG.R_base,
            height + CFG.R_plate * s * (r * y - p * x),
        )
        for x, y in AXES
    ]


def servo_angles(pitch, roll, trim=(0, 0, 0)):
    """Servo offsets from 1500 us in degrees, including trim and the +/-LIMIT_DEG clamp."""
    return [
        trim[i]
        + constrain(
            CFG.DIR_SIGN[i] * degrees(crank(radial, z) - HOME_CRANK), -CFG.LIMIT_DEG, CFG.LIMIT_DEG
        )
        for i, (radial, z) in enumerate(plate_joints(pitch, roll))
    ]


def servo_pulses(pitch, roll, trim=(0, 0, 0)):
    """The microsecond values Plate::move() writes."""
    return [
        constrain(CFG.MID_US + arduino_round(a * CFG.US_PER_DEG), CFG.MIN_US, CFG.MAX_US)
        for a in servo_angles(pitch, roll, trim)
    ]


def _link_errors(pose, cranks):
    pitch, roll, height = pose
    return [
        hypot(radial - CFG.L_crank * cos(q), z - CFG.L_crank * sin(q)) - CFG.L_link
        for (radial, z), q in zip(plate_joints(pitch, roll, height), cranks)
    ]


def plate_pose(angles, guess=(0.0, 0.0, CFG.Z_neutral)):
    """Forward kinematics: servo offsets in degrees -> (pitch, roll, centre height).

    Newton's method on the three link-length constraints.
    """
    cranks = [HOME_CRANK + CFG.DIR_SIGN[i] * radians(a) for i, a in enumerate(angles)]
    pose = list(guess)
    for _ in range(8):
        err = _link_errors(pose, cranks)
        if max(map(abs, err)) < 1e-7:
            break
        h = 1e-4
        cols = []
        for j in range(3):
            moved = pose[:]
            moved[j] += h
            cols.append([(m - e) / h for m, e in zip(_link_errors(moved, cranks), err)])
        det = _det(cols)
        pose = [
            pose[j] - _det([err if i == j else cols[i] for i in range(3)]) / det for j in range(3)
        ]
    return tuple(pose)


def _det(m):
    (a, b, c), (d, e, f), (g, h, i) = m
    return a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
