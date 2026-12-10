import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Instale requirements-qt.txt")
class QtEngineeringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_project_read_and_draft_do_not_modify_persisted_geometry(self):
        import numpy as np
        from src.infra.config_repository import ConfigRepository
        from src.models.led_selection import LedSelection
        from src.ui.qt.engineering import EngineeringSession

        led = LedSelection("SEG_001", 50, 50, 12, tipo_roi="segmento",
                           pontos_segmento_livre=[(-8, -5), (8, -5), (4, 5)])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "led_projects": {"TESTE": {
                    "name": "TESTE", "fixed_leds": [led.com_normalizacao(100, 100).to_dict()],
                    "master_resolution": {"width": 100, "height": 100},
                    "references": {}, "board_tracking_metadata": {"preserve": True},
                }},
                "settings": {"active_led_project": "TESTE"},
            }), encoding="utf-8")
            original = path.read_bytes()
            session = EngineeringSession(ConfigRepository(path))
            self.assertIn("TESTE", session.projects())
            draft = session.read_project("TESTE")
            self.assertTrue(draft.rois[0].eh_segmento_livre)
            session.use_project(draft)
            with self.assertRaises(ValueError):
                draft.validate_frame(np.zeros((80, 100, 3), dtype=np.uint8))
            session.apply_rois([], (100, 100))
            self.assertEqual([], session.draft.rois)
            self.assertEqual(original, path.read_bytes())

    def test_roi_editor_uses_original_image_coordinates_and_cancel_isolated(self):
        import numpy as np
        from src.models.led_selection import LedSelection
        from src.ui.qt.engineering_pages import RoiPage
        from src.ui.qt.main_window import qimage_from_bgr

        source = [LedSelection("LED_001", 30, 30, 8)]
        page = RoiPage()
        try:
            page.start(qimage_from_bgr(np.zeros((120, 160, 3), dtype=np.uint8)),
                       (160, 120), source)
            page._click(90, 60)
            self.assertEqual(2, len(page.rois))
            self.assertEqual((90, 60), (page.rois[1].centro_x, page.rois[1].centro_y))
            page._click(1, 1)
            self.assertEqual(2, len(page.rois))
            self.assertEqual(1, len(source))
        finally:
            page.close()

    def test_manual_analysis_reuses_existing_engine_and_masks(self):
        import numpy as np
        from src.core.feature_extractor import extrair_features_selecao
        from src.models.led_selection import LedSelection
        from src.ui.qt.engineering import EngineeringSession, ProjectDraft, analyze_snapshot

        roi = LedSelection("LED_001", 40, 40, 12)
        off_frame = np.full((80, 80, 3), 15, dtype=np.uint8)
        on_frame = off_frame.copy()
        on_frame[30:51, 30:51] = (80, 180, 250)
        on = extrair_features_selecao(on_frame, roi)
        off = extrair_features_selecao(off_frame, roi)
        session = EngineeringSession()
        session.use_project(ProjectDraft("TESTE", (80, 80), [roi], {
            "on": [{"sample": {"features": on.to_dict()}}],
            "off": [{"sample": {"features": off.to_dict()}}],
        }))
        result, images = analyze_snapshot(on_frame, session.analysis_inputs(on_frame))
        self.assertEqual(1, len(result.results))
        self.assertEqual("LED_001", result.results[0].id)
        self.assertIsNotNone(images["overlay"])
        self.assertIsNotNone(images["mascara"])


if __name__ == "__main__":
    unittest.main()
