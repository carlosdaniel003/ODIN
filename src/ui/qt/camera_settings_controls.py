"""Qt camera presentation controls; no capture or driver ownership."""
from __future__ import annotations

import math

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSlider, QVBoxLayout, QWidget

from src.platform.camera_live_control_service import CameraLiveControlServiceMixin


AUTO_STATUS = {"exposure": "auto_exposure", "focus": "autofocus",
               "white_balance": "auto_white_balance"}


class CameraSlider(QWidget):
    def __init__(self, low, high, *, integer=False):
        super().__init__()
        self.scale = 1 if integer else 100
        self.integer = integer
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName("settingsSlider")
        self.slider.setRange(round(low*self.scale), round(high*self.scale))
        self.slider.setSingleStep(self.scale)
        self.slider.setPageStep(max(self.scale, (self.slider.maximum()-self.slider.minimum())//20))
        self.slider.setMinimumWidth(100)
        layout.addWidget(self.slider)
        values = QHBoxLayout()
        for number in (low,):
            label = QLabel(f"{number:g}")
            label.setObjectName("hint")
            values.addWidget(label)
        values.addStretch(1)
        self.readout = QLabel()
        self.readout.setObjectName("cameraSliderValue")
        values.addWidget(self.readout)
        values.addStretch(1)
        label = QLabel(f"{high:g}")
        label.setObjectName("hint")
        values.addWidget(label)
        layout.addLayout(values)
        self.slider.valueChanged.connect(self._update_readout)
        self._update_readout()

    def _update_readout(self, *_):
        value = self.value()
        self.readout.setText("Automático" if self.integer and value == 0 else f"{value:g}")

    def setValue(self, value):
        self.slider.setValue(round(float(value)*self.scale))

    def value(self):
        return self.slider.value() if self.integer else self.slider.value()/self.scale


def _matches(read, requested, tolerance):
    try:
        read, requested = float(read), float(requested)
        return math.isfinite(read) and math.isfinite(requested) and abs(read-requested) <= tolerance
    except (TypeError, ValueError):
        return False


def verify_camera_updates(updates, context, *, before=None, verified=()):
    """Confirm only an explicit completed write, not a get() returning zero.

    The existing driver statuses can report success on set() alone.
    Require the actual readback as additional evidence before persistence.
    """
    statuses = context["status"]
    settings = context["settings"]
    failures = set()
    before = before or {}

    def zero_is_ambiguous(key, entry, status_key):
        if not _matches(entry.get("valor_lido"), 0, .000001) or key in verified:
            return False
        old = before.get("status", {}).get(status_key, {}).get("valor_lido")
        if old is None:
            old = before.get("values", {}).get(status_key)
        # OpenCV may report zero for an unsupported control. A transition
        # from a real nonzero readback or prior confirmed write resolves it.
        return old is None or _matches(old, 0, .000001)

    for key, value in updates.items():
        if key.endswith("_auto"):
            name = key[:-5]
            entry = statuses.get(AUTO_STATUS[name], {})
            if entry.get("status") != "aplicado" or not _matches(
                    entry.get("valor_lido"), entry.get("valor_solicitado"), .01) or zero_is_ambiguous(key, entry, AUTO_STATUS[name]):
                failures.add(key)
        elif key.endswith("_enabled"):
            name = key[:-8]
            if not value:
                entry = statuses.get(name, {})
                state = entry.get("status")
                if state != "padrao_driver" and not (
                    state == "restaurado" and _matches(entry.get("valor_lido"),
                        entry.get("valor_solicitado"),
                        CameraLiveControlServiceMixin._tolerancia_controle(name))):
                    failures.add(key)
        elif settings.get(key + "_enabled"):
            entry = statuses.get(key, {})
            if entry.get("status") not in ("aplicado", "ajustado_driver") or not _matches(
                    entry.get("valor_lido"), value,
                    CameraLiveControlServiceMixin._tolerancia_controle(key)) or zero_is_ambiguous(key, entry, key):
                failures.add(key)
    return failures


def driver_description(entry, cached=None):
    state = entry.get("status")
    read = entry.get("valor_lido")
    if read is None:
        read = cached
    if state == "nao_suportado":
        text = "Não suportado"
    elif state == "ignorado_driver":
        text = "Driver não confirmou o ajuste"
    elif state in ("aplicado", "ajustado_driver", "restaurado") and _matches(
            entry.get("valor_lido"), entry.get("valor_solicitado"), .01) and not _matches(entry.get("valor_lido"), 0, .000001):
        text = "Valor confirmado pelo driver"
    elif state in ("aplicado", "ajustado_driver", "restaurado"):
        text = "Solicitado · confira valor real"
    else:
        text = "Compatibilidade ainda não verificada"
    return f"{text} · leitura: {read if read is not None else '—'}"
