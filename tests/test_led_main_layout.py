import unittest
from unittest.mock import Mock

from src.ui.main_window_parts.layout.criar_layout import (
    aplicar_layout_responsivo,
    perfil_layout_principal,
)


class LedMainLayoutTests(unittest.TestCase):
    def test_perfis_notebook_monitor_e_janela_estreita(self):
        self.assertEqual((False, True), perfil_layout_principal(1366, 768))
        self.assertEqual((False, False), perfil_layout_principal(1920, 1080))
        self.assertEqual((True, True), perfil_layout_principal(1024, 600))

    def test_redimensionar_muda_perfil_sem_reconfigurar_a_cada_pixel(self):
        view = Mock()
        aplicar_layout_responsivo(view, 1366, 768)
        self.assertEqual(2, view.frame_botoes.grid_configure.call_args.kwargs["row"])
        view.frame_dashboard.grid_rowconfigure.assert_any_call(0, minsize=135)
        aplicar_layout_responsivo(view, 1360, 765)
        self.assertEqual(1, view.frame_botoes.grid_configure.call_count)
        aplicar_layout_responsivo(view, 1024, 640)
        self.assertEqual(3, view.frame_botoes.grid_configure.call_args.kwargs["columnspan"])
        aplicar_layout_responsivo(view, 1920, 1080)
        self.assertEqual(2, view.frame_botoes.grid_configure.call_args.kwargs["columnspan"])
        view.frame_dashboard.grid_rowconfigure.assert_any_call(0, minsize=260)


if __name__ == "__main__":
    unittest.main()
