import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Instale requirements-qt.txt")
class F2QtCalibrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import numpy as np
        from src.infra.config_repository import ConfigRepository
        from src.models.led_selection import LedSelection
        from src.ui.qt.engineering import EngineeringSession
        from src.ui.qt.f2_calibration import F2Calibration

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = ConfigRepository(Path(tmp.name) / "config.json")
        self.session = EngineeringSession(self.repo)
        self.session.apply_rois([LedSelection("LED_001", 60, 60, 5)], (120, 120))
        self.session.save_project("TESTE", new=True)
        self.cal = F2Calibration(self.session)
        self.frame = np.zeros((120, 120, 3), dtype=np.uint8)
        self.outline = [(30, 40), (90, 40), (90, 80), (30, 80)]

    def test_presence_shape_orientation_roundtrip_and_invalidation(self):
        from src.platform.f2_tracking_orientation_references import referencia_orientacao_calibrada
        photo = self.cal.save_photo("board_on", self.frame)
        self.cal.save_photo("board_off", self.frame)
        self.cal.save_photo("empty_support", self.frame)
        self.cal.save_shape("board_on", self.outline, photo["image_path"])
        orientation = self.cal.save_photo("orientation_90", self.frame)
        matrix, points, stamp = self.cal.orientation("orientation_90")
        self.assertFalse(referencia_orientacao_calibrada(self.cal.entries()["orientation_90"], stamp))
        points[0] += (1, 2)
        self.cal.save_orientation("orientation_90", matrix, points, orientation["image_path"], stamp)
        stored = self.cal.entries()["orientation_90"]
        self.assertTrue(referencia_orientacao_calibrada(stored, stamp))
        self.assertEqual(points.tolist(), stored["board_shape_reference_points"])
        self.assertTrue(Path(photo["image_path"]).exists())
        self.assertEqual(1, len(self.session.read_project("TESTE").rois))
        self.cal.save_shape("board_on", [(31, 40), (90, 40), (90, 80), (30, 80)], photo["image_path"])
        _, new_stamp = self.cal.shape()
        self.assertNotEqual(stamp, new_stamp)
        self.assertFalse(referencia_orientacao_calibrada(self.cal.entries()["orientation_90"], new_stamp))
        with self.assertRaises(ValueError):
            self.cal.save_orientation("orientation_90", matrix, points, orientation["image_path"], stamp)

    def test_reject_incompatible_frame_and_preserve_original_on_failure(self):
        import numpy as np
        self.cal.save_photo("board_on", self.frame)
        original = self.repo.config_file.read_bytes()
        first = self.cal.entries()["board_on"]["image_path"]
        with self.assertRaises(ValueError):
            self.cal.save_photo("board_on", np.zeros((60, 60, 3), dtype=np.uint8))
        with patch.object(self.repo, "escrever_configuracao_atomica", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                self.cal.save_photo("board_on", self.frame)
        self.assertEqual(original, self.repo.config_file.read_bytes())
        self.assertEqual([Path(first)], list(Path(first).parent.glob("*.png")))

    def test_project_order_and_safe_rename(self):
        self.session.save_project("SEGUNDO", new=True)
        self.session.move_project("SEGUNDO", -1)
        self.assertEqual(["SEGUNDO", "TESTE"], self.session.projects())
        self.assertEqual("NOVO", self.session.rename_project("SEGUNDO", "Novo"))
        self.assertEqual(["NOVO", "TESTE"], self.session.projects())
        self.assertEqual("NOVO", self.session.draft.name)

    def test_qt_page_constructs_and_loads_photo(self):
        from src.ui.qt.f2_calibration_page import F2CalibrationPage
        from src.ui.qt.main_window import qimage_from_bgr
        self.cal.save_photo("board_on", self.frame)
        page = F2CalibrationPage(self.session, qimage_from_bgr)
        try:
            page.start(self.frame)
            self.assertIsNotNone(page.path)
            self.assertIsNotNone(page.frame)
            page._draw_shape()
            for x, y in self.outline:
                page._click(x, y)
            self.assertEqual(self.outline, page.points)
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()
