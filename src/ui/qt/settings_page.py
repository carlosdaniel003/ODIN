"""Configurações e referências LED em página interna Qt."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QListWidget,
    QMessageBox, QPushButton, QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)
from config import (
    CAMERA_FORMATS, CAMERA_ROTATIONS, CAMERA_FPS_MAX,
    CAMERA_PAN_MIN, CAMERA_PAN_MAX, CAMERA_TILT_MIN, CAMERA_TILT_MAX,
    CAMERA_IMAGE_CONTROL_MIN, CAMERA_IMAGE_CONTROL_MAX,
)
from src.platform.camera_advanced_config import _CONTROLES_AVANCADOS
from src.ui.qt.engineering_pages import RoiCanvas, page_heading


class SettingsPage(QWidget):
    back = Signal()
    changed = Signal()
    calibration = Signal()

    def __init__(self, session):
        super().__init__()
        self.session = session
        self.frame = None
        self.rois = []
        self.entries = []
        layout = QVBoxLayout(self)
        page_heading(layout, "CONFIGURAÇÕES DO SISTEMA", self.back.emit)
        body = QHBoxLayout()
        self.navigation = QListWidget()
        self.navigation.setMaximumWidth(210)
        self.navigation.setMinimumWidth(150)
        self.navigation.addItems(["Câmera", "Modo produção", "Projeto"])
        body.addWidget(self.navigation)
        self.sections = QStackedWidget()
        body.addWidget(self.sections, 1)
        layout.addLayout(body, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.camera_section = QWidget()
        self.production_section = QWidget()
        self.project_section = QWidget()
        for section in (self.camera_section, self.production_section, self.project_section):
            self.sections.addWidget(section)
        self.navigation.currentRowChanged.connect(self.sections.setCurrentIndex)
        self._build_project()
        self._build_camera()
        self._build_production()
        self.navigation.setCurrentRow(2)

    @staticmethod
    def _scroll_panel(layout):
        side = QFrame()
        side.setObjectName("toolbarCard")
        form = QVBoxLayout(side)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(side)
        layout.addWidget(scroll, 1)
        return form

    def _build_project(self):
        layout = QVBoxLayout(self.project_section)
        layout.addWidget(QLabel("PROJETO · REFERÊNCIAS E CALIBRAÇÃO"))
        self.project = QLabel()
        self.project.setWordWrap(True)
        layout.addWidget(self.project)
        row = QHBoxLayout()
        self.canvas = RoiCanvas()
        row.addWidget(self.canvas, 2)
        form = self._scroll_panel(row)
        form.addWidget(QLabel("REFERÊNCIAS ÓPTICAS"))
        self.roi = QComboBox()
        self.roi.currentIndexChanged.connect(self._show_roi)
        self.kind = QComboBox()
        for text, value in (("ACESO", "on"), ("APAGADO", "off"), ("POUCA LUZ", "low_light")):
            self.kind.addItem(text, value)
        self.scope = QComboBox()
        self.scope.addItem("Projeto", "project")
        self.scope.addItem("Global (todos os projetos)", "global")
        fields = QFormLayout()
        fields.addRow("ROI do snapshot", self.roi)
        fields.addRow("Estado real", self.kind)
        fields.addRow("Escopo", self.scope)
        form.addLayout(fields)
        self.add = QPushButton("Capturar nova referência")
        self.add.clicked.connect(lambda: self._capture())
        form.addWidget(self.add)
        self.references = QListWidget()
        form.addWidget(self.references, 1)
        replace = QPushButton("Substituir referência selecionada")
        replace.clicked.connect(lambda: self._capture(replace=True))
        form.addWidget(replace)
        remove = QPushButton("Remover referência selecionada")
        remove.clicked.connect(self._remove)
        form.addWidget(remove)
        layout.addLayout(row, 1)
        f2 = QPushButton("Calibração F2 · presença, contorno e orientações")
        f2.clicked.connect(self.calibration.emit)
        layout.addWidget(f2)

    def _build_camera(self):
        layout = QVBoxLayout(self.camera_section)
        form = self._scroll_panel(layout)
        form.addWidget(QLabel("CÂMERA · PRÓXIMA CONEXÃO"))
        self.camera_notice = QLabel()
        self.camera_notice.setWordWrap(True)
        form.addWidget(self.camera_notice)
        form.addWidget(QLabel("CAPTURA E ORIENTAÇÃO"))
        self.fps = QSpinBox()
        self.fps.setRange(0, CAMERA_FPS_MAX)
        self.fps.setSpecialValueText("Automático")
        self.format = QComboBox()
        self.format.addItems(list(CAMERA_FORMATS))
        self.rotation = QComboBox()
        for value in CAMERA_ROTATIONS:
            self.rotation.addItem(f"{value}°", value)
        fields = QFormLayout()
        fields.addRow("FPS solicitado", self.fps)
        fields.addRow("Formato", self.format)
        fields.addRow("Rotação", self.rotation)
        form.addLayout(fields)
        form.addWidget(QLabel("CONTROLES DE IMAGEM E DISPOSITIVO"))
        self.advanced = {}
        self.auto_controls = {}
        names = {
            "pan": "Pan", "tilt": "Tilt", "contrast": "Contraste",
            "sharpness": "Nitidez", "saturation": "Saturação",
            "exposure": "Exposição", "gain": "Ganho", "focus": "Foco",
            "white_balance": "Balanço de branco", "brightness": "Brilho",
            "gamma": "Gamma", "zoom": "Zoom UVC",
        }
        basic = (
            ("pan", CAMERA_PAN_MIN, CAMERA_PAN_MAX),
            ("tilt", CAMERA_TILT_MIN, CAMERA_TILT_MAX),
            *[(key, CAMERA_IMAGE_CONTROL_MIN, CAMERA_IMAGE_CONTROL_MAX)
              for key in ("contrast", "sharpness", "saturation")],
        )
        for key, low, high in (*basic, *_CONTROLES_AVANCADOS):
            row_control = QHBoxLayout()
            enabled = QCheckBox(names[key])
            value = QDoubleSpinBox()
            value.setRange(low, high)
            value.setDecimals(2)
            row_control.addWidget(enabled, 1)
            row_control.addWidget(value)
            form.addLayout(row_control)
            self.advanced[key] = (enabled, value)
            if key in ("exposure", "focus", "white_balance"):
                auto = QCheckBox(names[key] + " automática" if key != "focus" else "Foco automático")
                form.addWidget(auto)
                self.auto_controls[key] = auto
        self.save_camera = QPushButton("Salvar configuração de câmera")
        self.save_camera.clicked.connect(self._save_camera)
        form.addWidget(self.save_camera)
        form.addStretch(1)

    def _build_production(self):
        layout = QVBoxLayout(self.production_section)
        form = self._scroll_panel(layout)
        form.addWidget(QLabel("MODO PRODUÇÃO · F2"))
        note = QLabel("Preferências persistidas para a próxima abertura do F2. "
                      "O Qt continua em validação, sem registros industriais.")
        note.setWordWrap(True)
        form.addWidget(note)
        self.automatic = QCheckBox("Análise automática")
        self.tracking = QCheckBox("Rastreamento automático da placa")
        self.save_results = QCheckBox("Salvar resultados de análise (runtime legado)")
        for control in (self.automatic, self.tracking, self.save_results):
            form.addWidget(control)
        self.save_production = QPushButton("Salvar preferências de produção")
        self.save_production.clicked.connect(self._save_production)
        form.addWidget(self.save_production)
        form.addStretch(1)

    def _save_production(self):
        if QMessageBox.question(self, "Preferências F2", "Salvar para a próxima abertura da operação?") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.session.save_production_settings(
                automatic=self.automatic.isChecked(),
                tracking=self.tracking.isChecked(),
                save_results=self.save_results.isChecked(),
            )
            self.changed.emit()
            self.status.setText("Preferências F2 salvas. A validação Qt continua segregada.")
        except Exception as exc:
            self.status.setText(str(exc))

    def start(self, frame, image, camera_idle):
        self.session.refresh_references()
        self.frame = frame
        self.rois = list(self.session.draft.rois) if frame is not None else []
        self.roi.blockSignals(True)
        self.roi.clear()
        self.roi.addItems([roi.id for roi in self.rois])
        self.roi.blockSignals(False)
        if image is not None:
            self.canvas.set_image(image)
        else:
            self.canvas.clear_image()
        self._show_roi(self.roi.currentIndex())
        settings = self.session.camera_settings()
        self.fps.setValue(settings["fps"])
        self.format.setCurrentText(settings["format"])
        self.rotation.setCurrentIndex(self.rotation.findData(settings["rotation"]))
        for key, (enabled, value) in self.advanced.items():
            enabled.setChecked(settings[key + "_enabled"])
            value.setValue(settings[key])
            enabled.setEnabled(camera_idle)
            value.setEnabled(camera_idle)
        for key, checkbox in self.auto_controls.items():
            checkbox.setChecked(settings[key + "_auto"])
            checkbox.setEnabled(camera_idle)
        for widget in (self.fps, self.format, self.rotation):
            widget.setEnabled(camera_idle)
        self.save_camera.setEnabled(camera_idle)
        self.camera_notice.setText(
            "Parâmetros aplicados na próxima conexão." if camera_idle else
            "Pare a câmera para alterar os parâmetros."
        )
        production = self.session.production_settings()
        self.automatic.setChecked(production["automatic"])
        self.tracking.setChecked(production["tracking"])
        self.save_results.setChecked(production["save_results"])
        self.status.setText("Referências utilizam um snapshot fixo. Confirme o estado físico antes de salvar.")
        self.refresh()

    def refresh(self):
        draft = self.session.draft
        resolution = " × ".join(map(str, draft.resolution)) if draft.resolution else "não definida"
        self.project.setText(
            f"Projeto: {draft.name or 'não selecionado'} · Resolução mestre: {resolution} · LEDs: {len(draft.rois)}"
        )
        self.references.clear()
        self.entries.clear()
        for kind, entries in self.session.draft.references.items():
            for entry in entries:
                self.entries.append((kind, entry["scope"], entry["index"]))
                sample = entry["sample"]
                title = {"on": "ACESO", "off": "APAGADO", "low_light": "POUCA LUZ"}[kind]
                self.references.addItem(f"{title} · {entry['scope']} · {sample.get('image_path') or 'features'}")
        self.add.setEnabled(self.frame is not None and bool(self.rois) and bool(self.session.draft.name))

    def _show_roi(self, index):
        self.canvas.show_rois(self.rois, index)

    def _capture(self, replace=False):
        idx = self.roi.currentIndex()
        if self.frame is None or idx < 0:
            self.status.setText("Abra uma imagem com as ROIs do projeto.")
            return
        if replace:
            row = self.references.currentRow()
            if row < 0:
                return
            kind, scope, index = self.entries[row]
        else:
            kind, scope, index = self.kind.currentData(), self.scope.currentData(), None
        title = {"on": "ACESO", "off": "APAGADO", "low_light": "POUCA LUZ"}[kind]
        if QMessageBox.question(self, "Confirmar referência", f"Registrar {title} no escopo {scope}? Confirme o estado físico do LED.") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.session.capture_reference(self.frame, self.rois[idx], kind, scope, index)
            self.refresh()
            self.changed.emit()
            self.status.setText("Referência salva.")
        except Exception as exc:
            self.status.setText(str(exc))

    def _remove(self):
        row = self.references.currentRow()
        if row < 0:
            return
        if QMessageBox.question(self, "Remover referência", "Remover da biblioteca? A foto será preservada.") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.session.remove_reference(*self.entries[row])
            self.refresh()
            self.changed.emit()
            self.status.setText("Referência removida.")
        except Exception as exc:
            self.status.setText(str(exc))

    def _save_camera(self):
        if not self.save_camera.isEnabled():
            return
        if QMessageBox.question(self, "Configuração da câmera", "Aplicar na próxima conexão? Alterar rotação pode exigir nova calibração de projetos existentes.") != QMessageBox.StandardButton.Yes:
            return
        try:
            updates = {
                "fps": self.fps.value(),
                "fps_mode": "manual" if self.fps.value() else "auto",
                "format": self.format.currentText(),
                "rotation": self.rotation.currentData(),
            }
            for key, (enabled, value) in self.advanced.items():
                updates[key + "_enabled"] = enabled.isChecked()
                updates[key] = value.value()
            for key, checkbox in self.auto_controls.items():
                updates[key + "_auto"] = checkbox.isChecked()
            self.session.save_camera_settings(updates)
            self.status.setText("Configuração salva para próxima conexão; o serviço pode limitar a negociação.")
            self.changed.emit()
        except Exception as exc:
            self.status.setText(str(exc))
