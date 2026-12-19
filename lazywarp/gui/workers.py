"""Run slow work off the UI thread (or inline in tests)."""
from __future__ import annotations

from PySide6.QtCore import QObject, QThread, Signal

from ..errors import CalibrationError


class Job(QObject):
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int, int)


class _Thread(QThread):
    def __init__(self, fn, job):
        super().__init__()
        self.fn, self.job = fn, job

    def run(self):
        try:
            self.job.done.emit(self.fn(self.job))
        except CalibrationError as e:
            self.job.failed.emit(str(e))
        except Exception as e:  # surface anything else to the status line, never crash the UI
            self.job.failed.emit(f"Unexpected error: {e}")


def run(fn, on_done, on_failed, on_progress=None, sync: bool = False, keep: list | None = None) -> Job:
    """fn(job) -> result. In sync mode (tests) runs inline."""
    job = Job()
    job.done.connect(on_done)
    job.failed.connect(on_failed)
    if on_progress:
        job.progress.connect(on_progress)
    if sync:
        try:
            on_done(fn(job))
        except CalibrationError as e:
            on_failed(str(e))
        return job
    t = _Thread(fn, job)
    if keep is not None:
        keep.append(t)
        t.finished.connect(lambda: keep.remove(t) if t in keep else None)
    t.start()
    return job
