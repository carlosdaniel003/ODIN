import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, PropertyMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Instale requirements-qt.txt")
class F2ValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import numpy as np
        from src.core.feature_extractor import extrair_features_selecao
        from src.infra.config_repository import ConfigRepository
        from src.models.led_selection import LedSelection
        from src.ui.qt.engineering import EngineeringSession

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = ConfigRepository(self.root / "config.json")
        self.session = EngineeringSession(self.repo)
        self.roi = LedSelection("LED_001", 40, 40, 12)
        self.session.apply_rois([self.roi], (80, 80))
        self.session.save_project("TESTE", new=True)
        self.off = np.full((80, 80, 3), 15, dtype=np.uint8)
        self.on = self.off.copy()
        self.on[30:51, 30:51] = (80, 180, 250)
        self.inputs = ([self.roi], (80, 80),
                       extrair_features_selecao(self.on, self.roi),
                       extrair_features_selecao(self.off, self.roi), False)

    def validation(self, automatic=False, tracking=False):
        from src.ui.qt.f2_validation import ValidationSession
        return ValidationSession(self.repo, "TESTE", self.inputs, automatic, tracking,
                                 self.root / "validation")

    def test_real_dispatch_matches_engine_and_logs_only_validation(self):
        from src.core.operation_engine import OperationEngine
        engine = OperationEngine()
        engine.prepare(self.inputs[2], self.inputs[3], self.inputs[0], *self.inputs[1])
        expected = engine.analyze(self.on)
        session = self.validation()
        events, active = session.step(self.on, 1, True)
        self.assertTrue(active)
        self.assertEqual(1, session.host.operacao_total)
        result = [kwargs for name, args, kwargs in events if name == "show_result"]
        self.assertEqual(1, len(result))
        self.assertEqual(expected.ok, result[0]["is_ok"])
        self.assertEqual(expected.failed_led_ids, result[0]["failed_led_ids"])
        self.assertEqual(1, len([1 for name, *_ in events if name == "set_rendered_result_frame"]))
        log = session.host.production_log_repository
        self.assertEqual(1, len(log.obter_ultimas_inspecoes()))
        histories = [args[0] for name, args, _ in events if name == "set_history"]
        self.assertEqual(log.obter_ultimas_inspecoes(), histories[-1])
        debug = [(args, kw) for name, args, kw in events if name == "set_inspection_debug"]
        self.assertEqual(1, len(debug))
        self.assertEqual(expected.ok, debug[0][0][0].ok)
        self.assertEqual(1, debug[0][1]["total"])
        self.assertTrue((self.root / "validation" / "log_producao.txt").is_file())
        session.step(self.on, 1, True)
        session.step(self.on, 2, True)
        self.assertEqual(1, session.host.operacao_total)
        self.assertEqual(1, len(log.obter_ultimas_inspecoes()))
        _, active = session.step(self.on[:40], 3, True)
        self.assertFalse(active)
        self.assertEqual(1, session.host.operacao_total)

    def test_automatic_same_board_locked_and_new_board_rearms(self):
        from types import SimpleNamespace
        from src.platform.f2_board_presence_references import F2BoardPresenceReferenceController
        from src.core.operation_engine import OperationEngine, OperationResult

        session = self.validation(automatic=True)
        # Apenas a evidência óptica é simulada; ciclo e log são reais.
        fake = OperationResult(True, (), (SimpleNamespace(id="LED_001", status="ACESO"),), .01)
        with patch.object(F2BoardPresenceReferenceController, "ready", new_callable=PropertyMock, return_value=True), \
             patch.object(F2BoardPresenceReferenceController, "classify", return_value=("present", {"present": .01, "empty": .2})) as presence, \
             patch.object(OperationEngine, "analyze", return_value=fake):
            session.step(self.on, 1, False)
            host = session.host
            def step(fid):
                host._f2_auto_last_analysis_s = 0
                if host._operacao_resultado_after_id is not None:
                    host._operacao_resultado_after_id = 0
                return session.step(self.on, fid, False)
            for i in range(2, 10):
                step(i)
            self.assertEqual(1, host.operacao_total)
            events, _ = step(100)
            self.assertIn(("set_cycle_hold", (True,), {}), events)
            presence.return_value = ("empty", {"present": .2, "empty": .01})
            for i in range(10, 15):
                events, _ = step(i)
            self.assertIn(("set_cycle_hold", (False,), {}), events)
            presence.return_value = ("present", {"present": .01, "empty": .2})
            for i in range(15, 23):
                step(i)
            self.assertEqual(2, host.operacao_total)
            self.assertEqual(2, len(host.production_log_repository.obter_ultimas_inspecoes()))

    def test_capture_gap_keeps_session_and_inspected_board_latch(self):
        from types import SimpleNamespace
        from src.platform.f2_board_presence_references import F2BoardPresenceReferenceController
        from src.core.operation_engine import OperationEngine, OperationResult

        session = self.validation(automatic=True)
        fake = OperationResult(True, (), (SimpleNamespace(id="LED_001", status="ACESO"),), .01)
        with patch.object(F2BoardPresenceReferenceController, "ready", new_callable=PropertyMock, return_value=True), \
             patch.object(F2BoardPresenceReferenceController, "classify", return_value=("present", {"present": .01, "empty": .2})) as presence, \
             patch.object(OperationEngine, "analyze", return_value=fake):
            session.step(self.on, 1, False)
            host = session.host
            def step(fid, recovering=False):
                host._f2_auto_last_analysis_s = 0
                if host._operacao_resultado_after_id is not None:
                    host._operacao_resultado_after_id = 0
                return session.step(self.on, fid, False, recovering=recovering)
            for i in range(2, 10):
                step(i)
            self.assertEqual(1, host.operacao_total)
            host._f2_auto_quick_empty_seen = True
            host._f2_auto_reference_empty_frames = 1
            with patch.object(host, "_f2_tracking_reset_runtime", wraps=host._f2_tracking_reset_runtime) as reset:
                _, active = step(10, recovering=True)
                self.assertTrue(active)
                reset.assert_called_once()
            self.assertIs(session.host, host)
            self.assertTrue(host._f2_auto_cycle.waiting_removal)
            self.assertFalse(host._f2_auto_quick_empty_seen)
            for i in range(11, 20):
                step(i)
            self.assertEqual(1, host.operacao_total)
            presence.return_value = ("empty", {"present": .2, "empty": .01})
            for i in range(20, 25):
                step(i)
            presence.return_value = ("present", {"present": .01, "empty": .2})
            for i in range(25, 34):
                step(i)
            self.assertEqual(2, host.operacao_total)
            self.assertEqual(2, len(host.production_log_repository.obter_ultimas_inspecoes()))

    def test_qt_camera_gap_does_not_finish_f2_and_submits_fresh_frame(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from src.ui.qt.main_window import MainWindow
        session = self.validation()
        window = SimpleNamespace(
            _f2_session=session, _f2_stop_requested=False, _f2_recovery_pending=False,
            _f2_manual_pending=True, _f2_last_frame_id=1, _f2_last_capture_at=0,
            _job=None, _pool=Mock(), f2_page=Mock(), log=Mock(),
            stop_f2_validation=Mock(), _f2_frame_completed=Mock(), _f2_frame_failed=Mock(),
        )
        window._pool.activeThreadCount.return_value = 0
        window._f2_capture_interrupted = lambda message: MainWindow._f2_capture_interrupted(window, message)
        MainWindow._submit_f2_frame(window, SimpleNamespace(estado="conectada", frame=None))
        self.assertTrue(window._f2_recovery_pending)
        for state in ("estabilizando", "desconectada", "conectando"):
            MainWindow._submit_f2_frame(window, SimpleNamespace(estado=state, frame=None))
        MainWindow._submit_f2_frame(window, SimpleNamespace(estado="conectada", frame=self.on[:40], frame_id=2))
        self.assertIs(window._f2_session, session)
        self.assertTrue(window._f2_recovery_pending)
        window.stop_f2_validation.assert_not_called()
        window._pool.start.assert_not_called()
        window.f2_page.show_camera_interruption.assert_called_once()
        MainWindow._submit_f2_frame(window, SimpleNamespace(estado="conectada", frame=self.on, frame_id=3))
        job = window._pool.start.call_args.args[0]
        self.assertIs(job.session, session)
        self.assertTrue(job.recovering)
        self.assertFalse(job.manual)
        self.assertFalse(window._f2_recovery_pending)
        self.assertEqual(3, job.frame_id)

    def test_ng_saving_uses_explicit_validation_repository(self):
        from src.infra.result_repository import ResultRepository
        from src.ui.qt.f2_validation import ValidationSession
        from src.core.operation_engine import OperationEngine
        engine = OperationEngine()
        engine.prepare(self.inputs[2], self.inputs[3], self.inputs[0], *self.inputs[1])
        self.assertFalse(engine.analyze(self.off).ok)
        photos = ResultRepository(self.root / "validation" / "ng")
        try:
            session = ValidationSession(self.repo, "TESTE", self.inputs, False, False,
                                        self.root / "validation", result_repository=photos)
            session.step(self.off, 1, True)
            photos._fila_fotos_ng.join()
            self.assertEqual(1, len(list((self.root / "validation" / "ng").glob("*.jpg"))))
            session.step(self.off, 1, True)
            photos._fila_fotos_ng.join()
            self.assertEqual(1, len(list((self.root / "validation" / "ng").glob("*.jpg"))))
        finally:
            photos._fila_fotos_ng.join()
            self.assertTrue(photos.close_when_idle())

    def test_tracking_requires_calibration(self):
        session = self.validation(tracking=True)
        with self.assertRaisesRegex(ValueError, "Rastreamento"):
            session.step(self.on, 1, True)
        self.assertIsNone(session.host)

    def test_automatic_requires_presence(self):
        session = self.validation(automatic=True)
        with self.assertRaisesRegex(ValueError, "referências físicas"):
            session.step(self.on, 1, True)
        self.assertIsNone(session.host)


if __name__ == "__main__":
    unittest.main()
