"""Detalhes vetoriais estáticos do cabeçalho. Sem efeitos sobre imagens."""
from PySide6.QtCore import QPointF, QSize
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QLabel, QSizePolicy, QWidget


class BrandTitle(QLabel):
    """Mantém o texto acessível do QLabel e realça LED no desenho."""

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setFont(self.font())
        metrics = self.fontMetrics()
        rect = self.contentsRect()
        x = float(rect.left() + 2)
        y = float(rect.center().y() + (metrics.ascent() - metrics.descent()) / 2)
        prefix = "ODIN - "
        painter.setPen(QColor("#FFF8F6"))
        painter.drawText(QPointF(x, y), prefix)
        painter.setPen(QColor("#FF5A48"))
        painter.drawText(QPointF(x + metrics.horizontalAdvance(prefix), y), "LED")
        painter.end()


class HeaderTrace(QWidget):
    """Trilhas discretas que ocupam apenas o espaço livre do cabeçalho."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)
        self._details_visible = True

    def set_details_visible(self, visible):
        # O espaçador continua ocupando a largura livre mesmo sem trilhas.
        if self._details_visible != visible:
            self._details_visible = visible
            self.update()

    def sizeHint(self):
        return QSize(0, 20)

    def minimumSizeHint(self):
        return QSize(0, 0)

    def paintEvent(self, event):  # noqa: N802
        w, h = self.width(), self.height()
        if w < 75 or not self._details_visible:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for y, end, color in ((.76, .83, "#853027"), (.44, .95, "#CB3428")):
            points = ((.07, y), (.40, y), (.50, y-.24), (end, y-.24))
            painter.setPen(QPen(QColor(color), 1))
            for a, b in zip(points, points[1:]):
                painter.drawLine(QPointF(a[0]*w, a[1]*h), QPointF(b[0]*w, b[1]*h))
            painter.setPen(QPen(QColor("#FF6A50"), 4))
            painter.drawPoint(QPointF(end*w, (y-.24)*h))
        painter.end()
