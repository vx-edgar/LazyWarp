import json

import pytest

from lazywarp.errors import CalibrationError
from lazywarp.spike import run_spike
from tests.sim import two_by_one_rig
from tests.sim_phone import FakeDisplay, SimPhone
from tests.test_watchout import _server

NOSLEEP = lambda s: None  # noqa: E731


def _setup(**kw):
    rig = two_by_one_rig()
    disp = FakeDisplay([rig.proj_size] * 2)
    return rig, disp, SimPhone(rig, disp, **kw)


def test_spike_sim(tmp_path):
    rig, disp, phone = _setup()
    rep = run_spike(disp, phone, phone.caps, rig.proj_size, tmp_path, None, sleep=NOSLEEP, latency_settle=0.01)
    assert rep["valid_pct"] >= 95 and rep["finest_bit_ok"]
    assert (tmp_path / "coverage.png").exists()
    assert json.loads((tmp_path / "report.json").read_text())["valid_pct"] == rep["valid_pct"]


class BreakingPhone(SimPhone):
    def capture(self, id, timeout=10.0):
        if self.captures >= 5:
            self.lock_broken = True  # the real server sets this on a settings_changed message
        return super().capture(id, timeout)


def test_spike_exits_calibration_mode_on_error(tmp_path):
    rig = two_by_one_rig()
    disp = FakeDisplay([rig.proj_size] * 2)
    phone = BreakingPhone(rig, disp)
    srv, seen = _server()
    with pytest.raises(CalibrationError, match="settings changed"):
        run_spike(disp, phone, phone.caps, rig.proj_size, tmp_path, ("127.0.0.1", srv.server_address[1]),
                  sleep=NOSLEEP, latency_settle=0.01)
    srv.shutdown()
    assert [b["displaycalibration"] for _, b in seen] == [1.0, 0.0]
