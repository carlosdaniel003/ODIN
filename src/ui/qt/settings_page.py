"""Configurações e referências LED em página interna Qt."""
from __future__ import annotations

import time
from PySide6.QtCore import Signal, QSize, Qt, QTime
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QListWidget,
    QFileDialog, QMessageBox, QPushButton, QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget, QTimeEdit,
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
from src.ui.qt.f2_calibration import F2Calibration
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

    def _build_camera(self):
        layout = QVBoxLayout(self.camera_section)
        form = self._scroll_panel(layout)
        form.addWidget(QLabel("CÂMERA · PREVIEW E CONTROLES"))
        self.camera_preview = QLabel("Câmera parada")
        self.camera_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.camera_preview.setMinimumHeight(200)
        self.camera_preview.setMaximumHeight(280)
        self.camera_preview.setObjectName("image")
        form.addWidget(self.camera_preview)
        self.camera_profile = QLabel()
        self.camera_profile.setWordWrap(True)
        form.addWidget(self.camera_profile)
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
        self.hardware_status = {}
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
            readback = QLabel("Sem leitura do driver")
            readback.setWordWrap(True)
            readback.setObjectName("hint")
            form.addWidget(readback)
            self.hardware_status[key] = readback
            self.advanced[key] = (enabled, value)
            if key in ("exposure", "focus", "white_balance"):
                auto = QCheckBox(names[key] + " automática" if key != "focus" else "Foco automático")
                form.addWidget(auto)
                self.auto_controls[key] = auto
                auto.clicked.connect(lambda checked, manual=enabled: manual.setChecked(False) if checked else None)
                enabled.clicked.connect(lambda checked, automatic=auto: automatic.setChecked(False) if checked else None)
        self.apply_camera = QPushButton("Aplicar ajustes ao vivo")
        self.apply_camera.clicked.connect(self._apply_camera)
        form.addWidget(self.apply_camera)
        self.restore_camera = QPushButton("Restaurar valores anteriores")
        self.restore_camera.clicked.connect(self._restore_camera)
        form.addWidget(self.restore_camera)
        self.stop_camera = QPushButton("Descartar ajustes temporários e parar câmera")
        self.stop_camera.clicked.connect(self._discard_and_stop_camera)
        self.stop_camera.hide()
        form.addWidget(self.stop_camera)
        self.save_camera = QPushButton("Salvar configuração de câmera")
        self.save_camera.clicked.connect(self._save_camera)
        form.addWidget(self.save_camera)
        form.addStretch(1)

    def _build_production(self):
        layout = QVBoxLayout(self.production_section)
        form = self._scroll_panel(layout)
        form.addWidget(QLabel("MODO PRODUÇÃO · F2"))
        note = QLabel("Análise automática e rastreamento iniciam habilitados sempre que o ODIN abre. "
                      "Alterações valem para esta execução; as demais preferências são mantidas. "
                      "O Qt continua em validação, sem registros industriais.")
        note.setWordWrap(True)
        form.addWidget(note)
        self.automatic = QCheckBox("Análise automática")
        self.tracking = QCheckBox("Rastreamento automático da placa")
        self.save_results = QCheckBox("Salvamento automático de NG · últimas 200 fotos")
        for control in (self.automatic, self.tracking, self.save_results):
            form.addWidget(control)
        form.addWidget(QLabel("TURNOS · HORÁRIO LOCAL"))
        shift_form = QFormLayout()
        self.shift_times = []
        for index in range(1, 4):
            editor = QTimeEdit()
            editor.setDisplayFormat("HH:mm")
            shift_form.addRow(f"Início do {index}º turno", editor)
            self.shift_times.append(editor)
        form.addLayout(shift_form)
        shift_note = QLabel("Cada turno termina no início do próximo. "
                            "O início do 3º turno é provisório (00:00) até ser ajustado.")
        shift_note.setWordWrap(True)
        form.addWidget(shift_note)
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
                shift_starts=[editor.time().toString("HH:mm") for editor in self.shift_times],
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
        self._last_camera_preview = 0.0
        self.camera_preview.clear()
        self.camera_preview.setText("Aguardando câmera" if self.camera_live else "Câmera parada")
        self.camera_profile.clear()
        for label in self.hardware_status.values():
            label.setText("Sem leitura do driver")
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
            value.setEnabled(camera_idle or context is not None)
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
            "Parâmetros aplicados na próxima conexão." if camera_idle else
            "Aplique os ajustes para ver o efeito; salve ou restaure antes de sair. FPS, formato e rotação exigem câmera parada."
        )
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
            return
        self.stop_camera.hide()
        if snapshot.frame is not None:
            image = self.convert(snapshot.frame).scaled(QSize(480, 260), Qt.AspectRatioMode.KeepAspectRatio,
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
        self.camera_waiting = bool(context["pending"])
        for key, label in self.hardware_status.items():
            entry = context["status"].get(key, {})
            read = entry.get("valor_lido")
            if read is None:
                read = context["values"].get(key)
            state = str(entry.get("status", "sem confirmação")).replace("_", " ")
            text = f"Driver: {state} · leitura: {read if read is not None else '—'}"
            if key in self.auto_controls:
                auto_key = {"exposure": "auto_exposure", "focus": "autofocus", "white_balance": "auto_white_balance"}[key]
                automatic = context["status"].get(auto_key, {}).get("status")
                if automatic:
                    text += " · auto: " + str(automatic).replace("_", " ")
            label.setText(text)
        for enabled, value in self.advanced.values():
            enabled.setEnabled(True)
            value.setEnabled(True)
        for checkbox in self.auto_controls.values():
            checkbox.setEnabled(True)
        self.apply_camera.setEnabled(not self.camera_waiting)
        self.save_camera.setEnabled(not self.camera_waiting)
        self.restore_camera.setEnabled(self.camera_dirty and not self.camera_waiting)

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
        self.camera_controller.stop()

    def _apply_camera(self):
        if not self.camera_live or self.camera_original is None:
            return False
        try:
            changed = self.camera_controller.apply_live_controls(self._manual_updates())
            self.camera_dirty = self.camera_dirty or changed
            self.camera_waiting = changed
            if changed:
                self.apply_camera.setEnabled(False)
                self.save_camera.setEnabled(False)
                self.restore_camera.setEnabled(False)
            self.status.setText("Ajustes enviados ao serviço; confira a leitura real do driver.")
            return True
        except Exception as exc:
            self.status.setText(str(exc))
            return False

    def _restore_camera(self):
        if self.camera_original is None:
            return
        try:
            updates = {key: self.camera_original[key] for key in self._manual_updates_keys()}
            changed = self.camera_controller.apply_live_controls(updates)
            for key, (enabled, value) in self.advanced.items():
                enabled.setChecked(updates[key + "_enabled"])
                value.setValue(updates[key])
            for key, checkbox in self.auto_controls.items():
                checkbox.setChecked(updates[key + "_auto"])
            self.camera_dirty = False
            self.camera_waiting = changed
            self.restore_camera.setEnabled(False)
            self.apply_camera.setEnabled(not changed)
            self.save_camera.setEnabled(not changed)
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
                if not self._apply_camera():
                    return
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
