from src.ui.pagina_interna import pagina_ativa


def configurar_atalhos_tela(self) -> None:
    self.root.bind("<F11>", self.alternar_tela_cheia)
    def voltar_ou_sair(evento):
        pagina = pagina_ativa(self.root)
        if pagina is not None:
            return pagina.voltar()
        return self.sair_tela_cheia(evento)

    self.root.bind("<Escape>", voltar_ou_sair)
    self.root.bind("<Return>", self.callbacks["capturar_frame_camera_para_analise"])
    self.root.bind("<KP_Enter>", self.callbacks["capturar_frame_camera_para_analise"])