import unittest
from unittest.mock import Mock, patch

from src.ui.pagina_interna import PaginaInterna, executar_fora_de_pagina, pagina_ativa


class PaginaInternaTests(unittest.TestCase):
    def test_voltar_delega_para_controlador(self):
        pagina = Mock()
        self.assertEqual("break", PaginaInterna.voltar(pagina))
        pagina._acao_voltar.assert_called_once_with()

    def test_exibir_ocupa_janela_existente(self):
        pagina = Mock()
        PaginaInterna.exibir(pagina)
        pagina.place.assert_called_once_with(x=0, y=0, relwidth=1, relheight=1)
        pagina.grab_set.assert_called_once_with()
        pagina.focus_set.assert_called_once_with()

    def test_atalho_produtivo_nao_atravessa_pagina(self):
        root = Mock()
        callback = Mock(return_value=True)
        with patch("src.ui.pagina_interna.pagina_ativa", return_value=Mock()):
            self.assertEqual("break", executar_fora_de_pagina(root, callback))
            callback.assert_not_called()
        with patch("src.ui.pagina_interna.pagina_ativa", return_value=None):
            self.assertTrue(executar_fora_de_pagina(root, callback))
            callback.assert_called_once_with()

    def test_pagina_ativa_ignora_widgets_ocultos(self):
        root = Mock()
        pagina = Mock(spec=PaginaInterna)
        pagina.winfo_ismapped.return_value = False
        root.winfo_children.return_value = [pagina, object()]
        self.assertIsNone(pagina_ativa(root))
        pagina.winfo_ismapped.return_value = True
        self.assertIs(pagina_ativa(root), pagina)


if __name__ == "__main__":
    unittest.main()
