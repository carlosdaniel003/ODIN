import os
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QThreadPool
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Instale requirements-qt.txt")
class MasterResolutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_lock_before_open_and_no_change_while_live(self):
        from src.ui.qt.camera_controller import CameraController
        events = []
        class Service:
            def definir_resolucao_travada(self, width, height):
                events.append(("lock", width, height))
            def iniciar(self):
                events.append(("start",))
            def parar(self):
                events.append(("stop",))
            def obter_snapshot(self, last_id):
                return SimpleNamespace(frame=None, frame_id=0, mensagem="ok")
        pool = QThreadPool()
        controller = CameraController(pool, factory=lambda *a: Service())
        controller.set_master_resolution((640, 480))
        controller._pending = (0, "DirectShow", (320, 240))
        controller._start_live()
        try:
            self.assertEqual([("lock", 640, 480), ("start",)], events)
            with self.assertRaises(RuntimeError):
                controller.set_master_resolution((800, 600))
        finally:
            controller.stop()
            pool.waitForDone(3000)
            controller._tick()
            controller.timer.stop()
        self.assertEqual("idle", controller.state)
        self.assertEqual(("stop",), events[-1])


if __name__ == "__main__":
    unittest.main()
