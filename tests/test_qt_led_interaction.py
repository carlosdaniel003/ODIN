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
        for _ in range(4):
            page.canvas.resize_requested.emit(1)
        self.assertEqual(12, page.rois[0].raio)
        page.canvas.resize_requested.emit(-1)
        self.assertEqual(11, page.rois[0].raio)
        page._update_loupe(60, 55)
        self.assertFalse(page.loupe.pixmap().isNull())
        self.assertEqual((190, 190), (page.loupe.pixmap().width(), page.loupe.pixmap().height()))
        page._delete_shortcuts[0].activated.emit()
        self.assertEqual([], page.rois)
        self.assertEqual((40, 40, 8), (source[0].centro_x, source[0].centro_y, source[0].raio))

    def test_rotation_handle_mouse_gesture_preserves_geometry_and_draft(self):
        import numpy as np
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtTest import QTest
        from src.models.led_selection import LedSelection
        from src.core.roi_geometry import pontos_segmento
        from src.platform.freeform_segment_roi import criar_segmento_livre_por_pontos
        from src.ui.qt.engineering_pages import RoiPage
        from src.ui.qt.main_window import qimage_from_bgr

        segment = LedSelection("LED_001", 80, 60, 12, tipo_roi="segmento", largura=36, altura=10)
        polygon = criar_segmento_livre_por_pontos([(105,40),(135,40),(128,60),(105,60)], "LED_002")
        circle = LedSelection("LED_003", 30, 35, 8)
        page = RoiPage()
        self.addCleanup(page.close)
        page.resize(1100, 750)
        page.show()
        self.app.processEvents()
        page.start(qimage_from_bgr(np.zeros((140, 180, 3), dtype=np.uint8)), (180,140),
                   [segment, polygon, circle])
        page.mode.setCurrentIndex(2)
        canvas = page.canvas
        viewport = canvas.viewport()
        button = Qt.MouseButton.LeftButton
        QTest.mouseClick(viewport, button, pos=canvas.mapFromScene(QPointF(80,60)))
        self.assertIsNotNone(canvas._rotation_handle)
        handle = canvas.mapFromScene(canvas._rotation_handle.pos())
        center = canvas.mapFromScene(QPointF(80,60))
        delta = handle - center
        target = center + type(delta)(-delta.y(), delta.x())
        QTest.mousePress(viewport, button, pos=handle)
        self.assertIsNotNone(page._rotation)
        QTest.mouseMove(viewport, target)
        QTest.mouseRelease(viewport, button, pos=target)
        rotated = page.rois[0]
        self.assertAlmostEqual(90, rotated.angulo, delta=2)
        self.assertEqual((80,60,36,10), (rotated.centro_x,rotated.centro_y,rotated.largura,rotated.altura))
        self.assertEqual(0, segment.angulo)
        page.list.setCurrentRow(1)
        self.assertIsNotNone(canvas._rotation_handle)
        original = page.rois[1]
        x,y = original.centro_x, original.centro_y
        page._rotate_start(x, y-20)
        page._rotate_move(x+20,y)
        self.assertAlmostEqual(90, page.rois[1].angulo, delta=.01)
        self.assertEqual(original.pontos_segmento_livre, page.rois[1].pontos_segmento_livre)
        self.assertFalse(np.allclose(pontos_segmento(original), pontos_segmento(page.rois[1])))
        self.assertTrue(page.cancel_pending_drawing())
        self.assertEqual(original.to_dict(), page.rois[1].to_dict())
        page.list.setCurrentRow(2)
        self.assertIsNone(canvas._rotation_handle)
        page.list.setCurrentRow(0)
        page.mode.setCurrentIndex(0)
        self.assertIsNone(canvas._rotation_handle)

    def test_polygon_resize_preserves_shape_and_delete_undo_vertex(self):
        import numpy as np
        from src.platform.freeform_segment_roi import criar_segmento_livre_por_pontos
        from src.ui.qt.engineering_pages import RoiPage
        from src.ui.qt.main_window import qimage_from_bgr
        polygon = criar_segmento_livre_por_pontos([(40,40),(60,40),(55,60),(40,60)], "LED_001")
        page = RoiPage()
        self.addCleanup(page.close)
        page.start(qimage_from_bgr(np.zeros((120,160,3), dtype=np.uint8)), (160,120), [polygon])
        page.mode.setCurrentIndex(2)
        page.list.setCurrentRow(0)
        page.canvas.resize_requested.emit(1)
        self.assertGreater(page.rois[0].largura, polygon.largura)
        self.assertEqual(polygon.angulo, page.rois[0].angulo)
        self.assertEqual(4, len(page.rois[0].pontos_segmento_livre))
        page.mode.setCurrentIndex(3)
        page._click(30, 30)
        page._click(50, 30)
        page._delete_shortcuts[1].activated.emit()
        self.assertEqual([(30,30)], page.points)
        self.assertEqual(1, len(page.rois))
        self.assertTrue(page.cancel_pending_vertices())
        self.assertEqual([], page.points)
        self.assertFalse(page.cancel_pending_vertices())

    def test_point_to_point_closes_near_first_vertex(self):
        import numpy as np
        from src.ui.qt.engineering_pages import RoiPage
        from src.ui.qt.main_window import qimage_from_bgr
        page = RoiPage()
        self.addCleanup(page.close)
        page.resize(1000, 700)
        page.show()
        self.app.processEvents()
        page.start(qimage_from_bgr(np.zeros((120, 160, 3), dtype=np.uint8)), (160,120), [])
        page.mode.setCurrentIndex(3)
        for point in [(30,30), (90,30), (90,90), (30,90)]:
            page._click(*point)
        self.assertEqual(4, len(page.points))
        page._click(30,30)
        self.assertEqual([], page.points)
        self.assertEqual(1, len(page.rois))
        self.assertEqual(4, len(page.rois[0].pontos_segmento_livre))

    def test_loupe_zoom_is_independent_of_roi_size(self):
        import numpy as np
        from src.ui.qt.engineering_pages import RoiPage
        from src.ui.qt.main_window import qimage_from_bgr
        page = RoiPage()
        self.addCleanup(page.close)
        frame = np.zeros((120, 160, 3), dtype=np.uint8)
        frame[60, 80] = (255, 255, 255)
        page.start(qimage_from_bgr(frame), (160,120), [])
        page.mode.setCurrentIndex(3)
        page._update_loupe(80,60)
        before = page.loupe.pixmap().toImage()
        page.radius.setValue(40)
        page._refresh_loupe()
        self.assertEqual(before, page.loupe.pixmap().toImage())
        page.loupe_zoom.setValue(8)
        self.assertNotEqual(before, page.loupe.pixmap().toImage())

    def test_segment_drag_matches_legacy_in_original_coordinates(self):
        import numpy as np
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtTest import QTest
        from src.platform.segment_display_roi_editor import criar_segmento_por_arrasto
        from src.ui.qt.engineering_pages import RoiPage
        from src.ui.qt.main_window import qimage_from_bgr
        page = RoiPage()
        self.addCleanup(page.close)
        page.resize(1200, 800)
        page.show()
        self.app.processEvents()
        page.start(qimage_from_bgr(np.zeros((240, 320, 3), dtype=np.uint8)), (320,240), [])
        self.app.processEvents()
        page.mode.setCurrentIndex(1)
        self.assertTrue(page.canvas.drag_enabled)
        self.assertFalse(page.canvas.resize_enabled)
        for start, end in [((60,60),(160,60)), ((220,40),(220,150)), ((60,110),(140,190))]:
            page._drag_start(*start)
            page._drag_move(*end)
            preview = page.canvas._segment_preview_item
            self.assertIsNotNone(preview)
            page._drag_move(*end)
            self.assertIs(preview, page.canvas._segment_preview_item)
            candidate = criar_segmento_por_arrasto(*start, *end, page.height.value(), page._next_id())
            page._drag_end()
            self.assertIsNone(page.canvas._segment_preview_item)
            self.assertEqual(candidate.to_dict(), page.rois[-1].to_dict())
        self.assertEqual(3, len(page.rois))
        # Test actual mouse dispatch after zoom; coordinates are mapped by Qt.
        page.canvas._zoom = 1.5
        page.canvas._fit()
        page.canvas.centerOn(QPointF(160,120))
        viewport = page.canvas.viewport()
        first = page.canvas.mapFromScene(QPointF(100,100))
        last = page.canvas.mapFromScene(QPointF(140,140))
        self.assertTrue(viewport.rect().contains(first))
        self.assertTrue(viewport.rect().contains(last))
        QTest.mousePress(viewport, Qt.MouseButton.LeftButton, pos=first)
        QTest.mouseMove(viewport, last)
        QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, pos=last)
        self.assertEqual(4, len(page.rois))
        self.assertAlmostEqual(45, page.rois[-1].angulo, delta=2)
        self.assertAlmostEqual(57, page.rois[-1].largura, delta=2)

    def test_segment_cancel_and_outside_frame_never_commit(self):
        import numpy as np
        from src.ui.qt.engineering_pages import RoiPage
        from src.ui.qt.main_window import qimage_from_bgr
        page = RoiPage()
        self.addCleanup(page.close)
        page.start(qimage_from_bgr(np.zeros((120,160,3), dtype=np.uint8)), (160,120), [])
        page.mode.setCurrentIndex(1)
        page._drag_start(30,30)
        page._drag_move(100,70)
        self.assertTrue(page.cancel_pending_drawing())
        page._drag_end()
        self.assertEqual([], page.rois)
        self.assertIsNone(page.canvas._segment_preview_item)
        page._drag_start(40,40)
        page._drag_move(200,100)
        page._drag_end()
        self.assertEqual([], page.rois)
        page._drag_start(30,30)
        page._drag_move(80,80)
        page.mode.setCurrentIndex(0)
        page._drag_end()
        self.assertEqual([], page.rois)
        self.assertIsNone(page.canvas._segment_preview_item)

    def test_camera_startup_preference_and_ambiguity(self):
        from src.ui.qt.camera_controller import preferred_camera_index
        self.assertEqual(0, preferred_camera_index({0: None}, "linux"))
        self.assertEqual(0, preferred_camera_index({0: None, 1: None}, "linux"))
        self.assertEqual(2, preferred_camera_index({2: None}, "linux"))
        self.assertIsNone(preferred_camera_index({1: None, 2: None}, "linux"))
        self.assertEqual(0, preferred_camera_index({0: None, 1: None}, "win32"))
        self.assertIsNone(preferred_camera_index({2: None}, "win32"))
        self.assertEqual(0, preferred_camera_index({0: None}, "win32"))
        self.assertIsNone(preferred_camera_index({1: None, 2: None}, "win32"))
