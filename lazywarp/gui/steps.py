"""The five steps. Each panel: title, one group of controls, collapsed Advanced, status line, one primary button."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QGridLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton, QSlider, QSpinBox,
                               QTabWidget, QVBoxLayout, QWidget)

from ..camera_tune import auto_tune, measure_latency, settle_ms
from ..display import stream_name
from ..errors import CalibrationError
from ..finetune import export_allowed
from ..ndi_display import identify_card
from ..patterns import decode
from ..render import render_projector
from ..session import EXPORT_NAME, capture_all, export
from ..solve import load_captures, solve
from ..spike import coverage_image
from .widgets import AdvancedDrawer, ImageView, StatusLine, TrafficLight, primary_button


class Step(QWidget):
    done_changed = Signal()

    def __init__(self, win, title: str, subtitle: str, primary_text: str):
        super().__init__()
        self.win, self.title, self.is_done = win, title, False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(16)
        h = QLabel(title)
        h.setObjectName("h1")
        sub = QLabel(subtitle)
        sub.setObjectName("sub")
        sub.setWordWrap(True)
        lay.addWidget(h)
        lay.addWidget(sub)
        self.group = QGroupBox()
        self.body = QVBoxLayout(self.group)
        self.body.setSpacing(12)
        lay.addWidget(self.group, 1)
        self.adv = QWidget()
        self.adv_form = QFormLayout(self.adv)
        self.drawer = AdvancedDrawer(self.adv)
        lay.addWidget(self.drawer)
        bottom = QHBoxLayout()
        self.status = StatusLine()
        self.primary = primary_button(primary_text)
        self.primary.clicked.connect(self.on_primary)
        bottom.addWidget(self.status, 1)
        bottom.addWidget(self.primary)
        lay.addLayout(bottom)

    def mark_done(self, done: bool) -> None:
        self.is_done = done
        self.done_changed.emit()

    def on_enter(self) -> None: ...
    def on_primary(self) -> None: ...

    def fail(self, msg: str) -> None:
        self.status.error(msg)
        self.mark_done(False)


def _size(text: str) -> tuple[int, int]:
    try:
        w, h = (int(v) for v in text.lower().replace(" ", "").split("x"))
        assert w > 0 and h > 0
        return w, h
    except (ValueError, AssertionError):
        raise CalibrationError(f"'{text}' is not a resolution like 1920x1080") from None


# ---------------------------------------------------------------- 1 Setup
class SetupStep(Step):
    def __init__(self, win):
        super().__init__(win, "1  Setup", "Projectors, canvas and WATCHOUT. Then put each LazyWarp stream name into the "
                         "matching display's NDI Calibration Stream in WATCHOUT and press Identify.", "Identify")
        p = win.project
        form = QFormLayout()
        self.count = QSpinBox(minimum=1, maximum=4, value=len(p.projectors))
        self.count.valueChanged.connect(self._rows)
        form.addRow("Projectors", self.count)
        self.canvas = QLineEdit(f"{p.canvas[0]}x{p.canvas[1]}")
        form.addRow("Canvas (WATCHOUT stage px)", self.canvas)
        wo = QHBoxLayout()
        self.watchout = QLineEdit(f"{p.watchout[0]}:{p.watchout[1]}" if p.watchout else "")
        self.watchout.setPlaceholderText("Operative IP:port (optional)")
        self.calib = QCheckBox("Calibration mode", checked=p.calib_mode)
        wo.addWidget(self.watchout, 1)
        wo.addWidget(self.calib)
        form.addRow("WATCHOUT", wo)
        ex = QHBoxLayout()
        self.export_dir = QLineEdit(str(p.export_dir or ""))
        self.export_dir.setPlaceholderText("WATCHOUT Asset Watcher folder")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        ex.addWidget(self.export_dir, 1)
        ex.addWidget(browse)
        form.addRow("Export folder", ex)
        self.body.addLayout(form)
        grid = QGridLayout()
        grid.addWidget(QLabel("Projector"), 0, 0)
        grid.addWidget(QLabel("Resolution"), 0, 1)
        grid.addWidget(QLabel("NDI Calibration Stream name"), 0, 2)
        self.rows = []
        for i in range(4):
            res = QLineEdit("x".join(map(str, p.projectors[i] if i < len(p.projectors) else (1920, 1080))))
            name = QLabel(stream_name(i))
            name.setObjectName("mono")
            copy = QPushButton("Copy")
            copy.clicked.connect(lambda _=False, n=stream_name(i): QGuiApplication.clipboard().setText(n))
            tag = QLabel(f"P{i + 1}")
            for c, w in enumerate((tag, res, name, copy)):
                grid.addWidget(w, i + 1, c)
            self.rows.append((tag, res, name, copy))
        self.body.addLayout(grid)
        self.body.addStretch(1)
        self._rows()

    def _rows(self):
        for i, row in enumerate(self.rows):
            for w in row:
                w.setVisible(i < self.count.value())

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "WATCHOUT Asset Watcher folder")
        if d:
            self.export_dir.setText(d)

    def stream_labels(self) -> list[str]:
        return [r[2].text() for r in self.rows[: self.count.value()]]

    def apply(self) -> None:
        p = self.win.project
        p.projectors = [_size(r[1].text()) for r in self.rows[: self.count.value()]]
        p.canvas = _size(self.canvas.text())
        wo = self.watchout.text().strip()
        if wo:
            host, _, port = wo.rpartition(":")
            if not host or not port.isdigit():
                raise CalibrationError("WATCHOUT: enter the Operative as IP:port")
            p.watchout = (host, int(port))
        else:
            p.watchout = None
        p.calib_mode = self.calib.isChecked()
        p.export_dir = Path(self.export_dir.text()) if self.export_dir.text().strip() else None

    def on_primary(self):
        try:
            self.apply()
        except CalibrationError as e:
            return self.fail(str(e))
        display = self.win.ensure_display()
        for i, size in enumerate(self.win.project.projectors):
            display.show(f"P{i + 1}", identify_card(i, size))
        if not self.win.sync:
            self.win.blank_timer.start(5000)
        self.status.info("Each projector shows its number for 5 s. If one stays dark, check its stream name in WATCHOUT.")
        self.mark_done(True)


# ---------------------------------------------------------------- 2 Camera
class CameraStep(Step):
    def __init__(self, win):
        super().__init__(win, "2  Camera", "Scan the code with LazyWarp Cam, put the phone on a tripod so it sees every "
                         "projector, then press Lock. LazyWarp sets the exposure and locks focus and white balance.", "Lock")
        row = QHBoxLayout()
        self.qr = ImageView("Pairing code")
        self.qr.setFixedSize(200, 200)
        self.preview = ImageView("Waiting for the phone…")
        row.addWidget(self.qr)
        row.addWidget(self.preview, 1)
        self.body.addLayout(row, 1)
        self.phone_info = QLabel("No phone paired")
        self.body.addWidget(self.phone_info)
        lights = QHBoxLayout()
        self.visible = TrafficLight("All projectors visible")
        self.clip = TrafficLight("No clipping")
        self.focus = TrafficLight("Focus OK")
        for l in (self.visible, self.clip, self.focus):
            lights.addWidget(l)
        self.body.addLayout(lights)
        self.iso = QSpinBox(minimum=0, maximum=12800, value=0, specialValueText="auto (lowest)")
        self.shutter = QSpinBox(minimum=0, maximum=1000, value=0, suffix=" ms", specialValueText="auto")
        self.focus_min = QSpinBox(minimum=1, maximum=1000, value=20)
        apply = QPushButton("Apply exposure")
        apply.clicked.connect(self._manual)
        self.adv_form.addRow("ISO", self.iso)
        self.adv_form.addRow("Shutter", self.shutter)
        self.adv_form.addRow("", apply)
        self.adv_form.addRow("Focus threshold", self.focus_min)
        self.qr_url = None
        self.timer = QTimer(self, interval=200)
        self.timer.timeout.connect(self.tick)

    def on_enter(self):
        self.win.ensure_phone()
        self.tick()
        self.timer.start()

    def _refresh_qr(self):
        url = self.win.pair_url() if callable(self.win.pair_url) else self.win.pair_url
        if url and url != self.qr_url:  # None while paired: keep showing the last code
            from PySide6.QtGui import QPixmap
            from ..phone.protocol import qr_png
            pix = QPixmap()
            pix.loadFromData(qr_png(url))
            self.qr.set_image(pix)
            self.qr_url = url

    def tick(self):
        self._refresh_qr()
        phone = self.win.phone
        hello = getattr(phone, "hello", None) if phone else None
        if not hello:
            self.phone_info.setText("No phone paired — open LazyWarp Cam and scan the code")
            self.primary.setEnabled(False)
            return
        caps = hello.get("caps", {})
        manual = caps.get("manual_sensor", False)
        self.phone_info.setText(f"{hello.get('model', 'Phone')} — "
                                + ("manual camera control OK" if manual else "this phone does not allow manual camera control"))
        self.primary.setEnabled(bool(manual))
        prev = phone.latest_preview()
        if prev is None:
            return
        img = prev[1]
        self.preview.set_image(img)
        self.clip.set(bool((img >= 250).mean() <= 0.005))
        self.focus.set(bool(cv2.Laplacian(img, cv2.CV_64F).var() >= self.focus_min.value()))

    def _manual(self):
        phone, caps = self.win.phone, self.win.phone.hello["caps"]
        iso = self.iso.value() or caps["iso_min"]
        ns = (self.shutter.value() or 16) * 1_000_000
        phone.set_exposure(ns, iso)
        self.status.info(f"Exposure set to {ns / 1e6:.0f} ms, ISO {iso}. Press Lock to keep it.")

    def on_primary(self):
        win, phone = self.win, self.win.phone
        caps, display, n = phone.hello["caps"], win.ensure_display(), len(win.project.projectors)
        manual_iso = self.iso.value()

        def work(job):
            if manual_iso:
                locked = dict(phone.lock())
            else:
                locked = auto_tune(display, phone, caps, n, sleep=win.sleep)
            visible = []
            # NDI + WATCHOUT + preview latency is unknown; measure it rather than guess a wait
            wait = settle_ms(measure_latency(display, phone, 0, settle=win.latency_settle)) / 1000
            blank = [np.zeros(s[::-1], np.uint8) for s in win.project.projectors]
            for i in range(n):
                display.show(f"P{i + 1}", blank[i])
            win.sleep(wait)
            dark = phone.latest_preview()[1].astype(np.int16)
            for i, s in enumerate(win.project.projectors):
                display.show(f"P{i + 1}", np.full(s[::-1], 255, np.uint8))
                win.sleep(wait)
                lit = phone.latest_preview()[1].astype(np.int16)
                visible.append(bool(((lit - dark) > 20).mean() >= 0.005))
                display.show(f"P{i + 1}", blank[i])
            return locked, visible

        def done(res):
            locked, visible = res
            win.project.locked = locked
            missing = [f"P{i + 1}" for i, v in enumerate(visible) if not v]
            self.visible.set(not missing)
            self.tick()
            if missing:
                return self.fail(f"{', '.join(missing)} not seen by the camera — check the NDI stream name and framing")
            self.status.info(f"Locked: {locked.get('exposure_ns', 0) / 1e6:.1f} ms, ISO {locked.get('iso')}. Keep the phone still.")
            self.mark_done(True)

        self.status.info("Setting exposure…")
        win.run(work, done, self.fail)


# ---------------------------------------------------------------- 3 Calibrate
class CalibrateStep(Step):
    def __init__(self, win):
        super().__init__(win, "3  Calibrate", "LazyWarp shows patterns on each projector through WATCHOUT and the phone "
                         "photographs them. Takes about a minute per projector; keep the room and the phone still.",
                         "Calibrate")
        self.grid = QGridLayout()
        self.body.addLayout(self.grid)
        self.body.addStretch(1)
        self.rows: list[tuple] = []
        self.min_contrast = QSpinBox(minimum=5, maximum=120, value=win.project.advanced["min_contrast"])
        self.settle = QSpinBox(minimum=0, maximum=5000, value=win.project.advanced.get("settle_override_ms") or 0,
                               suffix=" ms", specialValueText="auto (measured)")
        self.adv_form.addRow("Minimum contrast", self.min_contrast)
        self.adv_form.addRow("Settle time", self.settle)

    def on_enter(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.rows = []
        for i, pid in enumerate(self.win.project.ids):
            bar = QProgressBar(maximum=100, value=0, textVisible=False)
            light = TrafficLight("not captured")
            redo = QPushButton(f"Re-capture {pid}")
            redo.clicked.connect(lambda _=False, i=i: self.capture([i]))
            redo.setVisible(False)
            details = QPushButton("Details")
            details.clicked.connect(lambda _=False, i=i: self.details(i))
            details.setVisible(False)
            for c, w in enumerate((QLabel(pid), bar, light, redo, details)):
                self.grid.addWidget(w, i, c)
            self.rows.append((bar, light, redo, details))
        self.grid.setColumnStretch(1, 1)
        self.show_coverage(self.win.project.coverage)

    def on_primary(self):
        self.capture(None)

    def capture(self, only):
        win, p = self.win, self.win.project
        p.advanced["min_contrast"] = self.min_contrast.value()
        p.advanced["settle_override_ms"] = self.settle.value() or None
        display, phone = win.ensure_display(), win.phone
        self._only = only

        def work(job):
            return capture_all(p, display, phone, win.session_dir, only=only, progress=job.progress.emit,
                               sleep=win.sleep, latency_settle=win.latency_settle)

        def progress(i, k, n):
            self.rows[i][0].setValue(int(100 * k / n))

        self.status.info("Capturing…")
        self.primary.setEnabled(False)
        win.run(work, self._done, self._failed, progress)

    def _failed(self, msg):
        self.primary.setEnabled(True)
        self.fail(msg)

    def _done(self, cov):
        self.primary.setEnabled(True)
        p = self.win.project
        if not p.keep_finetune:  # new geometry: old point moves no longer fit
            for i in (self._only if self._only is not None else range(len(p.ids))):
                p.finetune.reset(p.ids[i])
        self.show_coverage(cov)
        ok, why = export_allowed(cov) if len(cov) == len(self.win.project.ids) else (False, "capture every projector")
        if ok:
            self.status.info("All projectors calibrated. Continue to Align & Blend.")
        else:
            self.status.error(why)
        self.mark_done(ok)

    def show_coverage(self, cov):
        for (bar, light, redo, details), pid in zip(self.rows, self.win.project.ids):
            if pid in cov:
                good = cov[pid] >= 0.95
                bar.setValue(100)
                light.set(good, f"{cov[pid] * 100:.0f}% seen")
                redo.setVisible(not good)
                details.setVisible(True)

    def details(self, i):
        p = self.win.project
        w, h = p.projectors[i]
        px, _ = decode(load_captures(self.win.session_dir / p.ids[i], w, h), w, h, p.advanced["min_contrast"])
        dlg = QDialog(self)
        dlg.setWindowTitle(f"{p.ids[i]} coverage")
        v = ImageView()
        v.set_image(coverage_image(px, w))
        QVBoxLayout(dlg).addWidget(v)
        dlg.resize(800, 480)
        dlg.show()


# ---------------------------------------------------------------- 4 Align & Blend
class CanvasView(ImageView):
    """Camera image with 4 draggable canvas corners and mask polygons (camera px)."""
    changed = Signal()

    def __init__(self):
        super().__init__("Calibrate first")
        self.img: np.ndarray | None = None
        self.corners: list[list[float]] = []
        self.masks: list[list[list[float]]] = []
        self.drawing: list[list[float]] | None = None
        self._drag = None
        self.setMouseTracking(True)

    def load(self, img, corners, masks):
        self.img, self.corners, self.masks = img, [list(c) for c in corners], masks
        self.set_image(img)
        self.update()

    def _xf(self):
        if self.img is None:
            return 1.0, 0.0, 0.0
        h, w = self.img.shape[:2]
        s = min(self.width() / w, self.height() / h)
        return s, (self.width() - w * s) / 2, (self.height() - h * s) / 2

    def _to_img(self, pos):
        s, ox, oy = self._xf()
        return [(pos.x() - ox) / s, (pos.y() - oy) / s]

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.img is None:
            return
        s, ox, oy = self._xf()
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        pts = [QPointF(ox + x * s, oy + y * s) for x, y in self.corners]
        q.setPen(QPen(QColor("#4f8cff"), 2))
        for a, b in zip(pts, pts[1:] + pts[:1]):
            q.drawLine(a, b)
        for p in pts:
            q.setBrush(QColor("#4f8cff"))
            q.drawEllipse(p, 6, 6)
        q.setPen(QPen(QColor("#ff5c5c"), 2))
        for poly in self.masks + ([self.drawing] if self.drawing else []):
            mp = [QPointF(ox + x * s, oy + y * s) for x, y in poly]
            for a, b in zip(mp, mp[1:] + (mp[:1] if poly is not self.drawing else [])):
                q.drawLine(a, b)
        q.end()

    def mousePressEvent(self, e):
        p = self._to_img(e.position())
        if self.drawing is not None:
            self.drawing.append(p)
            self.update()
            return
        s = self._xf()[0]
        d = [np.hypot(c[0] - p[0], c[1] - p[1]) * s for c in self.corners]
        if d and min(d) < 12:
            self._drag = int(np.argmin(d))

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.corners[self._drag] = self._to_img(e.position())
            self.update()

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.changed.emit()

    def mouseDoubleClickEvent(self, e):
        if self.drawing is not None and len(self.drawing) >= 3:
            self.masks.append(self.drawing)
            self.drawing = None
            self.changed.emit()
            self.update()


class WarpGridView(QWidget):
    """g x g control points over one projector. Drag or nudge with arrow keys (Shift = 10 px)."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(360, 220)
        self.size_px, self.grid, self.offsets = (1920, 1080), 9, None
        self.selected: set[tuple[int, int]] = set()
        self._press = None
        self._band = None

    def load(self, size, offsets):
        self.size_px, self.offsets, self.grid = size, offsets, offsets.shape[0]
        self.selected &= {(r, c) for r in range(self.grid) for c in range(self.grid)}
        self.update()

    def _rect(self):
        w, h = self.size_px
        s = min((self.width() - 20) / w, (self.height() - 20) / h)
        return QRectF((self.width() - w * s) / 2, (self.height() - h * s) / 2, w * s, h * s), s

    def _point(self, r, c):
        rect, s = self._rect()
        w, h = self.size_px
        g = self.grid - 1
        dx, dy = self.offsets[r, c]
        return QPointF(rect.left() + (c * (w - 1) / g + dx) * s, rect.top() + (r * (h - 1) / g + dy) * s)

    def select_point(self, r, c, add=False):
        if not add:
            self.selected = set()
        self.selected.add((r, c))
        self.setFocus()
        self.update()

    def paintEvent(self, e):
        if self.offsets is None:
            return
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        rect, _ = self._rect()
        q.fillRect(rect, QColor("#111318"))
        q.setPen(QPen(QColor("#3a3f4b"), 1))
        g = self.grid
        for r in range(g):
            for c in range(g):
                if c + 1 < g:
                    q.drawLine(self._point(r, c), self._point(r, c + 1))
                if r + 1 < g:
                    q.drawLine(self._point(r, c), self._point(r + 1, c))
        for r in range(g):
            for c in range(g):
                sel = (r, c) in self.selected
                q.setBrush(QColor("#4f8cff" if sel else "#b8bcc6"))
                q.setPen(Qt.NoPen)
                q.drawEllipse(self._point(r, c), 6 if sel else 4, 6 if sel else 4)
        if self._band:
            q.setPen(QPen(QColor("#4f8cff"), 1, Qt.DashLine))
            q.setBrush(Qt.NoBrush)
            q.drawRect(self._band)
        q.end()

    def _nearest(self, pos):
        best, bd = None, 12.0
        for r in range(self.grid):
            for c in range(self.grid):
                p = self._point(r, c)
                d = np.hypot(p.x() - pos.x(), p.y() - pos.y())
                if d < bd:
                    best, bd = (r, c), d
        return best

    def mousePressEvent(self, e):
        self.setFocus()
        hit = self._nearest(e.position())
        add = bool(e.modifiers() & Qt.ControlModifier)
        if hit:
            if hit not in self.selected:
                self.select_point(*hit, add=add)
            self._press = e.position()
        else:
            self._band = QRectF(e.position(), e.position())
            if not add:
                self.selected = set()
        self.update()

    def mouseMoveEvent(self, e):
        if self._press is not None:
            _, s = self._rect()
            d = e.position() - self._press
            self._press = e.position()
            self.move(d.x() / s, d.y() / s)
        elif self._band is not None:
            self._band.setBottomRight(e.position())
            self.update()

    def mouseReleaseEvent(self, e):
        if self._band is not None:
            band = self._band.normalized()
            self.selected |= {(r, c) for r in range(self.grid) for c in range(self.grid)
                              if band.contains(self._point(r, c))}
            self._band = None
            self.update()
        self._press = None

    def move(self, dx, dy):
        for r, c in self.selected:
            self.offsets[r, c] += (dx, dy)
        self.update()
        self.changed.emit()

    def keyPressEvent(self, e):
        step = 10 if e.modifiers() & Qt.ShiftModifier else 1
        d = {Qt.Key_Left: (-step, 0), Qt.Key_Right: (step, 0), Qt.Key_Up: (0, -step), Qt.Key_Down: (0, step)}.get(e.key())
        if d and self.selected:
            self.move(*d)
        else:
            super().keyPressEvent(e)


def test_image(kind: str, size: tuple[int, int]) -> np.ndarray:
    w, h = size
    img = np.zeros((h, w), np.float32)
    if kind == "Checkerboard":
        s = max(8, w // 32)
        yy, xx = np.mgrid[0:h, 0:w]
        img[((xx // s) + (yy // s)) % 2 == 0] = 1.0
    else:
        s = max(8, w // 48)
        img[:, ::s] = 1.0
        img[::s, :] = 1.0
        img[:, -1] = img[-1, :] = 1.0
    return img


class AlignStep(Step):
    def __init__(self, win):
        super().__init__(win, "4  Align & Blend", "Drag the four corners onto the screen edges. Fine-tune moves the "
                         "picture point by point and shapes the blend; the projectors show the result live.",
                         "Continue to Export")
        self.tabs = QTabWidget()
        self.body.addWidget(self.tabs, 1)
        # Canvas tab
        canvas_tab = QWidget()
        cl = QVBoxLayout(canvas_tab)
        self.canvas = CanvasView()
        self.canvas.changed.connect(self._canvas_changed)
        tools = QHBoxLayout()
        add_mask = QPushButton("Draw mask")
        add_mask.clicked.connect(self._start_mask)
        clear_mask = QPushButton("Clear masks")
        clear_mask.clicked.connect(self._clear_masks)
        tools.addWidget(add_mask)
        tools.addWidget(clear_mask)
        tools.addStretch(1)
        cl.addWidget(self.canvas, 1)
        cl.addLayout(tools)
        self.tabs.addTab(canvas_tab, "Canvas")
        # Fine-tune tab
        ft = QWidget()
        fl = QHBoxLayout(ft)
        self.grid_view = WarpGridView()
        self.grid_view.changed.connect(self._offsets_changed)
        fl.addWidget(self.grid_view, 1)
        side = QFormLayout()
        self.proj = QComboBox()
        self.proj.currentIndexChanged.connect(self._load_proj)
        self.grid_size = QComboBox()
        self.grid_size.addItems(["5", "9", "13", "17"])
        self.grid_size.setCurrentText("9")
        self.grid_size.currentTextChanged.connect(self._grid_changed)
        self.width = QSlider(Qt.Horizontal, minimum=0, maximum=400, value=0)
        self.curve = QSlider(Qt.Horizontal, minimum=50, maximum=300, value=100)
        self.feather = QSlider(Qt.Horizontal, minimum=0, maximum=50, value=0)
        for s in (self.width, self.curve, self.feather):
            s.sliderReleased.connect(self._blend_changed)
        self.test = QComboBox()
        self.test.addItems(["Grid", "Checkerboard"])
        self.test.currentTextChanged.connect(lambda _: self.preview())
        self.keep = QCheckBox("Keep fine-tune on re-capture", checked=win.project.keep_finetune)
        self.keep.toggled.connect(lambda v: setattr(win.project, "keep_finetune", v))
        side.addRow("Projector", self.proj)
        side.addRow("Grid", self.grid_size)
        side.addRow("Blend width", self.width)
        side.addRow("Blend curve", self.curve)
        side.addRow("Mask feather", self.feather)
        side.addRow("Test image", self.test)
        resets = QHBoxLayout()
        for text, fn in (("Point", self._reset_point), ("Projector", self._reset_proj), ("All", self._reset_all)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            resets.addWidget(b)
        side.addRow("Reset", resets)
        side.addRow(self.keep)
        sw = QWidget()
        sw.setLayout(side)
        sw.setFixedWidth(320)
        fl.addWidget(sw)
        self.tabs.addTab(ft, "Fine-tune")
        self._base = None  # (key, size, regions) auto result without warp offsets

    # --- data
    def on_enter(self):
        p = self.win.project
        sd = self.win.session_dir
        whites = [cv2.imread(str(sd / pid / "white.png"), cv2.IMREAD_GRAYSCALE) for pid in p.ids]
        whites = [w for w in whites if w is not None]
        if not whites:
            return
        cam = np.max(whites, axis=0)
        corners = p.corners
        if corners is None:
            from ..geometry import canvas_quad, fit_projector_map
            maps = []
            for pid, (w, h) in zip(p.ids, p.projectors):
                px, py = decode(load_captures(sd / pid, w, h), w, h, p.advanced["min_contrast"])
                maps.append(fit_projector_map(pid, px, py, (w, h), min_coverage=0))
            corners = canvas_quad(maps, None).tolist()
            p.corners = [tuple(c) for c in corners]
        to_cam = cv2.getPerspectiveTransform(np.float32([[0, 0], [1, 0], [1, 1], [0, 1]]), np.float32(corners))
        self._cam_masks = [cv2.perspectiveTransform(np.float32([m]), to_cam)[0].tolist() for m in p.masks]
        self._base = None  # captures may have changed since the last visit
        self.canvas.load(cam, corners, self._cam_masks)
        self.proj.blockSignals(True)
        self.proj.clear()
        self.proj.addItems(p.ids)
        self.proj.blockSignals(False)
        self._load_proj()
        self.preview()

    def _pid(self):
        return self.proj.currentText() or "P1"

    def _offsets(self, pid):
        ft = self.win.project.finetune
        g = int(self.grid_size.currentText())
        off = ft.offsets.get(pid)
        if off is None or off.shape[0] != g:
            off = ft.offsets[pid] = np.zeros((g, g, 2), np.float32)
            ft.grid = g
        return off

    def _load_proj(self):
        p = self.win.project
        pid = self._pid()
        i = p.ids.index(pid) if pid in p.ids else 0
        self.grid_view.load(p.projectors[i], self._offsets(pid))
        width, power = p.finetune.blend.get(pid, (None, 1.0))
        for s, v in ((self.width, int(width or 0)), (self.curve, int(power * 100))):
            s.blockSignals(True)
            s.setValue(v)
            s.blockSignals(False)

    def _grid_changed(self, _):
        self.win.project.finetune.offsets.pop(self._pid(), None)
        self._load_proj()
        self.status.info("Grid size changed; this projector's point moves were reset.")
        self.preview()

    def _canvas_changed(self):
        p = self.win.project
        p.corners = [tuple(c) for c in self.canvas.corners]
        Hc = cv2.getPerspectiveTransform(np.float32(p.corners), np.float32([[0, 0], [1, 0], [1, 1], [0, 1]]))
        p.masks = [cv2.perspectiveTransform(np.float32([m]), Hc)[0].tolist() for m in self._cam_masks]
        self._base = None
        self.preview()

    def _start_mask(self):
        self.canvas.drawing = []
        self.status.info("Click the mask corners on the camera image; double-click to finish.")

    def _clear_masks(self):
        self._cam_masks.clear()
        self.canvas.update()
        self._canvas_changed()

    def _offsets_changed(self):
        self.preview(blend_changed=False)

    def _blend_changed(self):
        p = self.win.project
        w = self.width.value()
        p.finetune.blend[self._pid()] = (float(w) if w else None, self.curve.value() / 100)
        p.finetune.mask_feather_px = float(self.feather.value())
        self._base = None
        self.preview()

    def _reset_point(self):
        for r, c in self.grid_view.selected:
            self.grid_view.offsets[r, c] = 0
        self.grid_view.update()
        self.preview(blend_changed=False)

    def _reset_proj(self):
        self.grid_view.offsets[:] = 0
        self.grid_view.update()
        self.preview(blend_changed=False)

    def _reset_all(self):
        for off in self.win.project.finetune.offsets.values():
            off[:] = 0
        self.grid_view.update()
        self.preview(blend_changed=False)

    # --- live preview on the projectors
    def preview(self, blend_changed=True):
        win, p = self.win, self.win.project
        if win.display is None or not (win.session_dir / "rig.json").exists():
            return
        try:
            from ..session import _write_rig
            _write_rig(p, win.session_dir)
            if self._base is None:
                blend_only = type(p.finetune)(grid=p.finetune.grid, blend=p.finetune.blend,
                                              mask_feather_px=p.finetune.mask_feather_px)
                self._base = solve(win.session_dir, finetune=blend_only)
            size, regions, _ = self._base
            content = test_image(self.test.currentText(), size)
            for r in regions:
                img = render_projector(content, size, p.finetune.apply(r))
                win.display.show(r.id, np.round(255 * np.clip(img, 0, 1) ** (1 / 2.2)).astype(np.uint8))
        except CalibrationError as e:
            self.status.error(str(e))

    def on_primary(self):
        self.mark_done(True)
        self.win.goto(4)


# ---------------------------------------------------------------- 5 Export
CHECKLIST = ("<b>First time in WATCHOUT:</b><ol>"
             "<li>Right-click Assets → Add Media File → choose <code>{name}</code> in the export folder.</li>"
             "<li>Drag it onto the Stage.</li>"
             "<li>Set node and channel for each display: {chan}.</li>"
             "<li>Click the heart on each display to connect.</li></ol>"
             "Later exports overwrite the same file and WATCHOUT updates by itself.")


class ExportStep(Step):
    def __init__(self, win):
        super().__init__(win, "5  Export", "Writes one MPCDI 2.0 file (warp, blend and mask for every projector) "
                         "into the WATCHOUT Asset Watcher folder.", "Export to WATCHOUT")
        self.scores = QGridLayout()
        self.body.addLayout(self.scores)
        self.checklist = QLabel()
        self.checklist.setWordWrap(True)
        self.checklist.setTextFormat(Qt.RichText)
        self.body.addWidget(self.checklist)
        self.body.addStretch(1)

    def on_enter(self):
        self.refresh()

    def refresh(self):
        p = self.win.project
        while self.scores.count():
            w = self.scores.takeAt(0).widget()
            if w:
                w.deleteLater()
        for i, pid in enumerate(p.ids):
            c = p.coverage.get(pid)
            light = TrafficLight(f"{pid}: " + (f"{c * 100:.0f}% seen" if c is not None else "not captured"))
            light.set(None if c is None else c >= 0.95)
            self.scores.addWidget(light, i // 2, i % 2)
        chan = ", ".join(f"{pid} = channel {i + 1}" for i, pid in enumerate(p.ids))
        self.checklist.setText(CHECKLIST.format(name=EXPORT_NAME, chan=chan))
        ok, why = export_allowed(p.coverage) if len(p.coverage) == len(p.ids) else (False, "Calibrate every projector first")
        self.primary.setEnabled(ok)
        self.primary.setToolTip(why)
        if ok:
            self.status.info(f"Ready. Exports to {p.export_dir or '(choose a folder in Setup)'}")
        else:
            self.status.error(why)

    def on_primary(self):
        win = self.win

        def done(path):
            self.status.info(f"Exported {path}")
            self.mark_done(True)

        win.run(lambda job: export(win.project, win.session_dir), done, self.fail)
