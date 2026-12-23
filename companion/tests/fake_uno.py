"""A pretend UNO on a pseudo-terminal, for testing the live link without hardware.

Run it directly to try Live mode by hand; it prints the port name to connect to:
    python companion/tests/fake_uno.py
"""

import os
import sys
import threading
import time
import tty
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from balancer.firmware import CFG  # noqa: E402
from balancer.protocol import format_telemetry  # noqa: E402
from balancer.simulator import Simulator  # noqa: E402


class FakeUno:
    def __init__(self, boot_delay=0.1, mute=()):
        self.sim = Simulator(1)
        self.received = []
        self.mute = mute  # commands to swallow without a reply
        self.boot_delay = boot_delay
        self.master, self.slave = os.openpty()
        tty.setraw(self.slave)
        os.set_blocking(self.master, False)
        self.port = os.ttyname(self.slave)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def write(self, line):
        os.write(self.master, line.encode() + b"\r\n")

    def reboot(self):
        self.sim = Simulator(1)
        self.write(self.sim.status())

    def close(self):
        self._stop.set()
        self._thread.join()
        os.close(self.master)
        os.close(self.slave)

    def _run(self):
        time.sleep(self.boot_delay)
        self.write(self.sim.status())
        buffer = b""
        last = time.monotonic()
        while not self._stop.wait(CFG.TELEMETRY_MS / 1000):
            try:
                buffer += os.read(self.master, 1024)
            except BlockingIOError:
                pass
            *lines, buffer = buffer.split(b"\n")
            for line in lines:
                command = line.decode()
                self.received.append((time.monotonic(), command))
                if command not in self.mute:
                    for reply in self.sim.command(command):
                        self.write(reply)
            now = time.monotonic()
            samples = self.sim.advance(now - last)
            last = now
            if samples and self.sim.mode in ("PID", "CIRCLE"):
                self.write(format_telemetry(samples[-1]))
            elif self.sim.mode == "TOUCH":
                rx, ry = self.sim.raw
                s = self.sim.sample()
                self.write(f"raw={rx},{ry} mm={s.x:.2f},{s.y:.2f} ball={int(s.ball)}")


if __name__ == "__main__":
    uno = FakeUno()
    print(f"Fake UNO on {uno.port} (Ctrl+C to stop)", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        uno.close()
