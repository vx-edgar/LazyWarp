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


@pytest.fixture
def win(qtbot, rig, tmp_path):
    displays = []

    def factory(sizes):
        displays.append(FakeDisplay(sizes))
        return displays[-1]

    phone_box = {}

    def phone_factory(display):
        phone_box["p"] = SimPhone(rig, display, ref_ns=16_666_667)
        return phone_box["p"]
    project = Project(projectors=[rig.proj_size] * 2, canvas=(600, 300),
                      corners=[tuple(map(float, c)) for c in outer_corners(rig)], export_dir=tmp_path / "watch")
    w = MainWindow(project, tmp_path / "session", display_factory=factory, phone_factory=phone_factory,
                   sync=True, sleep=lambda s: None, latency_settle=0.01)
    w.phone_box = phone_box
    qtbot.addWidget(w)
    return w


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
