"""Small shared widgets: primary button, traffic light, Advanced drawer, status line, image view."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout, QWidget

ACCENT = "#4f8cff"
OK, BAD, OFF = "#3ecf8e", "#ff5c5c", "#5a5f6b"


def primary_button(text: str) -> QPushButton:
    b = QPushButton(text)
    b.setProperty("primary", True)
    b.setMinimumHeight(36)
    return b


class TrafficLight(QWidget):
    def __init__(self, text: str):
        super().__init__()
        self.dot, self.label = QLabel("●"), QLabel(text)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.dot)
        lay.addWidget(self.label, 1)
        self.set(None)

    def set(self, ok: bool | None, text: str | None = None) -> None:
        self.state = ok
        self.dot.setStyleSheet(f"color: {OFF if ok is None else OK if ok else BAD}; font-size: 16px;")
        if text is not None:
            self.label.setText(text)


class AdvancedDrawer(QWidget):
    """Collapsed by default; expert settings live here so the main panel stays simple."""

    def __init__(self, content: QWidget):
        super().__init__()
        self.toggle = QToolButton(text="Advanced", checkable=True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.toggle.setArrowType(Qt.RightArrow)
        self.content = content
        content.setVisible(False)
        self.toggle.toggled.connect(self._flip)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.toggle)
        lay.addWidget(content)

    def _flip(self, on: bool) -> None:
        self.toggle.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
        self.content.setVisible(on)


class StatusLine(QLabel):
    def __init__(self):
        super().__init__("")
        self.setWordWrap(True)

    def error(self, text: str) -> None:
        self.setStyleSheet(f"color: {BAD};")
        self.setText(text)

    def info(self, text: str) -> None:
        self.setStyleSheet("color: #b8bcc6;")
        self.setText(text)


def to_pixmap(img: np.ndarray) -> QPixmap:
    img = np.ascontiguousarray(img)
    if img.ndim == 2:
        q = QImage(img.data, img.shape[1], img.shape[0], img.strides[0], QImage.Format_Grayscale8)
    else:
        q = QImage(img.data, img.shape[1], img.shape[0], img.strides[0], QImage.Format_BGR888)
    return QPixmap.fromImage(q.copy())


class ImageView(QLabel):
    """Scales its image to fit, keeping aspect."""

    def __init__(self, placeholder: str = ""):
        super().__init__(placeholder)
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(320, 180)
        self.setStyleSheet("background: #111318; border-radius: 6px; color: #6b7080;")
        self._pix: QPixmap | None = None

    def set_image(self, img: np.ndarray | QPixmap) -> None:
        self._pix = img if isinstance(img, QPixmap) else to_pixmap(img)
        self._fit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def _fit(self):
        if self._pix is not None:
            self.setPixmap(self._pix.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
