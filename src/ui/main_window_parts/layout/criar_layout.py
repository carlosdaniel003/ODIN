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
        row=1 if duas_linhas else 0,
        column=0 if duas_linhas else 1,
        columnspan=3 if duas_linhas else 1,
        pady=(0, 6) if duas_linhas else (6, 6),
    )
    self.frame_metadados.configure(height=52 if compacto else 64)
    self.frame_faixa_resultado.configure(height=52 if compacto else 64)
    self.label_faixa_resultado.configure(font=("Segoe UI", 18 if compacto else 22, "bold"))
    for linha, tamanho in enumerate((170, 110, 54) if compacto else (270, 152, 72)):
        self.frame_dashboard.grid_rowconfigure(linha, minsize=tamanho)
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
