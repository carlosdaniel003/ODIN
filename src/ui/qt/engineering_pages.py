"""Internal Qt pages for project inspection and ROI draft editing."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import replace
import math
import time

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QImageReader, QKeySequence, QPainter, QPen, QPixmap, QPolygonF, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QFormLayout, QFrame, QGraphicsItem, QGraphicsScene, QGraphicsView, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget, QInputDialog, QSizePolicy,
)

from src.core.roi_geometry import bbox_roi, ponto_dentro_roi, pontos_segmento, roi_dentro_imagem
from src.ui.qt.odin_theme import odin_icon
from src.models.led_selection import LedSelection
from src.ui.qt.engineering import validate_geometry
from src.platform.freeform_segment_roi import (
    FECHAR_SEGMENTO_DISTANCIA_CANVAS_PX, criar_segmento_livre_por_pontos,
)
from src.platform.led_project_preview_store import localizar_arquivo_preview_projeto_led
from src.platform.segment_display_roi_editor import criar_segmento_por_arrasto


def page_heading(layout, title, back):
    row = QHBoxLayout()
    label = QLabel(title)
    label.setObjectName("imageHeading")
    row.addWidget(label, 1)
    button = QPushButton("Voltar")
    button.clicked.connect(back)
    row.addWidget(button)
    layout.addLayout(row)


class ProjectList(QListWidget):
    """Keep the preview visible alongside the entire scrollable list."""
    pointer_left = Signal()

    def viewportEvent(self, event):  # noqa: N802
        if event.type() == QEvent.Type.Leave:
            self.pointer_left.emit()
        return super().viewportEvent(event)


class ProjectPage(QWidget):
    chosen = Signal(object)
    saved = Signal(object)
    back = Signal()
    CACHE_LIMIT = 4

    def __init__(self, session):
        super().__init__()
        self.session = session
        self.current = None
        self._cache = OrderedDict()
        self._preview_name = None
        self._hover_name = None
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(85)
        self._hover_timer.timeout.connect(self._show_hover)
        layout = QVBoxLayout(self)
        page_heading(layout, "CARREGAR PROJETOS", self.back.emit)

        self.save_status = QLabel()
        self.save_status.setWordWrap(True)
        self.save_status.setObjectName("hint")
        layout.addWidget(self.save_status)

        content = QHBoxLayout()
        content.setSpacing(10)
        sidebar = QFrame()
        sidebar.setObjectName("toolbarCard")
        sidebar.setMinimumWidth(200)
        sidebar.setMaximumWidth(285)
        sidebar.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        navigation = QVBoxLayout(sidebar)
        self.count = QLabel("PROJETOS")
        self.count.setObjectName("imageHeading")
        navigation.addWidget(self.count)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar projeto...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        navigation.addWidget(self.search)
        self.selector = ProjectList()
        self.selector.setMouseTracking(True)
        self.selector.viewport().setMouseTracking(True)
        self.selector.setUniformItemSizes(True)
        self.selector.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.selector.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.selector.currentItemChanged.connect(self._selection_changed)
        self.selector.itemEntered.connect(self._queue_hover)
        self.selector.pointer_left.connect(self._restore_selected)
        navigation.addWidget(self.selector, 1)
        management = QHBoxLayout()
        self.rename_button = QPushButton("Renomear")
        self.rename_button.clicked.connect(self._rename)
        management.addWidget(self.rename_button, 1)
        self.up_button = QPushButton("↑")
        self.up_button.setToolTip("Subir projeto")
        self.up_button.clicked.connect(lambda: self._move(-1))
        management.addWidget(self.up_button)
        self.down_button = QPushButton("↓")
        self.down_button.setToolTip("Descer projeto")
        self.down_button.clicked.connect(lambda: self._move(1))
        management.addWidget(self.down_button)
        navigation.addLayout(management)
        self.new_button = QPushButton("Novo projeto")
        self.new_button.setObjectName("primaryAction")
        self.new_button.clicked.connect(self._new_project)
        navigation.addWidget(self.new_button)
        content.addWidget(sidebar)

        preview_panel = QFrame()
        preview_panel.setObjectName("imageCard")
        preview_layout = QVBoxLayout(preview_panel)
        self.preview_title = QLabel("PREVIEW DO PROJETO")
        self.preview_title.setObjectName("imageHeading")
        self.preview_title.setWordWrap(True)
        preview_layout.addWidget(self.preview_title)
        self.preview = RoiCanvas()
        self.preview.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.preview.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        preview_layout.addWidget(self.preview, 1)
        self.preview_status = QLabel("Passe o mouse sobre um projeto.")
        self.preview_status.setObjectName("hint")
        self.preview_status.setWordWrap(True)
        preview_layout.addWidget(self.preview_status)
        self.info = QLabel()
        self.info.setWordWrap(True)
        preview_layout.addWidget(self.info)
        self.refs = QLabel()
        self.refs.setWordWrap(True)
        self.refs.setObjectName("hint")
        preview_layout.addWidget(self.refs)
        content.addWidget(preview_panel, 1)
        layout.addLayout(content, 1)

        actions = QHBoxLayout()
        self.save_button = QPushButton("Salvar rascunho")
        self.save_button.clicked.connect(lambda: self._save(False))
        actions.addWidget(self.save_button)
        self.save_as_button = QPushButton("Salvar como novo")
        self.save_as_button.clicked.connect(lambda: self._save(True))
        actions.addWidget(self.save_as_button)
        actions.addStretch(1)
        self.confirm = QPushButton("Carregar projeto")
        self.confirm.setObjectName("primaryAction")
        self.confirm.clicked.connect(self._choose)
        actions.addWidget(self.confirm)
        layout.addLayout(actions)
        self._sync_actions()

    def _selected_name(self):
        item = self.selector.currentItem()
        return item.text() if item is not None and not item.isHidden() else ""

    def select_project(self, name):
        items = self.selector.findItems(name, Qt.MatchFlag.MatchExactly)
        if items and not items[0].isHidden():
            self.selector.setCurrentItem(items[0])
            return True
        return False

    def _sync_actions(self):
        name = self._selected_name()
        self.confirm.setEnabled(self.current is not None and bool(name))
        self.confirm.setText("Carregar projeto")
        self.confirm.setToolTip(f"Carregar {name}" if name else "Selecione um projeto")
        self.rename_button.setEnabled(bool(name))
        row = self.selector.currentRow()
        self.up_button.setEnabled(bool(name) and row > 0 and not self.search.text())
        self.down_button.setEnabled(bool(name) and 0 <= row < self.selector.count()-1 and not self.search.text())
        has_rois = bool(self.session.draft.rois) and self.session.draft.resolution is not None
        self.save_button.setEnabled(has_rois and bool(self.session.draft.name))
        self.save_as_button.setEnabled(has_rois)

    def _rename(self):
        old = self._selected_name()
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
        self.refresh(preferred=new)
        self.save_status.setText("Projeto renomeado.")

    def _move(self, delta):
        name = self._selected_name()
        if not name or self.search.text():
            return
        try:
            self.session.move_project(name, delta)
        except Exception as exc:
            self.save_status.setText(str(exc))
            return
        self.refresh(preferred=name)

    def _new_project(self):
        name, ok = QInputDialog.getText(
            self, "Novo projeto", "Nome do projeto vazio (sem copiar máscaras):")
        if not ok:
            return
        try:
            draft = self.session.create_project(name)
        except Exception as exc:
            self.save_status.setText(str(exc))
            return
        self.refresh(preferred=draft.name)
        self.save_status.setText(f"{draft.name} criado. Carregue-o para iniciar a parametrização.")
        # A criação não troca o projeto em uso. Carregar é uma ação separada.

    def _save(self, new):
        name = self.session.draft.name
        if new:
            name, ok = QInputDialog.getText(self, "Salvar como novo", "Nome do novo projeto:")
            if not ok:
                return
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
        self._cache.clear()
        self.save_status.setText("Projeto salvo.")
        self.saved.emit(draft)

    def refresh(self, preferred=None):
        self._hover_timer.stop()
        self._hover_name = None
        self._cache.clear()
        self._preview_name = None
        self.current = None
        self.save_status.setText(f"Rascunho atual: {self.session.draft.name or 'sem nome'} · {len(self.session.draft.rois)} ROIs")
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.selector.blockSignals(True)
        self.selector.clear()
        try:
            names = self.session.projects()
            self.selector.addItems(names)
            for index in range(self.selector.count()):
                item = self.selector.item(index)
                item.setToolTip(item.text())
            if not self.select_project(preferred or self.session.draft.name) and names:
                self.selector.setCurrentRow(0)
            self.count.setText(f"PROJETOS · {len(names)}")
        except Exception as exc:
            self.save_status.setText(str(exc))
        finally:
            self.selector.blockSignals(False)
        self._selection_changed()

    def _filter(self, text):
        query = text.strip().casefold()
        self.selector.blockSignals(True)
        visible = []
        for index in range(self.selector.count()):
            item = self.selector.item(index)
            match = query in item.text().casefold()
            item.setHidden(not match)
            if match:
                visible.append(item)
        if not self._selected_name():
            if visible:
                self.selector.setCurrentItem(visible[0])
            else:
                self.selector.setCurrentRow(-1)
        self.selector.blockSignals(False)
        self.count.setText(f"PROJETOS · {len(visible)}/{self.selector.count()}")
        self._selection_changed()

    def _queue_hover(self, item):
        name = item.text()
        if item.isHidden():
            return
        if name == self._hover_name and self._hover_timer.isActive():
            return
        self._hover_name = name
        self._hover_timer.start()

    def _show_hover(self):
        if self._hover_name:
            self._display(self._hover_name)

    def _restore_selected(self):
        self._hover_timer.stop()
        self._hover_name = None
        self._display(self._selected_name())

    def hideEvent(self, event):  # noqa: N802
        self._hover_timer.stop()
        self._hover_name = None
        super().hideEvent(event)

    def _selection_changed(self, *_):
        self._hover_timer.stop()
        self._hover_name = None
        self.current = self._display(self._selected_name(), force=True)
        self._sync_actions()

    def _get_preview(self, name):
        # Load lazily, cache only a few real images. Hover never writes config.
        if name in self._cache:
            self._cache.move_to_end(name)
            return self._cache[name]
        draft = self.session.read_project(name)
        path = localizar_arquivo_preview_projeto_led(self.session.repository, draft.name)
        image = QImageReader(str(path)).read() if path is not None else None
        result = draft, image
        self._cache[name] = result
        while len(self._cache) > self.CACHE_LIMIT:
            self._cache.popitem(last=False)
        return result

    def _display(self, name, *, force=False):
        if not force and name == self._preview_name:
            return self._cache[name][0] if name in self._cache else None
        self._preview_name = name
        self.preview.clear_image()
        self.refs.clear()
        self.refs.setToolTip("")
        selected = self._selected_name()
        if not name:
            self.preview_title.setText("PREVIEW DO PROJETO")
            self.info.setText("Nenhum projeto correspondente. Use Novo projeto para criar um.")
            self.preview_status.setText("Sem imagem.")
            return None
        self.preview_title.setText(f"{name} · " + ("SELECIONADO" if name == selected else f"PRÉVIA · selecionado: {selected or '—'}"))
        try:
            draft, image = self._get_preview(name)
            size = draft.resolution
            self.info.setText(f"{len(draft.rois)} ROIs · Resolução mestre: " +
                              (f"{size[0]} × {size[1]}" if size else "não cadastrada"))
            summary, details = [], []
            for kind, title in (("on", "ACESO"), ("off", "APAGADO"), ("low_light", "POUCA LUZ")):
                entries = draft.references.get(kind, [])
                summary.append(f"{title}: {len(entries)}")
                for entry in entries:
                    sample = entry["sample"]
                    details.append(f"{title} · {entry['scope']} · {sample.get('image_path') or 'features cadastradas'}")
            self.refs.setText("Referências · " + " | ".join(summary))
            self.refs.setToolTip("\n".join(details))
            if image is None:
                self.preview_status.setText("Sem imagem real cadastrada ou arquivo indisponível.")
            elif image.isNull():
                self.preview_status.setText("Não foi possível ler a foto cadastrada.")
            else:
                self.preview.set_image(image)
                if size is not None and size != (image.width(), image.height()):
                    self.preview_status.setText("Foto real salva · resolução incompatível; ROIs ocultadas.")
                else:
                    self.preview.show_rois(draft.rois, color_override="#FACC15")
                    self.preview_status.setText("Imagem real salva · amarelo: ROIs cadastradas")
            return draft
        except Exception as exc:
            self.info.setText(str(exc))
            self.preview_status.setText("Projeto indisponível.")
            return None

    def _choose(self):
        name = self._selected_name()
        if not name:
            return
        try:
            # Re-read on confirmation rather than promoting a hover cache.
            draft = self.session.read_project(name)
        except Exception as exc:
            self.save_status.setText(str(exc))
            return
        self.chosen.emit(draft)


class RoiCanvas(QGraphicsView):
    image_clicked = Signal(int, int)
    image_hovered = Signal(int, int)
    image_left = Signal()
    drag_started = Signal(int, int)
    drag_moved = Signal(int, int)
    drag_finished = Signal()
    resize_requested = Signal(int)
    rotation_started = Signal(float, float)
    rotation_moved = Signal(float, float)
    rotation_finished = Signal()

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setMinimumSize(200, 180)
        self.setBackgroundBrush(QColor("#02070c"))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self._zoom = 1.0
        self._pan_start = None
        self.drag_enabled = False
        self.resize_enabled = False
        self._dragging = False
        self._rotating = False
        self._rotation_handle = None
        self._rotation_pixmap = None
        self._rotation_roi = None
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self._image = None
        self._overlays = []
        self._segment_preview_item = None

    def set_image(self, image):
        self._segment_preview_item = None
        self._rotation_handle = None
        self._rotation_roi = None
        self._rotating = False
        self._dragging = False
        self.scene().clear()
        self._overlays.clear()
        self._image = self.scene().addPixmap(QPixmap.fromImage(image))
        self.scene().setSceneRect(self._image.boundingRect())
        self.reset_zoom()

    def clear_image(self):
        self._segment_preview_item = None
        self._rotation_handle = None
        self._rotation_roi = None
        self._rotating = False
        self._dragging = False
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
            self._position_rotation_handle()

    def wheelEvent(self, event):  # noqa: N802
        if self._image is None:
            return super().wheelEvent(event)
        delta = event.angleDelta().y()
        if self._rotating:
            event.accept()
            return
        if self.resize_enabled and self.drag_enabled and not (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            if delta:
                self.resize_requested.emit(1 if delta > 0 else -1)
            event.accept()
            return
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
            self._position_rotation_handle()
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
        if self._image is not None:
            point = self.mapToScene(event.position().toPoint())
            if self._rotating:
                self.rotation_moved.emit(point.x(), point.y())
                event.accept()
                return
            if self._dragging:
                self.drag_moved.emit(round(point.x()), round(point.y()))
            if self.scene().sceneRect().contains(point):
                self.image_hovered.emit(int(point.x()), int(point.y()))
            else:
                self.image_left.emit()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self.image_left.emit()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.MiddleButton and self._pan_start is not None:
            self._pan_start = None
            self.unsetCursor()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._rotating:
            self._rotating = False
            point = self.mapToScene(event.position().toPoint())
            self.rotation_moved.emit(point.x(), point.y())
            self.rotation_finished.emit()
            self.unsetCursor()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            point = self.mapToScene(event.position().toPoint())
            self.drag_moved.emit(round(point.x()), round(point.y()))
            self.drag_finished.emit()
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
            position = event.position().toPoint()
            point = self.mapToScene(position)
            if self._rotation_handle is not None and self.itemAt(position) is self._rotation_handle:
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                self._rotating = True
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.rotation_started.emit(point.x(), point.y())
                event.accept()
                return
            if self.scene().sceneRect().contains(point):
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                if self.drag_enabled:
                    self._dragging = True
                    self.drag_started.emit(round(point.x()), round(point.y()))
                else:
                    self.image_clicked.emit(int(point.x()), int(point.y()))
                event.accept()
                return
        super().mousePressEvent(event)

    def set_segment_preview(self, roi=None, *, valid=True):
        """One transient polygon; update its geometry without rebuilding ROIs."""
        if roi is None:
            if self._segment_preview_item is not None:
                self.scene().removeItem(self._segment_preview_item)
                self._segment_preview_item = None
            return
        points = QPolygonF([QPointF(float(x), float(y)) for x, y in pontos_segmento(roi)])
        pen = QPen(QColor("#FACC15" if valid else "#EF4444"), 2, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        if self._segment_preview_item is None:
            self._segment_preview_item = self.scene().addPolygon(points, pen)
            self._segment_preview_item.setZValue(10)
        else:
            self._segment_preview_item.setPolygon(points)
            self._segment_preview_item.setPen(pen)

    def _position_rotation_handle(self):
        if self._rotation_handle is None or self._rotation_roi is None:
            return
        x1, y1, x2, y2 = bbox_roi(self._rotation_roi)
        center_x = (x1 + x2) / 2
        top = self.mapFromScene(QPointF(center_x, y1))
        bottom = self.mapFromScene(QPointF(center_x, y2))
        # Fixed screen-pixel spacing. Prefer above, or below near the top edge.
        position = top if top.y() >= 38 else bottom
        offset = -21 if position == top and top.y() >= 38 else 21
        position.setY(position.y() + offset)
        # Keep the complete control inside the viewport while its ROI is visible.
        position.setX(max(15, min(self.viewport().width() - 15, position.x())))
        position.setY(max(15, min(self.viewport().height() - 15, position.y())))
        self._rotation_handle.setPos(self.mapToScene(position))

    def set_rotation_handle(self, roi=None):
        self._rotation_roi = roi
        if roi is None or not roi.eh_segmento or self._image is None:
            if self._rotation_handle is not None:
                self.scene().removeItem(self._rotation_handle)
                self._rotation_handle = None
            return
        if self._rotation_pixmap is None:
            pixmap = QPixmap(30, 30)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor("#FACC15"), 1.5))
            painter.setBrush(QColor("#0B1728"))
            painter.drawEllipse(QRectF(1, 1, 28, 28))
            painter.drawPixmap(5, 5, odin_icon("refresh", 20, accent="#FACC15").pixmap(20, 20))
            painter.end()
            self._rotation_pixmap = pixmap
        if self._rotation_handle is None:
            self._rotation_handle = self.scene().addPixmap(self._rotation_pixmap)
            self._rotation_handle.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
            self._rotation_handle.setOffset(-15, -15)
            self._rotation_handle.setZValue(20)
            self._rotation_handle.setToolTip("Clique e arraste para rotacionar a máscara")
            self._rotation_handle.setCursor(Qt.CursorShape.OpenHandCursor)
        self._position_rotation_handle()

    def show_rois(self, rois, selected=-1, draft_points=(), *, number_points=False, selected_vertex=-1, color_override=None, closed=False):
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
            marker_pen = QPen(QColor("#22C55E"), 3) if i == 0 and len(draft_points) >= 3 else pen
            marker_pen.setCosmetic(True)
            self._overlays.append(self.scene().addEllipse(x - 2, y - 2, 4, 4, marker_pen))
            if number_points:
                marker = self.scene().addSimpleText(str(i + 1))
                marker.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
                marker.setBrush(QBrush(QColor("#ffffff" if i == selected_vertex else "#f5c518")))
                marker.setPos(float(x), float(y))
                self._overlays.append(marker)
        for a, b in zip(draft_points, draft_points[1:]):
            self._overlays.append(self.scene().addLine(*a, *b, pen))
        if closed and len(draft_points) >= 3:
            self._overlays.append(self.scene().addLine(*draft_points[-1], *draft_points[0], pen))


class RoiModeBar(QWidget):
    """Icon-based exclusive mode picker, preserving the editor's index contract."""
    currentIndexChanged = Signal(int)

    def __init__(self):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for index, symbol, title in ((0, "circle", "Círculo"), (2, "move", "Selecionar / mover"),
                                     (1, "segment", "Segmento"), (3, "polygon", "Ponto a ponto")):
            button = QPushButton(odin_icon(symbol, 22), "")
            button.setCheckable(True)
            button.setObjectName("roiTool")
            button.setToolTip(title)
            button.setAccessibleName(title)
            button.setMinimumHeight(40)
            self.group.addButton(button, index)
            layout.addWidget(button)
        self.group.button(0).setChecked(True)
        self.group.idToggled.connect(self._changed)

    def _changed(self, index, checked):
        if checked:
            self.currentIndexChanged.emit(index)

    def currentIndex(self):
        return self.group.checkedId()

    def setCurrentIndex(self, index):
        self.group.button(index).setChecked(True)


class RoiPage(QWidget):
    applied = Signal(object, object)
    back = Signal()

    def __init__(self, *, heading="SELECIONAR LEDs · RASCUNHO DE SESSÃO", apply_text="Aplicar à sessão"):
        super().__init__()
        self.rois = []
        self.resolution = None
        self.points = []
        self._drag = None
        self._rotation = None
        self._segment_start = None
        self._segment_candidate = None
        self._last_loupe = None
        layout = QVBoxLayout(self)
        page_heading(layout, heading, self.back.emit)
        row = QHBoxLayout()
        self.canvas = RoiCanvas()
        self.canvas.image_clicked.connect(self._click)
        self.canvas.image_hovered.connect(self._update_loupe)
        self.canvas.image_left.connect(self._clear_loupe)
        self.canvas.drag_started.connect(self._drag_start)
        self.canvas.drag_moved.connect(self._drag_move)
        self.canvas.drag_finished.connect(self._drag_end)
        self.canvas.resize_requested.connect(self._resize_by_wheel)
        self.canvas.rotation_started.connect(self._rotate_start)
        self.canvas.rotation_moved.connect(self._rotate_move)
        self.canvas.rotation_finished.connect(self._rotate_end)
        row.addWidget(self.canvas, 3)
        panel = QFrame()
        panel.setObjectName("toolbarCard")
        controls = QVBoxLayout(panel)
        self.tool_panel = controls
        self.mode = RoiModeBar()
        self.mode.currentIndexChanged.connect(self._mode_changed)
        controls.addWidget(self.mode)
        self.loupe = QLabel("Mira de precisão")
        self.loupe.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.loupe.setFixedSize(190, 190)
        self.loupe.setObjectName("image")
        controls.addWidget(self.loupe, alignment=Qt.AlignmentFlag.AlignHCenter)
        zoom_row = QHBoxLayout()
        zoom_row.addWidget(QLabel("Zoom da lupa"))
        self.loupe_zoom = self._spin(2, 8, 4)
        self.loupe_zoom.setSuffix("×")
        self.loupe_zoom.valueChanged.connect(self._refresh_loupe)
        zoom_row.addWidget(self.loupe_zoom)
        controls.addLayout(zoom_row)
        form = QFormLayout()
        self.radius = self._spin(2, 500, 15)
        self.width = self._spin(8, 2000, 48)
        self.height = self._spin(4, 2000, 14)
        self.angle = self._spin(-180, 180, 0)
        # Comprimento e ângulo são medidos pelo arraste, não prescritos.
        self.width.setRange(1, 100000)
        self.width.setReadOnly(True)
        self.angle.setReadOnly(True)
        form.addRow("Raio (px)", self.radius)
        form.addRow("Comprimento (px)", self.width)
        form.addRow("Espessura (px)", self.height)
        form.addRow("Ângulo (°)", self.angle)
        controls.addLayout(form)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._select)
        controls.addWidget(self.list, 1)
        remove = QPushButton("Remover ROI selecionada")
        remove.clicked.connect(self._remove)
        controls.addWidget(remove)
        self.apply_button = QPushButton(apply_text)
        self.apply_button.setObjectName("primaryAction")
        self.apply_button.clicked.connect(self._apply)
        controls.addWidget(self.apply_button)
        self.status = QLabel("Selecionar/mover: arraste a máscara; roda: tamanho. Ctrl+roda: zoom da imagem. Ponto a ponto: clique no primeiro vértice para fechar; ESC cancela.")
        self.status.setWordWrap(True)
        controls.addWidget(self.status)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(240)
        row.addWidget(scroll, 1)
        layout.addLayout(row, 1)
        self._delete_shortcuts = []
        for key in ("Backspace", "Delete"):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(self._delete_or_undo)
            self._delete_shortcuts.append(shortcut)

    def _mode_changed(self, index):
        self._cancel_rotation()
        self._cancel_points()
        self._cancel_segment()
        self._drag = None
        self.canvas.drag_enabled = index in (1, 2)
        self.canvas.resize_enabled = index == 2 and self.list.currentRow() >= 0
        self._clear_loupe()
        self._show_rois(self.list.currentRow(), self.points)
        if index == 2:
            self.status.setText("Selecione uma máscara. Arraste para mover; alça amarela para girar; roda para redimensionar.")
        if index == 1:
            self.status.setText("Segmento: pressione no início, arraste até o fim e solte. A espessura é ajustável. ESC cancela.")

    def _delete_or_undo(self):
        if self._segment_start is not None:
            self._cancel_segment()
        elif self.points:
            self.points.pop()
            self._show_rois(self.list.currentRow(), self.points)
        else:
            self._remove()

    def _clear_loupe(self):
        self._last_loupe = None
        self.loupe.clear()
        self.loupe.setText("Mira de precisão")

    def _refresh_loupe(self, *_):
        previous = self._last_loupe
        self._last_loupe = None
        if previous is not None:
            self._update_loupe(previous[1], previous[2])

    def cancel_pending_vertices(self):
        """Return True only when ESC consumed an unfinished polygon."""
        if not self.points:
            return False
        self._cancel_points()
        self.status.setText("Desenho cancelado. Máscaras existentes preservadas.")
        return True

    def _cancel_segment(self):
        self._segment_start = None
        self._segment_candidate = None
        self.canvas._dragging = False
        self.canvas.set_segment_preview()

    def cancel_pending_drawing(self):
        if self._rotation is not None:
            self._cancel_rotation()
            self.status.setText("Rotação cancelada.")
            return True
        if self._segment_start is not None:
            self._cancel_segment()
            self._refresh_loupe()
            self.status.setText("Segmento cancelado. Máscaras existentes preservadas.")
            return True
        return self.cancel_pending_vertices()

    def _update_loupe(self, x, y):
        now = time.monotonic()
        previous = self._last_loupe
        if previous and (now - previous[0] < .035 or
                         (abs(x-previous[1]) < 3 and abs(y-previous[2]) < 3)):
            return
        if self.canvas._image is None:
            return
        source = self.canvas._image.pixmap()
        # Fixed optical magnification independent of ROI dimensions. The
        # same source pixel stays under the crosshair at every zoom level.
        scale = float(self.loupe_zoom.value())
        margin = 95 / scale
        shown = QPixmap(190, 190)
        shown.fill(QColor("#02070c"))
        painter = QPainter(shown)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        left, top = x + .5 - margin, y + .5 - margin
        x1, y1 = max(0.0, left), max(0.0, top)
        x2, y2 = min(source.width(), left+2*margin), min(source.height(), top+2*margin)
        if x2 > x1 and y2 > y1:
            painter.drawPixmap(
                QRectF((x1-left)*scale, (y1-top)*scale, (x2-x1)*scale, (y2-y1)*scale),
                source, QRectF(x1, y1, x2-x1, y2-y1))
        def project(px, py):
            return QPointF((px+.5-left)*scale, (py+.5-top)*scale)
        painter.setPen(QPen(QColor("#22C55E"), 1))
        for roi in self.rois:
            bx1, by1, bx2, by2 = bbox_roi(roi)
            if bx2 < x1 or by2 < y1 or bx1 >= x2 or by1 >= y2:
                continue
            if roi.eh_segmento:
                painter.drawPolygon(QPolygonF([project(px, py) for px, py in pontos_segmento(roi)]))
            else:
                painter.drawEllipse(project(roi.centro_x, roi.centro_y), roi.raio*scale, roi.raio*scale)
        painter.setPen(QPen(QColor("#43c7ef"), 1))
        painter.drawLine(0, 95, 189, 95)
        painter.drawLine(95, 0, 95, 189)
        painter.setPen(QPen(QColor("#FACC15"), 2))
        if self.mode.currentIndex() == 0:
            radius = self.radius.value() * scale
            painter.drawEllipse(QPointF(95, 95), radius, radius)
        elif self.mode.currentIndex() == 1 and self._segment_candidate is not None:
            candidate = self._segment_candidate
            if not roi_dentro_imagem(candidate, *self.resolution):
                painter.setPen(QPen(QColor("#EF4444"), 2))
            painter.drawPolygon(QPolygonF([project(px, py) for px, py in pontos_segmento(candidate)]))
        painter.end()
        self.loupe.setPixmap(shown)
        self._last_loupe = (now, x, y)

    def _drag_start(self, x, y):
        if self.resolution is None:
            return
        if self.mode.currentIndex() == 1:
            self._segment_start = (x, y)
            self._segment_candidate = None
            self.canvas.set_segment_preview()
            return
        if self.mode.currentIndex() != 2:
            return
        for index in range(len(self.rois)-1, -1, -1):
            roi = self.rois[index]
            if ponto_dentro_roi(roi, x, y):
                self.list.setCurrentRow(index)
                self._drag = (index, x, y, roi)
                return
        self._drag = None
        self.list.setCurrentRow(-1)
        self.status.setText("Clique e arraste uma máscara existente.")

    def _drag_move(self, x, y):
        if self._segment_start is not None:
            start_x, start_y = self._segment_start
            # A criação legada mantém a largura padrão em arrastes curtos.
            # A partir do comprimento mínimo, mede comprimento e direção reais.
            candidate = criar_segmento_por_arrasto(
                start_x, start_y, x, y, self.height.value(), self._next_id())
            self._segment_candidate = candidate
            valid = roi_dentro_imagem(candidate, *self.resolution)
            self.canvas.set_segment_preview(candidate, valid=valid)
            self.width.setValue(candidate.largura)
            self.angle.setValue(round(candidate.angulo))
            self.status.setText(
                f"{candidate.largura} × {candidate.altura} px · {candidate.angulo:.1f}°"
                if valid else "Segmento fora dos limites da imagem.")
            return
        if self._drag is None:
            return
        index, start_x, start_y, original = self._drag
        candidate = replace(original, centro_x=original.centro_x+x-start_x,
                            centro_y=original.centro_y+y-start_y,
                            centro_x_normalizado=None, centro_y_normalizado=None)
        if roi_dentro_imagem(candidate, *self.resolution):
            self.rois[index] = candidate
            self._show_rois(index, self.points)

    def _drag_end(self):
        if self._segment_start is not None:
            candidate = self._segment_candidate
            self._cancel_segment()
            if candidate is None or not roi_dentro_imagem(candidate, *self.resolution):
                self.status.setText("Segmento não criado: geometria inválida ou fora da imagem.")
                self._refresh_loupe()
                return
            self.rois.append(candidate)
            self._refresh(len(self.rois)-1)
            self._refresh_loupe()
            self.status.setText(f"{candidate.id}: {candidate.largura} × {candidate.altura} px, {candidate.angulo:.1f}°.")
            return
        if self._drag is not None:
            index = self._drag[0]
            self._drag = None
            self._refresh(index)

    def _show_rois(self, selected=-1, points=()):
        self.canvas.show_rois(self.rois, selected, points)
        roi = self.rois[selected] if self.mode.currentIndex() == 2 and 0 <= selected < len(self.rois) else None
        self.canvas.set_rotation_handle(roi)

    def _rotate_start(self, x, y):
        index = self.list.currentRow()
        if self.mode.currentIndex() != 2 or not 0 <= index < len(self.rois):
            return
        original = self.rois[index]
        if not original.eh_segmento:
            return
        dx, dy = x - original.centro_x, y - original.centro_y
        if math.hypot(dx, dy) < 1:
            return
        self._drag = None
        self._rotation = (index, original, math.atan2(dy, dx))

    def _rotate_move(self, x, y):
        if self._rotation is None:
            return
        index, original, start_angle = self._rotation
        dx, dy = x - original.centro_x, y - original.centro_y
        if math.hypot(dx, dy) < 1:
            return
        delta = math.degrees(math.atan2(dy, dx) - start_angle)
        candidate = replace(original, angulo=original.angulo + delta)
        if not roi_dentro_imagem(candidate, *self.resolution):
            self.status.setText("Rotação fora dos limites da imagem.")
            return
        self.rois[index] = candidate
        self.angle.setValue(round(candidate.angulo))
        self._show_rois(index, self.points)
        self.status.setText(f"{candidate.id} · {candidate.angulo:.1f}°")

    def _rotate_end(self):
        if self._rotation is None:
            return
        index = self._rotation[0]
        self._rotation = None
        self._refresh(index)
        self._refresh_loupe()

    def _cancel_rotation(self):
        self.canvas._rotating = False
        self.canvas.unsetCursor()
        if self._rotation is not None:
            index, original, _ = self._rotation
            self._rotation = None
            self.rois[index] = original
            self._refresh(index)
            self._refresh_loupe()

    def _resize_by_wheel(self, direction):
        index = self.list.currentRow()
        if self.mode.currentIndex() != 2 or index < 0 or not direction or self._rotation is not None:
            return
        roi = self.rois[index]
        step = 1 if direction > 0 else -1
        if roi.eh_segmento:
            factor = 1.1 if step > 0 else 1/1.1
            if roi.eh_segmento_livre:
                if min(roi.largura, roi.altura) * factor < 2:
                    return
                points = [(x*factor, y*factor) for x, y in roi.pontos_segmento_livre]
                candidate = replace(roi, pontos_segmento_livre=points, raio_normalizado=None)
            else:
                width = max(8, round(roi.largura*factor))
                height = max(4, round(roi.altura*factor))
                candidate = replace(roi, largura=width, altura=height, raio_normalizado=None)
        else:
            candidate = replace(roi, raio=max(2, roi.raio+step), raio_normalizado=None)
        if not roi_dentro_imagem(candidate, *self.resolution):
            self.status.setText("Novo tamanho fora dos limites da imagem.")
            return
        self.rois[index] = candidate
        self._refresh(index)
        self._refresh_loupe()
        self.status.setText("Máscara redimensionada no rascunho. Ctrl+roda: zoom da imagem.")

    @staticmethod
    def _spin(low, high, initial):
        box = QSpinBox()
        box.setRange(low, high)
        box.setValue(initial)
        return box

    def start(self, image, resolution, rois):
        self._cancel_rotation()
        self.resolution = resolution
        self.points.clear()
        self._drag = None
        self._cancel_segment()
        self._clear_loupe()
        self.rois = [LedSelection.from_dict(roi.to_dict()) for roi in rois]
        if image is None:
            self.canvas.clear_image()
        else:
            self.canvas.set_image(image)
        self.status.setText("Segmento: clique e arraste do início ao fim. Selecionar/mover: roda redimensiona. Ctrl+roda amplia a imagem. ESC cancela o desenho.")
        self._refresh()

    def _refresh(self, selected=-1):
        self.list.blockSignals(True)
        self.list.clear()
        for roi in self.rois:
            self.list.addItem(f"{roi.id} · {roi.tipo_roi} · ({roi.centro_x}, {roi.centro_y})")
        self.list.setCurrentRow(selected)
        self.list.blockSignals(False)
        self._select(selected)

    def _select(self, row):
        self.canvas.resize_enabled = self.mode.currentIndex() == 2 and 0 <= row < len(self.rois)
        self._show_rois(row, self.points)
        if 0 <= row < len(self.rois):
            roi = self.rois[row]
            self.radius.setValue(roi.raio)
            if roi.eh_segmento:
                self.width.setValue(roi.largura)
                self.height.setValue(roi.altura)
                self.angle.setValue(round(roi.angulo))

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
            if len(self.points) >= 3:
                first = self.canvas.mapFromScene(QPointF(*self.points[0]))
                current = self.canvas.mapFromScene(QPointF(x, y))
                if math.hypot(current.x()-first.x(), current.y()-first.y()) <= FECHAR_SEGMENTO_DISTANCIA_CANVAS_PX:
                    self._finish_points()
                    self._refresh_loupe()
                    return
            if self.points and self.points[-1] == (x, y):
                return
            self.points.append((x, y))
            self._show_rois(selected, self.points)
            self.status.setText(f"{len(self.points)} vértices. Clique perto do primeiro para fechar; ESC cancela.")
            return
        if mode != 0:
            return  # Segmento e mover pertencem exclusivamente ao gesto de arraste.
        roi = LedSelection(self._next_id(), x, y, self.radius.value())
        if not roi_dentro_imagem(roi, *self.resolution):
            self.status.setText("ROI fora dos limites da imagem.")
            return
        self.rois.append(roi)
        self._refresh(len(self.rois)-1)

    def _cancel_points(self, *_):
        self.points.clear()
        if hasattr(self, "list"):
            self._show_rois(self.list.currentRow())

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
        self._cancel_rotation()
        index = self.list.currentRow()
        if index >= 0:
            del self.rois[index]
            self._refresh(min(index, len(self.rois) - 1))

    def _apply(self):
        if self.resolution is None:
            self.status.setText("Abra uma fotografia primeiro.")
            return
        if self._rotation is not None:
            self.status.setText("Conclua ou cancele a rotação antes de aplicar.")
            return
        if self._segment_start is not None:
            self.status.setText("Conclua ou cancele o arraste antes de aplicar.")
            return
        if self.points:
            self.status.setText("Feche ou cancele o segmento livre antes de aplicar.")
            return
        try:
            validate_geometry(self.rois, self.resolution)
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.applied.emit(list(self.rois), self.resolution)
