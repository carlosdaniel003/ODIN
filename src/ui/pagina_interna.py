"""Navegação de páginas dentro da única janela Tk do ODIN - LED."""
from __future__ import annotations

import tkinter as tk


class PaginaInterna(tk.Frame):
    """Frame de tela completa, com ação de retorno delegada ao controlador.

    Não possui janela nativa, geometria independente nem captura própria.
    O conteúdo é construído pelo controlador existente antes de exibir().
    """

    def __init__(self, root, titulo: str, *, bg: str = "#07111F"):
        super().__init__(root, bg=bg, takefocus=True)
        self._titulo = titulo
        self._acao_voltar = self.destroy
        self.acao_confirmar = None
        barra = tk.Frame(self, bg="#081C29", highlightbackground="#27596B", highlightthickness=1)
        barra.pack(side=tk.TOP, fill=tk.X)
        tk.Label(
            barra, text="ODIN - LED", bg="#081C29", fg="#32D5F0",
            font=("Segoe UI", 12, "bold"),
        ).pack(side=tk.LEFT, padx=(16, 12), pady=7)
        self._label_titulo = tk.Label(
            barra, text=titulo, bg="#081C29", fg="#E5E7EB",
            font=("Segoe UI", 10, "bold"),
        )
        self._label_titulo.pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Button(
            barra, text="Voltar", command=self.voltar, bg="#103140",
            fg="#E5E7EB", relief=tk.FLAT, padx=14, pady=4,
        ).pack(side=tk.RIGHT, padx=16, pady=5)

    def title(self, titulo: str | None = None) -> str:
        # Contrato de título usado pelos editores de referência e contorno.
        # Atualiza apenas o cabeçalho interno, nunca o título da janela raiz.
        if titulo is not None:
            self._titulo = titulo
            self._label_titulo.configure(text=titulo)
        return self._titulo

    def definir_acao_voltar(self, callback) -> None:
        self._acao_voltar = callback

    def voltar(self) -> str:
        self._acao_voltar()
        return "break"

    def exibir(self) -> None:
        self.place(x=0, y=0, relwidth=1, relheight=1)
        self.lift()
        self.update_idletasks()
        self.grab_set()
        self.focus_set()


def pagina_ativa(root) -> PaginaInterna | None:
    """Consulta os widgets existentes; não mantém uma segunda pilha de telas."""
    try:
        for widget in reversed(root.winfo_children()):
            if isinstance(widget, PaginaInterna) and widget.winfo_ismapped():
                return widget
    except (AttributeError, tk.TclError, TypeError):
        return None
    return None


def executar_fora_de_pagina(root, callback):
    """Impede atalhos produtivos de atravessar uma página de edição."""
    if pagina_ativa(root) is not None:
        return "break"
    return callback()
