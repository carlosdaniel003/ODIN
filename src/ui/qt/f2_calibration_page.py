"""Internal engineering page for F2 presence, board outline and angular calibration."""
from __future__ import annotations

import cv2
import numpy as np

from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
    QLabel, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget,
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
from src.ui.qt.f2_calibration import F2Calibration


class F2CalibrationPage(QWidget):
    back = Signal()

    def __init__(self, session, image_converter, frame_provider=None):
        super().__init__()
        self.calibration = F2Calibration(session)
        self.convert = image_converter
        self.frame_provider = frame_provider
        self.drag_origin = None
        self.drag_matrix = None
        self.drag_points = None
        self.snapshot = None
        self.frame = None
        self.path = None
        self.stamp = None
        self.matrix = None
        self.points = []
        self.drawing = False
        layout = QVBoxLayout(self)
        page_heading(layout, "CALIBRAÇÃO F2 · ENGENHARIA", self._leave)
        row = QHBoxLayout()
        self.canvas = RoiCanvas()
        self.canvas.image_clicked.connect(self._click)
        self.canvas.drag_started.connect(self._drag_start)
        self.canvas.drag_moved.connect(self._drag_move)
        self.canvas.drag_finished.connect(self._drag_end)
        undo = QShortcut(QKeySequence("Ctrl+Z"), self)
        undo.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        undo.activated.connect(self._undo_point)
        row.addWidget(self.canvas, 3)
        side = QFrame()
        side.setObjectName("toolbarCard")
        controls = QVBoxLayout(side)
        self.title = QLabel()
        self.title.setWordWrap(True)
        controls.addWidget(self.title)
        self.slot = QComboBox()
        for slot, label in zip(F2_BOARD_REF_SLOTS, ["Placa acesa", "Placa apagada", "Suporte vazio"]):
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
        self._button(controls, "Remover foto do slot", self._remove_photo)
        self._button(controls, "Redesenhar contorno canônico", self._draw_shape)
        self._button(controls, "Desfazer último vértice", self._undo_point)
        self._button(controls, "Salvar contorno fechado", self._save_shape)
        self._button(controls, "Cancelar desenho / recarregar", self._load_saved)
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
        self.vertex = QComboBox()
        self.vertex.addItem("Sem edição de vértice", -1)
        self.vertex.currentIndexChanged.connect(self._vertex_selected)
        form_layout.addWidget(QLabel("Vértice local (selecione e clique na foto)"))
        form_layout.addWidget(self.vertex)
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
        self.points = []
        self.drawing = False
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
                self.vertex.blockSignals(True)
                self.vertex.clear()
                self.vertex.addItem("Sem edição de vértice", -1)
                for i in range(len(self.points)):
                    self.vertex.addItem(f"Vértice {i + 1}", i)
                self.vertex.blockSignals(False)
                self.adjustments.show()
                self.canvas.drag_enabled = True
                self._render_orientation()
                calibrated = referencia_orientacao_calibrada(entry, self.stamp)
                self.status.setText("Calibrada." if calibrated else "Pendente. Ajuste contorno e LEDs e confirme o alinhamento.")
            elif slot in F2_BOARD_SHAPE_ALLOWED_SLOTS:
                shape, _ = self.calibration.shape()
                _, _, saved = self.calibration.context()
                self.canvas.show_rois(([shape] if shape else []) + saved.rois)
                self.status.setText("Use Redesenhar contorno para editar o polígono canônico.")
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
            self.status.setText("Abra a foto cadastrada da placa acesa ou apagada.")
            return
        self.drawing = True
        self.canvas.drag_enabled = False
        self.points = []
        self.canvas.show_rois([])
        self.status.setText("Clique nos vértices em ordem. Roda: zoom; botão central: arrastar.")

    def _click(self, x, y):
        if self.drawing:
            self.points.append((x, y))
            self.canvas.show_rois([], draft_points=self.points)
        elif self.matrix is not None and self.vertex.currentData() is not None and self.vertex.currentData() >= 0:
            self.points[self.vertex.currentData()] = (x, y)
            self._render_orientation()

    def _undo_point(self):
        if self.drawing and self.points:
            self.points.pop()
            self.canvas.show_rois([], draft_points=self.points)

    def _enlarge(self):
        if self.frame is None:
            return
        try:
            pixmap = QPixmap.fromImage(self.convert(self.frame))
            rois = []
            if self.matrix is not None:
                rois = self.calibration.preview_orientation(self.matrix, self.points)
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
        if self.matrix is None:
            return
        vertex = self.vertex.currentData()
        if vertex is not None and vertex >= 0:
            self._click(x, y)
            return
        self.drag_origin = (x, y)
        self.drag_matrix = self.matrix.copy()
        self.drag_points = np.asarray(self.points).copy()

    def _drag_move(self, x, y):
        if self.matrix is None:
            return
        if not (0 <= x < self.frame.shape[1] and 0 <= y < self.frame.shape[0]):
            return
        vertex = self.vertex.currentData()
        if vertex is not None and vertex >= 0:
            self._click(x, y)
        elif self.drag_origin is not None:
            dx, dy = x - self.drag_origin[0], y - self.drag_origin[1]
            adjustment = np.array([[1, 0, dx], [0, 1, dy]], dtype=np.float32)
            self.matrix = _compor_esquerda(adjustment, self.drag_matrix)
            self.points = transformar_pontos_rastreamento_f2(self.drag_points, adjustment)
            self._render_orientation()

    def _drag_end(self):
        self.drag_origin = self.drag_matrix = self.drag_points = None

    def _save_shape(self):
        if not self.drawing:
            self.status.setText("Inicie o desenho de um contorno primeiro.")
            return
        if not self._confirm("Fechar e salvar o polígono canônico? Calibrações angulares anteriores precisarão ser revistas."):
            return
        try:
            self.calibration.save_shape(self.slot.currentData(), self.points, self.path)
            self._load_saved()
        except Exception as exc:
            self.status.setText(str(exc))

    def _vertex_selected(self, *_):
        if self.matrix is not None:
            self._render_orientation()

    def _render_orientation(self):
        try:
            rois = self.calibration.preview_orientation(self.matrix, self.points)
            self.canvas.show_rois(rois, selected=0, draft_points=self.points,
                                  number_points=True, selected_vertex=self.vertex.currentData())
        except Exception as exc:
            self.status.setText(str(exc))

    def _adjust(self):
        if self.matrix is None:
            return
        center = tuple(map(float, np.mean(self.points, axis=0)))
        adjustment = cv2.getRotationMatrix2D(center, self.angle.value(), self.scale.value())
        adjustment[:, 2] += (self.dx.value(), self.dy.value())
        self.matrix = _compor_esquerda(adjustment, self.matrix)
        self.points = transformar_pontos_rastreamento_f2(self.points, adjustment)
        self.dx.setValue(0)
        self.dy.setValue(0)
        self.angle.setValue(0)
        self.scale.setValue(1)
        self._render_orientation()

    def _save_orientation(self):
        if self.matrix is None or not self._confirm("As máscaras dos LEDs e o contorno estão alinhados com a fotografia física?"):
            return
        try:
            self.calibration.save_orientation(self.slot.currentData(), self.matrix, self.points, self.path, self.stamp)
            self._load_saved()
        except Exception as exc:
            self.status.setText(str(exc))
