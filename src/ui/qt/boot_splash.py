"""Splash vetorial ODIN-LED, adaptada do HUD do ODIN-AOI para PySide6."""
from __future__ import annotations

import math
from time import monotonic
from collections.abc import Callable

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen,
    QPolygonF, QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from src.ui.qt.odin_theme import BRAND_NAME, BRAND_SUBTITLE, WINDOW_TITLE, odin_icon
from src.ui.qt.odin_identity import application_icon, configure_windows_identity, DESKTOP_FILE_NAME

DESIGN_WIDTH = 800
DESIGN_HEIGHT = 450
STAGES = (("Interface", 0, 30), ("Projeto e turno", 30, 60),
          ("Câmera", 60, 90), ("Produção F2", 90, 100))
# Escape hatch for an unresponsive driver or preparation: reveal the
# existing controls, never open a second camera or assert readiness.
STARTUP_PHASE_TIMEOUT_S = 45.0
ACCENT = "#FF5A48"
WHITE = "#FFF8F6"
MUTED = "#D7B5B0"


def splash_geometry(available: QRect) -> QRect:
    """Centraliza no monitor disponível sem ocupar a tela inteira."""
    scale = min(1.0, available.width() * .64 / DESIGN_WIDTH,
                available.height() * .68 / DESIGN_HEIGHT)
    width = max(1, round(DESIGN_WIDTH * scale))
    height = max(1, round(DESIGN_HEIGHT * scale))
    return QRect(available.x() + (available.width() - width) // 2,
                 available.y() + (available.height() - height) // 2,
                 width, height)


class BootSplash(QWidget):
    """Painel sem moldura nativa, com arte vetorial independente da aplicação."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.SplashScreen |
                         Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(WINDOW_TITLE)
        self.setWindowIcon(application_icon())
        self.setAccessibleName("Inicialização do ODIN - LED")
        self.progress = 0
        self.radar_angle = 90
        self.message = "INICIALIZANDO ODIN - LED"
        self.mark = odin_icon("mark", 112).pixmap(112, 112)

    def center_on_screen(self):
        from PySide6.QtGui import QCursor
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        if screen is not None:
            self.setGeometry(splash_geometry(screen.availableGeometry()))

    def set_progress(self, value: int, message: str | None = None):
        self.progress = max(0, min(100, value))
        if message is not None:
            self.message = message
        self.update()

    def animate_radar(self):
        self.radar_angle = (self.radar_angle - 5) % 360
        self.update()

    def closeEvent(self, event):
        # Não deixa um fechamento da apresentação encerrar a inicialização.
        event.ignore()

    @staticmethod
    def _text(p, rect, value, size, color=WHITE, *, bold=False,
              family="Segoe UI", spacing=0):
        font = QFont(family)
        font.setPixelSize(size)
        font.setBold(bold)
        if spacing:
            font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
        p.setFont(font)
        p.setPen(QColor(color))
        p.drawText(QRectF(*rect), Qt.AlignmentFlag.AlignCenter, value)

    @staticmethod
    def _line(p, a, b, color, width=1):
        p.setPen(QPen(QColor(color), width))
        p.drawLine(QPointF(*a), QPointF(*b))

    def _frame(self, p):
        outline = QPainterPath()
        outline.moveTo(18, 4)
        for x, y in ((782, 4), (796, 18), (796, 432), (782, 446),
                     (18, 446), (4, 432), (4, 18)):
            outline.lineTo(x, y)
        outline.closeSubpath()
        background = QLinearGradient(0, 0, 800, 450)
        background.setColorAt(0, QColor("#431113"))
        background.setColorAt(.5, QColor("#0C0607"))
        background.setColorAt(1, QColor("#210B0D"))
        p.fillPath(outline, background)
        p.save()
        p.setClipPath(outline)
        halo = QRadialGradient(400, 145, 225)
        halo.setColorAt(0, QColor("#541719"))
        halo.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(0, 0, 800, 450), halo)
        for x in range(32, 800, 40):
            self._line(p, (x, 22), (x, 420), "#321012", .5)
        for y in range(25, 450, 40):
            self._line(p, (16, y), (784, y), "#321012", .5)
        # Malha luminosa decorativa; não representa dados de sensores.
        for row in range(7):
            for x in range(16, 785, 7):
                y = 415 + row * 3 + 9 * math.sin(x / 48 + row * .25)
                p.setPen(QColor(255, 74, 54, 80 - row * 8))
                p.drawPoint(QPointF(x, y))
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#AD3227"), 1.4))
        p.drawPath(outline)
        for a, b in (((20, 16), (150, 16)), ((650, 16), (780, 16)),
                     ((20, 434), (150, 434)), ((650, 434), (780, 434))):
            self._line(p, a, b, ACCENT, 2)
        for i in range(3):
            p.fillRect(QRectF(26 + 12 * i, 26, 6, 6), QColor(ACCENT))
        self._text(p, (570, 20, 200, 20), "SISTEMA DE INSPEÇÃO", 10, MUTED,
                   spacing=1)

    def _radar(self, p):
        cx, cy = 400, 132
        p.setBrush(Qt.BrushStyle.NoBrush)
        for radius, color in ((88, "#582020"), (72, "#94382F"), (62, "#451415")):
            p.setPen(QPen(QColor(color), 1))
            p.drawEllipse(QPointF(cx, cy), radius, radius)
        for i in range(72):
            a = i * math.tau / 72
            r = 93 if i % 6 == 0 else 96
            self._line(p, (cx + r * math.cos(a), cy + r * math.sin(a)),
                       (cx + 100 * math.cos(a), cy + 100 * math.sin(a)),
                       "#FF5A48" if i % 6 == 0 else "#71352F")
        p.setPen(QPen(QColor("#8D201C"), 4))
        ring = QRectF(cx - 82, cy - 82, 164, 164)
        p.drawArc(ring, 12 * 16, 145 * 16)
        p.setPen(QPen(QColor(ACCENT), 4))
        p.drawArc(ring, self.radar_angle * 16, 76 * 16)
        p.drawPixmap(QRectF(cx - 56, cy - 56, 112, 112), self.mark,
                     QRectF(self.mark.rect()))
        for x, direction in ((280, 1), (520, -1)):
            for y, vertical in ((69, 1), (195, -1)):
                self._line(p, (x, y), (x + 18 * direction, y), ACCENT)
                self._line(p, (x, y), (x, y + 18 * vertical), ACCENT)
        for x, direction in ((72, 1), (728, -1)):
            for i in range(4):
                y = 105 + i * 14
                self._line(p, (x, y), (x + (34 + i * 9) * direction, y),
                           "#853027", 1.2)

    def _progress_bar(self, p):
        bar = QRectF(112, 326, 540, 21)
        border = QPainterPath()
        border.addRoundedRect(bar, 5, 5)
        p.fillPath(border, QColor("#230A0C"))
        p.setPen(QPen(QColor("#AD3227"), 1.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(border)
        inner = bar.adjusted(4, 4, -4, -4)
        length = inner.width() * self.progress / 100
        p.save()
        p.setClipRect(QRectF(inner.x(), inner.y(), length, inner.height()))
        gradient = QLinearGradient(inner.left(), 0, inner.right(), 0)
        gradient.setColorAt(0, QColor("#AC281F"))
        gradient.setColorAt(.65, QColor(ACCENT))
        gradient.setColorAt(1, QColor("#FFB5A4"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(gradient)
        for i in range(0, 560, 23):
            x = inner.x() + i
            y = inner.y()
            p.drawPolygon(QPolygonF([QPointF(x + 7, y), QPointF(x + 22, y),
                                    QPointF(x + 15, inner.bottom()),
                                    QPointF(x, inner.bottom())]))
        p.restore()
        self._text(p, (664, 319, 82, 34), f"{self.progress:02d}%", 23, ACCENT,
                   bold=True)
        for i, (stage, lower, upper) in enumerate(STAGES):
            x = 48 + i * 188
            done = self.progress >= upper
            active = lower <= self.progress < upper
            color = ACCENT if done or active else "#95726D"
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(color), 1.6))
            p.drawEllipse(QPointF(x + 12, 371), 9, 9)
            if done:
                self._line(p, (x+7, 371), (x+11, 375), ACCENT, 1.6)
                self._line(p, (x+11, 375), (x+18, 367), ACCENT, 1.6)
            elif active:
                p.setBrush(QColor(ACCENT))
                p.drawEllipse(QPointF(x+12, 371), 3, 3)
            self._text(p, (x+25, 360, 150, 22), stage, 13,
                       WHITE if active or done else MUTED)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.scale(self.width() / DESIGN_WIDTH, self.height() / DESIGN_HEIGHT)
        self._frame(p)
        self._radar(p)
        # Mesma composição tipográfica da marca do cabeçalho.
        font = QFont("Georgia")
        font.setPixelSize(45)
        font.setBold(True)
        p.setFont(font)
        left, right = BRAND_NAME.split("LED", 1)
        metrics = p.fontMetrics()
        x = (800 - metrics.horizontalAdvance(left + "LED" + right)) / 2
        p.setPen(QColor(WHITE))
        p.drawText(QPointF(x, 265), left)
        p.setPen(QColor(ACCENT))
        p.drawText(QPointF(x + metrics.horizontalAdvance(left), 265), "LED" + right)
        self._text(p, (40, 273, 720, 22), BRAND_SUBTITLE, 15, WHITE,
                   bold=True, spacing=3)
        self._text(p, (40, 299, 720, 20), self.message, 12, MUTED, spacing=1.5)
        self._progress_bar(p)
        self._text(p, (160, 390, 480, 20),
                   "PREPARAÇÃO LOCAL DO SISTEMA", 10, MUTED, spacing=1)
        p.end()



class StartupSequence(QObject):
    """Apresenta etapas reais da abertura no thread gráfico.

    A primeira pintura antecede as importações da janela. Cada etapa
    é agendada uma vez no event loop; não há espera artificial nem
    segundo executor de visão. A câmera inicia pelo controlador existente.
    """

    def __init__(self, app: QApplication, window_factory: Callable[[], QWidget]):
        super().__init__(app)
        self.app = app
        self.window_factory = window_factory
        self.splash = BootSplash()
        self.window = None
        self.started = False
        self.finished = False
        self._phase = "initial"
        self._deadline = None
        self._connections = []
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self._tick)
        self.app.aboutToQuit.connect(self._dispose)

    def start(self):
        if self.started:
            return
        self.started = True
        self.splash.center_on_screen()
        self.splash.show()
        self.splash.set_progress(0, "CARREGANDO INTERFACE ODIN - LED")
        self.splash.repaint()
        self.timer.start()
        QTimer.singleShot(0, self._build_window)

    def _schedule(self, progress, message, callback):
        self.splash.set_progress(progress, message)
        self.splash.repaint()
        QTimer.singleShot(0, callback)

    def _dispose(self):
        self.finished = True
        self.timer.stop()
        self.splash.hide()
        self._deadline = None
        for signal, slot in self._connections:
            signal.disconnect(slot)
        self._connections.clear()

    def _listen(self, signal, slot):
        signal.connect(slot)
        self._connections.append((signal, slot))

    def _tick(self):
        self.splash.animate_radar()
        if self._deadline is not None and monotonic() >= self._deadline:
            self._show_window(False)

    def _fatal(self, exc):
        self._dispose()
        QMessageBox.critical(None, WINDOW_TITLE,
                             f"Não foi possível iniciar o ODIN - LED:\n{exc}")
        self.app.exit(1)

    def _build_window(self):
        if self.finished:
            return
        try:
            self.window = self.window_factory()
            self._schedule(30, "VERIFICANDO PROJETO E AUTOMAÇÕES F2",
                           self._prepare_project)
        except Exception as exc:
            self._fatal(exc)

    def _prepare_project(self):
        if self.finished:
            return
        try:
            self.window.prepare_startup()
            self._schedule(48, "CARREGANDO HISTÓRICO DO TURNO",
                           self._restore_history)
        except Exception as exc:
            self._fatal(exc)

    def _restore_history(self):
        if self.finished:
            return
        try:
            self.window._load_production_history()
            self._schedule(60, "PROCURANDO CÂMERA", self._start_camera)
        except Exception as exc:
            self._fatal(exc)

    def _start_camera(self):
        if self.finished:
            return
        try:
            self._phase = "camera"
            self._deadline = monotonic() + STARTUP_PHASE_TIMEOUT_S
            camera = self.window.camera
            self._listen(camera.state_changed, self._camera_state)
            self._listen(camera.status_changed, self._camera_status)
            self._listen(camera.selection_required, self._manual_selection)
            self._listen(self.window.startup_frame_ready, self._frame_ready)
            self._listen(self.window.startup_f2_prepared, self._f2_prepared)
            self.window.start_preferred_camera()
            if camera.state == "idle" and not self.finished:
                self._show_window(False)
        except Exception as exc:
            self._fatal(exc)

    def _camera_state(self, state):
        if self.finished:
            return
        if state in ("idle", "canceling", "stopping", "stop_error"):
            self._show_window(False)
        elif self._phase == "camera":
            if state == "handoff":
                self.splash.set_progress(74, "CONECTANDO CÂMERA")
            elif state == "live":
                self.splash.set_progress(85, "AGUARDANDO PRIMEIRO FRAME VÁLIDO")

    def _camera_status(self, message):
        if not self.finished and self._phase == "camera":
            # Display genuine discovery/driver messages, without estimating
            # progress from time or restarting capture.
            self.splash.set_progress(self.splash.progress, message.upper())

    def _manual_selection(self):
        self._show_window(False)

    def _frame_ready(self, phase):
        if self.finished or self._phase != "camera":
            return
        if phase == "f2_preparing":
            self._phase = "f2"
            self._deadline = monotonic() + STARTUP_PHASE_TIMEOUT_S
            self.splash.set_progress(90, "PREPARANDO MOTOR DE INSPEÇÃO F2")
        elif phase == "f2_error":
            self._show_window(False)
        else:
            self._show_window(True, "CÂMERA PRONTA · PARAMETRIZAÇÃO")

    def _f2_prepared(self, ready):
        if not self.finished and self._phase == "f2":
            self._show_window(ready, "PRODUÇÃO F2 PRONTA")

    def _show_window(self, ready, message="INTERFACE PRONTA"):
        if self.finished:
            return
        try:
            if ready:
                self.splash.set_progress(100, message)
                self.splash.repaint()
            self.window.showFullScreen()
            self._dispose()
        except Exception as exc:
            self._fatal(exc)


def _create_main_window():
    # Importação tardia, depois da primeira pintura da splash.
    from src.ui.qt.main_window import MainWindow
    return MainWindow()


def run(argv=None) -> int:
    configure_windows_identity()
    app = QApplication(argv or [])
    app.setDesktopFileName(DESKTOP_FILE_NAME)
    app.setApplicationName(BRAND_NAME)
    app.setApplicationDisplayName(WINDOW_TITLE)
    app.setWindowIcon(application_icon())
    startup = StartupSequence(app, _create_main_window)
    startup.start()
    return app.exec()
