"""Shared dashboard state: routes user actions to the simulator or UNO and records telemetry."""

import csv
import io
import random
import time
from collections import deque
from math import cos, hypot, pi, sin

from . import live
from .control import servo_angles, servo_pulses
from .firmware import CFG
from .metrics import Metrics
from .protocol import (
    Ack,
    Sample,
    Status,
    gain_command,
    mode_command,
    parse_line,
    set_command,
    trim_command,
)
from .simulator import Simulator
from .trajectories import PATHS, SET_INTERVAL

HISTORY = 30000  # samples: 10 min at the simulator's 50 Hz, 25 min of 20 Hz hardware data
NUDGE_SPEED = 100.0  # mm/s; recoverable from the centre in any direction at default gains
STEP_FROM, STEP_TO = (-25.0, 0.0), (25.0, 0.0)
CONTROLLED = ("PID", "CIRCLE")
CSV_HEADER = (
    "t_s,source,mode,x_mm,y_mm,set_x_mm,set_y_mm,pitch_deg,roll_deg,ball,s1_us,s2_us,s3_us"
).split(",")


class SimLink:
    """Gives the simulator the same event interface as LiveLink."""

    MAX_CATCH_UP = 0.25  # s; after a stall, slow down rather than burst

    def __init__(self):
        self.sim = Simulator()
        self._last = time.monotonic()
        self._owed = 0.0
        self._events = [("ready",)]

    def send(self, command):
        for reply in self.sim.command(command):
            self._events.append(("reply", command, parse_line(reply)))

    def idle(self):
        return True

    def poll(self):
        now = time.monotonic()
        self._owed = min(self._owed + now - self._last, self.MAX_CATCH_UP)
        self._last = now
        whole = int(self._owed * 1000) / 1000
        self._owed -= whole
        events, self._events = self._events, []
        return events + [("sample", s) for s in self.sim.advance(whole)]

    def close(self):
        pass


class Hub:
    def __init__(self):
        self.metrics = Metrics()
        self.history = deque(maxlen=HISTORY)
        self.link = None
        self.source = "sim"
        self.ports = []
        self.version = 0  # bumped whenever history restarts, so clients clear their plots
        self.use_simulator()

    # Sources

    def use_simulator(self):
        self._reset("sim")
        self.link = SimLink()
        self.link.sim.drop(-35, 18)
        self.link.send("PID")
        self.note = "Simulator running"

    def use_live(self):
        self._reset("live")
        self.refresh_ports()
        self.note = "Choose a port and connect"

    def connect(self, device):
        self._reset("live")
        try:
            self.link = live.LiveLink(device)
        except (OSError, ValueError) as error:
            self.note = f"Could not open {device}: {error}"
            return
        self.note = "Waiting for the UNO to start"

    def refresh_ports(self):
        self.ports = live.ports()

    def _reset(self, source):
        if self.link:
            self.link.close()
        self.link = None
        self.source = source
        self.connected = False
        self.mode = "HOME"
        self.gains = [CFG.KP, CFG.KI, CFG.KD]
        self.trim = [CFG.TRIM_S1, CFG.TRIM_S2, CFG.TRIM_S3]
        self.setpoint = (0.0, 0.0)
        self.raw = None
        self.preset = None
        self._path = None
        self._step_wait = None
        self._offset = None
        self._last_device_t = 0.0
        self._start = time.monotonic()
        self.clear()

    def clear(self):
        self.history.clear()
        self.metrics.clear()
        self.version += 1

    def close(self):
        if self.link:
            self.link.close()

    # User actions

    def set_mode(self, mode):
        self._stop_preset()
        self._send(mode_command(mode))
        if mode == "CIRCLE":
            self.preset = "circle"

    def set_target(self, x, y, preset=None):
        self._stop_preset()
        self._go_to(x, y)
        self.preset = preset

    def set_gain(self, key, value):
        self._send(gain_command(key, value))

    def set_trim(self, servo, angle):
        self._send(trim_command(servo, angle))

    def request_status(self):
        self._send("STATUS")

    def run_preset(self, name):
        if name == "center":
            self.set_target(0, 0, preset=name)
            return
        self._stop_preset()
        self._ensure_ball()
        if name == "circle":
            self._send("CIRCLE")
        elif name == "step":
            self._go_to(*STEP_FROM)
            self._step_wait = {"since": None, "deadline": time.monotonic() + 10}
            self.note = "Step test: settling at the start point"
        elif name in PATHS:
            self._path = {"name": name, "start": time.monotonic(), "next": 0.0}
            self.metrics.track()
            self.note = f"Sending a new setpoint every {SET_INTERVAL} s"
            if self.mode != "PID":
                self._send("PID")
        else:
            raise ValueError(f"unknown preset {name!r}")
        self.preset = name

    def nudge(self):
        sim = self._simulator()
        if not sim.on_plate:
            self.drop()
            return
        angle = random.uniform(0, 2 * pi)
        sim.nudge(NUDGE_SPEED * cos(angle), NUDGE_SPEED * sin(angle))
        self.metrics.nudge()

    def drop(self):
        x, y = random.uniform(-45, 45), random.uniform(-25, 25)
        self._simulator().drop(x, y)
        if not self.metrics.tracking:
            self.metrics.arm()

    def _ensure_ball(self):
        if self.source == "sim" and not self.link.sim.on_plate:
            self.drop()

    def _simulator(self):
        if self.source != "sim":
            raise ValueError("only available in Simulator mode")
        return self.link.sim

    def _stop_preset(self):
        self._path = self._step_wait = self.preset = None
        if self.metrics.tracking:
            self.metrics.stop()

    def _go_to(self, x, y):
        self._ensure_ball()
        self._send(set_command(x, y))
        if self.mode != "PID":
            self._send("PID")

    def _send(self, command):
        if not self.link or not (self.connected or self.source == "sim"):
            raise ValueError("not connected to an UNO")
        self.link.send(command)

    # Periodic work

    def tick(self):
        """Process device events and trajectories. Returns the new history rows."""
        rows = []
        if not self.link:
            return rows
        for kind, *data in self.link.poll():
            if kind == "sample":
                rows.append(self._record(self._align(data[0])))
            elif kind == "touch":
                touch = data[0]
                self.raw = touch.raw
                t = time.monotonic() - self._start
                rows.append(
                    self._record(Sample(t, touch.x, touch.y, *self.setpoint, 0, 0, touch.ball))
                )
            elif kind == "reply":
                self._replied(*data)
            elif kind == "ready":
                self.connected = True
                if self.source == "live":
                    self.note = f"Connected to {self.link.device}"
            elif kind == "note":
                self.note = data[0]
            elif kind == "closed":
                self._stop_preset()
                self.connected, self.link, self.note = False, None, data[0]
                return rows
        if self.source == "sim":
            self.raw = self.link.sim.raw
        self._advance_path()
        self._advance_step_test()
        return rows

    def _align(self, s):
        """Shift the UNO's millis() onto this run's clock, surviving a board reset."""
        if self.source == "sim":
            return s
        if self._offset is None or s.t < self._last_device_t:
            self._offset = time.monotonic() - self._start - s.t
        self._last_device_t = s.t
        return s._replace(t=s.t + self._offset)

    def _record(self, s):
        if self.history and s.t <= self.history[-1][0].t:
            s = s._replace(t=self.history[-1][0].t + 0.001)
        if self.mode in CONTROLLED:
            self.metrics.feed(s)
        row = (s, self.mode, tuple(self.trim))
        self.history.append(row)
        return row

    def _replied(self, command, reply):
        if isinstance(reply, Status):
            if command is None and self.connected:
                self._stop_preset()
                self.note = "The UNO restarted and is back in HOME"
            elif command:
                self.note = "Status received"
            self._set_mode_state(reply.mode)
            self.gains, self.trim = list(reply.gains), list(reply.trim)
            self.setpoint = reply.setpoint
        elif command and reply == Ack(False):
            self.note = f"Rejected: {command}"
        elif command:
            self._applied(command)

    def _applied(self, command):
        op, *args = command.split()
        if not args:
            self._set_mode_state(op)
        elif op == "SET":
            self.setpoint = (float(args[0]), float(args[1]))
        elif op == "TRIM":
            self.trim[int(args[0]) - 1] = float(args[1])
        else:
            self.gains["PID".index(op)] = float(args[0])
        if not (self._path or self._step_wait):
            self.note = f"{command}: OK"

    def _set_mode_state(self, mode):
        if mode == "CIRCLE":
            self.metrics.track()
        elif mode == "PID" and self.mode != "PID" and not self._path:
            self.metrics.arm()
        elif mode not in CONTROLLED:
            self.metrics.clear()
        self.mode = mode

    def _advance_path(self):
        if not self._path:
            return
        elapsed = time.monotonic() - self._path["start"]
        if elapsed < self._path["next"] or not self.link.idle():
            return
        path, period = PATHS[self._path["name"]]
        self._path["next"] = elapsed + SET_INTERVAL
        self.link.send(set_command(*path(elapsed / period % 1)))

    def _advance_step_test(self):
        """Once the ball rests at the start point, make the jump that gets measured."""
        wait = self._step_wait
        if not wait or not self.history:
            return
        s, now = self.history[-1][0], time.monotonic()
        near = s.ball and hypot(s.x - STEP_FROM[0], s.y - STEP_FROM[1]) < 2.5
        if (s.set_x, s.set_y) != STEP_FROM or not near:
            wait["since"] = None
        elif wait["since"] is None:
            wait["since"] = now
        if (wait["since"] and now - wait["since"] > 1) or now > wait["deadline"]:
            self._step_wait = None
            self._send(set_command(*STEP_TO))

    # Output

    def state(self):
        return {
            "source": self.source,
            "connected": self.connected,
            "device": getattr(self.link, "device", None),
            "ports": self.ports,
            "mode": self.mode,
            "gains": self.gains,
            "trim": self.trim,
            "setpoint": self.setpoint,
            "raw": self.raw,
            "preset": self.preset,
            "preparing": bool(self._step_wait),
            "note": self.note,
            "metrics": self.metrics.report(),
            "version": self.version,
        }

    @staticmethod
    def frame(row):
        """Compact JSON row for the browser: the sample, then the three servo angles."""
        s, _, trim = row
        angles = servo_angles(s.pitch, s.roll, trim)
        values = (*s[:7], int(s.ball), *angles)
        return [round(v, 3) for v in values]

    def csv(self):
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(CSV_HEADER)
        for s, mode, trim in self.history:
            pulses = servo_pulses(s.pitch, s.roll, trim)
            numbers = [f"{v:.3f}" for v in s[1:7]]
            writer.writerow([f"{s.t:.3f}", self.source, mode, *numbers, int(s.ball), *pulses])
        return out.getvalue()
