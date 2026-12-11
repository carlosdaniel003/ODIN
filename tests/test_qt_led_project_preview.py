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
class QtProjectPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import numpy as np
        from src.infra.config_repository import ConfigRepository
        from src.infra.image_io import salvar_imagem_opencv
        from src.models.led_selection import LedSelection
        from src.ui.qt.engineering import EngineeringSession
        from src.platform.led_project_preview_store import definir_preview_projeto_led

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.repo = ConfigRepository(root / "config.json")
        self.session = EngineeringSession(self.repo)
        self.session.apply_rois([LedSelection("LED_001", 40, 40, 6)], (100, 80))
        self.session.save_project("COM_FOTO", new=True)
        self.session.save_project("SEM_FOTO", new=True)
        directory = root / "led_project_previews"
        directory.mkdir()
        self.photo = directory / "foto.jpg"
        self.assertTrue(salvar_imagem_opencv(self.photo, np.full((80, 100, 3), 100, dtype=np.uint8)))
        definir_preview_projeto_led(self.repo, "COM_FOTO", str(self.photo))

    def test_real_preview_and_rois_clear_on_selection(self):
        from src.ui.qt.engineering_pages import ProjectPage
        original = self.repo.config_file.read_bytes()
        page = ProjectPage(self.session)
        self.addCleanup(page.close)
        page.refresh()
        page.select_project("COM_FOTO")
        self.assertIsNotNone(page.preview._image)
        self.assertEqual(2, len(page.preview._overlays))
        self.assertEqual("#facc15", page.preview._overlays[0].pen().color().name())
        self.assertTrue(page.confirm.isEnabled())
        page.select_project("SEM_FOTO")
        self.assertIsNone(page.preview._image)
        self.assertEqual([], page.preview._overlays)
        self.assertTrue(page.confirm.isEnabled())
        self.assertEqual(original, self.repo.config_file.read_bytes())

    def test_hover_preview_does_not_select_or_write_project(self):
        from src.ui.qt.engineering_pages import ProjectPage
        original = self.repo.config_file.read_bytes()
        page = ProjectPage(self.session)
        self.addCleanup(page.close)
        page.refresh()
        page.select_project("SEM_FOTO")
        selected = page.current
        from PySide6.QtCore import Qt
        item = page.selector.findItems("COM_FOTO", Qt.MatchFlag.MatchExactly)[0]
        page._queue_hover(item)
        page._hover_timer.stop()
        page._show_hover()
        self.assertIsNotNone(page.preview._image)
        self.assertEqual("SEM_FOTO", page._selected_name())
        self.assertIs(selected, page.current)
        self.assertIn("PRÉVIA", page.preview_title.text())
        chosen = []
        page.chosen.connect(chosen.append)
        page._choose()
        self.assertEqual("SEM_FOTO", chosen[0].name)
        page._restore_selected()
        self.assertIsNone(page.preview._image)
        self.assertEqual(original, self.repo.config_file.read_bytes())
        self.assertEqual("SEM_FOTO", self.session.draft.name)

    def test_search_and_new_empty_project(self):
        from unittest.mock import patch
        from src.ui.qt.engineering_pages import ProjectPage
        page = ProjectPage(self.session)
        self.addCleanup(page.close)
        page.refresh()
        page.search.setText("com_")
        self.assertEqual("COM_FOTO", page._selected_name())
        self.assertEqual("PROJETOS · 1/2", page.count.text())
        page.search.setText("sem correspondência")
        self.assertFalse(page.confirm.isEnabled())
        with patch("src.ui.qt.engineering_pages.QInputDialog.getText", return_value=("Novo vazio", True)):
            page._new_project()
        self.assertEqual("NOVO VAZIO", page._selected_name())
        self.assertEqual([], page.current.rois)
        self.assertIsNone(page.current.resolution)
        self.assertEqual("SEM_FOTO", self.session.draft.name)

    def test_relocated_windows_path_and_missing_file(self):
        from src.platform.led_project_preview_store import definir_preview_projeto_led
        from src.ui.qt.engineering_pages import ProjectPage
        definir_preview_projeto_led(self.repo, "COM_FOTO",
            r"C:\\old\\data\\config\\led_project_previews\\foto.jpg")
        page = ProjectPage(self.session)
        self.addCleanup(page.close)
        page.refresh()
        page.select_project("COM_FOTO")
        self.assertIsNotNone(page.preview._image)
        self.photo.unlink()
        page.refresh()
        page.select_project("COM_FOTO")
        self.assertIsNone(page.preview._image)
        self.assertTrue(page.confirm.isEnabled())

    def test_incompatible_photo_keeps_image_without_roi_overlay(self):
        import numpy as np
        from src.infra.image_io import salvar_imagem_opencv
        from src.ui.qt.engineering_pages import ProjectPage
        self.assertTrue(salvar_imagem_opencv(self.photo, np.zeros((40, 50, 3), dtype=np.uint8)))
        page = ProjectPage(self.session)
        self.addCleanup(page.close)
        page.refresh()
        page.select_project("COM_FOTO")
        self.assertIsNotNone(page.preview._image)
        self.assertEqual([], page.preview._overlays)
        self.assertIn("incompatível", page.preview_status.text())


if __name__ == "__main__":
    unittest.main()
