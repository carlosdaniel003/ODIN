"""Internal Qt pages for project inspection and ROI draft editing."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QFrame, QGraphicsItem, QGraphicsScene, QGraphicsView, QHBoxLayout,
    QLabel, QListWidget, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from src.core.roi_geometry import pontos_segmento, roi_dentro_imagem
from src.models.led_selection import LedSelection
from src.ui.qt.engineering import validate_geometry


def page_heading(layout, title, back):
    row = QHBoxLayout()
    label = QLabel(title)
    label.setObjectName("imageHeading")
    row.addWidget(label, 1)
    button = QPushButton("Voltar")
    button.clicked.connect(back)
    row.addWidget(button)
    layout.addLayout(row)


class ProjectPage(QWidget):
    chosen = Signal(object)
    back = Signal()

    def __init__(self, session):
        super().__init__()
        self.session = session
        self.current = None
        layout = QVBoxLayout(self)
        page_heading(layout, "PROJETOS LED · SOMENTE LEITURA", self.back.emit)
        self.selector = QComboBox()
        self.selector.currentTextChanged.connect(self._load)
        layout.addWidget(self.selector)
        self.info = QLabel()
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        self.refs = QListWidget()
        layout.addWidget(self.refs, 1)
        self.confirm = QPushButton("Usar projeto nesta sessão")
        self.confirm.setObjectName("primaryAction")
        self.confirm.clicked.connect(self._choose)
        layout.addWidget(self.confirm)

    def refresh(self):
        self.selector.blockSignals(True)
        self.selector.clear()
        try:
            names = self.session.projects()
            self.selector.addItems(names)
            index = self.selector.findText(self.session.draft.name)
            if index >= 0:
                self.selector.setCurrentIndex(index)
            self.selector.blockSignals(False)
            self._load(self.selector.currentText())
        except Exception as exc:
            self.selector.blockSignals(False)
            self.current = None
            self.confirm.setEnabled(False)
            self.info.setText(str(exc))

    def _load(self, name):
        self.current = None
        self.refs.clear()
        self.confirm.setEnabled(False)
        if not name:
            self.info.setText("Nenhum projeto LED cadastrado. A criação definitiva será migrada na próxima parte.")
            return
        try:
            draft = self.session.read_project(name)
            size = draft.resolution
            self.info.setText(
                f"{draft.name} · {len(draft.rois)} ROIs · resolução mestre: "
                + (f"{size[0]} × {size[1]}" if size else "não cadastrada")
                + "\nO projeto salvo não será modificado."
            )
            for kind, title in (("on", "ACESO"), ("off", "APAGADO"), ("low_light", "POUCA LUZ")):
                entries = draft.references.get(kind, [])
                self.refs.addItem(f"{title}: {len(entries)} referência(s)")
                for entry in entries:
                    sample = entry["sample"]
                    scope = "global" if entry["scope"] == "global" else "projeto"
                    self.refs.addItem(f"    {scope} · {sample.get('image_path') or 'features cadastradas'}")
            self.current = draft
            self.confirm.setEnabled(True)
        except Exception as exc:
            self.info.setText(str(exc))

    def _choose(self):
        if self.current is not None:
            self.chosen.emit(self.current)


class RoiCanvas(QGraphicsView):
    image_clicked = Signal(int, int)

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setMinimumSize(200, 180)
        self.setBackgroundBrush(QColor("#02070c"))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._image = None
        self._overlays = []

    def set_image(self, image):
        self.scene().clear()
        self._overlays.clear()
        self._image = self.scene().addPixmap(QPixmap.fromImage(image))
        self.scene().setSceneRect(self._image.boundingRect())
        self._fit()

    def _fit(self):
        if self._image is not None:
            self.fitInView(self.scene().sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def mousePressEvent(self, event):  # noqa: N802
        if self._image is not None and event.button() == Qt.MouseButton.LeftButton:
            point = self.mapToScene(event.position().toPoint())
            if self.scene().sceneRect().contains(point):
                self.image_clicked.emit(int(point.x()), int(point.y()))
                return
        super().mousePressEvent(event)

    def show_rois(self, rois, selected=-1):
        for item in self._overlays:
            self.scene().removeItem(item)
        self._overlays.clear()
        for index, roi in enumerate(rois):
            color = QColor("#f5c518" if index == selected else "#39d0f4")
            pen = QPen(color, 2)
            pen.setCosmetic(True)
            if roi.eh_segmento:
                points = QPolygonF([QPointF(float(x), float(y)) for x, y in pontos_segmento(roi)])
                item = self.scene().addPolygon(points, pen)
            else:
                item = self.scene().addEllipse(
                    roi.centro_x - roi.raio, roi.centro_y - roi.raio,
                    roi.raio * 2, roi.raio * 2, pen)
            label = self.scene().addSimpleText(roi.id)
            label.setBrush(QBrush(color))
            label.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
            label.setPos(roi.centro_x, roi.centro_y)
            self._overlays.extend((item, label))


class RoiPage(QWidget):
    applied = Signal(object, object)
    back = Signal()

    def __init__(self):
        super().__init__()
        self.rois = []
        self.resolution = None
        layout = QVBoxLayout(self)
        page_heading(layout, "SELECIONAR LEDs · RASCUNHO DE SESSÃO", self.back.emit)
        row = QHBoxLayout()
        self.canvas = RoiCanvas()
        self.canvas.image_clicked.connect(self._click)
        row.addWidget(self.canvas, 3)
        panel = QFrame()
        panel.setObjectName("toolbarCard")
        controls = QVBoxLayout(panel)
        self.mode = QComboBox()
        self.mode.addItems(["Adicionar círculo", "Adicionar segmento", "Mover ROI selecionada"])
        controls.addWidget(self.mode)
        form = QFormLayout()
        self.radius = self._spin(2, 500, 15)
        self.width = self._spin(8, 2000, 48)
        self.height = self._spin(4, 2000, 14)
        self.angle = self._spin(-180, 180, 0)
        form.addRow("Raio (px)", self.radius)
        form.addRow("Largura (px)", self.width)
        form.addRow("Altura (px)", self.height)
        form.addRow("Ângulo (°)", self.angle)
        controls.addLayout(form)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._select)
        controls.addWidget(self.list, 1)
        remove = QPushButton("Remover ROI selecionada")
        remove.clicked.connect(self._remove)
        controls.addWidget(remove)
        apply = QPushButton("Aplicar à sessão")
        apply.setObjectName("primaryAction")
        apply.clicked.connect(self._apply)
        controls.addWidget(apply)
        self.status = QLabel("Clique na imagem para adicionar ou mover uma ROI. Nenhuma alteração será salva no projeto.")
        self.status.setWordWrap(True)
        controls.addWidget(self.status)
        row.addWidget(panel, 1)
        layout.addLayout(row, 1)

    @staticmethod
    def _spin(low, high, initial):
        box = QSpinBox()
        box.setRange(low, high)
        box.setValue(initial)
        return box

    def start(self, image, resolution, rois):
        self.resolution = resolution
        self.rois = [LedSelection.from_dict(roi.to_dict()) for roi in rois]
        self.canvas.set_image(image)
        self.status.setText("Clique na imagem. Alterações apenas em memória.")
        self._refresh()

    def _refresh(self, selected=-1):
        self.list.blockSignals(True)
        self.list.clear()
        for roi in self.rois:
            self.list.addItem(f"{roi.id} · {roi.tipo_roi} · ({roi.centro_x}, {roi.centro_y})")
        self.list.setCurrentRow(selected)
        self.list.blockSignals(False)
        self.canvas.show_rois(self.rois, selected)

    def _select(self, row):
        self.canvas.show_rois(self.rois, row)

    def _next_id(self):
        ids = {roi.id for roi in self.rois}
        number = 1
        while f"LED_{number:03d}" in ids:
            number += 1
        return f"LED_{number:03d}"

    def _click(self, x, y):
        if self.resolution is None:
            return
        mode = self.mode.currentIndex()
        selected = self.list.currentRow()
        if mode == 2:
            if selected < 0:
                self.status.setText("Selecione uma ROI na lista.")
                return
            roi = replace(self.rois[selected], centro_x=x, centro_y=y,
                          centro_x_normalizado=None, centro_y_normalizado=None)
        else:
            roi = LedSelection(
                self._next_id(), x, y, self.radius.value(),
                tipo_roi="segmento" if mode == 1 else "circulo",
                largura=self.width.value() if mode == 1 else None,
                altura=self.height.value() if mode == 1 else None,
                angulo=self.angle.value() if mode == 1 else 0,
            )
        if not roi_dentro_imagem(roi, *self.resolution):
            self.status.setText("ROI fora dos limites da imagem.")
            return
        if mode == 2:
            self.rois[selected] = roi
        else:
            self.rois.append(roi)
            selected = len(self.rois) - 1
        self._refresh(selected)

    def _remove(self):
        index = self.list.currentRow()
        if index >= 0:
            del self.rois[index]
            self._refresh(min(index, len(self.rois) - 1))

    def _apply(self):
        try:
            validate_geometry(self.rois, self.resolution)
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.applied.emit(list(self.rois), self.resolution)
