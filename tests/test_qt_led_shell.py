import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Instale requirements-qt.txt")
class QtLedShellTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_toolbar_breakpoints(self):
        from src.ui.qt.main_window import toolbar_columns
        self.assertEqual(4, toolbar_columns(1024))
        self.assertEqual(8, toolbar_columns(1366))
        self.assertEqual(8, toolbar_columns(1920))

    def test_offline_image_load_and_clear_selection(self):
        import cv2
        import numpy as np
        from src.ui.qt.main_window import MainWindow
        window = MainWindow()
        try:
            self.assertTrue(window.buttons[1].isEnabled())
            self.assertFalse(window.buttons[6].isEnabled())
            with tempfile.TemporaryDirectory() as tmp:
                file = Path(tmp) / "led.png"
                self.assertTrue(cv2.imwrite(str(file), np.full((48, 64, 3), 128, dtype=np.uint8)))
                window.load_image(str(file))
                deadline = time.monotonic() + 5
                while window._job is not None and time.monotonic() < deadline:
                    self.app.processEvents()
                    time.sleep(.01)
                self.assertIsNone(window._job)
                self.assertIn("64 × 48", window.details.text())
                self.assertFalse(window.main_image._source.isNull())
                self.assertFalse(window.channel._source.isNull())
                self.assertFalse(window.heatmap._source.isNull())
                from src.models.led_selection import LedSelection
                window.engineering.apply_rois([LedSelection("LED_001", 30, 24, 5)], (64, 48))
                window._selection_visible = True
                window._reset_verdict()
                self.assertEqual(1, len(window.main_image.guides))
                window.clear_selection()
                self.assertFalse(window.main_image._source.isNull())
                self.assertEqual((), window.main_image.guides)
                self.assertFalse(window.buttons[6].isEnabled())
                self.assertIn("64 × 48", window.details.text())
                self.assertEqual(1, len(window.engineering.draft.rois))
        finally:
            window._pool.waitForDone()
            self.app.processEvents()
            window.close()


if __name__ == "__main__":
    unittest.main()
