import json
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
class QtPersistenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from src.infra.config_repository import ConfigRepository
        from src.ui.qt.engineering import EngineeringSession
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "config.json"
        self.repo = ConfigRepository(self.path)
        self.session = EngineeringSession(self.repo)

    def make_roi(self):
        from src.platform.freeform_segment_roi import criar_segmento_livre_por_pontos
        return criar_segmento_livre_por_pontos([(30, 30), (50, 30), (48, 45), (30, 45)], "LED_001")

    def test_create_empty_project_then_save_masks(self):
        self.session.apply_rois([self.make_roi()], (100, 80))
        original = self.session.save_project("ORIGINAL", new=True)
        new = self.session.create_project("Novo")
        self.assertEqual([], new.rois)
        self.assertIsNone(new.resolution)
        self.assertIs(original, self.session.draft)
        with self.assertRaises(ValueError):
            self.session.create_project("NOVO")
        with self.assertRaises(ValueError):
            self.session.create_project(" ")
        self.session.use_project(new)
        self.session.apply_rois([self.make_roi()], (100, 80))
        result = self.session.save_project("NOVO")
        self.assertEqual((100, 80), result.resolution)
        self.assertEqual(1, len(result.rois))
        self.assertEqual(original.rois[0].to_dict(), self.session.read_project("ORIGINAL").rois[0].to_dict())

    def test_save_and_reload_polygon_with_master_resolution(self):
        roi = self.make_roi()
        self.session.apply_rois([roi], (100, 80))
        result = self.session.save_project("Teste", new=True)
        self.assertEqual("TESTE", result.name)
        self.assertEqual((100, 80), result.resolution)
        self.assertEqual(roi.com_normalizacao(100, 80).to_dict(), result.rois[0].to_dict())
        self.assertTrue(result.rois[0].eh_segmento_livre)
        with self.assertRaises(ValueError):
            self.session.save_project("TESTE", new=True)

    def test_preserve_metadata_and_prevent_overwrite(self):
        roi = self.make_roi().com_normalizacao(100, 80)
        self.repo.escrever_configuracao_atomica({
            "led_projects": {"ANTIGO": {
                "name": "ANTIGO", "fixed_leds": [roi.to_dict()],
                "references": {}, "updated_at": None,
                "master_resolution": {"width": 100, "height": 80},
                "f2_board_shape": {"preserve": [1, 2]},
                "f2_orientation_references": {"preserve": 3},
            }},
            "settings": {"active_led_project": "ANTIGO"},
            "other_subsystem": {"value": 42},
        })
        original = self.repo.carregar_configuracao_estrita()
        self.session.use_project(self.session.read_project("ANTIGO"))
        self.session.apply_rois([self.make_roi()], (100, 80))
        with self.assertRaises(ValueError):
            self.session.save_project("ANTIGO")
        self.assertEqual(original, self.repo.carregar_configuracao_estrita())
        self.session.save_project("NOVO", new=True)
        saved = self.repo.carregar_configuracao_estrita()
        for key in ("fixed_leds", "master_resolution", "f2_board_shape", "f2_orientation_references"):
            self.assertEqual(original["led_projects"]["ANTIGO"][key], saved["led_projects"]["ANTIGO"][key])
        self.assertEqual(original["other_subsystem"], saved["other_subsystem"])
        self.assertNotIn("f2_board_shape", saved["led_projects"]["NOVO"])

    def test_reference_roundtrip_and_failed_write_keeps_original(self):
        import numpy as np
        self.session.apply_rois([self.make_roi()], (100, 80))
        self.session.save_project("TESTE", new=True)
        frame = np.full((80, 100, 3), 180, dtype=np.uint8)
        roi = self.session.draft.rois[0]
        self.session.capture_reference(frame, roi, "on")
        original = self.path.read_bytes()
        entry = self.session.draft.references["on"][0]
        first = Path(entry["sample"]["image_path"])
        self.assertTrue(first.is_file())
        self.assertTrue(entry["sample"]["features"])
        with patch.object(self.repo, "escrever_configuracao_atomica", side_effect=OSError("write failed")):
            with self.assertRaises(OSError):
                self.session.capture_reference(frame, roi, "on", index=0)
        self.assertEqual(original, self.path.read_bytes())
        self.assertEqual([first], list(self.path.parent.glob("reference_qt_*.png")))
        self.session.remove_reference("on", "project", 0)
        self.assertEqual([], self.session.draft.references["on"])
        self.assertTrue(first.exists())

    def test_invalid_json_and_atomic_failure(self):
        self.session.apply_rois([self.make_roi()], (100, 80))
        self.path.write_text("{broken", encoding="utf-8")
        with self.assertRaises(json.JSONDecodeError):
            self.session.save_project("TESTE", new=True)
        self.assertEqual("{broken", self.path.read_text(encoding="utf-8"))
        self.path.write_text('{"old": 1}', encoding="utf-8")
        with patch("src.infra.config_repository.os.replace", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                self.repo.escrever_configuracao_atomica({"new": 2})
        self.assertEqual({"old": 1}, self.repo.carregar_configuracao_estrita())
        self.assertEqual([], list(self.path.parent.glob(".odin-config-*.tmp")))

    def test_settings_categories_and_production_preferences(self):
        from unittest.mock import patch
        from src.ui.qt.settings_page import SettingsPage
        from PySide6.QtWidgets import QMessageBox
        self.session.save_camera_settings({"rotation": 180})
        before = self.repo.carregar_configuracao_estrita()
        page = SettingsPage(self.session)
        self.addCleanup(page.close)
        page.start(None, None, False)
        self.assertEqual(3, page.sections.count())
        self.assertEqual(2, page.sections.currentIndex())
        self.assertTrue(page.project_section.isAncestorOf(page.optical_cards["on",0]))
        self.assertTrue(page.camera_section.isAncestorOf(page.rotation))
        self.assertTrue(page.production_section.isAncestorOf(page.automatic))
        self.assertFalse(page.save_camera.isEnabled())
        page.navigation.setCurrentRow(1)
        self.assertEqual(1, page.sections.currentIndex())
        self.assertEqual(before, self.repo.carregar_configuracao_estrita())
        page.automatic.setChecked(True)
        page.tracking.setChecked(True)
        page.save_results.setChecked(False)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            page._save_production()
        self.assertEqual(
            {"automatic": True, "tracking": True, "save_results": False},
            self.session.production_settings(),
        )
        self.assertEqual(180, self.session.camera_settings()["rotation"])
        page.start(None, None, True)
        self.assertTrue(page.save_camera.isEnabled())
        self.assertTrue(page.automatic.isChecked())
        self.assertTrue(page.tracking.isChecked())
        self.assertFalse(page.save_results.isChecked())

    def test_live_camera_preview_apply_restore_and_disconnection(self):
        import numpy as np
        from types import SimpleNamespace
        from src.ui.qt.settings_page import SettingsPage
        from src.ui.qt.main_window import qimage_from_bgr
        from PySide6.QtWidgets import QMessageBox

        class Camera:
            index = 0
            pending = False
            stopped = False
            def __init__(self, settings):
                self.settings = dict(settings)
                self.status = {}
            def live_control_context(self):
                return {"settings": dict(self.settings), "status": self.status, "values": {}, "pending": self.pending}
            def apply_live_controls(self, updates):
                changed = any(self.settings.get(k) != v for k, v in updates.items())
                if updates.get("brightness_enabled"):
                    self.status["brightness"] = {"status":"aplicado", "valor_solicitado":updates["brightness"],
                                                 "valor_lido":updates["brightness"]}
                else:
                    self.status["brightness"] = {"status":"restaurado","valor_solicitado":0,"valor_lido":0}
                self.settings.update(updates)
                return changed
            def stop(self):
                self.stopped = True

        self.session.save_camera_settings({"brightness_enabled": False, "brightness": 0})
        before = self.repo.carregar_configuracao_estrita()
        camera = Camera(self.session.camera_settings())
        page = SettingsPage(self.session, image_converter=qimage_from_bgr, camera_controller=camera)
        self.addCleanup(page.close)
        page.start(None, None, False)
        page.navigation.setCurrentRow(0)
        self.assertFalse(page.rotation.isEnabled())
        self.assertTrue(page.apply_camera.isEnabled())
        enabled, value = page.advanced["brightness"]
        from PySide6.QtWidgets import QSlider
        self.assertIsInstance(value.slider,QSlider)
        self.assertFalse(value.isEnabled())
        enabled.setChecked(True)
        self.assertTrue(value.isEnabled())
        value.setValue(30)
        self.assertTrue(page._apply_camera())
        self.assertFalse(page.can_leave())
        snapshot = SimpleNamespace(estado="conectada", frame=np.zeros((80, 100, 3), dtype=np.uint8),
                                   resolucao=(100, 80), fps_real=20, formato_real="MJPG", mensagem="ok")
        page._last_camera_preview = 0
        page.update_camera_snapshot(snapshot)
        self.assertFalse(page.camera_preview.pixmap().isNull())
        self.assertTrue(page.save_camera.isEnabled())
        self.assertIn("confirmado",page.hardware_status["brightness"].text())
        # Driver rejects a subsequent write: do not let it reach disk.
        value.setValue(35)
        page._apply_camera()
        camera.status["brightness"]["valor_lido"] = 30
        page._last_camera_preview = 0
        page.update_camera_snapshot(snapshot)
        self.assertFalse(page.save_camera.isEnabled())
        self.assertIn("brightness",page._camera_failures)
        self.assertEqual(before,self.repo.carregar_configuracao_estrita())
        page._restore_camera()
        page._last_camera_preview = 0
        page.update_camera_snapshot(snapshot)
        self.assertTrue(page.can_leave())
        self.assertFalse(camera.settings["brightness_enabled"])
        self.assertEqual(before, self.repo.carregar_configuracao_estrita())
        enabled.setChecked(True)
        value.setValue(40)
        page._apply_camera()
        page._last_camera_preview = 0
        page.update_camera_snapshot(SimpleNamespace(estado="desconectada", mensagem="sem sinal"))
        self.assertFalse(page.stop_camera.isHidden())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            page._discard_and_stop_camera()
        self.assertTrue(camera.stopped)
        self.assertTrue(page.can_leave())
        self.assertEqual(before, self.repo.carregar_configuracao_estrita())

    def test_production_preferences_atomic_failure(self):
        self.session.save_production_settings(automatic=False, tracking=False, save_results=True)
        before = self.repo.carregar_configuracao_estrita()
        with patch("src.infra.config_repository.os.replace", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                self.session.save_production_settings(automatic=True, tracking=True, save_results=False)
        self.assertEqual(before, self.repo.carregar_configuracao_estrita())

    def test_startup_automation_preserves_every_other_setting_and_last_project(self):
        from src.ui.qt.engineering import EngineeringSession
        self.session.create_project("PRIMEIRO")
        self.session.create_project("ULTIMO")
        for name in ("PRIMEIRO","ULTIMO","PRIMEIRO"):
            self.session.activate_project(self.session.read_project(name))
            self.session.save_production_settings(automatic=False, tracking=False, save_results=False,
                                                  shift_starts=("06:45","16:33","23:45"))
            before = self.repo.carregar_configuracao_estrita()
            restarted = EngineeringSession(self.repo)
            restarted.enable_startup_automation()
            restarted.restore_active_project()
            self.assertEqual(name, restarted.draft.name)
            self.assertEqual({"automatic":True,"tracking":True,"save_results":False},
                             restarted.production_settings())
            from src.platform.f2_automatic_analysis import F2_AUTO_SETTING_KEY
            from src.platform.f2_object_tracking import F2_OBJECT_TRACKING_SETTING_KEY
            before["settings"].update({F2_AUTO_SETTING_KEY:True,F2_OBJECT_TRACKING_SETTING_KEY:True})
            self.assertEqual(before,self.repo.carregar_configuracao_estrita())
            with patch.object(self.repo, "escrever_configuracao_atomica",
                              side_effect=AssertionError("unnecessary write")):
                restarted.enable_startup_automation()

    def test_shift_slider_and_manual_input_preserve_schedule_and_other_settings(self):
        from src.ui.qt.settings_page import SettingsPage
        from PySide6.QtWidgets import QMessageBox
        self.session.save_production_settings(automatic=True, tracking=True, save_results=False,
                                              shift_starts=("06:45","16:33","00:00"))
        before = self.repo.config_file.read_bytes()
        page = SettingsPage(self.session)
        self.addCleanup(page.close)
        page.start(None, None, True)
        first, second, third = page.shift_times
        self.assertEqual(405, first.slider.value())
        second.slider.setValue(16*60+40)
        self.assertEqual("16:40",second.field.text())
        third.field.setText("23:47")
        self.assertEqual(23*60+47,third.slider.value())
        self.assertEqual(before,self.repo.config_file.read_bytes())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes) as question:
            third.field.setText("23:")
            page._save_production()
            question.assert_not_called()
            self.assertIn("HH:mm",page.status.text())
            self.assertEqual(before,self.repo.config_file.read_bytes())
            third.field.setText("23:47")
            page._save_production()
        self.assertEqual(("06:45","16:40","23:47"),self.session.shift_starts())
        page.start(None,None,True)
        self.assertEqual("23:47",third.field.text())
        self.assertEqual(23*60+47,third.slider.value())

    def test_shift_schedule_is_persisted_and_validated(self):
        self.session.save_production_settings(automatic=True, tracking=False, save_results=True,
                                              shift_starts=("06:45","16:33","23:45"))
        self.assertEqual(("06:45","16:33","23:45"),self.session.shift_starts())
        before = self.repo.config_file.read_bytes()
        with self.assertRaises(ValueError):
            self.session.save_production_settings(automatic=False, tracking=False, save_results=False,
                                                  shift_starts=("06:45","16:33","16:33"))
        self.assertEqual(before,self.repo.config_file.read_bytes())

    def test_polygon_editor_and_camera_settings(self):
        import numpy as np
        from src.ui.qt.engineering_pages import RoiPage
        from src.ui.qt.main_window import qimage_from_bgr
        page = RoiPage()
        try:
            page.start(qimage_from_bgr(np.zeros((80, 100, 3), dtype=np.uint8)), (100, 80), [])
            page.mode.setCurrentIndex(3)
            for x, y in [(20, 20), (40, 20), (30, 40)]:
                page._click(x, y)
            page._finish_points()
            self.assertTrue(page.rois[0].eh_segmento_livre)
            self.assertEqual([], page.points)
        finally:
            page.close()
        self.session.save_camera_settings({"rotation": 180, "format": "MJPG", "fps": 20, "fps_mode": "manual"})
        camera = self.session.camera_settings()
        self.assertEqual(180, camera["rotation"])
        self.assertEqual("MJPG", camera["format"])
        self.assertEqual(20, camera["fps"])
        self.session.save_camera_settings({"exposure_enabled": True, "exposure_auto": False, "exposure": -5})
        self.session.save_camera_settings({"rotation": 0})
        advanced = self.session.camera_settings()
        self.assertTrue(advanced["exposure_enabled"])
        self.assertFalse(advanced["exposure_auto"])
        self.assertEqual(-5, advanced["exposure"])
        self.session.apply_rois([self.make_roi()], (100, 80))
        self.session.save_project("TESTE", new=True)
        self.assertEqual(-5, self.session.camera_settings()["exposure"])


if __name__ == "__main__":
    unittest.main()
