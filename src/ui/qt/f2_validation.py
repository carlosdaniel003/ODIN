"""Execução F2 serializada no pool Qt e port de apresentação sem widgets."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Signal

from config import DATA_DIR
from src.infra.production_log_repository import ProductionLogRepository
from src.platform.f2_runtime_host import F2RuntimeHost
from src.platform.segment_display_operation_window import (
    renderizar_overlay_rois_f2, renderizar_mascaras_resultado_f2,
)


VALIDATION_DIR = DATA_DIR / "logs" / "qt_f2_validation"


class PresentationBatch:
    """Porto do runtime: acumula apenas eventos de uma iteração, sem acessar Qt."""
    def __init__(self):
        self.events = []
        self._result_snapshot_serial = 0
        self._failed_led_ids = frozenset()
        self._last_result_ok = None
        self._board_presence_status = "unknown"
        self._states = {}
        self._result_leds = ()
        self._result_shape = ()

    def drain(self):
        events, self.events = self.events, []
        return events

    def _emit(self, name, *args, **kwargs):
        self.events.append((name, args, kwargs))

    def set_live_roi_states(self, states, enabled=True):
        self._states = dict(states or {}) if enabled else {}
        self._emit("set_live_roi_states", self._states, enabled=enabled)

    def set_board_presence_status(self, status, enabled=True):
        if enabled:
            self._board_presence_status = status
        self._emit("set_board_presence_status", status, enabled=enabled)

    def set_preview_status(self, message, color=None):
        self._emit("set_preview_status", message, color)

    def set_preview_paused(self, paused):
        self._emit("set_preview_paused", paused)

    def update_preview(self, frame, leds=()):
        if frame is None or not getattr(frame, "size", 0):
            return False
        rendered = renderizar_overlay_rois_f2(frame, leds, self._states) if leds else frame
        self._emit("update_preview", rendered, ())
        return True

    def show_waiting(self, *args, **kwargs):
        self._emit("show_waiting", *args, **kwargs)

    def show_processing(self, *args, **kwargs):
        self._emit("show_processing", *args, **kwargs)

    def show_error(self, *args, **kwargs):
        self._emit("show_error", *args, **kwargs)

    def show_result(self, *args, **kwargs):
        self._last_result_ok = bool(kwargs["is_ok"])
        self._failed_led_ids = frozenset(kwargs["failed_led_ids"])
        self._emit("show_result", *args, **kwargs)

    def set_result_preview_frame(self, frame, *, is_ok, failed_led_ids=(), leds=None, board_shape=None):
        if frame is None or not getattr(frame, "size", 0):
            return False
        if leds is not None:
            self._result_leds = tuple(leds)
        if board_shape is not None:
            self._result_shape = tuple(board_shape)
        rendered = renderizar_mascaras_resultado_f2(
            frame, self._result_leds, failed_led_ids, board_shape=self._result_shape)
        self._emit("set_rendered_result_frame", rendered)
        self._result_snapshot_serial += 1
        return True

    def set_history(self, records):
        self._emit("set_history", records)

    def set_inspection_debug(self, result, **context):
        self._emit("set_inspection_debug", result, **context)

    def history_error(self, message):
        self._emit("history_error", message)


class ValidationSession:
    def __init__(self, repository, project, inputs, automatic, tracking, directory=VALIDATION_DIR,
                 *, result_repository=None):
        self.repository = repository
        self.project = project
        self.inputs = inputs
        self.automatic = automatic
        self.tracking = tracking
        self.directory = Path(directory)
        self.result_repository = result_repository
        self.port = PresentationBatch()
        self.host = None

    def step(self, frame, frame_id, manual, *, recovering=False):
        if self.host is None:
            log = ProductionLogRepository(self.directory / "log_producao.txt")
            self.host = F2RuntimeHost(
                self.repository, self.port, self.project, self.inputs, log,
                self.directory / "f2_inspection_optical_trace.jsonl",
                automatic=self.automatic, tracking=self.tracking,
                result_repository=self.result_repository,
            )
        if recovering:
            self.host.recover_capture()
        self.host.step(frame, frame_id, manual=manual)
        if self.automatic:
            # Publish the existing removal latch; do not infer physical state
            # from the displayed verdict or timer.
            self.port._emit("set_cycle_hold", bool(self.host._f2_auto_cycle.waiting_removal))
        return self.port.drain(), self.host.operacao_ativa


class _Signals(QObject):
    completed = Signal(object)
    failed = Signal(str)


class F2FrameJob(QRunnable):
    def __init__(self, session, frame, frame_id, manual, *, recovering=False):
        super().__init__()
        self.session = session
        self.frame = frame
        self.frame_id = frame_id
        self.manual = manual
        self.recovering = recovering
        self.signals = _Signals()

    def run(self):
        try:
            result = self.session.step(self.frame, self.frame_id, self.manual, recovering=self.recovering)
        except Exception as exc:
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")
            return
        self.signals.completed.emit(result)
