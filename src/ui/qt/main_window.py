"""Interface Qt LED: imagens offline e câmera ao vivo, sem julgamento produtivo."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, Slot
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QMainWindow, QPlainTextEdit, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from src.core.visual_renderer import criar_heatmap_intensidade, criar_imagem_canal_v
from src.infra.image_io import carregar_imagem_opencv
from src.ui.qt.camera_controller import CameraController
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
                self.path, width, height, qimage_from_bgr(frame),
                qimage_from_bgr(criar_imagem_canal_v(frame)),
                qimage_from_bgr(criar_heatmap_intensidade(frame)),
            )
        except Exception as exc:
            self.signals.failed.emit(str(exc))
            return
        self.signals.loaded.emit(result)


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
        self._toolbar_columns = 0
        self.camera = CameraController(self._pool, self)
        self._camera_cards = {}
        self._closing = False
        self._live_started = False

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
        self.mask = ImageCard("MÁSCARA / ROI", "Editor ainda não migrado", "target")
        self.roi = ImageCard("ROI AMPLIADO", "Editor ainda não migrado", "inspection")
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
        self.camera.state_changed.connect(self._camera_state)
        self.camera.status_changed.connect(self._camera_status)
        self.camera.candidate_found.connect(self._camera_candidate)
        self.camera.preview_changed.connect(self._camera_preview)
        self.camera.snapshot_changed.connect(self._camera_snapshot)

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
            for card in (self.main_image, self.channel, self.heatmap):
                card.set_image(None)
            self.details.setText("Aguardando primeiro frame real…")
            self.log.appendPlainText(f"Câmera {self.camera.index} selecionada.")
        if state in ("stopping", "stop_error"):
            self.main_image.set_image(None)
        if state == "idle":
            if self._live_started:
                self.details.setText("Imagem: —\nResolução: —\nLEDs analisados: —\nConfiança: —\nTempo de análise: —")
                self._live_started = False
            if self._closing:
                self.close()

    def _camera_snapshot(self, snapshot):
        if snapshot.frame is not None:
            self.main_image.set_image(qimage_from_bgr(snapshot.frame))
        elif snapshot.estado in ("desconectada", "parada") and not self.main_image._source.isNull():
            self.main_image.set_image(None)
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
            ("Selecionar LEDs", "target", None),
            ("Carregar LEDs", "layers", None),
            ("Configurações", "debug", None),
            ("Produção F2", "play", None),
            ("Analisar", "inspection", None),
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
        verdict = QLabel("SEM ANÁLISE")
        verdict.setAlignment(Qt.AlignmentFlag.AlignCenter)
        verdict.setStyleSheet(verdict_style("NA"))
        verdict.setWordWrap(True)
        layout.addWidget(verdict)
        self.details = QLabel("Imagem: —\nResolução: —\nLEDs analisados: —\nConfiança: —\nTempo de análise: —")
        self.details.setWordWrap(True)
        self.details.setObjectName("expertsHint")
        layout.addWidget(self.details)
        note = QLabel("Apenas visualização óptica. O julgamento industrial não está conectado nesta etapa.")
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
        self.status.setText("Carregando imagem offline…")
        job = _LoadImage(path)
        job.signals.loaded.connect(self._loaded)
        job.signals.failed.connect(self._failed)
        self._job = job
        self._pool.start(job)

    def _finish(self):
        self._job = None
        self.buttons[0].setEnabled(True)
        self.buttons[1].setEnabled(True)
        self.buttons[-1].setEnabled(True)

    @Slot(object)
    def _loaded(self, result):
        path, width, height, image, channel, heatmap = result
        self.main_image.set_image(image)
        self.channel.set_image(channel)
        self.heatmap.set_image(heatmap)
        self.details.setText(f"Imagem: {Path(path).name}\nResolução: {width} × {height}\nLEDs analisados: —\nConfiança: —\nTempo de análise: —")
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
        for card in (self.main_image, self.channel, self.heatmap):
            card.set_image(None)
        self.details.setText("Imagem: —\nResolução: —\nLEDs analisados: —\nConfiança: —\nTempo de análise: —")
        self.status.setText("Modo offline · imagem removida")
        self.log.appendPlainText("Imagem removida da visualização.")

    def closeEvent(self, event):  # noqa: N802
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
