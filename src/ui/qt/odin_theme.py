"""Tema ODIN - LED: identidade rubra sobre superfícies escuras no PySide6."""
from pathlib import Path

_ASSETS = Path(__file__).resolve().with_name("assets").as_posix()

BRAND_NAME = "ODIN - LED"
BRAND_SUBTITLE = "OBSERVADOR DIGITAL INTELIGENTE"
WINDOW_TITLE = f"{BRAND_NAME} {BRAND_SUBTITLE}"

# Gradientes de baixo contraste simulam luz nas bordas sem efeitos
# gráficos ou sombras sobre as imagens. As métricas dos controles são
# mantidas para preservar os breakpoints e os testes de geometria.
STYLES = """
QMainWindow, QDialog, QWidget#root {
    background: #0C0607; color: #FFF4F2;
    font-family: "Segoe UI", "Arial"; font-size: 12px;
}
QLabel { color: #FFF4F2; }
QLabel#subtitle, QLabel#hint { color: #D7B5B0; }
QFrame#headerBar {
    background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
        stop:0 #230A0C, stop:0.48 #160809, stop:1 #0C0607);
    border: none; border-bottom: 1px solid #D52A21;
}
QLabel#odinTitle {
    color: #FFF8F6; font-family: Georgia, "Segoe UI"; font-size: 23px;
    font-weight: 700; padding-left: 2px;
}
QLabel#odinSection {
    color: #F3D6D1; font-size: 11px; font-weight: 600; padding-left: 10px;
    border-left: 1px solid #94382F;
}
QFrame#imageCard {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #431113, stop:0.13 #210B0D, stop:0.87 #130708, stop:1 #451214);
    border: 1px solid #AD3227; border-radius: 8px;
    border-top-color: #FF5A48; border-bottom-color: #E63B2C;
}
QFrame#imageCard[verdict="NG"] {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #352330, stop:0.14 #161a26, stop:0.87 #10141e, stop:1 #351d2b);
    border: 1px solid #b34d62; border-top-color: #ed7a87; border-radius: 8px;
}
QFrame#toolbarCard, QFrame#statusCard, QFrame#expertsCard, QFrame#reviewLeft {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #311012, stop:0.17 #210C0D, stop:0.88 #180809, stop:1 #2B0D0F);
    border: 1px solid #71352F; border-radius: 7px;
    border-top-color: #A04036;
}
QFrame#reviewLeft {
    border-color: #B73329; border-bottom-color: #D62E24;
}
QFrame#reviewLeft QFrame#statusCard {
    background: transparent; border: none;
}
QFrame#expertsCard {
    border: 1px solid #B73329; border-top: 2px solid #FF4934;
    border-bottom-color: #D62E24;
}
QFrame#diagnosisCard {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #411315, stop:0.22 #290C0F, stop:1 #200B0D);
    border: 1px solid #8E3A32;
    border-left: 3px solid #FF5743; border-radius: 6px;
}
QLabel#imageHeading, QLabel#expertsHeading {
    color: #FFF8F5; font-weight: 700; font-size: 13px;
}
QLabel#expertsNetwork { color: #FF8A78; font-size: 11px; font-weight: 600; }
QLabel#expertsHint { color: #D7B5B0; font-size: 11px; }
QLabel#analysisElapsed { color: #FFAA96; font-weight: 600; }
QLabel#autoStatus { color: #E6C7C3; font-size: 11px; }
QFrame#telemetryDivider { border: none; background: #76312B; }
QPushButton, QToolButton {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #582020, stop:0.08 #461619, stop:0.50 #321012,
        stop:0.92 #240C0E, stop:1 #411316);
    color: #FFF7F5; padding: 4px 8px;
    border: 1px solid #A4473C; border-radius: 5px;
    border-bottom-color: #75312B;
    font-weight: 600; min-height: 18px;
}
QPushButton:hover, QToolButton:hover {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #8B2820, stop:0.14 #681C19, stop:0.85 #451415, stop:1 #76221D);
    border-color: #FF6751;
}
QPushButton:pressed, QToolButton:pressed {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #24090C, stop:1 #541719);
    border-color: #E44332;
}
QPushButton:focus, QToolButton:focus, QComboBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #FF8A73;
}
QPushButton#roiTool:checked {
    background-color: #641919;
    border: 2px solid #FF5A48;
}
QPushButton#primaryAction {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #BE3024, stop:0.09 #AC281F, stop:0.48 #6F1718,
        stop:0.9 #85201C, stop:1 #D33527);
    border: 1px solid #FF8D75; color: #FFF8F4;
}
QPushButton#primaryAction:hover {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #E94A37, stop:0.5 #99201B, stop:1 #D63A29);
    border-color: #FFB5A4;
}
QPushButton#primaryAction:pressed {
    background: #6A1517; border-color: #F24A36;
}
QPushButton:disabled, QToolButton:disabled,
QPushButton#primaryAction:disabled {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #2C1B1C, stop:1 #1B1011);
    color: #A78A87; border-color: #53302E;
}
QComboBox, QDoubleSpinBox, QSpinBox {
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #170809, stop:0.5 #260C0E, stop:1 #361113);
    color: #FFF3F1; padding: 4px 7px;
    border: 1px solid #954238; border-radius: 5px; min-height: 18px;
}
QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover { border-color: #EB4B38; }
QComboBox:disabled, QDoubleSpinBox:disabled { background: #241617; color: #A38C88; }
QComboBox QAbstractItemView {
    background: #220B0D; color: #FFF4F2;
    selection-background-color: #8D201C;
    border: 1px solid #A24438;
}
QCheckBox { color: #EFD6D3; spacing: 8px; }
QCheckBox::indicator {
    width: 16px; height: 16px; border: 1px solid #AD3227;
    border-radius: 4px; background: #130708;
}
QCheckBox::indicator:unchecked:hover { border-color: #FF8D75; background: #321012; }
QCheckBox::indicator:checked {
    background: #BE3024; border-color: #FF5A48;
    image: url("@ASSETS@/check.svg");
}
QCheckBox::indicator:checked:hover { background: #D33527; border-color: #FFB5A4; }
QCheckBox::indicator:indeterminate {
    background: #BE3024; border-color: #FF5A48;
    image: url("@ASSETS@/check_mixed.svg");
}
QCheckBox:disabled { color: #A78A87; }
QCheckBox::indicator:disabled { background: #241617; border-color: #53302E; }
QCheckBox::indicator:checked:disabled, QCheckBox::indicator:indeterminate:disabled {
    background: #53302E; border-color: #95726D;
}
QLineEdit#shiftTimeField {
    background: #160809; color: #FFF4F2; border: 1px solid #94382F;
    border-radius: 5px; padding: 5px; font-weight: 700;
}
QLineEdit#shiftTimeField:focus { border-color: #FF8D75; }
QFrame#settingsCard {
    background: #210B0D; border: 1px solid #73302A; border-radius: 7px;
}
QLabel#cameraSliderValue { color: #FFB5A4; font-weight: 700; }
QSlider#settingsSlider::groove:horizontal {
    height: 7px; border-radius: 3px; background: #53302E;
}
QSlider#settingsSlider::sub-page:horizontal { background: #D33527; border-radius: 3px; }
QSlider#settingsSlider::handle:horizontal {
    background: #FF5A48; border: 1px solid #FFB5A4;
    width: 17px; margin: -6px 0; border-radius: 8px;
}
QSlider#settingsSlider::handle:horizontal:disabled { background: #95726D; border-color: #53302E; }
QSlider#settingsSlider::sub-page:horizontal:disabled { background: #73302A; }
QLabel#image, QLabel#fullscreenImage {
    background: #090506; border: 1px solid #73302A;
    border-top-color: #3E1A1A; border-radius: 5px; color: #C4A7A4;
}
QMenu { background: #220B0D; color: #FFF4F2; border: 1px solid #AC3F33; }
QMenu::item { padding: 6px 16px; }
QMenu::item:selected { background: #8D201C; }
QToolTip { background: #341013; color: #FFF6F3; border: 1px solid #A9342C; }
QPlainTextEdit, QTableWidget, QListWidget, QLineEdit { background: #130708; color: #FFF4F2; border: 1px solid #73302A; border-radius: 5px; gridline-color: #73302A; }
QHeaderView::section { background: #411316; color: #F3D6D1; border: 0; padding: 5px; }
QScrollBar:vertical { background: #130708; width: 10px; }
QScrollBar::handle:vertical { background: #8D332C; min-height: 20px; border-radius: 4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
""".replace("@ASSETS@", _ASSETS)


def f2_result_panel_style(verdict: str) -> str:
    """Operator-only full-surface status colors; no judgment logic."""
    background, border = {
        "NA": ("#505862", "#98A2AF"),
        "OK": ("#15803D", "#86EFAC"),
        "NG": ("#B91C1C", "#FCA5A5"),
        "PREVIOUS_OK": ("#14532D", "#4D9865"),
        "PREVIOUS_NG": ("#7F1D1D", "#C96A6A"),
    }[verdict]
    return (
        f"QFrame#f2ResultPanel {{ background-color: {background}; "
        f"border: 2px solid {border}; border-radius: 8px; }} "
        "QLabel#f2BoardStatus, QLabel#f2ResultDetail, QLabel#f2Elapsed, "
        "QLabel#f2PreviousResult, QLabel#f2MetricTitle, QLabel#f2MetricValue { "
        "background: transparent; border: none; color: #FFFFFF; } "
        "QLabel#f2BoardStatus, QLabel#f2PreviousResult { font-size: 20px; font-weight: 700; } "
        "QLabel#f2ResultDetail, QLabel#f2Elapsed { font-size: 16px; } "
        "QLabel#f2MetricTitle { font-size: 13px; font-weight: 700; } "
        "QLabel#f2MetricValue { font-size: 34px; font-weight: 700; }"
    )


def verdict_style(verdict: str) -> str:
    """Cores do resultado real, nunca do nome do painel NG Image."""
    top, middle, bottom, border, text = {
        "OK": ("#246448", "#103c30", "#15573f", "#51c78d", "#9af1c4"),
        "NG": ("#773540", "#481d29", "#652b3a", "#e87181", "#ffbdc4"),
        "NA": ("#434343", "#292929", "#353535", "#777777", "#E6E6E6"),
    }[verdict]
    return (
        f"background: qlineargradient(x1:0,y1:0,x2:0,y2:1, "
        f"stop:0 {top}, stop:0.15 {middle}, stop:0.80 {middle}, stop:1 {bottom}); "
        f"color: {text}; border: 1px solid {border}; border-radius: 5px; "
        "padding: 2px 7px; font-size: 21px; font-weight: 700;"
    )




def odin_icon(symbol: str, size: int = 15, *, accent: str = "#FF5A48"):
    """Ícones vetoriais simples desenhados pelo Qt, sem assets externos."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF

    icon = QIcon()
    for mode, color in (
        (QIcon.Mode.Normal, accent),
        (QIcon.Mode.Disabled, "#95726D"),
    ):
        pixmap = QPixmap(size * 2, size * 2)
        pixmap.setDevicePixelRatio(2)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(size / 24, size / 24)
        pen = QPen(QColor(color), 1.7)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)

        def line(x1, y1, x2, y2):
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

        def polygon(points):
            painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))

        if symbol == "mark":
            polygon([(2, 21), (12, 3), (22, 21), (12, 15)])
            line(7, 12, 17, 12)
            line(8, 8, 16, 20)
            line(16, 8, 8, 20)
        elif symbol == "play":
            polygon([(7, 4), (20, 12), (7, 20)])
        elif symbol == "pause":
            line(8, 4, 8, 20)
            line(16, 4, 16, 20)
        elif symbol == "stop":
            painter.drawRect(QRectF(5, 5, 14, 14))
        elif symbol == "back":
            polygon([(15, 5), (5, 12), (15, 19)])
            line(19, 5, 19, 19)
        elif symbol == "forward":
            polygon([(9, 5), (19, 12), (9, 19)])
            line(5, 5, 5, 19)
        elif symbol == "image":
            painter.drawRoundedRect(QRectF(3, 3, 18, 18), 2, 2)
            painter.drawEllipse(QRectF(6, 6, 4, 4))
            line(4, 18, 11, 11)
            line(11, 11, 16, 16)
            line(16, 16, 20, 12)
        elif symbol == "layers":
            polygon([(12, 3), (22, 9), (12, 15), (2, 9)])
            line(2, 13, 12, 19)
            line(12, 19, 22, 13)
            line(2, 17, 12, 23)
            line(12, 23, 22, 17)
        elif symbol == "inspection":
            polygon([(12, 3), (22, 21), (2, 21)])
            line(12, 8, 12, 14)
            painter.drawEllipse(QRectF(11.3, 17, 1.4, 1.4))
        elif symbol == "neural":
            line(10, 8, 5, 17)
            line(14, 8, 19, 17)
            line(8, 20, 16, 20)
            for x, y in ((12, 5), (5, 19), (19, 19)):
                painter.drawEllipse(QRectF(x-3, y-3, 6, 6))
        elif symbol == "copy":
            painter.drawRoundedRect(QRectF(8, 8, 13, 13), 2, 2)
            line(4, 16, 4, 4)
            line(4, 4, 16, 4)
        elif symbol == "expand":
            for x, y, dx, dy in ((3, 3, 6, 6), (21, 3, -6, 6), (3, 21, 6, -6), (21, 21, -6, -6)):
                line(x, y, x + dx, y)
                line(x, y, x, y + dy)
        elif symbol == "circle":
            painter.drawEllipse(QRectF(4, 4, 16, 16))
        elif symbol == "segment":
            painter.drawRoundedRect(QRectF(3, 8, 18, 8), 2, 2)
        elif symbol == "move":
            line(3, 12, 21, 12)
            line(12, 3, 12, 21)
            for coords in ((3, 12, 7, 8), (3, 12, 7, 16), (21, 12, 17, 8), (21, 12, 17, 16),
                           (12, 3, 8, 7), (12, 3, 16, 7), (12, 21, 8, 17), (12, 21, 16, 17)):
                line(*coords)
        elif symbol == "polygon":
            points = [(4, 8), (14, 3), (21, 12), (15, 21), (5, 18)]
            polygon(points)
            for x, y in points:
                painter.drawEllipse(QRectF(x-1.5, y-1.5, 3, 3))
        elif symbol == "target":
            painter.drawEllipse(QRectF(4, 4, 16, 16))
            painter.drawEllipse(QRectF(9, 9, 6, 6))
            for coords in ((12, 1, 12, 5), (12, 19, 12, 23),
                           (1, 12, 5, 12), (19, 12, 23, 12)):
                line(*coords)
        elif symbol == "refresh":
            painter.drawArc(QRectF(4, 4, 16, 16), 35 * 16, 290 * 16)
            line(4, 4, 4, 11)
            line(4, 11, 11, 11)
        elif symbol == "save":
            polygon([(3, 3), (17, 3), (21, 7), (21, 21), (3, 21)])
            painter.drawRect(QRectF(7, 3, 9, 7))
            painter.drawRect(QRectF(7, 14, 10, 7))
        elif symbol == "debug":
            painter.drawRoundedRect(QRectF(7, 6, 10, 15), 4, 4)
            line(12, 10, 12, 21)
            line(9, 7, 5, 3)
            line(15, 7, 19, 3)
            for y in (10, 14, 18):
                line(3, y, 7, y)
                line(17, y, 21, y)
        elif symbol == "close":
            line(5, 5, 19, 19)
            line(19, 5, 5, 19)
        elif symbol == "camera":
            painter.drawRoundedRect(QRectF(3, 7, 18, 13), 2, 2)
            painter.drawEllipse(QRectF(8, 9, 8, 8))
            line(7, 7, 9, 4)
            line(9, 4, 15, 4)
            line(15, 4, 17, 7)
        painter.end()
        icon.addPixmap(pixmap, mode)
    return icon
