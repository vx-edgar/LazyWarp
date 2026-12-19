"""LazyWarp phone <-> desktop protocol (one WebSocket).

Text frames: JSON {"t": type, ...}. Binary frames: u32 big-endian header length | JSON header | JPEG bytes.
phone->desktop: hello, preview (binary), locked, still (binary), settings_changed, error
desktop->phone: welcome, refuse, set_exposure, lock, unlock, capture, preview
"""
from __future__ import annotations

import json
import struct
from urllib.parse import urlencode

DEFAULT_PORT = 47800


def encode_binary(header: dict, jpeg: bytes) -> bytes:
    h = json.dumps(header, separators=(",", ":")).encode()
    return struct.pack(">I", len(h)) + h + jpeg


def decode_binary(data: bytes) -> tuple[dict, bytes]:
    (n,) = struct.unpack(">I", data[:4])
    return json.loads(data[4:4 + n]), data[4 + n:]


def pairing_url(host: str, port: int, token: str) -> str:
    return "lazywarp://pair?" + urlencode({"h": host, "p": port, "k": token})


def qr_png(url: str) -> bytes:
    import io
    import segno
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="png", scale=8, border=2)
    return buf.getvalue()
