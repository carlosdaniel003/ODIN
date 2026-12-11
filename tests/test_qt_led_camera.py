import os
import time
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QThreadPool
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Instale requirements-qt.txt")
class QtLedCameraTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def wait(self, predicate):
        deadline = time.monotonic() + 4
        while not predicate() and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(.01)
        self.assertTrue(predicate())

    def test_handoff_waits_for_release_and_stop_is_exclusive(self):
        from src.ui.qt.camera_controller import CameraController
        import threading

        release = threading.Event()
        calls = []

        def search(stop, events, previews, lock, released):
            events.put(("encontrada", 1, "DirectShow", (640, 480)))
            stop.wait(3)
            release.wait(3)
            released.set()
            calls.append("released")

        class Service:
            def iniciar(self):
                calls.append("started")

            def obter_snapshot(self, frame_id):
                return SimpleNamespace(frame=None, frame_id=0, mensagem="ok")

            def parar(self):
                calls.append("stopped")

        pool = QThreadPool()
        pool.setMaxThreadCount(1)
        camera = CameraController(pool, search=search, factory=lambda *a: Service(), settle=lambda _: 0)
        try:
            camera.discover()
            self.wait(lambda: 1 in camera.candidates)
            camera.choose(1)
            camera._tick()
            self.assertEqual("handoff", camera.state)
            self.assertNotIn("started", calls)
            release.set()
            self.wait(lambda: camera.state == "live")
            self.assertEqual(["released", "started"], calls)
            camera.stop()
            camera.discover()
            self.wait(lambda: camera.state == "idle")
            self.assertEqual(["released", "started", "stopped"], calls)
            self.assertFalse(camera.timer.isActive())
        finally:
            release.set()
            camera.stop()
            pool.waitForDone(5000)
            camera.timer.stop()

    def test_live_controls_use_existing_service_and_preserve_transport(self):
        from src.ui.qt.camera_controller import CameraController
        from src.infra.config_repository import ConfigRepository
        from src.platform.camera_advanced_config import instalar_normalizacao_config_repository
        instalar_normalizacao_config_repository()
        class Service:
            def __init__(self):
                self.settings = ConfigRepository.normalizar_configuracoes_camera(
                    {"width": 640, "height": 480, "rotation": 180, "fps": 20})
                self.calls = []
            def obter_snapshot(self):
                return SimpleNamespace(estado="conectada")
            def obter_configuracoes_camera(self):
                return dict(self.settings)
            def obter_status_controles_camera(self):
                return {}
            def obter_valores_controles_camera_ao_vivo(self):
                return {}
            def tem_configuracoes_camera_ao_vivo_pendentes(self):
                return False
            def atualizar_configuracoes_camera_ao_vivo(self, settings, keys):
                self.calls.append(keys)
                self.settings = settings
        camera = CameraController(QThreadPool())
        camera.state = "live"
        camera.service = Service()
        before = dict(camera.service.settings)
        self.assertTrue(camera.apply_live_controls({"brightness_enabled": True, "brightness": 30}))
        self.assertEqual({"brightness", "brightness_enabled"}, set(camera.service.calls[0]))
        for key in ("width", "height", "rotation", "fps", "format"):
            self.assertEqual(before[key], camera.service.settings[key])
        self.assertFalse(camera.apply_live_controls({"brightness_enabled": True, "brightness": 30}))
        with self.assertRaises(ValueError):
            camera.apply_live_controls({"rotation": 90})
        self.assertEqual(1, len(camera.service.calls))

    def test_cancel_does_not_start_service(self):
        from src.ui.qt.camera_controller import CameraController

        def search(stop, events, previews, lock, released):
            stop.wait(2)
            released.set()

        pool = QThreadPool()
        pool.setMaxThreadCount(1)
        camera = CameraController(pool, search=search, factory=lambda *a: self.fail("camera opened"))
        camera.discover()
        camera.stop()
        self.wait(lambda: camera.state == "idle")
        self.assertIsNone(camera.service)
        pool.waitForDone(3000)


if __name__ == "__main__":
    unittest.main()
