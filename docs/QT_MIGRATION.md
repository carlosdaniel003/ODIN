# Migração da interface ODIN - LED para Qt

Referência visual: `carlosdaniel003/test_rede_neural@a0d1d7815db156d9365d7a4732335f4164e9dc1c`, arquivos
`src/ui/odin_theme.py` e `src/ui/odin_chrome.py`. O AOI usa PyQt6; o LED
adota PySide6 (mesmo Qt 6), com adaptação de imports e identidade LED.
Não há dependência operacional do repositório AOI.

## Etapa 1 — base visual Qt e imagem offline

- Tema QSS, cabeçalho, trilhas, ícones vetoriais, cards e toolbar responsiva.
- Entrada opt-in `python main.py --qt`; `python main.py` mantém o runtime Tk.
- Abrir e limpar imagem reais, canal V e mapa de intensidade do renderer atual.
- Um worker de curta duração, pool limitado a um, sem câmera, sem loop produtivo.
- Resultado sem análise; controles produtivos desabilitados, sem julgamento simulado.
- Nenhuma escrita em projetos, referências, configuração ou logs produtivos.
- Validação física e visual em Windows/Linux ainda necessárias.

Instalação: `python -m pip install -r requirements-qt.txt`.
Teste: `python -m unittest discover -s tests -p test_qt_led_shell.py -v`.

## Próximas etapas — dependem de OK

2. Separar o contrato de apresentação/scheduler do runtime Tk, portar captura e
   seleção de câmera sem executar dois event loops ou dois serviços.
3. Migrar navegação interna, configuração de projetos, editor de ROIs,
   referências, visualização e análise manual.
4. Migrar Produção F2 preservando regras de presença, tracking, decisão,
   logs e atalhos. Validar com câmera física e comparar latência.
5. Auditar regressão F2/F3, escolher entrada padrão Qt somente com validação
   suficiente, desativar caminhos substituídos e remover resíduos comprovados.

F3 permanece disponível no runtime legado; nenhum algoritmo F2/F3 é alterado.
