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
Teste obrigatório: `python tests/run_qt_led_validation.py` (QApplication real e zero skips).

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

## Etapa 3B — persistência e configurações Qt

- Salvar rascunho ou salvar como novo projeto via Carregar LEDs, com confirmação.
  Resolução mestre preservada; metadados adicionais mantidos.
- Bloqueio de sobrescrita em projetos com metadados avançados não migrados;
  salvar como novo não copia a calibração local.
- Segmentos livres por vértices com confirmação/cancelamento do desenho.
- Configurações: captura óptica de uma ROI do snapshot fixo, estados ACESO,
  APAGADO e POUCA LUZ, escopos projeto/global, substituição e remoção explícitas.
  Fotos anteriores são preservadas; limite existente de referências mantido.
- FPS, formato e rotação persistidos com câmera parada para próxima conexão;
  perfil real do serviço continua responsável pela negociação.
- JSON publicado atomicamente nas rotas usadas pelo Qt, leitura estrita antes
  de gravar. Não executar Qt e Tk simultaneamente sobre o mesmo arquivo.
### Continuação da etapa 3B — calibração e resolução mestre

- Resolução mestre travada no serviço canônico antes de iniciar a captura;
  a troca de projeto exige parar a câmera. No Linux preserva-se o perfil
  industrial de 640x480; projetos incompatíveis podem ser editados offline.
- Página interna de calibração: presença (placa acesa/apagada, suporte vazio),
  foto por snapshot ou arquivo, desenho do contorno canônico único, fotos reais
  90/180/270 graus, ajuste afim e pontos locais do contorno.
- Referências angulares novas são pendentes até confirmação explícita. Uma
  alteração de contorno invalida o carimbo da calibração angular anterior.
  Os contratos de persistência e transformações F2 são reutilizados.
- Zoom com roda, arraste com botão central e identificação de vértices.
- Reordenar projetos e renomear projetos simples. Renomeação de projetos com
  calibração/preview legado e exclusão definitiva continuam no runtime Tk,
  para preservar arquivos e metadados. A geometria de projetos calibrados
  continua protegida da sobrescrita pelo editor comum.
- Controles básicos e avançados de câmera usam o normalizador estendido já
  existente e são persistidos com a câmera parada. A aplicação ao hardware
  ocorre na próxima conexão; ajustes ao vivo e readback individual ainda
  permanecem no runtime Tk. Sem autoridade produtiva, sem nova thread ou timer.
- Testes automatizados de roundtrip e handoff não substituem validação física.

## Etapa 4A — apresentação F2 e contrato com runtime

- Página interna Qt, aberta pelo botão Produção F2 ou F2; F1/Esc retorna.
- Preview bruto latest-frame da mesma câmera e histórico real pelo repositório
  de produção aberto explicitamente em leitura. A leitura não rotaciona nem
  exclui arquivos. Usa o pool já existente; não adiciona scheduler ou câmera.
- Port de apresentação recebe contadores, status físico, resultado e frame
  oficial do runtime, sem calcular decisão ou contabilizar. Reutiliza os
  renderizadores existentes. Teste de contrato chama o dispatch canônico
  DesktopODINApp com host controlado, sem abrir câmera física ou gravar logs.
- **Ação Inspecionar e automático permanecem desabilitados.** O runtime real
  ainda está acoplado à cadeia de mixins/callbacks Tk. Nenhuma máscara fixa é
  exibida como rastreada; não há presença ou resultado simulado.
- Baseline 1bf6235: bloco de 150 testes F2 e suíte Qt aprovados; workflow
  agrupado F2 falha por cinco testes F3. As suítes de handoff Windows e
  isolamento F3 também continuam falhando.

## Etapa 4B — ciclo F2 em validação

- Host reutiliza despacho DesktopODINApp, OperationEngine, mixins automáticos,
  presença, tracking com referências angulares, ROIs móveis e guarda de pose
  fresca. O port sem widgets publica eventos para a thread gráfica.
- Iniciar validação explicitamente com câmera conectada, projeto salvo,
  referências e resolução compatíveis. Automático exige as três fotos de
  presença; tracking exige configuração válida. ENTER e botão solicitam inspeção no
  próximo frame novo; o automático é opt-in, usa a política física existente.
- Um trabalho em voo no pool existente, sem fila de frames, sem segunda
  câmera ou timer. O hold do resultado usa o relógio monotônico no tick.
- Desconexão encerra a validação; não reiniciar automaticamente nem usar
  rascunhos de geometria. Resultados e diagnóstico em data/logs/qt_f2_validation,
  nunca no histórico industrial. Fotos NG industriais desabilitadas.
- Esta integração não equivale a liberação industrial: validar paridade de
  presença/rearme/tracking, latência e hardware real antes da etapa 5.

## Etapa 5 — auditoria e gate de liberação (BLOQUEADA)

Auditoria do commit `658efc57634c1cffab7f75f7440280eca6a744cd`:

| Workflow | Resultado real |
| --- | --- |
| Qt LED shell, run 48618878164 | 24 testes ignorados, zero executados efetivamente |
| F2 automatic analysis, run 48618878326 | 150 testes F2 OK; bloco F3 com 5 falhas em 67 testes |
| Windows camera handoff, run 48618878134 | 74 testes, 1 falha e 1 erro |
| Display F3 isolation, run 48618878180 | blocos iniciais OK; bloco preview clarity com 1 falha |
| Display F3 neural dataset, run 48618878322 | 129 testes OK |

Os mesmos oito testes legados com falha/erro aparecem nos runs de
`57e80d8609eaf0bf162c8318b07f99138859a8e1` (etapa 4A), portanto não são
regressões novas da etapa 4B. A suíte Qt daquele commit também ignorava
todos os 20 testes. O status verde não comprovava a execução dos testes Qt.

A CI passa a exigir import de QtWidgets, criação de QApplication offscreen,
execução de todos os testes e zero skips em Ubuntu e Windows. Bibliotecas
nativas Linux são instaladas explicitamente; a causa exata do ImportError
anterior ainda não foi registrada, pois o skip ocultava a exceção.

### Reteste Windows — 10/12/2026

No equipamento do usuário, Python 3.14.5, PySide6/Qt 6.12.1 e OpenCV 5.1.0:
24 testes processados, 23 aprovados, 1 erro, zero skips, em 2,910 s.
O erro em `test_project_order_and_safe_rename` revelou que o editor
tratava os dicionários vazios padrão de calibração como dados avançados.
A proteção de gravação e renomeação passa a distinguir os defaults brutos
dos schemas F2 de campos preenchidos, parciais ou desconhecidos; mantém-se
a proteção de previews e de rascunhos não salvos. Novos testes cobrem os
defaults, calibração real e metadados desconhecidos/parciais.
O aviso de fontes do plugin offscreen não impediu os testes. Reteste pendente.

### Validação física — retorno das previews

Reteste local e CI Windows/Linux do commit `c5610c4`: 27/27 testes,
sem skips, falhas ou erros em cada ambiente.
Durante a validação física foi reportada a ausência das previews de projetos.
A página Qt agora consulta o cadastro canônico de snapshots e mostra a
fotografia existente com ROIs amarelas, sem regravar configurações. Caminhos
de uma instalação anterior podem ser resolvidos pelo nome exato cadastrado
na pasta local led_project_previews. Foto ausente ou ilegível não impede
carregar o projeto; resolução divergente oculta a sobreposição.
A captura automática de novas previews ao salvar pelo Qt não faz parte
desta correção. Reteste visual pendente.

### Paridade funcional — página principal (em andamento)

A validação física identificou diferenças de comportamento. A prioridade
volta a ser paridade com o Tk, e não a troca da entrada padrão. A primeira
correção da página principal recupera guias de LEDs em coordenadas reais,
rotação exclusivamente visual de cinco imagens, captura de screenshot pelo
serviço existente, ENTER/NumPad ENTER no live, retorno em 3 segundos,
Limpar seleção sem apagar imagem/câmera/projetos, F11/Esc, histórico
individual dos LEDs e visões técnicas com a cadência legada de 250 ms.
O processamento auxiliar usa o mesmo pool, sem fila de frames ou novo
timer, e descarta resultados de um estado invalidado. Rascunhos e seleção
visual continuam separados; limpar oculta as guias sem apagar o projeto.
O editor completo, seleção interativa/lupa, fullscreen das imagens,
metadados/relógio, persistência de resultados de engenharia e detalhes do
fluxo de câmera/projetos continuam pendentes. A paridade não está concluída.
Reteste automatizado e físico pendentes.

### Ajustes físicos de interação Qt

- Inicialização em tela cheia; F11/Esc passam a ter contexto da janela.
- Cards de imagem com cópia individual em resolução original e visualizador
  fullscreen com zoom/pan; copiar log sem seleção manual.
- Editor de ROI com ferramentas por ícone, exclusão por Delete/Backspace,
  arraste de máscaras existentes, alteração explícita de dimensões, lupa
  de precisão com mira central. Geometria original e rascunho preservados.
- Startup: Linux seleciona automaticamente uma única câmera detectada.
  Windows prefere um único índice não zero (heurística: webcam integrada
  usualmente índice zero); índices não identificam USB com certeza.
  Havendo ambiguidade, mantém seletor. Handoff e serviço permanecem únicos.
- Reteste físico e automatizado pendentes. Não altera julgamento F2/F3.

### Revisão da interação — preferência explícita do usuário

- Windows: índice 0 é a preferência e confirma a escolha assim que a
  prévia válida é encontrada; o handoff continua aguardando release e
  assentamento. Se não encontrar índice 0, mantém seleção manual.
- Selecionar/mover: roda redimensiona ROI selecionada, Ctrl+roda amplia
  imagem. Círculo altera raio em 1 px; segmentos/polígonos escalam em
  proporção, sem alterar centro/ângulo. Limites físicos validados.
- Ponto a ponto: fechar próximo ao primeiro vértice (18 px de tela,
  tolerância legada), mínimo 3 vértices. ESC cancela o desenho pendente
  antes de atuar na tela cheia. Sem botões de fechamento, cancelamento
  ou redimensionamento.
- Lupa: ampliação real ajustável 2–8× (padrão 4×), independente do raio
  da máscara, pixels originais e mira no cursor.
- Dashboard: elimina tabela de histórico da sessão e seus resíduos.
  Faixa inferior cinza/verde/vermelha consome diretamente o veredito
  do motor (NO AGUARDO/APROVADO/REPROVADO). Log compacto no painel
  lateral, mantém botão de copiar. Área principal e quatro visões
  auxiliares ocupam espaço restante.
- Sem mudança nos motores ou regras F2/F3; testes e reteste físico pendentes.

### Paridade do segmento por arraste

O modo Segmento Qt reutiliza `criar_segmento_por_arrasto` do editor legado:
pressão fixa o início, movimento calcula centro, comprimento e ângulo em
coordenadas originais, soltura confirma apenas geometria dentro do frame.
Espessura ajustável; comprimento e ângulo exibidos como leitura. Uma única
máscara temporária é atualizada durante o gesto, também visível na lupa.
ESC, mudança de ferramenta e reinício descartam o desenho pendente.
Mantém fallback legado de segmento padrão em arrastes abaixo do comprimento
mínimo. Nenhum algoritmo de inspeção é alterado. Reteste físico pendente.

### Paridade — navegador compacto de projetos

Carregar LEDs passa a Carregar projetos. Lista lateral rolável com busca,
largura limitada e preview de foto/ROIs e resumo de resolução/referências
em painel principal. Hover com debounce de 85 ms e cache LRU de quatro
projetos; ao sair da lista restaura a seleção. Hover e busca não alteram
rascunho nem configuração; confirmação relê o projeto salvo. Novo projeto
cria entrada vazia pelo repositório existente, sem copiar máscaras nem
trocar projeto ativo da sessão. Salvar rascunho e Salvar como novo continuam
separados. Navegação disponível com câmera ligada; carregar projeto com
resolução mestre incompatível exige parar câmera, sem renegociação silenciosa
ou alteração de geometria. Não cria automaticamente novas fotos de preview
nesta etapa. Testes e validação visual pendentes.

### Paridade — configurações por categoria (etapa 1)

A página interna Configurações passa a ter navegação lateral com Câmera,
Modo produção e Projeto. Câmera conserva os controles existentes e a
aplicação na próxima conexão; Projeto reúne referências ópticas, resumo
da resolução/ROIs e acesso à calibração de presença/contorno/orientações.
Modo produção permite gravar explicitamente as flags canônicas de análise
automática e rastreamento F2 e a preferência legada de armazenamento de
resultados. As três preferências são publicadas juntas pelo repositório
atômico; nenhuma autorização de produção é concedida ao Qt. Navegar não
grava configuração. Galerias de referências, captura atualizada e ajustes
de câmera ao vivo ainda pertencem às etapas posteriores. Reteste pendente.

### Paridade — galerias reais de referências (etapa 2)

Projeto apresenta cards simultâneos da foto principal, contorno canônico,
presença, três orientações reais e três slots por estado óptico. Miniaturas
limitadas a 220 × 100, lidas apenas na entrada/atualização explícita, sem
novo timer, thread ou processamento de frames ao vivo. Guias são desenhadas
na miniatura, nunca na foto original; resolução incompatível oculta guias.
Orientação sem carimbo válido é indicada como pendente, não como calibrada.
Cada card físico abre o editor existente no slot correspondente. Ao retornar
do editor, a galeria relê o cadastro; captura/substituição/remoção óptica
atualiza os cards imediatamente. Fotos ausentes não são simuladas.
Não altera os contratos de armazenamento, limites de referências ou
julgamento F2/F3. Captura ao vivo renovada e edição visual ampliada ainda
pendentes. Reteste automatizado e visual pendentes.

### Paridade — captura e edição de referências (etapa 3)

Capturar em configurações ou calibração lê o último frame publicado pela
câmera única no instante do clique, sem abrir outro stream. Foto fica
congelada para seleção/confirmacão; câmera indisponível não usa frame antigo.
Importação óptica exige imagem completa na resolução mestre, com ROI
existente selecionada. Foto principal pode ser capturada/importada e salva
explicitamente no cadastro canônico de previews com publicação atômica;
versões anteriores permanecem no disco. Cards abrem imagem original com
zoom/pan e guias válidas. Editor F2 permite arrastar alinhamento completo
ou vértice selecionado, desfazer ponto do contorno e ajustar zoom.
Nenhuma alteração nos motores ou julgamentos. Ajuste de câmera ao vivo
e paridade física permanecem pendentes. Reteste automatizado pendente.

### Paridade — ajustes de câmera ao vivo (etapa 4)

A aba Câmera consome os snapshots do controlador existente para preview
limitado a 480 × 260 e cadência de até 150 ms entre atualizações. Mostra
resolução/FPS/formato reais e status/readback de cada controle. Aplicar
explicitamente envia apenas as chaves UVC alteradas ao serviço canônico;
nenhuma chamada direta ao driver pela UI, nova thread ou timer. FPS,
formato e rotação permanecem bloqueados enquanto conectada. Salvar persiste
as preferências; restaurar envia os valores anteriores. A navegação fica
bloqueada enquanto há ajustes temporários ou comandos pendentes. Caso
a câmera desconecte, o operador pode descartar os ajustes temporários e
parar a captura sem gravar as alterações. A confirmação física continua pertencendo ao driver e exige reteste.
Nenhuma alteração nos motores de inspeção ou na liberação produtiva.

### Auditoria de configurações — etapa 5 (11/12/2026)

Baseline anterior à etapa 1: d8179967, Qt 47/47 em Windows/Linux.
Após etapa 4: 311d8bb0, Qt 53/53 em ambos os sistemas, zero skips/erros/falhas
(run 48776526827). Tempo total da suíte: Linux 2,089 s; Windows 3,618 s.
Esses números não são latência de inspeção nem FPS físico.

Comparação dos logs de CI antes/depois confirma os mesmos oito testes
problemáticos em suítes legadas (sem alteração de assertivas):
- Handoff (48772031847 / 48776526808): seletor sem
  SELECTOR_WINDOW_HEIGHT e expectativa FPS 20 versus negociação AUTO/0.
- F2 (48772031750 / 48776526853): bloco F2 150/150; bloco isolamento F3
  5/67 falhas: renderer base, congelamento NG (dois testes) e classificação
  aprendida (dois testes).
- Isolamento F3 (48772031885 / 48776526787): tracking OFF reportado como
  ativo no teste de geometria do preview. Etapas posteriores desse workflow
  não foram executadas. Dataset neural F3 aprovado.

Correções da auditoria: leitura de snapshot canônico no clique de captura,
sem reutilizar frame congelado/atrasado da UI; estado pendente do serviço
inclui lote em aplicação no driver; chaves recebidas durante aplicação
continuam pendentes (sem perder comandos). Mantém o mesmo worker e
o mesmo mecanismo de aplicação. Slot sem caminho recebe estado vazio;
ampliação do editor não desenha contorno salvo sobre foto não gravada,
usa fullscreen e trata erro de leitura. Novos testes de regressão.

Reteste físico obrigatório antes de promover Qt: abrir cada categoria;
verificar fotos reais/ausentes e slots por estado; capturar dois frames
distintos, importar resolução válida e inválida; substituir/remover e
reabrir; conferir contorno/90/180/270 e invalidação após redesenho;
testar cada ajuste disponível, readback, salvar, restaurar e desconexão;
reiniciar e conferir persistência. Comparar Tk/Qt no mesmo equipamento.
Medir FPS, latência p50/p95 e estabilidade, não inferir de CI.
Paridade integral ainda não comprovada; não promover runtime.

### Alça de rotação — editor Selecionar LEDs

No modo Selecionar/mover, somente a máscara segmentada selecionada
(retangular chanfrada ou livre) recebe uma alça amarela de rotação com
tamanho fixo em pixels de tela. Pressionar e arrastar a alça altera
o ângulo em coordenadas originais, relativo ao início do gesto, preservando
centro, dimensões, ID e vértices locais. A geometria usa o modelo LedSelection
e a validação de limites já existentes. ESC restaura o início do gesto.
Círculos não exibem alça: sua rotação não altera a geometria. A alça
não aparece nos outros modos nem nos canvases de produção/calibração.
Alterações continuam no rascunho até Aplicar à sessão e salvar projeto.
CI inicial detectou deslocamento de 1 px ao clicar sem arrastar: início
truncava coordenadas, término arredondava. Ambos passam a arredondar de
forma consistente, mantendo a assertiva de centro exato. Reteste pendente.

### Encerramento responsivo da câmera Qt

Relato físico: ao clicar Parar câmera, permaneceu muito tempo em Encerrando
captura. Duração e backend ainda não medidos. O pedido cooperativo de parada
é sinalizado imediatamente ao serviço canônico, antes de entrar no pool
compartilhado para join/release. O loop deixa de processar novos frames
após o cancelamento e interrompe a busca de pipelines Linux entre tentativas.
O worker de limpeza recebe prioridade, sem criar novo executor/timer.
O timer existente informa duração e se aguarda serviço/driver ou thread.
Nova captura segue bloqueada até confirmação do encerramento; não declara
release por timeout. Reteste físico e CI pendentes.

### Reconexão Qt — seleção manual sem sondagem concorrente

Relato: após parar e selecionar novamente câmera 0 com preview válido,
a câmera ao vivo demora a abrir. O seletor Windows anterior prosseguia
para índices desconhecidos após apenas 1,2 s, podendo bloquear em open/read
e impedir o handoff até release. A seleção manual Qt mantém a primeira
câmera comprovada em preview; só investiga outros índices quando o operador
aciona Buscar outras câmeras. Reutiliza a mesma rotina/worker de descoberta,
sem novo timer ou thread. A seleção automática inicial e o Tk/Linux mantêm
seu comportamento. O handoff ainda exige release e assentamento, preserva
backend preferido e resolução mestre; não transfere handles entre threads.
A UI registra duração da escolha até primeiro frame real, discriminando
liberação e abertura do serviço; tempo físico ainda não medido. CI pendente.
Corrigido também fixture do teste de parada: construtor exige índice,
largura, altura e FPS; assertivas comportamentais mantidas.

### Referências — revisão de interação (etapa 1)

Foto principal grava diretamente no clique, sem confirmação, inclusive
em projeto existente vazio. Não modifica ROIs nem resolução mestre; mantém
a validação da resolução quando já definida. Referências ópticas passam a
expor slots vazios configuráveis, X para remoção e Tudo? Sim/Não com troca
explícita de escopo pelo mover_escopo_referencia canônico (limites preservados).
O editor reutiliza RoiPage para editar uma única ROI de recorte, independente
das ROIs produtivas. Nova captura mantém tanto foto original como recorte
canônico e features; publicação atômica e limpeza dos novos arquivos em erro.
Referências antigas sem original exigem nova foto para recorte; não simulam
a imagem original a partir do crop. Ampliação das galerias em fullscreen.
Contorno, orientações e atalhos de calibração ficam para etapas seguintes.
CI e reteste físico pendentes.

### Referências — presença e contorno (etapa 2)

Cards de presença e contorno permitem captura direta do snapshot real,
importação, ampliação e remoção da fotografia (X). Ligada e desligada
usam o mesmo contorno canônico por projeto, sem duplicar geometria.
Remover uma fotografia não remove o contorno nem apaga arquivos anteriores.
Suporte vazio não oferece desenho e não recebe guias. A página canônica
abre o contorno existente para edição ou permite iniciar novo desenho:
clique no primeiro vértice/Fechar contorno, escolha Todos os vértices ou um
vértice, arraste ou mova com setas de 1 px em coordenadas da foto. Lupa
2–8× sob cursor e zoom/pan do canvas existentes; nenhum timer adicional.
Validação de limites e persistência atômica mantidas. Salvar novo contorno
invalida calibrações angulares conforme contrato original. Sem mudanças
de julgamento. Etapa 3 (edição das orientações) não iniciada.
CI da etapa 1 aprovada em Windows/Linux (48783365215); CI e reteste físico
da etapa 2 pendentes.

### Referências — orientações reais F2 (etapa 3)

Os três slots de 90°, 180° e 270° passam a oferecer captura direta,
importação, ampliação, X para remover e Desenhar placa. Não há slot 360°.
O editor reaproveita a seleção Todos os vértices / Vértice N, lupa 2–8×,
zoom/pan e atalhos da etapa 2. Movimento do conjunto compõe translação
na matriz canônico → referência e leva os LEDs junto; correção de um
vértice preserva matriz e demais vértices, conforme contrato local.
Rascunho nominal pode ser ajustado até caber na imagem; gravação exige
todos os limites e carimbo canônico válidos. Restaurar nominal/cancelar
não grava. Geometria base lida uma vez ao abrir a foto, sem I/O de
configuração por movimento do mouse; confirmação revalida via repositório.
Nenhuma mudança no rastreador ou julgamento F2/F3. CI da etapa 2 aprovada
em ambos sistemas (48784119947). Novos testes cobrem os três slots,
movimento coletivo/local, lupa, persistência e remoção independente.
CI e reteste físico da etapa 3 pendentes.

### Cadastro automático da resolução mestre Qt

Relato: projeto vazio em câmera 640 × 480 exigia salvar ROIs antes de
calibrar presença/contorno. O primeiro frame conectado, carregamento de
projeto vazio com câmera ativa e entrada em configurações/calibração
inicializam a base pela dimensão real do snapshot; primeira foto de
presença explicitamente salva também pode iniciar a base offline.
Gravação atômica somente da resolução ausente e timestamp do projeto;
rascunho e baseline atualizados após sucesso. Sem reconfigurar a câmera
ativa ou criar ROIs. Próxima conexão usa a base cadastrada. Resolução
existente nunca sobrescrita; incompatibilidade sinalizada e geometria
legada sem base comprovada não recebe dimensão arbitrária. A foto
principal isolada permanece apenas apresentação. Nenhum I/O repetido
por frame após cadastro. CI das três etapas anteriores aprovada em
Windows/Linux (48784625217 para etapa 3); novos testes/validação física
pendentes.

### Editor compacto de contorno e captura óptica

A tela Desenhar placa usa a mesma linguagem visual de Selecionar LEDs:
canvas principal, toolbar vetorial de fotos e desenho, lupa, um botão
Salvar e ajustes angulares avançados recolhidos. Clique/arraste no
vértice seleciona o ponto em distância de tela; arraste fora dos pontos
move o conjunto. Enter fecha, Ctrl+A seleciona todos, Ctrl+S salva;
setas, roda e pan permanecem. Não muda geometria persistida nem algoritmo.
Configurar referência agora seleciona o slot e solicita snapshot atual
do serviço canônico no clique, deslocando a área rolável até o recorte.
Se a câmera não responde, limpa o snapshot anterior e bloqueia gravação
até nova fonte válida. Abrir original salvo é ação separada; editar
recorte utiliza a fonte efetivamente selecionada, nunca a substitui
silenciosamente pelo original antigo. Sem novo timer/worker.
CI anterior da resolução mestre aprovada (48786710406); reteste visual
e novos testes pendentes.

### Editor compartilhado de referências e gestos do contorno

Configurar referência abre página interna baseada diretamente em RoiPage,
sem painel de recorte na galeria. Captura atual, importação e original
salvo são fontes explícitas; a página usa as mesmas ferramentas, lupa,
zoom, arraste, rotação e desenho do editor Selecionar LEDs. Uma única
máscara é exigida ao salvar, sem alterar as ROIs produtivas. Tudo? permite
mudar o escopo isoladamente ou junto à substituição em uma publicação
atômica usando o armazenamento canônico. Voltar/ESC descarta o rascunho.
No contorno, Backspace/Delete/Ctrl+Z removem o último ponto aberto;
fechamento somente por clique no primeiro vértice, sem Enter ou mudança
de ferramenta. Seleção direta e setas permanecem para o polígono fechado.
CI anterior aprovada em Windows/Linux (48795624444); nova CI e reteste
físico pendentes. Sem mudança de algoritmos.

### F2 — apresentação de operador e restauração de projeto

Entrada F2 prepara automaticamente a sessão pelo mesmo host canônico,
lendo análise automática/rastreamento das configurações, sem botões de
início/fim/Enter ou histórico na tela. Enter mantém a cadeia de dispatch
e seus guards; Voltar encerra após o worker em curso. Painel esquerdo
com faixa cinza/verde/vermelha, veredito, estado físico, tempo, contadores
canônicos e evidência NG; painel direito com frame real congelado.
O port publica a trava física existente (waiting_removal) para manter
resultado até retirada confirmada, sem mudar gate, temporização ou
contagem. A confirmação e os logs continuam segregados em
qt_f2_validation: alteração visual não autoriza produção industrial.
Na inicialização Qt o projeto ativo é restaurado sem escrita; seleção
explícita registra projeto ativo e espelho canônico atomicamente.
Galeria consulta dados salvos mesmo com rascunho de ROIs alterado,
mas gravações continuam exigindo geometria compatível. Não há mudança
de diretório ou migração/destruição de calibração; configuração ainda
depende do arquivo e fotos locais. Se houve perda física, requer
diagnóstico do computador, não se afirma recuperação. CI anterior
(48798681317) aprovada; novos testes/validação física pendentes.

### F2 — painel semafórico de superfície inteira

A cor do resultado deixa a faixa superior e passa a preencher o painel
esquerdo inteiro: cinza no aguardo, verde no OK e vermelho no NG.
O texto central cresce proporcionalmente à largura da tela; sem foto NG,
ocupa a área livre. Na reprovação, evidência e resultado dividem o espaço
mantendo o fundo vermelho e os dados auxiliares legíveis em branco.
O painel direito e o snapshot não recebem coloração adicional. A cor
muda apenas pelos eventos de apresentação existentes e permanece durante
a trava física no automático; sem timer, animação, pisca ou alteração
de ciclo, registro, calibração ou algoritmo. Teste de regressão inspeciona
pixels reais do fundo em três posições, evidência, contadores e retorno
ao aguardo após retirada. CI Qt anterior aprovada nos dois sistemas
(48805388734); novo gate e validação visual física pendentes.

### Identidade rubra ODIN - LED

Tema Qt inspirado na referência visual de Tron: Ares: superfícies preto
avermelhadas, gradientes rubros, bordas, ícones e cabeçalho em vermelho
incandescente, texto de alto contraste. Mantém dimensões, layout e
interações; apenas cores da apresentação. As cores semânticas de
julgamento (cinza/verde/vermelho), máscaras, alertas, pontos de seleção
e réguas de precisão não são substituídas pelo tema. Sem alteração no
Tk/F3 legado, pixels de câmera, algoritmos ou persistência. Teste verifica
a paleta, ícone real renderizado e as cores semafóricas preservadas.
CI anterior do painel F2 aprovada em Windows/Linux (48807468190).
Novo gate e validação visual no equipamento pendentes.

### Debug técnico, log de produção e retenção de fotografias NG

Painéis distintos no dashboard Qt com cópia independente. O log F2 usa
o ProductionLogRepository existente (1.000 registros/arquivo e 10
arquivos, visualização das últimas dez inspeções); eventos do port
publicam o registro persistido e debug do mesmo despacho concluído,
sem sondagem ou reclassificação. Análise manual atualiza debug e informa
no painel que não constitui ciclo produtivo. Os logs e fotos Qt seguem
segregados em data/logs/qt_f2_validation; histórico lido sem escrita
na inicialização. A opção existente de salvamento NG habilita evidência
da engenharia e F2 Qt, no mesmo ResultRepository por janela. Fila
limitada e worker existentes; a publicação JPEG usa arquivo temporário
e, após sucesso, remove somente JPEGs automáticos mais antigos acima
de 200, ordenados pelo timestamp do nome. A mesma retenção vale para
o diretório NG canônico legado; fotos manuais, calibrações e F3 não são
migradas. Sem criação de outro logger, scheduler ou regra de julgamento.
O fechamento Qt aguarda fila vazia para não perder evidência pendente.
CI do tema anterior aprovada em Windows/Linux (48824277351); novos testes
e validação física pendentes.

### Contadores visíveis F2 por turno e relógio local

A projeção de contadores no painel F2 é derivada exclusivamente dos
despachos concluídos, com timestamp do registro canônico. Troca de turno
zera apenas essa projeção; contadores do host, log, evidência e latch de
retirada permanecem intactos. Uma análise que termina na troca pertence
ao turno de conclusão, e eventos tardios do turno anterior não contaminam
o novo. Configurações de produção permitem três inícios em ordem circular.
Defaults 06:45, 16:33 e 00:00 (terceiro provisório, horário real não informado).
Uma única QTimer de 1 s atualiza data/hora local nas duas telas, inclusive
offline, e a projeção; sem executar visão ou I/O. Reinício/nova configuração
recupera contagem dos registros retidos na pasta de validação. A recuperação
não inclui registros que já tenham sido rotacionados ou cuja escrita falhou.
Não modifica a classificação nem o histórico original. CI anterior aprovada
em Windows/Linux (48826121398); novo gate e reteste físico pendentes.

### Inicialização automática Qt F2

Por solicitação do usuário, Windows/Linux habilitam as preferências
canônicas de análise automática e rastreamento F2 em cada inicialização,
gravando somente esses dois campos se necessário. Restauram o projeto
ativo salvo (não escolhem arbitrariamente pelo índice da lista) e
iniciam a descoberta de câmera existente. Linux agora prioriza índice 0
quando validado, ou a única câmera não zero; múltiplas câmeras sem índice
0 ainda exigem escolha para evitar usar fonte ambígua. Windows conserva
prioridade explícita de índice 0. Após primeiro frame conectado e válido,
a entrada em F2 é automática uma única vez, se existe projeto restaurado.
Sem projeto, permanece dashboard. Cancelamento de câmera ou navegação
para outra tela cancela entrada automática; retornar à parametrização
não reabre F2. Usa os guards existentes de resolução, referências,
presença e rastreamento; configuração incompleta não permite julgamento.
Não modifica motor, ciclo, F3, entrada padrão Tk ou registros segregados.
CI anterior aprovada Windows/Linux (48827156997); novos testes e
validação física pendentes.

### Splash de inicialização ODIN - LED

HUD vetorial adaptado de test_rede_neural/src/ui/boot_splash.py
(revisão a0d1d78), usando PySide6, marca LED e paleta rubra.
Janela compacta sem moldura, centralizada no monitor, radar e progresso
segmentado de etapas reais: interface, projeto/automações F2, histórico
do turno e abertura. Não simula preparação de redes neurais AOI.
A entrada --qt importa a splash antes de MainWindow; a entrada Tk padrão
não muda. As etapas de abertura são chamadas uma vez no event loop;
a pintura é feita antes de cada etapa síncrona, que pode interromper
brevemente a animação. Sem sleep, novo worker ou atraso mínimo. O timer
decorativo termina ao liberar a interface ou falhar. A câmera e o F2
continuam com o fluxo automático anterior, após a exibição da janela;
seleção manual e erros continuam acessíveis. Progresso 100% significa
interface pronta, não câmera ou calibração validada. A mudança pontual
em main.py limita-se ao import da entrada Qt, necessária para exibir a
splash antes das importações pesadas; não promove Qt a entrada padrão.
CI anterior aprovada em Windows/Linux (48828431202).
Testes de renderização, sequência única e transição adicionados.

### Identidade nativa e atalhos ODIN-LED

Reutiliza exatamente o vetor mark do ODIN-AOI (mesmos vértices e traços),
com a cor rubra já definida no tema Qt. A mesma marca aparece na splash,
janela e identidade da aplicação; título nativo ODIN - LED com subtítulo.
AppUserModelID exclusivo ODIN.LED.Inspection no Windows antes de criar
QApplication; nome desktop odin-led no Linux. Exportação local ICO
multirresolução/PNG baseada no vetor, sem asset externo ou dependência nova.
Após atualizar, execute no ambiente virtual do projeto:

```sh
python -m src.ui.qt.desktop_shortcut
```

Windows: cria/atualiza ODIN - LED.lnk na área de trabalho real do usuário
via WScript.Shell, apontando para pythonw.exe e main.py --qt, com diretório
de trabalho e ICO corretos. Linux: cria odin-led.desktop na área de
trabalho e no menu local, apontando para o Python do ambiente atual,
com PNG. Alguns desktops Linux exigem permitir lançamento do atalho.
Ícones gerados em data/desktop (ignorado pelo Git). Sem alteração do
launcher Tk existente ou da entrada padrão, sem execução automática
ao ligar o computador. CI anterior da splash aprovada em ambos os
sistemas (48829138597); testes de exportação e contratos de atalhos
adicionados, instalação real nos desktops ainda a validar.

### Atalho Windows em ambiente corporativo restrito

Relato físico: PowerShell Constrained Language Mode rejeita
New-Object -ComObject WScript.Shell (CannotCreateComTypeConstrainedLanguage).
A exportação do ICO ocorre antes da tentativa COM. Em caso de falha do
PowerShell, o instalador preserva o ICO, informa a falha e os campos para
criação manual pelo assistente nativo do Explorer, com código de saída 1,
sem traceback ou nova tentativa de automação. Não altera política de
segurança nem requer privilégios. Teste simula a restrição e verifica
que o ICO permanece disponível. A CI anterior passou no Linux e falhou
no Windows apenas no teste de escape de caminho do launcher Linux;
corrigida a expectativa multiplataforma, mantida a serialização.
Instalação manual e novo gate ainda pendentes.

### Splash até a primeira iteração F2

Substitui a transição anterior: splash permanece sobre a janela oculta
durante descoberta/handoff da câmera, estabilização e primeiro frame
válido. A entrada F2 automática usa a mesma sessão e o mesmo worker:
o primeiro frame válido já é submetido, e a apresentação só é liberada
após retorno da primeira iteração ativa, com seus eventos aplicados.
Sem projeto, libera dashboard após câmera válida. Seleção manual,
falha de câmera/preparação ou ausência de pré-requisitos libera a
interface correspondente sem indicar 100%. Limite de segurança de
45 s por fase assíncrona revela os controles existentes sem cancelar
driver bloqueado nem abrir outra captura. Usa sinais existentes e
sinais explícitos de readiness; reaproveita o timer decorativo,
desconectado ao concluir. Sem polling adicional de câmera, nova
thread, sleep, alterações de calibração, classificação ou ciclo.
A primeira iteração é normal e pode registrar um resultado se a placa
já estiver energizada; o resultado é exibido quando a janela abrir.
CI anterior Linux aprovada, Windows falhou na assertiva de permissão
POSIX do teste de atalho Linux; corrigida somente a checagem dependente
de plataforma. Novo gate e validação física pendentes.

### Configurações Câmera e Modo produção — organização responsiva

Câmera: preview separado dos controles, ações fixas, grupos de luz,
cor e foco/posição, sliders de arraste com leitura numérica e precisão
anterior de duas casas (FPS inteiro). Modo produção: automação,
evidências e turnos em cartões; layout muda de coluna dupla para
vertical conforme largura. Sem alterar regras/limites de produção.
Sliders não chamam driver por movimento. Aplicar e verificar envia
ajustes pelo controlador/worker existente. Indicação distingue
desconhecido, não suportado e leitura confirmada. Um get() zero sozinho
não comprova suporte; zero sem evidência anterior de mudança permanece
ambíguo mesmo após set(). set() positivo sem readback correspondente não
autoriza salvar uma alteração ao vivo. Recusa de valor não comprova
ausência de suporte, permite tentar outro valor ou restaurar. Ajustes
pendentes bloqueiam edição e gravação; restauração usa baseline
existente. Preferências offline continuam explícitas e não verificadas.
Faixas são limites do ODIN, não capacidades UVC enumeradas; confirmação
física e faixas reais dependem da câmera/backend. Sem sondagem invasiva,
novo timer/worker, dependência ou mudança no motor F2/F3.
CI Qt anterior aprovada em ambos sistemas (48832384350). Testes de
slider, readback falso, bloqueio de gravação e restauração adicionados.

### Turnos por slider e caixas de seleção rubras

Cada início de turno usa ShiftTimeEditor (0–1439 minutos, passo de
um minuto, teclado e digitação HH:mm sincronizados). Campo inválido
bloqueia gravação antes da confirmação. O repositório e a validação
da ordem dos turnos permanecem canônicos; nenhuma gravação durante
o arraste ou digitação. Estilo comum settingsSlider para câmera e
turnos; caixas de seleção Qt usam indicadores rubros com marca
vetorial clara, estados desmarcado, marcado, parcial e desabilitado.
SVGs locais, sem fonte ou dependência adicional; não afeta Tk/F3,
ciclo, calibração ou cores semânticas do painel de inspeção.
CI anterior Qt aprovada Windows/Linux (48834141383); novos testes
de digitação, precisão, persistência e renderização pendentes.

### Salvamento direto de LEDs e entrada F2 com câmera ativa

Relato físico Ubuntu 24.04: F2 sem LEDs, após edição aviso de câmera
não iniciada apesar de captura visível. O editor antes aplicava somente
ao rascunho, e open_f2 podia chamar resume_live(), limpar _frame e
falhar no guard do cache de apresentação. Salvar neste projeto agora
valida e grava a geometria explicitamente pelo repositório canônico,
sem alterar a sessão antes da publicação; exige projeto carregado e
resolução compatível. Preserva referências, contorno e matrizes F2
conhecidas na mesma base, e mantém bloqueio de metadados desconhecidos.
Não confunde máscaras ocultas no dashboard com lista vazia do editor.
F2 consulta o snapshot do serviço canônico; se a câmera está iniciada
mas ainda não entregou frame válido, aguarda o próximo sinal existente
e tenta a preparação uma vez. Câmera parada e parâmetros incompletos
continuam bloqueando julgamento. Sem novo timer, thread, captura ou
regra de classificação. Testes de persistência, rollback e entrada
após resume_live adicionados. Reteste físico pendente.

### Latência de abertura/parada Linux — relato físico 11/12/2026

Ubuntu 24.04: abertura e parada acima de 60 s, sem tempos por etapa
medidos. Encontradas três causas potenciais: descoberta pode iniciar
outro índice imediatamente após publicar a prévia; serviço Linux
prioriza GStreamer apesar de prévia V4L2 válida; parar podia chamar
release concorrente com read após join curto. Qt Linux agora usa
gate de escolha existente (automático 0, ou continua busca para
confirmar dispositivo não zero), prioriza V4L2 comprovado e mantém
GStreamer fallback com validação exata 640×480. Parada Qt Linux aguarda
o proprietário liberar em finally, no executor existente, sem
release concorrente ou falsa confirmação. Probe de resolução também
respeita cancelamento. Status mostra etapa do driver e duração durante
abertura/parada; não é timeout artificial nem garantia de latência.
Sem mudança no fluxo Tk/Windows, nas regras F2/F3 ou nos parâmetros
de calibração. Driver bloqueado pode ainda impedir liberação; reteste
físico e tempos são necessários antes de nova alteração de algoritmo.

### Continuidade F2 após interrupção de câmera — 11/12/2026

Relato Linux: tela piscou e o rastreamento/automático só retornou após
reabrir. O consumidor Qt encerrava a sessão F2 em qualquer snapshot não
conectado, inclusive durante estabilização/reconexão do serviço. A sessão
permanece ativa; frames ausentes ou incompatíveis não são julgados. A
retomada usa o mesmo host no pool existente e invalida apenas pose e
evidências temporais parciais, preservando contadores, histórico e a trava
da placa já julgada até retirada física confirmada. O worker de captura
Qt/Linux tenta novamente após exceção inesperada, com release pelo mesmo
proprietário e espera limitada, sem abrir dispositivo em paralelo. Ausência
de novos frames por 2 s é sinalizada; driver bloqueado indefinidamente não
é forçado a liberar em outra thread. Erros fatais de calibração/inspeção
continuam explícitos. Sem promoção da validação Qt a produção industrial.
Testes de regressão adicionados; CI e reteste físico pendentes.

### F2 — memória visual do último resultado

O painel esquerdo Qt utiliza cinza somente antes da primeira inspeção
da sessão. Resultado atual mantém verde/vermelho fortes e a evidência NG
até retirada confirmada. Após o retorno ao aguardo, durante processamento
ou interrupção, exibe verde escuro (#14532D) ou vermelho escuro (#7F1D1D)
do F2 legado, com rótulo explícito RESULTADO ANTERIOR: APROVADO/REPROVADO.
A memória pertence exclusivamente à apresentação, reinicia em nova sessão
e não substitui a trava física, contadores ou julgamento. Sem nova leitura
de disco, timer, thread ou mudança no runtime. Testes verificam pixels,
rótulo, espera manual/automática, recuperação e troca de sessão.

### Condições de liberação

- [ ] Gate Qt sem skips em ambos os sistemas.
- [ ] Resolver ou diagnosticar as falhas de regressão legadas sem afrouxar
  assertivas nem alterar algoritmos F3 apenas para obter CI verde.
- [ ] Teste físico com projeto/câmera: OK, NG, Enter, presença, tracking em
  0/90/180/270 graus, perda de pose/HOLD, retirada/rearme, reconexão e
  ausência de contagem duplicada; comparar Tk e Qt no mesmo equipamento.
- [ ] Medir latência do ciclo (p50/p95), FPS e estabilidade em sessão
  representativa; verificar ausência de fila e congelamento da interface.
- [ ] Confirmar escopo F3: não migrado para Qt. Preservar seu acesso legado.
- [ ] Paridade de controles especializados, ajustes de câmera ao vivo,
  gerenciamento de projetos calibrados, registros e fotos NG industriais.
- [ ] Somente depois de validação e autorização explícita, promover a entrada
  Qt e remover caminhos efetivamente substituídos.

**Decisão atual:** preservar o seletor de runtime de `main.py` e a entrada padrão Tkinter, não excluir Tkinter nem liberar
logs produtivos Qt. A entrada padrão continua `python main.py`; a candidata
continua `python main.py --qt`. Não executar ambas simultaneamente.
Nenhum algoritmo F2/F3 é alterado pela auditoria.
