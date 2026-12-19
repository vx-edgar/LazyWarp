"""LazyWarp main window: a left rail of five steps, one panel at a time."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QColor, QKeySequence, QPalette
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFileDialog, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from ..session import Project
from .steps import AlignStep, CalibrateStep, CameraStep, ExportStep, SetupStep
from . import workers
from .widgets import ACCENT

STYLE = f"""
QWidget {{ font-size: 13px; }}
QLabel#h1 {{ font-size: 22px; font-weight: 600; }}
QLabel#sub {{ color: #9aa0ac; }}
QLabel#mono {{ font-family: monospace; color: #d6d9e0; }}
QLabel#brand {{ font-size: 18px; font-weight: 700; color: {ACCENT}; padding: 8px 4px 16px 4px; }}
QGroupBox {{ border: 1px solid #2c303a; border-radius: 8px; padding: 12px; }}
QPushButton {{ padding: 6px 14px; border-radius: 6px; background: #2a2e38; border: 1px solid #353a46; }}
QPushButton:hover {{ background: #323745; }}
QPushButton[primary="true"] {{ background: {ACCENT}; color: white; border: none; font-weight: 600; padding: 8px 22px; }}
QPushButton[primary="true"]:disabled {{ background: #34405a; color: #8c93a3; }}
QPushButton#nav {{ text-align: left; padding: 10px 14px; background: transparent; border: none; font-size: 14px; }}
QPushButton#nav:checked {{ background: #262b36; color: {ACCENT}; font-weight: 600; }}
QPushButton#nav:disabled {{ color: #555b68; }}
QWidget#rail {{ background: #16181d; }}
"""


class MainWindow(QMainWindow):
    def __init__(self, project: Project, session_dir: Path, display_factory, phone_factory, sync: bool = False,
                 sleep=time.sleep, latency_settle: float = 1.0, pair_url: str | None = None):
        super().__init__()
        self.setWindowTitle("LazyWarp")
        self.project, self.session_dir = project, Path(session_dir)
        self.display_factory, self.phone_factory = display_factory, phone_factory
        self.sync, self.sleep, self.latency_settle, self.pair_url = sync, sleep, latency_settle, pair_url
        self.display = self.phone = None
        self.jobs: list = []
        self.busy = False
        self.blank_timer = QTimer(self, singleShot=True)
        self.blank_timer.timeout.connect(self.blank)
        self.project_file: Path | None = None

        self.setup, self.camera, self.calibrate = SetupStep(self), CameraStep(self), CalibrateStep(self)
        self.align, self.export = AlignStep(self), ExportStep(self)
        self.steps = [self.setup, self.camera, self.calibrate, self.align, self.export]

        rail = QWidget(objectName="rail")
        rail.setFixedWidth(210)
        rl = QVBoxLayout(rail)
        rl.addWidget(QLabel("LazyWarp", objectName="brand"))
        self._nav = QButtonGroup(self)
        self._nav_buttons = []
        for i, step in enumerate(self.steps):
            b = QPushButton(objectName="nav", checkable=True)
            b.clicked.connect(lambda _=False, i=i: self.goto(i))
            self._nav.addButton(b)
            self._nav_buttons.append(b)
            rl.addWidget(b)
            step.done_changed.connect(self._update_nav)
        rl.addStretch(1)
        self.stack = QStackedWidget()
        for step in self.steps:
            self.stack.addWidget(step)
        central = QWidget()
        cl = QHBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(rail)
        cl.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self._menu()
        self.resize(1200, 760)
        self._update_nav()
        self.goto(0)

    # --- navigation: a step opens only when every step before it is done
    def nav_button(self, i: int) -> QPushButton:
        return self._nav_buttons[i]

    def _update_nav(self):
        for i, (b, step) in enumerate(zip(self._nav_buttons, self.steps)):
            b.setText(("✓  " if step.is_done else "    ") + step.title.replace("&", "&&"))  # & is a mnemonic in buttons
            b.setEnabled(not self.busy and all(s.is_done for s in self.steps[:i]))

    def goto(self, i: int) -> None:
        if self.stack.currentWidget() is self.camera and i != 1:
            self.camera.timer.stop()
        self._nav_buttons[i].setChecked(True)
        self.stack.setCurrentIndex(i)
        self.steps[i].on_enter()

    # --- one hardware job at a time: nav and every primary button wait for it
    def run(self, fn, on_done, on_failed, on_progress=None):
        self._set_busy(True)

        def done(r):
            self._set_busy(False)
            on_done(r)

        def failed(msg):
            self._set_busy(False)
            on_failed(msg)
        return workers.run(fn, done, failed, on_progress, sync=self.sync, keep=self.jobs)

    def _set_busy(self, on: bool) -> None:
        self.busy = on
        if on:
            self.blank_timer.stop()
            self._was_enabled = [s.primary.isEnabled() for s in self.steps]
            for s in self.steps:
                s.primary.setEnabled(False)
        else:
            for s, en in zip(self.steps, self._was_enabled):
                s.primary.setEnabled(en)
        self._update_nav()

    # --- hardware, created on first use
    def ensure_display(self):
        sizes = [tuple(s) for s in self.project.projectors]
        if self.display is not None and [tuple(s) for s in self.display.sizes] != sizes:
            self.display.close()
            self.display = None
        if self.display is None:
            self.display = self.display_factory(sizes)
        return self.display

    def ensure_phone(self):
        if self.phone is None:
            self.phone = self.phone_factory(self.ensure_display())
        return self.phone

    def blank(self):
        if self.display is not None:
            for pid, (w, h) in zip(self.project.ids, self.project.projectors):
                self.display.show(pid, np.zeros((h, w), np.uint8))

    # --- File menu
    def _menu(self):
        m = self.menuBar().addMenu("&File")
        for text, key, fn in (("New", QKeySequence.New, self._new), ("Open…", QKeySequence.Open, self._open),
                              ("Save", QKeySequence.Save, self._save), ("Save As…", QKeySequence.SaveAs, self._save_as)):
            a = QAction(text, self, shortcut=key)
            a.triggered.connect(fn)
            m.addAction(a)

    def _reload(self, project: Project, path: Path | None):
        """Rebuild the window around another project (simplest way to refresh every panel)."""
        w = MainWindow(project, path.with_suffix(".session") if path else self.session_dir, self.display_factory,
                       self.phone_factory, self.sync, self.sleep, self.latency_settle, self.pair_url)
        w.display, w.phone, w.project_file = self.display, self.phone, path
        for s in (w.setup, w.camera, w.calibrate):  # captures on disk are reused; the user re-checks from Setup
            s.mark_done(False)
        w.show()
        self.display = None  # handed over; don't close it with this window
        self.close()
        _windows[:] = [w]

    def _new(self):
        self._reload(Project(projectors=[(1920, 1080)] * 2, canvas=(3840, 1080)), None)

    def _open(self):
        f, _ = QFileDialog.getOpenFileName(self, "Open project", "", "LazyWarp project (*.lazywarp)")
        if f:
            try:
                self._reload(Project.load(Path(f)), Path(f))
            except (OSError, ValueError, KeyError) as e:
                QMessageBox.warning(self, "LazyWarp", f"Could not open {f}: {e}")

    def _save(self):
        if self.project_file is None:
            return self._save_as()
        self.project.save(self.project_file)

    def _save_as(self):
        f, _ = QFileDialog.getSaveFileName(self, "Save project", "", "LazyWarp project (*.lazywarp)")
        if f:
            self.project_file = Path(f).with_suffix(".lazywarp")
            self.project.save(self.project_file)

    def closeEvent(self, e):
        if self.display is not None:
            self.display.close()
        super().closeEvent(e)


_windows: list[MainWindow] = []


def dark(app: QApplication) -> None:
    app.setStyle("Fusion")
    p = QPalette()
    for role, c in ((QPalette.Window, "#1c1f26"), (QPalette.WindowText, "#e6e8ec"), (QPalette.Base, "#14161b"),
                    (QPalette.AlternateBase, "#1c1f26"), (QPalette.Text, "#e6e8ec"), (QPalette.Button, "#2a2e38"),
                    (QPalette.ButtonText, "#e6e8ec"), (QPalette.Highlight, ACCENT), (QPalette.HighlightedText, "#ffffff"),
                    (QPalette.ToolTipBase, "#2a2e38"), (QPalette.ToolTipText, "#e6e8ec")):
        p.setColor(role, QColor(c))
    p.setColor(QPalette.PlaceholderText, QColor("#7a8090"))
    p.setColor(QPalette.Disabled, QPalette.Text, QColor("#5a5f6b"))
    p.setColor(QPalette.Disabled, QPalette.ButtonText, QColor("#5a5f6b"))
    app.setPalette(p)
    app.setStyleSheet(STYLE)


def main() -> None:  # pragma: no cover - needs NDI runtime and a phone
    from ..ndi_display import NdiDisplay
    from ..phone.server import PhoneServer

    app = QApplication(sys.argv)
    dark(app)
    server = PhoneServer()
    server.start()
    home = Path.home() / "LazyWarp"
    home.mkdir(exist_ok=True)
    project = Project(projectors=[(1920, 1080)] * 2, canvas=(3840, 1080))
    w = MainWindow(project, home / "session", NdiDisplay, lambda _d: server, pair_url=server.current_url)
    _windows.append(w)
    w.show()
    code = app.exec()
    server.stop()
    sys.exit(code)


if __name__ == "__main__":  # pragma: no cover
    main()
