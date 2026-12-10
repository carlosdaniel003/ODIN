import tkinter as tk


def perfil_layout_principal(largura: int, altura: int) -> tuple[bool, bool]:
    """Retorna (barra em duas linhas, dashboard compacto)."""
    return largura < 1200, altura < 800


def aplicar_layout_responsivo(self, largura: int, altura: int) -> None:
    perfil = perfil_layout_principal(largura, altura)
    if getattr(self, "_perfil_layout_principal", None) == perfil:
        return
    duas_linhas, compacto = perfil
    self.frame_botoes.grid_configure(
        row=3 if duas_linhas else 2,
        column=0,
        columnspan=3 if duas_linhas else 2,
        padx=0 if duas_linhas else (0, 4),
        pady=(0, 3) if duas_linhas else 0,
    )
    self.frame_topo_direita.grid_configure(
        row=2, column=0 if duas_linhas else 2,
        columnspan=3 if duas_linhas else 1,
    )
    self.frame_metadados.configure(height=52 if compacto else 64)
    self.frame_faixa_resultado.configure(height=36 if compacto else 48)
    self.label_faixa_resultado.configure(font=("Segoe UI", 15 if compacto else 20, "bold"))
    # Câmera, quatro visões técnicas, diagnóstico e histórico.
    for linha, tamanho in enumerate((135, 82, 66, 48) if compacto else (260, 135, 100, 72)):
        self.frame_dashboard.grid_rowconfigure(linha, minsize=tamanho)
    self.label_resultado_grande.configure(
        font=("Segoe UI", 15 if compacto else 21, "bold"),
        wraplength=220 if duas_linhas else (275 if compacto else 350),
    )
    self.tabela_historico.configure(height=1 if compacto else 2)
    self._perfil_layout_principal = perfil


def criar_layout(self) -> None:
    self.frame_principal = tk.Frame(self.root, bg=self.COR_FUNDO_APP)
    self.frame_principal.pack(fill=tk.BOTH, expand=True)

    self.criar_topo_profissional()
    self.criar_barra_metadados()
    self.criar_faixa_resultado()
    self.criar_area_dashboard()

    def ao_redimensionar(evento):
        if evento.widget is self.root:
            aplicar_layout_responsivo(self, evento.width, evento.height)

    aplicar_layout_responsivo(
        self,
        self.root.winfo_screenwidth(),
        self.root.winfo_screenheight(),
    )
    self.root.bind("<Configure>", ao_redimensionar, add="+")
