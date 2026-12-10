"""Presentation-only widgets for the engineering dashboard."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem

from src.core.roi_geometry import pontos_segmento
from src.ui.main_window_parts.image.rotacao_visual_principal import (
    converter_ponto_original_para_visual, dimensoes_visuais,
)


def paint_guides(pixmap, rois, width, height, rotation):
    """Draw only on the displayed pixmap, not the source or inspection frame."""
    if not rois or pixmap.isNull():
        return pixmap
    visual_width, visual_height = dimensoes_visuais(width, height, rotation)
    sx, sy = pixmap.width() / visual_width, pixmap.height() / visual_height

    def project(x, y):
        u, v = converter_ponto_original_para_visual(x, y, width, height, rotation)
        return QPointF((u + .5) * sx, (v + .5) * sy)

    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor("#FACC15")
        pen = QPen(color, 2, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for roi in rois:
            painter.setPen(pen)
            center = project(roi.centro_x, roi.centro_y)
            if roi.eh_segmento:
                painter.drawPolygon(QPolygonF([project(x, y) for x, y in pontos_segmento(roi)]))
            else:
                painter.drawEllipse(center, roi.raio * sx, roi.raio * sy)
            painter.setPen(QPen(color, 1))
            painter.setBrush(color)
            painter.drawEllipse(center, 3, 3)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            label = str(roi.id).rsplit("_", 1)[-1]
            painter.drawText(QRectF(center.x()-30, center.y()-max(16, roi.raio*sy+14), 60, 14),
                             Qt.AlignmentFlag.AlignCenter, label)
    finally:
        painter.end()
    return pixmap


class LedHistory(QTableWidget):
    """Session history of actual engine results, independent of production logs."""
    def __init__(self):
        super().__init__(0, 8)
        self.setHorizontalHeaderLabels([
            "ID LED", "Posição (x, y)", "Status", "Confiança",
            "v_mean", "v_max", "Glow", "Observação",
        ])
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.verticalHeader().hide()
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        self.setMinimumHeight(75)
        self._last = None

    def append_results(self, results):
        for item in results:
            features = item.features
            key = (item.id, item.status, item.centro_x, item.centro_y, item.raio,
                   item.confianca, features.v_mean, features.v_max, features.glow_score)
            if key == self._last:
                continue
            self._last = key
            observation = "; ".join(item.motivos) or "Classificação pela referência e métricas."
            values = (item.id, f"({item.centro_x}, {item.centro_y})", item.status,
                      f"{item.confianca:.1%}", features.v_mean, features.v_max,
                      features.glow_score, observation)
            self.insertRow(0)
            for column, value in enumerate(values):
                self.setItem(0, column, QTableWidgetItem(str(value)))
            # Limite de apresentação; não é persistência de produção.
            if self.rowCount() > 500:
                self.removeRow(self.rowCount() - 1)
