"""Interface Qt LED: imagens offline e câmera ao vivo, sem julgamento produtivo."""
from __future__ import annotations

from pathlib import Path
from datetime import datetime
import time

import numpy as np
from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QImage, QKeySequence, QPixmap, QShortcut, QTransform
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QMainWindow, QPlainTextEdit, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from src.core.visual_renderer import criar_pacote_renderizacoes_visuais
from src.core.f2_shift_counter import F2ShiftCounter
from src.core.roi_geometry import roi_dentro_imagem
from src.platform.camera_screenshot import (
    criar_caminho_screenshot_camera, preparar_frame_screenshot_camera, salvar_frame_screenshot_camera,
)
from src.platform.segment_display_runtime import TEMPO_RETORNO_CAMERA_MS
from src.app import INTERVALO_RENDERIZACOES_CAMERA_MS
from src.ui.main_window_parts.image.rotacao_visual_principal import proxima_rotacao_visual
from src.ui.qt.dashboard_widgets import ClickableImage, ImageViewer, paint_guides, dashboard_verdict_style
from src.infra.image_io import carregar_imagem_opencv
from src.infra.production_log_repository import ProductionLogRepository
from src.infra.result_repository import ResultRepository
from src.ui.qt.camera_controller import CameraController
from src.ui.qt.engineering import EngineeringSession, analyze_snapshot
from src.ui.qt.engineering_pages import ProjectPage, RoiPage
from src.ui.qt.settings_page import SettingsPage
from src.ui.qt.f2_calibration_page import F2CalibrationPage
from src.ui.qt.f2_operation_page import F2OperationPage
from src.ui.qt.f2_validation import F2FrameJob, ValidationSession, VALIDATION_DIR
from src.platform.f2_automatic_analysis import carregar_analise_automatica_f2
from src.platform.f2_object_tracking import carregar_rastreamento_automatico_f2
from src.ui.qt.odin_chrome import BrandTitle, HeaderTrace
from src.ui.qt.odin_theme import BRAND_NAME, BRAND_SUBTITLE, WINDOW_TITLE, STYLES, odin_icon
from src.ui.qt.odin_identity import application_icon


def toolbar_columns(width: int) -> int:
    return 8 if width >= 1200 else 4


def qimage_from_bgr(frame: np.ndarray) -> QImage:
    frame = np.ascontiguousarray(frame)
    height, width = frame.shape[:2]
    # O QImage possui seus pixels; não depende do lifetime do ndarray.
    return QImage(frame.data, width, height, frame.strides[0],
                  QImage.Format.Format_BGR888).copy()


class ImageCard(QFrame):
    def __init__(self, title: str, placeholder: str, icon: str = "image"):
        super().__init__()
        self.setObjectName("imageCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 7, 8, 8)
        layout.setSpacing(5)
        header = QHBoxLayout()
        mark = QLabel()
        mark.setPixmap(odin_icon(icon, 17).pixmap(17, 17))
        heading = QLabel(title)
        heading.setObjectName("imageHeading")
        header.addWidget(mark)
        header.addWidget(heading, 1)
        layout.addLayout(header)
        self.header_layout = header
        self._title = title
        self.copy_button = QPushButton(odin_icon("copy"), "")
        self.copy_button.setToolTip("Copiar imagem")
        self.copy_button.clicked.connect(self.copy_image)
        self.copy_button.setEnabled(False)
        header.addWidget(self.copy_button)
        self.expand_button = QPushButton(odin_icon("expand"), "")
        self.expand_button.setToolTip("Abrir imagem em tela cheia")
        self.expand_button.clicked.connect(self.open_viewer)
        self.expand_button.setEnabled(False)
        header.addWidget(self.expand_button)
        self.rotation = 0
        self.guides = ()
        self._placeholder = placeholder
        self._source = QPixmap()
        self.image = ClickableImage(placeholder)
        self.image.clicked.connect(self.open_viewer)
        self.image.setObjectName("image")
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setWordWrap(True)
        self.image.setMinimumSize(48, 48)
        self.image.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        layout.addWidget(self.image, 1)

    def set_image(self, image: QImage | None, *, guides=()) -> None:
        self._source = QPixmap.fromImage(image) if image is not None else QPixmap()
        self.guides = tuple(guides)
        available = not self._source.isNull()
        self.copy_button.setEnabled(available)
        self.expand_button.setEnabled(available)
        self.image.setCursor(Qt.CursorShape.PointingHandCursor if available else Qt.CursorShape.ArrowCursor)
        self._refresh()

    def full_pixmap(self):
        if self._source.isNull():
            return QPixmap()
        shown = self._source.copy()
        if self.rotation:
            shown = shown.transformed(QTransform().rotate(self.rotation))
        if self.guides:
            paint_guides(shown, self.guides, self._source.width(),
                         self._source.height(), self.rotation)
        return shown

    def copy_image(self):
        pixmap = self.full_pixmap()
        if not pixmap.isNull():
            QApplication.clipboard().setPixmap(pixmap)

    def open_viewer(self):
        pixmap = self.full_pixmap()
        if pixmap.isNull():
            return
        viewer = ImageViewer(self._title, pixmap, self.window())
        viewer.showFullScreen()
        viewer.exec()
        viewer.deleteLater()

    def set_rotation(self, rotation):
        self.rotation = rotation
        self._refresh()

    def _refresh(self) -> None:
        if self._source.isNull():
            self.image.clear()
            self.image.setText(self._placeholder)
        else:
            size = self.image.contentsRect().size()
            if self.rotation in (90, 270):
                size.transpose()
            shown = self._source.scaled(size, Qt.AspectRatioMode.KeepAspectRatio,
                                        Qt.TransformationMode.SmoothTransformation)
            if self.rotation:
                shown = shown.transformed(QTransform().rotate(self.rotation),
                                          Qt.TransformationMode.SmoothTransformation)
            if self.guides:
                paint_guides(shown, self.guides, self._source.width(),
                             self._source.height(), self.rotation)
            self.image.setPixmap(shown)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._refresh()


class _ImageSignals(QObject):
    loaded = Signal(object)
    failed = Signal(str)


class _LoadImage(QRunnable):
    def __init__(self, path: str):
        super().__init__()
        self.path = path
        self.signals = _ImageSignals()

    def run(self):
        try:
            frame = carregar_imagem_opencv(self.path)
            if frame is None or not frame.size:
                raise ValueError("Não foi possível abrir a imagem.")
            height, width = frame.shape[:2]
            # Reutiliza renderizadores ópticos existentes. Não classifica LEDs.
            result = (
                self.path, width, height, frame,
                {key: qimage_from_bgr(value) for key, value in
                 criar_pacote_renderizacoes_visuais(frame).items()
                 if key != "overlay" and value is not None},
            )
        except Exception as exc:
            self.signals.failed.emit(str(exc))
            return
        self.signals.loaded.emit(result)


class _TechnicalViews(QRunnable):
    def __init__(self, frame, rois, epoch):
        super().__init__()
        self.frame, self.rois, self.epoch = frame, tuple(rois), epoch
        self.signals = _ImageSignals()

    def run(self):
        try:
            images = {key: qimage_from_bgr(value) for key, value in
                      criar_pacote_renderizacoes_visuais(self.frame, self.rois).items()
                      if key != "overlay" and value is not None}
            self.signals.loaded.emit((self.epoch, images))
        except Exception as exc:
            self.signals.failed.emit(str(exc))


class _Screenshot(QRunnable):
    def __init__(self, frame, rotation):
        super().__init__()
        self.frame, self.rotation = frame, rotation
        self.signals = _ImageSignals()

    def run(self):
        try:
            path = criar_caminho_screenshot_camera()
            image = preparar_frame_screenshot_camera(self.frame, self.rotation)
            if image is None or not salvar_frame_screenshot_camera(image, path):
                raise OSError("Não foi possível salvar o screenshot.")
            self.signals.loaded.emit(str(path))
        except Exception as exc:
            self.signals.failed.emit(str(exc))


class _AnalyzeImage(QRunnable):
    def __init__(self, frame, inputs, *, result_repository=None, project=""):
        super().__init__()
        self.frame = frame
        self.inputs = inputs
        self.result_repository = result_repository
        self.project = project
        self.ng_warning = None
        self.signals = _ImageSignals()

    def run(self):
        try:
            result, images = analyze_snapshot(self.frame, self.inputs)
            if not result.ok and self.result_repository is not None:
                try:
                    self.result_repository.salvar_foto_ng_assincrona(
                        self.frame, result.results, True, origem="engenharia_qt", projeto=self.project)
                except Exception as exc:
                    self.ng_warning = f"Falha ao enfileirar foto NG: {exc}"
            payload = (result, {key: qimage_from_bgr(value) for key, value in images.items()
                                if value is not None})
        except Exception as exc:
            self.signals.failed.emit(str(exc))
            return
        self.signals.loaded.emit(payload)


class MainWindow(QMainWindow):
    startup_frame_ready = Signal(str)
    startup_f2_prepared = Signal(bool)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(WINDOW_TITLE)
        self.setWindowIcon(application_icon())
        self.setStyleSheet(STYLES)
        self.setMinimumSize(900, 580)
        self.resize(1440, 850)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._job = None
        self._f2_session = None
        self._f2_manual_pending = False
        self._f2_stop_requested = False
        self._f2_last_frame_id = None
        self._f2_recovery_pending = False
        self._f2_last_capture_at = None
        self._f2_leave_requested = False
        self._startup_f2_pending = False
        self._startup_f2_preparing = False
        self._toolbar_columns = 0
        self.camera = CameraController(self._pool, self)
        self._camera_cards = {}
        self._closing = False
        self._live_started = False
        self._frame = None
        self._offline_views = None
        self._aux_job = None
        self._aux_epoch = 0
        self._aux_last = 0.0
        self._aux_refresh_pending = False
        self._selection_visible = False
        self._visual_rotation = 0
        self._resume_deadline = None
        self._source_details = "Imagem: —\nResolução: —"
        self._frozen = False
        self.engineering = EngineeringSession()
        self._ng_repository = None
        self._production_records = []
        self._shift_counter = F2ShiftCounter()

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(8, 5, 8, 8)
        layout.setSpacing(7)
        layout.addWidget(self._header())
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        self.dashboard = QWidget()
        self.pages.addWidget(self.dashboard)
        layout = QVBoxLayout(self.dashboard)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        layout.addWidget(self._toolbar())

        self.status = QLabel("MODO OFFLINE · nenhuma câmera iniciada")
        self.status.setObjectName("hint")
        layout.addWidget(self.status)

        workspace = QGridLayout()
        workspace.setSpacing(7)
        workspace.setColumnStretch(0, 5)
        workspace.setColumnStretch(1, 1)
        workspace.setRowStretch(0, 5)
        workspace.setRowStretch(1, 2)
        layout.addLayout(workspace, 1)

        self.main_image = ImageCard("INSPEÇÃO · IMAGEM ATUAL", "Abra uma imagem real", "camera")
        self.screenshot_button = QPushButton("Screenshot")
        self.screenshot_button.clicked.connect(self.capture_screenshot)
        self.screenshot_button.setEnabled(False)
        self.main_image.header_layout.addWidget(self.screenshot_button)
        self.rotation_button = QPushButton("0°")
        self.rotation_button.clicked.connect(self.rotate_visual)
        self.main_image.header_layout.addWidget(self.rotation_button)
        workspace.addWidget(self.main_image, 0, 0)
        self.channel = ImageCard("CANAL V", "Sem imagem", "layers")
        self.heatmap = ImageCard("MAPA DE INTENSIDADE", "Sem imagem", "neural")
        self.mask = ImageCard("MÁSCARA / ROI", "Aguardando análise", "target")
        self.roi = ImageCard("ROI AMPLIADO", "Aguardando análise", "inspection")
        images = QHBoxLayout()
        images.setSpacing(6)
        for card in (self.channel, self.heatmap, self.mask, self.roi):
            images.addWidget(card, 1)
        workspace.addLayout(images, 1, 0)
        sidebar = QWidget()
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(6)
        sidebar_layout.addWidget(self._result_panel(), 1)
        sidebar.setMinimumWidth(210)
        sidebar.setMaximumWidth(340)
        workspace.addWidget(sidebar, 0, 1, 2, 1)

        debug, self.log = self._diagnostic_panel("DEBUG TÉCNICO")
        self.log.setMaximumBlockCount(500)
        self.log.setPlainText("Interface Qt inicializada. Nenhuma análise ou câmera em execução.")
        production, self.production_log = self._diagnostic_panel("LOG DE PRODUÇÃO")
        self.production_log.setMaximumBlockCount(100)
        self.production_log.setPlainText("F2 Qt · validação segregada. Nenhum registro carregado.")
        sidebar_layout.addWidget(debug)
        sidebar_layout.addWidget(production)
        self.verdict = QLabel()
        self.verdict.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.verdict.setMinimumHeight(35)
        self.verdict.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._set_dashboard_verdict("NA")
        layout.addWidget(self.verdict)
        self._arrange_toolbar()
        self.pages.addWidget(self._camera_page())
        self.project_page = ProjectPage(self.engineering)
        self.project_page.back.connect(self._back_to_dashboard)
        self.project_page.chosen.connect(self._project_chosen)
        self.project_page.saved.connect(self._project_saved)
        self.pages.addWidget(self.project_page)
        self.roi_page = RoiPage(heading="SELECIONAR LEDs · PROJETO", apply_text="Salvar neste projeto")
        self.roi_page.back.connect(self._back_to_dashboard)
        self.roi_page.applied.connect(self._rois_applied)
        self.pages.addWidget(self.roi_page)
        self.settings_page = SettingsPage(self.engineering, self._reference_camera_frame, qimage_from_bgr, self.camera)
        self.settings_page.back.connect(self._back_to_dashboard)
        self.settings_page.changed.connect(self._reset_verdict)
        self.settings_page.changed.connect(self._reload_shift_schedule)
        self.pages.addWidget(self.settings_page)
        from src.ui.qt.reference_editor import ReferenceEditor
        self.reference_page = ReferenceEditor(self.engineering, self._reference_camera_frame, qimage_from_bgr)
        self.reference_page.back.connect(self._close_reference_editor)
        self.reference_page.saved.connect(self._reference_saved)
        self.settings_page.reference_requested.connect(self.open_reference_editor)
        self.pages.addWidget(self.reference_page)
        self.calibration_page = F2CalibrationPage(self.engineering, qimage_from_bgr, self._reference_camera_frame)
        self.calibration_page.back.connect(self.open_settings)
        self.settings_page.calibration.connect(self.open_calibration)
        self.settings_page.draw_board.connect(lambda slot: self.open_calibration(slot, draw=True))
        self.pages.addWidget(self.calibration_page)
        self.f2_page = F2OperationPage(ImageCard, qimage_from_bgr)
        self.f2_page.back.connect(self.close_f2)
        self.pages.addWidget(self.f2_page)
        self._dashboard_shortcuts = []
        for key, callback in (("Return", self._enter_dashboard), ("Enter", self._enter_dashboard)):
            shortcut = QShortcut(QKeySequence(key), self.dashboard)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(callback)
            self._dashboard_shortcuts.append(shortcut)
        self._window_shortcuts = []
        for key, callback in (("F11", self._toggle_fullscreen), ("Esc", self._escape_dashboard)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(callback)
            self._window_shortcuts.append(shortcut)
        self._f2_open_shortcut = QShortcut(QKeySequence("F2"), self.dashboard)
        self._f2_open_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._f2_open_shortcut.setAutoRepeat(False)
        self._f2_open_shortcut.activated.connect(self.open_f2)
        self._f2_inspect_shortcuts = []
        for key in ("Return", "Enter"):
            shortcut = QShortcut(QKeySequence(key), self.f2_page)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(self.request_f2_inspection)
            self._f2_inspect_shortcuts.append(shortcut)
        self._f2_back_shortcuts = []
        for key in ("F1",):
            shortcut = QShortcut(QKeySequence(key), self.f2_page)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(self.close_f2)
            self._f2_back_shortcuts.append(shortcut)
        self._sync_engineering_actions()
        self.camera.state_changed.connect(self._camera_state)
        self.camera.status_changed.connect(self._camera_status)
        self.camera.candidate_found.connect(self._camera_candidate)
        self.camera.preview_changed.connect(self._camera_preview)
        self.camera.snapshot_changed.connect(self._camera_snapshot)
        # Single lightweight clock for both pages, even when capture is stopped.
        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._update_clock)
        self._update_clock()
        self._clock_timer.start()

    def _sync_engineering_actions(self):
        available = self._job is None and self.camera.state in ("idle", "live")
        self.buttons[2].setEnabled(available and self._frame is not None)
        self.buttons[3].setEnabled(available)
        self.buttons[4].setEnabled(available)
        self.buttons[5].setEnabled(available)
        self.buttons[6].setEnabled(available and self._frame is not None and
                                   self._selection_visible and bool(self.engineering.draft.rois))
        self.buttons[7].setEnabled(available and self._frame is not None)
        self.screenshot_button.setEnabled(available and self.camera.state == "live" and self._frame is not None)
        draft = self.engineering.draft
        label = f"Projeto: {draft.name or 'não selecionado'} · {len(draft.rois)} ROIs"
        if self.project_label.text() != label:
            self.project_label.setText(label)
        size = draft.resolution
        master = f"Resolução mestre: {size[0]} × {size[1]}" if size else "Resolução mestre: —"
        if self.master_label.text() != master:
            self.master_label.setText(master)

    def _dashboard_cards(self):
        return {"overlay": self.main_image, "canal_v": self.channel, "heatmap": self.heatmap,
                "mascara": self.mask, "roi_debug": self.roi}

    def _visible_rois(self, frame=None):
        if not self._selection_visible:
            return ()
        frame = self._frame if frame is None else frame
        if frame is None:
            return ()
        size = (frame.shape[1], frame.shape[0])
        draft = self.engineering.draft
        if draft.resolution != size:
            return ()
        return tuple(roi for roi in draft.rois if roi_dentro_imagem(roi, *size))

    def _render_main(self):
        if self._frame is None:
            self.main_image.set_image(None)
        else:
            self.main_image.set_image(qimage_from_bgr(self._frame), guides=self._visible_rois())

    def rotate_visual(self):
        self._visual_rotation = proxima_rotacao_visual(self._visual_rotation)
        self.rotation_button.setText(f"{self._visual_rotation}°")
        for card in self._dashboard_cards().values():
            card.set_rotation(self._visual_rotation)
        self.status.setText(f"Visualizações rotacionadas para {self._visual_rotation}°. Câmera e ROIs intactas.")

    def _toggle_fullscreen(self):
        if self.isFullScreen():
            self.showMaximized()
        else:
            self.showFullScreen()

    def _escape_dashboard(self):
        if self.pages.currentWidget() is self.reference_page:
            if not self.reference_page.cancel_pending_drawing():
                self._close_reference_editor()
            return
        if self.pages.currentWidget() is self.roi_page and self.roi_page.cancel_pending_drawing():
            return
        if self.isFullScreen():
            self.showMaximized()
        elif self.pages.currentWidget() is self.f2_page:
            self.close_f2()

    @staticmethod
    def _diagnostic_panel(title):
        panel = QFrame()
        panel.setObjectName("diagnosisCard")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 6, 8, 6)
        header = QHBoxLayout()
        heading = QLabel(title)
        heading.setObjectName("imageHeading")
        header.addWidget(heading, 1)
        field = QPlainTextEdit()
        field.setReadOnly(True)
        field.setMinimumHeight(36)
        field.setMaximumHeight(64)
        copy = QPushButton(odin_icon("copy"), "")
        copy.setToolTip("Copiar " + title.lower())
        copy.setAccessibleName("Copiar " + title.lower())
        copy.clicked.connect(lambda: QApplication.clipboard().setText(field.toPlainText()))
        header.addWidget(copy)
        layout.addLayout(header)
        layout.addWidget(field)
        return panel, field

    def copy_log(self):
        QApplication.clipboard().setText(self.log.toPlainText())

    def _update_clock(self, now=None):
        now = now or datetime.now()
        text = now.strftime("%d/%m/%Y  %H:%M:%S")
        for label in (self.clock_label, self.f2_page.clock_label):
            if label.text() != text:
                label.setText(text)
        self._shift_counter.advance(now)
        self.f2_page.set_shift_totals(self._shift_counter.key[1], self._shift_counter.totals)

    def _reload_shift_schedule(self):
        try:
            starts = self.engineering.shift_starts()
            if starts != self._shift_counter.starts:
                self._load_production_history()
        except Exception as exc:
            self.log.appendPlainText("Horários de turno indisponíveis: " + str(exc))

    def _load_production_history(self):
        # Startup or explicit schedule change only; never on camera ticks.
        try:
            starts = self.engineering.shift_starts()
            repo = ProductionLogRepository(VALIDATION_DIR / "log_producao.txt", read_only=True)
            counter = F2ShiftCounter(starts)
            now = datetime.now()
            counter.restore(repo.obter_inspecoes_retidas(), now)
            self._shift_counter = counter
            self._show_production_history(repo.obter_ultimas_inspecoes())
            self._update_clock(now)
        except Exception as exc:
            self.production_log.setPlainText(f"Histórico F2 indisponível: {exc}")
            self.log.appendPlainText("Não foi possível restaurar os contadores do turno.")

    def _show_production_history(self, records, *, note=""):
        self._production_records = list(records)[-10:]
        lines = ["F2 Qt · validação segregada"]
        if note:
            lines.append(note)
        for record in reversed(self._production_records):
            lines.extend((
                f"{record['data']} {record['hora']} · {record['configuracao']} · {record['status']}",
                "LEDs apagados: " + (", ".join(record.get("leds_apagados", ())) or "NENHUM"),
                record.get("alteracao", ""),
                "",
            ))
        if not self._production_records:
            lines.append("Nenhuma inspeção F2 registrada.")
        self.production_log.setPlainText("\n".join(lines))

    def _show_inspection_debug(self, result, *, project, status, total=None, ok_count=None,
                               ng_count=None, frame_id=None, log_error=None, completed_at=None):
        origin = "F2" if total is not None else "Engenharia (não produtiva)"
        self.log.appendPlainText(f"{origin} · {project or 'rascunho'} · {status}")
        if total is not None:
            self.log.appendPlainText(f"Ciclo {total} · OK {ok_count} · NG {ng_count} · frame {frame_id}")
            if completed_at is not None:
                now = datetime.now()
                self._shift_counter.record(status, completed_at, now)
                self._update_clock(now)
        if result is not None:
            self.log.appendPlainText(f"Tempo do motor: {result.elapsed_seconds * 1000:.1f} ms")
            for item in result.results:
                confidence = getattr(item, "confianca", None)
                suffix = f" · confiança {confidence:.1%}" if confidence is not None else ""
                self.log.appendPlainText(f"{item.id}: {item.status}{suffix}")
                motives = getattr(item, "motivos", None)
                if motives:
                    self.log.appendPlainText("  " + "; ".join(map(str, motives)))
        if log_error:
            self.log.appendPlainText("Falha no log de produção: " + str(log_error))
        if self._ng_repository is not None and self._ng_repository.ultimo_erro_salvamento_ng:
            self.log.appendPlainText("Foto NG: " + self._ng_repository.ultimo_erro_salvamento_ng)

    def _get_ng_repository(self):
        if self._ng_repository is None:
            self._ng_repository = ResultRepository(VALIDATION_DIR / "ng")
        return self._ng_repository

    def restore_active_project(self):
        try:
            draft = self.engineering.restore_active_project()
            self._selection_visible = bool(draft.rois)
            self.camera.set_master_resolution(draft.resolution)
            self._sync_engineering_actions()
            self.log.appendPlainText(f"Configuração: {self.engineering.repository.config_file}")
            if draft.name:
                self.log.appendPlainText(f"Projeto restaurado: {draft.name}.")
            return True
        except Exception as exc:
            self.log.appendPlainText(f"Falha ao restaurar projeto: {exc}")
            self.status.setText(str(exc))
            return False

    def prepare_startup(self):
        # Startup is explicit (run), not a side effect of constructing widgets.
        self._startup_f2_pending = False
        try:
            self.engineering.enable_startup_automation()
        except Exception as exc:
            self.log.appendPlainText(f"Falha ao habilitar automações F2: {exc}")
            self.status.setText(str(exc))
            return
        if self.restore_active_project():
            self._startup_f2_pending = bool(self.engineering.draft.name)
        self.log.appendPlainText("Inicialização: análise automática e rastreamento F2 habilitados.")

    def _startup_f2_on_frame(self):
        if not self._startup_f2_pending:
            return
        if self.pages.currentWidget() is not self.dashboard:
            self._startup_f2_pending = False
            return
        if self.camera.state != "live" or self._job is not None:
            return
        if self._frame is None or not getattr(self._frame, "size", 0):
            return
        self._startup_f2_pending = False
        self.open_f2()
        self._startup_f2_preparing = self._f2_session is not None
        return "f2_preparing" if self._startup_f2_preparing else "f2_error"

    def _complete_startup_f2(self, ready):
        if self._startup_f2_preparing:
            self._startup_f2_preparing = False
            self.startup_f2_prepared.emit(bool(ready))

    def start_preferred_camera(self):
        if self.camera.state == "idle" and self._job is None:
            self.toggle_camera(automatic=True)

    def _enter_dashboard(self):
        if self.camera.state == "live" and not self._frozen:
            self.analyze()

    def capture_screenshot(self):
        if self.camera.state != "live" or self._job is not None or self.camera.service is None:
            return
        snapshot = self.camera.service.obter_snapshot(-1)
        if snapshot.estado != "conectada" or snapshot.frame is None:
            self.status.setText("Screenshot indisponível. Aguarde a câmera conectar.")
            return
        job = _Screenshot(snapshot.frame, self._visual_rotation)
        job.signals.loaded.connect(self._screenshot_saved)
        job.signals.failed.connect(self._screenshot_failed)
        self._job = job
        self._sync_engineering_actions()
        self._pool.start(job)

    @Slot(object)
    def _screenshot_saved(self, path):
        self._finish()
        self.status.setText(f"Screenshot salvo: {path}")
        self.log.appendPlainText(f"Screenshot salvo: {path}")

    @Slot(str)
    def _screenshot_failed(self, message):
        self._finish()
        self.status.setText(message)

    def _apply_technical_views(self, images):
        for key, card in self._dashboard_cards().items():
            if key != "overlay":
                card.set_image(images.get(key))

    def _invalidate_technical_views(self):
        self._aux_epoch += 1
        self._aux_last = 0.0
        self._aux_refresh_pending = self._frame is not None

    def _request_technical_views(self, *, force=False):
        if (self.pages.currentWidget() is not self.dashboard or self._frame is None
                or self.camera.state not in ("idle", "live")
                or self._dashboard_verdict != "NA"
                or self._frozen or self._job is not None or self._aux_job is not None):
            return
        now = time.monotonic()
        if not force and now - self._aux_last < INTERVALO_RENDERIZACOES_CAMERA_MS / 1000:
            return
        job = _TechnicalViews(self._frame, self._visible_rois(), self._aux_epoch)
        job.signals.loaded.connect(self._technical_views_loaded)
        job.signals.failed.connect(self._technical_views_failed)
        self._aux_job = job
        self._aux_last = now
        self._aux_refresh_pending = False
        self._pool.start(job)

    @Slot(object)
    def _technical_views_loaded(self, payload):
        self._aux_job = None
        epoch, images = payload
        if (epoch == self._aux_epoch and not self._frozen and self._frame is not None
                and self._dashboard_verdict == "NA"):
            if self.camera.state == "idle":
                self._offline_views = images
            if self.pages.currentWidget() is self.dashboard:
                self._apply_technical_views(images)
        if self._aux_refresh_pending and self.camera.state == "idle":
            self._request_technical_views(force=True)

    @Slot(str)
    def _technical_views_failed(self, message):
        self._aux_job = None
        self._aux_refresh_pending = False
        self.log.appendPlainText(f"Falha nas visões técnicas: {message}")

    def _back_to_dashboard(self):
        self.pages.setCurrentWidget(self.dashboard)
        if not self._frozen and self._frame is not None:
            if self.camera.state == "live" or self._dashboard_verdict == "NA":
                self._render_main()
                self._request_technical_views(force=True)
        self._sync_engineering_actions()

    def open_f2(self):
        if self.pages.currentWidget() is not self.dashboard or self._job is not None:
            return
        if self.camera.state not in ("idle", "live"):
            return
        self._startup_f2_pending = False
        if self._frozen:
            self.resume_live()
        draft = self.engineering.draft
        self._f2_leave_requested = False
        self._update_clock()
        self.f2_page.start(draft.name, draft.resolution, len(draft.rois),
                           automatic=carregar_analise_automatica_f2(self.engineering.repository))
        self.pages.setCurrentWidget(self.f2_page)
        self.f2_page.setFocus()
        self.start_f2_validation()

    def close_f2(self):
        if self.pages.currentWidget() is not self.f2_page:
            return
        if self._f2_session is not None:
            self._f2_leave_requested = True
            self.stop_f2_validation()
            return
        self._f2_waiting_camera = False
        self.f2_page.leave()
        self._back_to_dashboard()

    def start_f2_validation(self, frame=None):
        if self._f2_session is not None or self._job is not None:
            return
        if self.pages.currentWidget() is not self.f2_page:
            return
        if self.camera.state != "live":
            self._f2_waiting_camera = False
            self.f2_page.show_error("Selecione uma câmera conectada antes da validação.")
            return
        # The dashboard frame may be cleared by resume_live() or a repaint.
        # Ask the canonical capture service instead of treating that as a stop.
        if frame is None:
            frame = self._reference_camera_frame()
        if frame is None or not getattr(frame, "size", 0):
            self._f2_waiting_camera = True
            self.f2_page.show_preparing("Aguardando frame válido da câmera conectada…")
            return
        self._f2_waiting_camera = False
        try:
            self.engineering.repository.carregar_configuracao_estrita()
            draft = self.engineering.draft
            if not draft.name or draft.resolution is None:
                raise ValueError("Carregue um projeto salvo com resolução mestre.")
            if not draft.rois:
                raise ValueError("Selecione ao menos um LED e clique em Salvar neste projeto.")
            saved = self.engineering.read_project(draft.name)
            if self.engineering._signature(saved) != self.engineering._signature(draft):
                raise ValueError("Salve as ROIs antes de iniciar a validação F2.")
            self.engineering.refresh_references()
            inputs = self.engineering.analysis_inputs(frame)
        except Exception as exc:
            self.f2_page.show_error(str(exc))
            self.log.appendPlainText("Preparação F2: " + str(exc))
            return
        self._f2_session = ValidationSession(
            self.engineering.repository, draft.name, inputs,
            carregar_analise_automatica_f2(self.engineering.repository),
            carregar_rastreamento_automatico_f2(self.engineering.repository),
            result_repository=self._get_ng_repository()
            if self.engineering.repository.obter_salvar_resultados_analise() else None)
        self._f2_stop_requested = False
        self._f2_manual_pending = False
        self._f2_last_frame_id = None
        self._f2_recovery_pending = False
        self._f2_last_capture_at = time.monotonic()
        self.f2_page.set_validation_active(True)
        self.f2_page.show_preparing("Aguardando novo frame para iniciar o motor F2.")

    def request_f2_inspection(self):
        if (self._f2_session is not None and not self._f2_stop_requested
                and not self._f2_recovery_pending
                and not getattr(self._job, "recovering", False)):
            # No máximo um pedido pendente; o próximo frame novo será usado.
            self._f2_manual_pending = True

    def stop_f2_validation(self):
        if self._f2_session is None:
            return
        self._f2_stop_requested = True
        self._f2_manual_pending = False
        if isinstance(self._job, F2FrameJob):
            self.f2_page.detail.setText("Encerrando inspeção em andamento…")
            return
        self._finish_f2_validation()

    def _finish_f2_validation(self):
        self._f2_session = None
        self._f2_recovery_pending = False
        self._f2_last_capture_at = None
        self._f2_waiting_camera = False
        self._f2_stop_requested = False
        self._f2_manual_pending = False
        self.f2_page.set_validation_active(False)
        self._complete_startup_f2(False)
        if self._f2_leave_requested:
            self._f2_leave_requested = False
            self.f2_page.leave()
            self._back_to_dashboard()

    def _submit_f2_frame(self, snapshot):
        if self._f2_session is None or self._f2_stop_requested:
            return
        now = time.monotonic()
        frame = snapshot.frame
        if snapshot.estado != "conectada":
            self._f2_capture_interrupted("Câmera indisponível · aguardando reconexão automática.")
            return
        if frame is None:
            if self._f2_last_capture_at is not None and now - self._f2_last_capture_at >= 2.0:
                self._f2_capture_interrupted("Sem novos frames · aguardando recuperação da câmera.")
            return
        if not getattr(frame, "size", 0) or tuple(frame.shape[:2][::-1]) != self._f2_session.inputs[1]:
            self._f2_capture_interrupted("Frame incompatível · aguardando resolução mestre.")
            return
        self._f2_last_capture_at = now
        if (self._job is not None or self._pool.activeThreadCount()
                or snapshot.frame_id == self._f2_last_frame_id):
            return
        self._f2_last_frame_id = snapshot.frame_id
        recovering = self._f2_recovery_pending
        job = F2FrameJob(self._f2_session, frame, snapshot.frame_id, self._f2_manual_pending,
                         recovering=recovering)
        self._f2_recovery_pending = False
        self._f2_manual_pending = False
        job.signals.completed.connect(self._f2_frame_completed)
        job.signals.failed.connect(self._f2_frame_failed)
        self._job = job
        self._pool.start(job)

    def _f2_capture_interrupted(self, message):
        # Keep the session and its physical removal latch. A missing frame
        # is not evidence of an empty fixture, and must never rearm a plate.
        if not self._f2_recovery_pending:
            self._f2_recovery_pending = True
            self._f2_manual_pending = False
            self.log.appendPlainText("F2: " + message)
            self.f2_page.show_camera_interruption(message)

    @Slot(object)
    def _f2_frame_completed(self, payload):
        events, active = payload
        recovering = getattr(self._job, "recovering", False)
        self._job = None
        if recovering and not self._f2_recovery_pending and active:
            self.f2_page.resume_camera()
            self.log.appendPlainText("F2: captura retomada; sessão preservada.")
        for name, args, kwargs in events:
            if name == "set_history":
                self._show_production_history(*args, **kwargs)
            elif name == "set_inspection_debug":
                self._show_inspection_debug(*args, **kwargs)
            elif name == "history_error":
                self.f2_page.history_error(*args, **kwargs)
                self._show_production_history(self._production_records, note="Falha ao registrar: " + str(args[0]))
            else:
                try:
                    getattr(self.f2_page, name)(*args, **kwargs)
                except Exception as exc:
                    # Rendering a completed batch must not terminate or replay
                    # the canonical inspection, including persisted results.
                    self.log.appendPlainText("Apresentação F2: " + str(exc))
        if self._f2_stop_requested or not active:
            self._finish_f2_validation()
        else:
            if self._f2_recovery_pending:
                # A job already in flight may finish after the camera fails.
                # Keep its real records but do not present the camera as ready.
                self.f2_page.show_camera_interruption("Câmera indisponível · aguardando novo frame válido.")
            self._complete_startup_f2(True)

    @Slot(str)
    def _f2_frame_failed(self, message):
        self._job = None
        self._finish_f2_validation()
        self.f2_page.show_error(message)
        self.log.appendPlainText("Falha F2: " + str(message))

    def open_projects(self):
        if self._job is None and self.camera.state in ("idle", "live"):
            if self._frozen:
                self.resume_live()
            self.project_page.refresh()
            self.pages.setCurrentWidget(self.project_page)

    def _project_chosen(self, draft):
        if self.camera.state == "live" and draft.resolution is not None:
            frame = self._frame
            if (frame is None or (frame.shape[1], frame.shape[0]) != draft.resolution
                    or self.camera.master_resolution not in (None, draft.resolution)):
                self.project_page.save_status.setText(
                    "Resolução incompatível com a câmera atual. Pare a câmera antes de carregar este projeto.")
                return
        if self.camera.state not in ("idle", "live"):
            self.project_page.save_status.setText("Aguarde a transição da câmera.")
            return
        try:
            draft = self.engineering.activate_project(draft)
        except Exception as exc:
            self.project_page.save_status.setText(str(exc))
            return
        if self.camera.state == "live" and draft.resolution is None:
            try:
                frame = self._reference_camera_frame()
                if frame is not None:
                    self._initialize_camera_master(frame)
            except Exception as exc:
                self.log.appendPlainText(str(exc))
        self._selection_visible = bool(draft.rois)
        if self.camera.state == "idle":
            self.camera.set_master_resolution(draft.resolution)
        self._offline_views = None
        self._reset_verdict()
        self.log.appendPlainText(f"Projeto {draft.name} carregado em memória: {len(draft.rois)} ROIs.")
        self._back_to_dashboard()

    def _project_saved(self, draft):
        self._selection_visible = bool(draft.rois)
        if self.camera.state == "idle":
            self.camera.set_master_resolution(draft.resolution)
        self._offline_views = None
        self._reset_verdict()
        self.log.appendPlainText(f"Projeto {draft.name} salvo: {len(draft.rois)} ROIs.")
        self._back_to_dashboard()

    def _reference_camera_frame(self):
        # Read the current canonical snapshot rather than the last UI repaint.
        if self.camera.state != "live" or self.camera.service is None:
            return None
        snapshot = self.camera.service.obter_snapshot(-1)
        if snapshot.estado != "conectada" or snapshot.frame is None:
            return None
        return snapshot.frame.copy()

    def _initialize_camera_master(self, frame):
        draft = self.engineering.draft
        if draft.name and draft.resolution is None:
            size = self.engineering.ensure_master_resolution(frame)
            self.log.appendPlainText(f"Resolução mestre cadastrada pela câmera: {size[0]} × {size[1]}.")
            self._sync_engineering_actions()

    def open_settings(self):
        if self._job is not None or self.camera.state not in ("idle", "live"):
            return
        frame = self._frame
        if frame is not None:
            try:
                self.engineering.draft.validate_frame(frame)
            except ValueError:
                frame = None
        if self.camera.state == "live" and self.engineering.draft.name and self.engineering.draft.resolution is None:
            try:
                current = self._reference_camera_frame()
                if current is not None:
                    self._initialize_camera_master(current)
                    frame = current
            except Exception as exc:
                self.log.appendPlainText(str(exc))
        try:
            image = qimage_from_bgr(frame) if frame is not None else None
            self.settings_page.start(frame, image, self.camera.state == "idle")
        except Exception as exc:
            self.status.setText(str(exc))
            return
        self.pages.setCurrentWidget(self.settings_page)

    def open_reference_editor(self, kind, index):
        if self.pages.currentWidget() is not self.settings_page:
            return
        self.reference_page.open_reference(kind, index)
        self.pages.setCurrentWidget(self.reference_page)
        self.reference_page.canvas.setFocus()

    def _close_reference_editor(self):
        self.reference_page.release_source()
        self.settings_page.refresh()
        self.pages.setCurrentWidget(self.settings_page)

    def _reference_saved(self):
        self._reset_verdict()
        self._close_reference_editor()
        self.settings_page.status.setText("Referência salva.")

    def open_calibration(self, slot=None, *, draw=False):
        try:
            if self.camera.state == "live" and self.engineering.draft.name and self.engineering.draft.resolution is None:
                current = self._reference_camera_frame()
                if current is not None:
                    self._initialize_camera_master(current)
            self.calibration_page.start(self._frame, slot)
        except Exception as exc:
            self.settings_page.status.setText(str(exc))
            return
        self.pages.setCurrentWidget(self.calibration_page)
        if draw:
            self.calibration_page._draw_shape()

    def open_roi_editor(self):
        if self._job is not None or self._frame is None:
            return
        try:
            if not self.engineering.draft.name:
                raise ValueError("Crie ou carregue um projeto antes de selecionar LEDs.")
            resolution = self.engineering.draft.validate_frame(self._frame)
            self.roi_page.start(qimage_from_bgr(self._frame), resolution, self.engineering.draft.rois)
        except Exception as exc:
            self.log.appendPlainText(str(exc))
            self.status.setText(str(exc))
            return
        self.pages.setCurrentWidget(self.roi_page)

    def _rois_applied(self, rois, resolution):
        try:
            draft = self.engineering.save_project_rois(rois, resolution)
        except Exception as exc:
            self.roi_page.status.setText(str(exc))
            return
        self.project_page._cache.clear()
        self._project_saved(draft)
        self.status.setText(f"{len(draft.rois)} LEDs salvos no projeto {draft.name}.")

    def _set_dashboard_verdict(self, state):
        self._dashboard_verdict = state
        self.verdict.setText({"NA": "NO AGUARDO", "OK": "APROVADO", "NG": "REPROVADO"}[state])
        self.verdict.setStyleSheet(dashboard_verdict_style(state))

    def _reset_verdict(self):
        self._set_dashboard_verdict("NA")
        self._invalidate_technical_views()
        self._render_main()
        self._apply_technical_views(self._offline_views or {})
        self.details.setText(self._source_details)
        self.resume_button.setVisible(self.camera.state == "live" and self._frozen)

    def analyze(self):
        if self._job is not None or self._frame is None or self._frozen:
            return
        if not self._selection_visible:
            self.status.setText("Nenhuma ROI selecionada. Use Carregar projetos ou Selecionar LEDs.")
            return
        try:
            inputs = self.engineering.analysis_inputs(self._frame)
        except ValueError as exc:
            self.status.setText(str(exc))
            self.log.appendPlainText(str(exc))
            return
        self._frozen = self.camera.state == "live"
        if self._frozen:
            self.brand_status.setText("SNAPSHOT CONGELADO")
        self._reset_verdict()
        self.resume_button.setEnabled(False)
        self.status.setText("Analisando snapshot de engenharia…")
        job = _AnalyzeImage(self._frame.copy(), inputs,
                            project=self.engineering.draft.name,
                            result_repository=self._get_ng_repository()
                            if self.engineering.repository.obter_salvar_resultados_analise() else None)
        job.signals.loaded.connect(self._analysis_loaded)
        job.signals.failed.connect(self._analysis_failed)
        self._job = job
        for index in (0, 1, 2, 3, 4, 5, 6, 7):
            self.buttons[index].setEnabled(False)
        self._pool.start(job)

    @Slot(object)
    def _analysis_loaded(self, payload):
        result, images = payload
        for key, card in self._dashboard_cards().items():
            card.set_image(images.get(key))
        self._aux_refresh_pending = False
        state = "OK" if result.ok else "NG"
        self._set_dashboard_verdict(state)
        total = len(result.results)
        confidence = sum(item.confianca for item in result.results) / max(total, 1)
        self.details.setText(
            f"Projeto: {self.engineering.draft.name or 'rascunho'}\nLEDs analisados: {total}\n"
            f"Falhas: {len(result.failed_led_ids)}\nConfiança média: {confidence:.1%}\n"
            f"Tempo do motor: {result.elapsed_seconds * 1000:.1f} ms"
        )
        self._show_inspection_debug(result, project=self.engineering.draft.name, status=state)
        warning = getattr(self._job, "ng_warning", None)
        if warning:
            self.log.appendPlainText(warning)
        self._show_production_history(self._production_records,
                                      note=f"Última análise de engenharia: {state} · não contabilizada na produção.")
        if self._frozen:
            self._resume_deadline = time.monotonic() + TEMPO_RETORNO_CAMERA_MS / 1000
            self.status.setText("Análise concluída. Retornando à câmera em 3 segundos…")
        else:
            self.status.setText("Análise manual concluída. Resultado não produtivo.")
        self._finish()
        self.resume_button.setEnabled(True)

    @Slot(str)
    def _analysis_failed(self, message):
        if self._frozen:
            self._resume_deadline = time.monotonic() + TEMPO_RETORNO_CAMERA_MS / 1000
        self._reset_verdict()
        self.status.setText("Falha na análise manual.")
        self.log.appendPlainText(message)
        self._finish()
        self.resume_button.setEnabled(True)

    def resume_live(self):
        if self._job is None and self.camera.state == "live":
            self._frozen = False
            self._resume_deadline = None
            self._frame = None
            self._source_details = "Aguardando novo frame da câmera…"
            self.main_image.set_image(None)
            self._reset_verdict()
            self.brand_status.setText("CÂMERA · RETOMANDO")
            self.status.setText("Aguardando novo frame da câmera…")
            self.resume_button.hide()
            self._sync_engineering_actions()

    def _camera_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        heading = QHBoxLayout()
        title = QLabel("SELECIONAR CÂMERA")
        title.setObjectName("imageHeading")
        heading.addWidget(title, 1)
        self.camera_search_more = QPushButton("Buscar outras câmeras")
        self.camera_search_more.clicked.connect(self._search_more_cameras)
        self.camera_search_more.setVisible(False)
        heading.addWidget(self.camera_search_more)
        self.camera_back = QPushButton("Voltar")
        self.camera_back.clicked.connect(self.camera.stop)
        heading.addWidget(self.camera_back)
        layout.addLayout(heading)
        self.camera_status = QLabel("Procurando câmeras…")
        self.camera_status.setWordWrap(True)
        layout.addWidget(self.camera_status)
        self.camera_cards_layout = QHBoxLayout()
        layout.addLayout(self.camera_cards_layout, 1)
        return page

    def toggle_camera(self, checked=False, *, automatic=False):
        if self._job is not None:
            return
        if self.camera.state == "live":
            self.camera.stop()
            return
        if self.camera.state != "idle":
            return
        for card, _ in self._camera_cards.values():
            self.camera_cards_layout.removeWidget(card)
            card.deleteLater()
        self._camera_cards.clear()
        self.camera.set_master_resolution(self.engineering.draft.resolution)
        self.camera.discover(automatic=automatic)

    def _search_more_cameras(self):
        self.camera.search_more()
        self.camera_search_more.setVisible(False)

    def _camera_candidate(self, index, backend, resolution):
        self.camera_search_more.setVisible(self.camera.can_search_more())
        card = QFrame()
        card.setObjectName("toolbarCard")
        layout = QVBoxLayout(card)
        image = ImageCard(f"CÂMERA {index}", "Aguardando imagem", "camera")
        layout.addWidget(image, 1)
        layout.addWidget(QLabel(f"{backend} · {resolution[0]} × {resolution[1]}"))
        button = QPushButton(f"Selecionar câmera {index}")
        button.clicked.connect(lambda checked=False, i=index: self.camera.choose(i))
        layout.addWidget(button)
        self.camera_cards_layout.addWidget(card, 1)
        self._camera_cards[index] = (card, image)

    def _camera_preview(self, index, image):
        entry = self._camera_cards.get(index)
        if entry is not None:
            entry[1].set_image(image)

    def _camera_status(self, message):
        size = self.engineering.draft.resolution
        if self.camera.state == "live" and self._frame is not None and size is not None:
            actual = (self._frame.shape[1], self._frame.shape[0])
            if actual != size:
                message += f" · Resolução incompatível: projeto {size[0]} × {size[1]}, câmera {actual[0]} × {actual[1]}."
        if not self._frozen and self._job is None:
            self.status.setText(message)
        self.camera_status.setText(message)

    def _camera_state(self, state):
        if state in ("canceling", "stopping", "stop_error", "idle"):
            self._startup_f2_pending = False
            self._f2_waiting_camera = False
        selecting = state in ("discovering", "handoff", "canceling")
        self.pages.setCurrentIndex(1 if selecting else 0)
        self.brand_status.setText("CÂMERA · CONECTANDO" if state == "live" else
                                  "MODO OFFLINE" if state == "idle" else "CÂMERA · " + {
                                      "discovering": "BUSCA", "handoff": "CONECTANDO",
                                      "canceling": "LIBERANDO", "stopping": "PARANDO",
                                      "stop_error": "ERRO",
                                  }.get(state, ""))
        self.buttons[0].setEnabled(state == "idle" and self._job is None)
        self.buttons[-1].setEnabled(state in ("idle", "live") and self._job is None and self._frame is not None)
        self.buttons[1].setEnabled(state in ("idle", "live") and self._job is None)
        self.buttons[1].setText("Parar câmera" if state == "live" else "Tela ao vivo")
        self.camera_back.setEnabled(state in ("discovering", "handoff"))
        self.camera_search_more.setVisible(self.camera.can_search_more())
        if state in ("live", "stopping", "stop_error"):
            self._resume_deadline = None
        if state == "live":
            self._live_started = True
            self._frame = None
            self._offline_views = None
            self._source_details = "Aguardando primeiro frame real…"
            self._frozen = False
            self._reset_verdict()
            self.main_image.set_image(None)
            self.log.appendPlainText(f"Câmera {self.camera.index} selecionada.")
        if state in ("stopping", "stop_error"):
            self._frame = None
            self._offline_views = None
            self._source_details = "Imagem: —\nResolução: —"
            self._frozen = False
            self._reset_verdict()
            self.main_image.set_image(None)
        if state == "idle":
            if self._live_started:
                self.details.setText("Imagem: —\nResolução: —\nLEDs analisados: —\nConfiança: —\nTempo de análise: —")
                self._live_started = False
            if self._closing:
                self.close()
        self._sync_engineering_actions()

    def _camera_snapshot(self, snapshot):
        if self.pages.currentWidget() is self.settings_page:
            self.settings_page.update_camera_snapshot(snapshot)
        if self.pages.currentWidget() is self.f2_page:
            if self._f2_waiting_camera and snapshot.estado == "conectada" and snapshot.frame is not None:
                self.start_f2_validation(snapshot.frame)
            if self._f2_session is None:
                self.f2_page.update_live_snapshot(snapshot)
            else:
                self._submit_f2_frame(snapshot)
        if self._frozen:
            if self._job is not None:
                return
            if snapshot.estado != "conectada" or (
                self._resume_deadline is not None and time.monotonic() >= self._resume_deadline
            ):
                self.resume_live()
            else:
                return
        if snapshot.estado != "conectada":
            had_frame = self._frame is not None
            self._frame = None
            if not self.main_image._source.isNull():
                self.main_image.set_image(None)
            if had_frame:
                self._invalidate_technical_views()
                self._apply_technical_views({})
                self._sync_engineering_actions()
        elif snapshot.frame is not None:
            first_frame = self._frame is None
            self._frame = snapshot.frame
            if first_frame and self.engineering.draft.name and self.engineering.draft.resolution is None:
                try:
                    self._initialize_camera_master(snapshot.frame)
                    if self.pages.currentWidget() is self.settings_page:
                        self.settings_page.refresh()
                        self.settings_page.refresh_board_gallery()
                except Exception as exc:
                    self.log.appendPlainText(str(exc))
            startup_phase = self._startup_f2_on_frame()
            if self.pages.currentWidget() is self.dashboard:
                self._render_main()
                self._request_technical_views()
            if first_frame:
                self._sync_engineering_actions()
                self.startup_frame_ready.emit(startup_phase or "dashboard")
                if self._startup_f2_preparing:
                    # Start the existing worker with the already-valid frame;
                    # do not wait for a second capture merely for the splash.
                    self._submit_f2_frame(snapshot)
                elif startup_phase == "f2_error":
                    self.f2_page.update_live_snapshot(snapshot)
        state_text = {
            "conectada": "CÂMERA AO VIVO",
            "conectando": "CÂMERA · CONECTANDO",
            "estabilizando": "CÂMERA · ESTABILIZANDO",
            "desconectada": "CÂMERA · DESCONECTADA",
            "parada": "CÂMERA · PARADA",
        }.get(snapshot.estado, "CÂMERA")
        if self.brand_status.text() != state_text:
            self.brand_status.setText(state_text)
        resolution = snapshot.resolucao
        size = f"{resolution[0]} × {resolution[1]}" if resolution else "—"
        fps = f"{snapshot.fps_real:.1f}" if snapshot.fps_real is not None else "—"
        text = (f"Câmera: {self.camera.index}\nResolução: {size}\nFPS real: {fps}\n"
                f"Formato: {snapshot.formato_real or '—'}\nLEDs analisados: —")
        self._source_details = text
        if text != self.details.text():
            self.details.setText(text)

    def _header(self):
        bar = QFrame()
        bar.setObjectName("headerBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(10, 5, 10, 5)
        mark = QLabel()
        mark.setPixmap(odin_icon("mark", 32).pixmap(32, 32))
        row.addWidget(mark)
        brand = BrandTitle(BRAND_NAME)
        brand.setObjectName("odinTitle")
        row.addWidget(brand)
        subtitle = QLabel(BRAND_SUBTITLE)
        subtitle.setObjectName("odinSection")
        row.addWidget(subtitle)
        row.addWidget(HeaderTrace(), 1)
        self.brand_status = QLabel("MODO OFFLINE")
        self.brand_status.setObjectName("expertsNetwork")
        row.addWidget(self.brand_status)
        self.clock_label = QLabel()
        self.clock_label.setObjectName("expertsNetwork")
        row.addWidget(self.clock_label)
        return bar

    def _toolbar(self):
        card = QFrame()
        card.setObjectName("toolbarCard")
        self.toolbar_grid = QGridLayout(card)
        self.toolbar_grid.setContentsMargins(7, 5, 7, 5)
        self.toolbar_grid.setSpacing(5)
        actions = (
            ("Abrir imagem", "image", self.open_image),
            ("Tela ao vivo", "camera", self.toggle_camera),
            ("Selecionar LEDs", "target", self.open_roi_editor),
            ("Carregar projetos", "layers", self.open_projects),
            ("Configurações", "debug", self.open_settings),
            ("Produção F2", "play", self.open_f2),
            ("Analisar", "inspection", self.analyze),
            ("Limpar seleção", "refresh", self.clear_selection),
        )
        self.buttons = []
        for title, icon, callback in actions:
            button = QPushButton(odin_icon(icon), title)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            if title == "Abrir imagem":
                button.setObjectName("primaryAction")
            if callback is None:
                button.setEnabled(False)
                button.setToolTip("Integração prevista para etapa posterior; use o runtime atual.")
            else:
                button.clicked.connect(callback)
            self.buttons.append(button)
        return card

    def _arrange_toolbar(self):
        if not hasattr(self, "buttons"):
            return
        columns = toolbar_columns(self.width())
        if columns == self._toolbar_columns:
            return
        for button in self.buttons:
            self.toolbar_grid.removeWidget(button)
        for index in range(8):
            self.toolbar_grid.setColumnStretch(index, int(index < columns))
        for index, button in enumerate(self.buttons):
            self.toolbar_grid.addWidget(button, index // columns, index % columns)
        self._toolbar_columns = columns

    def _result_panel(self):
        card = QFrame()
        card.setObjectName("expertsCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        heading = QLabel("RESULTADO")
        heading.setObjectName("expertsHeading")
        layout.addWidget(heading)
        self.project_label = QLabel("Projeto: não selecionado · 0 ROIs")
        self.project_label.setWordWrap(True)
        self.project_label.setObjectName("expertsNetwork")
        layout.addWidget(self.project_label)
        self.master_label = QLabel("Resolução mestre: —")
        self.master_label.setWordWrap(True)
        layout.addWidget(self.master_label)
        self.resume_button = QPushButton("Retomar câmera")
        self.resume_button.clicked.connect(self.resume_live)
        self.resume_button.hide()
        layout.addWidget(self.resume_button)
        self.details = QLabel("Imagem: —\nResolução: —\nLEDs analisados: —\nConfiança: —\nTempo de análise: —")
        self.details.setWordWrap(True)
        self.details.setObjectName("expertsHint")
        layout.addWidget(self.details)
        note = QLabel("Engenharia: resultados manuais não registram produção. Salvamento explícito em Carregar projetos.")
        note.setWordWrap(True)
        note.setObjectName("hint")
        layout.addWidget(note)
        layout.addStretch(1)
        return card

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._arrange_toolbar()

    def open_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Abrir imagem", "", "Imagens (*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp)"
        )
        if path:
            self.load_image(path)

    def load_image(self, path: str):
        if self._job is not None or self.camera.state != "idle":
            return
        self.buttons[0].setEnabled(False)
        self.buttons[1].setEnabled(False)
        self.buttons[-1].setEnabled(False)
        for index in (2, 3, 4, 5, 6):
            self.buttons[index].setEnabled(False)
        self.status.setText("Carregando imagem offline…")
        job = _LoadImage(path)
        job.signals.loaded.connect(self._loaded)
        job.signals.failed.connect(self._failed)
        self._job = job
        self._pool.start(job)

    def _finish(self):
        self._job = None
        idle = self.camera.state == "idle"
        self.buttons[0].setEnabled(idle)
        self.buttons[1].setEnabled(idle or self.camera.state == "live")
        self._sync_engineering_actions()
        if idle and self._aux_refresh_pending:
            self._request_technical_views(force=True)

    @Slot(object)
    def _loaded(self, result):
        path, width, height, frame, images = result
        self._frame = frame
        self._offline_views = images
        self._selection_visible = False
        self._source_details = f"Imagem: {Path(path).name}\nResolução: {width} × {height}\nLEDs analisados: —\nConfiança: —\nTempo de análise: —"
        self._frozen = False
        self._reset_verdict()
        self._aux_refresh_pending = False
        self.status.setText("Imagem offline carregada · sem julgamento")
        self.log.appendPlainText(f"Imagem carregada: {Path(path).name} ({width} × {height})")
        self._finish()

    @Slot(str)
    def _failed(self, message):
        self.status.setText("Falha ao carregar imagem.")
        self.log.appendPlainText(message)
        self._finish()

    def clear_selection(self):
        if self._job is not None or self.camera.state not in ("idle", "live") or self._frame is None:
            return
        self._selection_visible = False
        self._resume_deadline = None
        self._offline_views = None
        if self._frozen and self.camera.state == "live":
            self.resume_live()
        else:
            self._reset_verdict()
            self._request_technical_views(force=True)
        self._sync_engineering_actions()
        self.status.setText("Seleção limpa. Imagem, câmera e projetos salvos preservados.")
        self.log.appendPlainText("Seleção temporária e guias removidas da visualização.")

    def closeEvent(self, event):  # noqa: N802
        if self.pages.currentWidget() is self.settings_page and not self.settings_page.can_leave():
            event.ignore()
            return
        if self._f2_session is not None:
            self.stop_f2_validation()
        if self._job is not None:
            self.status.setText("Aguarde a conclusão da operação atual antes de fechar.")
            event.ignore()
            return
        if self.camera.state not in ("idle", "stop_error"):
            self._closing = True
            self.camera.stop()
            event.ignore()
            return
        if self._aux_job is not None or self._pool.activeThreadCount():
            self.status.setText("Carregamento em andamento. Feche após a conclusão.")
            event.ignore()
            return
        if self._ng_repository is not None and not self._ng_repository.close_when_idle():
            self.status.setText("Finalizando gravação das fotografias NG. Feche após a conclusão.")
            event.ignore()
            return
        self._clock_timer.stop()
        super().closeEvent(event)


def run(argv=None) -> int:
    """Compatibilidade com a entrada Qt anterior; uma única sequência."""
    from src.ui.qt.boot_splash import run as run_startup
    return run_startup(argv)
