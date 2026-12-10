"""Gate obrigatório da migração Qt: import real, QApplication e zero skips."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    # O pacote PySide6 sozinho não comprova o carregamento de QtWidgets.
    import cv2
    from PySide6 import __version__ as qt_version
    from PySide6.QtCore import qVersion
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    print(
        f"Python {sys.version.split()[0]} | PySide6 {qt_version} | "
        f"Qt {qVersion()} | OpenCV {cv2.__version__} | "
        f"plataforma Qt {app.platformName()}",
        flush=True,
    )
    suite = unittest.defaultTestLoader.discover(
        str(ROOT / "tests"), pattern="test_qt_led_*.py"
    )
    if suite.countTestCases() == 0:
        print("ERRO: nenhum teste Qt encontrado.", file=sys.stderr)
        return 1
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(
        f"Qt: {result.testsRun} testes processados; "
        f"{len(result.skipped)} ignorados, {len(result.failures)} falhas, "
        f"{len(result.errors)} erros.",
        flush=True,
    )
    if result.skipped:
        print("ERRO: validação Qt exige zero testes ignorados.", file=sys.stderr)
        return 1
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
