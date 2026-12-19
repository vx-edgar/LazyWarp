"""Desktop side of the phone link: pairs one phone and captures stills from it."""
from __future__ import annotations

import asyncio
import json
import secrets
import socket
import threading
import time
from urllib.parse import parse_qs, urlparse

import cv2
import numpy as np
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from ..errors import CalibrationError
from .protocol import DEFAULT_PORT, decode_binary, pairing_url


def local_ip() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))  # no packet is sent; picks the LAN interface
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def _gray(jpeg: bytes) -> np.ndarray:
    return cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_GRAYSCALE)


class PhoneServer:
    def __init__(self, port: int = DEFAULT_PORT):
        self.port = port
        self.hello: dict | None = None
        self.lock_broken = False
        self._token: str | None = None
        self._ws = None
        self._preview: tuple[float, np.ndarray] | None = None
        self._stills: dict[str, np.ndarray] = {}
        self._locked: dict | None = None
        self._cond = threading.Condition()
        self._loop = asyncio.new_event_loop()
        self._thread: threading.Thread | None = None
        self._server = None

    # lifecycle
    def start(self) -> str:
        self._token = secrets.token_urlsafe(16)
        if self._thread is None:
            ready = threading.Event()
            self._thread = threading.Thread(target=self._run, args=(ready,), daemon=True)
            self._thread.start()
            ready.wait(5)
        return self._token

    def url(self, token: str) -> str:
        return pairing_url(local_ip(), self.port, token)

    def current_url(self) -> str | None:
        """Pairing URL for the QR code, or None while a phone is paired."""
        token = self._token
        return self.url(token) if token else None

    def stop(self) -> None:
        if self._thread is None:
            return
        async def _close():
            self._server.close()
            await self._server.wait_closed()
        asyncio.run_coroutine_threadsafe(_close(), self._loop).result(5)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(5)
        self._thread = None

    def _run(self, ready: threading.Event) -> None:
        asyncio.set_event_loop(self._loop)
        async def boot():
            self._server = await serve(self._handle, "0.0.0.0", self.port, max_size=64 * 2**20)
            self.port = self._server.sockets[0].getsockname()[1]
            ready.set()
        self._loop.run_until_complete(boot())
        self._loop.run_forever()

    async def _handle(self, ws):
        first = json.loads(await ws.recv())
        if first.get("t") != "hello" or first.get("token") != self._token or self._ws is not None:
            reason = "another phone is already paired" if self._ws is not None else "pairing code is wrong or already used; scan the new QR code"
            await ws.send(json.dumps({"t": "refuse", "reason": reason}))
            await ws.close()
            return
        self._token = None  # one-time
        self._ws = ws
        with self._cond:
            self.hello = first
            self.lock_broken = False
            self._cond.notify_all()
        await ws.send(json.dumps({"t": "welcome"}))
        try:
            async for msg in ws:
                self._on_message(msg)
        except ConnectionClosed:
            pass
        finally:
            with self._cond:  # phone gone: forget it and offer a fresh code so it can pair again
                self._ws, self.hello = None, None
                self._token = secrets.token_urlsafe(16)
                self._cond.notify_all()

    def _on_message(self, msg) -> None:
        with self._cond:
            if isinstance(msg, bytes):
                head, jpeg = decode_binary(msg)
                if head["t"] == "preview":
                    self._preview = (time.monotonic(), _gray(jpeg))
                elif head["t"] == "still":
                    self._stills[head["id"]] = _gray(jpeg)
            else:
                m = json.loads(msg)
                if m["t"] == "locked":
                    self._locked = m
                elif m["t"] == "settings_changed":
                    self.lock_broken = True
            self._cond.notify_all()

    def _send(self, obj: dict) -> None:
        if self._ws is None:
            raise CalibrationError("phone: not connected")
        try:
            asyncio.run_coroutine_threadsafe(self._ws.send(json.dumps(obj)), self._loop).result(5)
        except (ConnectionClosed, AttributeError, TimeoutError):
            raise CalibrationError("phone: connection lost; scan the new code in Camera to pair again") from None

    def _wait(self, pred, timeout: float):
        with self._cond:
            return self._cond.wait_for(pred, timeout)

    # API
    def wait_for_phone(self, timeout: float) -> dict:
        if not self._wait(lambda: self.hello is not None, timeout):
            raise CalibrationError("phone: no phone paired; scan the QR code with the LazyWarp app")
        return self.hello

    def latest_preview(self) -> tuple[float, np.ndarray] | None:
        with self._cond:
            return self._preview

    def set_exposure(self, ns: int, iso: int) -> None:
        self._send({"t": "set_exposure", "exposure_ns": int(ns), "iso": int(iso)})

    def lock(self, timeout: float = 5.0) -> dict:
        self._locked = None
        self._send({"t": "lock"})
        if not self._wait(lambda: self._locked is not None, timeout):
            raise CalibrationError("phone: did not confirm the camera lock")
        self.lock_broken = False
        return self._locked

    def capture(self, id: str, timeout: float = 10.0) -> np.ndarray:
        for _ in range(2):  # one retry
            with self._cond:  # a late still from an earlier attempt is stale
                self._stills.pop(id, None)
            self._send({"t": "capture", "id": id})
            if self._wait(lambda: id in self._stills, timeout):
                with self._cond:
                    return self._stills.pop(id)
        raise CalibrationError(f"phone: no image for {id}")


class PhoneSource:
    """CaptureSource over a paired phone."""

    def __init__(self, server: PhoneServer, timeout: float = 10.0):
        self.server, self.timeout, self._n = server, timeout, 0

    def _check(self):
        if self.server.lock_broken:
            raise CalibrationError("phone camera settings changed; keep LazyWarp open on the phone")

    def grab(self) -> np.ndarray:
        self._check()
        self._n += 1
        img = self.server.capture(f"img{self._n}", self.timeout)
        self._check()
        return img


def _demo(out: str) -> None:  # pragma: no cover - hardware check
    import pathlib
    from .protocol import qr_png
    s = PhoneServer()
    token = s.start()
    url = s.url(token)
    print("Scan with the LazyWarp app:", url)
    qr = cv2.imdecode(np.frombuffer(qr_png(url), np.uint8), cv2.IMREAD_COLOR)
    cv2.imshow("LazyWarp pairing", qr)
    cv2.waitKey(1)
    hello = s.wait_for_phone(300)
    print("caps:", hello.get("caps"))
    print("locked:", s.lock())
    d = pathlib.Path(out)
    d.mkdir(parents=True, exist_ok=True)
    for i in range(3):
        cv2.imwrite(str(d / f"still{i}.png"), s.capture(f"demo{i}"))
    print("lock broken:", s.lock_broken)
    s.stop()


if __name__ == "__main__":  # pragma: no cover
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--demo", action="store_true")
    p.add_argument("-o", default="phone_demo")
    a = p.parse_args()
    if a.demo:
        _demo(a.o)
