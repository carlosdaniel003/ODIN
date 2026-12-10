import tkinter as tk


def criar_card(self, parent) -> tk.Frame:
    return tk.Frame(parent, bg=self.COR_CARD, highlightthickness=1,
                    highlightbackground=self.COR_BORDA, highlightcolor=self.COR_AZUL)
