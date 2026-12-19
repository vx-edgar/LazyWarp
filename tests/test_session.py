import os
from pathlib import Path

import numpy as np
import pytest

from lazywarp.errors import CalibrationError
from lazywarp.finetune import FineTune
from lazywarp.mpcdi import read_mpcdi
from lazywarp.session import Project, capture_all, export
from tests.sim import outer_corners, two_by_one_rig
from tests.sim_phone import FakeDisplay, SimPhone

NOSLEEP = lambda s: None  # noqa: E731


def _project(rig, tmp_path, **kw):
    return Project(projectors=[rig.proj_size] * len(rig.homographies), canvas=(600, 300), watchout=None,
                   corners=[tuple(map(float, c)) for c in outer_corners(rig)], export_dir=tmp_path / "watch", **kw)


def _phone(rig):
    disp = FakeDisplay([rig.proj_size] * len(rig.homographies))
    phone = SimPhone(rig, disp, ref_ns=16_666_667)
    return disp, phone


def test_capture_solve_export(tmp_path):
    rig = two_by_one_rig()
    disp, phone = _phone(rig)
    proj = _project(rig, tmp_path)
    cov = capture_all(proj, disp, phone, tmp_path / "s", sleep=NOSLEEP, latency_settle=0.01)
    assert all(c >= 0.95 for c in cov.values())
    out = export(proj, tmp_path / "s")
    assert out == tmp_path / "watch" / "LazyWarp.mpcdi"
    _, regions = read_mpcdi(out)
    assert [r.id for r in regions] == ["P1", "P2"]


def test_recapture_one(tmp_path):
    rig = two_by_one_rig()
    disp, phone = _phone(rig)
    proj = _project(rig, tmp_path)
    capture_all(proj, disp, phone, tmp_path / "s", sleep=NOSLEEP, latency_settle=0.01)
    before = {p: os.stat(p).st_mtime_ns for p in (tmp_path / "s" / "P1").glob("*.png")}
    capture_all(proj, disp, phone, tmp_path / "s", only=[1], sleep=NOSLEEP, latency_settle=0.01)
    assert before == {p: os.stat(p).st_mtime_ns for p in (tmp_path / "s" / "P1").glob("*.png")}
    assert len(list((tmp_path / "s" / "P2").glob("*.png"))) == len(before)


def test_export_blocked_message(tmp_path):
    rig = two_by_one_rig()
    rig.homographies[1] = np.array([[1, 0, 260], [0, 1, 0], [0, 0, 1]], float) @ rig.homographies[1]
    disp, phone = _phone(rig)
    proj = _project(rig, tmp_path)
    cov = capture_all(proj, disp, phone, tmp_path / "s", sleep=NOSLEEP, latency_settle=0.01)
    assert cov["P2"] < 0.95
    with pytest.raises(CalibrationError, match="P2:"):
        export(proj, tmp_path / "s")
    assert not (tmp_path / "watch" / "LazyWarp.mpcdi").exists()


def test_drift_raises(tmp_path):
    rig = two_by_one_rig()
    disp, phone = _phone(rig)

    class Drifting(type(phone)):
        def capture(self, id, timeout=10.0):
            img = super().capture(id, timeout)
            return np.clip(img.astype(int) + (20 if id.endswith("white_end") else 0), 0, 255).astype(np.uint8)
    phone.__class__ = Drifting
    with pytest.raises(CalibrationError, match="camera moved or exposure changed"):
        capture_all(_project(rig, tmp_path), disp, phone, tmp_path / "s", sleep=NOSLEEP, latency_settle=0.01)


def test_project_roundtrip(tmp_path):
    rig = two_by_one_rig()
    proj = _project(rig, tmp_path, finetune=FineTune(offsets={"P1": np.ones((9, 9, 2), np.float32)}))
    proj.save(tmp_path / "x.lazywarp")
    back = Project.load(tmp_path / "x.lazywarp")
    assert back.canvas == proj.canvas and back.export_dir == proj.export_dir
    assert np.array_equal(back.finetune.offsets["P1"], proj.finetune.offsets["P1"])
