import numpy as np
import pytest

from lazywarp.errors import CalibrationError
from lazywarp.phone.protocol import decode_binary, encode_binary
from lazywarp.phone.server import PhoneServer, PhoneSource
from tests.fake_phone import FakePhone

GRAD = np.tile(np.linspace(0, 255, 320).astype(np.uint8), (200, 1))


@pytest.fixture
def server():
    s = PhoneServer(port=0)
    yield s
    s.stop()


def _pair(server, **kw):
    token = server.start()
    phone = FakePhone(server.url(token), lambda: GRAD, **kw)
    phone.start()
    server.wait_for_phone(timeout=5)
    return phone


def test_binary_roundtrip():
    assert decode_binary(encode_binary({"t": "still", "id": "x"}, b"abc")) == ({"t": "still", "id": "x"}, b"abc")


def test_pair_and_capture(server):
    phone = _pair(server)
    img = server.capture("a", timeout=2)
    assert img.shape == GRAD.shape
    assert np.abs(img.astype(int) - GRAD).max() <= 3
    phone.stop()


def test_bad_token_refused(server):
    phone = _pair(server)
    intruder = FakePhone(server.url("wrong"), lambda: GRAD)
    intruder.start()
    assert intruder.wait_refused(timeout=5)
    assert server.capture("a", timeout=2).shape == GRAD.shape
    intruder.stop()
    phone.stop()


def test_used_token_refused(server):
    token = server.start()
    phone = FakePhone(server.url(token), lambda: GRAD)
    phone.start()
    server.wait_for_phone(timeout=5)
    again = FakePhone(server.url(token), lambda: GRAD)
    again.start()
    assert again.wait_refused(timeout=5)
    again.stop()
    phone.stop()


def test_drop_retries_then_fails(server):
    phone = _pair(server, drop_ids={"b": 1, "c": 2})
    assert server.capture("b", timeout=0.5).shape == GRAD.shape
    with pytest.raises(CalibrationError, match="no image for c"):
        server.capture("c", timeout=0.5)
    phone.stop()


def test_lock_broken(server):
    phone = _pair(server, break_lock_after=2)
    src = PhoneSource(server, timeout=2)
    src.grab()
    src.grab()
    with pytest.raises(CalibrationError, match="settings changed"):
        src.grab()
    phone.stop()


def test_lock_returns_values(server):
    phone = _pair(server)
    locked = server.lock()
    assert locked["t"] == "locked" and locked["iso"] > 0
    phone.stop()


def test_shared_fixture_matches_python_encoding():
    from pathlib import Path
    fx = Path(__file__).parent.parent / "protocol-fixtures" / "still_x_abc.bin"
    assert fx.read_bytes() == encode_binary({"t": "still", "id": "x"}, b"abc")


def test_late_still_from_failed_attempt_is_not_reused(server):
    scene = [GRAD]
    phone = FakePhone(server.url(server.start()), lambda: scene[0], delay_ids={"d": 2})
    phone.start()
    server.wait_for_phone(timeout=5)
    with pytest.raises(CalibrationError):
        server.capture("d", timeout=0.3)
    import time
    time.sleep(1.0)  # both late stills (of the old scene) have arrived by now
    scene[0] = 255 - GRAD
    img = server.capture("d", timeout=2)
    assert np.abs(img.astype(int) - (255 - GRAD)).max() <= 3
    phone.stop()


def test_phone_can_pair_again_after_disconnect(server):
    phone = _pair(server)
    phone.stop()
    import time
    deadline = time.monotonic() + 5
    while server.hello is not None and time.monotonic() < deadline:
        time.sleep(0.02)
    assert server.hello is None
    url = server.current_url()
    assert url is not None
    again = FakePhone(url, lambda: GRAD)
    again.start()
    server.wait_for_phone(timeout=5)
    assert server.capture("a", timeout=2).shape == GRAD.shape
    again.stop()
