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
        page.selector.setCurrentText("COM_FOTO")
        self.assertIsNotNone(page.preview._image)
        self.assertEqual(2, len(page.preview._overlays))
        self.assertEqual("#facc15", page.preview._overlays[0].pen().color().name())
        self.assertTrue(page.confirm.isEnabled())
        page.selector.setCurrentText("SEM_FOTO")
        self.assertIsNone(page.preview._image)
        self.assertEqual([], page.preview._overlays)
        self.assertTrue(page.confirm.isEnabled())
        self.assertEqual(original, self.repo.config_file.read_bytes())

    def test_relocated_windows_path_and_missing_file(self):
        from src.platform.led_project_preview_store import definir_preview_projeto_led
        from src.ui.qt.engineering_pages import ProjectPage
        definir_preview_projeto_led(self.repo, "COM_FOTO",
            r"C:\\old\\data\\config\\led_project_previews\\foto.jpg")
        page = ProjectPage(self.session)
        self.addCleanup(page.close)
        page.refresh()
        page.selector.setCurrentText("COM_FOTO")
        self.assertIsNotNone(page.preview._image)
        self.photo.unlink()
        page.refresh()
        page.selector.setCurrentText("COM_FOTO")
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
        page.selector.setCurrentText("COM_FOTO")
        self.assertIsNotNone(page.preview._image)
        self.assertEqual([], page.preview._overlays)
        self.assertIn("incompatível", page.preview_status.text())


if __name__ == "__main__":
    unittest.main()
