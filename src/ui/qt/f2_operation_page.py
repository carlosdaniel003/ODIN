"""F2 operator presentation; the runtime is the sole judgment and counter authority."""
from __future__ import annotations

from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from src.platform.segment_display_operation_window import (
    F2_BOARD_STATUS_UI, renderizar_mascaras_resultado_f2, renderizar_overlay_rois_f2,
)
from src.ui.qt.odin_theme import f2_result_panel_style


class F2OperationPage(QWidget):
    back = Signal()

    def __init__(self, image_card, image_converter):
        super().__init__()
        self.convert = image_converter
        self._result_snapshot_serial = 0
        self._result_snapshot_leds = ()
        self._result_snapshot_board_shape = ()
        self._failed_led_ids = frozenset()
        self._last_result_ok = None
        self._previous_result_ok = None
        self._states = {}
        self._paused = False
        self._cycle_hold = False
        self._automatic = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        heading = QHBoxLayout()
        title = QLabel("PRODUÇÃO F2")
        title.setObjectName("expertsHeading")
        heading.addWidget(title, 1)
        self.clock_label = QLabel()
        self.clock_label.setObjectName("expertsNetwork")
        heading.addWidget(self.clock_label)
        self.shift_label = QLabel()
        self.shift_label.setObjectName("expertsHeading")
        heading.addWidget(self.shift_label)
        self._shift_totals = None
        self.back_button = QPushButton("Voltar à parametrização")
        self.back_button.clicked.connect(self.back.emit)
        heading.addWidget(self.back_button)
        layout.addLayout(heading)

        workspace = QHBoxLayout()
        self.result_panel = QFrame()
        self.result_panel.setObjectName("f2ResultPanel")
        details = QVBoxLayout(self.result_panel)
        details.setContentsMargins(16, 14, 16, 16)
        details.setSpacing(9)
        self._panel_verdict = None
        self._verdict_font_size = None
        self.verdict = QLabel()
        self.verdict.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.verdict.setWordWrap(True)
        self.verdict.setMinimumHeight(96)
        self.verdict.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        details.addWidget(self.verdict, 3)
        self.previous_result = QLabel()
        self.previous_result.setObjectName("f2PreviousResult")
        self.previous_result.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.previous_result.setWordWrap(True)
        details.addWidget(self.previous_result)
        self.previous_result.hide()
        self.board_status = QLabel()
        self.board_status.setObjectName("f2BoardStatus")
        self.board_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.board_status.setWordWrap(True)
        details.addWidget(self.board_status)
        self.detail = QLabel()
        self.detail.setObjectName("f2ResultDetail")
        self.detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail.setWordWrap(True)
        details.addWidget(self.detail)
        self.elapsed = QLabel("Tempo de análise: —")
        self.elapsed.setObjectName("f2Elapsed")
        self.elapsed.setAlignment(Qt.AlignmentFlag.AlignCenter)
        details.addWidget(self.elapsed)
        self.result_image = image_card("EVIDÊNCIA NG", "Aguardando inspeção", "inspection")
        details.addWidget(self.result_image, 3)
        self.result_image.hide()
        metrics = QGridLayout()
        self.metrics = []
        for column, title in enumerate(("ANALISADAS", "APROVADAS", "REPROVADAS")):
            label = QLabel(title)
            label.setObjectName("f2MetricTitle")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value = QLabel("0")
            value.setObjectName("f2MetricValue")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            metrics.addWidget(label, 0, column)
            metrics.addWidget(value, 1, column)
            self.metrics.append(value)
        details.addLayout(metrics)
        workspace.addWidget(self.result_panel, 1)
        self.live = image_card("CÂMERA AO VIVO", "Aguardando câmera", "camera")
        workspace.addWidget(self.live, 1)
        layout.addLayout(workspace, 1)
        self.start("", None, 0)

    def start(self, project, resolution, led_count, *, automatic=False):
        self._automatic = bool(automatic)
        self._states = {}
        self._paused = False
        self._cycle_hold = False
        self._previous_result_ok = None
        self._clear_result()
        self.clear_preview()
        self.board_status.setText("AGUARDANDO PLACA")
        self._set_counters(0, 0, 0)
        self._set_status("NO AGUARDO", "Aguardando câmera e parâmetros.")

    def set_validation_active(self, active):
        self.back_button.setEnabled(True)

    def leave(self):
        self.live.set_image(None)
        self._clear_result()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._fit_verdict_text()

    def _fit_verdict_text(self):
        # The result label fills the available space when there is no NG photo.
        # Limit typography by width, independent of camera resolution.
        size = max(26, min(88, int(self.result_panel.width() * 0.12)))
        if size != self._verdict_font_size:
            self._verdict_font_size = size
            self.verdict.setStyleSheet(
                f"background: transparent; border: none; color: #FFFFFF; "
                f"font-size: {size}px; font-weight: 700;"
            )

    def _set_status(self, title, detail, verdict="NA"):
        self.verdict.setText(title)
        # The previous verdict is presentation history, not the active
        # physical-cycle latch or permission to inspect the next board.
        historical = verdict == "NA" and self._previous_result_ok is not None
        surface = verdict
        if historical:
            surface = "PREVIOUS_OK" if self._previous_result_ok else "PREVIOUS_NG"
            self.previous_result.setText(
                "RESULTADO ANTERIOR: APROVADO" if self._previous_result_ok
                else "RESULTADO ANTERIOR: REPROVADO")
        else:
            self.previous_result.clear()
        self.previous_result.setVisible(historical)
        if self._panel_verdict != surface:
            self.result_panel.setStyleSheet(f2_result_panel_style(surface))
            self._panel_verdict = surface
        self._fit_verdict_text()
        self.detail.setText(detail)

    def set_shift_totals(self, shift_number, totals):
        self._shift_totals = tuple(totals)
        self.shift_label.setText(f"{shift_number}º TURNO")
        self._set_counters(*totals)

    def _set_counters(self, total, ok_count, ng_count):
        # The runtime still publishes session totals. The Qt operator display
        # uses the shift projection when supplied by the window.
        values = self._shift_totals if self._shift_totals is not None else (total, ok_count, ng_count)
        for label, count in zip(self.metrics, values):
            text = str(count if count is not None else 0)
            if label.text() != text:
                label.setText(text)

    def _clear_result(self):
        self._last_result_ok = None
        self._failed_led_ids = frozenset()
        self._result_snapshot_leds = ()
        self._result_snapshot_board_shape = ()
        self.result_image.set_image(None)
        self.result_image.hide()
        self.elapsed.setText("Tempo de análise: —")

    def set_preview_status(self, message, color=None):
        # No FPS/resolution/technical telemetry in the operator workspace.
        # Exceptional camera/runtime messages remain visible.
        if color:
            self.detail.setText(str(message))

    def clear_preview(self, message="Aguardando câmera"):
        self.live.set_image(None)
        self.detail.setText(message)

    def set_preview_paused(self, paused):
        self._paused = bool(paused)

    def set_cycle_hold(self, held):
        # The worker publishes the existing physical cycle latch, not a new
        # visual inference. Keep the verdict until confirmed removal.
        self._cycle_hold = bool(held)
        if self._automatic and not held and self._last_result_ok is not None:
            self._clear_result()
            self._paused = False
            self._set_status("NO AGUARDO", "Aguardando próxima placa.")

    def update_preview(self, frame, leds=()):
        if self._paused or self._cycle_hold or frame is None or not getattr(frame, "size", 0):
            return False
        rendered = renderizar_overlay_rois_f2(frame, leds, self._states) if leds else frame
        self.live.set_image(self.convert(rendered))
        return True

    def update_live_snapshot(self, snapshot):
        if snapshot.estado != "conectada":
            self.clear_preview("Câmera: " + str(snapshot.mensagem))
            return
        if snapshot.frame is not None:
            self.update_preview(snapshot.frame)

    def set_live_roi_states(self, states=None, **kwargs):
        self._states = dict(states or {}) if kwargs.get("enabled", True) else {}

    def set_board_presence_status(self, status, *, enabled=True):
        text, _ = F2_BOARD_STATUS_UI.get(status, F2_BOARD_STATUS_UI["unknown"])
        text = {"board_on": "PLACA LIGADA NO SUPORTE",
                "board_off": "PLACA NO SUPORTE",
                "empty_support": "PLACA FORA DO SUPORTE",
                "analyzed_ok": "PLACA ANALISADA · RETIRE A PLACA",
                "analyzed_ng": "PLACA ANALISADA · RETIRE A PLACA"}.get(status, text)
        self.board_status.setText(text if enabled else "MODO MANUAL")

    def show_camera_interruption(self, message):
        # Previous pixels/result are historical, not a current inspection.
        self._set_status("NO AGUARDO", message)
        self.board_status.setText("INSPEÇÃO TEMPORARIAMENTE INDISPONÍVEL")

    def resume_camera(self):
        if self._cycle_hold and self._last_result_ok is not None:
            is_ok = self._last_result_ok
            self._set_status("APROVADO" if is_ok else "REPROVADO",
                             "Último resultado · retire a placa para prosseguir.",
                             "OK" if is_ok else "NG")
        else:
            self.show_preparing("Câmera recuperada · aguardando análise.")
        self.board_status.setText("RASTREAMENTO / PRESENÇA EM ATUALIZAÇÃO")

    def show_preparing(self, detail="Preparando câmera e parâmetros"):
        self._set_status("NO AGUARDO", detail)

    def show_waiting(self, led_count, total, ok_count, ng_count):
        self._set_counters(total, ok_count, ng_count)
        if self._automatic and self._last_result_ok is not None:
            return  # physical cycle, not the legacy display timer, clears verdict
        self._clear_result()
        self._set_status("NO AGUARDO", "Aguardando placa.")

    def show_positioning(self, delay_seconds, total, ok_count, ng_count):
        self._set_counters(total, ok_count, ng_count)
        self._set_status("NO AGUARDO", f"Posicionando · {delay_seconds:.1f} s")

    def show_waiting_removal(self, total, ok_count, ng_count):
        self._set_counters(total, ok_count, ng_count)
        self.board_status.setText("RETIRE A PLACA")

    def show_processing(self, total, ok_count, ng_count):
        self._set_counters(total, ok_count, ng_count)
        self._clear_result()
        self._set_status("NO AGUARDO", "Analisando placa…")

    def show_error(self, message, total=0, ok_count=0, ng_count=0):
        self._set_counters(total, ok_count, ng_count)
        self._set_status("NO AGUARDO", str(message))
        self.board_status.setText("INSPEÇÃO INDISPONÍVEL")

    def set_result_preview_frame(self, frame, *, is_ok, failed_led_ids=(), leds=None, board_shape=None):
        if frame is None or not getattr(frame, "size", 0):
            self.result_image.set_image(None)
            return False
        if leds is not None:
            self._result_snapshot_leds = tuple(leds)
        if board_shape is not None:
            self._result_snapshot_board_shape = tuple(board_shape)
        rendered = renderizar_mascaras_resultado_f2(
            frame, self._result_snapshot_leds, failed_led_ids,
            board_shape=self._result_snapshot_board_shape)
        return self.set_rendered_result_frame(rendered)

    def set_rendered_result_frame(self, frame):
        image = self.convert(frame)
        self.live.set_image(image)
        self.result_image.set_image(image)
        self._result_snapshot_serial += 1
        return True

    def show_result(self, is_ok, elapsed_seconds, failed_led_ids, total, ok_count, ng_count):
        self._last_result_ok = bool(is_ok)
        self._previous_result_ok = self._last_result_ok
        self._failed_led_ids = frozenset(failed_led_ids)
        self._set_counters(total, ok_count, ng_count)
        self.result_image.setVisible(not is_ok)
        detail = "Todos os LEDs aprovados" if is_ok else "LEDs reprovados: " + ", ".join(failed_led_ids)
        self._set_status("APROVADO" if is_ok else "REPROVADO", detail, "OK" if is_ok else "NG")
        self.elapsed.setText(f"Tempo de análise: {elapsed_seconds:.3f} s")

    def history_error(self, message):
        self.detail.setText("Falha ao registrar inspeção: " + str(message))
