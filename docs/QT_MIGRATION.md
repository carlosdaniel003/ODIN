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
Teste: `python -m unittest discover -s tests -p "test_qt_led_*.py" -v`.

## Etapa 2 — câmera Qt

- Seletor interno com previews reais, reaproveitando o worker de descoberta.
- Handoff aguarda release comprovado e assentamento do driver; índice estrito.
- Captura pelo LiveFixedFullHdCameraService e leitura latest-frame por QTimer.
- Parada em worker, sem iniciar outra captura antes do encerramento.
- Exibe resolução, FPS e formato reais; não calcula julgamento nem aplica
  geometria mestre de projeto nesta etapa. Configurações de câmera são lidas,
  não gravadas. O runtime Tk continua padrão até validação física.
- Em live, somente a imagem principal é atualizada; os mapas ópticos
  permanecem disponíveis no modo offline até a integração da análise.

## Etapa 3A — parametrização e análise manual em memória

- Carregar projetos existentes, resolução mestre, ROIs e referências globais
  e locais por meio do repositório/serviços existentes.
- Seletor de projetos e editor em páginas internas; círculos, segmentos com
  ângulo, remoção e deslocamento de ROIs. Polígonos já cadastrados são mantidos.
- Analisar snapshot offline ou live congelado pelo OperationEngine e renderizar
  os painéis reais. Retomar live explicitamente. Sem ciclo produtivo ou logs de produção.
- Bloqueia incompatibilidade de resolução; não adapta nem grava dados.
- **Somente leitura** do projeto salvo, rascunho em memória. Não é substituto
  da parametrização produtiva até a etapa 3B.

## Próximas etapas — dependem de OK

3B. Migrar persistência de projetos/ROIs, captura e edição de referências,
    configuração de câmera, ferramentas avançadas e preservação de metadados F2.
    Validar roundtrip e o editor de polígonos antes de habilitar gravação.
4. Migrar Produção F2 preservando regras de presença, tracking, decisão,
   logs e atalhos. Validar com câmera física e comparar latência.
5. Auditar regressão F2/F3, escolher entrada padrão Qt somente com validação
   suficiente, desativar caminhos substituídos e remover resíduos comprovados.

F3 permanece disponível no runtime legado; nenhum algoritmo F2/F3 é alterado.
