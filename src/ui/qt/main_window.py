"""Etapa 1: interface Qt real para validação visual e imagens offline.

A tela não inicia câmera, não executa julgamento nem grava projetos.
A integração dos controladores produtivos pertence às etapas seguintes.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, Slot
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QMainWindow, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from src.core.visual_renderer import criar_heatmap_intensidade, criar_imagem_canal_v
from src.infra.image_io import carregar_imagem_opencv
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

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(8, 5, 8, 8)
        layout.setSpacing(7)
        layout.addWidget(self._header())
        layout.addWidget(self._toolbar())

        self.status = QLabel("VALIDAÇÃO VISUAL QT · modo offline · nenhuma câmera iniciada")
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
        label = QLabel("MODO OFFLINE")
        label.setObjectName("expertsNetwork")
        row.addWidget(label)
        return bar

    def _toolbar(self):
        card = QFrame()
        card.setObjectName("toolbarCard")
        self.toolbar_grid = QGridLayout(card)
        self.toolbar_grid.setContentsMargins(7, 5, 7, 5)
        self.toolbar_grid.setSpacing(5)
        actions = (
            ("Abrir imagem", "image", self.open_image),
            ("Selecionar câmera", "camera", None),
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
        if self._job is not None:
            return
        self.buttons[0].setEnabled(False)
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
        if self._job is not None:
            return
        for card in (self.main_image, self.channel, self.heatmap):
            card.set_image(None)
        self.details.setText("Imagem: —\nResolução: —\nLEDs analisados: —\nConfiança: —\nTempo de análise: —")
        self.status.setText("Modo offline · imagem removida")
        self.log.appendPlainText("Imagem removida da visualização.")

    def closeEvent(self, event):  # noqa: N802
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
