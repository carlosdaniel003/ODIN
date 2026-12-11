"""Instala atalhos locais ODIN-LED sem abrir a câmera ou modificar calibrações.

Execute com o Python do ambiente ODIN:
    python -m src.ui.qt.desktop_shortcut
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication

from src.ui.qt.odin_identity import ASSET_DIR, DESKTOP_FILE_NAME, export_icon, export_png
from src.ui.qt.odin_theme import BRAND_NAME

PROJECT_ROOT = ASSET_DIR.parents[1]


def _desktop_path() -> Path:
    location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
    if not location:
        raise RuntimeError("Área de trabalho não encontrada.")
    return Path(location)


def _desktop_value(value: str) -> str:
    if any(c in value for c in "\r\n"):
        raise ValueError("Caminho inválido para atalho.")
    return value.replace("\\", "\\\\")


def _exec_arg(value: str) -> str:
    # Escape Exec quoting, field codes and the desktop entry string layer.
    value = value.replace("%", "%%")
    value = "".join("\\" + c if c in '\\"$`' else c for c in value)
    return _desktop_value('"' + value + '"')


def linux_desktop_entry(python: Path, root: Path, icon: Path) -> str:
    command = " ".join((_exec_arg(str(python)), _exec_arg(str(root / "main.py")), "--qt"))
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={BRAND_NAME}\n"
        "Comment=Inspeção de LEDs - Produção F2\n"
        f"Exec={command}\n"
        f"Path={_desktop_value(str(root))}\n"
        f"Icon={_desktop_value(str(icon))}\n"
        "Terminal=false\n"
        "Categories=Utility;\n"
        f"StartupWMClass={DESKTOP_FILE_NAME}\n"
    )


def install_linux(python: Path, root: Path, desktop: Path, applications: Path) -> tuple[Path, Path]:
    icon = export_png(root / "data" / "desktop" / "odin_led.png")
    content = linux_desktop_entry(python, root, icon)
    paths = (desktop / f"{DESKTOP_FILE_NAME}.desktop", applications / f"{DESKTOP_FILE_NAME}.desktop")
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        path.chmod(0o755)
    return paths


def install_windows(python: Path, root: Path, desktop: Path) -> Path:
    pythonw = python.with_name("pythonw.exe")
    if not pythonw.is_file():
        raise RuntimeError("pythonw.exe não encontrado. Execute com o Python do ambiente ODIN.")
    icon = export_icon(root / "data" / "desktop" / "odin_led.ico")
    desktop.mkdir(parents=True, exist_ok=True)
    shortcut = desktop / f"{BRAND_NAME}.lnk"
    env = dict(os.environ, ODIN_SHORTCUT=str(shortcut), ODIN_PYTHONW=str(pythonw),
               ODIN_ROOT=str(root), ODIN_MAIN=str(root / "main.py"), ODIN_ICON=str(icon))
    # Values travel through environment variables, not interpolated PowerShell.
    script = (
        "$ErrorActionPreference = 'Stop'; "
        "$shell = New-Object -ComObject WScript.Shell; "
        "$link = $shell.CreateShortcut($env:ODIN_SHORTCUT); "
        "$link.TargetPath = $env:ODIN_PYTHONW; "
        "$link.Arguments = [char]34 + $env:ODIN_MAIN + [char]34 + ' --qt'; "
        "$link.WorkingDirectory = $env:ODIN_ROOT; "
        "$link.IconLocation = $env:ODIN_ICON + ',0'; "
        "$link.Description = 'ODIN - LED'; "
        "$link.Save()"
    )
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                   env=env, check=True, capture_output=True, text=True, errors="replace")
    return shortcut


def report_manual_windows_shortcut(python: Path, root: Path, error: subprocess.CalledProcessError):
    # Honor corporate PowerShell restrictions; no alternate automation or
    # privilege escalation. The native Explorer wizard remains user-driven.
    print("Não foi possível criar o atalho automaticamente pelo PowerShell.", file=sys.stderr)
    if error.stderr:
        print(error.stderr.strip(), file=sys.stderr)
    print("Crie um atalho pela área de trabalho (Novo > Atalho).", file=sys.stderr)
    print(f'Destino: "{python.with_name("pythonw.exe")}" "{root / "main.py"}" --qt', file=sys.stderr)
    print(f"Iniciar em: {root}", file=sys.stderr)
    print(f"Nome: {BRAND_NAME}", file=sys.stderr)
    print(f"Alterar ícone: {root / 'data' / 'desktop' / 'odin_led.ico'}", file=sys.stderr)


def main() -> int:
    app = QApplication.instance() or QApplication([])
    # Do not resolve the symlink: it would discard the Linux venv interpreter.
    python = Path(os.path.abspath(sys.executable))
    root = PROJECT_ROOT
    desktop = _desktop_path()
    if not (root / "main.py").is_file():
        raise RuntimeError("Instalação ODIN não encontrada.")
    if sys.platform == "win32":
        try:
            paths = (install_windows(python, root, desktop),)
        except subprocess.CalledProcessError as exc:
            report_manual_windows_shortcut(python, root, exc)
            return 1
    elif sys.platform.startswith("linux"):
        applications = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")) / "applications"
        paths = install_linux(python, root, desktop, applications)
    else:
        raise RuntimeError("Plataforma não suportada.")
    for path in paths:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
