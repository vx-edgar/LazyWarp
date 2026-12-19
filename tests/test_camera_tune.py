import numpy as np
import pytest

from lazywarp.camera_tune import auto_tune, measure_latency, settle_ms
from lazywarp.errors import CalibrationError
from tests.sim import two_by_one_rig
from tests.sim_phone import FakeDisplay, SimPhone

NOSLEEP = lambda s: None  # noqa: E731


def _rig():
    rig = two_by_one_rig()
    return rig, FakeDisplay([rig.proj_size] * 2)


def test_auto_tune_converges():
    rig, disp = _rig()
    phone = SimPhone(rig, disp)  # 1/60 s start is 4x over the reference exposure
    out = auto_tune(disp, phone, phone.caps, 2, sleep=NOSLEEP)
    _, img = phone.latest_preview()
    assert (img >= 250).mean() <= 0.005
    assert np.percentile(img, 99) >= 180
    assert out["iso"] == phone.caps["iso_min"] and phone.lock_calls == 1


def test_auto_tune_too_dark():
    rig, disp = _rig()
    phone = SimPhone(rig, disp, caps={**SimPhone(rig, disp).caps, "exp_max_ns": 80_000})
    with pytest.raises(CalibrationError, match="too dark"):
        auto_tune(disp, phone, phone.caps, 2, sleep=NOSLEEP)


def test_latency_measured():
    rig, disp = _rig()
    phone = SimPhone(rig, disp, latency=0.12, ref_ns=16_666_667)
    lat = measure_latency(disp, phone, 0, settle=0.05)
    assert lat == pytest.approx(0.12, abs=0.04)
    assert settle_ms(0.12) == 360 and settle_ms(0.05) == 300


def test_latency_wrong_stream():
    rig, disp = _rig()
    phone = SimPhone(rig, disp, connected=False)
    with pytest.raises(CalibrationError, match="no change seen on P1"):
        measure_latency(disp, phone, 0, timeout=0.3, settle=0.01)
