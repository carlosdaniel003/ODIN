import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Instale requirements-qt.txt")
class QtProjectLiveSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_live_project_selection_keeps_capture_and_resolution(self):
        import numpy as np
        from src.ui.qt.engineering import ProjectDraft
        from src.ui.qt.main_window import MainWindow
        window = MainWindow()
        def cleanup():
            window.camera.state = "idle"
            window._pool.waitForDone(5000)
            self.app.processEvents()
            window.close()
        self.addCleanup(cleanup)
        window.camera.state = "live"
        window.camera.master_resolution = (160, 120)
        window._frame = np.zeros((120, 160, 3), dtype=np.uint8)
        window._sync_engineering_actions()
        self.assertTrue(window.buttons[3].isEnabled())
        original = window.engineering.draft
        window.pages.setCurrentWidget(window.project_page)
        incompatible = ProjectDraft("INCOMPATIVEL", (320, 240), [], {})
        compatible = ProjectDraft("COMPATIVEL", (160, 120), [], {})
        with patch.object(window.camera, "set_master_resolution") as set_resolution, patch.object(window, "_request_technical_views"), patch.object(window.engineering, "activate_project", side_effect=lambda draft: (window.engineering.use_project(draft), draft)[1]):
            window._project_chosen(incompatible)
            self.assertIs(original, window.engineering.draft)
            self.assertIn("Pare a câmera", window.project_page.save_status.text())
            window._project_chosen(compatible)
            self.assertIs(compatible, window.engineering.draft)
            self.assertEqual("live", window.camera.state)
            self.assertEqual((160, 120), window.camera.master_resolution)
            set_resolution.assert_not_called()
