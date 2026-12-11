"""Internal engineering page for F2 presence, board outline and angular calibration."""
from __future__ import annotations

import math
import time
import cv2
import numpy as np

from PySide6.QtCore import Signal, Qt, QPointF, QRectF
from PySide6.QtGui import QKeySequence, QShortcut, QPainter, QPen, QColor, QPolygonF
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
    QLabel, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget, QSpinBox,
)

from src.infra.image_io import carregar_imagem_opencv
from src.platform.f2_board_presence_references import F2_BOARD_REF_SLOTS
from src.platform.f2_board_shape_editor import F2_BOARD_SHAPE_ALLOWED_SLOTS
from src.platform.f2_object_tracking_visual_overlay import transformar_pontos_rastreamento_f2
from src.platform.f2_tracking_orientation_references import (
    F2_ORIENTATION_SLOTS, referencia_orientacao_calibrada, _compor_esquerda,
)
from src.ui.qt.engineering_pages import RoiCanvas, page_heading
from src.ui.qt.dashboard_widgets import ImageViewer, paint_guides
from PySide6.QtGui import QPixmap
from src.ui.qt.f2_calibration import F2Calibration, points_of
from src.platform.freeform_segment_roi import criar_segmento_livre_por_pontos, FECHAR_SEGMENTO_DISTANCIA_CANVAS_PX
from src.core.roi_geometry import roi_dentro_imagem


class F2CalibrationPage(QWidget):
    back = Signal()

    def __init__(self, session, image_converter, frame_provider=None):
        super().__init__()
        self.calibration = F2Calibration(session)
        self.convert = image_converter
        self.frame_provider = frame_provider
        self._orientation_project = None
        self.snapshot = None
        self.frame = None
        self.path = None
        self.stamp = None
        self.matrix = None
        self.points = []
        self.drawing = False
        self.shape_closed = False
        self.shape_drag = None
        self._last_loupe = None
        layout = QVBoxLayout(self)
        page_heading(layout, "CALIBRAÇÃO F2 · ENGENHARIA", self._leave)
        row = QHBoxLayout()
        self.canvas = RoiCanvas()
        self.canvas.image_clicked.connect(self._click)
        self.canvas.image_hovered.connect(self._update_loupe)
        self.canvas.image_left.connect(self._clear_loupe)
        self.canvas.drag_started.connect(self._drag_start)
        self.canvas.drag_moved.connect(self._drag_move)
        self.canvas.drag_finished.connect(self._drag_end)
        undo = QShortcut(QKeySequence("Ctrl+Z"), self)
        undo.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        undo.activated.connect(self._undo_point)
        self._shape_shortcuts = []
        for key, dx, dy in (("Left",-1,0), ("Right",1,0), ("Up",0,-1), ("Down",0,1)):
            shortcut = QShortcut(QKeySequence(key), self.canvas)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda dx=dx, dy=dy: self._nudge_shape(dx, dy))
            self._shape_shortcuts.append(shortcut)
        row.addWidget(self.canvas, 3)
        side = QFrame()
        side.setObjectName("toolbarCard")
        controls = QVBoxLayout(side)
        self.title = QLabel()
        self.title.setWordWrap(True)
        controls.addWidget(self.title)
        self.slot = QComboBox()
        for slot, label in zip(F2_BOARD_REF_SLOTS, ["Placa fixa ligada", "Placa fixa desligada", "Placa fora do suporte"]):
            self.slot.addItem(label, slot)
        for slot, label in zip(F2_ORIENTATION_SLOTS, ["Orientação 90°", "Orientação 180°", "Orientação 270°"]):
            self.slot.addItem(label, slot)
        controls.addWidget(self.slot)
        self.slot.currentIndexChanged.connect(self._load_saved)
        self.photo_status = QLabel()
        self.photo_status.setWordWrap(True)
        controls.addWidget(self.photo_status)
        self._button(controls, "Abrir foto salva", self._load_saved)
        self._button(controls, "Capturar foto atual da câmera", self._use_snapshot)
        self._button(controls, "Ampliar foto", self._enlarge)
        self._button(controls, "Ajustar zoom", self.canvas.reset_zoom)
        self._button(controls, "Importar foto", self._import_file)
        self._button(controls, "Salvar foto neste slot", self._save_photo)
        self._button(controls, "× Remover foto do slot", self._remove_photo)
        self.shape_controls = QFrame()
        shape_layout = QVBoxLayout(self.shape_controls)
        shape_layout.setContentsMargins(0, 0, 0, 0)
        self._button(shape_layout, "Desenhar / editar placa", self._draw_shape)
        self._button(shape_layout, "Novo contorno ponto a ponto", self._new_shape)
        self._button(shape_layout, "Desfazer último vértice", self._undo_point)
        self._button(shape_layout, "Fechar contorno", self._close_shape)
        self._button(shape_layout, "Salvar contorno fechado", self._save_shape)
        self._button(shape_layout, "Cancelar desenho / recarregar", self._load_saved)
        controls.addWidget(self.shape_controls)
        self.vertex_controls = QFrame()
        vertex_layout = QVBoxLayout(self.vertex_controls)
        vertex_layout.setContentsMargins(0, 0, 0, 0)
        self.shape_vertex = QComboBox()
        self.shape_vertex.addItem("Todos os vértices", -1)
        self.shape_vertex.currentIndexChanged.connect(self._shape_selection_changed)
        vertex_layout.addWidget(QLabel("Seleção para mover · mouse / setas"))
        vertex_layout.addWidget(self.shape_vertex)
        self.loupe = QLabel("Lupa de precisão")
        self.loupe.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.loupe.setFixedSize(190,190)
        self.loupe.setObjectName("image")
        vertex_layout.addWidget(self.loupe, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.loupe_zoom = QSpinBox()
        self.loupe_zoom.setRange(2,8)
        self.loupe_zoom.setValue(4)
        self.loupe_zoom.setSuffix("×")
        self.loupe_zoom.valueChanged.connect(self._refresh_loupe)
        vertex_layout.addWidget(self.loupe_zoom)
        controls.addWidget(self.vertex_controls)
        self.adjustments = QFrame()
        form_layout = QVBoxLayout(self.adjustments)
        form = QFormLayout()
        self.dx = self._spin(-4000, 4000, 0, 1)
        self.dy = self._spin(-4000, 4000, 0, 1)
        self.angle = self._spin(-180, 180, 0, 1)
        self.scale = self._spin(.05, 5, 1, .01)
        for label, widget in (("Deslocar X", self.dx), ("Deslocar Y", self.dy),
                              ("Girar (°)", self.angle), ("Escala", self.scale)):
            form.addRow(label, widget)
        form_layout.addLayout(form)
        self._button(form_layout, "Aplicar ajuste", self._adjust)
        self._button(form_layout, "Restaurar orientação nominal", self._reset_orientation)
        self._button(form_layout, "Cancelar ajustes / recarregar", self._load_saved)
        self._button(form_layout, "Confirmar alinhamento e salvar", self._save_orientation)
        controls.addWidget(self.adjustments)
        self.status = QLabel()
        self.status.setWordWrap(True)
        controls.addWidget(self.status)
        controls.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(side)
        scroll.setMinimumWidth(300)
        row.addWidget(scroll, 1)
        layout.addLayout(row, 1)
        self.adjustments.hide()
        self.vertex_controls.hide()

    @staticmethod
    def _button(layout, title, callback):
        button = QPushButton(title)
        button.clicked.connect(lambda checked=False: callback())
        layout.addWidget(button)

    @staticmethod
    def _spin(low, high, value, step):
        spin = QDoubleSpinBox()
        spin.setRange(low, high)
        spin.setDecimals(2)
        spin.setSingleStep(step)
        spin.setValue(value)
        return spin

    def start(self, frame, slot=None):
        _, name, saved = self.calibration.context()
        self.title.setText(f"Projeto {name} · {saved.resolution[0]} × {saved.resolution[1]}")
        self.snapshot = frame.copy() if frame is not None else None
        index = self.slot.findData(slot) if slot else -1
        if index >= 0:
            self.slot.blockSignals(True)
            self.slot.setCurrentIndex(index)
            self.slot.blockSignals(False)
        self._load_saved()

    def _leave(self):
        self.snapshot = None
        self._reset()
        self.back.emit()

    def _reset(self):
        self.frame = None
        self.path = None
        self.matrix = None
        self.stamp = None
        self._orientation_project = None
        self.points = []
        self.drawing = False
        self.shape_closed = False
        self.shape_drag = None
        self.vertex_controls.hide()
        self._clear_loupe()
        self.canvas.drag_enabled = False
        self._drag_end()
        self.canvas.clear_image()
        self.adjustments.hide()
        self.photo_status.clear()
        self.dx.setValue(0)
        self.dy.setValue(0)
        self.angle.setValue(0)
        self.scale.setValue(1)

    def _load_saved(self, *_):
        self._reset()
        slot = self.slot.currentData()
        self.shape_controls.setVisible(slot in F2_BOARD_SHAPE_ALLOWED_SLOTS)
        try:
            entries = self.calibration.entries()
            entry = entries.get(slot, {})
            if not entry.get("image_path"):
                self.photo_status.setText("Sem foto neste slot.")
                self.status.setText("Use o snapshot ou importe uma foto completa.")
                return
            self.frame = self.calibration.load(slot)
            self.path = entry["image_path"]
            self.canvas.set_image(self.convert(self.frame))
            self.photo_status.setText("Foto cadastrada · " + self.path)
            if slot in F2_ORIENTATION_SLOTS:
                self.matrix, self.points, self.stamp = self.calibration.orientation(slot)
                _, _, self._orientation_project = self.calibration.context()
                self._shape_vertices()
                self.vertex_controls.show()
                self.adjustments.show()
                self.canvas.drag_enabled = True
                self._render_orientation()
                self.canvas.setFocus()
                calibrated = referencia_orientacao_calibrada(entry, self.stamp)
                self.status.setText("Calibrada." if calibrated else "Pendente. Ajuste contorno e LEDs e confirme o alinhamento.")
            elif slot in F2_BOARD_SHAPE_ALLOWED_SLOTS:
                shape, _ = self.calibration.shape()
                _, _, saved = self.calibration.context()
                self.canvas.show_rois(([shape] if shape else []) + saved.rois)
                self.status.setText("Use Desenhar / editar placa. O contorno é compartilhado entre ligada e desligada.")
            else:
                self.status.setText("Foto do suporte vazio cadastrada.")
        except Exception as exc:
            self.status.setText(str(exc))

    def _use_frame(self, frame):
        self.calibration.validate_image(frame)
        self._reset()
        self.frame = frame
        self.canvas.set_image(self.convert(frame))
        self.photo_status.setText("Foto ainda não gravada.")
        self.status.setText("Confirme o estado físico e salve a foto no slot selecionado.")

    def _use_snapshot(self):
        try:
            frame = self.frame_provider() if self.frame_provider is not None else self.snapshot
            if frame is None:
                raise ValueError("Nenhum frame atual da câmera. Importe uma foto ou conecte a câmera.")
            self._use_frame(frame.copy())
        except Exception as exc:
            self.status.setText(str(exc))

    def _import_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Foto completa", "", "Imagens (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)")
        if path:
            try:
                self._use_frame(carregar_imagem_opencv(path))
            except Exception as exc:
                self.status.setText(str(exc))

    def _confirm(self, message):
        return QMessageBox.question(self, "Calibração F2", message) == QMessageBox.StandardButton.Yes

    def _save_photo(self):
        if self.frame is None or self.path is not None:
            self.status.setText("Use um snapshot ou importe uma nova fotografia primeiro.")
            return
        if not self._confirm("Gravar a foto no slot selecionado? Confirme o estado físico e a posição reais. Uma nova foto angular exige calibração."):
            return
        try:
            self.calibration.save_photo(self.slot.currentData(), self.frame)
            self._load_saved()
        except Exception as exc:
            self.status.setText(str(exc))

    def _remove_photo(self):
        if self.path is None or not self._confirm("Remover a referência deste slot? A fotografia anterior será preservada em disco."):
            return
        try:
            self.calibration.remove_photo(self.slot.currentData())
            self._load_saved()
        except Exception as exc:
            self.status.setText(str(exc))

    def _draw_shape(self):
        if self.path is None or self.slot.currentData() not in F2_BOARD_SHAPE_ALLOWED_SLOTS:
            self.status.setText("Capture/carregue e salve a foto da placa antes de desenhar.")
            return
        try:
            shape, _ = self.calibration.shape()
            if shape is None:
                self._new_shape()
                return
            self.drawing = True
            self.shape_closed = True
            self.points = [tuple(map(float, point)) for point in points_of(shape)]
            self._shape_vertices()
            self.vertex_controls.show()
            self._render_shape()
            self.canvas.drag_enabled = True
            self.canvas.setFocus()
            self.status.setText("Contorno compartilhado carregado. Selecione todos ou um vértice; arraste ou use as setas.")
        except Exception as exc:
            self.status.setText(str(exc))

    def _new_shape(self):
        if self.path is None or self.slot.currentData() not in F2_BOARD_SHAPE_ALLOWED_SLOTS:
            self.status.setText("Abra a foto cadastrada da placa ligada ou desligada.")
            return
        self.drawing = True
        self.shape_closed = False
        self.canvas.drag_enabled = False
        self.points = []
        self._shape_vertices()
        self.vertex_controls.show()
        self._render_shape()
        self.canvas.setFocus()
        self.status.setText("Clique nos vértices em ordem. Clique no primeiro para fechar. Roda: zoom.")

    def _shape_vertices(self):
        self.shape_vertex.blockSignals(True)
        self.shape_vertex.clear()
        self.shape_vertex.addItem("Todos os vértices", -1)
        for i in range(len(self.points)):
            self.shape_vertex.addItem(f"Vértice {i+1}", i)
        self.shape_vertex.blockSignals(False)

    def _render_shape(self):
        self.canvas.show_rois([], draft_points=self.points, number_points=True,
                              selected_vertex=self.shape_vertex.currentData(), closed=self.shape_closed)
        self._refresh_loupe()

    def _shape_selection_changed(self, *_):
        if self.matrix is not None:
            self._render_orientation()
            self.canvas.setFocus()
        elif self.drawing and self.shape_closed:
            self._render_shape()
            self.canvas.setFocus()

    def _valid_shape(self, points):
        try:
            roi = criar_segmento_livre_por_pontos(points, "F2_BOARD_SHAPE")
            return roi_dentro_imagem(roi, self.frame.shape[1], self.frame.shape[0])
        except (ValueError, TypeError):
            return False

    def _close_shape(self):
        if not self.drawing or self.shape_closed:
            return
        if not self._valid_shape(self.points):
            self.status.setText("Contorno inválido. Desenhe ao menos três vértices com área válida.")
            return
        self.shape_closed = True
        self.canvas.drag_enabled = True
        self._shape_vertices()
        self._render_shape()
        self.canvas.setFocus()
        self.status.setText("Contorno fechado. Selecione todos ou um vértice para mover com mouse/setas; salve ao concluir.")

    def _click(self, x, y):
        if self.drawing and not self.shape_closed:
            if len(self.points) >= 3:
                first = self.canvas.mapFromScene(QPointF(*self.points[0]))
                current = self.canvas.mapFromScene(QPointF(x,y))
                if math.hypot(first.x()-current.x(), first.y()-current.y()) <= FECHAR_SEGMENTO_DISTANCIA_CANVAS_PX:
                    self._close_shape()
                    return
            if not self.points or self.points[-1] != (x,y):
                self.points.append((x, y))
                self._render_shape()

    def _undo_point(self):
        if self.drawing and self.points and not self.shape_closed:
            self.points.pop()
            self._render_shape()

    def _clear_loupe(self):
        self._last_loupe = None
        self.loupe.clear()
        self.loupe.setText("Lupa de precisão")

    def _refresh_loupe(self, *_):
        previous = self._last_loupe
        self._last_loupe = None
        if previous is not None:
            self._update_loupe(previous[1], previous[2])

    def _update_loupe(self, x, y):
        if (not self.drawing and self.matrix is None) or self.frame is None or self.canvas._image is None:
            return
        now = time.monotonic()
        if self._last_loupe and now - self._last_loupe[0] < .035:
            return
        source = self.canvas._image.pixmap()
        zoom = float(self.loupe_zoom.value())
        margin = 95/zoom
        left, top = x-margin, y-margin
        a, b = max(0,left), max(0,top)
        c, d = min(source.width(),left+2*margin), min(source.height(),top+2*margin)
        shown = QPixmap(190,190)
        shown.fill(QColor("#02070c"))
        painter = QPainter(shown)
        if c>a and d>b:
            painter.drawPixmap(QRectF((a-left)*zoom,(b-top)*zoom,(c-a)*zoom,(d-b)*zoom),
                               source,QRectF(a,b,c-a,d-b))
        vertices = [QPointF((px-left)*zoom,(py-top)*zoom) for px,py in self.points]
        painter.setPen(QPen(QColor("#FACC15"),2))
        if len(vertices)>1:
            polygon = QPolygonF(vertices)
            if self.shape_closed or self.matrix is not None:
                painter.drawPolygon(polygon)
            else:
                painter.drawPolyline(polygon)
        for i, vertex in enumerate(vertices):
            painter.setPen(QPen(QColor("#ffffff" if i == self.shape_vertex.currentData() else "#FACC15"),2))
            painter.drawEllipse(vertex,3,3)
        painter.setPen(QPen(QColor("#43c7ef"),1))
        painter.drawLine(0,95,189,95)
        painter.drawLine(95,0,95,189)
        painter.end()
        self.loupe.setPixmap(shown)
        self._last_loupe = (now,x,y)

    def _move_shape(self, original, dx, dy, vertex):
        candidate = [(x+dx,y+dy) if vertex == -1 or i == vertex else (x,y)
                     for i,(x,y) in enumerate(original)]
        if not self._valid_shape(candidate):
            self.status.setText("Movimento inválido ou fora da imagem.")
            return
        self.points = candidate
        self._render_shape()

    def _nudge_shape(self, dx, dy):
        if self.shape_drag is not None:
            return
        if self.matrix is not None:
            self._move_orientation(self.points, self.matrix, dx, dy, self.shape_vertex.currentData())
        elif self.drawing and self.shape_closed:
            self._move_shape(self.points, dx, dy, self.shape_vertex.currentData())

    def _enlarge(self):
        if self.frame is None:
            return
        try:
            pixmap = QPixmap.fromImage(self.convert(self.frame))
            rois = []
            if self.matrix is not None:
                rois = self._orientation_guides(self.matrix, self.points)
            elif self.drawing and self.shape_closed:
                rois = [criar_segmento_livre_por_pontos(self.points, "F2_BOARD_SHAPE")]
            elif self.path is not None and not self.drawing and self.slot.currentData() in F2_BOARD_SHAPE_ALLOWED_SLOTS:
                shape, _ = self.calibration.shape()
                _, _, saved = self.calibration.context()
                rois = ([shape] if shape else []) + saved.rois
            paint_guides(pixmap, rois, pixmap.width(), pixmap.height(), 0)
            viewer = ImageViewer(self.slot.currentText(), pixmap, self)
            viewer.showFullScreen()
            viewer.exec()
            viewer.deleteLater()
        except Exception as exc:
            self.status.setText(str(exc))

    def _drag_start(self, x, y):
        if self.matrix is not None or (self.drawing and self.shape_closed):
            self.shape_drag = (x, y, list(map(tuple, self.points)),
                               self.shape_vertex.currentData(),
                               self.matrix.copy() if self.matrix is not None else None)

    def _drag_move(self, x, y):
        if self.shape_drag is None:
            return
        sx, sy, points, vertex, matrix = self.shape_drag
        if matrix is None:
            self._move_shape(points, x-sx, y-sy, vertex)
        else:
            self._move_orientation(points, matrix, x-sx, y-sy, vertex)

    def _drag_end(self):
        self.shape_drag = None

    def _orientation_guides(self, matrix, points):
        return self.calibration.preview_orientation(matrix, points, saved=self._orientation_project)

    def _orientation_in_bounds(self, matrix, points):
        try:
            rois = self._orientation_guides(matrix, points)
            return (len(rois) == len(self._orientation_project.rois)+1
                    and all(roi_dentro_imagem(roi, self.frame.shape[1], self.frame.shape[0])
                            for roi in rois))
        except (ValueError, TypeError):
            return False

    def _apply_orientation_draft(self, matrix, points):
        try:
            # A nominal orientation can begin outside the frame. Keep draft
            # adjustment possible until it fits, but do not move a valid draft
            # beyond the bounds or accept an invalid polygon.
            criar_segmento_livre_por_pontos(points, "F2_BOARD_SHAPE")
            valid = self._orientation_in_bounds(matrix, points)
            if not valid and self._orientation_in_bounds(self.matrix, self.points):
                raise ValueError("Movimento fora dos limites da foto.")
        except (ValueError, TypeError) as exc:
            self.status.setText(str(exc))
            return False
        self.matrix = np.asarray(matrix, dtype=np.float32)
        self.points = np.asarray(points, dtype=np.float32)
        self._render_orientation()
        self.status.setText("Ajuste no rascunho · confirme para salvar." if valid else
                            "Ajuste pendente · contorno ou LEDs fora da imagem.")
        return True

    def _move_orientation(self, original, matrix, dx, dy, vertex):
        points = np.asarray(original, dtype=np.float32).copy()
        if vertex == -1:
            adjustment = np.array([[1,0,dx],[0,1,dy]], dtype=np.float32)
            self._apply_orientation_draft(_compor_esquerda(adjustment, matrix),
                                          transformar_pontos_rastreamento_f2(points, adjustment))
        elif 0 <= vertex < len(points):
            points[vertex] += (dx,dy)
            self._apply_orientation_draft(matrix, points)

    def _reset_orientation(self):
        if self.matrix is None:
            return
        try:
            from src.platform.f2_tracking_orientation_references import matriz_nominal_contorno_f2
            shape, stamp = self.calibration.shape()
            if shape is None or stamp != self.stamp:
                raise ValueError("Contorno base alterado. Reabra a calibração.")
            self.matrix = matriz_nominal_contorno_f2(shape, self.slot.currentData())
            self.points = transformar_pontos_rastreamento_f2(points_of(shape), self.matrix)
            self._shape_vertices()
            self._render_orientation()
            self.canvas.setFocus()
            self.status.setText("Orientação nominal restaurada no rascunho.")
        except Exception as exc:
            self.status.setText(str(exc))

    def _save_shape(self):
        if not self.drawing or not self.shape_closed:
            self.status.setText("Desenhe e feche o contorno primeiro.")
            return
        if not self._confirm("Fechar e salvar o polígono canônico? Calibrações angulares anteriores precisarão ser revistas."):
            return
        try:
            self.calibration.save_shape(self.slot.currentData(), self.points, self.path)
            self._load_saved()
        except Exception as exc:
            self.status.setText(str(exc))

    def _render_orientation(self):
        try:
            rois = self._orientation_guides(self.matrix, self.points)
            self.canvas.show_rois(rois[1:], draft_points=self.points,
                                  number_points=True, selected_vertex=self.shape_vertex.currentData(), closed=True)
            self._refresh_loupe()
        except Exception as exc:
            self.status.setText(str(exc))

    def _adjust(self):
        if self.matrix is None:
            return
        center = tuple(map(float, np.mean(self.points, axis=0)))
        adjustment = cv2.getRotationMatrix2D(center, self.angle.value(), self.scale.value())
        adjustment[:, 2] += (self.dx.value(), self.dy.value())
        if not self._apply_orientation_draft(_compor_esquerda(adjustment, self.matrix),
                                             transformar_pontos_rastreamento_f2(self.points, adjustment)):
            return
        self.dx.setValue(0)
        self.dy.setValue(0)
        self.angle.setValue(0)
        self.scale.setValue(1)
        self.canvas.setFocus()

    def _save_orientation(self):
        if self.matrix is None:
            return
        if not self._orientation_in_bounds(self.matrix, self.points):
            self.status.setText("Contorno ou LEDs fora da imagem. Ajuste antes de salvar.")
            return
        if not self._confirm("As máscaras dos LEDs e o contorno estão alinhados com a fotografia física?"):
            return
        try:
            self.calibration.save_orientation(self.slot.currentData(), self.matrix, self.points, self.path, self.stamp)
            self._load_saved()
        except Exception as exc:
            self.status.setText(str(exc))
