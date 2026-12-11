"""Splash Qt: desenho real e sequência de abertura sem câmera física."""
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from src.ui.qt.boot_splash import BootSplash, StartupSequence, splash_geometry


class SplashTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_compact_centered_geometry_and_red_render(self):
        for available in (QRect(0, 0, 1600, 900), QRect(-1280, 0, 1280, 720),
                          QRect(0, 0, 640, 480)):
            result = splash_geometry(available)
            self.assertTrue(available.contains(result))
            self.assertLessEqual(result.width(), available.width() * .65)
            self.assertLessEqual(result.height(), available.height() * .69)
            self.assertLessEqual(abs(result.center().x() - available.center().x()), 1)
            self.assertLessEqual(abs(result.center().y() - available.center().y()), 1)
        splash = BootSplash()
        self.addCleanup(splash.hide)
        splash.resize(800, 450)
        splash.set_progress(72, "CARREGANDO HISTÓRICO DO TURNO")
        splash.show()
        self.app.processEvents()
        self.assertTrue(splash.windowFlags() & Qt.WindowType.FramelessWindowHint)
        self.assertIn("ODIN - LED", splash.windowTitle())
        image = splash.grab().toImage()
        self.assertFalse(image.isNull())
        self.assertEqual(0, image.pixelColor(0, 0).alpha())
        pixels = (image.pixelColor(x, y) for x in range(20, 780, 4)
                  for y in range(20, 430, 4))
        self.assertTrue(any(p.alpha() > 200 and p.red() > 230
                            and p.green() < 115 and p.blue() < 110 for p in pixels))

    def test_startup_runs_real_stages_once_then_starts_camera(self):
        calls = []

        class FakeWindow(QWidget):
            def prepare_startup(self):
                calls.append("project")

            def _load_production_history(self):
                calls.append("history")

            def start_preferred_camera(self):
                calls.append("camera")

        def factory():
            self.assertTrue(startup.splash.isVisible())
            self.assertEqual(0, startup.splash.progress)
            calls.append("interface")
            return FakeWindow()

        startup = StartupSequence(self.app, factory)
        try:
            startup.start()
            startup.start()
            self.assertTrue(startup.splash.isVisible())
            self.assertEqual([], calls)
            for _ in range(100):
                QTest.qWait(10)
                if "camera" in calls:
                    break
            self.assertEqual(["interface", "project", "history", "camera"], calls)
            self.assertEqual(100, startup.splash.progress)
            self.assertFalse(startup.splash.isVisible())
            self.assertFalse(startup.timer.isActive())
            self.assertTrue(startup.window.isFullScreen())
        finally:
            startup._dispose()
            if startup.window is not None:
                startup.window.close()
            startup.deleteLater()

    def test_failure_stops_splash_without_constructing_camera(self):
        def fail():
            raise RuntimeError("startup test")
        startup = StartupSequence(self.app, fail)
        try:
            with patch("src.ui.qt.boot_splash.QMessageBox.critical") as message, \
                 patch.object(self.app, "exit") as exit_app:
                startup.start()
                for _ in range(100):
                    QTest.qWait(10)
                    if startup.finished:
                        break
                self.assertTrue(startup.finished)
                self.assertIsNone(startup.window)
                self.assertFalse(startup.splash.isVisible())
                self.assertFalse(startup.timer.isActive())
                self.assertIn("startup test", message.call_args.args[2])
                exit_app.assert_called_once_with(1)
        finally:
            startup._dispose()
            startup.deleteLater()
