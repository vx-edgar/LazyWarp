import time

import numpy as np

from lazywarp.display import stream_name
from lazywarp.ndi_display import NdiDisplay, identify_card


class FakeSender:
    def __init__(self, name, size):
        self.name, self.size, self.frames = name, size, []

    def send(self, frame):
        self.frames.append(frame.copy())

    def close(self):
        pass


def _display(sizes):
    made = []

    def factory(name, size):
        made.append(FakeSender(name, size))
        return made[-1]
    return NdiDisplay(sizes, sender_factory=factory, fps=100), made


def test_stream_names():
    assert [stream_name(i) for i in range(4)] == ["LazyWarp P1", "LazyWarp P2", "LazyWarp P3", "LazyWarp P4"]


def test_idle_black_and_native_size():
    d, made = _display([(1920, 1080), (1280, 800)])
    time.sleep(0.05)
    d.close()
    assert [s.name for s in made] == ["LazyWarp P1", "LazyWarp P2"]
    assert made[0].frames[0].shape[:2] == (1080, 1920) and not made[0].frames[0][..., :3].any()
    assert made[1].frames[0].shape[:2] == (800, 1280) and not made[1].frames[0][..., :3].any()


def test_show_switches_only_that_stream():
    d, made = _display([(64, 32), (64, 32)])
    t = d.show("P2", np.full((32, 64), 255, np.uint8))
    assert isinstance(t, float)
    time.sleep(0.05)
    d.close()
    assert not made[0].frames[-1][..., :3].any()
    assert (made[1].frames[-1][..., :3] == 255).all()


def test_identify_card_has_text():
    card = identify_card(2, (1920, 1080))
    h, w = card.shape
    centre = card[h // 3: 2 * h // 3, w // 3: 2 * w // 3]
    assert (centre > 0).mean() > 0.02
    assert (card[:5] == 255).all() and (card[:, :5] == 255).all()
