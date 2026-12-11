"""Identidade nativa das janelas e exportação local do ícone do ODIN."""
from __future__ import annotations

import logging
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QIcon

from src.ui.qt.odin_theme import odin_icon

WINDOWS_APP_ID = "ODIN.LED.Inspection"


def _set_windows_app_id(app_id: str) -> int:
    """HRESULT da API Shell; importação Win32 somente no Windows."""
    import ctypes

    setter = ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID
    setter.argtypes = [ctypes.c_wchar_p]
    setter.restype = ctypes.c_long
    return setter(app_id)


def configure_windows_identity() -> bool:
    """Identidade do processo antes de qualquer janela; independente do Python."""
    if sys.platform != "win32":
        return False
    try:
        result = _set_windows_app_id(WINDOWS_APP_ID)
        if result < 0:
            raise OSError(f"HRESULT 0x{result & 0xffffffff:08X}")
    except (OSError, AttributeError) as exc:
        logging.getLogger(__name__).warning("Identidade da barra de tarefas indisponível: %s", exc)
        return False
    return True


ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
DESKTOP_FILE_NAME = "odin-led"
ASSET_DIR = Path(__file__).resolve().parents[3] / "data" / "desktop"
ICON_PATH = ASSET_DIR / "odin_led.ico"
PNG_PATH = ASSET_DIR / "odin_led.png"


def application_icon() -> QIcon:
    """Reutiliza o mesmo símbolo vetorial do cabeçalho em vários tamanhos."""
    icon = QIcon()
    for size in ICON_SIZES:
        icon.addPixmap(odin_icon("mark", size).pixmap(size, size))
    return icon


def export_icon(path: Path = ICON_PATH) -> Path:
    """Gera um ICO multirresolução para o atalho do Windows, sem dependências novas."""
    icon = application_icon()
    images = []
    for size in ICON_SIZES:
        image = icon.pixmap(size, size).toImage().scaled(
            size, size, Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        image.setDevicePixelRatio(1)
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not image.save(buffer, "PNG"):
            raise RuntimeError(f"Falha ao gerar o ícone de {size} pixels.")
        images.append(bytes(buffer.data()))
        buffer.close()

    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries = []
    for size, data in zip(ICON_SIZES, images):
        dimension = size % 256
        entries.append(struct.pack(
            "<BBBBHHII", dimension, dimension, 0, 0, 1, 32, len(data), offset,
        ))
        offset += len(data)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + b"".join(entries) + b"".join(images))
    return path


def export_png(path: Path = PNG_PATH) -> Path:
    """Exporta a mesma marca para os atalhos Linux."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    image = application_icon().pixmap(256, 256).toImage().scaled(
        256, 256, Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    image.setDevicePixelRatio(1)
    if not image.save(str(path), "PNG"):
        raise RuntimeError("Falha ao exportar o ícone PNG.")
    return path
