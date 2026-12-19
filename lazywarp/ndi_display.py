"""Pattern output: NDI streams for WATCHOUT 7's per-display "NDI Calibration Stream", or direct fullscreen."""
from __future__ import annotations

import threading
import time

import cv2
import numpy as np

from .display import stream_name


class _CyndiSender:  # pragma: no cover - needs the NDI runtime
    def __init__(self, name: str, size: tuple[int, int]):
        from cyndilib.sender import Sender
        from cyndilib.video_frame import VideoSendFrame
        from cyndilib.wrapper.ndi_structs import FourCC
        from fractions import Fraction
        self._s = Sender(name)
        vf = VideoSendFrame()
        vf.set_resolution(*size)
        vf.set_frame_rate(Fraction(30, 1))
        vf.set_fourcc(FourCC.BGRX)
        self._s.set_video_frame(vf)
        self._s.open()

    def send(self, frame: np.ndarray) -> None:
        self._s.write_video(frame.ravel())

    def close(self) -> None:
        self._s.close()


def cyndilib_sender(name: str, size: tuple[int, int]):
    return _CyndiSender(name, size)


def _bgrx(gray: np.ndarray) -> np.ndarray:
    return np.dstack([gray, gray, gray, np.full_like(gray, 255)])


class NdiDisplay:
    """One NDI stream per projector, re-sent at `fps` so receivers always have a current frame."""

    def __init__(self, sizes: list[tuple[int, int]], sender_factory=cyndilib_sender, fps: float = 30.0):
        self.sizes = sizes
        self._senders = [sender_factory(stream_name(i), s) for i, s in enumerate(sizes)]
        self._frames = [_bgrx(np.zeros((h, w), np.uint8)) for w, h in sizes]
        self._sent_at = [0.0] * len(sizes)
        self._dirty = [True] * len(sizes)
        self._period = 1 / fps
        self._lock = threading.Lock()
        self._sent = threading.Condition(self._lock)
        self._run = True
        self._send_once()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _send_once(self):
        with self._lock:
            for i, s in enumerate(self._senders):
                s.send(self._frames[i])
                if self._dirty[i]:
                    self._dirty[i] = False
                    self._sent_at[i] = time.monotonic()
            self._sent.notify_all()

    def _loop(self):
        while self._run:
            time.sleep(self._period)
            self._send_once()

    def show(self, projector_id: str, image: np.ndarray) -> float:
        """Swap projector `P<n>`'s frame; returns the monotonic time it was first sent."""
        i = int(projector_id[1:]) - 1
        w, h = self.sizes[i]
        if image.shape[:2] != (h, w):
            image = cv2.resize(image, (w, h), interpolation=cv2.INTER_NEAREST)
        with self._lock:
            self._frames[i] = _bgrx(image)
            self._dirty[i] = True
            self._sent.wait_for(lambda: not self._dirty[i] or not self._run, 2.0)
            return self._sent_at[i]

    def close(self) -> None:
        self._run = False
        self._thread.join(2)
        for s in self._senders:
            s.close()


class DirectDisplay:  # pragma: no cover - developer fallback, needs real outputs
    """Borderless fullscreen OpenCV windows at given desktop positions."""

    def __init__(self, outputs: list[tuple[int, int, int, int]]):  # (x, y, w, h)
        self.outputs = outputs
        for i, (x, y, w, h) in enumerate(outputs):
            name = stream_name(i)
            cv2.namedWindow(name, cv2.WINDOW_NORMAL)
            cv2.moveWindow(name, x, y)
            cv2.setWindowProperty(name, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)

    def show(self, projector_id: str, image: np.ndarray) -> float:
        cv2.imshow(stream_name(int(projector_id[1:]) - 1), image)
        cv2.waitKey(1)
        return time.monotonic()

    def close(self) -> None:
        cv2.destroyAllWindows()


def identify_card(index: int, size: tuple[int, int]) -> np.ndarray:
    w, h = size
    img = np.zeros((h, w), np.uint8)
    b = max(2, round(0.02 * h))
    img[:b], img[-b:], img[:, :b], img[:, -b:] = 255, 255, 255, 255
    text = f"P{index + 1}"
    scale = 0.4 * h / 22  # Hershey simplex cap height ~22 px at scale 1
    thick = max(2, round(scale * 2.5))
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
    cv2.putText(img, text, ((w - tw) // 2, (h + th) // 2), cv2.FONT_HERSHEY_SIMPLEX, scale, 255, thick, cv2.LINE_AA)
    return img
