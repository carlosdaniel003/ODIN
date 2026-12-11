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

    def test_manual_selector_does_not_probe_other_indices_without_request(self):
        import queue
        import threading
        import numpy as np
        from unittest.mock import patch
        from src.platform import responsive_camera_selection as responsive

        for request_more in (False, True):
            with self.subTest(request_more=request_more):
                stop, released, more = threading.Event(), threading.Event(), threading.Event()
                events, previews, lock = queue.Queue(), {}, threading.RLock()
                opened, closed = [], []
                frame = np.zeros((80, 100, 3), dtype=np.uint8)
                class Capture:
                    def read(self):
                        return True, frame
                    def release(self):
                        closed.append(0)
                def open_preview(index):
                    opened.append(index)
                    if index == 0:
                        return Capture(), "DirectShow", frame
                    stop.set()
                    return None, None, None
                with patch.object(responsive, "abrir_camera_preview", side_effect=open_preview), \
                     patch.object(responsive, "CAMERA_SELECTOR_MAX_PREVIEWS", 2), \
                     patch.object(responsive, "CAMERA_SELECTOR_SCAN_MAX_INDEX", 1):
                    worker = threading.Thread(target=responsive.executar_busca_camera_em_background,
                                              args=(stop, events, previews, lock, released),
                                              kwargs={"continuar_busca": more}, daemon=True)
                    worker.start()
                    try:
                        self.wait(lambda: 0 in previews)
                        time.sleep(.12)
                        self.assertEqual([0], opened)
                        self.assertFalse(released.is_set())
                        if request_more:
                            more.set()
                            self.wait(lambda: released.is_set())
                            self.assertEqual([0, 1], opened)
                        else:
                            stop.set()
                            self.wait(lambda: released.is_set())
                            self.assertEqual([0], opened)
                    finally:
                        stop.set()
                        worker.join(3)
                    self.assertEqual([0], closed)

    def test_stop_signals_capture_before_shared_pool_is_available(self):
        from src.ui.qt.camera_controller import CameraController, _Task
        import threading

        busy = threading.Event()
        release = threading.Event()
        requested = threading.Event()
        stopped = threading.Event()
        class Service:
            def solicitar_parada(self):
                requested.set()
            def parar(self):
                stopped.set()

        pool = QThreadPool()
        pool.setMaxThreadCount(1)
        def aux():
            busy.set()
            release.wait(3)
        pool.start(_Task(aux))
        camera = CameraController(pool)
        camera.service = Service()
        camera.state = "live"
        try:
            self.assertTrue(busy.wait(1))
            camera.stop()
            self.assertTrue(requested.is_set())
            self.assertFalse(stopped.is_set())
            self.assertEqual("stopping", camera.state)
            camera._stop_started_at = time.monotonic() - 3
            camera._tick()
            self.assertIn("aguardando liberação", camera._last_status)
            camera.discover()
            self.assertEqual("stopping", camera.state)
            release.set()
            self.wait(lambda: camera.state == "idle")
            self.assertTrue(stopped.is_set())
        finally:
            release.set()
            pool.waitForDone(5000)
            camera.timer.stop()

    def test_cancelled_read_does_not_process_another_frame(self):
        from src.platform.threaded_camera_service import ThreadedDesktopCameraService
        import numpy as np
        from unittest.mock import patch

        service = ThreadedDesktopCameraService(indice_camera=0, largura=160, altura=120, fps=20)
        frame = np.zeros((120,160,3), dtype=np.uint8)
        class Capture:
            def read(self):
                service.solicitar_parada()
                return True, frame
            def release(self):
                pass
        service._capture = Capture()
        service._ativo = True
        with patch.object(service, "_normalizar_frame") as normalize:
            service._loop_captura()
            normalize.assert_not_called()
        self.assertIsNone(service._capture)
        self.assertTrue(service._stop_event.is_set())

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

    def test_live_control_batch_remains_pending_until_driver_finishes(self):
        from threading import RLock
        from src.platform.camera_live_control_service import CameraLiveControlServiceMixin

        class Base:
            def __init__(self):
                self._lock = RLock()
                self._capture = object()
                self._controles_pendentes = False
                self._configuracoes_camera = {}
            def _normalizar_configuracoes_camera(self, settings):
                return dict(settings)
            def obter_configuracoes_camera(self):
                with self._lock:
                    return dict(self._configuracoes_camera)

        class Service(CameraLiveControlServiceMixin, Base):
            def __init__(self):
                super().__init__()
                self.calls = []
                self.pending_during_driver = []
            def _aplicar_chave_ao_vivo(self, capture, key, settings):
                self.pending_during_driver.append(self.tem_configuracoes_camera_ao_vivo_pendentes())
                self.calls.append((key, settings[key]))
                if key == "brightness":
                    # Simula novo pedido enquanto o driver processa o anterior.
                    self.atualizar_configuracoes_camera_ao_vivo(
                        {"brightness": 20, "contrast": 30}, ["contrast"])

        service = Service()
        service.atualizar_configuracoes_camera_ao_vivo({"brightness": 20}, ["brightness"])
        service._aplicar_configuracoes_hardware()
        self.assertEqual([("brightness", 20)], service.calls)
        self.assertTrue(service.tem_configuracoes_camera_ao_vivo_pendentes())
        self.assertTrue(service._controles_pendentes)
        service._aplicar_configuracoes_hardware()
        self.assertEqual([("brightness", 20), ("contrast", 30)], service.calls)
        self.assertEqual([True, True], service.pending_during_driver)
        self.assertFalse(service.tem_configuracoes_camera_ao_vivo_pendentes())
        self.assertFalse(service._controles_pendentes)

    def test_reference_capture_uses_service_snapshot_not_cached_ui_frame(self):
        from src.ui.qt.main_window import MainWindow
        import numpy as np
        frame = np.full((2, 2, 3), 42, dtype=np.uint8)
        snap = SimpleNamespace(estado="conectada", frame=frame)
        service = SimpleNamespace(obter_snapshot=lambda _: snap)
        window = SimpleNamespace(camera=SimpleNamespace(state="live", service=service),
                                 _frame=np.zeros_like(frame), _frozen=True)
        captured = MainWindow._reference_camera_frame(window)
        self.assertEqual(42, int(captured[0, 0, 0]))
        frame[:] = 17
        self.assertEqual(42, int(captured[0, 0, 0]))
        snap.estado = "desconectada"
        self.assertIsNone(MainWindow._reference_camera_frame(window))

    def test_linux_preferred_v4l2_keeps_master_and_fallback(self):
        from unittest.mock import patch
        from src.platform.live_fixed_full_hd_camera_service import LiveFixedFullHdCameraService
        from src.platform.camera_selection import criar_classe_camera_indice_estrito
        service = object.__new__(criar_classe_camera_indice_estrito(LiveFixedFullHdCameraService))
        service._indice_camera_solicitado = 0
        service._indice_camera_ativo = None
        service._resolucao_mestra_travada = (640,480)
        service.fps = 20
        service._linux_prefer_v4l2 = True
        with patch("src.platform.linux_camera_compatibility.sys.platform","linux"), \
             patch("src.platform.linux_camera_compatibility.descobrir_dispositivos_video",
                   return_value=(("/dev/video0",0),("/dev/video1",1))), \
             patch("src.platform.linux_camera_compatibility.opencv_tem_gstreamer",return_value=True):
            candidates = service._candidatos_linux()
        self.assertEqual(["v4l2","v4l2","gstreamer","gstreamer"],[x.tipo for x in candidates])
        self.assertTrue(all((x.largura,x.altura,x.indice)==(640,480,0) for x in candidates))

    def test_linux_stop_releases_only_from_capture_owner(self):
        import threading
        import numpy as np
        from unittest.mock import patch
        from src.platform.threaded_camera_service import ThreadedDesktopCameraService
        service = ThreadedDesktopCameraService(indice_camera=0,largura=160,altura=120,fps=20)
        service._linux_owner_release = True
        entered, allow, stopped = threading.Event(),threading.Event(),threading.Event()
        owners = []
        class Capture:
            def read(self):
                entered.set()
                allow.wait(3)
                return True,np.zeros((120,160,3),dtype=np.uint8)
            def release(self):
                owners.append(threading.current_thread().name)
        service._capture = Capture()
        service._ativo = True
        service._capture_thread = threading.Thread(target=service._loop_captura,name="capture-owner")
        service.ESPERA_THREAD_PARAR_S = .01
        def stop():
            service.parar()
            stopped.set()
        stopper = threading.Thread(target=stop)
        with patch("src.platform.threaded_camera_service.sys.platform","linux"):
            service._capture_thread.start()
            try:
                self.assertTrue(entered.wait(1))
                stopper.start()
                self.assertTrue(service._stop_event.wait(1))
                self.assertFalse(stopped.wait(.05))
                self.assertEqual([],owners)
                self.assertIn("Leitura",service.obter_etapa_driver())
            finally:
                allow.set()
                stopper.join(3)
        self.assertTrue(stopped.is_set())
        self.assertEqual(["capture-owner"],owners)
        self.assertIsNone(service._capture)

    def test_linux_capture_worker_retries_exception_without_second_owner(self):
        from unittest.mock import patch
        from src.platform.threaded_camera_service import ThreadedDesktopCameraService
        service = ThreadedDesktopCameraService(indice_camera=0, largura=160, altura=120, fps=20)
        service._linux_owner_release = True
        service._ativo = True
        with patch("src.platform.threaded_camera_service.sys.platform", "linux"), \
             patch.object(service, "_loop_captura", side_effect=[RuntimeError("driver"), None]) as loop, \
             patch.object(service._stop_event, "wait", return_value=False), \
             self.assertLogs("src.platform.threaded_camera_service", level="ERROR"):
            service._run_capture_worker()
        self.assertEqual(2, loop.call_count)
        self.assertEqual(service.ESTADO_DESCONECTADA, service.obter_snapshot().estado)
        self.assertIsNone(service.obter_snapshot().frame)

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
