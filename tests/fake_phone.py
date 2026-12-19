"""A Python stand-in for the LazyWarp phone app, speaking the real protocol."""
from __future__ import annotations

import asyncio
import json
import threading
from urllib.parse import parse_qs, urlparse

import cv2
from websockets.asyncio.client import connect

from lazywarp.phone.protocol import encode_binary

CAPS = {"manual_sensor": True, "iso_min": 50, "iso_max": 3200, "exp_min_ns": 100_000,
        "exp_max_ns": 500_000_000, "still_w": 320, "still_h": 200}


class FakePhone:
    def __init__(self, url, scene, drop_ids=None, break_lock_after=None, preview_fps=20, caps=None, delay_ids=None):
        q = parse_qs(urlparse(url).query)
        self.ws_url = f"ws://127.0.0.1:{q['p'][0]}"
        self.token = q["k"][0]
        self.scene, self.drop, self.delay = scene, dict(drop_ids or {}), dict(delay_ids or {})
        self.break_after, self.fps, self.caps = break_lock_after, preview_fps, caps or CAPS
        self.exposure = (16_666_666, CAPS["iso_min"])
        self.refused = threading.Event()
        self.stills_sent = 0
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_until_complete, args=(self._main(),), daemon=True)
        self._stop = asyncio.Event()

    def start(self):
        self._thread.start()

    def stop(self):
        self._loop.call_soon_threadsafe(self._stop.set)
        self._thread.join(5)

    def wait_refused(self, timeout):
        return self.refused.wait(timeout)

    def _jpeg(self, q=95):
        return cv2.imencode(".jpg", self.scene(), [cv2.IMWRITE_JPEG_QUALITY, q])[1].tobytes()

    async def _main(self):
        async with connect(self.ws_url, max_size=64 * 2**20) as ws:
            await ws.send(json.dumps({"t": "hello", "token": self.token, "device": "fake", "model": "Fake",
                                      "caps": self.caps}))
            first = json.loads(await ws.recv())
            if first["t"] == "refuse":
                self.refused.set()
                return
            preview = asyncio.create_task(self._previews(ws))
            reader = asyncio.create_task(self._reader(ws))
            await self._stop.wait()
            preview.cancel()
            reader.cancel()

    async def _previews(self, ws):
        seq = 0
        while True:
            seq += 1
            await ws.send(encode_binary({"t": "preview", "seq": seq, "ts_ms": 0}, self._jpeg(70)))
            await asyncio.sleep(1 / self.fps)

    async def _reader(self, ws):
        async for msg in ws:
            m = json.loads(msg)
            if m["t"] == "set_exposure":
                self.exposure = (m["exposure_ns"], m["iso"])
            elif m["t"] == "lock":
                await ws.send(json.dumps({"t": "locked", "exposure_ns": self.exposure[0], "iso": self.exposure[1],
                                          "lens_pos": 0.5, "wb_gains": [2.0, 1.0, 1.6]}))
            elif m["t"] == "capture":
                if self.drop.get(m["id"], 0) > 0:
                    self.drop[m["id"]] -= 1
                    continue
                if self.delay.get(m["id"], 0) > 0:  # answer late, with the scene as it was when asked
                    self.delay[m["id"]] -= 1
                    asyncio.create_task(self._late(ws, m["id"], self._jpeg(), 0.8))
                    continue
                # a broken lock is reported before the next still, so the desktop sees it on that grab
                if self.break_after is not None and self.stills_sent == self.break_after:
                    await ws.send(json.dumps({"t": "settings_changed", "field": "iso"}))
                await ws.send(encode_binary({"t": "still", "id": m["id"]}, self._jpeg()))
                self.stills_sent += 1

    async def _late(self, ws, id, jpeg, delay):
        await asyncio.sleep(delay)
        await ws.send(encode_binary({"t": "still", "id": id}, jpeg))
