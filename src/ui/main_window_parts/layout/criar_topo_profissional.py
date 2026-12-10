import tkinter as tk


def _desenhar_circuito(canvas, largura: int) -> None:
    """Grafismo estático vetorial, sem imagens externas ou animação."""
    canvas.delete("circuito")
    if largura < 70:
        return
    for y, deslocamento in ((12, 0), (23, 18)):
        pontos = (2, y, largura * .40, y, largura * .55, y - 6,
                  largura - 5 - deslocamento, y - 6)
        canvas.create_line(*pontos, fill="#27596B", width=1, tags="circuito")
        x = largura - 5 - deslocamento
        canvas.create_rectangle(x - 2, y - 8, x + 2, y - 4,
                                fill="#7BE4F5", outline="", tags="circuito")


def criar_topo_profissional(self) -> None:
    self.frame_topo = tk.Frame(self.frame_principal, bg=self.COR_TOPO)
    self.frame_topo.pack(fill=tk.X, padx=8, pady=(5, 4))
    self.frame_topo.grid_columnconfigure(0, weight=0)
    self.frame_topo.grid_columnconfigure(1, weight=1)
    self.frame_topo.grid_columnconfigure(2, weight=0)

    self.frame_marca = tk.Frame(self.frame_topo, bg=self.COR_TOPO)
    self.frame_marca.grid(row=0, column=0, sticky="w", padx=(9, 12), pady=3)
    # Marca vetorial própria, desenhada uma única vez.
    self.label_icone = tk.Canvas(self.frame_marca, width=34, height=34,
                                bg=self.COR_TOPO, highlightthickness=0)
    self.label_icone.pack(side=tk.LEFT, padx=(0, 8))
    cor = self.COR_AZUL
    self.label_icone.create_line(4, 30, 17, 4, 30, 30, 17, 21, 4, 30,
                                fill=cor, width=2)
    self.label_icone.create_line(10, 18, 24, 18, 17, 11, 10, 18,
                                fill=cor, width=2)

    self.frame_titulo = tk.Frame(self.frame_marca, bg=self.COR_TOPO)
    self.frame_titulo.pack(side=tk.LEFT)
    self.label_titulo = tk.Label(self.frame_titulo, text="ODIN -",
                                font=("Georgia", 22, "bold"), fg=self.COR_TEXTO,
                                bg=self.COR_TOPO)
    self.label_titulo.pack(side=tk.LEFT)
    tk.Label(self.frame_titulo, text="LED", font=("Georgia", 22, "bold"),
             fg=self.COR_AZUL, bg=self.COR_TOPO).pack(side=tk.LEFT, padx=(4, 0))
    self.label_subtitulo = tk.Label(
        self.frame_topo, text="OBSERVADOR DIGITAL INTELIGENTE",
        font=("Segoe UI", 9, "bold"), fg=self.COR_TEXTO_2, bg=self.COR_TOPO,
    )
    self.label_subtitulo.grid(row=0, column=2, sticky="e", padx=9)
    circuito = tk.Canvas(self.frame_topo, height=28, width=1,
                         bg=self.COR_TOPO, highlightthickness=0)
    circuito.grid(row=0, column=1, sticky="ew", padx=12)
    circuito.bind("<Configure>", lambda evento: _desenhar_circuito(circuito, evento.width))
    tk.Frame(self.frame_topo, height=1, bg=self.COR_AZUL).grid(
        row=1, column=0, columnspan=3, sticky="ew", pady=(2, 4))

    self.frame_botoes = tk.Frame(self.frame_topo, bg=self.COR_CARD,
                                highlightbackground=self.COR_BORDA, highlightthickness=1)
    self.frame_botoes.grid(row=2, column=0, columnspan=2, sticky="nsew", padx=(0, 4))
    for coluna in range(6):
        self.frame_botoes.grid_columnconfigure(coluna, weight=1, uniform="toolbar_topo")
    self.frame_botoes.grid_rowconfigure(0, weight=1)

    self.frame_topo_direita = tk.Frame(self.frame_topo, bg=self.COR_CARD,
                                      highlightbackground=self.COR_BORDA, highlightthickness=1)
    self.frame_topo_direita.grid(row=2, column=2, sticky="nsew")
    self.botao_configuracoes = tk.Button(
        self.frame_topo_direita, text="Configurações",
        command=self.callbacks["abrir_configuracoes"], font=("Segoe UI", 9, "bold"),
        fg=self.COR_TEXTO, bg=self.COR_CARD_2, relief=tk.FLAT, bd=0,
        padx=8, pady=7, cursor="hand2")
    self.botao_configuracoes.pack(side=tk.RIGHT, padx=3, pady=4)
    self.botao_toggle_relogio = tk.Button(
        self.frame_topo_direita, text="Hora ON", command=self.alternar_visibilidade_relogio,
        width=8, bg="#0F3D24", fg="#BBF7D0", activebackground="#14532D",
        activeforeground=self.COR_TEXTO, relief=tk.FLAT, bd=0,
        font=("Segoe UI", 9, "bold"), pady=7, cursor="hand2")
    self.botao_toggle_relogio.pack(side=tk.RIGHT, padx=3, pady=4)

    acoes = (
        ("Tela ao vivo", "alternar_tela_ao_vivo"),
        ("Abrir imagem", "carregar_imagem"),
        ("Selecionar LEDs", "iniciar_selecao_led"),
        ("Carregar LEDs", "carregar_leds_fixos"),
        ("Analisar", "analisar_led_selecionado"),
        ("Limpar seleção", "limpar_tela"),
    )
    for coluna, (texto, callback) in enumerate(acoes):
        botao = self.criar_botao_topo(texto=texto, comando=self.callbacks[callback])
        botao.grid(row=0, column=coluna, sticky="nsew", padx=3, pady=4)
        if coluna == 0:
            self.botao_tela_ao_vivo = botao
        elif coluna == 2:
            self.botao_selecionar_leds = botao
