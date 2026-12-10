"""F2 presentation port. It consumes state and never decides or counts a board.

During stage 4A only raw live preview and historical records are wired.
Official runtime callbacks are exercised in contract tests before stage 4B.
"""
from __future__ import annotations

from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
    QLabel, QPushButton, QSizePolicy, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from src.platform.segment_display_operation_window import (
    F2_BOARD_STATUS_UI, renderizar_mascaras_resultado_f2, renderizar_overlay_rois_f2,
)
from src.ui.qt.odin_theme import verdict_style


class F2OperationPage(QWidget):
    back = Signal()
    refresh_history = Signal()
    start_validation = Signal()
    stop_validation = Signal()
    inspect = Signal()

    def __init__(self, image_card, image_converter):
        super().__init__()
        self.convert = image_converter
        self._result_snapshot_serial = 0
        self._result_snapshot_leds = ()
        self._result_snapshot_board_shape = ()
        self._failed_led_ids = frozenset()
        self._last_result_ok = None
        self._states = {}
        self._paused = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        heading = QHBoxLayout()
        title = QLabel("PRODUÇÃO F2")
        title.setObjectName("expertsHeading")
        heading.addWidget(title)
        heading.addStretch(1)
        self.project = QLabel("Projeto: —")
        self.project.setWordWrap(True)
        heading.addWidget(self.project)
        back = QPushButton("Voltar à parametrização")
        back.clicked.connect(self.back.emit)
        heading.addWidget(back)
        layout.addLayout(heading)
        self.warning = QLabel("VALIDAÇÃO DA INTERFACE · INSPEÇÃO PRODUTIVA DESABILITADA")
        self.warning.setObjectName("hint")
        self.warning.setWordWrap(True)
        layout.addWidget(self.warning)

        workspace = QGridLayout()
        workspace.setColumnStretch(0, 3)
        workspace.setColumnStretch(1, 2)
        workspace.setRowStretch(0, 3)
        workspace.setRowStretch(1, 2)
        self.live = image_card("CÂMERA AO VIVO", "Selecione uma câmera na parametrização", "camera")
        workspace.addWidget(self.live, 0, 0)
        self.result_image = image_card("FRAME DA ÚLTIMA INSPEÇÃO", "Sem inspeção oficial nesta sessão", "inspection")
        workspace.addWidget(self.result_image, 1, 0)

        panel = QFrame()
        panel.setObjectName("expertsCard")
        details = QVBoxLayout(panel)
        self.verdict = QLabel()
        self.verdict.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.verdict.setWordWrap(True)
        self.verdict.setMinimumHeight(64)
        details.addWidget(self.verdict)
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        details.addWidget(self.detail)
        self.board_status = QLabel()
        self.board_status.setWordWrap(True)
        details.addWidget(self.board_status)
        self.camera_status = QLabel()
        self.camera_status.setWordWrap(True)
        details.addWidget(self.camera_status)
        metrics = QGridLayout()
        self.metrics = []
        for column, title in enumerate(("TOTAL", "OK", "NG")):
            label = QLabel(title)
            label.setObjectName("imageHeading")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value = QLabel("—")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value.setStyleSheet("font-size: 25px; font-weight: 700;")
            metrics.addWidget(label, 0, column)
            metrics.addWidget(value, 1, column)
            self.metrics.append(value)
        details.addLayout(metrics)
        self.led_summary = QLabel()
        self.led_summary.setWordWrap(True)
        details.addWidget(self.led_summary)
        self.automatic = QCheckBox("Análise automática")
        self.tracking = QCheckBox("Rastreamento automático")
        details.addWidget(self.automatic)
        details.addWidget(self.tracking)
        self.start_button = QPushButton("Iniciar validação F2")
        self.start_button.clicked.connect(self.start_validation.emit)
        details.addWidget(self.start_button)
        self.stop_button = QPushButton("Encerrar validação")
        self.stop_button.clicked.connect(self.stop_validation.emit)
        details.addWidget(self.stop_button)
        self.inspect_button = QPushButton("Inspecionar (Enter)")
        self.inspect_button.clicked.connect(self.inspect.emit)
        self.inspect_button.setEnabled(False)
        details.addWidget(self.inspect_button)
        details.addStretch(1)
        workspace.addWidget(panel, 0, 1, 2, 1)
        layout.addLayout(workspace, 3)

        history = QFrame()
        history.setObjectName("toolbarCard")
        history_layout = QVBoxLayout(history)
        row = QHBoxLayout()
        self.history_title = QLabel("HISTÓRICO REAL · ÚLTIMAS INSPEÇÕES REGISTRADAS")
        label = self.history_title
        label.setObjectName("imageHeading")
        label.setWordWrap(True)
        row.addWidget(label, 1)
        self.reload = QPushButton("Atualizar")
        self.reload.clicked.connect(self.refresh_history.emit)
        row.addWidget(self.reload)
        history_layout.addLayout(row)
        self.history_status = QLabel()
        self.history_status.setWordWrap(True)
        history_layout.addWidget(self.history_status)
        self.history = QTableWidget(0, 5)
        self.history.setHorizontalHeaderLabels(["Projeto", "Data", "Hora", "Status", "LEDs apagados"])
        self.history.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.history.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.history.verticalHeader().hide()
        header = self.history.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.history.setMinimumHeight(75)
        self.history.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        history_layout.addWidget(self.history, 1)
        layout.addWidget(history, 1)
        self.start("", None, 0)

    def start(self, project, resolution, led_count):
        self.project.setText("Projeto: " + (project or "não selecionado") +
                             (f" · {resolution[0]} × {resolution[1]}" if resolution else ""))
        self._configured_led_count = int(led_count)
        self._result_snapshot_leds = ()
        self._result_snapshot_board_shape = ()
        self._failed_led_ids = frozenset()
        self._last_result_ok = None
        self._states = {}
        self._paused = False
        self.clear_preview()
        self.result_image.set_image(None)
        self.board_status.setText("Presença: não avaliada nesta etapa")
        self._set_counters(None, None, None)
        self.led_summary.setText(f"ROIs configuradas: {led_count}")
        self._set_status("AGUARDANDO VALIDAÇÃO", "A interface não realiza inspeções produtivas.")
        self.history.setRowCount(0)
        self.history_status.setText("Histórico ainda não carregado.")
        self.reload.setEnabled(True)
        self.set_validation_active(False)
        self.history_title.setText("HISTÓRICO REAL · ÚLTIMAS INSPEÇÕES REGISTRADAS")

    def set_validation_active(self, active):
        self.start_button.setEnabled(not active)
        self.stop_button.setEnabled(active)
        self.inspect_button.setEnabled(active)
        self.automatic.setEnabled(not active)
        self.tracking.setEnabled(not active)
        self.reload.setEnabled(not active)
        self.warning.setText("VALIDAÇÃO F2 · RESULTADOS NÃO LIBERADOS PARA PRODUÇÃO" if active else
                             "VALIDAÇÃO DA INTERFACE · INSPEÇÃO PRODUTIVA DESABILITADA")
        if active:
            self.history_title.setText("HISTÓRICO DE VALIDAÇÃO · SEPARADO DA PRODUÇÃO")
            self.history.setRowCount(0)
            self.history_status.setText("Aguardando registros da validação.")

    def leave(self):
        self.live.set_image(None)
        self.result_image.set_image(None)

    def _set_status(self, title, detail, verdict="NA"):
        self.verdict.setText(title)
        self.verdict.setStyleSheet(verdict_style(verdict))
        self.detail.setText(detail)

    def _set_counters(self, total, ok_count, ng_count):
        for label, count in zip(self.metrics, (total, ok_count, ng_count)):
            label.setText("—" if count is None else str(count))

    def set_preview_status(self, message, color=None):
        if self.camera_status.text() != message:
            self.camera_status.setText(message)
        if color:
            self.camera_status.setStyleSheet("color: " + color)
        else:
            self.camera_status.setStyleSheet("")

    def clear_preview(self, message="Aguardando câmera"):
        self.live.set_image(None)
        self.set_preview_status(message)

    def set_preview_paused(self, paused):
        self._paused = bool(paused)

    def update_preview(self, frame, leds=()):
        if self._paused or frame is None or not getattr(frame, "size", 0):
            return False
        # Somente estados e geometria entregues pelo runtime; nunca inferir pose.
        rendered = renderizar_overlay_rois_f2(frame, leds, self._states) if leds else frame
        self.live.set_image(self.convert(rendered))
        return True

    def update_live_snapshot(self, snapshot):
        if snapshot.estado != "conectada":
            self.clear_preview("Câmera: " + str(snapshot.mensagem))
            return
        if snapshot.frame is not None:
            self.update_preview(snapshot.frame)
        size = snapshot.resolucao
        resolution = f"{size[0]} × {size[1]}" if size else "—"
        fps = f"{snapshot.fps_real:.1f}" if snapshot.fps_real is not None else "—"
        self.set_preview_status(f"Câmera ao vivo · {resolution} · {fps} FPS")

    def set_live_roi_states(self, states=None, **_kwargs):
        self._states = dict(states or {}) if _kwargs.get("enabled", True) else {}

    def set_board_presence_status(self, status, *, enabled=True):
        text, color = F2_BOARD_STATUS_UI.get(status, F2_BOARD_STATUS_UI["unknown"])
        self.board_status.setText(text if enabled else "Presença: modo manual")
        self.board_status.setStyleSheet("color: " + color if enabled else "")

    def show_preparing(self, detail="Preparando câmera e parâmetros"):
        self._set_status("PREPARANDO", detail)

    def show_waiting(self, led_count, total, ok_count, ng_count):
        self._configured_led_count = int(led_count)
        self._set_counters(total, ok_count, ng_count)
        self._set_status("AGUARDANDO", f"{led_count} LEDs preparados")
        self.led_summary.setText(f"ROIs configuradas: {led_count}")

    def show_positioning(self, delay_seconds, total, ok_count, ng_count):
        self._set_counters(total, ok_count, ng_count)
        self._set_status("POSICIONANDO", f"Estabilizando por {delay_seconds:.1f} s")

    def show_waiting_removal(self, total, ok_count, ng_count):
        self._set_counters(total, ok_count, ng_count)
        self._set_status("RETIRE A PLACA", "A próxima inspeção depende do rearme físico.")

    def show_processing(self, total, ok_count, ng_count):
        self._set_counters(total, ok_count, ng_count)
        self._set_status("PROCESSANDO", "Inspeção em andamento")

    def show_error(self, message, total=0, ok_count=0, ng_count=0):
        self._set_counters(total, ok_count, ng_count)
        self._set_status("ERRO", str(message))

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
        self.result_image.set_image(self.convert(frame))
        self._result_snapshot_serial += 1
        return True

    def show_result(self, is_ok, elapsed_seconds, failed_led_ids, total, ok_count, ng_count):
        # O resultado e os contadores já foram decididos pelo runtime oficial.
        self._last_result_ok = bool(is_ok)
        self._failed_led_ids = frozenset(failed_led_ids)
        self._set_counters(total, ok_count, ng_count)
        verdict = "OK" if is_ok else "NG"
        detail = "Todos os LEDs acesos" if is_ok else "LEDs apagados: " + ", ".join(failed_led_ids)
        self._set_status(verdict, f"{detail}\nTempo: {elapsed_seconds:.3f} s", verdict)
        self.led_summary.setText(f"ROIs configuradas: {self._configured_led_count} · Falhas: {len(failed_led_ids)}")

    def history_loading(self):
        self.reload.setEnabled(False)
        self.history_status.setText("Carregando histórico…")

    def set_history(self, records):
        self.history.setRowCount(len(records))
        for row, entry in enumerate(reversed(records)):
            values = (entry.get("configuracao", ""), entry.get("data", ""), entry.get("hora", ""),
                      entry.get("status", ""), ", ".join(entry.get("leds_apagados", ())) or "—")
            for column, value in enumerate(values):
                self.history.setItem(row, column, QTableWidgetItem(str(value)))
        self.reload.setEnabled(not self.stop_button.isEnabled())
        self.history_status.setText(f"{len(records)} registros existentes · não são contadores desta sessão.")

    def history_error(self, message):
        self.reload.setEnabled(not self.stop_button.isEnabled())
        self.history_status.setText("Falha ao consultar histórico: " + str(message))
