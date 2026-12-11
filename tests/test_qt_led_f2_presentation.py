import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Instale requirements-qt.txt")
class F2PresentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_read_only_log_does_not_prune_or_write(self):
        from src.infra.production_log_repository import ProductionLogRepository
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "log_producao.txt"
            text = ("Configuração de LED: TESTE\nData: 10/12/2026\nHora: 10:00:00\n"
                    "Status: NG\nLEDs apagados: LED_001\nAlteração: teste\n")
            for i in range(12):
                path.with_name(f"log_producao_{i:02}.txt").write_text(text, encoding="utf-8")
            path.write_text(text, encoding="utf-8")
            original = {file.name: file.read_bytes() for file in path.parent.iterdir()}
            repo = ProductionLogRepository(path, read_only=True)
            records = repo.obter_ultimas_inspecoes()
            self.assertEqual(10, len(records))
            self.assertEqual("NG", records[-1]["status"])
            with self.assertRaises(PermissionError):
                repo.registrar_inspecao("TESTE", "OK", 1, 1, 0)
            self.assertEqual(original, {file.name: file.read_bytes() for file in path.parent.iterdir()})

    def test_preview_only_has_no_inferred_result(self):
        import numpy as np
        from src.ui.qt.main_window import ImageCard, qimage_from_bgr
        from src.ui.qt.f2_operation_page import F2OperationPage
        page = F2OperationPage(ImageCard, qimage_from_bgr)
        try:
            frame = np.zeros((80, 120, 3), dtype=np.uint8)
            page.start("TESTE", (120, 80), 1)
            page.update_live_snapshot(SimpleNamespace(estado="conectada", mensagem="ok",
                frame=frame, resolucao=(120, 80), fps_real=20))
            self.assertFalse(page.live._source.isNull())
            self.assertTrue(page.result_image._source.isNull())
            self.assertFalse(hasattr(page, "inspect_button"))
            self.assertFalse(hasattr(page, "history"))
            self.assertEqual(["0", "0", "0"], [metric.text() for metric in page.metrics])
            page.update_live_snapshot(SimpleNamespace(estado="desconectada", mensagem="sem câmera"))
            self.assertTrue(page.live._source.isNull())
            self.assertEqual("NO AGUARDO", page.verdict.text())
        finally:
            page.close()

    def test_physical_hold_survives_legacy_timer_and_clears_on_removal(self):
        import numpy as np
        from src.ui.qt.main_window import ImageCard, qimage_from_bgr
        from src.ui.qt.f2_operation_page import F2OperationPage
        page = F2OperationPage(ImageCard, qimage_from_bgr)
        self.addCleanup(page.close)
        frame = np.zeros((80,120,3), dtype=np.uint8)
        page.start("TESTE", (120,80), 1, automatic=True)
        page.set_board_presence_status("board_on")
        self.assertEqual("PLACA LIGADA NO SUPORTE", page.board_status.text())
        page.set_rendered_result_frame(frame)
        page.show_result(False,.015,["LED_001"],1,0,1)
        page.set_cycle_hold(True)
        page.show_waiting(1,1,0,1)
        page.set_preview_paused(False)
        self.assertEqual("REPROVADO",page.verdict.text())
        self.assertFalse(page.update_preview(np.full_like(frame,255)))
        self.assertFalse(page.result_image.isHidden())
        page.set_board_presence_status("empty_support")
        page.set_cycle_hold(False)
        self.assertEqual("NO AGUARDO",page.verdict.text())
        self.assertTrue(page.result_image.isHidden())
        self.assertTrue(page.update_preview(frame))
        self.assertEqual(["1","0","1"],[x.text() for x in page.metrics])

    def test_entire_left_panel_changes_color_and_preserves_ng_evidence(self):
        import numpy as np
        from src.ui.qt.main_window import ImageCard, qimage_from_bgr
        from src.ui.qt.f2_operation_page import F2OperationPage
        page = F2OperationPage(ImageCard, qimage_from_bgr)
        self.addCleanup(page.close)
        page.resize(1280, 720)
        page.show()
        self.app.processEvents()
        page.start("TESTE", (120,80), 1, automatic=True)

        def assert_surface(expected):
            self.app.processEvents()
            panel = page.result_panel
            # Sample the real painted background in the outer margins,
            # including near the bottom, outside the former verdict strip.
            image = panel.grab().toImage()
            ratio = image.devicePixelRatio()
            for x, y in ((10, 20), (10, panel.height()//2),
                         (panel.width()-10, panel.height()-24)):
                self.assertEqual(expected.lower(), image.pixelColor(
                    int(x*ratio), int(y*ratio)).name())
            self.assertNotIn(expected, page.live.styleSheet())
            self.assertIn("background: transparent", page.verdict.styleSheet())

        assert_surface("#505862")
        self.assertGreater(page.verdict.height(), page.result_panel.height() // 2)
        frame = np.zeros((80,120,3), dtype=np.uint8)
        page.set_rendered_result_frame(frame)
        page.show_result(True, .012, (), 1, 1, 0)
        page.set_cycle_hold(True)
        assert_surface("#15803d")
        self.assertTrue(page.result_image.isHidden())
        self.assertEqual("APROVADO", page.verdict.text())
        page.show_waiting(1,1,1,0)
        assert_surface("#15803d")
        page.set_cycle_hold(False)
        assert_surface("#14532d")
        self.assertEqual("NO AGUARDO", page.verdict.text())
        self.assertEqual("RESULTADO ANTERIOR: APROVADO", page.previous_result.text())
        self.assertFalse(page.previous_result.isHidden())
        page.show_processing(1, 1, 0)
        assert_surface("#14532d")

        page.set_rendered_result_frame(frame)
        page.show_result(False, .019, ("LED_001",), 2, 1, 1)
        page.set_cycle_hold(True)
        assert_surface("#b91c1c")
        self.assertTrue(page.previous_result.isHidden())
        self.assertFalse(page.result_image.isHidden())
        self.assertFalse(page.result_image._source.isNull())
        self.assertEqual(["2","1","1"],[label.text() for label in page.metrics])
        page.set_board_presence_status("analyzed_ng")
        page.show_waiting(1,2,1,1)
        assert_surface("#b91c1c")
        page.set_cycle_hold(False)
        assert_surface("#7f1d1d")
        self.assertEqual("RESULTADO ANTERIOR: REPROVADO", page.previous_result.text())
        self.assertTrue(page.result_image.isHidden())
        self.assertEqual(["2","1","1"],[label.text() for label in page.metrics])
        page.show_camera_interruption("Reconectando")
        assert_surface("#7f1d1d")
        self.assertEqual("INSPEÇÃO TEMPORARIAMENTE INDISPONÍVEL", page.board_status.text())
        page.resume_camera()
        assert_surface("#7f1d1d")
        page.start("OUTRO", (120, 80), 1, automatic=True)
        assert_surface("#505862")
        self.assertTrue(page.previous_result.isHidden())

    def test_manual_waiting_retains_only_previous_verdict(self):
        from src.ui.qt.main_window import ImageCard, qimage_from_bgr
        from src.ui.qt.f2_operation_page import F2OperationPage
        page = F2OperationPage(ImageCard, qimage_from_bgr)
        self.addCleanup(page.close)
        page.start("TESTE", (120, 80), 1)
        self.assertEqual("NA", page._panel_verdict)
        page.show_result(False, .01, ("LED_001",), 1, 0, 1)
        page.show_waiting(1, 1, 0, 1)
        self.assertEqual("PREVIOUS_NG", page._panel_verdict)
        self.assertEqual("NO AGUARDO", page.verdict.text())
        self.assertIsNone(page._last_result_ok)
        self.assertTrue(page.result_image.isHidden())
        page.show_processing(1, 0, 1)
        self.assertEqual("PREVIOUS_NG", page._panel_verdict)
        page.show_result(True, .01, (), 2, 1, 1)
        self.assertEqual("OK", page._panel_verdict)
        self.assertTrue(page.previous_result.isHidden())
        page.show_waiting(1, 2, 1, 1)
        self.assertEqual("PREVIOUS_OK", page._panel_verdict)
        self.assertEqual("RESULTADO ANTERIOR: APROVADO", page.previous_result.text())

    def test_canonical_dispatch_publishes_same_result_to_qt(self):
        import numpy as np
        from src.models.led_selection import LedSelection
        from src.platform.desktop_profile import DesktopODINApp
        from src.ui.qt.main_window import ImageCard, qimage_from_bgr
        from src.ui.qt.f2_operation_page import F2OperationPage
        page = F2OperationPage(ImageCard, qimage_from_bgr)
        frame = np.zeros((80, 120, 3), dtype=np.uint8)
        seen = []
        result = SimpleNamespace(ok=False, failed_led_ids=("LED_001",), elapsed_seconds=.012)
        def analyze(image):
            seen.append(image.copy())
            return result
        host = SimpleNamespace(
            operacao_ativa=True, operacao_processando=False, _operacao_resultado_after_id=None,
            camera_desconectada=False, camera_frame_atual=frame,
            operacao_engine=SimpleNamespace(ready=True, analyze=analyze),
            operacao_window=page, operacao_total=0, operacao_ok=0, operacao_ng=0,
            operacao_leds_preview=[LedSelection("LED_001", 40, 40, 8)],
            operacao_board_shape_preview=[],
            root=SimpleNamespace(update_idletasks=lambda: None),
            _cancelar_preview_operacao=lambda: None,
            _agendar_preview_operacao=lambda *a: None,
            _agendar_retorno_aguardando=lambda: None,
        )
        try:
            page.start("TESTE", (120, 80), 1)
            with patch("src.platform.desktop_profile.registrar_diagnostico_optico_inspecao_f2"):
                DesktopODINApp.disparar_inspecao_operacao(host)
            self.assertEqual(1, len(seen))
            np.testing.assert_array_equal(frame, seen[0])
            self.assertEqual("REPROVADO", page.verdict.text())
            self.assertEqual(["1", "0", "1"], [metric.text() for metric in page.metrics])
            self.assertEqual(1, page._result_snapshot_serial)
            self.assertFalse(page.result_image._source.isNull())
            self.assertFalse(hasattr(page, "inspect_button"))
            page.update_preview(np.full_like(frame, 255))
            self.assertFalse(page.result_image._source.isNull())
            self.assertEqual("REPROVADO", page.verdict.text())
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()
