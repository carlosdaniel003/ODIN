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

    def test_save_led_editor_preserves_calibration_and_reloads_project(self):
        from src.models.led_selection import LedSelection
        from src.ui.qt.engineering import EngineeringSession
        from src.ui.qt.main_window import MainWindow, qimage_from_bgr
        from src.platform.f2_tracking_orientation_references import referencia_orientacao_calibrada
        photo = self.cal.save_photo("board_on",self.frame)
        self.cal.save_shape("board_on",self.outline,photo["image_path"])
        orientation = self.cal.save_photo("orientation_90",self.frame)
        matrix,points,stamp = self.cal.orientation("orientation_90")
        self.cal.save_orientation("orientation_90",matrix,points,orientation["image_path"],stamp)
        before = self.repo.config_file.read_bytes()
        old = self.session.draft
        rois = [LedSelection("LED_001",61,61,5),LedSelection("LED_002",70,60,5)]
        with patch.object(self.repo,"escrever_configuracao_atomica",side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                self.session.save_project_rois(rois,(120,120))
        self.assertIs(old,self.session.draft)
        self.assertEqual(before,self.repo.config_file.read_bytes())
        original = self.repo.carregar_configuracao_estrita()["led_projects"]["TESTE"]
        # Exercise the actual Save button in a main window with isolated storage.
        window = MainWindow()
        def cleanup():
            window.camera.state = "idle"
            window._pool.waitForDone(5000)
            self.app.processEvents()
            window.close()
        self.addCleanup(cleanup)
        window.engineering = self.session
        window._frame = self.frame
        window.open_roi_editor()
        self.assertEqual("Salvar neste projeto",window.roi_page.apply_button.text())
        window.roi_page.rois = rois
        with patch.object(window,"_request_technical_views"):
            window.roi_page.apply_button.click()
        self.assertIs(window.dashboard,window.pages.currentWidget())
        restarted = EngineeringSession(self.repo)
        restarted.restore_active_project()
        self.assertEqual("TESTE",restarted.draft.name)
        self.assertEqual(2,len(restarted.draft.rois))
        current = self.repo.carregar_configuracao_estrita()["led_projects"]["TESTE"]
        for key,value in original.items():
            if key not in ("fixed_leds","updated_at"):
                self.assertEqual(value,current[key],key)
        self.assertTrue(referencia_orientacao_calibrada(self.cal.entries()["orientation_90"],stamp))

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

    def test_empty_calibration_defaults_allow_save_and_rename(self):
        from src.platform.f2_board_presence_references import (
            F2_BOARD_PRESENCE_KEY, normalizar_referencias_presenca,
        )
        from src.platform.f2_board_shape_editor import (
            F2_BOARD_SHAPE_KEY, obter_contorno_placa_projeto,
        )
        from src.platform.f2_tracking_orientation_references import (
            F2_TRACKING_ORIENTATION_KEY, normalizar_referencias_orientacao,
        )
        from src.models.led_selection import LedSelection

        cfg = self.repo.carregar_configuracao_estrita()
        cfg["led_projects"]["TESTE"].update({
            F2_BOARD_PRESENCE_KEY: normalizar_referencias_presenca({}),
            F2_BOARD_SHAPE_KEY: obter_contorno_placa_projeto({}, None),
            F2_TRACKING_ORIENTATION_KEY: normalizar_referencias_orientacao({}),
        })
        self.repo.escrever_configuracao_atomica(cfg)
        self.session.use_project(self.session.read_project("TESTE"))
        self.session.apply_rois([LedSelection("LED_001", 65, 60, 5)], (120, 120))
        self.session.save_project("TESTE")
        self.assertEqual("NOVO", self.session.rename_project("TESTE", "Novo"))
        self.assertEqual(65, self.session.read_project("NOVO").rois[0].centro_x)

    def test_real_calibration_blocks_overwrite_and_rename(self):
        self.cal.save_photo("board_on", self.frame)
        original = self.repo.config_file.read_bytes()
        with self.assertRaisesRegex(ValueError, "calibração"):
            self.session.rename_project("TESTE", "Novo")
        with self.assertRaisesRegex(ValueError, "metadados avançados"):
            self.session.save_project("TESTE")
        self.assertEqual(original, self.repo.config_file.read_bytes())

    def test_unknown_or_partial_metadata_is_not_treated_as_empty(self):
        from src.ui.qt.engineering import _has_advanced_project_metadata
        from src.platform.f2_board_presence_references import F2_BOARD_PRESENCE_KEY
        self.assertTrue(_has_advanced_project_metadata({"future_calibration": {}}))
        self.assertTrue(_has_advanced_project_metadata({
            F2_BOARD_PRESENCE_KEY: {"board_on": {"unexpected": 1}},
        }))

    def test_settings_gallery_real_photos_and_refresh(self):
        from src.ui.qt.settings_page import SettingsPage
        from src.ui.qt.main_window import qimage_from_bgr
        photo = self.cal.save_photo("board_on", self.frame)
        self.cal.save_shape("board_on", self.outline, photo["image_path"])
        self.cal.save_photo("orientation_90", self.frame)
        self.session.capture_reference(self.frame, self.session.draft.rois[0], "on")
        page = SettingsPage(self.session)
        self.addCleanup(page.close)
        before = self.repo.config_file.read_bytes()
        page.start(self.frame, qimage_from_bgr(self.frame), True)
        self.assertFalse(page.board_cards["board_on"].image.pixmap().isNull())
        self.assertIn("pendente", page.board_cards["orientation_90"].status.text())
        self.assertTrue(page.board_cards["empty_support"].image.pixmap().isNull())
        self.assertFalse(page.optical_cards["on", 0].image.pixmap().isNull())
        self.assertEqual(before, self.repo.config_file.read_bytes())
        opened = []
        page.calibration.connect(opened.append)
        page.board_cards["orientation_90"].action.click()
        self.assertEqual(["orientation_90"], opened)
        requested = []
        page.reference_requested.connect(lambda kind, index: requested.append((kind,index)))
        page.optical_cards["on", 0].action.click()
        self.assertEqual([("on",0)], requested)
        from PySide6.QtWidgets import QMessageBox
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            page.optical_cards["on",0].remove.click()
        self.assertTrue(page.optical_cards["on", 0].image.pixmap().isNull())
        self.assertTrue(page.optical_cards["on",0].remove.isHidden())
        self.cal.remove_photo("board_on")
        page.refresh_board_gallery()
        self.assertTrue(page.board_cards["board_on"].image.pixmap().isNull())

    def test_fresh_capture_and_project_preview(self):
        import numpy as np
        from src.ui.qt.settings_page import SettingsPage
        from src.ui.qt.f2_calibration_page import F2CalibrationPage
        from src.ui.qt.main_window import qimage_from_bgr
        from src.platform.led_project_preview_store import localizar_arquivo_preview_projeto_led
        latest = [np.full_like(self.frame, 20)]
        provider = lambda: latest[0]
        page = SettingsPage(self.session, provider, qimage_from_bgr)
        self.addCleanup(page.close)
        page.start(self.frame, qimage_from_bgr(self.frame), False)
        from src.ui.qt.reference_editor import ReferenceEditor
        reference = ReferenceEditor(self.session, provider, qimage_from_bgr)
        self.addCleanup(reference.close)
        reference.open_reference("on",0)
        self.assertEqual(20, int(reference.frame[0, 0, 0]))
        latest[0][:] = 40
        self.assertEqual(20, int(reference.frame[0, 0, 0]))
        editor = F2CalibrationPage(self.session, qimage_from_bgr, provider)
        self.addCleanup(editor.close)
        editor.start(self.frame, "board_on")
        editor._use_snapshot()
        self.assertEqual(40, int(editor.frame[0, 0, 0]))
        old = self.session.save_project_preview(self.frame)
        new = self.session.save_project_preview(latest[0])
        self.assertTrue(old.exists())
        self.assertEqual(new, localizar_arquivo_preview_projeto_led(self.repo, "TESTE"))
        before = self.repo.config_file.read_bytes()
        with patch.object(self.repo, "escrever_configuracao_atomica", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                self.session.save_project_preview(self.frame)
        self.assertEqual(before, self.repo.config_file.read_bytes())
        self.assertEqual({old, new}, set(new.parent.glob("*.png")))
        page.refresh_board_gallery()
        self.assertTrue(page.project_card.enlarge.isEnabled())
        self.assertFalse(page.board_cards["empty_support"].enlarge.isEnabled())

    def test_main_photo_direct_capture_and_empty_project(self):
        from src.ui.qt.settings_page import SettingsPage
        from src.ui.qt.main_window import qimage_from_bgr
        from src.platform.led_project_preview_store import localizar_arquivo_preview_projeto_led
        from src.infra.image_io import carregar_imagem_opencv
        from PySide6.QtWidgets import QMessageBox
        self.session.use_project(self.session.create_project("VAZIO"))
        frame = self.frame.copy()
        frame[:] = 87
        page = SettingsPage(self.session, lambda: frame, qimage_from_bgr)
        self.addCleanup(page.close)
        page.start(None, None, False)
        with patch.object(QMessageBox, "question", side_effect=AssertionError("confirmation not expected")):
            page._capture_project_photo()
        path = localizar_arquivo_preview_projeto_led(self.repo, "VAZIO")
        self.assertIsNotNone(path)
        self.assertEqual(87, int(carregar_imagem_opencv(path)[0,0,0]))
        self.assertTrue(page.project_card.enlarge.isEnabled())
        self.assertIsNone(self.session.read_project("VAZIO").resolution)
        self.assertEqual([], self.session.read_project("VAZIO").rois)

    def test_reference_original_and_scope_roundtrip(self):
        roi = self.session.draft.rois[0]
        self.session.capture_reference(self.frame, roi, "on", "project")
        sample = self.session.draft.references["on"][0]["sample"]
        self.assertTrue(Path(sample["source_image_path"]).exists())
        frame, restored = self.session.reference_source("on", "project", 0)
        self.assertEqual(self.frame.shape, frame.shape)
        self.assertEqual(roi.to_dict(), restored.to_dict())
        self.session.move_reference_scope("on", "project", 0)
        global_entry = self.session.draft.references["on"][0]
        self.assertEqual("global", global_entry["scope"])
        self.assertEqual(sample, global_entry["sample"])
        self.session.move_reference_scope("on", "global", 0)
        self.assertEqual("project", self.session.draft.references["on"][0]["scope"])

    def test_presence_cards_capture_remove_and_shared_outline(self):
        from src.ui.qt.settings_page import SettingsPage
        from src.ui.qt.main_window import qimage_from_bgr
        from PySide6.QtWidgets import QMessageBox
        page = SettingsPage(self.session, lambda: self.frame, qimage_from_bgr)
        self.addCleanup(page.close)
        page.start(self.frame, qimage_from_bgr(self.frame), False)
        page._capture_board_photo("board_on")
        on = self.cal.entries()["board_on"]
        self.cal.save_shape("board_on", self.outline, on["image_path"])
        page._capture_board_photo("board_off")
        page.board_cards["empty_support"].action.click()
        shape, stamp = self.cal.shape()
        self.assertIsNotNone(shape)
        self.assertEqual(1, len(self.session.draft.rois))
        self.assertTrue(page.board_cards["board_off"].remove.isEnabled())
        self.assertEqual([], list(page.board_cards["empty_support"].guides))
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            page.board_cards["board_on"].remove.click()
        self.assertFalse(self.cal.entries()["board_on"].get("image_path"))
        self.assertEqual(stamp, self.cal.shape()[1])
        self.assertEqual("board_off", page.contour_slot)

    def test_outline_close_move_keyboard_and_reuse(self):
        from src.ui.qt.f2_calibration_page import F2CalibrationPage
        from src.ui.qt.main_window import qimage_from_bgr
        from PySide6.QtWidgets import QMessageBox
        self.cal.save_photo("board_on", self.frame)
        self.cal.save_photo("board_off", self.frame)
        page = F2CalibrationPage(self.session, qimage_from_bgr)
        self.addCleanup(page.close)
        page.resize(1000,700)
        page.show()
        self.app.processEvents()
        page.start(self.frame, "board_on")
        page._draw_shape()
        for x,y in self.outline:
            page._click(x,y)
        page._click(*self.outline[0])
        self.assertTrue(page.shape_closed)
        self.assertEqual(4,len(page.points))
        page._nudge_shape(1,0)
        self.assertEqual([(x+1,y) for x,y in self.outline],page.points)
        page.shape_vertex.setCurrentIndex(1)
        page._shape_shortcuts[2].activated.emit()
        self.assertEqual((31,39),page.points[0])
        page._drag_start(31,39)
        page._drag_move(32,39)
        page._drag_end()
        self.assertEqual((32,39),page.points[0])
        before = list(page.points)
        page._nudge_shape(-1000,0)
        self.assertEqual(before,page.points)
        page._update_loupe(32,39)
        self.assertFalse(page.loupe.pixmap().isNull())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            page._save_shape()
        page.start(self.frame,"board_off")
        page._draw_shape()
        self.assertTrue(page.shape_closed)
        self.assertEqual(before,page.points)
        page.start(self.frame,"empty_support")
        self.assertTrue(page.shape_controls.isHidden())
        self.assertFalse(page.drawing)

    def test_orientation_cards_capture_and_editor_shared_controls(self):
        import numpy as np
        from src.ui.qt.settings_page import SettingsPage
        from src.ui.qt.f2_calibration_page import F2CalibrationPage
        from src.ui.qt.main_window import qimage_from_bgr
        from src.platform.f2_tracking_orientation_references import F2_ORIENTATION_SLOTS, referencia_orientacao_calibrada
        from PySide6.QtWidgets import QMessageBox
        photo = self.cal.save_photo("board_on", self.frame)
        self.cal.save_shape("board_on", self.outline, photo["image_path"])
        _, stamp = self.cal.shape()
        page = SettingsPage(self.session, lambda: self.frame, qimage_from_bgr)
        self.addCleanup(page.close)
        page.start(self.frame, qimage_from_bgr(self.frame), False)
        self.assertEqual(3, len(F2_ORIENTATION_SLOTS))
        editor = F2CalibrationPage(self.session, qimage_from_bgr)
        self.addCleanup(editor.close)
        for slot in F2_ORIENTATION_SLOTS:
            with self.subTest(slot=slot):
                page._capture_board_photo(slot)
                entry = self.cal.entries()[slot]
                self.assertFalse(referencia_orientacao_calibrada(entry, stamp))
                self.assertTrue(page.board_cards[slot].enlarge.isEnabled())
                self.assertFalse(page.board_cards[slot].remove.isHidden())
                editor.start(self.frame, slot)
                self.assertFalse(editor.vertex_controls.isHidden())
                self.assertTrue(editor.shape_controls.isHidden())
                points = np.asarray(editor.points).copy()
                matrix = editor.matrix.copy()
                with patch.object(self.cal.repository, "carregar_configuracao_estrita", side_effect=AssertionError("unexpected I/O during edit")):
                    editor._shape_shortcuts[1].activated.emit()
                    np.testing.assert_allclose(editor.points, points + (1,0))
                    np.testing.assert_allclose(editor.matrix[:,2], matrix[:,2]+(1,0))
                    editor.shape_vertex.setCurrentIndex(1)
                    before = np.asarray(editor.points).copy()
                    moved_matrix = editor.matrix.copy()
                    editor._nudge_shape(0,-1)
                    np.testing.assert_allclose(editor.points[0], before[0]+(0,-1))
                    np.testing.assert_allclose(editor.points[1:], before[1:])
                    np.testing.assert_allclose(editor.matrix, moved_matrix)
                    editor._drag_start(*editor.points[0])
                    x,y = editor.points[0]
                    editor._drag_move(x+1,y)
                    editor._drag_end()
                    np.testing.assert_allclose(editor.points[0], before[0]+(1,-1))
                    editor._update_loupe(*editor.points[0])
                    self.assertFalse(editor.loupe.pixmap().isNull())
                expected = np.asarray(editor.points).copy()
                with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
                    editor._save_orientation()
                self.assertTrue(referencia_orientacao_calibrada(self.cal.entries()[slot], stamp))
                np.testing.assert_allclose(editor.points, expected)
                page.refresh_board_gallery()
                self.assertEqual("Calibrada", page.board_cards[slot].status.text())
        self.assertEqual(stamp, self.cal.shape()[1])
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            page.board_cards["orientation_90"].remove.click()
        self.assertFalse(self.cal.entries()["orientation_90"].get("image_path"))
        self.assertTrue(referencia_orientacao_calibrada(self.cal.entries()["orientation_180"],stamp))

    def test_empty_project_master_from_camera_and_presence_without_rois(self):
        import numpy as np
        from src.ui.qt.settings_page import SettingsPage
        from src.ui.qt.main_window import qimage_from_bgr, MainWindow
        from types import SimpleNamespace
        empty = self.session.create_project("VAZIO")
        self.session.use_project(empty)
        frame = np.zeros((480,640,3), dtype=np.uint8)
        messages = []
        window = SimpleNamespace(engineering=self.session, log=SimpleNamespace(appendPlainText=messages.append),
                                 _sync_engineering_actions=lambda: None)
        MainWindow._initialize_camera_master(window, frame)
        self.assertEqual((640,480), self.session.draft.resolution)
        self.assertEqual((640,480), self.session.read_project("VAZIO").resolution)
        self.assertEqual([], self.session.draft.rois)
        before = self.repo.config_file.read_bytes()
        MainWindow._initialize_camera_master(window, frame)
        self.assertEqual(before, self.repo.config_file.read_bytes())
        self.assertEqual(1, len(messages))
        page = SettingsPage(self.session, lambda: frame, qimage_from_bgr)
        self.addCleanup(page.close)
        page.start(frame, qimage_from_bgr(frame), False)
        page._capture_board_photo("board_on")
        entry = self.cal.entries()["board_on"]
        self.assertTrue(entry.get("image_path"))
        self.cal.save_shape("board_on", [(30,30),(300,30),(300,200),(30,200)], entry["image_path"])
        self.assertIsNotNone(self.cal.shape()[0])
        with self.assertRaises(ValueError):
            self.session.ensure_master_resolution(np.zeros((720,1280,3), dtype=np.uint8))
        self.assertEqual((640,480), self.session.read_project("VAZIO").resolution)

    def test_first_presence_import_initializes_master_and_failure_is_safe(self):
        import numpy as np
        self.session.use_project(self.session.create_project("VAZIO"))
        frame = np.zeros((480,640,3), dtype=np.uint8)
        before = self.repo.config_file.read_bytes()
        with patch.object(self.repo, "escrever_configuracao_atomica", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                self.session.ensure_master_resolution(frame)
        self.assertIsNone(self.session.draft.resolution)
        self.assertEqual(before, self.repo.config_file.read_bytes())
        self.cal.save_photo("empty_support", frame)
        self.assertEqual((640,480), self.session.draft.resolution)
        self.assertEqual((640,480), self.session.read_project("VAZIO").resolution)
        self.assertEqual([], self.session.draft.rois)

    def test_configure_reference_captures_current_frame_not_previous_source(self):
        from src.ui.qt.settings_page import SettingsPage
        from src.ui.qt.reference_editor import ReferenceEditor
        from src.ui.qt.engineering_pages import RoiPage
        from src.ui.qt.main_window import qimage_from_bgr
        import numpy as np
        latest = [np.full_like(self.frame, 17)]
        self.session.capture_reference(self.frame, self.session.draft.rois[0], "on")
        page = SettingsPage(self.session, lambda: latest[0], qimage_from_bgr)
        self.addCleanup(page.close)
        editor = ReferenceEditor(self.session, lambda: latest[0], qimage_from_bgr)
        self.addCleanup(editor.close)
        page.reference_requested.connect(editor.open_reference)
        page.start(self.frame, qimage_from_bgr(self.frame), False)
        page.optical_cards["on",0].action.click()
        self.assertIsInstance(editor, RoiPage)
        self.assertEqual(17, int(editor.frame[0,0,0]))
        self.assertEqual("project", editor.entry["scope"])
        latest[0][:] = 58
        self.assertEqual(17,int(editor.frame[0,0,0]))
        page.optical_cards["off",0].action.click()
        self.assertEqual(58,int(editor.frame[0,0,0]))
        self.assertIsNone(editor.entry)
        latest[0] = None
        page.optical_cards["on",0].action.click()
        self.assertIsNone(editor.frame)
        self.assertFalse(editor.apply_button.isEnabled())
        editor.load_original()
        self.assertEqual(0,int(editor.frame[0,0,0]))
        self.assertTrue(editor.apply_button.isEnabled())
        before = [roi.to_dict() for roi in self.session.draft.rois]
        editor.scope.setChecked(True)
        saved = []
        editor.saved.connect(lambda: saved.append(True))
        editor._apply()
        self.assertEqual([True], saved)
        self.assertEqual("global", self.session.draft.references["on"][0]["scope"])
        self.assertEqual(before, [roi.to_dict() for roi in self.session.draft.rois])

    def test_contour_delete_keys_and_closure_by_first_vertex(self):
        from src.ui.qt.f2_calibration_page import F2CalibrationPage
        from src.ui.qt.main_window import qimage_from_bgr
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.cal.save_photo("board_on",self.frame)
        page = F2CalibrationPage(self.session,qimage_from_bgr)
        self.addCleanup(page.close)
        page.resize(1000,700)
        page.show()
        self.app.processEvents()
        page.start(self.frame,"board_on")
        page._draw_shape()
        for x,y in self.outline:
            page._click(x,y)
        QTest.keyClick(page.canvas, Qt.Key.Key_Backspace)
        self.assertEqual(self.outline[:3],page.points)
        QTest.keyClick(page.canvas, Qt.Key.Key_Delete)
        self.assertEqual(self.outline[:2],page.points)
        for x,y in self.outline[2:]:
            page._click(x,y)
        page._select_move_tool()
        self.assertFalse(page.shape_closed)
        page._click(*self.outline[0])
        self.assertTrue(page.shape_closed)
        self.assertEqual(self.outline,page.points)
        page._drag_start(*self.outline[1])
        page._drag_end()
        QTest.keyClick(page.canvas, Qt.Key.Key_Right)
        self.assertEqual((91,40),page.points[1])
        self.assertEqual(self.outline[0],page.points[0])

    def test_outline_tools_mouse_hit_selection_and_save(self):
        from src.ui.qt.f2_calibration_page import F2CalibrationPage
        from src.ui.qt.main_window import qimage_from_bgr
        photo = self.cal.save_photo("board_on",self.frame)
        self.cal.save_shape("board_on",self.outline,photo["image_path"])
        page = F2CalibrationPage(self.session,qimage_from_bgr)
        self.addCleanup(page.close)
        page.resize(1000,700)
        page.show()
        self.app.processEvents()
        page.start(self.frame,"board_on")
        page._draw_shape()
        self.assertTrue(page.move_tool.isChecked())
        self.assertTrue(page.save_action.isEnabled())
        page._drag_start(*self.outline[1])
        self.assertEqual(1,page.shape_vertex.currentData())
        page._drag_move(91,40)
        page._drag_end()
        self.assertEqual((91,40),page.points[1])
        self.assertEqual(self.outline[0],page.points[0])
        page._drag_start(60,60)
        self.assertEqual(-1,page.shape_vertex.currentData())
        page._drag_end()
        page._new_shape()
        self.assertTrue(page.draw_tool.isChecked())
        self.assertFalse(page.save_action.isEnabled())

    def test_project_restart_preserves_selected_calibration_and_dirty_gallery(self):
        from src.ui.qt.engineering import EngineeringSession
        from src.ui.qt.f2_calibration import F2Calibration
        from src.ui.qt.settings_page import SettingsPage
        from src.ui.qt.main_window import qimage_from_bgr
        photo = self.cal.save_photo("board_on", self.frame)
        self.cal.save_shape("board_on", self.outline, photo["image_path"])
        self.session.capture_reference(self.frame, self.session.draft.rois[0], "on")
        self.session.create_project("OUTRO")
        self.session.activate_project(self.session.read_project("OUTRO"))
        self.session.activate_project(self.session.read_project("TESTE"))
        before = self.repo.config_file.read_bytes()
        restarted = EngineeringSession(self.repo)
        restarted.restore_active_project()
        self.assertEqual("TESTE", restarted.draft.name)
        self.assertEqual(before,self.repo.config_file.read_bytes())
        cal = F2Calibration(restarted)
        self.assertEqual(photo["image_path"], cal.entries()["board_on"]["image_path"])
        self.assertIsNotNone(cal.shape()[0])
        self.assertEqual(1,len(restarted.draft.references["on"]))
        restarted.draft.rois = []
        page = SettingsPage(restarted,image_converter=qimage_from_bgr)
        self.addCleanup(page.close)
        page.start(None,None,True)
        self.assertFalse(page.board_cards["board_on"].image.pixmap().isNull())
        self.assertFalse(page.contour_card.image.pixmap().isNull())
        self.assertEqual(before,self.repo.config_file.read_bytes())
        with self.assertRaises(ValueError):
            cal.context()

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
            page.start(self.frame, "empty_support")
            self.assertEqual("empty_support", page.slot.currentData())
            self.assertIsNone(page.path)
            self.assertIn("Sem foto", page.photo_status.text())
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()
