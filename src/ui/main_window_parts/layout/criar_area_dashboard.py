import tkinter as tk


def criar_area_dashboard(self) -> None:
    self.frame_dashboard = tk.Frame(self.frame_principal, bg=self.COR_FUNDO_APP)
    self.frame_dashboard.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 5))

    # A câmera cresce; as visões técnicas ficam imediatamente abaixo dela.
    # Resultado permanece visível ao lado de ambas. Logs e histórico têm
    # largura integral, sem competir com as imagens.
    for linha, tamanho in enumerate((260, 135, 100, 72)):
        self.frame_dashboard.grid_rowconfigure(linha, weight=1 if linha == 0 else 0, minsize=tamanho)
    self.frame_dashboard.grid_columnconfigure(0, weight=7)
    self.frame_dashboard.grid_columnconfigure(1, weight=3)

    self.criar_painel_principal()
    self.criar_painel_central()
    self.criar_painel_direito()
    self.criar_tabela_inferior()
