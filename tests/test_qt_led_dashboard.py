import os
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Instale requirements-qt.txt")
class DashboardParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_window(self):
        from src.ui.qt.main_window import MainWindow
        window = MainWindow()
        def cleanup():
            window.camera.state = "idle"
            window._pool.waitForDone(5000)
            self.app.processEvents()
            window.close()
        self.addCleanup(cleanup)
        return window

    def wait_aux(self, window):
        deadline = time.monotonic() + 5
        while window._aux_job is not None and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(.005)
        self.assertIsNone(window._aux_job)

    def test_visual_rotation_and_guides_preserve_raw_pixels(self):
        import numpy as np
        from src.models.led_selection import LedSelection
        window = self.make_window()
        frame = np.zeros((80, 120, 3), dtype=np.uint8)
        frame[10:20, 20:30] = (100, 150, 250)
        before = frame.copy()
        window._frame = frame
        window.engineering.apply_rois([LedSelection("LED_001", 40, 40, 8)], (120, 80))
        window._selection_visible = True
        window._reset_verdict()
        self.assertEqual(1, len(window.main_image.guides))
        for angle in (90, 180, 270, 0):
            window.rotate_visual()
            self.assertEqual(angle, window.main_image.rotation)
            self.assertTrue(all(card.rotation == angle for card in window._dashboard_cards().values()))
            self.assertEqual((120, 80), (window.main_image._source.width(), window.main_image._source.height()))
        np.testing.assert_array_equal(before, window._frame)
        self.assertEqual(40, window.engineering.draft.rois[0].centro_x)

    def test_live_views_and_clear_selection_keep_camera_and_frame(self):
        import numpy as np
        from src.models.led_selection import LedSelection
        window = self.make_window()
        frame = np.full((80, 120, 3), 150, dtype=np.uint8)
        window.camera.state = "live"
        window.engineering.apply_rois([LedSelection("LED_001", 40, 40, 8)], (120, 80))
        window._selection_visible = True
        snap = SimpleNamespace(estado="conectada", mensagem="ok", frame=frame,
                               resolucao=(120, 80), fps_real=20, formato_real="MJPG")
        window._camera_snapshot(snap)
        self.wait_aux(window)
        self.assertFalse(window.channel._source.isNull())
        self.assertFalse(window.heatmap._source.isNull())
        self.assertFalse(window.mask._source.isNull())
        self.assertFalse(window.roi._source.isNull())
        self.assertEqual(1, len(window.main_image.guides))
        window.clear_selection()
        self.wait_aux(window)
        self.assertEqual("live", window.camera.state)
        self.assertIs(frame, window._frame)
        self.assertEqual((), window.main_image.guides)
        self.assertFalse(window.buttons[6].isEnabled())

    def test_enter_and_automatic_resume_use_existing_camera_tick(self):
        import numpy as np
        window = self.make_window()
        window.camera.state = "live"
        with patch.object(window, "analyze") as analyze:
            window._enter_dashboard()
            analyze.assert_called_once()
            window._frozen = True
            window._enter_dashboard()
            analyze.assert_called_once()
        window._resume_deadline = time.monotonic() - 1
        frame = np.zeros((80, 120, 3), dtype=np.uint8)
        snap = SimpleNamespace(estado="conectada", mensagem="ok", frame=frame,
                               resolucao=(120, 80), fps_real=20, formato_real="MJPG")
        window._camera_snapshot(snap)
        self.assertFalse(window._frozen)
        self.assertIsNone(window._resume_deadline)
        self.assertIs(frame, window._frame)
        self.wait_aux(window)

    def test_red_brand_palette_preserves_operator_result_colors(self):
        from PySide6.QtGui import QIcon
        from src.ui.qt.odin_theme import STYLES, odin_icon, f2_result_panel_style
        self.assertIn("background: #0C0607; color: #FFF4F2", STYLES)
        self.assertIn("border: 2px solid #FF5A48", STYLES)
        self.assertNotIn("#43c7ef", STYLES.lower())
        icon = odin_icon("mark", 24).pixmap(24, 24, QIcon.Mode.Normal).toImage()
        pixels = [icon.pixelColor(x, y) for x in range(icon.width())
                  for y in range(icon.height())]
        self.assertTrue(any(p.alpha() > 200 and p.red() > 220
                            and p.green() < 110 and p.blue() < 100 for p in pixels))
        for state, color in (("NA", "#505862"), ("OK", "#15803D"), ("NG", "#B91C1C")):
            self.assertIn(f"background-color: {color}", f2_result_panel_style(state))

    def test_dashboard_two_independent_logs_receive_completed_inspection(self):
        from types import SimpleNamespace
        window = self.make_window()
        records = [{"data": "11/12/2026", "hora": "10:00:00", "configuracao": "TESTE",
                    "status": "NG", "leds_apagados": ("LED_001",), "alteracao": "TOTAL 1 | OK 0 | NG 1"}]
        result = SimpleNamespace(ok=False, elapsed_seconds=.012,
                                 results=(SimpleNamespace(id="LED_001", status="APAGADO", confianca=.98),))
        window._f2_frame_completed(([("set_history", (records,), {}),
                                     ("set_inspection_debug", (result,),
                                      {"project": "TESTE", "status": "NG", "total": 1,
                                       "ok_count": 0, "ng_count": 1, "frame_id": 17})], True))
        self.assertIn("LED_001: APAGADO", window.log.toPlainText())
        self.assertIn("12.0 ms", window.log.toPlainText())
        self.assertIn("TOTAL 1 | OK 0 | NG 1", window.production_log.toPlainText())
        self.assertNotIn("confiança", window.production_log.toPlainText())
        self.assertIsNot(window.log, window.production_log)

    def test_shift_clock_resets_only_visible_totals_and_preserves_hold(self):
        from datetime import datetime
        window = self.make_window()
        before = datetime(2026,12,11,16,32,59)
        after = datetime(2026,12,11,16,33,0)
        window._shift_counter.record("NG", before, before)
        window._update_clock(before)
        page = window.f2_page
        page.start("TESTE", (640,480), 1, automatic=True)
        page.show_result(False, .012, ("LED_001",), 18, 17, 1)
        page.set_cycle_hold(True)
        self.assertEqual(["1","0","1"], [label.text() for label in page.metrics])
        window._update_clock(after)
        self.assertEqual(["0","0","0"], [label.text() for label in page.metrics])
        self.assertEqual("REPROVADO", page.verdict.text())
        self.assertTrue(page._cycle_hold)
        self.assertEqual("2º TURNO", page.shift_label.text())
        self.assertEqual("11/12/2026  16:33:00", window.clock_label.text())
        self.assertEqual(window.clock_label.text(), page.clock_label.text())
        page.show_waiting(1,18,17,1)
        self.assertEqual(["0","0","0"], [label.text() for label in page.metrics])
        window._shift_counter.record("OK", after, after)
        window._update_clock(after)
        self.assertEqual(["1","1","0"], [label.text() for label in page.metrics])

    def test_startup_enters_f2_once_after_real_frame_and_allows_return(self):
        import numpy as np
        from src.ui.qt.engineering import ProjectDraft
        window = self.make_window()
        window.engineering.draft = ProjectDraft("TESTE", (120,80), [], {})
        with patch.object(window.engineering, "enable_startup_automation") as enable, \
             patch.object(window, "restore_active_project", return_value=True):
            window.prepare_startup()
            enable.assert_called_once()
        self.assertTrue(window._startup_f2_pending)
        window.camera.state = "live"
        snap = SimpleNamespace(estado="estabilizando", mensagem="aguardando", frame=None,
                               resolucao=(120,80), fps_real=None, formato_real=None)
        with patch.object(window, "start_f2_validation") as start, \
             patch.object(window, "_request_technical_views"), \
             patch("src.ui.qt.main_window.carregar_analise_automatica_f2", return_value=True):
            window._camera_snapshot(snap)
            start.assert_not_called()
            self.assertIs(window.dashboard, window.pages.currentWidget())
            snap.estado = "conectada"
            snap.frame = np.zeros((80,120,3), dtype=np.uint8)
            window._camera_snapshot(snap)
            start.assert_called_once()
            self.assertIs(window.f2_page, window.pages.currentWidget())
            self.assertFalse(window._startup_f2_pending)
            window.close_f2()
            window._camera_snapshot(snap)
            start.assert_called_once()
            self.assertIs(window.dashboard, window.pages.currentWidget())

    def test_startup_submits_first_valid_frame_and_waits_for_f2_completion(self):
        import numpy as np
        from src.ui.qt.engineering import ProjectDraft
        window = self.make_window()
        window.engineering.draft = ProjectDraft("TESTE", (120,80), [], {})
        window._startup_f2_pending = True
        window.camera.state = "live"
        phases, completed = [], []
        window.startup_frame_ready.connect(phases.append)
        window.startup_f2_prepared.connect(completed.append)
        snap = SimpleNamespace(estado="conectada", mensagem="ok",
                               frame=np.zeros((80,120,3), dtype=np.uint8),
                               resolucao=(120,80), fps_real=None, formato_real=None, frame_id=1)
        def create_session():
            window._f2_session = object()
        with patch.object(window,"start_f2_validation",side_effect=create_session), \
             patch.object(window,"_submit_f2_frame") as submit, \
             patch("src.ui.qt.main_window.carregar_analise_automatica_f2", return_value=True):
            window._camera_snapshot(snap)
            submit.assert_called_once_with(snap)
            self.assertEqual(["f2_preparing"], phases)
            self.assertEqual([],completed)
            window._f2_frame_completed(([],True))
            self.assertEqual([True],completed)
            window._f2_frame_completed(([],True))
            self.assertEqual([True],completed)
        window._f2_session = None

    def test_f2_uses_service_frame_after_dashboard_resume(self):
        import numpy as np
        from src.models.led_selection import LedSelection
        from src.ui.qt.engineering import ProjectDraft
        window = self.make_window()
        frame = np.zeros((80,120,3), dtype=np.uint8)
        draft = ProjectDraft("TESTE", (120,80), [LedSelection("LED_001",40,40,5)], {})
        window.engineering.draft = draft
        window.camera.state = "live"
        window.camera.service = SimpleNamespace(obter_snapshot=lambda _: SimpleNamespace(
            estado="conectada", frame=frame, frame_id=42))
        window._frame = frame
        window._frozen = True
        inputs = (draft.rois, draft.resolution, {}, {}, False)
        with patch.object(window.engineering.repository,"carregar_configuracao_estrita"), \
             patch.object(window.engineering.repository,"obter_salvar_resultados_analise",return_value=False), \
             patch.object(window.engineering,"read_project",return_value=draft), \
             patch.object(window.engineering,"refresh_references"), \
             patch.object(window.engineering,"analysis_inputs",return_value=inputs) as analyze, \
             patch("src.ui.qt.main_window.carregar_analise_automatica_f2",return_value=True), \
             patch("src.ui.qt.main_window.carregar_rastreamento_automatico_f2",return_value=True), \
             patch("src.ui.qt.main_window.ValidationSession",return_value=object()) as session:
            window.open_f2()
            self.assertIsNone(window._frame)
            self.assertIs(window.f2_page,window.pages.currentWidget())
            self.assertIsNotNone(window._f2_session)
            np.testing.assert_array_equal(frame,analyze.call_args.args[0])
            session.assert_called_once()
        window._f2_session = None

    def test_f2_waits_for_valid_frame_then_retries_once(self):
        import numpy as np
        from src.models.led_selection import LedSelection
        from src.ui.qt.engineering import ProjectDraft
        window = self.make_window()
        window.camera.state = "live"
        window.engineering.draft = ProjectDraft("TESTE",(120,80),[LedSelection("LED_001",40,40,5)],{})
        window.pages.setCurrentWidget(window.f2_page)
        with patch.object(window,"_reference_camera_frame",return_value=None):
            window.start_f2_validation()
        self.assertTrue(window._f2_waiting_camera)
        snap = SimpleNamespace(estado="conectada", mensagem="ok", frame=np.zeros((80,120,3),dtype=np.uint8),
                               frame_id=1,resolucao=(120,80),fps_real=None,formato_real=None)
        def start(frame):
            window._f2_waiting_camera = False
            window._f2_session = object()
        with patch.object(window,"start_f2_validation",side_effect=start) as begin, \
             patch.object(window,"_submit_f2_frame") as submit:
            window._camera_snapshot(snap)
            window._camera_snapshot(snap)
            begin.assert_called_once_with(snap.frame)
            self.assertEqual(2,submit.call_count)
        window._f2_session = None

    def test_startup_without_project_or_cancel_does_not_enter_f2(self):
        import numpy as np
        from src.ui.qt.engineering import ProjectDraft
        window = self.make_window()
        with patch.object(window.engineering, "enable_startup_automation"), \
             patch.object(window, "restore_active_project", return_value=True):
            window.prepare_startup()
        self.assertFalse(window._startup_f2_pending)
        window.engineering.draft = ProjectDraft("TESTE", (120,80), [], {})
        window._startup_f2_pending = True
        window._camera_state("canceling")
        self.assertFalse(window._startup_f2_pending)
        window._camera_state("idle")
        window.camera.state = "live"
        window._frame = np.zeros((80,120,3),dtype=np.uint8)
        with patch.object(window, "open_f2") as open_f2:
            window._startup_f2_on_frame()
            open_f2.assert_not_called()

    def test_verdict_strip_and_compact_log(self):
        window = self.make_window()
        self.assertEqual("NO AGUARDO", window.verdict.text())
        self.assertIn("#343A43", window.verdict.styleSheet())
        for state, text, color in (("OK", "APROVADO", "#14532D"),
                                   ("NG", "REPROVADO", "#7F1D1D")):
            window._set_dashboard_verdict(state)
            self.assertEqual(text, window.verdict.text())
            self.assertIn(color, window.verdict.styleSheet())
        window._reset_verdict()
        self.assertEqual("NO AGUARDO", window.verdict.text())
        self.assertLessEqual(window.log.maximumHeight(), 64)
        self.assertFalse(hasattr(window, "led_history"))
