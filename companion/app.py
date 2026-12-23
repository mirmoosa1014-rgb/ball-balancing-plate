#!/usr/bin/env python3
"""Ball-balancer companion dashboard. Run `python companion/app.py`, then open the URL."""

import argparse
import asyncio
import contextlib
import errno
import ipaddress
import json
import mimetypes
import sys
import webbrowser
from datetime import datetime
from http import HTTPStatus
from pathlib import Path
from urllib.parse import urlsplit

try:
    import serial  # noqa: F401
    from websockets.asyncio.server import broadcast, serve
    from websockets.datastructures import Headers
    from websockets.exceptions import ConnectionClosed
    from websockets.http11 import Response
except ImportError as error:
    sys.exit(f"{error}. Install with: python -m pip install -r companion/requirements.txt")

from balancer.firmware import CFG
from balancer.hub import Hub

WEB = Path(__file__).resolve().parent / "web"
FILES = {"/": "index.html", "/style.css": "style.css", "/app.js": "app.js"}
FRAME = 1 / 60
STATE_EVERY = 6  # frames
CLIENT_HISTORY = 1000  # rows sent to a browser that has just connected


def trusted_host(host):
    """Accept localhost, IP literals and .local names, which blocks DNS rebinding."""
    name = urlsplit(f"//{host}").hostname or ""
    if name == "localhost" or name.endswith(".local"):
        return True
    with contextlib.suppress(ValueError):
        ipaddress.ip_address(name)
        return True
    return False


class Dashboard:
    def __init__(self):
        self.hub = Hub()
        self.clients = set()

    # HTTP

    def respond(self, _connection, request):
        host = request.headers.get("Host", "")
        if not trusted_host(host):
            return self._reply(HTTPStatus.FORBIDDEN, b"Unknown host\n")
        path = urlsplit(request.path).path
        if path == "/ws":
            # Any web page can open a socket to localhost, and this one moves servos.
            if request.headers.get("Origin") != f"http://{host}":
                return self._reply(HTTPStatus.FORBIDDEN, b"Cross-origin request refused\n")
            return None
        if path == "/export.csv":
            name = f"balancer-{self.hub.source}-{datetime.now():%Y%m%d-%H%M%S}.csv"
            disposition = {"Content-Disposition": f'attachment; filename="{name}"'}
            return self._reply(HTTPStatus.OK, self.hub.csv().encode(), "text/csv", disposition)
        if path in FILES:
            file = WEB / FILES[path]
            return self._reply(HTTPStatus.OK, file.read_bytes(), mimetypes.guess_type(file)[0])
        return self._reply(HTTPStatus.NOT_FOUND, b"Not found\n")

    @staticmethod
    def _reply(status, body, kind="text/plain", extra=None):
        headers = Headers(
            {
                "Content-Type": f"{kind}; charset=utf-8",
                "Content-Length": str(len(body)),
                "Cache-Control": "no-cache",
                "Connection": "close",
                **(extra or {}),
            }
        )
        return Response(status.value, status.phrase, headers, body)

    # WebSocket

    async def client(self, socket):
        await socket.send(json.dumps(self._hello()))
        self.clients.add(socket)
        try:
            async for text in socket:
                self._handle(text)
        except ConnectionClosed:
            pass
        finally:
            self.clients.discard(socket)

    def _hello(self):
        rows = list(self.hub.history)[-CLIENT_HISTORY:]
        plate = {
            "width": CFG.WIDTH_MM,
            "height": CFG.HEIGHT_MM,
            "radius": CFG.R_plate,
            "crank": CFG.L_crank,
            "neutral": CFG.Z_neutral,
            "azimuth": CFG.AZIMUTH,
            "tiltLimit": CFG.TILT_LIMIT,
            "trimLimit": CFG.TRIM_LIMIT,
            "gains": [CFG.KP, CFG.KI, CFG.KD],
        }
        return {
            "plate": plate,
            "state": self.hub.state(),
            "rows": [self.hub.frame(r) for r in rows],
        }

    def _handle(self, text):
        hub = self.hub
        try:
            m = json.loads(text)
            match m["op"]:
                case "source":
                    if m["value"] != hub.source:
                        hub.use_simulator() if m["value"] == "sim" else hub.use_live()
                case "ports":
                    hub.refresh_ports()
                case "connect":
                    hub.connect(str(m["device"]))
                case "disconnect":
                    hub.use_live()
                case "mode":
                    hub.set_mode(m["value"])
                case "target":
                    hub.set_target(m["x"], m["y"])
                case "gain":
                    hub.set_gain(m["key"], m["value"])
                case "trim":
                    hub.set_trim(m["servo"], m["value"])
                case "preset":
                    hub.run_preset(m["value"])
                case "nudge":
                    hub.nudge()
                case "drop":
                    hub.drop()
                case "status":
                    hub.request_status()
                case "clear":
                    hub.clear()
                case other:
                    raise ValueError(f"unknown action {other!r}")
        except (ValueError, KeyError, TypeError) as error:
            hub.note = f"Ignored: {error}"

    async def run(self):
        """Advance the hub at 60 Hz and push new rows and state to every browser."""
        loop = asyncio.get_running_loop()
        due, count = loop.time(), 0
        while True:
            rows = self.hub.tick()
            count += 1
            message = {}
            if rows:
                message["rows"] = [self.hub.frame(r) for r in rows]
                message["version"] = self.hub.version
            if count % STATE_EVERY == 0:
                message["state"] = self.hub.state()
            if message and self.clients:
                broadcast(self.clients, json.dumps(message))
            due = max(due + FRAME, loop.time() - FRAME)
            await asyncio.sleep(max(0, due - loop.time()))


async def main(args):
    dashboard = Dashboard()
    for port in range(args.port, args.port + 10):
        try:
            server = await serve(
                dashboard.client, args.host, port, process_request=dashboard.respond
            )
            break
        except OSError as error:
            if error.errno != errno.EADDRINUSE:
                raise
    else:
        sys.exit(f"Ports {args.port} to {args.port + 9} are all in use. Try --port.")
    host = "localhost" if args.host in ("127.0.0.1", "0.0.0.0") else args.host
    url = f"http://{host}:{port}"
    print(f"Companion dashboard: {url}  (Ctrl+C to stop)", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        async with server:
            await dashboard.run()
    finally:
        dashboard.hub.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="0.0.0.0 allows other devices")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser")
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main(parser.parse_args()))
