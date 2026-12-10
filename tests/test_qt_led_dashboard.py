import os
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Instale requirements-qt.txt")
class DashboardParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_window(self):
        from src.ui.qt.main_window import MainWindow
        window = MainWindow()
        def cleanup():
            window.camera.state = "idle"
            window._pool.waitForDone(5000)
            self.app.processEvents()
            window.close()
        self.addCleanup(cleanup)
        return window

    def wait_aux(self, window):
        deadline = time.monotonic() + 5
        while window._aux_job is not None and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(.005)
        self.assertIsNone(window._aux_job)

    def test_visual_rotation_and_guides_preserve_raw_pixels(self):
        import numpy as np
        from src.models.led_selection import LedSelection
        window = self.make_window()
        frame = np.zeros((80, 120, 3), dtype=np.uint8)
        frame[10:20, 20:30] = (100, 150, 250)
        before = frame.copy()
        window._frame = frame
        window.engineering.apply_rois([LedSelection("LED_001", 40, 40, 8)], (120, 80))
        window._selection_visible = True
        window._reset_verdict()
        self.assertEqual(1, len(window.main_image.guides))
        for angle in (90, 180, 270, 0):
            window.rotate_visual()
            self.assertEqual(angle, window.main_image.rotation)
            self.assertTrue(all(card.rotation == angle for card in window._dashboard_cards().values()))
            self.assertEqual((120, 80), (window.main_image._source.width(), window.main_image._source.height()))
        np.testing.assert_array_equal(before, window._frame)
        self.assertEqual(40, window.engineering.draft.rois[0].centro_x)

    def test_live_views_and_clear_selection_keep_camera_and_frame(self):
        import numpy as np
        from src.models.led_selection import LedSelection
        window = self.make_window()
        frame = np.full((80, 120, 3), 150, dtype=np.uint8)
        window.camera.state = "live"
        window.engineering.apply_rois([LedSelection("LED_001", 40, 40, 8)], (120, 80))
        window._selection_visible = True
        snap = SimpleNamespace(estado="conectada", mensagem="ok", frame=frame,
                               resolucao=(120, 80), fps_real=20, formato_real="MJPG")
        window._camera_snapshot(snap)
        self.wait_aux(window)
        self.assertFalse(window.channel._source.isNull())
        self.assertFalse(window.heatmap._source.isNull())
        self.assertFalse(window.mask._source.isNull())
        self.assertFalse(window.roi._source.isNull())
        self.assertEqual(1, len(window.main_image.guides))
        window.clear_selection()
        self.wait_aux(window)
        self.assertEqual("live", window.camera.state)
        self.assertIs(frame, window._frame)
        self.assertEqual((), window.main_image.guides)
        self.assertFalse(window.buttons[6].isEnabled())

    def test_enter_and_automatic_resume_use_existing_camera_tick(self):
        import numpy as np
        window = self.make_window()
        window.camera.state = "live"
        with patch.object(window, "analyze") as analyze:
            window._enter_dashboard()
            analyze.assert_called_once()
            window._frozen = True
            window._enter_dashboard()
            analyze.assert_called_once()
        window._resume_deadline = time.monotonic() - 1
        frame = np.zeros((80, 120, 3), dtype=np.uint8)
        snap = SimpleNamespace(estado="conectada", mensagem="ok", frame=frame,
                               resolucao=(120, 80), fps_real=20, formato_real="MJPG")
        window._camera_snapshot(snap)
        self.assertFalse(window._frozen)
        self.assertIsNone(window._resume_deadline)
        self.assertIs(frame, window._frame)
        self.wait_aux(window)

    def test_verdict_strip_and_compact_log(self):
        window = self.make_window()
        self.assertEqual("NO AGUARDO", window.verdict.text())
        self.assertIn("#343A43", window.verdict.styleSheet())
        for state, text, color in (("OK", "APROVADO", "#14532D"),
                                   ("NG", "REPROVADO", "#7F1D1D")):
            window._set_dashboard_verdict(state)
            self.assertEqual(text, window.verdict.text())
            self.assertIn(color, window.verdict.styleSheet())
        window._reset_verdict()
        self.assertEqual("NO AGUARDO", window.verdict.text())
        self.assertLessEqual(window.log.maximumHeight(), 64)
        self.assertFalse(hasattr(window, "led_history"))
