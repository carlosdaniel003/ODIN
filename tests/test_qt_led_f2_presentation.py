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
