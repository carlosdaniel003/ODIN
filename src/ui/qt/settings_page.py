"""Configurações e referências LED em página interna Qt."""
from __future__ import annotations

import time
from PySide6.QtCore import Signal, QSize, Qt, QTime
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QListWidget,
    QFileDialog, QMessageBox, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget, QSizePolicy,
)
from config import (
    CAMERA_FORMATS, CAMERA_ROTATIONS, CAMERA_FPS_MAX,
    CAMERA_PAN_MIN, CAMERA_PAN_MAX, CAMERA_TILT_MIN, CAMERA_TILT_MAX,
    CAMERA_IMAGE_CONTROL_MIN, CAMERA_IMAGE_CONTROL_MAX,
)
from src.platform.camera_advanced_config import _CONTROLES_AVANCADOS
from src.ui.qt.engineering_pages import page_heading
from src.infra.image_io import carregar_imagem_opencv
from src.ui.qt.reference_gallery import ReferenceCard
from src.ui.qt.camera_settings_controls import CameraSlider, AUTO_STATUS, verify_camera_updates, driver_description
from src.ui.qt.f2_calibration import F2Calibration
from src.ui.qt.shift_time_editor import ShiftTimeEditor
from src.platform.f2_board_presence_references import F2_BOARD_REF_SLOTS
from src.platform.f2_tracking_orientation_references import F2_ORIENTATION_SLOTS, referencia_orientacao_calibrada
from src.platform.reference_project_store import MAX_REFERENCIAS_POR_ESTADO
from src.platform.led_project_preview_store import localizar_arquivo_preview_projeto_led


class SettingsPage(QWidget):
    back = Signal()
    changed = Signal()
    calibration = Signal(str)
    draw_board = Signal(str)
    reference_requested = Signal(str, int)

    def __init__(self, session, frame_provider=None, image_converter=None, camera_controller=None):
        super().__init__()
        self.session = session
        self.frame_provider = frame_provider
        self.convert = image_converter
        self.camera_controller = camera_controller
        self.camera_original = None
        self.camera_dirty = False
        self.camera_waiting = False
        self.camera_live = False
        self._camera_batch = {}
        self._camera_before = None
        self._camera_verified = set()
        self._camera_failures = set()
        self._camera_restoring = False
        self._last_camera_preview = 0.0
        self.f2_calibration = F2Calibration(session)
        layout = QVBoxLayout(self)
        page_heading(layout, "CONFIGURAÇÕES DO SISTEMA", self._leave)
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
        self.navigation.currentRowChanged.connect(self._navigate)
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
        outer = QVBoxLayout(self.project_section)
        layout = self._scroll_panel(outer)
        layout.addWidget(QLabel("PROJETO · REFERÊNCIAS E CALIBRAÇÃO"))
        self.project = QLabel()
        self.project.setWordWrap(True)
        layout.addWidget(self.project)
        self.gallery_notice = QLabel()
        self.gallery_notice.setWordWrap(True)
        layout.addWidget(self.gallery_notice)
        self.board_cards = {}
        self.project_card = ReferenceCard("Foto principal do projeto", "Capturar foto principal")
        self.project_card.clicked.connect(self._capture_project_photo)
        import_project = QPushButton("Importar foto principal")
        import_project.clicked.connect(self._import_project_photo)
        self.project_card.layout().addWidget(import_project)
        self.contour_card = ReferenceCard("Contorno canônico · 0°", "Editar contorno")
        self.contour_slot = "board_on"
        self.contour_card.clicked.connect(lambda: self.draw_board.emit(self.contour_slot))
        self._board_photo_actions(self.contour_card, lambda: self.contour_slot)
        summary = QHBoxLayout()
        summary.addWidget(self.project_card, 1)
        summary.addWidget(self.contour_card, 1)
        layout.addLayout(summary)
        for heading, slots, titles in (
            ("PRESENÇA DA PLACA", F2_BOARD_REF_SLOTS, ("Placa fixa ligada", "Placa fixa desligada", "Placa fora do suporte")),
            ("ORIENTAÇÕES REAIS DA PLACA", F2_ORIENTATION_SLOTS, ("90°", "180°", "270°")),
        ):
            layout.addWidget(QLabel(heading))
            cards = QHBoxLayout()
            for slot, title in zip(slots, titles):
                if slot in F2_BOARD_REF_SLOTS:
                    card = ReferenceCard(title, "Capturar frame" if slot == "empty_support" else "Desenhar placa")
                    if slot == "empty_support":
                        card.clicked.connect(lambda slot=slot: self._capture_board_photo(slot))
                    else:
                        card.clicked.connect(lambda slot=slot: self.draw_board.emit(slot))
                    self._board_photo_actions(card, lambda slot=slot: slot, capture=slot != "empty_support")
                else:
                    card = ReferenceCard(title, "Desenhar placa")
                    card.clicked.connect(lambda slot=slot: self.calibration.emit(slot))
                    self._board_photo_actions(card, lambda slot=slot: slot)
                self.board_cards[slot] = card
                cards.addWidget(card, 1)
            layout.addLayout(cards)
        self.optical_cards = {}
        for kind, title in (("on", "LED ACESO"), ("off", "LED APAGADO"), ("low_light", "LED COM POUCA LUZ")):
            layout.addWidget(QLabel(title))
            cards = QHBoxLayout()
            for index in range(MAX_REFERENCIAS_POR_ESTADO):
                card = ReferenceCard(f"Referência {index + 1}", "Configurar referência")
                card.clicked.connect(lambda kind=kind, index=index: self.reference_requested.emit(kind, index))
                card.removed.connect(lambda kind=kind, index=index: self._remove_card(kind, index))
                self.optical_cards[kind, index] = card
                cards.addWidget(card, 1)
            layout.addLayout(cards)
    def _board_photo_actions(self, card, slot_provider, *, capture=True):
        if capture:
            button = QPushButton("Capturar frame")
            button.clicked.connect(lambda checked=False: self._capture_board_photo(slot_provider()))
            card.layout().addWidget(button)
        button = QPushButton("Carregar imagem")
        button.clicked.connect(lambda checked=False: self._import_board_photo(slot_provider()))
        card.layout().addWidget(button)
        card.removed.connect(lambda: self._remove_board_photo(slot_provider()))

    def _capture_board_photo(self, slot):
        try:
            self._save_board_photo(slot, self._latest_frame())
        except Exception as exc:
            self.status.setText(str(exc))

    def _import_board_photo(self, slot):
        try:
            frame = self._choose_image()
            if frame is not None:
                self._save_board_photo(slot, frame)
        except Exception as exc:
            self.status.setText(str(exc))

    def _save_board_photo(self, slot, frame):
        previous_resolution = self.session.draft.resolution
        self.f2_calibration.save_photo(slot, frame)
        if self.session.draft.resolution != previous_resolution:
            self.refresh()
        self.refresh_board_gallery()
        self.changed.emit()
        self.status.setText("Fotografia angular atualizada. Desenhe/alinhe a placa e confirme a calibração."
                            if slot in F2_ORIENTATION_SLOTS else
                            "Fotografia de presença atualizada. Contorno compartilhado preservado.")

    def _remove_board_photo(self, slot):
        if QMessageBox.question(self, "Remover fotografia",
                                "Remover esta foto de referência? O contorno compartilhado e os arquivos anteriores serão preservados."
                                ) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.f2_calibration.remove_photo(slot)
            self.refresh_board_gallery()
            self.changed.emit()
            self.status.setText("Fotografia removida.")
        except Exception as exc:
            self.status.setText(str(exc))

    @staticmethod
    def _settings_card(parent, title, description=None):
        card = QFrame()
        card.setObjectName("settingsCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(7)
        heading = QLabel(title)
        heading.setObjectName("imageHeading")
        layout.addWidget(heading)
        if description:
            note = QLabel(description)
            note.setObjectName("hint")
            note.setWordWrap(True)
            layout.addWidget(note)
        parent.addWidget(card)
        return layout

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "camera_body") and hasattr(self, "production_body"):
            wide = self.width() >= 1180
            direction = QHBoxLayout.Direction.LeftToRight if wide else QHBoxLayout.Direction.TopToBottom
            self.camera_body.setDirection(direction)
            self.production_body.setDirection(direction)

    def _build_camera(self):
        layout = QVBoxLayout(self.camera_section)
        layout.setContentsMargins(0, 0, 0, 0)
        self.camera_body = QHBoxLayout()
        self.camera_body.setSpacing(10)
        layout.addLayout(self.camera_body, 1)
        preview_column = QVBoxLayout()
        preview = self._settings_card(preview_column, "CÂMERA AO VIVO")
        self.camera_preview = QLabel("Câmera parada")
        self.camera_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.camera_preview.setMinimumHeight(130)
        self.camera_preview.setMaximumHeight(280)
        self.camera_preview.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.camera_preview.setObjectName("image")
        preview.addWidget(self.camera_preview, 1)
        self.camera_profile = QLabel()
        self.camera_profile.setWordWrap(True)
        preview.addWidget(self.camera_profile)
        self.camera_notice = QLabel()
        self.camera_notice.setWordWrap(True)
        self.camera_notice.setObjectName("hint")
        preview.addWidget(self.camera_notice)
        self.camera_body.addLayout(preview_column, 2)
        controls_column = QVBoxLayout()
        self.camera_body.addLayout(controls_column, 3)
        form = self._scroll_panel(controls_column)
        capture = self._settings_card(form, "CAPTURA E ORIENTAÇÃO",
                                      "Disponível com a câmera parada.")
        self.fps = CameraSlider(0, CAMERA_FPS_MAX, integer=True)
        self.fps.slider.setAccessibleName("FPS solicitado")
        capture.addWidget(QLabel("FPS solicitado"))
        capture.addWidget(self.fps)
        self.format = QComboBox()
        self.format.addItems(list(CAMERA_FORMATS))
        self.rotation = QComboBox()
        for value in CAMERA_ROTATIONS:
            self.rotation.addItem(f"{value}°", value)
        fields = QFormLayout()
        fields.addRow("Formato", self.format)
        fields.addRow("Rotação", self.rotation)
        capture.addLayout(fields)
        self.advanced = {}
        self.auto_controls = {}
        self.hardware_status = {}
        names = {
            "pan": "Pan (horizontal)", "tilt": "Tilt (vertical)", "contrast": "Contraste",
            "sharpness": "Nitidez", "saturation": "Saturação",
            "exposure": "Exposição", "gain": "Ganho", "focus": "Foco",
            "white_balance": "Balanço de branco", "brightness": "Brilho",
            "gamma": "Gamma", "zoom": "Zoom UVC",
        }
        bounds = dict((key, (low, high)) for key, low, high in (
            ("pan", CAMERA_PAN_MIN, CAMERA_PAN_MAX),
            ("tilt", CAMERA_TILT_MIN, CAMERA_TILT_MAX),
            *[(key, CAMERA_IMAGE_CONTROL_MIN, CAMERA_IMAGE_CONTROL_MAX)
              for key in ("contrast", "sharpness", "saturation")],
            *_CONTROLES_AVANCADOS))
        for title, keys in (
            ("LUZ E EXPOSIÇÃO", ("brightness", "exposure", "gain", "gamma")),
            ("COR E DEFINIÇÃO", ("contrast", "saturation", "sharpness", "white_balance")),
            ("FOCO E POSICIONAMENTO", ("focus", "zoom", "pan", "tilt")),
        ):
            group = self._settings_card(form, title)
            for key in keys:
                enabled = QCheckBox(names[key] + " · manual")
                group.addWidget(enabled)
                if key in AUTO_STATUS:
                    auto = QCheckBox("Automático")
                    group.addWidget(auto)
                    self.auto_controls[key] = auto
                    auto.clicked.connect(lambda checked, manual=enabled: manual.setChecked(False) if checked else None)
                    enabled.clicked.connect(lambda checked, automatic=auto: automatic.setChecked(False) if checked else None)
                value = CameraSlider(*bounds[key])
                value.slider.setAccessibleName(names[key])
                group.addWidget(value)
                readback = QLabel("Compatibilidade ainda não verificada")
                readback.setWordWrap(True)
                readback.setObjectName("hint")
                group.addWidget(readback)
                self.hardware_status[key] = readback
                self.advanced[key] = (enabled, value)
                enabled.toggled.connect(lambda checked, name=key: self._sync_camera_control(name))
        form.addStretch(1)
        actions = QHBoxLayout()
        self.apply_camera = QPushButton("Aplicar e verificar")
        self.apply_camera.clicked.connect(self._apply_camera)
        self.restore_camera = QPushButton("Restaurar")
        self.restore_camera.clicked.connect(self._restore_camera)
        self.save_camera = QPushButton("Salvar")
        self.save_camera.setObjectName("primaryAction")
        self.save_camera.clicked.connect(self._save_camera)
        for button in (self.apply_camera, self.restore_camera, self.save_camera):
            actions.addWidget(button)
        layout.addLayout(actions)
        self.stop_camera = QPushButton("Descartar ajustes temporários e parar câmera")
        self.stop_camera.clicked.connect(self._discard_and_stop_camera)
        self.stop_camera.hide()
        layout.addWidget(self.stop_camera)

    def _build_production(self):
        layout = QVBoxLayout(self.production_section)
        layout.setContentsMargins(0, 0, 0, 0)
        form = self._scroll_panel(layout)
        self.production_body = QHBoxLayout()
        self.production_body.setSpacing(10)
        form.addLayout(self.production_body)
        left, right = QVBoxLayout(), QVBoxLayout()
        self.production_body.addLayout(left, 1)
        self.production_body.addLayout(right, 1)
        automatic = self._settings_card(left, "AUTOMAÇÃO F2",
            "Estas duas opções iniciam habilitadas sempre que o ODIN abre.")
        self.automatic = QCheckBox("Análise automática")
        self.tracking = QCheckBox("Rastreamento automático da placa")
        for control, description in ((self.automatic, "Inicia a inspeção ao detectar a placa energizada."),
                                     (self.tracking, "Acompanha posição e orientação da placa.")):
            automatic.addWidget(control)
            note = QLabel(description)
            note.setWordWrap(True)
            note.setObjectName("hint")
            automatic.addWidget(note)
        storage = self._settings_card(left, "EVIDÊNCIAS E REGISTROS",
                                     "Log: 1.000 ciclos por arquivo · até 10 arquivos.")
        self.save_results = QCheckBox("Salvar fotos NG automaticamente")
        storage.addWidget(self.save_results)
        note = QLabel("Retém as 200 imagens automáticas mais recentes. O Qt continua em validação segregada.")
        note.setWordWrap(True)
        note.setObjectName("hint")
        storage.addWidget(note)
        shifts = self._settings_card(right, "TURNOS · HORÁRIO LOCAL",
                                    "Arraste a barra ou digite HH:mm. Os contadores zeram no início de cada turno.")
        self.shift_times = []
        for index in range(1, 4):
            editor = ShiftTimeEditor(f"{index}º turno")
            shifts.addWidget(editor)
            self.shift_times.append(editor)
        note = QLabel("Cada turno termina no início do próximo. Confira o horário do terceiro turno.")
        note.setWordWrap(True)
        note.setObjectName("hint")
        shifts.addWidget(note)
        left.addStretch(1)
        right.addStretch(1)
        form.addStretch(1)
        self.save_production = QPushButton("Salvar preferências de produção")
        self.save_production.setObjectName("primaryAction")
        self.save_production.clicked.connect(self._save_production)
        layout.addWidget(self.save_production)

    def _save_production(self):
        try:
            shift_starts = [editor.time().toString("HH:mm") for editor in self.shift_times]
            if QMessageBox.question(self, "Preferências F2", "Salvar para a próxima abertura da operação?") != QMessageBox.StandardButton.Yes:
                return
            self.session.save_production_settings(
                automatic=self.automatic.isChecked(),
                tracking=self.tracking.isChecked(),
                save_results=self.save_results.isChecked(),
                shift_starts=shift_starts,
            )
            self.changed.emit()
            self.status.setText("Preferências F2 salvas. A validação Qt continua segregada.")
        except Exception as exc:
            self.status.setText(str(exc))

    def start(self, frame, image, camera_idle):
        self.session.refresh_references()
        settings = self.session.camera_settings()
        self.camera_live = not camera_idle and self.camera_controller is not None
        self.camera_original = None
        self.camera_dirty = False
        self.camera_waiting = False
        self._camera_batch = {}
        self._camera_before = None
        self._camera_verified.clear()
        self._camera_failures.clear()
        self._camera_restoring = False
        self._last_camera_preview = 0.0
        self.camera_preview.clear()
        self.camera_preview.setText("Aguardando câmera" if self.camera_live else "Câmera parada")
        self.camera_profile.clear()
        for label in self.hardware_status.values():
            label.setText("Compatibilidade ainda não verificada")
        context = self.camera_controller.live_control_context() if self.camera_live else None
        if context:
            self.camera_original = dict(context["settings"])
            for key in self._manual_updates_keys():
                if key in self.camera_original:
                    settings[key] = self.camera_original[key]
            for key, value in context["values"].items():
                if key in self.advanced and not settings.get(key + "_enabled"):
                    settings[key] = value
        self.fps.setValue(settings["fps"])
        self.format.setCurrentText(settings["format"])
        self.rotation.setCurrentIndex(self.rotation.findData(settings["rotation"]))
        for key, (enabled, value) in self.advanced.items():
            enabled.setChecked(settings[key + "_enabled"])
            value.setValue(settings[key])
            enabled.setEnabled(camera_idle or context is not None)
            value.setEnabled(enabled.isEnabled() and enabled.isChecked())
        for key, checkbox in self.auto_controls.items():
            checkbox.setChecked(settings[key + "_auto"])
            checkbox.setEnabled(camera_idle or context is not None)
        for widget in (self.fps, self.format, self.rotation):
            widget.setEnabled(camera_idle)
        self.save_camera.setEnabled(camera_idle or context is not None)
        self.apply_camera.setEnabled(context is not None)
        self.restore_camera.setEnabled(False)
        self.stop_camera.hide()
        self.camera_notice.setText(
            "Câmera parada. Preferências não verificadas serão solicitadas na próxima conexão." if camera_idle else
            "Arraste os controles manuais e clique em Aplicar e verificar. O driver precisa confirmar a leitura antes de salvar. "
            "Faixas são limites do ODIN, não do fabricante."
        )
        if context:
            self._refresh_camera_controls(context)
        production = self.session.production_settings()
        self.automatic.setChecked(production["automatic"])
        self.tracking.setChecked(production["tracking"])
        self.save_results.setChecked(production["save_results"])
        for editor, value in zip(self.shift_times, self.session.shift_starts()):
            editor.setTime(QTime.fromString(value, "HH:mm"))
        self.status.setText("Referências utilizam um snapshot fixo. Confirme o estado físico antes de salvar.")
        self.refresh()
        self.refresh_board_gallery()

    def _latest_frame(self):
        frame = self.frame_provider() if self.frame_provider is not None else None
        if frame is None or not getattr(frame, "size", 0):
            raise ValueError("Nenhum frame atual da câmera. Conecte a câmera ou importe uma foto.")
        return frame

    @staticmethod
    def _choose_image():
        path, _ = QFileDialog.getOpenFileName(None, "Selecionar fotografia completa", "",
                                             "Imagens (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)")
        if not path:
            return None
        frame = carregar_imagem_opencv(path)
        if frame is None or not frame.size:
            raise ValueError("Não foi possível ler a fotografia.")
        return frame

    def _save_project_photo(self, frame):
        self.session.save_project_preview(frame)
        self.refresh_board_gallery()
        self.changed.emit()
        self.status.setText("Foto principal atualizada.")

    def _capture_project_photo(self):
        try:
            self._save_project_photo(self._latest_frame())
        except Exception as exc:
            self.status.setText(str(exc))

    def _import_project_photo(self):
        try:
            frame = self._choose_image()
            if frame is not None:
                self._save_project_photo(frame)
        except Exception as exc:
            self.status.setText(str(exc))

    def refresh_board_gallery(self):
        draft = self.session.draft
        self.gallery_notice.clear()
        self.contour_slot = "board_on"
        self.project_card.set_photo(None, "Não cadastrada")
        self.contour_card.set_photo(None, "Contorno não cadastrado")
        self.contour_card.remove.hide()
        for card in self.board_cards.values():
            card.set_photo(None, "Não cadastrada")
            card.remove.hide()
        try:
            if draft.name:
                saved = self.session.read_project(draft.name)
                path = localizar_arquivo_preview_projeto_led(self.session.repository, draft.name)
                self.project_card.set_photo(path, "Foto principal salva" if path else "Foto principal indisponível",
                                            rois=saved.rois, resolution=saved.resolution)
            _, _, saved = self.f2_calibration.context(require_clean=False)
            entries = self.f2_calibration.entries(require_clean=False)
            shape, stamp = self.f2_calibration.shape(require_clean=False)
            if self.session._signature(saved) != self.session._signature(draft):
                self.gallery_notice.setText("Exibindo calibração salva. Salve as ROIs antes de editar a calibração.")
            for slot, card in self.board_cards.items():
                entry = entries.get(slot, {})
                path = entry.get("image_path")
                if not path:
                    continue
                guides = []
                status = "Foto cadastrada"
                if slot in F2_ORIENTATION_SLOTS:
                    if stamp and referencia_orientacao_calibrada(entry, stamp):
                        try:
                            matrix, points, _ = self.f2_calibration.orientation(slot, require_clean=False)
                            guides = self.f2_calibration.preview_orientation(matrix, points, saved=saved)
                            status = "Calibrada"
                        except (ValueError, TypeError):
                            status = "Geometria inválida · revisar"
                    else:
                        status = "Calibração pendente"
                        if shape is not None:
                            try:
                                matrix, points, _ = self.f2_calibration.orientation(slot, require_clean=False)
                                guides = self.f2_calibration.preview_orientation(matrix, points, saved=saved)
                            except (ValueError, TypeError):
                                pass
                elif slot != "empty_support":
                    guides = ([shape] if shape else []) + saved.rois
                card.set_photo(path, status, rois=guides, resolution=saved.resolution)
                card.remove.show()
            self.contour_slot = ("board_off" if not entries.get("board_on", {}).get("image_path")
                                 and entries.get("board_off", {}).get("image_path") else "board_on")
            path = entries.get(self.contour_slot, {}).get("image_path")
            self.contour_card.set_photo(path, "Contorno compartilhado · 0°" if shape else "Contorno não cadastrado",
                                        rois=[shape] if shape else [], resolution=saved.resolution)
            self.contour_card.remove.setVisible(bool(path))
        except Exception as exc:
            self.gallery_notice.setText(str(exc))

    def refresh(self):
        draft = self.session.draft
        resolution = " × ".join(map(str, draft.resolution)) if draft.resolution else "não definida"
        self.project.setText(
            f"Projeto: {draft.name or 'não selecionado'} · Resolução mestre: {resolution} · LEDs: {len(draft.rois)}"
        )
        for (kind, index), card in self.optical_cards.items():
            entries = draft.references.get(kind, [])
            card.action.setEnabled(bool(draft.name))
            card.remove.setVisible(index < len(entries))
            if index >= len(entries):
                card.set_photo(None, "Disponível")
                continue
            entry = entries[index]
            sample = entry["sample"]
            scope = "Global" if entry["scope"] == "global" else "Projeto"
            path = sample.get("image_path")
            card.set_photo(path, scope + (" · cadastrada" if path else " · características sem foto"))

    def _remove_card(self, kind, index):
        entries = self.session.draft.references.get(kind, [])
        if not 0 <= index < len(entries):
            return
        entry = entries[index]
        if QMessageBox.question(self, "Remover referência", "Remover da biblioteca? A foto será preservada.") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.session.remove_reference(kind, entry["scope"], entry["index"])
            self.refresh()
            self.changed.emit()
            self.status.setText("Referência removida.")
        except Exception as exc:
            self.status.setText(str(exc))

    def _manual_updates_keys(self):
        return {key for name in self.advanced for key in (name, name + "_enabled")} | {
            name + "_auto" for name in self.auto_controls}

    def _manual_updates(self):
        updates = {}
        for key, (enabled, value) in self.advanced.items():
            updates[key + "_enabled"] = enabled.isChecked()
            # Disabled sliders display a readback but must not silently change stored preferences.
            if enabled.isChecked():
                updates[key] = value.value()
            elif self.camera_original is not None:
                updates[key] = self.camera_original[key]
            else:
                updates[key] = value.value()
        for key, checkbox in self.auto_controls.items():
            updates[key + "_auto"] = checkbox.isChecked()
        return updates

    def _navigate(self, index):
        if index < 0:
            return
        if self.sections.currentIndex() == 0 and index != 0 and not self.can_leave():
            self.navigation.blockSignals(True)
            self.navigation.setCurrentRow(0)
            self.navigation.blockSignals(False)
            return
        self.sections.setCurrentIndex(index)

    def can_leave(self):
        if self.camera_waiting or self.camera_dirty:
            self.status.setText("Finalize os ajustes da câmera: salve ou restaure e aguarde a aplicação.")
            return False
        return True

    def _leave(self):
        if self.can_leave():
            self.back.emit()

    def update_camera_snapshot(self, snapshot):
        if not self.camera_live or self.sections.currentIndex() != 0:
            return
        now = time.monotonic()
        if now - self._last_camera_preview < 0.15:
            return
        self._last_camera_preview = now
        if snapshot.estado != "conectada":
            self.camera_preview.clear()
            self.camera_preview.setText("Câmera indisponível")
            self.camera_profile.setText(snapshot.mensagem)
            self.apply_camera.setEnabled(False)
            self.save_camera.setEnabled(False)
            self.restore_camera.setEnabled(False)
            self.stop_camera.setVisible(self.camera_dirty or self.camera_waiting)
            for enabled, value in self.advanced.values():
                enabled.setEnabled(False)
                value.setEnabled(False)
            for auto in self.auto_controls.values():
                auto.setEnabled(False)
            return
        self.stop_camera.hide()
        if snapshot.frame is not None:
            size = self.camera_preview.contentsRect().size()
            image = self.convert(snapshot.frame).scaled(size.boundedTo(QSize(900, 280)), Qt.AspectRatioMode.KeepAspectRatio,
                                                        Qt.TransformationMode.SmoothTransformation)
            self.camera_preview.setPixmap(QPixmap.fromImage(image))
        resolution = " × ".join(map(str, snapshot.resolucao or ()))
        self.camera_profile.setText(f"Câmera {self.camera_controller.index} · {resolution} · "
                                    f"FPS real: {snapshot.fps_real or '—'} · {snapshot.formato_real or '—'}")
        context = self.camera_controller.live_control_context()
        if context is None:
            return
        if self.camera_original is None:
            self.camera_original = dict(context["settings"])
            for key, (enabled, value) in self.advanced.items():
                enabled.setChecked(self.camera_original[key + "_enabled"])
                value.setValue(context["values"].get(key, self.camera_original[key])
                               if not enabled.isChecked() else self.camera_original[key])
            for key, checkbox in self.auto_controls.items():
                checkbox.setChecked(self.camera_original[key + "_auto"])
        self._refresh_camera_controls(context)

    def _sync_camera_control(self, key):
        enabled, value = self.advanced[key]
        value.setEnabled(enabled.isEnabled() and enabled.isChecked())

    def _refresh_camera_controls(self, context):
        self.camera_waiting = bool(context["pending"])
        if not self.camera_waiting and self._camera_batch:
            failures = verify_camera_updates(self._camera_batch, context,
                                             before=self._camera_before,
                                             verified=self._camera_verified)
            self._camera_verified.update(set(self._camera_batch) - failures)
            self._camera_verified.difference_update(failures)
            self._camera_before = None
            self._camera_failures.difference_update(self._camera_batch)
            self._camera_failures.update(failures)
            self._camera_batch.clear()
            if self._camera_restoring and not self._camera_failures:
                self.camera_dirty = False
            self._camera_restoring = False
            self.status.setText("Ajustes não confirmados: " + ", ".join(sorted(self._camera_failures))
                                if self._camera_failures else "Ajustes confirmados pelo driver.")
        for key, (enabled, value) in self.advanced.items():
            entry = context["status"].get(key, {})
            label = self.hardware_status[key]
            text = driver_description(entry, context["values"].get(key))
            if key in self.auto_controls:
                auto_entry = context["status"].get(AUTO_STATUS[key], {})
                text += " · Auto: " + driver_description(auto_entry)
                self.auto_controls[key].setEnabled(not self.camera_waiting
                    and auto_entry.get("status") != "nao_suportado")
            if key in self._camera_failures or key + "_enabled" in self._camera_failures:
                text = "Ajuste não comprovado · tente outro valor ou restaure. " + text
            if key + "_auto" in self._camera_failures:
                text += " · Automático não confirmado"
            label.setText(text)
            enabled.setEnabled(not self.camera_waiting and entry.get("status") != "nao_suportado")
            self._sync_camera_control(key)
        self.apply_camera.setEnabled(not self.camera_waiting)
        self.save_camera.setEnabled(not self.camera_waiting and not self._camera_failures)
        self.restore_camera.setEnabled(self.camera_dirty and not self.camera_waiting)
        self.stop_camera.setVisible(bool(self._camera_failures))

    def _submit_camera_updates(self, updates, *, restoring=False):
        context = self.camera_controller.live_control_context()
        if context is None or context["pending"]:
            raise RuntimeError("Aguarde a câmera e os ajustes pendentes.")
        changed_keys = {key: value for key, value in updates.items()
                        if context["settings"].get(key) != value}
        # Enabling manual also writes the value in the canonical controller.
        for key in self.advanced:
            if changed_keys.get(key + "_enabled"):
                changed_keys[key] = updates[key]
        if 'focus_enabled' in changed_keys:
            changed_keys['focus_auto'] = updates['focus_auto']
        changed = self.camera_controller.apply_live_controls(updates)
        if changed:
            self._camera_before = context
            self._camera_batch = changed_keys
            self._camera_restoring = restoring
            self.camera_dirty = True
            self.camera_waiting = True
            for enabled, slider in self.advanced.values():
                enabled.setEnabled(False)
                slider.setEnabled(False)
            for auto in self.auto_controls.values():
                auto.setEnabled(False)
            self.apply_camera.setEnabled(False)
            self.save_camera.setEnabled(False)
            self.restore_camera.setEnabled(False)
        elif restoring and not self._camera_failures:
            self.camera_dirty = False
        return changed

    def _discard_and_stop_camera(self):
        if not self.camera_live or self.camera_controller is None:
            return
        if QMessageBox.question(self, "Câmera indisponível",
                                "Parar a captura sem gravar ajustes temporários? "
                                "Na próxima conexão serão solicitadas as configurações salvas."
                                ) != QMessageBox.StandardButton.Yes:
            return
        self.camera_dirty = False
        self.camera_waiting = False
        self._camera_batch.clear()
        self._camera_before = None
        self._camera_verified.clear()
        self._camera_failures.clear()
        self._camera_restoring = False
        self.camera_controller.stop()

    def _apply_camera(self):
        if not self.camera_live or self.camera_original is None:
            return False
        try:
            updates = self._manual_updates()
            self._submit_camera_updates(updates)
            self.status.setText("Ajustes enviados; aguarde a leitura real do driver." if self.camera_waiting else
                                "Nenhum novo ajuste enviado. Confira os estados dos controles.")
            return True
        except Exception as exc:
            self.status.setText(str(exc))
            return False

    def _restore_camera(self):
        if self.camera_original is None:
            return
        try:
            updates = {key: self.camera_original[key] for key in self._manual_updates_keys()}
            changed = self._submit_camera_updates(updates, restoring=True)
            for key, (enabled, value) in self.advanced.items():
                enabled.setChecked(updates[key + "_enabled"])
                value.setValue(updates[key])
            for key, checkbox in self.auto_controls.items():
                checkbox.setChecked(updates[key + "_auto"])
            self.restore_camera.setEnabled(not changed and self.camera_dirty)
            self.apply_camera.setEnabled(not changed)
            self.save_camera.setEnabled(not changed and not self._camera_failures)
            self.status.setText("Restauração solicitada; confira a confirmação do driver.")
        except Exception as exc:
            self.status.setText(str(exc))

    def _save_camera(self):
        if not self.save_camera.isEnabled():
            return
        prompt = ("Salvar os ajustes de câmera? Os controles manuais podem alterar as referências ópticas e a geometria."
                  if self.camera_live else "Aplicar na próxima conexão? Alterar rotação pode exigir nova calibração de projetos existentes.")
        if QMessageBox.question(self, "Configuração da câmera", prompt) != QMessageBox.StandardButton.Yes:
            return
        try:
            updates = self._manual_updates()
            if self.camera_live:
                context = self.camera_controller.live_control_context()
                if context is None or context["pending"] or self.camera_waiting or self._camera_failures:
                    raise ValueError("Aguarde a confirmação dos ajustes pelo driver.")
                if any(context["settings"].get(key) != value for key, value in updates.items()):
                    raise ValueError("Clique em Aplicar e verificar antes de salvar.")
                # Only persist changed fields, preserving untouched preferences.
                updates = {key: value for key, value in updates.items()
                           if self.camera_original.get(key) != value}
            else:
                updates.update({
                    "fps": self.fps.value(),
                    "fps_mode": "manual" if self.fps.value() else "auto",
                    "format": self.format.currentText(),
                    "rotation": self.rotation.currentData(),
                })
            saved = self.session.save_camera_settings(updates)
            if self.camera_live:
                self.camera_original.update({key: saved[key] for key in self._manual_updates_keys()})
                self.camera_dirty = False
                self.restore_camera.setEnabled(False)
            self.status.setText("Configuração salva; confirme o resultado no preview e na leitura real do driver.")
            self.changed.emit()
        except Exception as exc:
            self.status.setText(str(exc))
