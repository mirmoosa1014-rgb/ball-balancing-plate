import asyncio
import json
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app import Dashboard, trusted_host
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import InvalidStatus


class AppTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.dashboard = Dashboard()
        self.server = await serve(
            self.dashboard.client, "127.0.0.1", 0, process_request=self.dashboard.respond
        )
        self.loop_task = asyncio.create_task(self.dashboard.run())
        self.host = f"127.0.0.1:{self.server.sockets[0].getsockname()[1]}"

    async def asyncTearDown(self):
        self.loop_task.cancel()
        self.server.close()
        await self.server.wait_closed()

    async def get(self, path, headers=None):
        def fetch():
            with urlopen(Request(f"http://{self.host}{path}", headers=headers or {})) as r:
                return r.headers, r.read().decode()

        return await asyncio.to_thread(fetch)

    async def test_serves_the_page_and_csv(self):
        for path, expected in (("/", "<!doctype html>"), ("/app.js", "use strict"), ("/style.css", ":root")):
            self.assertIn(expected, (await self.get(path))[1])
        await asyncio.sleep(0.2)
        headers, text = await self.get("/export.csv")
        self.assertIn("balancer-sim-", headers["Content-Disposition"])
        self.assertGreater(len(text.splitlines()), 5)
        with self.assertRaises(HTTPError) as caught:
            await self.get("/../app.py")
        self.assertEqual(caught.exception.code, 404)
        caught.exception.close()

    async def test_starts_in_the_simulator_and_accepts_actions(self):
        async with connect(f"ws://{self.host}/ws", origin=f"http://{self.host}") as socket:
            hello = json.loads(await socket.recv())
            self.assertEqual((hello["plate"]["width"], hello["state"]["source"]), (152, "sim"))
            await socket.send("not json")
            await socket.send(json.dumps({"op": "gain", "key": "P", "value": 99}))
            await socket.send(json.dumps({"op": "target", "x": 10, "y": -5}))
            async with asyncio.timeout(3):
                async for text in socket:
                    state = json.loads(text).get("state")
                    if state and state["setpoint"] == [10, -5]:
                        break
            self.assertEqual(state["gains"][0], 0.055)

    async def test_other_websites_cannot_connect(self):
        for origin in ("http://evil.example", None):
            with self.assertRaises(InvalidStatus):
                async with connect(f"ws://{self.host}/ws", origin=origin):
                    pass
        self.assertTrue(trusted_host("localhost:8000") and trusted_host("192.168.1.5:8000"))
        self.assertFalse(trusted_host("evil.example:8000"))


if __name__ == "__main__":
    unittest.main()
