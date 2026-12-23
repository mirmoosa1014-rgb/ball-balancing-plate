"""USB serial link to the UNO. One thread owns the port and paces commands."""

import queue
import sys
import threading
import time
from collections import deque

import serial
from serial.tools import list_ports

from .firmware import CFG, MODES
from .protocol import Ack, Sample, Status, Touch, parse_line

BOOT_WAIT = 3.0  # s; opening the port usually resets the UNO, which then prints its status
REPLY_TIMEOUT = 1.0  # s
MAX_PARTIAL = 512  # bytes of unterminated noise to tolerate, e.g. from a wrong baud rate


def ports():
    """Available serial ports, USB devices first."""
    found = []
    for p in list_ports.comports():
        if sys.platform == "darwin" and p.device.startswith("/dev/tty."):
            continue  # the matching /dev/cu.* does not block waiting for carrier
        label = p.description if p.description not in (None, "", "n/a") else ""
        found.append({"device": p.device, "label": label, "usb": p.vid is not None})
    return sorted(found, key=lambda p: (not p["usb"], p["device"]))


class LiveLink:
    """Queues commands, sends one at a time, and waits for each reply as the README asks.

    poll() returns events: ("sample", Sample), ("touch", Touch), ("reply", command, parsed),
    ("ready",), ("note", text) and ("closed", reason).
    """

    def __init__(self, device):
        self.device = device
        self.serial = serial.Serial(device, CFG.BAUD, timeout=0.02, write_timeout=1)
        self._events = queue.SimpleQueue()
        self._lock = threading.Lock()
        self._pending = deque()
        self._waiting = None  # (command, deadline)
        self._stop = threading.Event()
        self._ready = False
        self._thread = threading.Thread(target=self._run, name="uno-serial", daemon=True)
        self._thread.start()

    def send(self, command):
        """Queue a command. A newer value replaces an unsent one, and HOME jumps the queue."""
        with self._lock:
            if command == "HOME":
                self._pending.clear()
            key = self._key(command)
            self._pending = deque(c for c in self._pending if self._key(c) != key)
            self._pending.append(command)

    @staticmethod
    def _key(command):
        words = command.split()
        if words[0] in MODES:
            return "mode"
        return tuple(words[:2]) if words[0] == "TRIM" else words[0]

    def idle(self):
        with self._lock:
            return self._ready and not self._pending and self._waiting is None

    def poll(self):
        events = []
        while True:
            try:
                events.append(self._events.get_nowait())
            except queue.Empty:
                return events

    def close(self):
        self._stop.set()
        self._thread.join(timeout=2)

    def _run(self):
        reason = "Disconnected"
        try:
            self._loop()
        except (OSError, serial.SerialException) as error:
            reason = f"Serial connection lost: {error}"
        finally:
            self.serial.close()
            self._events.put(("closed", reason))

    def _loop(self):
        buffer = bytearray()
        opened = time.monotonic()
        asked = False
        while not self._stop.is_set():
            buffer += self.serial.read(self.serial.in_waiting or 1)
            *lines, rest = buffer.split(b"\n")
            buffer = rest if len(rest) <= MAX_PARTIAL else bytearray()
            for line in lines:
                self._receive(line.decode("ascii", "replace").strip())

            now = time.monotonic()
            if not self._ready:
                if now - opened > BOOT_WAIT and not asked:
                    asked = True  # no reset happened, so ask for the status instead
                    self.serial.write(b"STATUS\n")
                elif now - opened > 2 * BOOT_WAIT:
                    self._events.put(("note", "No reply yet. Is ball_balancer uploaded?"))
                    opened, asked = now, False
                continue
            self._send_next(now)

    def _send_next(self, now):
        with self._lock:
            if self._waiting and now < self._waiting[1]:
                return
            expired, self._waiting = self._waiting, None
            command = self._pending.popleft() if self._pending else None
            if command:
                self._waiting = (command, now + REPLY_TIMEOUT)
        if expired:
            self._events.put(("note", f"No reply to {expired[0]}"))
        if command:
            self.serial.write(command.encode("ascii") + b"\n")

    def _receive(self, line):
        parsed = parse_line(line)
        if isinstance(parsed, Sample):
            self._events.put(("sample", parsed))
        elif isinstance(parsed, Touch):
            self._events.put(("touch", parsed))
        elif isinstance(parsed, (Ack, Status)):
            command = None
            with self._lock:
                # An unsolicited Status is the boot banner: the UNO has restarted.
                expects_status = bool(self._waiting) and self._waiting[0] == "STATUS"
                if self._waiting and isinstance(parsed, Status) == expects_status:
                    command, self._waiting = self._waiting[0], None
                elif self._waiting and parsed == Ack(False):
                    command, self._waiting = self._waiting[0], None
            self._events.put(("reply", command, parsed))
            if isinstance(parsed, Status) and not self._ready:
                self._ready = True
                self._events.put(("ready",))
        elif line:
            self._events.put(("note", f"Unrecognised: {line[:60]}"))
