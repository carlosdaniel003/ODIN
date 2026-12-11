"""Optical reference workflow using the same LED mask editor and geometry."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QFileDialog, QHBoxLayout, QLabel, QPushButton

from src.infra.image_io import carregar_imagem_opencv
from src.ui.qt.engineering import resolution_of
from src.ui.qt.engineering_pages import RoiPage
from src.ui.qt.odin_theme import odin_icon


class ReferenceEditor(RoiPage):
    saved = Signal()
    TITLES = {"on": "LED ACESO", "off": "LED APAGADO", "low_light": "POUCA LUZ"}

    def __init__(self, session, frame_provider, image_converter):
        super().__init__(heading="CONFIGURAR REFERÊNCIA", apply_text="Salvar referência")
        self.session = session
        self.frame_provider = frame_provider
        self.convert = image_converter
        self.frame = None
        self.kind = None
        self.entry = None
        self.project_name = None
        self.reference_title = QLabel()
        self.reference_title.setWordWrap(True)
        self.reference_title.setObjectName("imageHeading")
        self.tool_panel.insertWidget(0, self.reference_title)
        sources = QHBoxLayout()
        for symbol, title, callback in (
            ("camera", "Capturar frame atual", self.capture_source),
            ("image", "Carregar fotografia", self.import_source),
            ("back", "Abrir original salvo", self.load_original),
        ):
            button = QPushButton(odin_icon(symbol, 22), "")
            button.setObjectName("roiTool")
            button.setMinimumHeight(40)
            button.setToolTip(title)
            button.setAccessibleName(title)
            button.clicked.connect(callback)
            sources.addWidget(button)
            if symbol == "back":
                self.original_button = button
        self.tool_panel.insertLayout(1, sources)
        self.scope = QCheckBox("Tudo? · Todos os projetos")
        self.tool_panel.insertWidget(2, self.scope)
        self.scope_button = QPushButton("Alterar somente escopo")
        self.scope_button.clicked.connect(self.move_scope)
        self.tool_panel.insertWidget(3, self.scope_button)
        self.scope.toggled.connect(self._sync_scope)
        self.applied.connect(self._save_reference)

    def open_reference(self, kind, index):
        self.kind = kind
        self.project_name = self.session.draft.name
        entries = self.session.draft.references.get(kind, [])
        self.entry = entries[index] if 0 <= index < len(entries) else None
        self.reference_title.setText(f"{self.TITLES[kind]} · Referência {index + 1}")
        self.scope.setChecked(bool(self.entry and self.entry["scope"] == "global"))
        self.original_button.setEnabled(self.entry is not None)
        self._sync_scope()
        self._set_source(None)
        self.capture_source()

    def _set_source(self, frame, roi=None):
        self.frame = frame.copy() if frame is not None else None
        super().start(self.convert(self.frame) if self.frame is not None else None,
                      resolution_of(self.frame) if self.frame is not None else None,
                      [roi] if roi is not None else [])
        self.mode.setCurrentIndex(2 if roi is not None else 0)
        if roi is not None:
            self.list.setCurrentRow(0)
        self.apply_button.setEnabled(self.frame is not None)
        self.canvas.setFocus()

    def capture_source(self):
        try:
            frame = self.frame_provider() if self.frame_provider is not None else None
            if frame is None or not getattr(frame, "size", 0):
                raise ValueError("Câmera indisponível. Carregue uma foto ou abra o original salvo.")
            self._set_source(frame)
            self.status.setText("Frame atual capturado. Desenhe uma máscara sobre o LED.")
        except Exception as exc:
            self.status.setText(str(exc))

    def import_source(self):
        path, _ = QFileDialog.getOpenFileName(self, "Carregar fotografia", "",
                                              "Imagens (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)")
        if not path:
            return
        try:
            frame = carregar_imagem_opencv(path)
            if frame is None or not getattr(frame, "size", 0):
                raise ValueError("Não foi possível ler a fotografia.")
            self._set_source(frame)
            self.status.setText("Fotografia carregada. Desenhe uma máscara sobre o LED.")
        except Exception as exc:
            self.status.setText(str(exc))

    def load_original(self):
        if self.entry is None:
            return
        try:
            frame, roi = self.session.reference_source(self.kind, self.entry["scope"], self.entry["index"])
            self._set_source(frame, roi)
            self.status.setText("Original salvo carregado. Ajuste a máscara.")
        except Exception as exc:
            self.status.setText(str(exc))

    def _scope(self):
        return "global" if self.scope.isChecked() else "project"

    def _sync_scope(self, *_):
        self.scope_button.setVisible(self.entry is not None)
        self.scope_button.setEnabled(self.entry is not None and self._scope() != self.entry["scope"])

    def _check_project(self):
        if not self.project_name or self.project_name != self.session.draft.name:
            raise ValueError("O projeto mudou. Reabra a referência.")

    def move_scope(self):
        try:
            self._check_project()
            if self.entry is None or self._scope() == self.entry["scope"]:
                return
            self.session.move_reference_scope(self.kind, self.entry["scope"], self.entry["index"])
            self.saved.emit()
        except Exception as exc:
            self.status.setText(str(exc))

    def _save_reference(self, rois, resolution):
        try:
            self._check_project()
            if self.frame is None or len(rois) != 1:
                raise ValueError("Desenhe exatamente uma máscara para a referência.")
            self.session.capture_reference(self.frame, rois[0], self.kind, self._scope(),
                                           self.entry["index"] if self.entry else None,
                                           previous_scope=self.entry["scope"] if self.entry else None)
            self.saved.emit()
        except Exception as exc:
            self.status.setText(str(exc))

    def release_source(self):
        self._set_source(None)
        self.entry = None
        self.project_name = None
        self.kind = None
