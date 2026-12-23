"""Step-response and tracking metrics computed from telemetry samples."""

from collections import deque
from math import hypot, sqrt

from .firmware import CFG

BAND_FRACTION = 0.05  # settling band as a share of the step size
BAND_MIN = 2.0  # mm; servo pulses resolve about 0.11 deg of tilt, worth 2 mm at default Kp
HOLD = 2.0  # s inside the band before a result is final
STEADY_WINDOW = 1.0  # s averaged for steady-state error
TIMEOUT = 20.0  # s
DROPOUT = CFG.LOSS_US * 1e-6  # s without contact that the firmware also rides through
MIN_STEP = 3.0  # mm; smaller moves say nothing about overshoot


class StepResponse:
    """Measures one move of the ball toward a fixed target.

    settling: seconds until the ball enters the band around the target and stays there.
    overshoot: travel past the target along the step direction, in % of the step size.
    steady_error: mean distance from the target over the last STEADY_WINDOW.
    """

    def __init__(self, t0, start, target, kind="step"):
        self.t0, self.start, self.target, self.kind = t0, start, target, kind
        self.dx, self.dy = target[0] - start[0], target[1] - start[1]
        self.size = hypot(self.dx, self.dy)
        self.band = max(BAND_FRACTION * self.size, BAND_MIN)
        self.state = "running"
        self.elapsed = 0.0
        self.peak = 0.0  # mm past the target for a step, mm of deviation for a nudge
        self.settling = None
        self.overshoot = None
        self.steady_error = None
        self._last_outside = self._last_ball = t0
        self._recent = deque()

    def feed(self, s):
        if self.state != "running":
            return
        if not s.ball:
            if s.t - self._last_ball > DROPOUT:
                self.state = "lost"
                self.settling = self.steady_error = None
            return
        self._last_ball = s.t
        self.elapsed = s.t - self.t0
        ex, ey = s.x - self.target[0], s.y - self.target[1]
        error = hypot(ex, ey)
        if self.kind == "nudge":
            self.peak = max(self.peak, error)
        elif self.size >= MIN_STEP:
            self.peak = max(self.peak, (ex * self.dx + ey * self.dy) / self.size)
            self.overshoot = 100 * self.peak / self.size

        self._recent.append((s.t, error))
        while s.t - self._recent[0][0] > STEADY_WINDOW:
            self._recent.popleft()

        if error > self.band:
            self._last_outside = s.t
            self.settling = self.steady_error = None
            if self.elapsed > TIMEOUT:
                self.state = "timeout"
            return
        self.settling = self._last_outside - self.t0
        inside = s.t - self._last_outside
        if inside >= STEADY_WINDOW:
            self.steady_error = sum(e for _, e in self._recent) / len(self._recent)
        if inside >= HOLD:
            self.state = "done"

    def report(self):
        return {
            "kind": self.kind,
            "state": self.state,
            "elapsed": self.elapsed,
            "settling": self.settling,
            "overshoot": self.overshoot,
            "steady_error": self.steady_error,
            "band": self.band,
            "peak": self.peak,
            "size": self.size,
        }


class Tracking:
    """RMS distance between the ball and a moving setpoint over a sliding window."""

    WINDOW = 10.0

    def __init__(self):
        self._errors = deque()
        self._last_ball = 0.0
        self.state = "running"

    def feed(self, s):
        if not s.ball:
            if s.t - self._last_ball > DROPOUT:
                self.state = "lost"
                self._errors.clear()
            return
        self.state = "running"
        self._last_ball = s.t
        self._errors.append((s.t, (s.x - s.set_x) ** 2 + (s.y - s.set_y) ** 2))
        while s.t - self._errors[0][0] > self.WINDOW:
            self._errors.popleft()

    def report(self):
        errors = [e for _, e in self._errors]
        rms = sqrt(sum(errors) / len(errors)) if errors else None
        return {"kind": "tracking", "state": self.state, "rms": rms}


class Metrics:
    """Chooses what to measure by watching the telemetry stream.

    A changed setpoint starts a step measurement, timed from the last sample before the
    change. The hub says when a trajectory or nudge is under way.
    """

    def __init__(self):
        self.current = None
        self._previous = None  # last sample with the ball in contact
        self._armed = False

    @property
    def tracking(self):
        return isinstance(self.current, Tracking)

    def arm(self):
        """Measure from the next sample even if the setpoint does not change."""
        self.current = None
        self._armed = True

    def track(self):
        self.current = Tracking()
        self._armed = False

    def stop(self):
        """Drop the current result but keep watching for setpoint changes."""
        self.current = None

    def clear(self):
        self.current = self._previous = None
        self._armed = False

    def nudge(self):
        s = self._previous
        if s and not self.tracking:
            target = (s.set_x, s.set_y)
            self.current = StepResponse(s.t, (s.x, s.y), target, "nudge")

    def feed(self, s):
        if s.ball:
            before, self._previous = self._previous, s
            target = (s.set_x, s.set_y)
            if self.tracking:
                pass
            elif self._armed or (self.current and self.current.state == "lost"):
                self.current = StepResponse(s.t, (s.x, s.y), target)
            elif before and target != (before.set_x, before.set_y):
                self.current = StepResponse(before.t, (before.x, before.y), target)
            self._armed = False
        if self.current:
            self.current.feed(s)

    def report(self):
        return self.current.report() if self.current else None
