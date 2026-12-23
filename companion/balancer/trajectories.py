"""Host-driven setpoint paths, sent to the controller as ordinary SET commands."""

from math import pi, sin

# Every SET makes the firmware call resetControl(), which clears the filtered velocity
# behind the D term. At 20 Hz that leaves no damping and the ball runs off the plate.
# At 0.4 s, recovery from a nudge in simulation is about as good as with a fixed setpoint.
SET_INTERVAL = 0.4  # s

SQUARE_MM = 25


def figure8(phase):
    """Phase runs 0..1 around the path."""
    return 40 * sin(2 * pi * phase), 20 * sin(4 * pi * phase)


def square(phase):
    side = 4 * (phase % 1)
    corner, along = int(side), side % 1
    corners = [(1, 1), (-1, 1), (-1, -1), (1, -1), (1, 1)]
    (x0, y0), (x1, y1) = corners[corner], corners[corner + 1]
    return SQUARE_MM * (x0 + (x1 - x0) * along), SQUARE_MM * (y0 + (y1 - y0) * along)


PATHS = {"figure8": (figure8, 16.0), "square": (square, 16.0)}  # name: (path, seconds per lap)
