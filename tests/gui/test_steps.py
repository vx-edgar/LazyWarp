import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton

from lazywarp.display import stream_name
from lazywarp.gui.app import MainWindow
from lazywarp.session import Project
from tests.sim import outer_corners, two_by_one_rig
from tests.sim_phone import FakeDisplay, SimPhone


@pytest.fixture
def rig():
    return two_by_one_rig()


def make_win(qtbot, rig, tmp_path, latency=0.0, **kw):
    displays = []

    def factory(sizes):
        displays.append(FakeDisplay(sizes))
        return displays[-1]

    phone_box = {}

    def phone_factory(display):
        phone_box["p"] = SimPhone(rig, display, latency=latency, ref_ns=16_666_667)
        return phone_box["p"]
    project = Project(projectors=[rig.proj_size] * 2, canvas=(600, 300),
                      corners=[tuple(map(float, c)) for c in outer_corners(rig)], export_dir=tmp_path / "watch")
    opts = dict(sync=True, sleep=lambda s: None, latency_settle=0.01) | kw
    w = MainWindow(project, tmp_path / "session", display_factory=factory, phone_factory=phone_factory, **opts)
    w.phone_box = phone_box
    qtbot.addWidget(w)
    return w


@pytest.fixture
def win(qtbot, rig, tmp_path):
    return make_win(qtbot, rig, tmp_path)


def _enabled(win):
    return [win.nav_button(i).isEnabled() for i in range(5)]


def test_steps_gate_in_order(win):
    assert _enabled(win) == [True, False, False, False, False]
    win.setup.primary.click()  # Identify
    assert _enabled(win)[:3] == [True, True, False]
    win.goto(1)
    win.camera.primary.click()  # Lock
    assert _enabled(win)[:3] == [True, True, True]


def test_one_primary_button_per_step(win):
    for step in win.steps:
        prim = [b for b in step.findChildren(QPushButton) if b.property("primary")]
        assert len(prim) == 1, step.title


def test_copy_names_match_streams(win):
    assert win.setup.stream_labels() == [stream_name(0), stream_name(1)]


def test_export_disabled_reason(win):
    win.project.coverage = {"P1": 0.99, "P2": 0.91}
    win.export.refresh()
    assert not win.export.primary.isEnabled()
    assert win.export.status.text() == "P2: 91% coverage (needs 95%)"


def _calibrated(win):
    win.setup.primary.click()
    win.goto(1)
    win.camera.primary.click()
    win.goto(2)
    win.calibrate.primary.click()


def test_nudge_moves_point(win, qtbot):
    _calibrated(win)
    win.goto(3)
    view = win.align.grid_view
    view.select_point(4, 4)
    for _ in range(3):
        qtbot.keyClick(view, Qt.Key_Right)
    qtbot.keyClick(view, Qt.Key_Right, Qt.ShiftModifier)
    assert win.project.finetune.offsets["P1"][4, 4, 0] == 13


def test_errors_show_in_status_line(win):
    win.setup.primary.click()
    win.goto(1)
    win.camera.primary.click()
    win.phone_box["p"].lock_broken = True
    win.goto(2)
    win.calibrate.primary.click()
    assert "settings changed" in win.calibrate.status.text()
    assert not win.calibrate.is_done


def test_new_project_keeps_phone(win):
    from lazywarp.gui import app
    win._new()
    new = app._windows[-1]
    assert new.ensure_phone() is not None
    new.close()


def test_masks_survive_reentering_align(win):
    _calibrated(win)
    mask = [[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.6]]
    win.project.masks = [mask]
    win.goto(3)
    win.align._canvas_changed()  # e.g. a corner drag
    assert len(win.project.masks) == 1
    assert np.allclose(win.project.masks[0], mask, atol=1e-3)


def test_align_resolves_after_recapture(win, monkeypatch):
    from lazywarp.gui import steps
    calls = []
    real = steps.solve
    monkeypatch.setattr(steps, "solve", lambda *a, **k: calls.append(1) or real(*a, **k))
    _calibrated(win)
    win.goto(3)
    n = len(calls)
    win.goto(2)
    win.calibrate.capture([1])
    win.goto(3)
    assert len(calls) > n


def _offsets(win):
    ft = win.project.finetune
    for pid in ("P1", "P2"):
        ft.offsets[pid] = np.full((9, 9, 2), 5, np.float32)


def test_recapture_without_keep_resets_only_that_projector(win):
    _calibrated(win)
    _offsets(win)
    win.project.keep_finetune = False
    win.goto(2)
    win.calibrate.capture([1])
    assert "P2" not in win.project.finetune.offsets
    assert win.project.finetune.offsets["P1"][0, 0, 0] == 5


def test_failed_recapture_keeps_finetune(win):
    _calibrated(win)
    _offsets(win)
    win.project.keep_finetune = False
    win.phone_box["p"].lock_broken = True
    win.goto(2)
    win.calibrate.primary.click()  # full re-capture that fails
    assert win.project.finetune.offsets["P2"][0, 0, 0] == 5


def test_busy_job_locks_navigation(win, monkeypatch):
    from lazywarp.gui import steps
    seen = []

    def fake_tune(display, phone, caps, n, sleep):
        seen.append((win.nav_button(0).isEnabled(), win.setup.primary.isEnabled(), win.blank_timer.isActive()))
        return phone.lock()
    monkeypatch.setattr(steps, "auto_tune", fake_tune)
    win.setup.primary.click()
    win.blank_timer.start(5000)
    win.goto(1)
    win.camera.primary.click()
    assert seen == [(False, False, False)]
    assert win.nav_button(0).isEnabled() and win.setup.primary.isEnabled()


def test_camera_visibility_waits_for_measured_latency(qtbot, rig, tmp_path, monkeypatch):
    import time
    from lazywarp.gui import steps
    monkeypatch.setattr(steps, "auto_tune", lambda display, phone, caps, n, sleep: phone.lock())
    w = make_win(qtbot, rig, tmp_path, latency=0.6, sleep=time.sleep, latency_settle=0.05)
    w.setup.primary.click()
    w.goto(1)
    w.camera.primary.click()
    assert w.camera.is_done, w.camera.status.text()


def test_qr_follows_new_pairing_code(win):
    url = ["lazywarp://pair?h=10.0.0.2&p=47800&k=a"]
    win.pair_url = lambda: url[0]
    win.setup.primary.click()
    win.goto(1)
    first = win.camera.qr_url
    url[0] = "lazywarp://pair?h=10.0.0.2&p=47800&k=b"
    win.camera.tick()
    assert first.endswith("k=a") and win.camera.qr_url.endswith("k=b")
