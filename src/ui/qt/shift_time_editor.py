"""Editable time-of-day slider, independent of the F2 runtime."""
from PySide6.QtCore import QRegularExpression, QSignalBlocker, QTime, Qt
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QSlider, QVBoxLayout, QWidget


class ShiftTimeEditor(QWidget):
    def __init__(self, name):
        super().__init__()
        self.name = name
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 6)
        layout.setSpacing(4)
        header = QHBoxLayout()
        title = QLabel(name)
        title.setObjectName("imageHeading")
        header.addWidget(title)
        header.addStretch(1)
        self.field = QLineEdit("00:00")
        self.field.setObjectName("shiftTimeField")
        self.field.setAccessibleName(name + " — horário HH:mm")
        self.field.setToolTip("Digite a hora no formato HH:mm (00:00 a 23:59).")
        self.field.setPlaceholderText("HH:mm")
        self.field.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.field.setMaxLength(5)
        self.field.setFixedWidth(86)
        self.field.setValidator(QRegularExpressionValidator(
            QRegularExpression(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]"), self.field))
        header.addWidget(self.field)
        layout.addLayout(header)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName("settingsSlider")
        self.slider.setAccessibleName(name + " — início em minutos")
        self.slider.setRange(0, 1439)
        self.slider.setSingleStep(1)
        self.slider.setPageStep(60)
        self.slider.setMinimumWidth(100)
        layout.addWidget(self.slider)
        marks = QHBoxLayout()
        for index, value in enumerate(("00:00", "06:00", "12:00", "18:00", "23:59")):
            if index:
                marks.addStretch(1)
            label = QLabel(value)
            label.setObjectName("hint")
            marks.addWidget(label)
        layout.addLayout(marks)
        self.slider.valueChanged.connect(self._slider_changed)
        self.field.textChanged.connect(self._text_changed)

    def _slider_changed(self, minutes):
        with QSignalBlocker(self.field):
            self.field.setText(f"{minutes // 60:02d}:{minutes % 60:02d}")

    def _text_changed(self, text):
        if self.field.hasAcceptableInput():
            time = QTime.fromString(text, "HH:mm")
            if time.isValid():
                with QSignalBlocker(self.slider):
                    self.slider.setValue(time.hour()*60 + time.minute())

    def setTime(self, time):
        if not time.isValid():
            raise ValueError(f"{self.name}: horário inválido.")
        self.slider.setValue(time.hour()*60 + time.minute())
        self._slider_changed(self.slider.value())

    def time(self):
        if not self.field.hasAcceptableInput():
            raise ValueError(f"{self.name}: digite um horário válido no formato HH:mm.")
        time = QTime.fromString(self.field.text(), "HH:mm")
        if not time.isValid():
            raise ValueError(f"{self.name}: horário inválido.")
        return time
