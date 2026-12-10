"""Internal Qt pages for project inspection and ROI draft editing."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QImageReader, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QFrame, QGraphicsItem, QGraphicsScene, QGraphicsView, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget, QInputDialog,
)

from src.core.roi_geometry import pontos_segmento, roi_dentro_imagem
from src.models.led_selection import LedSelection
from src.ui.qt.engineering import validate_geometry
from src.platform.freeform_segment_roi import criar_segmento_livre_por_pontos
from src.platform.led_project_preview_store import localizar_arquivo_preview_projeto_led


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
    saved = Signal(object)
    back = Signal()

    def __init__(self, session):
        super().__init__()
        self.session = session
        self.current = None
        layout = QVBoxLayout(self)
        page_heading(layout, "PROJETOS LED", self.back.emit)
        self.selector = QComboBox()
        self.selector.currentTextChanged.connect(self._load)
        layout.addWidget(self.selector)
        self.info = QLabel()
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        content = QHBoxLayout()
        preview_panel = QFrame()
        preview_panel.setObjectName("imageCard")
        preview_layout = QVBoxLayout(preview_panel)
        preview_title = QLabel("PREVIEW DO PROJETO")
        preview_title.setObjectName("imageHeading")
        preview_layout.addWidget(preview_title)
        self.preview = RoiCanvas()
        self.preview.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.preview.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        preview_layout.addWidget(self.preview, 1)
        self.preview_status = QLabel("Selecione um projeto.")
        self.preview_status.setObjectName("hint")
        self.preview_status.setWordWrap(True)
        preview_layout.addWidget(self.preview_status)
        content.addWidget(preview_panel, 3)
        self.refs = QListWidget()
        content.addWidget(self.refs, 2)
        layout.addLayout(content, 1)
        self.confirm = QPushButton("Usar projeto nesta sessão")
        self.confirm.setObjectName("primaryAction")
        self.confirm.clicked.connect(self._choose)
        layout.addWidget(self.confirm)
        management = QHBoxLayout()
        for label, callback in (("Renomear", self._rename),
                                ("Subir", lambda: self._move(-1)),
                                ("Descer", lambda: self._move(1))):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, fn=callback: fn())
            management.addWidget(button)
        layout.addLayout(management)
        self.save_name = QLineEdit()
        self.save_name.setPlaceholderText("Nome de um novo projeto")
        layout.addWidget(self.save_name)
        row = QHBoxLayout()
        save = QPushButton("Salvar rascunho no projeto atual")
        save.clicked.connect(lambda: self._save(False))
        row.addWidget(save)
        save_as = QPushButton("Salvar como novo projeto")
        save_as.clicked.connect(lambda: self._save(True))
        row.addWidget(save_as)
        layout.addLayout(row)
        self.save_status = QLabel("")
        self.save_status.setWordWrap(True)
        layout.addWidget(self.save_status)

    def _rename(self):
        old = self.selector.currentText()
        if not old:
            return
        name, ok = QInputDialog.getText(self, "Renomear projeto", "Novo nome:", text=old)
        if not ok:
            return
        try:
            new = self.session.rename_project(old, name)
        except Exception as exc:
            self.save_status.setText(str(exc))
            return
        self.refresh()
        self.selector.setCurrentText(new)
        self.save_status.setText("Projeto renomeado.")

    def _move(self, delta):
        name = self.selector.currentText()
        if not name:
            return
        try:
            self.session.move_project(name, delta)
        except Exception as exc:
            self.save_status.setText(str(exc))
            return
        self.refresh()
        self.selector.setCurrentText(name)

    def _save(self, new):
        name = self.save_name.text() if new else self.session.draft.name
        if not name.strip():
            self.save_status.setText("Informe um nome ou carregue um projeto existente.")
            return
        if QMessageBox.question(self, "Salvar projeto", f"Gravar as ROIs do rascunho em {name}?") != QMessageBox.StandardButton.Yes:
            return
        try:
            draft = self.session.save_project(name, new=new)
        except Exception as exc:
            self.save_status.setText(str(exc))
            return
        self.save_status.setText("Projeto salvo.")
        self.saved.emit(draft)

    def refresh(self):
        self.save_status.setText(f"Rascunho atual: {self.session.draft.name or 'sem nome'} · {len(self.session.draft.rois)} ROIs")
        self.save_name.clear()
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
            self.preview.clear_image()
            self.preview_status.setText("Não foi possível carregar os projetos.")
            self.info.setText(str(exc))

    def _load_preview(self, draft):
        try:
            path = localizar_arquivo_preview_projeto_led(self.session.repository, draft.name)
            if path is None:
                self.preview_status.setText("Sem imagem real cadastrada ou arquivo indisponível.")
                return
            reader = QImageReader(str(path))
            image = reader.read()
            if image.isNull():
                self.preview_status.setText("Não foi possível ler a foto cadastrada.")
                return
            self.preview.set_image(image)
            size = (image.width(), image.height())
            if draft.resolution is not None and draft.resolution != size:
                self.preview_status.setText("Foto real salva · resolução incompatível; ROIs ocultadas.")
                return
            self.preview.show_rois(draft.rois, color_override="#FACC15")
            self.preview_status.setText("Imagem real salva · amarelo: ROIs cadastradas")
        except Exception as exc:
            self.preview.clear_image()
            self.preview_status.setText(f"Preview indisponível: {exc}")

    def _load(self, name):
        self.current = None
        self.refs.clear()
        self.preview.clear_image()
        self.preview_status.setText("Selecione um projeto.")
        self.confirm.setEnabled(False)
        if not name:
            self.info.setText("Nenhum projeto LED cadastrado. Desenhe ROIs e use Salvar como novo projeto.")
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
            self._load_preview(draft)
        except Exception as exc:
            self.info.setText(str(exc))
            self.preview_status.setText("Projeto indisponível.")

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
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self._zoom = 1.0
        self._pan_start = None
        self._image = None
        self._overlays = []

    def set_image(self, image):
        self.scene().clear()
        self._overlays.clear()
        self._image = self.scene().addPixmap(QPixmap.fromImage(image))
        self.scene().setSceneRect(self._image.boundingRect())
        self.reset_zoom()

    def clear_image(self):
        self.scene().clear()
        self._image = None
        self._overlays.clear()

    def reset_zoom(self):
        self._zoom = 1.0
        self._fit()

    def _fit(self):
        if self._image is not None:
            self.fitInView(self.scene().sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
            if self._zoom > 1:
                self.scale(self._zoom, self._zoom)

    def wheelEvent(self, event):  # noqa: N802
        if self._image is None:
            return super().wheelEvent(event)
        position = event.position().toPoint()
        anchor = self.mapToScene(position)
        target = min(8.0, max(1.0, self._zoom * (1.2 if event.angleDelta().y() > 0 else 1 / 1.2)))
        if target != self._zoom:
            factor = target / self._zoom
            self._zoom = target
            self.scale(factor, factor)
            delta = self.mapFromScene(anchor) - position
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() + delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() + delta.y())
        event.accept()

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._pan_start is not None:
            point = event.position().toPoint()
            delta = point - self._pan_start
            self._pan_start = point
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.MiddleButton and self._pan_start is not None:
            self._pan_start = None
            self.unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def mousePressEvent(self, event):  # noqa: N802
        if self._image is not None and event.button() == Qt.MouseButton.MiddleButton:
            self._pan_start = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if self._image is not None and event.button() == Qt.MouseButton.LeftButton:
            point = self.mapToScene(event.position().toPoint())
            if self.scene().sceneRect().contains(point):
                self.image_clicked.emit(int(point.x()), int(point.y()))
                return
        super().mousePressEvent(event)

    def show_rois(self, rois, selected=-1, draft_points=(), *, number_points=False, selected_vertex=-1, color_override=None):
        for item in self._overlays:
            self.scene().removeItem(item)
        self._overlays.clear()
        for index, roi in enumerate(rois):
            color = QColor(color_override or ("#f5c518" if index == selected else "#39d0f4"))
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
        pen = QPen(QColor("#f5c518"), 2)
        pen.setCosmetic(True)
        for i, (x, y) in enumerate(draft_points):
            self._overlays.append(self.scene().addEllipse(x - 2, y - 2, 4, 4, pen))
            if number_points:
                marker = self.scene().addSimpleText(str(i + 1))
                marker.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
                marker.setBrush(QBrush(QColor("#ffffff" if i == selected_vertex else "#f5c518")))
                marker.setPos(float(x), float(y))
                self._overlays.append(marker)
        for a, b in zip(draft_points, draft_points[1:]):
            self._overlays.append(self.scene().addLine(*a, *b, pen))


class RoiPage(QWidget):
    applied = Signal(object, object)
    back = Signal()

    def __init__(self):
        super().__init__()
        self.rois = []
        self.resolution = None
        self.points = []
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
        self.mode.addItems(["Adicionar círculo", "Adicionar segmento", "Mover ROI selecionada", "Segmento livre (vértices)"])
        self.mode.currentIndexChanged.connect(self._cancel_points)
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
        polygon = QPushButton("Fechar segmento livre")
        polygon.clicked.connect(self._finish_points)
        controls.addWidget(polygon)
        undo = QPushButton("Cancelar vértices")
        undo.clicked.connect(self._cancel_points)
        controls.addWidget(undo)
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
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(240)
        row.addWidget(scroll, 1)
        layout.addLayout(row, 1)

    @staticmethod
    def _spin(low, high, initial):
        box = QSpinBox()
        box.setRange(low, high)
        box.setValue(initial)
        return box

    def start(self, image, resolution, rois):
        self.resolution = resolution
        self.points.clear()
        self.rois = [LedSelection.from_dict(roi.to_dict()) for roi in rois]
        self.canvas.set_image(image)
        self.status.setText("Clique para editar. Roda: zoom; botão central: arrastar. Alterações apenas em memória.")
        self._refresh()

    def _refresh(self, selected=-1):
        self.list.blockSignals(True)
        self.list.clear()
        for roi in self.rois:
            self.list.addItem(f"{roi.id} · {roi.tipo_roi} · ({roi.centro_x}, {roi.centro_y})")
        self.list.setCurrentRow(selected)
        self.list.blockSignals(False)
        self.canvas.show_rois(self.rois, selected, self.points)

    def _select(self, row):
        self.canvas.show_rois(self.rois, row, self.points)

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
        if mode == 3:
            self.points.append((x, y))
            self.canvas.show_rois(self.rois, selected, self.points)
            self.status.setText(f"{len(self.points)} vértices. Feche o segmento para concluir.")
            return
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

    def _cancel_points(self, *_):
        self.points.clear()
        if hasattr(self, "list"):
            self.canvas.show_rois(self.rois, self.list.currentRow())

    def _finish_points(self):
        if self.resolution is None:
            return
        try:
            roi = criar_segmento_livre_por_pontos(self.points, self._next_id())
            if not roi_dentro_imagem(roi, *self.resolution):
                raise ValueError("Segmento fora da imagem.")
        except (ValueError, TypeError) as exc:
            self.status.setText(str(exc))
            return
        self.points.clear()
        self.rois.append(roi)
        self._refresh(len(self.rois) - 1)

    def _remove(self):
        index = self.list.currentRow()
        if index >= 0:
            del self.rois[index]
            self._refresh(min(index, len(self.rois) - 1))

    def _apply(self):
        if self.points:
            self.status.setText("Feche ou cancele o segmento livre antes de aplicar.")
            return
        try:
            validate_geometry(self.rois, self.resolution)
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.applied.emit(list(self.rois), self.resolution)
