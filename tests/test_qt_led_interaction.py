import os
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Instale requirements-qt.txt")
class QtInteractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_window_shortcuts_and_log_clipboard(self):
        from PySide6.QtCore import Qt
        from src.ui.qt.main_window import MainWindow
        window = MainWindow()
        self.addCleanup(window.close)
        window.show()
        self.app.processEvents()
        shortcuts = {s.key().toString(): s for s in window._window_shortcuts}
        self.assertEqual(Qt.ShortcutContext.WindowShortcut, shortcuts["F11"].context())
        shortcuts["F11"].activated.emit()
        self.assertTrue(window.isFullScreen())
        shortcuts["Esc"].activated.emit()
        self.assertFalse(window.isFullScreen())
        window.log.setPlainText("ODIN diagnostic")
        window.copy_log()
        self.assertEqual("ODIN diagnostic", self.app.clipboard().text())

    def test_image_copy_and_viewer_zoom_canvas(self):
        import numpy as np
        from src.ui.qt.main_window import ImageCard, qimage_from_bgr
        from src.ui.qt.dashboard_widgets import ImageViewer
        card = ImageCard("Canal V", "Sem imagem")
        self.addCleanup(card.close)
        self.assertFalse(card.copy_button.isEnabled())
        card.set_image(qimage_from_bgr(np.zeros((80, 120, 3), dtype=np.uint8)))
        card.set_rotation(90)
        card.copy_image()
        image = self.app.clipboard().image()
        self.assertEqual((80, 120), (image.width(), image.height()))
        with patch("src.ui.qt.main_window.ImageViewer") as viewer:
            card.image.clicked.emit()
            self.assertEqual(1, viewer.call_count)
            viewer.return_value.showFullScreen.assert_called_once()
            viewer.return_value.exec.assert_called_once()
        dialog = ImageViewer("Canal V", card.full_pixmap())
        self.addCleanup(dialog.close)
        self.assertEqual((80, 120), (dialog.canvas._image.pixmap().width(), dialog.canvas._image.pixmap().height()))
        dialog.canvas._zoom = 3
        dialog.canvas.reset_zoom()
        self.assertEqual(1, dialog.canvas._zoom)
        card.set_image(None)
        self.assertFalse(card.expand_button.isEnabled())

    def test_roi_drag_resize_delete_and_loupe(self):
        import numpy as np
        from src.models.led_selection import LedSelection
        from src.ui.qt.engineering_pages import RoiPage
        from src.ui.qt.main_window import qimage_from_bgr
        source = [LedSelection("LED_001", 40, 40, 8)]
        page = RoiPage()
        self.addCleanup(page.close)
        page.start(qimage_from_bgr(np.zeros((120, 160, 3), dtype=np.uint8)), (160, 120), source)
        page.mode.setCurrentIndex(2)
        self.assertTrue(page.canvas.drag_enabled)
        page._drag_start(40, 40)
        page._drag_move(60, 55)
        page._drag_end()
        self.assertEqual((60, 55), (page.rois[0].centro_x, page.rois[0].centro_y))
        page.radius.setValue(12)
        page._resize_selected()
        self.assertEqual(12, page.rois[0].raio)
        page._update_loupe(60, 55)
        self.assertFalse(page.loupe.pixmap().isNull())
        self.assertEqual((190, 190), (page.loupe.pixmap().width(), page.loupe.pixmap().height()))
        page._delete_shortcuts[0].activated.emit()
        self.assertEqual([], page.rois)
        self.assertEqual((40, 40, 8), (source[0].centro_x, source[0].centro_y, source[0].raio))

    def test_polygon_resize_preserves_shape_and_delete_undo_vertex(self):
        import numpy as np
        from src.platform.freeform_segment_roi import criar_segmento_livre_por_pontos
        from src.ui.qt.engineering_pages import RoiPage
        from src.ui.qt.main_window import qimage_from_bgr
        polygon = criar_segmento_livre_por_pontos([(40,40),(60,40),(55,60),(40,60)], "LED_001")
        page = RoiPage()
        self.addCleanup(page.close)
        page.start(qimage_from_bgr(np.zeros((120,160,3), dtype=np.uint8)), (160,120), [polygon])
        page.list.setCurrentRow(0)
        page.width.setValue(polygon.largura*2)
        page.height.setValue(polygon.altura*2)
        page._resize_selected()
        self.assertEqual(polygon.largura*2, page.rois[0].largura)
        self.assertEqual(4, len(page.rois[0].pontos_segmento_livre))
        page.mode.setCurrentIndex(3)
        page._click(30, 30)
        page._click(50, 30)
        page._delete_shortcuts[1].activated.emit()
        self.assertEqual([(30,30)], page.points)
        self.assertEqual(1, len(page.rois))

    def test_camera_startup_preference_and_ambiguity(self):
        from src.ui.qt.camera_controller import preferred_camera_index
        self.assertEqual(0, preferred_camera_index({0: None}, "linux"))
        self.assertIsNone(preferred_camera_index({0: None, 1: None}, "linux"))
        self.assertEqual(1, preferred_camera_index({0: None, 1: None}, "win32"))
        self.assertEqual(2, preferred_camera_index({2: None}, "win32"))
        self.assertIsNone(preferred_camera_index({0: None}, "win32"))
        self.assertIsNone(preferred_camera_index({1: None, 2: None}, "win32"))
