"""Interface Qt LED: imagens offline e câmera ao vivo, sem julgamento produtivo."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, Slot
from PySide6.QtGui import QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QMainWindow, QPlainTextEdit, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from src.core.visual_renderer import criar_heatmap_intensidade, criar_imagem_canal_v
from src.infra.image_io import carregar_imagem_opencv
from src.infra.production_log_repository import ProductionLogRepository
from src.ui.qt.camera_controller import CameraController
from src.ui.qt.engineering import EngineeringSession, analyze_snapshot
from src.ui.qt.engineering_pages import ProjectPage, RoiPage
from src.ui.qt.settings_page import SettingsPage
from src.ui.qt.f2_calibration_page import F2CalibrationPage
from src.ui.qt.f2_operation_page import F2OperationPage
from src.ui.qt.f2_validation import F2FrameJob, ValidationSession
from src.platform.f2_automatic_analysis import carregar_analise_automatica_f2
from src.platform.f2_object_tracking import carregar_rastreamento_automatico_f2
from src.ui.qt.odin_chrome import BrandTitle, HeaderTrace
from src.ui.qt.odin_theme import BRAND_NAME, BRAND_SUBTITLE, STYLES, odin_icon, verdict_style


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
        self._placeholder = placeholder
        self._source = QPixmap()
        self.image = QLabel(placeholder)
        self.image.setObjectName("image")
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setWordWrap(True)
        self.image.setMinimumSize(48, 48)
        self.image.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        layout.addWidget(self.image, 1)

    def set_image(self, image: QImage | None) -> None:
        self._source = QPixmap.fromImage(image) if image is not None else QPixmap()
        self._refresh()

    def _refresh(self) -> None:
        if self._source.isNull():
            self.image.clear()
            self.image.setText(self._placeholder)
        else:
            self.image.setPixmap(self._source.scaled(
                self.image.contentsRect().size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))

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
                self.path, width, height, frame, qimage_from_bgr(frame),
                qimage_from_bgr(criar_imagem_canal_v(frame)),
                qimage_from_bgr(criar_heatmap_intensidade(frame)),
            )
        except Exception as exc:
            self.signals.failed.emit(str(exc))
            return
        self.signals.loaded.emit(result)


class _AnalyzeImage(QRunnable):
    def __init__(self, frame, inputs):
        super().__init__()
        self.frame = frame
        self.inputs = inputs
        self.signals = _ImageSignals()

    def run(self):
        try:
            result, images = analyze_snapshot(self.frame, self.inputs)
            payload = (result, {key: qimage_from_bgr(value) for key, value in images.items()
                                if value is not None})
        except Exception as exc:
            self.signals.failed.emit(str(exc))
            return
        self.signals.loaded.emit(payload)


class _LoadF2History(QRunnable):
    def __init__(self):
        super().__init__()
        self.signals = _ImageSignals()

    def run(self):
        try:
            records = ProductionLogRepository(read_only=True).obter_ultimas_inspecoes(10)
        except Exception as exc:
            self.signals.failed.emit(str(exc))
            return
        self.signals.loaded.emit(records)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(BRAND_NAME)
        self.setWindowIcon(odin_icon("mark", 32))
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
        self._toolbar_columns = 0
        self.camera = CameraController(self._pool, self)
        self._camera_cards = {}
        self._closing = False
        self._live_started = False
        self._frame = None
        self._offline_views = None
        self._source_details = "Imagem: —\nResolução: —"
        self._frozen = False
        self.engineering = EngineeringSession()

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
        workspace.setColumnStretch(0, 3)
        workspace.setColumnStretch(1, 1)
        workspace.setRowStretch(0, 5)
        workspace.setRowStretch(1, 2)
        workspace.setRowStretch(2, 2)
        layout.addLayout(workspace, 1)

        self.main_image = ImageCard("INSPEÇÃO · IMAGEM ATUAL", "Abra uma imagem real", "camera")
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
        workspace.addWidget(self._result_panel(), 0, 1, 2, 1)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(100)
        self.log.setPlainText("Interface Qt inicializada. Nenhuma análise ou câmera em execução.")
        debug = QFrame()
        debug.setObjectName("diagnosisCard")
        debug_layout = QVBoxLayout(debug)
        debug_layout.setContentsMargins(8, 6, 8, 6)
        heading = QLabel("LOG E DIAGNÓSTICO")
        heading.setObjectName("imageHeading")
        debug_layout.addWidget(heading)
        debug_layout.addWidget(self.log, 1)
        workspace.addWidget(debug, 2, 0, 1, 2)
        self._arrange_toolbar()
        self.pages.addWidget(self._camera_page())
        self.project_page = ProjectPage(self.engineering)
        self.project_page.back.connect(self._back_to_dashboard)
        self.project_page.chosen.connect(self._project_chosen)
        self.project_page.saved.connect(self._project_saved)
        self.pages.addWidget(self.project_page)
        self.roi_page = RoiPage()
        self.roi_page.back.connect(self._back_to_dashboard)
        self.roi_page.applied.connect(self._rois_applied)
        self.pages.addWidget(self.roi_page)
        self.settings_page = SettingsPage(self.engineering)
        self.settings_page.back.connect(self._back_to_dashboard)
        self.settings_page.changed.connect(self._reset_verdict)
        self.pages.addWidget(self.settings_page)
        self.calibration_page = F2CalibrationPage(self.engineering, qimage_from_bgr)
        self.calibration_page.back.connect(self.open_settings)
        self.settings_page.calibration.connect(self.open_calibration)
        self.pages.addWidget(self.calibration_page)
        self.f2_page = F2OperationPage(ImageCard, qimage_from_bgr)
        self.f2_page.back.connect(self.close_f2)
        self.f2_page.refresh_history.connect(self.load_f2_history)
        self.f2_page.start_validation.connect(self.start_f2_validation)
        self.f2_page.stop_validation.connect(self.stop_f2_validation)
        self.f2_page.inspect.connect(self.request_f2_inspection)
        self.pages.addWidget(self.f2_page)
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
        for key in ("F1", "Esc"):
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

    def _sync_engineering_actions(self):
        available = self._job is None and self.camera.state in ("idle", "live")
        self.buttons[2].setEnabled(available and self._frame is not None)
        self.buttons[3].setEnabled(available and self.camera.state == "idle")
        self.buttons[4].setEnabled(available)
        self.buttons[5].setEnabled(available)
        self.buttons[6].setEnabled(available and self._frame is not None and bool(self.engineering.draft.rois))
        draft = self.engineering.draft
        label = f"Projeto: {draft.name or 'não selecionado'} · {len(draft.rois)} ROIs"
        if self.project_label.text() != label:
            self.project_label.setText(label)
        size = draft.resolution
        master = f"Resolução mestre: {size[0]} × {size[1]}" if size else "Resolução mestre: —"
        if self.master_label.text() != master:
            self.master_label.setText(master)

    def _back_to_dashboard(self):
        self.pages.setCurrentWidget(self.dashboard)
        if self.camera.state == "live" and not self._frozen and self._frame is not None:
            self.main_image.set_image(qimage_from_bgr(self._frame))
        self._sync_engineering_actions()

    def open_f2(self):
        if self.pages.currentWidget() is not self.dashboard or self._job is not None:
            return
        if self.camera.state not in ("idle", "live"):
            return
        if self._frozen:
            self.resume_live()
        draft = self.engineering.draft
        self.f2_page.start(draft.name, draft.resolution, len(draft.rois))
        self.f2_page.automatic.setChecked(carregar_analise_automatica_f2(self.engineering.repository))
        self.f2_page.tracking.setChecked(carregar_rastreamento_automatico_f2(self.engineering.repository))
        self.pages.setCurrentWidget(self.f2_page)
        self.f2_page.setFocus()
        self.load_f2_history()

    def close_f2(self):
        if self.pages.currentWidget() is not self.f2_page:
            return
        if self._f2_session is not None:
            self.stop_f2_validation()
            if self._f2_session is not None:
                return
        self.f2_page.leave()
        self._back_to_dashboard()

    def start_f2_validation(self):
        if self._f2_session is not None or self._job is not None:
            return
        if self.pages.currentWidget() is not self.f2_page or self.camera.state != "live" or self._frame is None:
            self.f2_page.show_error("Selecione uma câmera conectada antes da validação.")
            return
        try:
            self.engineering.repository.carregar_configuracao_estrita()
            draft = self.engineering.draft
            if not draft.name or draft.resolution is None:
                raise ValueError("Carregue um projeto salvo com resolução mestre.")
            saved = self.engineering.read_project(draft.name)
            if self.engineering._signature(saved) != self.engineering._signature(draft):
                raise ValueError("Salve as ROIs antes de iniciar a validação F2.")
            self.engineering.refresh_references()
            inputs = self.engineering.analysis_inputs(self._frame)
        except Exception as exc:
            self.f2_page.show_error(str(exc))
            return
        self._f2_session = ValidationSession(self.engineering.repository, draft.name, inputs,
                                             self.f2_page.automatic.isChecked(), self.f2_page.tracking.isChecked())
        self._f2_stop_requested = False
        self._f2_manual_pending = False
        self._f2_last_frame_id = None
        self.f2_page.set_validation_active(True)
        self.f2_page.show_preparing("Aguardando novo frame para iniciar o motor F2.")

    def request_f2_inspection(self):
        if self._f2_session is not None and not self._f2_stop_requested:
            # No máximo um pedido pendente; o próximo frame novo será usado.
            self._f2_manual_pending = True
            self.f2_page.inspect_button.setEnabled(False)

    def stop_f2_validation(self):
        if self._f2_session is None:
            return
        self._f2_stop_requested = True
        self._f2_manual_pending = False
        self.f2_page.inspect_button.setEnabled(False)
        if isinstance(self._job, F2FrameJob):
            self.f2_page.set_preview_status("Encerrando após o trabalho em curso…")
            return
        self._finish_f2_validation()

    def _finish_f2_validation(self):
        self._f2_session = None
        self._f2_stop_requested = False
        self._f2_manual_pending = False
        self.f2_page.set_validation_active(False)
        self.f2_page.set_preview_status("Validação encerrada. Histórico mantido em pasta separada.")
        self.f2_page._set_status("VALIDAÇÃO ENCERRADA", "Nenhum resultado foi lançado na produção oficial.")

    def _submit_f2_frame(self, snapshot):
        if self._f2_session is None or self._f2_stop_requested:
            return
        if snapshot.estado != "conectada":
            self.stop_f2_validation()
            self.f2_page.clear_preview("Câmera desconectada. Reinicie a validação após reconectar.")
            return
        if (self._job is not None or self._pool.activeThreadCount()
                or snapshot.frame is None or snapshot.frame_id == self._f2_last_frame_id):
            return
        self._f2_last_frame_id = snapshot.frame_id
        job = F2FrameJob(self._f2_session, snapshot.frame, snapshot.frame_id, self._f2_manual_pending)
        self._f2_manual_pending = False
        job.signals.completed.connect(self._f2_frame_completed)
        job.signals.failed.connect(self._f2_frame_failed)
        self._job = job
        self._pool.start(job)

    @Slot(object)
    def _f2_frame_completed(self, payload):
        events, active = payload
        self._job = None
        for name, args, kwargs in events:
            getattr(self.f2_page, name)(*args, **kwargs)
        if self._f2_stop_requested or not active:
            self._finish_f2_validation()
        else:
            self.f2_page.inspect_button.setEnabled(not self._f2_manual_pending)

    @Slot(str)
    def _f2_frame_failed(self, message):
        self._job = None
        self._finish_f2_validation()
        self.f2_page.show_error(message)

    def load_f2_history(self):
        if self._f2_session is not None or self._job is not None or self.pages.currentWidget() is not self.f2_page:
            return
        self.f2_page.history_title.setText("HISTÓRICO REAL · ÚLTIMAS INSPEÇÕES REGISTRADAS")
        self.f2_page.history_loading()
        job = _LoadF2History()
        job.signals.loaded.connect(self._f2_history_loaded)
        job.signals.failed.connect(self._f2_history_failed)
        self._job = job
        self._sync_engineering_actions()
        self._pool.start(job)

    @Slot(object)
    def _f2_history_loaded(self, records):
        self.f2_page.set_history(records)
        self._finish()

    @Slot(str)
    def _f2_history_failed(self, message):
        self.f2_page.history_error(message)
        self._finish()

    def open_projects(self):
        if self._job is None and self.camera.state == "idle":
            self.project_page.refresh()
            self.pages.setCurrentWidget(self.project_page)

    def _project_chosen(self, draft):
        self.engineering.use_project(draft)
        self.camera.set_master_resolution(draft.resolution)
        self._reset_verdict()
        self.log.appendPlainText(f"Projeto {draft.name} carregado em memória: {len(draft.rois)} ROIs.")
        self._back_to_dashboard()

    def _project_saved(self, draft):
        self.camera.set_master_resolution(draft.resolution)
        self._reset_verdict()
        self.log.appendPlainText(f"Projeto {draft.name} salvo: {len(draft.rois)} ROIs.")
        self._back_to_dashboard()

    def open_settings(self):
        if self._job is not None or self.camera.state not in ("idle", "live"):
            return
        frame = self._frame
        if frame is not None:
            try:
                self.engineering.draft.validate_frame(frame)
            except ValueError:
                frame = None
        try:
            image = qimage_from_bgr(frame) if frame is not None else None
            self.settings_page.start(frame, image, self.camera.state == "idle")
        except Exception as exc:
            self.status.setText(str(exc))
            return
        self.pages.setCurrentWidget(self.settings_page)

    def open_calibration(self):
        try:
            self.calibration_page.start(self._frame)
        except Exception as exc:
            self.settings_page.status.setText(str(exc))
            return
        self.pages.setCurrentWidget(self.calibration_page)

    def open_roi_editor(self):
        if self._job is not None or self._frame is None:
            return
        try:
            resolution = self.engineering.draft.validate_frame(self._frame)
            self.roi_page.start(qimage_from_bgr(self._frame), resolution, self.engineering.draft.rois)
        except Exception as exc:
            self.log.appendPlainText(str(exc))
            self.status.setText(str(exc))
            return
        self.pages.setCurrentWidget(self.roi_page)

    def _rois_applied(self, rois, resolution):
        try:
            self.engineering.apply_rois(rois, resolution)
        except ValueError as exc:
            self.roi_page.status.setText(str(exc))
            return
        self._reset_verdict()
        self.log.appendPlainText(f"{len(rois)} ROIs aplicadas ao rascunho. Projeto salvo intacto.")
        self._back_to_dashboard()

    def _reset_verdict(self):
        self.verdict.setText("SEM ANÁLISE")
        self.verdict.setStyleSheet(verdict_style("NA"))
        self.mask.set_image(None)
        self.roi.set_image(None)
        if self._frame is not None:
            self.main_image.set_image(qimage_from_bgr(self._frame))
        if self._offline_views is not None:
            channel, heatmap = self._offline_views
            self.channel.set_image(channel)
            self.heatmap.set_image(heatmap)
        else:
            self.channel.set_image(None)
            self.heatmap.set_image(None)
        self.details.setText(self._source_details)
        self.resume_button.setVisible(self.camera.state == "live" and self._frozen)

    def analyze(self):
        if self._job is not None or self._frame is None:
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
        job = _AnalyzeImage(self._frame.copy(), inputs)
        job.signals.loaded.connect(self._analysis_loaded)
        job.signals.failed.connect(self._analysis_failed)
        self._job = job
        for index in (0, 1, 2, 3, 4, 5, 6, 7):
            self.buttons[index].setEnabled(False)
        self._pool.start(job)

    @Slot(object)
    def _analysis_loaded(self, payload):
        result, images = payload
        for key, card in (("overlay", self.main_image), ("canal_v", self.channel),
                          ("heatmap", self.heatmap), ("mascara", self.mask), ("roi_debug", self.roi)):
            if key in images:
                card.set_image(images[key])
        state = "OK" if result.ok else "NG"
        self.verdict.setText(state + " · MANUAL")
        self.verdict.setStyleSheet(verdict_style(state))
        total = len(result.results)
        confidence = sum(item.confianca for item in result.results) / max(total, 1)
        self.details.setText(
            f"Projeto: {self.engineering.draft.name or 'rascunho'}\nLEDs analisados: {total}\n"
            f"Falhas: {len(result.failed_led_ids)}\nConfiança média: {confidence:.1%}\n"
            f"Tempo do motor: {result.elapsed_seconds * 1000:.1f} ms"
        )
        self.log.appendPlainText("Análise de engenharia (sem registro de produção):")
        for item in result.results:
            self.log.appendPlainText(f"{item.id}: {item.status} · confiança {item.confianca:.1%}")
        self.status.setText("Análise manual concluída. Resultado não produtivo.")
        self._finish()
        self.resume_button.setEnabled(True)

    @Slot(str)
    def _analysis_failed(self, message):
        self._reset_verdict()
        self.status.setText("Falha na análise manual.")
        self.log.appendPlainText(message)
        self._finish()
        self.resume_button.setEnabled(True)

    def resume_live(self):
        if self._job is None and self.camera.state == "live":
            self._frozen = False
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

    def toggle_camera(self):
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
        self.camera.discover()

    def _camera_candidate(self, index, backend, resolution):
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
        if not self._frozen and self._job is None:
            self.status.setText(message)
        self.camera_status.setText(message)

    def _camera_state(self, state):
        selecting = state in ("discovering", "handoff", "canceling")
        self.pages.setCurrentIndex(1 if selecting else 0)
        self.brand_status.setText("CÂMERA · CONECTANDO" if state == "live" else
                                  "MODO OFFLINE" if state == "idle" else "CÂMERA · " + {
                                      "discovering": "BUSCA", "handoff": "CONECTANDO",
                                      "canceling": "LIBERANDO", "stopping": "PARANDO",
                                      "stop_error": "ERRO",
                                  }.get(state, ""))
        self.buttons[0].setEnabled(state == "idle" and self._job is None)
        self.buttons[-1].setEnabled(state == "idle" and self._job is None)
        self.buttons[1].setEnabled(state in ("idle", "live") and self._job is None)
        self.buttons[1].setText("Parar câmera" if state == "live" else "Selecionar câmera")
        self.camera_back.setEnabled(state in ("discovering", "handoff"))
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
        if self.pages.currentWidget() is self.f2_page:
            if self._f2_session is None:
                self.f2_page.update_live_snapshot(snapshot)
            else:
                self._submit_f2_frame(snapshot)
        if self._frozen:
            return
        if snapshot.estado != "conectada":
            had_frame = self._frame is not None
            self._frame = None
            if not self.main_image._source.isNull():
                self.main_image.set_image(None)
            if had_frame:
                self._sync_engineering_actions()
        elif snapshot.frame is not None:
            first_frame = self._frame is None
            self._frame = snapshot.frame
            if self.pages.currentWidget() is self.dashboard:
                self.main_image.set_image(qimage_from_bgr(snapshot.frame))
            if first_frame:
                self._sync_engineering_actions()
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
        return bar

    def _toolbar(self):
        card = QFrame()
        card.setObjectName("toolbarCard")
        self.toolbar_grid = QGridLayout(card)
        self.toolbar_grid.setContentsMargins(7, 5, 7, 5)
        self.toolbar_grid.setSpacing(5)
        actions = (
            ("Abrir imagem", "image", self.open_image),
            ("Selecionar câmera", "camera", self.toggle_camera),
            ("Selecionar LEDs", "target", self.open_roi_editor),
            ("Carregar LEDs", "layers", self.open_projects),
            ("Configurações", "debug", self.open_settings),
            ("Produção F2", "play", self.open_f2),
            ("Analisar", "inspection", self.analyze),
            ("Limpar", "refresh", self.clear_image),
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
        self.verdict = QLabel("SEM ANÁLISE")
        self.verdict.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.verdict.setStyleSheet(verdict_style("NA"))
        self.verdict.setWordWrap(True)
        layout.addWidget(self.verdict)
        self.resume_button = QPushButton("Retomar câmera")
        self.resume_button.clicked.connect(self.resume_live)
        self.resume_button.hide()
        layout.addWidget(self.resume_button)
        self.details = QLabel("Imagem: —\nResolução: —\nLEDs analisados: —\nConfiança: —\nTempo de análise: —")
        self.details.setWordWrap(True)
        self.details.setObjectName("expertsHint")
        layout.addWidget(self.details)
        note = QLabel("Engenharia: resultados manuais não registram produção. Salvamento explícito em Carregar LEDs.")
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
        self.buttons[-1].setEnabled(idle)
        self._sync_engineering_actions()

    @Slot(object)
    def _loaded(self, result):
        path, width, height, frame, image, channel, heatmap = result
        self._frame = frame
        self._offline_views = (channel, heatmap)
        self._source_details = f"Imagem: {Path(path).name}\nResolução: {width} × {height}\nLEDs analisados: —\nConfiança: —\nTempo de análise: —"
        self._frozen = False
        self._reset_verdict()
        self.status.setText("Imagem offline carregada · sem julgamento")
        self.log.appendPlainText(f"Imagem carregada: {Path(path).name} ({width} × {height})")
        self._finish()

    @Slot(str)
    def _failed(self, message):
        self.status.setText("Falha ao carregar imagem.")
        self.log.appendPlainText(message)
        self._finish()

    def clear_image(self):
        if self._job is not None or self.camera.state != "idle":
            return
        self._frame = None
        self._offline_views = None
        self._source_details = "Imagem: —\nResolução: —"
        self._reset_verdict()
        self.main_image.set_image(None)
        self._sync_engineering_actions()
        self.details.setText("Imagem: —\nResolução: —\nLEDs analisados: —\nConfiança: —\nTempo de análise: —")
        self.status.setText("Modo offline · imagem removida")
        self.log.appendPlainText("Imagem removida da visualização.")

    def closeEvent(self, event):  # noqa: N802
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
        if self._job is not None or self._pool.activeThreadCount():
            self.status.setText("Carregamento em andamento. Feche após a conclusão.")
            event.ignore()
            return
        super().closeEvent(event)


def run(argv=None) -> int:
    app = QApplication(argv or [])
    app.setApplicationName(BRAND_NAME)
    app.setWindowIcon(odin_icon("mark", 32))
    window = MainWindow()
    window.showMaximized()
    return app.exec()
