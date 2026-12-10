import tkinter as tk


def criar_titulo_card(self, parent, texto: str) -> tk.Label:
    return tk.Label(
        parent, text=texto, font=("Segoe UI", 10, "bold"),
        fg=self.COR_AZUL, bg=self.COR_CARD, anchor="w",
    )
