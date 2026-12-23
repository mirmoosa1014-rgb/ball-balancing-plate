"""The firmware's serial text protocol: parsing its lines and building commands."""

import re
from typing import NamedTuple

from .firmware import CFG, MAX_LINE, MODES


class Sample(NamedTuple):
    """One telemetry reading. Lengths in mm, angles in degrees, t in seconds."""

    t: float
    x: float
    y: float
    set_x: float
    set_y: float
    pitch: float
    roll: float
    ball: bool


class Status(NamedTuple):
    mode: str
    gains: tuple
    trim: tuple
    setpoint: tuple


class Touch(NamedTuple):
    raw: tuple
    x: float
    y: float
    ball: bool


class Ack(NamedTuple):
    ok: bool


_F = r"(-?\d+\.\d+)"
_TELEMETRY = re.compile(rf"t=(\d+) mm={_F},{_F} set={_F},{_F} tilt={_F},{_F} ball=([01])")
_TOUCH = re.compile(rf"raw=(-?\d+),(-?\d+) mm={_F},{_F} ball=([01])")
_STATUS = re.compile(
    rf"({'|'.join(MODES)}) P I D={_F} {_F} {_F} TRIM={_F} {_F} {_F} SET={_F} {_F}"
)


def parse_line(line):
    """Return a Sample, Touch, Status or Ack, or None for anything else (e.g. a torn line)."""
    line = line.strip()
    if line in ("OK", "ERR"):
        return Ack(line == "OK")
    if m := _TELEMETRY.fullmatch(line):
        return Sample(int(m[1]) / 1000, *map(float, m.groups()[1:7]), m[8] == "1")
    if m := _TOUCH.fullmatch(line):
        return Touch((int(m[1]), int(m[2])), float(m[3]), float(m[4]), m[5] == "1")
    if m := _STATUS.fullmatch(line):
        v = tuple(map(float, m.groups()[1:]))
        return Status(m[1], v[:3], v[3:6], v[6:8])
    return None


def format_telemetry(s):
    """The exact line firmware telemetry() prints, without the line ending."""
    return (
        f"t={round(s.t * 1000)} mm={s.x:.2f},{s.y:.2f} set={s.set_x:.2f},{s.set_y:.2f} "
        f"tilt={s.pitch:.2f},{s.roll:.2f} ball={int(s.ball)}"
    )


def _checked(value, low, high, name):
    value = float(value)
    if not low <= value <= high:  # also rejects NaN
        raise ValueError(f"{name} must be between {low:g} and {high:g}")
    return value


def mode_command(mode):
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}")
    return mode


def set_command(x, y):
    x = _checked(x, -CFG.WIDTH_MM / 2, CFG.WIDTH_MM / 2, "X")
    y = _checked(y, -CFG.HEIGHT_MM / 2, CFG.HEIGHT_MM / 2, "Y")
    return _line(f"SET {x:.2f} {y:.2f}")


def gain_command(key, value):
    if key not in ("P", "I", "D"):
        raise ValueError(f"unknown gain {key!r}")
    return _line(f"{key} {_checked(value, 0, 10, key):.5f}")


def trim_command(servo, angle):
    if servo not in (1, 2, 3):
        raise ValueError("servo must be 1, 2 or 3")
    return _line(f"TRIM {servo} {_checked(angle, -CFG.TRIM_LIMIT, CFG.TRIM_LIMIT, 'trim'):.2f}")


def _line(text):
    assert len(text) <= MAX_LINE, text
    return text
