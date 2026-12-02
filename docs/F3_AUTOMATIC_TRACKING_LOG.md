# F3 — Diário de engenharia do rastreamento automático

Este arquivo preserva o histórico técnico do **Rastreamento Automático de Objetos
do Display F3**: hipóteses, tentativas, regressões, correções, decisões que
funcionaram, caminhos abandonados e pendências.

O objetivo é impedir que uma conversa nova, um agente novo ou uma refatoração
futura volte a repetir uma estratégia já testada sem considerar o que aconteceu.

> Este documento é histórico e operacional. As decisões arquiteturais normativas
> continuam em docs/DECISIONS.md e têm precedência. Os resultados de testes
> físicos continuam em docs/F3_PHYSICAL_VALIDATION_LOG.md.

## 1. Estado de referência deste documento

- Branch: display.
- Snapshot inicial deste diário: commit
  e9376a93b097d50bbafadb37d42e124e08b58464.
- Data de consolidação: 30/09/2026.
- Plataformas alvo: Windows e Linux desktop.
- Raspberry Pi não é plataforma produtiva.
- O tracking continua sendo **opt-in**.
- Contexto de trabalho atual informado pelo usuário em 30/09/2026:
  **Rastreamento automático do Display F3 DESATIVADO**.
- Enquanto este contexto não for alterado explicitamente pelo usuário, novos
  testes físicos desta rodada devem ser interpretados como **tracking OFF**.
- Não reativar o tracking apenas para "ajudar" um teste do caminho sem tracking.
  Comparações ON/OFF devem ser intencionais e registradas.

Esse estado de trabalho não transforma OFF em default permanente do produto.
Quando o usuário mudar o modo, registrar a mudança neste diário.

---

## 2. Onde o rastreamento existe hoje

### 2.1 Configuração persistida

O sidecar do tracking é:

- arquivo: odin_display_tracking.json;
- schema atual: 2;
- flag: display_f3_object_tracking_enabled;
- store: F3TrackingConfigStore;
- dados por projeto: contorno canônico da placa/filtro.

A flag persistida é a autoridade final do toggle. O runtime mantém cache, mas
tracking_enabled() resincroniza o estado em memória quando o arquivo muda.

Alterar o toggle chama set_tracking_enabled(), persiste a flag e executa reset
completo do runtime de tracking.

### 2.2 UI atual

A configuração aparece em Projeto Display como:

- RASTREAMENTO AUTOMÁTICO DE OBJETOS • DISPLAY F3;
- Ativar rastreamento automático de objetos.

A descrição atual é baseada em:

~~~text
CONTORNO + SEGMENTOS LUMINOSOS
~~~

O contorno salvo em **Placa + Máscaras** limita a região de busca. Quando o
tracking está ligado, o runtime pode usar referências estruturais para localizar
a placa/filtro e os segmentos que o CHECK espera ACESOS para refinar a pose.

O nome do módulo display_f3_tracking_orientation_ui.py é histórico. O produto
não possui mais banco angular produtivo.

### 2.3 Proprietários canônicos envolvidos

~~~text
F3RuntimeCoordinator
  └─ F3HeavyVisionExecutor
       └─ job HIGH de tracking/análise

F3RuntimeAuthorities
  ├─ F3TrackingAuthority
  │    └─ F3DisplayObjectTracker
  ├─ F3PresenceAuthority
  ├─ F3PowerAuthority
  ├─ F3CheckAnalyzerAuthority
  │    └─ F3TrackedRawCheckAnalyzer
  │         └─ F3StrictMaskConformityAnalyzer
  └─ F3StateMachineAuthority
       └─ DisplayCheckSequenceRuntime
~~~

Responsabilidades:

- tracking: somente pose/geometria e evidência espacial;
- presença: decide se há placa/suporte vazio;
- energia: decide se o display possui energia e se há autoridade espacial;
- analyzer: decide conformidade das máscaras;
- state machine: avança CHECKS e contabiliza resultado;
- preview: apresenta o frame atual da câmera, não o frame antigo de um worker.

Tracking **não é** autoridade de OK/NG.

---

## 3. Contrato quando o tracking está DESATIVADO

Este é o modo em uso na rodada atual.

Quando tracking_enabled() retorna False:

- a camada opt-in do object tracking delega para a cadeia anterior do F3;
- não aplica alinhamento, warp ou reprojeção controlados pelo object tracking;
- não exige LOCK do object tracking para executar o caminho normal;
- align_frame_for_f3() devolve o frame original e nenhum resultado de tracking;
- o wrapper de preview não substitui o comportamento normal pelo preview
  rastreado;
- os guards específicos de tracking não devem bloquear a sequência;
- presença, energia, análise automática, sequência, rearme, DEBUG e câmera
  continuam existindo em seus proprietários normais;
- desde D-031, a conformidade semântica permanece estrita também com tracking
  desligado.

Regra crítica da rodada atual:

~~~text
TRACKING OFF
  ↓
sem autoridade geométrica do object tracking
  ↓
análise F3 normal
  ↓
F3StrictMaskConformityAnalyzer
  ↓
uma máscara ativa divergente impede OK
~~~

Portanto, desligar tracking não pode voltar a permitir aprovação de um CHECK
com um segmento esperado ACESO permanentemente apagado.

### Limitação física esperada com tracking OFF

Sem reprojeção dinâmica do object tracking, a geometria produtiva depende muito
mais de a placa/display permanecer próximo da posição ensinada/configurada.

Isso não é um bug por si só. É a diferença entre os dois modos.

Antes de "corrigir" deslocamentos observados com tracking OFF, confirmar se o
requisito é:

1. manter a peça fisicamente repetível no suporte; ou
2. voltar a usar tracking para tolerar variação de posição.

Não misturar os dois objetivos silenciosamente.

---

## 4. Contrato quando o tracking está ATIVADO

Resumo do caminho aceito atual:

~~~text
frame RAW latest-frame
  ↓
localização estrutural da placa/filtro
  ├─ referência do CHECK atual, quando útil
  ├─ BOARD_OFF como âncora estrutural
  ├─ ORB/template
  └─ AKAZE somente como fallback lazy
  ↓
LOCK estrutural
  ↓
buscar emissão somente dentro da região do filtro
  ↓
associar landmarks aos IDs que o CHECK espera ON
  ↓
refino/validação luminosa conservadora
  ↓
reprojetar geometria canônica das máscaras no frame RAW
  ↓
F3StrictMaskConformityAnalyzer
  ↓
F3PowerAuthority + gates de frescor/energia
  ↓
DisplayCheckSequenceRuntime
~~~

A imagem visível continua sendo camera_frame_atual. O frame usado por um worker
pesado não vira autoridade visual quando o worker termina.

---

## 5. Invariantes que NÃO devem ser quebrados

1. **Tracking localiza; analyzer julga.**
   Detectar luz para alinhar não equivale a aprovar o CHECK.

2. **Uma única máscara divergente bloqueia OK.**
   D-031 vale com tracking ON e OFF.

3. **OFF não é landmark de pose.**
   Segmentos apagados não são procurados para alinhar o grid.

4. **Reflexo não é segmento.**
   Emissão usada como landmark precisa de suporte geométrico do ID esperado.

5. **Resultado stale não decide.**
   Lock antigo, Future antigo ou resultado de outro CHECK/projeto não pode
   participar de decisão atual.

6. **EMPTY vence pose residual.**
   Suporte vazio confirmado invalida o ciclo mesmo que exista geometria antiga.

7. **Nova placa nunca herda pose da placa anterior.**
   Referências/calibração podem permanecer em cache; matriz/pose não.

8. **Preview é latest-frame-wins.**
   Não renderizar o frame antigo do worker como se fosse câmera ao vivo.

9. **Um executor pesado.**
   Não criar nova thread/scheduler/fila para "acelerar" tracking.

10. **Não existe banco angular 90°/180°/270°.**
    A geometria produtiva é canônica.

11. **Configuração aberta pausa o tracking pesado.**
    A câmera continua viva; o object tracking não deve disputar CPU com o editor.

12. **H1 não deve fabricar NG antes de existir referencial válido.**
    A regra de entrada do primeiro CHECK continua separada da correção D-031.

13. **Câmera + máscara + visor são um único espelho visual com tracking ON.**
    A cor visual não depende de gate de energia, presença, alinhamento produtivo,
    OK/NG ou avanço. Segmento físico detectado como emitindo no frame visível
    precisa ficar verde na máscara e no visor no mesmo repaint. A decisão
    produtiva continua separada. Esta regra é D-032 e não deve ser revertida
    para o comportamento antigo de "verde somente após power gate".

---

## 6. Linha do tempo das tentativas e aprendizados

### 18/09/2026 — Primeira engine isolada de object tracking

Principais commits:

- 13530ee59361 — Add isolated F3 object tracking engine;
- 670da136c6e4 — Add F3 orientation tracking configuration UI;
- d094e6824bf0 — Keep F3 tracking aligned through full auto-check cycle;
- 1ee51adb3664 — Apply F3 orientation mask corrections to aligned analysis;
- 501547c2c2bc — Cache ready F3 tracker between configuration changes;
- c92dc33f2286 — Cache F3 tracking configuration reads;
- 3f12881a3039 — Pause F3 tracking while configuration window is open;
- b503ab2f7970 — Keep F3 live camera raw while tracking analyzes aligned frame.

#### Estratégia tentada

- criar engine de tracking isolada do F2;
- manter a câmera visível RAW;
- usar frame alinhado apenas para análise;
- adicionar configuração de orientações/rotações;
- cachear configuração e tracker para reduzir custo.

#### O que ficou válido

- isolamento F2/F3;
- câmera ao vivo não deve ser substituída por frame alinhado;
- configuração aberta pausa tracking pesado;
- cache precisa ser invalidado somente quando configuração muda.

#### O que foi abandonado

O banco de orientações/rotações 90°/180°/270° foi posteriormente removido.
Não reconstruir essa abordagem sem nova decisão arquitetural explícita.

---

### 21/09/2026 — Banco estrutural, pose, fallback e autoridade final

Principais commits:

- c3ca73cf8078 — Estimate F3 reference pose from drawn board and masks;
- fdf294fd3609 — Build F3 tracking bank from mask, board-off and CHECK geometries;
- ea48935678fa — Use every calibrated F3 photo in ORB tracking bank;
- a026b741931d — Project F3 tracked board and masks onto live camera;
- b19348568cc7 — Use only explicitly drawn masks as F3 pose anchors;
- 6946f0aede1e — Analyze each F3 CHECK in its tracked reference geometry;
- de682d869781 — Disambiguate F3 board rotation with mask anchors;
- 11936d0b84e5 — Guard F3 tracking cycle until H1 is physically powered;
- 6c064f842829 — Install final F3 tracking authority on the live app instance;
- 89b71d0316f8 / 588e2efd27d2 / c36d014872d0 —
  edge-template fallback quando ORB é insuficiente;
- 92449bff5148 — sincronização do runtime com o checkbox persistido;
- b4b02e8d7769 — fresh same-CHECK power evidence;
- 04238bc5de0c / 6157f76b5eb3 — continuidade/histerese de lock.

#### Problemas encontrados

- ORB pode ficar pobre em superfícies escuras ou pouco texturizadas;
- a rotação podia ficar ambígua;
- checkbox persistido e cache em memória podiam divergir;
- um lock antigo podia sobreviver tempo demais;
- análise não podia avançar H1 sem evidência física compatível.

#### Soluções que permaneceram

- múltiplas referências estruturais podem ajudar a recuperar pose;
- template/edge e AKAZE são fallback, não segunda autoridade;
- estado persistido do toggle é final;
- evidência precisa ser atual e do CHECK correto;
- lock mantido/stale não possui mesma autoridade que lock atual.

---

### 21/09/2026 — Geometria canônica e visor

Principais commits:

- 2911a7945f90 — Keep canonical mask shapes across F3 checks and live overlays;
- 6dc6d956b96c — Preserve canonical mask shapes through F3 orientation tracking;
- e2a623857263 — Restore semantic mask ROIs in tracked F3 live preview;
- dd3d893415b8 / f7b382d954a5 — visor 88:88 guiado pelos estados das máscaras.

#### Aprendizado

Tracking não pode deformar o tipo da máscara:

- segmento continua segmento;
- círculo continua círculo;
- polígono preserva topologia.

A geometria transformada é derivada do modelo canônico.

---

### 24/09/2026 — Recuperação por CHECK atual e BOARD_OFF

Principais commits:

- 7a2480d8ffe8 — Recover F3 tracking from current check without LED content;
- 9ad93345a7a7 — Keep tracked F3 preview on effective mask authority;
- 176ae7acb3ef — Recover F3 tracking from board-off structural reference;
- 3710254893b7 — Make F3 tracking robust to motion and illumination.

#### Regra importante

A foto do CHECK atual ou BOARD_OFF pode ajudar a recuperar **pose estrutural**,
mas o conteúdo dos segmentos não pode ser usado como prova automática de
ON/OFF/OK/NG.

As ROIs luminosas são excluídas da parte estrutural usada para pose sempre que
necessário.

---

### 25/09/2026 — Tracking assíncrono e responsividade

Principais commits:

- 52d418eff135 — Offload live F3 tracking from Tk thread;
- 7f106ccf4a93 — Test asynchronous live F3 tracking;
- cc7491c90299 / 7827a9c06129 — ownership/lifecycle assíncrono;
- 942fb9608d28 — Keep F3 preview live during asynchronous tracking;
- 3c1657419d71 — Reject stale F3 tracking decisions safely;
- d98fcaa2c17c — Keep F3 preview responsive during semantic analysis.

#### Erro evitado

Executar ORB/AKAZE/reacquisition no Tk congela ou atrasa a interface.

#### Contrato consolidado

- trabalho pesado vai ao F3HeavyVisionExecutor;
- no máximo um trabalho pesado ativo;
- latest-frame-wins;
- resultados de geração/frame antigos são descartados;
- widgets Tk nunca são atualizados pelo worker;
- câmera continua atual mesmo se tracking estiver calculando frame anterior.

Não resolver lentidão criando threads paralelas adicionais.

---

### 28/09/2026 — Tracking guiado por segmentos luminosos

Principais commits:

- 65cedfc36b62 — Add luminous segment guided F3 tracking;
- a062592b4e28 — Restrict luminous tracking to filter ROI;
- adce29ea5f53 — Align F3 checks from luminous segment geometry;
- 71d5457beb50 — Bind luminous evidence to analyzed frame token;
- 5068f74e05b6 — Gate H1 mask judgment on first expected ON;
- a3a828aecf28 — Instrument luminous alignment failures;
- a3e1c270b0c8 — Recover H1 alignment from merged luminous segments;
- 0f05f54e5b73 — Keep semantic analysis on tracking snapshot.

#### Objetivo

O filtro preto é bom localizador grosseiro, mas o grid de segmentos pode se
deslocar dentro dele. Por isso os segmentos esperados ON passaram a participar do
alinhamento fino.

#### Problemas encontrados

- contornos luminosos podem se fundir por blooming;
- evidência de frame diferente do frame analisado cria incoerência;
- H1 não pode pintar/julgar máscaras antes de existir pelo menos um ON esperado
  realmente reconhecido;
- usar luz fora da ROI do filtro produz falsos landmarks.

#### Soluções aceitas

- restringir busca à ROI do filtro;
- preservar token de frame/geometria;
- particionar emissão localmente quando segmentos estão fundidos;
- somente IDs esperados ON podem fornecer landmarks;
- classificação semântica continua separada.

---

### 28/09/2026 — Remoção do banco angular

Principais commits:

- 6c2b40312cf4 — Simplify F3 tracking to contour and luminous segments;
- 437a1dd0c37a — Purge legacy F3 rotation assets.

Decisão: D-023.

#### O que foi removido

- slots 90°/180°/270°;
- fotos angulares gerenciadas;
- geometrias paralelas por orientação;
- prioridade especial de referências angulares.

O schema 2 migra payloads antigos e remove display_tracking_orientations.

#### Por que não voltar

Esse modelo multiplicava:

- calibração;
- fotos;
- máscaras;
- contornos;
- persistência;
- caminhos de decisão.

O problema é melhor representado por uma geometria canônica + pose em runtime.

---

### 28/09/2026 — Regressões visuais e saltos de pose

Principais commits:

- c26074cc9806 — Restore classic F3 mask presentation;
- 2747bc7ccd94 — Prevent abrupt 90 degree F3 tracking flips;
- c566580c70d1 — Make rotation guard compatible with tracking test doubles.

#### Aprendizado

Uma correção de pose que melhora score local não pode impor salto angular grande
no grid inteiro. O tracking precisa respeitar continuidade e limites físicos.

---

### 29/09/2026 — Refinamento fino por poucos segmentos: tentativa, regressão e hardening

Principais commits:

- f5e5f72038b0 — Refine F3 tracking with segment-centric alignment;
- 2699f908a381 — Harden three-segment F3 fine tracking;
- bf589e2600c7 — Restore stable F3 tracking after refinement regression;
- 57add1ed667f — Refine F3 tracking with ID-anchored luminous segments;
- 58c40ab9be1f — Harden luminous tracking against off-state reflections;
- dc22024e6acc — Fix luminous alignment power deadlock;
- 145b5f45cc33 — Harden fine segment alignment geometry;
- e0b588746446 — Reject inconsistent luminous anchor vectors;
- c605db2e11c2 — Report filtered luminous anchors accurately;
- ef3f80897a11 — Treat verified structural pose as aligned.

#### Falhas reais/observadas que motivaram a sequência

1. poucos segmentos concentrados podiam tentar girar ou deformar o grid;
2. reflexos com display desligado podiam parecer emissão;
3. landmarks diferentes podiam pedir vetores de correção incompatíveis;
4. uma pose visualmente correta podia ser rejeitada porque não produzia
   "ganho" geométrico adicional;
5. o próprio gate de energia podia impedir o refinamento necessário para provar
   que o display estava ligado.

#### Regras derivadas

- landmarks precisam ter ID e suporte espacial;
- anchors concentrados podem corrigir translação, mas não devem ganhar liberdade
  de rotação/escala sem distribuição suficiente;
- vetores inconsistentes são descartados;
- OFF confirmado com autoridade espacial veta promoção luminosa por reflexo;
- melhorar numericamente não basta se o residual final continua alto;
- uma matriz que já está correta pode ser confirmada sem movimento adicional.

---

### D-025 — Homografia do filtro + registro do H1 inteiro

Principais commits:

- 2247d3695ff7 — documentação inicial;
- c93831e224c0 — experimento isolado;
- b97ecab376e3 — visualização no DEBUG técnico;
- fd0637590952 — reutilização do lock estrutural;
- eed6f3bf31b4 — preservar homografia base quando ECC piora;
- c7d203940655 — diagnóstico de fallback.

**Status atual: Proposed / experimental. Não é autoridade produtiva.**

#### Hipótese

~~~text
filtro preto
→ homografia
→ ROI retificada
→ registro do H1 inteiro
→ máscaras fixas no espaço canônico
~~~

#### O que deu errado nas primeiras tentativas

- o detector independente do experimento chegou a retornar filter_not_found
  enquanto o tracking produtivo já possuía o filtro localizado;
- ECC podia piorar uma homografia base visualmente correta.

#### Correções no experimento

- reutilizar os quatro pontos do filtro já publicados pelo proprietário canônico;
- tratar ECC como candidato opcional;
- rejeitar refinamento que piore Dice, correlação, erro médio/P95 ou overlap das
  máscaras ON.

#### Regra de não repetição

Não conectar D-025 ao ciclo produtivo apenas porque funciona em uma foto.

Antes de promovê-lo, usar lote real de aproximadamente 20–30 frames H1 em
posições/ângulos permitidos e medir repetibilidade.

---

### D-026 — Pose já correta pode ser confirmada sem movimento

Principais commits:

- 5bd5f1325b58 — Confirm aligned H1 from exact luminous mask cores;
- 0a50398d4029 — regressão automatizada.

**Status: Accepted.**
**Validação física: PASS em 29/09/2026.**

#### Problema anterior

fine_gain_insufficient rejeitava pose já correta porque não existia movimento
adicional suficiente para justificar um novo fit.

#### Solução

Se a matriz base coloca emissão dentro do núcleo exato das máscaras ON do CHECK
atual em quorum suficiente, publicar:

~~~text
source_type = luminous_segment_grid
luminous_alignment_mode = base_core_verified
~~~

sem mover a matriz.

#### Lição

**Alinhamento e movimento não são sinônimos.**

Não reintroduzir regra que exija correção geométrica diferente de zero para
provar que a pose está correta.

---

### D-027 — CHECK intermitente e snapshot ON

Commit principal:

- 205037a78b15 — Preserve intermittent ON snapshots for F3 analysis.

**Status: Accepted.**
**Validação física BLUE: PASS.**

#### Problema

O BLUE podia acender no frame capturado pelo worker e apagar antes de o resultado
assíncrono chegar ao runtime.

#### Solução

Para intermittent=true, snapshot positivo coerente do mesmo projeto/CHECK pode
continuar elegível por até 2,5 s.

#### O que NÃO fazer

- não substituir camera_frame_atual pelo snapshot preservado;
- não somar segmentos de frames diferentes para fabricar conformidade;
- não aplicar a exceção a CHECK contínuo.

---

### D-028 — Tracking e energia em frames assíncronos próximos

Commit principal:

- 2fca6b695542 — Reconcile F3 USB luminous alignment across async frames.

**Status: Accepted.**
**Validação automatizada: PASS.**
**Validação física específica do USB: ainda registrada como pendente.**

#### Problema físico

USB chegou a:

- tracking luminoso atual e alinhado;
- energia confirmada;
- analyzer 28/28 approved=true;

mas a autoridade de energia de um frame posterior ainda carregava
spatial_alignment_ready=false, bloqueando o CHECK.

#### Solução

F3PowerAuthority pode reconciliar a geometria usando lock luminoso recente do
mesmo CHECK, desde que:

- locked=true;
- evidence_current=true;
- source_type=luminous_segment_grid;
- referência luminous:<CHECK atual>;
- IDs luminosos validados;
- idade e diferença de frames dentro dos limites operacionais;
- powered_confirmed=true no frame live.

#### Lição

Não exigir igualdade impossível entre clocks assíncronos diferentes, mas também
não relaxar frescor para aceitar lock velho.

---

### D-029 — Espelho visual latest-frame e primeira aquisição

Principais commits:

- ba627170e5da — Synchronize F3 live segments and speed initial lock;
- 979cb1fa0de5 — Tighten F3 live readout rendering;
- 52763e4677 — Fix F3 startup result drain deadlock;
- 05aaf3df55 — Test F3 completed worker result drain.

**Status: Accepted.**

#### Problema visual

Câmera mudava antes das máscaras verdes e do VISOR DO DISPLAY porque a UI usava
resultado atrasado do worker.

#### Solução

Criar uma amostra luminosa **somente visual** sobre o mesmo frame reduzido do
preview. Ela alimenta câmera/overlay/visor no mesmo repaint e não participa de
OK/NG.

#### Otimização que causou nova regressão

A tentativa de priorizar o primeiro lock criou um deadlock:

~~~text
Future terminou
→ executor deixou de estar busy
→ Future continuou armazenado
→ coordinator tratou como "ainda em voo"
→ render_only para sempre
→ resultado nunca era drenado
→ IDENTIFICANDO infinito
~~~

#### Correção

Future concluído força um full_cycle curto para publicação no thread Tk antes do
backpressure normal.

**Reteste físico do deadlock: PASS.**

#### Lição

"Future existe" e "Future ainda está executando" são estados diferentes.

---

### D-030 — Rearme entre placas e reacquisition

Principais commits:

- b84e3fe0e2e9 — Speed F3 reacquisition between boards;
- 7fe233edf1cf — Tighten F3 prioritized reacquisition.

**Status: Accepted.**
**Validação física: PASS.**

#### Problema

Reset completo entre placas descartava:

- pose antiga, corretamente;
- banco de referências/calibração, desnecessariamente.

Isso deixava a próxima aquisição lenta.

#### Solução

Separar:

~~~text
reset_tracking_runtime()
  = reset completo por mudança de projeto/configuração

reset_tracking_cycle()
  = nova placa
  = perde pose/matriz/resultados
  = preserva banco calibrado da sessão
~~~

Na aquisição sem pose, priorizar CHECK atual + BOARD_OFF e deixar restante como
fallback lazy.

#### Lição

Referência em cache não é pose.

Nunca reutilizar matriz/anchor da placa anterior para acelerar a próxima.

---

### D-031 — Tracking não pode rebaixar a conformidade estrita

Commit:

- e9376a93b097 — Restore F3 strict mask rejection and segregation.

**Status: Accepted.**
**Validação automatizada focada: PASS.**
**Reteste físico: pendente.**

#### Falha física

Segmento 24 deveria estar ACESO, estava fisicamente danificado e nunca acendeu,
mas o CHECK acabou sendo aprovado.

#### Causa

A camada estrita existia, porém F3TrackedRawCheckAnalyzer reconstruía
internamente um F3SameMaskReferenceAnalyzer mais permissivo e podia rebaixar a
autoridade semântica instalada anteriormente.

O mesmo wrapper final continuava publicado mesmo com tracking desligado.

#### Correção

F3TrackedRawCheckAnalyzer usa F3StrictMaskConformityAnalyzer internamente, e a
conformidade estrita aceita também as geometrias móveis do tracking.

Resultado esperado:

~~~text
MASK_024 esperado ON
+
MASK_024 observado OFF
+
display energizado / outro ON válido
=
CHECK não pode receber OK
→ NG após debounce normal
~~~

Essa regra vale com tracking ON e OFF.

---

### D-032 — Espelho visual independente dos gates

**Data:** 30/09/2026.  
**Modo:** tracking ON.  
**Estado:** correção implementada, pendente de reteste físico.

#### Sintoma observado

Mesmo com o segmento fisicamente aceso na câmera ao vivo, a máscara
correspondente e o segmento equivalente no VISOR DO DISPLAY podiam não ficar
verdes.

Isso viola o contrato visual: câmera real, overlay e visor precisam reagir como
uma única representação do mesmo frame.

#### Conflito encontrado

- D-029 já havia criado uma amostra latest-frame somente visual;
- o renderer clássico ainda possuía fallback condicionado a power gate;
- o visor ainda podia cair em classificação assíncrona/ready;
- D-023 continha a regra antiga de verde somente com energia física confirmada;
- o detector relativo podia perder CHECKS com maioria/todos os segmentos acesos
  porque o baseline global subia junto com o grupo ON.

#### Alteração

- D-032 torna explícito que gates produtivos não controlam cor visual;
- câmera/overlay e visor usam os mesmos `live_visual_mask_ids`;
- fallback de ambos é o mesmo `luminous_mask_ids`;
- classificação semântica não entra como fallback visual no tracking ON;
- detector ganhou separação pelo maior gap de scores e evidência absoluta forte
  para cobrir maioria/todos ON;
- nenhuma dessas evidências visuais participa de energia, OK/NG ou sequência.

#### Não repetir

Não voltar a neutralizar segmentos visualmente acesos porque:

- `power_confirmed=false`;
- `power_off_confirmed=true`;
- `spatial_alignment_ready=false`;
- H1 ainda não foi liberado;
- analyzer ainda não terminou.

Essas condições podem bloquear **decisão**, nunca o espelho visual D-032.

#### Próximo reteste

~~~text
tracking ON + LOCK
→ acender/apagar segmentos físicos
→ confirmar que máscara sobre câmera e visor mudam juntos
→ repetir enquanto power gate ainda está bloqueado
→ repetir em CHECK com maioria dos segmentos ON
→ confirmar que cor visual não altera decisão produtiva
~~~

---

## 7. Estratégias que já falharam ou foram abandonadas

| Estratégia | Problema observado | Estado |
| --- | --- | --- |
| Banco de fotos 90°/180°/270° | multiplica calibração, persistência e geometrias paralelas | REMOVIDO |
| ORB como única forma de reacquisition | superfície escura/pouco texturizada pode gerar poucos matches | NÃO USAR SOZINHO |
| Usar qualquer hot spot como landmark | reflexos e luz vizinha deslocam/tortam o grid | REJEITADO |
| Procurar segmentos OFF para pose | ausência de luz não fornece landmark confiável | REJEITADO |
| Deixar 3 anchors concentrados girarem/escalarem o grid | pose fica instável/torta | RESTRINGIDO |
| Exigir ganho fino diferente de zero | pose já correta falha em fine_gain_insufficient | CORRIGIDO D-026 |
| Renderizar resultado atrasado do worker | câmera, máscaras e visor ficam defasados | REJEITADO D-029 |
| Precalcular AKAZE do banco inteiro | custo grande no primeiro IDENTIFICANDO | REMOVIDO; AKAZE lazy |
| Reset completo a cada placa | reacquisition lento e recalibração desnecessária | CORRIGIDO D-030 |
| Tratar Future concluído como em voo | deadlock em IDENTIFICANDO | CORRIGIDO D-029 |
| ECC substituir homografia automaticamente | pode piorar base já boa | REJEITADO no experimento D-025 |
| Redetectar filtro no experimento ignorando lock estrutural | filter_not_found apesar de filtro já localizado | REJEITADO |
| Tracking escolher OK/NG | mistura geometria com semântica | PROIBIDO |
| Analyzer de tracking mais permissivo que o analyzer canônico | segmento defeituoso pode virar falso OK | CORRIGIDO D-031 |
| Reutilizar pose da placa anterior | nova placa pode entrar em outra posição | PROIBIDO D-030 |

---

## 8. Estratégias que funcionaram e devem ser preservadas

### Geometria

- um contorno canônico por projeto;
- ROIs preservam tipo/topologia;
- localização estrutural separada do alinhamento fino;
- CHECK atual e BOARD_OFF são referências prioritárias de reacquisition;
- landmarks luminosos são ligados a IDs ON esperados;
- núcleo exato da máscara pode validar pose já correta;
- continuidade/limites físicos vetam saltos absurdos.

### Concorrência/performance

- F3HeavyVisionExecutor como único executor pesado;
- jobs HIGH para tracking/analyzer;
- latest-frame-wins;
- Future concluído precisa ser drenado;
- AKAZE lazy;
- banco de referência lazy;
- reset de ciclo preserva calibração e apaga pose;
- preview não espera worker.

### Segurança da decisão

- tracking != conformidade;
- presença != energia;
- energia != alinhamento;
- alinhamento != OK;
- analyzer estrito é final;
- lock stale não decide;
- OFF confirmado com autoridade espacial veta falso landmark;
- H1 mantém gate de entrada próprio;
- CHECK intermitente preserva snapshot, mas não mistura frames.

---

## 9. D-025: o que está autorizado e o que NÃO está

D-025 continua **experimental**.

Pode ser usado para:

- DEBUG manual;
- comparar referência H1 x filtro retificado x H1 registrado;
- coletar métricas;
- testar homografia, correlação de fase e ECC;
- construir dataset real.

Não pode, sem nova validação/decisão:

- substituir o tracking produtivo atual;
- liberar energia;
- liberar máscaras;
- decidir OK/NG;
- avançar CHECK;
- alterar rearme;
- criar nova autoridade paralela.

Critério antes de promover:

- aproximadamente 20–30 frames H1 reais;
- variação de X/Y, pequena rotação e perspectiva permitida;
- medir erro, overlap, convergência e taxa de lock;
- confirmar repetibilidade;
- só então decidir se substitui o refinamento luminoso atual.

---

## 10. Situação física conhecida no fechamento deste snapshot

### Confirmado em equipamento

- D-026 / base_core_verified no H1: PASS;
- BLUE intermitente / D-027: PASS;
- deadlock de IDENTIFICANDO introduzido na D-029: corrigido e retestado PASS;
- D-030 / nova placa em outra posição sem herdar pose: PASS.

### Pendente de confirmação física

- D-028 / USB: reconciliação tracking luminoso + energia entre frames
  assíncronos;
- D-031 / segmento 24 defeituoso:
  - tracking ON;
  - tracking OFF;
- SEGREGAR PLACA após a correção mais recente.

### Baseline automatizado conhecido

No commit e9376a93b097:

- bloco focado de strict mask + segregation: 9/9 PASS;
- regressões luminosas focadas relevantes: PASS;
- suites de cycle rearm e fast H1/BLUE: PASS;
- a suíte ampla de object tracking ainda possui 7 failures + 1 error históricos,
  já presentes antes de D-031.

Não interpretar a suíte ampla como totalmente verde.

---

## 11. Foco atual: investigar F3 com tracking OFF

A partir de 30/09/2026, o foco de trabalho passou explicitamente para:

~~~text
RASTREAMENTO AUTOMÁTICO DO DISPLAY = DESATIVADO
~~~

Objetivo desta fase:

- validar o comportamento produtivo F3 sem depender de pose dinâmica;
- verificar que regras de negócio continuam corretas;
- separar defeitos do pipeline normal de defeitos introduzidos pelo tracking;
- não usar tracking como correção automática de falhas encontradas nesta fase.

Primeiros contratos a observar:

1. um CHECK integralmente conforme pode aprovar;
2. um segmento esperado ON que nunca acende deve reprovar em CHECK posterior ao
   H1 quando houver prova de display ligado;
3. um segmento esperado OFF que acende deve reprovar;
4. POUCA LUZ continua NG quando configurado/identificado;
5. BLUE intermitente mantém sua regra temporal;
6. NG congela o frame/evidência correta;
7. SEGREGAR funciona;
8. retirada da placa/rearme continua funcionando;
9. F2 continua isolado;
10. nenhuma flag residual de tracking deve bloquear o caminho OFF.

Se o problema só ocorre com tracking ON, registrar como tracking-specific.
Se também ocorre OFF, investigar primeiro o proprietário comum
(analyzer/power/presence/state machine) antes de tocar no tracker.

---

## 12. Como diagnosticar sem voltar a andar em círculos

Antes de mudar tracking novamente, responder:

### 12.1 O problema existe com tracking OFF?

- sim → provavelmente não é causa geométrica exclusiva do tracker;
- não → investigar pose, frescor, geometria móvel ou gates específicos de
  tracking.

### 12.2 Qual proprietário bloqueou?

Capturar no DEBUG:

- frame atual da câmera;
- frame/token do tracking;
- locked / evidence_current;
- reference / source_type;
- luminous IDs validados;
- presença;
- energia;
- spatial_alignment_ready;
- CHECK lógico;
- análise de máscaras;
- failed_mask_ids;
- decisão final;
- estado de rearme;
- Future/job pendente/concluído quando houver problema de IDENTIFICANDO.

### 12.3 Há duas verdades concorrentes?

Verificar se alguma camada:

- recalcula presença;
- recalcula energia;
- decide conformidade;
- move máscaras;
- registra resultado;

fora do proprietário canônico.

### 12.4 Já tentamos esta hipótese?

Consultar primeiro:

1. esta seção de histórico;
2. docs/DECISIONS.md;
3. docs/F3_PHYSICAL_VALIDATION_LOG.md;
4. histórico Git dos módulos afetados.

Se a hipótese for equivalente a uma estratégia da seção 7, não repeti-la sem
explicar qual nova evidência torna o resultado diferente.

---

## 13. Regras para futuros agentes/chats

Ao iniciar trabalho envolvendo o tracking F3:

1. ler AGENTS.md;
2. ler docs/DECISIONS.md;
3. ler docs/F3_PHYSICAL_VALIDATION_LOG.md;
4. ler este arquivo inteiro;
5. confirmar branch e HEAD;
6. confirmar se o usuário está testando tracking ON ou OFF;
7. não assumir que a última configuração lembrada ainda está ativa;
8. localizar o proprietário canônico antes de modificar código;
9. após duas tentativas malsucedidas para o mesmo defeito, parar de alterar
   algoritmo e instrumentar;
10. quando houver teste físico novo relacionado ao tracking:
    - registrar no F3_PHYSICAL_VALIDATION_LOG.md;
    - atualizar também este diário com a lição/estado;
    - nunca apagar a tentativa anterior.

---

## 14. Formato obrigatório para novas entradas deste diário

Usar este modelo:

~~~text
## YYYY-MM-DD — Título curto

Modo:
- tracking ON | OFF | comparação ON/OFF

Cenário:
- CHECK:
- placa/posição:
- condição de iluminação:
- comportamento esperado:

Sintoma/evidência:
- ...

Hipótese:
- ...

Tentativa:
- ...

Resultado:
- PASS | FAIL | REVERTIDO | PENDENTE DE RETESTE

Commit(s):
- ...

Decisão/ligação:
- D-XXX, se aplicável

Lição:
- ...

Não repetir:
- ...

Próximo reteste:
- ...
~~~

Quando uma tentativa falhar, ela permanece no arquivo. Quando uma tentativa
posterior resolver, acrescentar nova entrada em vez de reescrever a história.

---

## 30/09/2026 — Reteste D-032 falhou; ativada regra das duas tentativas

Modo:
- tracking ON

Cenário:
- câmera F3 ao vivo;
- máscara móvel sobre o display;
- VISOR DO DISPLAY;
- D-032 já aplicada.

Sintoma/evidência:
- segmentos físicos continuam sem produzir a reação visual esperada nas máscaras;
- o visor também não acompanha;
- os testes automatizados dos helpers haviam passado, portanto eles não provavam
  que o caminho real de runtime estava executando até o fim.

Hipótese atual:
- o defeito pode estar antes do detector visual ou em um fallback silencioso do
  `tracked_window_update`;
- o bloco de apresentação possuía um `except Exception` amplo que podia cair
  para geometria neutra sem deixar evidência da etapa que falhou;
- também é necessário separar objetivamente ausência de LOCK, contexto ausente,
  amostra visual vazia e falha do readout.

Tentativa:
- não alterar novamente threshold ou algoritmo visual;
- adicionar telemetria por estágio ao caminho real de repaint;
- anexar a telemetria ao DEBUG TÉCNICO capturado por ANALISAR.

Resultado:
- PENDENTE DE RETESTE / COLETA DE DEBUG

Decisão/ligação:
- D-032;
- regra das duas tentativas de AGENTS.md/ENGINEERING_RULES.md.

Lição:
- teste isolado de detector + inspeção de código não garante que o renderer final
  da instância chegou a consumir a amostra no equipamento;
- exceções silenciosas em apresentação impedem diagnóstico confiável;
- antes de nova correção, medir o caminho real.

Não repetir:
- não ajustar novamente thresholds do detector;
- não adicionar outro renderer/wrapper;
- não criar timer/thread paralelo para "forçar atualização";
- não presumir que `live_visual_mask_ids` chegou ao visor sem telemetria.

Próximo reteste:
- reproduzir a falha;
- clicar ANALISAR;
- copiar DEBUG;
- verificar o bloco
  `[ESPELHO VISUAL LIVE D-032 / CÂMERA + MÁSCARAS + VISOR]`.

---

## 30/09/2026 — Clarificação: falha visual era tracking OFF

Modo observado:
- tracking OFF

Clarificação do operador:
- o teste em que as máscaras continuavam cinzas e o VISOR DO DISPLAY não reagia
  foi executado com Rastreamento Automático desativado.

Causa confirmada no caminho de execução:
- `tracked_window_update` detectava tracking OFF e delegava imediatamente para
  o renderer anterior;
- a amostra D-032 estava conectada somente ao caminho tracking ON;
- o contexto fixo publicava `live_luminous_only=false`;
- o renderer fixo continuava dependente de análise/power gate para cor;
- o visor era atualizado antes da amostra latest-frame porque essa amostra nem
  existia nesse caminho;
- a geometria fixa continha somente máscaras ativas do CHECK, não todas as 28.

Correção D-033:
- tracking OFF passa a usar a mesma amostra visual latest-frame;
- muda somente a geometria: fixa em vez de rastreada;
- todas as máscaras do projeto podem participar do espelho visual;
- câmera e visor consomem a amostra depois de calculada e no mesmo repaint;
- decisão produtiva permanece separada.

Lição:
- não usar a flag de tracking para decidir se o espelho visual existe;
- tracking define **onde** estão as ROIs, não **se** o operador pode ver a
  emissão física representada.

Não repetir:
- não voltar a `live_luminous_only=false` apenas porque tracking está OFF;
- não limitar o espelho visual às máscaras ativas do CHECK;
- não atualizar o visor antes da amostra do frame atual.

---

## 30/09/2026 — Screenshot confirmou analyzer com 15 ON e espelho neutro

Modo:
- tracking OFF

Evidência:
- resumo visual: 19/28 conformes, 15 ACESOS, 13 APAGADOS;
- análise visual recente: CHECK AUX;
- estado operacional ainda mostrava ANALISANDO USB;
- máscaras da câmera e VISOR DO DISPLAY continuavam neutros.

Interpretação:
- o analyzer físico já conhecia os estados das máscaras;
- havia defasagem normal entre o CHECK lógico e a análise recente;
- o espelho dependia demais do detector visual leve e descartava a classificação
  física quando o CHECK não coincidia.

Tentativa D-034:
- usar somente o campo físico classified da análise recente do mesmo projeto;
- manter expected/matched estritamente presos ao CHECK correto;
- combinar o ON físico já conhecido com o ON do detector latest-frame;
- enviar um único mapa físico para câmera e visor.

Resultado:
- CORREÇÃO IMPLEMENTADA — PENDENTE DE RETESTE FÍSICO.

Não repetir:
- não apagar cor física só porque o check_id mudou;
- não depender exclusivamente do detector leve quando o analyzer já possui
  estados físicos;
- não reutilizar matched/expected de outro CHECK como decisão.

---

## 30/09/2026 — DEBUG provou bypass final do espelho com tracking OFF

Modo:
- tracking OFF

Cenário:
- CHECK: AUX;
- placa presente e display ligado;
- comportamento esperado: ON verde vivo, OFF verde escuro, iguais na câmera e
  no VISOR DO DISPLAY.

Sintoma/evidência:
- câmera continuava com máscaras neutras;
- visor continuava neutro;
- DEBUG do caminho real publicou
  `stage=tracking_disabled` e
  `render_path=previous_window_update`;
- no mesmo bloco:
  `context_ready=NÃO`, `sample_ready=NÃO`, `visual_ids=0`,
  `readout_ready=NÃO`, `readout_visual_ids=0`;
- em paralelo a autoridade física já reportava 15 máscaras ON e 11 OFF
  confirmadas.

Causa:
- a autoridade final instalada diretamente na instância da janela ainda tinha
  um retorno antecipado quando tracking estava OFF;
- por isso as mudanças feitas no renderer/contexto inferior não eram alcançadas
  no caminho físico final.

Tentativa D-035:
- corrigir o proprietário final em vez de adicionar outro wrapper;
- tracking OFF agora passa pelo mesmo builder de espelho visual;
- OFF usa geometria fixa e ON usa geometria móvel;
- o mesmo contexto é enviado ao visor e ao renderer da câmera;
- sampler do frame atual é autoridade visual quando consegue medir a ROI;
- ON = verde vivo; OFF = verde escuro.

Resultado:
- CORREÇÃO IMPLEMENTADA — PENDENTE DE RETESTE FÍSICO.

Decisão/ligação:
- D-035, substitui a parte operacional de D-034.

Lição:
- a telemetria `previous_window_update` provou que o problema era de roteamento
  do callback final, não de threshold;
- teste unitário do renderer inferior não prova que a instância final o consome.

Não repetir:
- não ajustar threshold para este defeito;
- não criar outro wrapper/timer;
- não permitir bypass do espelho apenas porque tracking está OFF;
- não usar cinza para OFF quando existe estado físico válido.

Próximo reteste:
- tracking OFF;
- confirmar câmera e visor juntos;
- ON deve ficar verde vivo;
- OFF deve ficar verde escuro;
- apagar/acender um segmento e verificar reação no frame atual.

---

## 30/09/2026 — D-036 separa máscara live fixa de máscara de referência

Modo:
- tracking OFF como foco atual;
- contrato também define a origem canônica do tracking ON.

Cenário:
- seção **Máscaras** do F3;
- geometrias locais existentes em CHECKS e referências visuais;
- operador pode mover, redimensionar ou trocar o formato da máscara.

Comportamento esperado:
- tracking OFF: câmera usa exatamente a geometria da seção **Máscaras**;
- CHECK/referência: geometria local serve somente para treinamento sobre a foto;
- mudar uma referência nunca desloca a ROI live;
- mudar **Máscaras** muda a ROI live.

Causa arquitetural encontrada:
- `mascaras_geometria_check_display()` era usado tanto para foto de referência
  quanto por alguns consumidores do frame ao vivo;
- isso misturava duas responsabilidades.

Tentativa:
- introduzir fonte explícita de geometria fixa do runtime;
- migrar preview, overlay, analyzer live e assinatura 4x7 para essa fonte;
- manter o helper de CHECK exclusivamente para referência/treinamento;
- preservar tracking ON como projeção da máscara canônica.

Resultado:
- IMPLEMENTADO — PENDENTE DE RETESTE FÍSICO.

Decisão/ligação:
- D-036.

Lição:
- identidade da máscara e pose da foto de treinamento não são a mesma coisa;
- CHECK pode ensinar o estado óptico da mesma MASK_xxx sem possuir autoridade
  para mover essa MASK_xxx na câmera ao vivo.

Não repetir:
- não usar `mask_overrides_reference` como geometria do frame atual com
  tracking OFF;
- não copiar geometria de referência para a seção **Máscaras** automaticamente;
- não criar uma segunda coleção de ROIs produtivas por CHECK.

Próximo reteste:
- tracking OFF;
- mover uma máscara somente em **Máscaras** e confirmar movimento na câmera;
- mover a mesma máscara somente na referência do CHECK e confirmar que a câmera
  NÃO muda;
- repetir trocando formato e tamanho;
- confirmar que o treinamento do CHECK continua usando sua geometria local.

---

## 30/09/2026 — Contorno canônico passa a integrar o preview live

Modo:
- tracking OFF como foco do teste;
- contrato também preservado no tracking ON.

Cenário:
- CHECK: H1 / fluxo normal;
- placa/posição: posição cadastrada no modo fixo;
- condição de iluminação: indiferente;
- comportamento esperado: o contorno desenhado em **Placa + Máscaras** deve
  aparecer na câmera ao vivo junto das máscaras.

Sintoma/evidência:
- o renderer final já possuía suporte a `board_points`;
- tracking ON publicava o contorno projetado quando havia LOCK;
- tracking OFF publicava `board_points=()`, eliminando o contorno do contexto.

Hipótese:
- defeito de composição do contexto visual fixo, não de tracking óptico.

Tentativa:
- consumir `canonical_board_points` do mesmo store canônico já usado pelo
  tracker;
- rotacionar os pontos para a orientação visual;
- incluir a assinatura do contorno na chave de cache;
- não usar contorno local de CHECK como geometria live.

Resultado:
- PENDENTE DE RETESTE FÍSICO

Commit(s):
- commit desta correção D-037.

Decisão/ligação:
- D-036 e D-037.

Lição:
- tracking OFF e ON devem divergir somente na transformação espacial; a
  identidade do contorno live nasce da mesma geometria canônica.

Não repetir:
- não deixar `board_points=()` no contexto live fixo quando existe contorno;
- não copiar `board_points_reference` de CHECK para a câmera;
- não criar segunda persistência de contorno.

Próximo reteste:
- confirmar contorno fixo com tracking OFF;
- confirmar contorno móvel com tracking ON + LOCK;
- editar o contorno canônico e confirmar invalidação visual do cache.



---

## 30/09/2026 — D-038/D-039: falso OFF de H1 e latch terminal com tracking OFF

Modo:
- tracking OFF;
- geometria live continua regida por D-036/D-037.

Evidência:
- H1 manual no mesmo frame: 28/28;
- strict runtime observado: 21/28, com as sete máscaras esperadas ON marcadas
  como OFF;
- energia/máscaras live confirmavam os sete ON;
- o runtime já estava em `waiting_empty_rearm=true`, TOTAL 1 / NG 1,
  `last_result=null`;
- a tela principal, porém, havia voltado para H1.

Interpretação:
- o primeiro defeito é semântico no aprendizado estrito, não no object tracking;
- o segundo é sincronização entre apresentação terminal e rearme físico, não
  captura de tecla nem geometria;
- o fato de a sequência interna voltar a H1 após evento terminal não significa
  que um novo ciclo esteja autorizado.

Correção D-038:
- preserva `F3StrictMaskConformityAnalyzer` como autoridade;
- preserva exclusão do CHECK atual dos pools globais;
- permite somente ON próprio validado no pool local da mesma máscara;
- OFF próprio nunca é reinjetado;
- margem física usa o limiar óptico já existente do F3;
- live ainda precisa cumprir todas as máscaras.

Correção D-039:
- resultado terminal, espera por EMPTY e espera por nova placa formam um único
  latch visual;
- SEGREGAR é desabilitado nesse latch e reabilitado somente com nova placa;
- tecla e botão continuam na mesma ação canônica;
- nenhuma autoridade de tracking, timer, thread, executor ou scheduler foi
  adicionada.

Não repetir:
- não corrigir falso OFF afrouxando a regra de 100% das máscaras;
- não voltar a aceitar OFF do próprio CHECK como auto-referência;
- não usar tracking para mascarar defeito de classificação com tracking OFF;
- não renderizar H1 como ativo enquanto `waiting_empty_rearm` ou
  `waiting_new_board_after_empty` estiverem ativos;
- não liberar SEGREGAR repetidamente para contornar o rearme.

Reteste obrigatório:
- H1 correto aprova com tracking OFF;
- segmento ON defeituoso continua bloqueando;
- SEGREGAR por botão, 1 e NumPad 1 contabiliza uma única vez;
- retirar e recolocar a placa faz a sequência visual
  TERMINAL -> EMPTY -> NOVA PLACA -> H1.

---

## 30/09/2026 — D-040: vermelho terminal de SEGREGAR é apresentação, não tracking

Modo:
- tracking OFF como foco atual;
- regra vale igualmente com tracking ON.

Cenário:
- CHECK: qualquer;
- placa/posição: placa ainda presente após SEGREGAR;
- condição de iluminação: indiferente;
- comportamento esperado: resultado permanece vermelho até EMPTY.

Sintoma/evidência:
- D-039 já preservava o latch terminal e bloqueava H1;
- cards/status/bordas ainda não comunicavam integralmente a segregação em
  vermelho;
- isso podia fazer botão/tecla parecerem sem efeito ou rápidos demais.

Hipótese:
- problema de apresentação do latch existente, não de captura de tecla, tracking,
  energia ou analyzer.

Tentativa:
- manter D-039 como autoridade de lifecycle;
- adicionar somente o tipo terminal `segregated` à janela;
- derivar dele cards/bordas/status vermelhos;
- propagar um flag de apresentação `terminal_segregated` para câmera e visor;
- renderizar contorno, máscaras e 28 segmentos em vermelho sem alterar a
  classificação física interna;
- limpar esse estado nos mesmos pontos de EMPTY/nova placa já existentes.

Resultado:
- PENDENTE DE RETESTE FÍSICO

Commit(s):
- commits da correção D-040.

Decisão/ligação:
- D-039 e D-040.

Lição:
- feedback terminal deve ser derivado do rearme físico já existente;
- vermelho de resultado pode sobrescrever a apresentação das ROIs/visor, mas
  nunca a classificação óptica ou a telemetria interna.

Não repetir:
- não adicionar outro binding para tecla 1;
- não criar timer para prolongar o vermelho;
- não alterar thresholds/tracking para um problema de feedback;
- não reescrever classificações ON/OFF como NG para obter o visual vermelho;
  use somente o override de apresentação terminal.

Próximo reteste:
- SEGREGAR por clique, 1 e NumPad 1;
- manter placa no suporte por vários segundos e confirmar vermelho persistente;
- confirmar câmera, contorno, máscaras e visor integralmente vermelhos;
- retirar a placa e confirmar transição para espera por nova placa;
- confirmar no debug/telemetria que ON/OFF físico continua preservado internamente.

---

## 30/09/2026 — D-041: referência visual é padrão segmentado dentro do contorno

Modo:
- tracking OFF como foco físico atual;
- contrato semântico vale também com tracking ON.

Cenário:
- CHECK: H1 como caso relatado, extensível aos demais CHECKS;
- referências: imagens dos CHECKS + Referências Visuais;
- cada imagem possui contorno local, máscaras alinhadas e estados ON/OFF;
- sintoma: segmentos ON esperados aparecem verdes, mas H1 pode continuar sem
  aprovação ou sem reconhecimento pela análise visual.

Regra confirmada:
- a fotografia inteira não é a memória semântica do CHECK;
- a memória útil é o padrão dos MASK_xxx dentro da região da placa;
- o contorno fornece a região/crop de normalização;
- a geometria local da referência localiza cada MASK_xxx naquela foto;
- o alinhamento relaciona esses IDs com o frame atual;
- a conformidade final continua sendo expected x observed por máscara.

Interação com tracking:
- tracking ON pode fornecer/projetar pose dinâmica antes da comparação;
- tracking OFF continua usando a geometria live canônica fixa definida por
  D-036, sem transformar geometrias locais de referência em ROIs produtivas;
- em ambos os modos, matching de cena inteira não pode virar um segundo veto
  semântico depois que o padrão de máscaras está 100% conforme.

Resultado:
- REGRA DOCUMENTADA — causa concreta do bloqueio de H1 ainda pendente de DEBUG.

Decisão/ligação:
- D-031, D-036, D-037 e D-041.

Lição:
- separar três papéis que historicamente se misturaram: localizar a placa,
  alinhar a geometria e julgar o padrão ON/OFF;
- reconhecimento visual de CHECK deve consumir a geometria/semântica ensinada,
  não pixels irrelevantes do fundo;
- uma análise visual global não deve contradizer uma conformidade semântica
  completa sem apontar qual regra produtiva real bloqueou o registro.

Não repetir:
- não comparar H1 inteiro com câmera inteira como autoridade final;
- não usar fundo/suporte/iluminação global para negar um padrão de segmentos
  integralmente conforme;
- não copiar a geometria local de CHECK para a câmera live com tracking OFF;
- não afrouxar D-031 para "fazer H1 passar"; primeiro identificar o bloqueio
  real quando todos os estados ON/OFF estiverem corretos.

Próximo reteste:
- reproduzir H1 com todos os ON esperados verdes;
- confirmar também todos os OFF esperados;
- capturar DEBUG no mesmo frame;
- localizar explicitamente o gate/autoridade que impede o registro do CHECK.

---

## 30/09/2026 — D-042: deadlock presença/energia confirmado com tracking OFF

Modo:
- tracking OFF.

Cenário:
- CHECK: H1;
- os sete ON esperados estavam verdes;
- analyzer estrito: 28/28 conforme;
- CHECK permaneceu em AGUARDANDO H1.

Sintoma/evidência:
- `board_present=false`;
- `energy=null` no status da autoridade canônica;
- motivo do gate: `placa_nao_confirmada_no_suporte`;
- análise H1 já aprovada semanticamente, mas marcada
  `blocked_by_power_gate=true`;
- diagnóstico de máscaras do mesmo frame confirmou os sete ON esperados.

Hipótese confirmada:
- não é defeito do object tracking;
- `F3RuntimeAuthorities.build_operational_state()` só calculava energia depois
  de a presença global já estar confirmada;
- com fotografia global ambígua, os segmentos nunca podiam fornecer a evidência
  que faltava para destravar a própria presença.

Tentativa:
- consolidar a solução no proprietário canônico, sem reativar o antigo
  `display_f3_runtime_contract_fix` como monkey patch produtivo;
- calcular a observação semântica das máscaras antes do gate final quando o frame
  não é EMPTY explícito;
- entregar essa evidência à `F3PresenceAuthority`;
- promover somente ocupação quando existe núcleo ON completo de um CHECK
  configurado e nenhuma contradição confiante;
- manter EMPTY soberano;
- manter o analyzer estrito como única autoridade de conformidade do CHECK.

Resultado:
- CORREÇÃO IMPLEMENTADA — PENDENTE DE RETESTE FÍSICO.

Decisão/ligação:
- D-021, D-031, D-041 e D-042.

Lição:
- tracking OFF não significa que presença precise depender exclusivamente da
  fotografia global;
- estados semânticos das máscaras podem provar que há display/placa sem ganhar
  autoridade para aprovar o CHECK;
- a direção de dependência deve distinguir **calcular evidência** de **autorizar
  decisão**.

Não repetir:
- não voltar a pular a leitura semântica das máscaras apenas porque
  `board_present=false` na fotografia global;
- não baixar threshold global de presença para mascarar o problema;
- não instalar novamente um segundo wrapper que promova CHECK fora da
  `F3PresenceAuthority`;
- não permitir que evidência de segmentos sobrescreva EMPTY confirmado.

Próximo reteste:
- tracking OFF;
- iniciar diretamente em H1 com os sete ON corretos;
- confirmar presença/energia e avanço para BLUE;
- depois retirar a placa e confirmar que EMPTY continua vencendo.

---

## 30/09/2026 — D-042 PASS / D-043: BLUE 28/28 bloqueado fora do tracking

Modo:
- tracking OFF.

Validação anterior:
- D-042 PASS no equipamento real;
- H1 correto passou e a sequência avançou para BLUE.

Novo cenário:
- CHECK atual: BLUE / CHECK_002;
- H1 já concluído;
- 18 ON + 10 OFF esperados de BLUE estavam conformes;
- analyzer semântico: 28/28 aprovado;
- presença e energia confirmadas;
- gate produtivo liberado;
- UI dizia `DISPLAY EM BLUE` e `BLUE DETECTADO • 28/28 CONFORMES`;
- porém o resultado era bloqueado em
  `aguardando mudança física H1 → BLUE`.

Diagnóstico:
- este defeito não pertence ao object tracking; o snapshot registra tracking
  desativado;
- a autoridade `display_f3_physical_transition_authority` ainda usava
  identificação física independente/comparação de fotografias para confirmar
  H1 → BLUE;
- a comparação global das fotos estava ambígua e não consumia a evidência mais
  específica já disponível: o padrão BLUE completo das 28 máscaras;
- portanto o analyzer e a UI sabiam que BLUE estava presente, mas o guard final
  de transição ainda vetava o registro.

Correção D-043:
- preservar a autoridade física de transição existente;
- aceitar conformidade canônica 100% do CHECK atual como prova positiva da
  chegada ao destino somente quando o padrão ON/OFF realmente difere do CHECK
  anterior;
- exigir CHECK anterior concluído e análise do contexto atual;
- preservar o caminho físico independente para análise parcial, padrões iguais e
  para permitir NG somente depois que a função de destino realmente chegou;
- não alterar tracking, thresholds globais, scheduler ou geometria.

Resultado:
- D-042: PASS FÍSICO;
- D-043: CORREÇÃO IMPLEMENTADA — PENDENTE DE RETESTE FÍSICO.

Decisão/ligação:
- D-024, D-031, D-041, D-042 e D-043.

Lição:
- com tracking OFF, um padrão ON/OFF integralmente diferente do estado anterior
  é evidência física da mudança de função mais específica que a similaridade da
  cena inteira;
- isso não elimina o gate de transição: redefine uma evidência positiva válida
  para o caso 100% conforme.

Não repetir:
- não deixar score global/foto inteira vetar indefinidamente um CHECK 28/28 cujo
  padrão difere do anterior;
- não remover o gate físico inteiro para resolver esse caso;
- não permitir 27/28 ou análise de outro CHECK como prova de transição;
- não usar a regra de conformidade total para gerar NG antes de confirmar que a
  função defeituosa realmente chegou.

Próximo reteste:
- tracking OFF;
- H1 → BLUE;
- quando BLUE chegar a 28/28, confirmar avanço imediato para USB;
- depois validar que uma divergência real em BLUE continua sem receber OK.

---

## 30/09/2026 — D-043 PASS físico com tracking OFF

Modo:
- tracking OFF.

Cenário:
- H1 já concluído;
- BLUE atual;
- padrão BLUE integralmente conforme;
- correção D-043 ativa.

Resultado:
- PASS FÍSICO;
- BLUE deixou de ficar preso no gate `H1 → BLUE`;
- a conformidade semântica completa confirmou a mudança de função;
- a sequência avançou para USB conforme esperado.

Decisão/ligação:
- D-024, D-031, D-041, D-042 e D-043.

Lição:
- o bloqueio não era causado pelo object tracking;
- com tracking OFF, o próprio padrão ON/OFF completo e diferente do CHECK
  anterior pode provar positivamente a transição sem depender de matching global
  da fotografia;
- isso preserva a separação entre geometria, presença, energia, conformidade e
  sequência, sem criar autoridade paralela.

Não repetir:
- não restaurar o veto por cena inteira sobre um CHECK 100% conforme;
- não remover as guardas de análise parcial ou de padrões semanticamente iguais;
- não atribuir ao tracking um defeito confirmado na autoridade de transição
  semântica.

Estado:
- D-043 VALIDADA FISICAMENTE NO CENÁRIO H1 → BLUE COM TRACKING OFF.

---

## 30/09/2026 — D-044: BLUE NG com MASK_024 apagada não é defeito de tracking

Modo:
- tracking OFF.

Cenário:
- H1 concluído;
- BLUE atual;
- 18 segmentos esperados ON;
- 17 confirmados como powered;
- MASK_024, esperada ON, permaneceu OFF;
- aprendizado semântico manual do mesmo frame: BLUE 27/28.

Sintoma:
- apesar da emissão evidente e do defeito corretamente observado, o runtime
  permaneceu em `IDENTIFICANDO PRESENÇA DA PLACA` e não chegou ao NG.

Diagnóstico:
- a falha não pertence ao object tracking;
- D-042 exigia padrão completo de algum CHECK para usar máscaras como presença,
  o que excluía por construção produtos NG;
- D-043 também exigia 100% para usar semântica como prova de handoff;
- a imagem global preferia placa desligada/ficava abaixo dos thresholds, portanto
  não oferecia a confirmação independente necessária.

Correção D-044:
- manter `F3PresenceAuthority` como único proprietário de presença, aceitando
  energia multi-máscara confirmada como prova apenas de ocupação quando o CHECK
  diverge;
- manter a autoridade existente de transição e acrescentar uma assinatura baseada
  somente nas máscaras que mudaram anterior → atual;
- exigir maioria estrita no padrão do destino e mais votos de destino que do
  estado anterior;
- a assinatura não decide OK/NG; o analyzer/debounce continuam responsáveis;
- não modificar tracking, geometria, thresholds globais ou scheduler.

Resultado:
- CORREÇÃO IMPLEMENTADA — PENDENTE DE RETESTE FÍSICO.

Decisão/ligação:
- D-031, D-041, D-042, D-043 e D-044.

Não repetir:
- não exigir CHECK perfeito para confirmar que uma placa defeituosa está
  fisicamente presente;
- não liberar qualquer 27/28 como transição sem comparar o padrão das máscaras
  que realmente mudaram;
- não usar score de cena inteira como autoridade final de defeito;
- não atribuir ao tracking um bloqueio reproduzido com tracking OFF.

Próximo reteste:
- reproduzir BLUE com somente MASK_024 apagada;
- confirmar presença + energia + chegada BLUE;
- confirmar NG terminal sem avanço para USB;
- confirmar que H1 ainda presente não gera falso NG de BLUE.

---

## 01/10/2026 — D-044 PASS físico com tracking OFF

Modo:
- tracking OFF.

Cenário:
- H1 concluído;
- BLUE atual;
- MASK_024 esperada ON permaneceu fisicamente OFF;
- correção D-044 ativa.

Resultado:
- PASS FÍSICO;
- a placa permaneceu reconhecida como presente e energizada mesmo com o CHECK
  divergente;
- a assinatura semântica H1 → BLUE permitiu confirmar a chegada da função sem
  exigir BLUE perfeito;
- MASK_024 continuou divergente e o ODIN registrou NG corretamente;
- o defeito não depende do object tracking e foi validado com tracking desligado.

Decisão/ligação:
- D-031, D-041, D-042, D-043 e D-044.

Lição:
- presença, chegada ao CHECK e conformidade são autoridades distintas;
- um produto NG precisa poder entrar no fluxo de julgamento sem antes parecer
  um produto BOM;
- a assinatura de transição pode provar chegada, mas não substitui o analyzer
  que decide a divergência.

Não repetir:
- não exigir padrão 100% conforme para confirmar presença de placa energizada;
- não transformar 27/28 em OK;
- não atribuir ao tracking uma falha reproduzida e corrigida com tracking OFF.

Estado:
- D-044 VALIDADA FISICAMENTE NO CENÁRIO BLUE COM MASK_024 APAGADA.



---

## 06/10/2026 — D-066 separa pose do tracking da decisão híbrida

Modo:
- tracking ON.

Cenário:
- branch de trabalho: `display-tracking-on`;
- baseline protegido: `display-tracking-off-stable`;
- autoridade híbrida D-065 já validada fisicamente no H1 com tracking OFF;
- objetivo: reativar o rastreamento sem trocar o modelo de decisão que já
  funcionou no modo fixo.

Comportamento esperado:
- tracking encontra placa/display e posição das máscaras;
- IA Híbrida decide ON/OFF/POUCA LUZ/INCERTO;
- a mesma policy/state machine do tracking OFF decide CHECK OK/NG/BUSCANDO.

Sintoma/evidência:
- o analyzer canônico já era composto como
  `F3TrackedRawCheckAnalyzer → F3HybridCheckAnalyzer`;
- porém ainda existiam guards históricos do tracking para H1/ciclo capazes de
  bloquear registro mesmo depois da decisão semântica;
- o wrapper RAW também preservava uma reconciliação
  `luminous_core_mask_evidence` para caminhos sem autoridade neural/híbrida.

Hipótese:
- manter qualquer regra de decisão específica do tracking cria duas
  interpretações do mesmo CHECK e pode fazer tracking ON se comportar diferente
  do baseline OFF já validado.

Tentativa:
- manter LOCK, frescor, localização estrutural e reprojeção de máscaras;
- bypassar `tracking_h1_power_guard` e `tracking_h1_cycle_guard` quando a
  autoridade híbrida estiver ativa;
- impedir reconciliação luminosa do tracker sob
  `hybrid_visual_authority=true`;
- entregar frame RAW + máscaras móveis diretamente ao
  `F3HybridCheckAnalyzer`;
- preservar os guards históricos somente para eventual fallback legado sem
  autoridade híbrida.

Resultado:
- IMPLEMENTADO — PENDENTE DE RETESTE FÍSICO COM TRACKING ON.

Commit(s):
- `f4f1d8514b0288bfff77c032d2f85d1e4be97659`;
- `f67cb67daa39be56ff1c520d2f3fb43130001ea5`;
- `2c3b2f2f624104609c4c0bc011af104232009eb5`;
- `b3853a5f2c0299d2bdc92c55111f60161cc3c292`.

Decisão/ligação:
- D-065;
- D-066.

Lição:
- tracking ON e OFF não são dois classificadores;
- a única diferença permitida é a fonte da geometria das ROIs;
- luz usada como landmark geométrico não pode virar voto semântico.

Não repetir:
- não adicionar threshold de ON/OFF dentro do tracker;
- não voltar a usar `luminous_core_*` para corrigir classificação híbrida;
- não criar guard de OK/NG específico do tracking;
- não transformar ausência de LOCK em NG: sem geometria válida o estado é
  busca/alinhamento, não defeito.

Próximo reteste:
- ativar Rastreamento Automático;
- confirmar LOCK da placa e movimento das 28 máscaras;
- H1 correto deve receber o mesmo resultado híbrido do modo OFF;
- BLUE correto deve manter o mesmo comportamento temporal;
- BLUE com `MASK_024` fisicamente apagada deve continuar NG;
- mover a placa dentro da faixa permitida e confirmar que somente a geometria
  muda, não o critério de decisão.


---

## 06/10/2026 — D-067: aquisição neural de pose para reduzir atraso do LOCK

Modo:
- tracking ON;
- branch `display-tracking-on`.

Evidência física:
- tela permaneceu em `PROCURANDO PLACA • object_not_locked`;
- câmera ao vivo: frame 1489;
- object tracking: frame 1330;
- câmera medida: ~15 FPS;
- rescue estrutural: H1=false, board_off=false;
- filtro preto: 1 candidato válido;
- D-025/ECC: alinhamento melhorou de mean_error 29.74 px para 17.93 px;
- luminous global: 4 componentes, 0 hipótese válida, incluindo componente
  espúrio muito afastado da região real do display.

Diagnóstico:
- existe atraso grande entre latest-frame e o frame processado pelo worker;
- o stack absoluto ORB -> AKAZE -> templates em 1920x1080 é caro durante a
  primeira aquisição;
- o retângulo preto já é encontrado rapidamente, mas possui ambiguidade de
  correspondência/orientação;
- quando uma pose válida aparece, o acompanhamento das máscaras é visualmente
  correto.

Tentativa D-067:
- criar CNN pequena dedicada somente a pose;
- usar todas as fotos/geometrias configuradas do F3 como dataset;
- reservar primeiro CHECK para validação;
- inferência 192x108;
- CNN prevê quatro âncoras aproximadas;
- detector do filtro fornece o quadrilátero real;
- prior neural escolhe qual correspondência do quadrilátero é geometricamente
  compatível;
- somente então publicar CURRENT -> CANÔNICO;
- depois do primeiro LOCK, tentar fluxo óptico antes de ORB;
- manter ORB/AKAZE/template como fallback;
- preservar D-066: nenhuma decisão semântica passa pelo tracking.

Telemetria adicionada:
- `neural_pose.inference_ms`;
- `neural_pose.selected_snap_error_px`;
- `neural_pose.filter_candidate_count`;
- `worker_elapsed_ms`;
- `worker_age_ms`;
- motivo explícito de aceitação/rejeição do prior neural.

Resultado:
- IMPLEMENTADO EM CÓDIGO;
- MODELO LOCAL AINDA PRECISA SER TREINADO NO COMPUTADOR/JIG;
- RETESTE FÍSICO PENDENTE.

Não repetir:
- não usar expected ON/OFF como objetivo do alinhamento;
- não aceitar saída neural sem suporte estrutural do filtro;
- não remover fallback legado antes da validação física;
- não executar treino no runtime produtivo;
- não criar novo worker para a CNN.

Próxima ação:
- executar preflight local;
- se READY, treinar ONNX;
- reiniciar ODIN e medir tempo até primeiro LOCK + alinhamento das 28 máscaras.


---

## 06/10/2026 — D-067: primeiro treino e correção do gate funcional

Treino real:
- projeto: `CM_500_L`;
- 5 referências de treino;
- H1 (`CHECK_001`) reservado integralmente para validação;
- 60 épocas;
- loss: 0.130792 -> 0.010281;
- melhor validação restaurada pelo script:
  - H1 original mean: 49.19 px;
  - H1 augmentations mean: 62.02 px;
  - H1 augmentations p95: 133.99 px.

Resultado do gate antigo:
- modelo NÃO promovido;
- isso confirmou que o mecanismo fail-closed de promoção funcionou.

Análise:
- o gate antigo cobrava precisão absoluta de pose final da CNN;
- D-067 define a CNN apenas como prior de correspondência/orientação;
- o quadrilátero real continua vindo do detector estrutural do filtro preto;
- portanto mean/p95 absoluto da regressão não representa sozinho a função
  produtiva da rede.

Correção:
- manter os erros absolutos como telemetria;
- gerar as mesmas correspondências possíveis do quadrilátero usadas pelo
  runtime;
- usar a geometria real do H1 para determinar a hipótese correta;
- usar a previsão neural para determinar a hipótese que seria escolhida;
- promover somente se:
  - H1 original = 100% correto;
  - augmentations H1 = 100% corretas;
  - nenhum sample de validação ficar sem hipóteses válidas;
  - p05 da margem vencedor x segundo colocado >= 3% da diagonal da imagem.

Regressões:
- previsão na correspondência correta deve passar;
- previsão equivalente a rotação/correspondência de 180 graus deve falhar.

Estado:
- gate funcional IMPLEMENTADO;
- novo treinamento/reteste local PENDENTE.

Não repetir:
- não promover modelo apenas reduzindo thresholds de erro absoluto;
- não transformar a CNN em pose final;
- não usar estado ON/OFF esperado para escolher orientação;
- não remover a confirmação estrutural do filtro.


---

## 06/10/2026 — D-068: pipeline tracking/semântica latest-frame-wins

Modo:
- tracking ON;
- projeto `CM_500_L`;
- H1 correto fisicamente presente.

Evidência do reteste:
- LOCK obtido e máscaras visualmente centralizadas;
- tracking: frame 565;
- câmera no clique: frame 578;
- câmera medida: ~14.83 FPS;
- último frame de decisão automática: 447;
- CNN de pose: 4.671 ms;
- tracking worker: 385.45 ms;
- tracking result age: 387.15 ms;
- CNN não encontrou filtro estrutural naquele frame
  (`neural_pose_filter_not_found`);
- refinamento luminoso fechou a geometria com 5/7 landmarks e erro mediano
  ~0.48 px;
- posteriormente energia foi confirmada com 7 máscaras ON e 19 OFF e o H1
  recebeu aprovação.

Diagnóstico:
- D-067 resolveu a precisão geométrica;
- a CNN não é o gargalo;
- o atraso relevante aparece na cadeia serializada
  tracking -> semântica -> próximo tracking;
- o executor único deve ser preservado.

Implementação D-068:
- medir separadamente align, projeção geométrica e warp de análise;
- publicar tempos/idade completos da semântica;
- incluir espera real de fila na idade operacional do resultado semântico;
- enquanto a semântica está ativa, manter no máximo um tracking HIGH pendente;
- substituir esse pendente por frames mais novos via mesma chave latest-frame;
- quando a semântica termina, o worker começa imediatamente o tracking mais
  recente;
- nenhum novo worker, timer ou scheduler;
- nenhuma alteração em ON/OFF, Hybrid, power, debounce ou state machine.

Testes dedicados:
- idade semântica inclui fila + compute;
- tracking publica tempos por estágio;
- semântica ativa pré-enfileira um tracking;
- frame novo substitui somente tracking pendente;
- mesmo frame não duplica pendente;
- tracking já executando nunca é duplicado.

Resultado:
- IMPLEMENTADO;
- testes focados D-068 PASS no CI;
- RETESTE FÍSICO PENDENTE.

Não repetir:
- não criar executor paralelo;
- não cancelar compute semântico em execução;
- não acumular fila histórica;
- não misturar RAW de um frame com geometria de outro;
- não otimizar thresholds sem medir os novos estágios primeiro.


---

## 06/10/2026 — D-069: bloquear falso alinhamento base-core

Evidência física:
- tracking ON;
- H1 aceso;
- UI publicou LOCK ESTÁVEL;
- máscaras visivelmente deslocadas;
- energia ficou bloqueada com apenas 2 live ON para 7 esperadas;
- D-025: mean_error ~21.47 px / p95 ~71.10 px;
- luminous tracking:
  - 7/7 cores confirmados;
  - `fine_fit_mode=base_core_verified`;
  - `median_error_px=26.769`;
  - `fine_alignment_gain_px=0`;
- fine fit real:
  - `fine_gain_insufficient`;
  - coarse median = 5.368 px;
  - refined median = 5.434 px;
  - gain = -0.066 px;
- neural pose:
  - inference ~2.55 ms;
  - filtro detectado;
  - `pose_candidates=0`;
  - `neural_pose_filter_snap_rejected`.

Diagnóstico:
- `base_core_verified` confundia "há luz dentro da ROI" com "ROI centralizada";
- o fallback podia publicar a pose estrutural aproximada como lock luminoso;
- o snap neural também perdia filtros trapezoidais válidos porque dependia
  somente do gerador estrutural estrito.

Implementação:
- landmark passa a publicar residual real centro observado x centro projetado;
- base-core só vira alinhamento pronto quando pelo menos 3 landmarks por ID
  existem e TODOS ficam dentro do limite geométrico residual já existente;
- caso contrário, core luminoso permanece apenas evidência de emissão:
  `base_core_emission_only`;
- sem alinhamento fino válido, o resultado luminoso não substitui o lock
  estrutural e `spatial_alignment_ready` permanece falso;
- snap neural tenta primeiro hipóteses estritas;
- se houver zero hipóteses, usa fallback LMEDS exclusivo do prior neural;
- o snap por anchors da CNN continua sendo o gate final dessa hipótese;
- treinamento/validação D-067 usa o mesmo gerador runtime.

Regressões novas:
- quadrilátero trapezoidal com zero hipóteses estritas precisa gerar hipóteses
  neurais LMEDS;
- runtime neural precisa consumir essas hipóteses;
- um único anchor acima do limite residual impede `precise=true`;
- todos os anchors dentro do limite permitem preservar a pose-base.

CI:
- compilação PASS;
- testes de tracking neural PASS;
- regressões luminosas PASS;
- pipeline latency PASS;
- demais gates focados anteriores PASS;
- workflow amplo continua vermelho apenas no bloco histórico
  `Run F3 object tracking tests`, já conhecido.

Resultado:
- IMPLEMENTADO;
- RETESTE FÍSICO PENDENTE.

Não repetir:
- não usar presença de luz dentro da máscara como prova de centralização;
- não aumentar padding para mascarar erro geométrico;
- não relaxar o gerador estrutural global;
- não retreinar CNN para corrigir um problema de associação do filtro;
- não alterar Hybrid/energia/state machine para compensar geometria ruim.


---

## 06/10/2026 — D-070: homografia 3x3 do filtro + reacquisition absoluto

Reteste de origem:
- projeto `CM_500_L`;
- CHECK H1;
- D-069 funcionou: não houve falso LOCK ESTÁVEL;
- UI: `LOCK ESTRUTURAL • ALINHANDO SEGMENTOS`;
- H1 fisicamente emitindo, mas máscaras ainda deslocadas.

Evidência:
- tracking frame 334:
  - `source_type=neural_filter_pose`;
  - `reason=locked_temporal`;
  - rotação ~0.123°;
  - escala ~0.92758;
- neural:
  - filtro detectado = 1;
  - candidatos = 6;
  - modo = `relaxed_similarity_lmeds`;
  - snap = 122.99 px;
  - max snap = 180 px;
  - confiança ~0.3167;
- D-069:
  - `base_core_emission_only=true`;
  - residual mediano = 9.881 px;
  - residual máximo = 19.61 px;
  - limite = 12 px;
  - `alignment_ready=false`;
- refinamento luminoso:
  - 7 ON esperados;
  - 3 landmarks locais;
  - 0 matches finais;
  - `base_core_alignment_residual_too_high`;
- D-025 no mesmo frame:
  - homografia de filtro disponível;
  - erro médio base ~13.87 px;
  - p95 ~72.20 px;
  - ECC corretamente não promovido.

Diagnóstico:
- o sistema já sabia quando NÃO estava alinhado;
- faltava uma representação geométrica capaz de modelar o trapézio/perspectiva
  do filtro;
- o LK temporal podia perpetuar indefinidamente a aproximação affine inicial.

Implementação:
- suporte interno a transformação planar 2x3 ou 3x3;
- CNN continua escolhendo a correspondência/orientação dos cantos;
- os quatro pontos físicos do filtro geram
  `cv2.getPerspectiveTransform(current, canonical)`;
- a homografia CURRENT -> CANÔNICO é preservada no resultado e no estado do
  tracker;
- placa e 28 máscaras usam a inversa dessa homografia para voltar ao RAW;
- frame de análise usa `warpPerspective` quando H existe;
- continuidade temporal compõe o movimento LK sobre H sem descartá-la;
- refinamento luminoso por IDs corrige somente o residual no espaço canônico;
- enquanto `alignment_ready=false`, cache/LK não impedem nova aquisição
  absoluta CNN + filtro;
- quando o lock luminoso fica pronto, reacquisition forçado é desligado.

Telemetria:
- `projective_pose_ready`;
- `projective_reprojection_mean_px`;
- `projective_reprojection_max_px`;
- `geometry_transform_type`;
- `geometry_space`;
- `absolute_reacquire_required`;
- modos de refinamento fino `projective_coarse_verified`,
  `projective_similarity` e `projective_translation`.

Testes focados:
- transformação projectiva de quadrilátero;
- homografia do prior neural;
- refinamento projectivo por landmarks;
- reacquisition absoluto enquanto alinhamento pendente;
- projeção real das máscaras pela inversa H;
- compile, neural, D-025, luminous, sync, ROI parity, D-042 e strict mask PASS.

CI amplo:
- o bloco histórico `Run F3 object tracking tests` permanece vermelho com o
  mesmo conjunto de falhas já existente antes de D-070;
- nenhum novo fail focado foi introduzido pela D-070.

Resultado:
- IMPLEMENTADO;
- RETESTE FÍSICO PENDENTE.

Não repetir:
- não voltar a projetar as ROIs pela affine quando a homografia existir;
- não deixar `locked_temporal` perpetuar pose estrutural ainda não validada;
- não relaxar o gate de 12 px para esconder erro;
- não retreinar a CNN para compensar perspectiva;
- não transferir autoridade semântica para tracking/homografia.


---

## 06/10/2026 — D-071: preservar cantos físicos perspectivados do filtro

Reteste de origem:
- projeto `CM_500_L`;
- H1 fisicamente aceso;
- D-070 ativo;
- UI corretamente fail-closed em
  `LOCK ESTRUTURAL • ALINHANDO SEGMENTOS`;
- máscaras ainda deslocadas dos segmentos reais.

Evidência:
- `projective_pose_ready=true`;
- `selected_snap_error_px=120.663`;
- `confidence=0.3296`;
- `mask_geometry_space=canonical_projective`;
- `spatial_alignment_ready=false`;
- 7 ON esperados, apenas 3 live ON confirmados;
- tracking luminoso:
  - 2 componentes;
  - 0 landmarks locais;
  - 0/7 cores validados;
- D-025:
  - mean error = 47.11 px;
  - p95 = 289.17 px;
  - ECC = 0.1249;
  - sem refinamento promovido.

Diagnóstico:
- D-070 transportava corretamente uma homografia 3x3 até as 28 máscaras;
- a falha estava ANTES da homografia;
- o detector escuro descartava a perspectiva real ao converter o contorno para
  `minAreaRect + boxPoints`;
- portanto a homografia era exata para quatro cantos artificiais.

Implementação D-071:
- `_quad_from_points()` preserva um quadrilátero real de quatro pontos;
- nova extração de cantos:
  `convexHull -> approxPolyDP -> quadrilátero convexo`;
- o detector continua usando `minAreaRect` para área/aspect/score;
- quando o quadrilátero real existe:
  `corner_source=contour_quad`;
- se a extração falhar:
  `corner_source=min_area_rect_fallback`;
- fallback retangular pode sustentar pose affine estrutural, mas não publica
  homografia projectiva produtiva;
- telemetria neural passa a incluir:
  - `filter_corner_source`;
  - `filter_points`;
  - `neural_anchor_points`;
  - `filter_corner_errors_to_neural_px`;
  - `filter_corner_error_mean_px`;
  - `filter_corner_error_max_px`.

Regressões novas:
- quadrilátero trapezoidal não pode ser retangularizado;
- detector sintético precisa recuperar os cantos físicos do trapézio;
- fallback `minAreaRect` não pode publicar homografia;
- DEBUG precisa expor quatro cantos e erro contra anchors neurais.

CI do commit D-071:
- compile F3 isolation modules PASS;
- F3 neural geometry tracking PASS;
- pipeline latency PASS;
- D-025 homography PASS;
- D-025 diagnostic presentation PASS;
- luminous F3 tracking PASS;
- live visual sync/startup PASS;
- ROI geometry parity PASS;
- D-042 semantic presence PASS;
- strict mask/segregation PASS;
- bloco amplo histórico `Run F3 object tracking tests` continua com exatamente
  os mesmos 7 FAIL + 1 ERROR do baseline D-070, sem nova regressão D-071.

Resultado:
- IMPLEMENTADO;
- RETESTE FÍSICO PENDENTE.

Não repetir:
- não usar `projective_reprojection=0` como prova de que o filtro físico foi
  localizado corretamente;
- não alimentar homografia com `boxPoints(minAreaRect)`;
- não reduzir/aumentar thresholds para compensar canto físico errado;
- não retreinar CNN para corrigir geometria perdida pelo OpenCV;
- não mover autoridade semântica para o tracker.


---

## 07/10/2026 — D-072: snapshot atômico para NG com tracking ON

Modo:
- tracking ON;
- projeto `CM_500_L`;
- sequência real H1 -> BLUE.

Resultado físico de origem:
- H1 alinhou e foi aprovado;
- BLUE foi alcançado;
- BLUE defeituoso com `MASK_024` apagada foi corretamente reconhecido como
  27/28 e gerou NG;
- no momento da apresentação do NG, o frame congelou mas as máscaras saíram dos
  segmentos físicos e o visor passou a refletir classificações visuais antigas.

Evidência:
- frame terminal: `ng_evidence_frozen`, id 1481;
- análise produtiva:
  - `approved=false`;
  - `reason=check_hibrido_divergente`;
  - 27/28 conformes;
  - falha persistente única = `MASK_024`;
- alinhamento produtivo da análise:
  - `spatial_alignment_required=true`;
  - `spatial_alignment_ready=true`;
  - `spatial_alignment_source=luminous_segment_grid`;
  - `tracking_geometry_reference=luminous:CHECK_002`;
  - `tracking_snapshot_explicit=true`;
- estado visual congelado divergiu da análise e listou várias máscaras como
  falha.

Diagnóstico:
- o worker de tracking já criava `raw_frame + geometry + analysis_frame` no
  mesmo snapshot;
- o semantic worker consumia corretamente `raw_frame + geometry`;
- porém devolvia ao auto-check apenas `analysis_frame + analysis + context`;
- portanto o NG armazenava o frame interno alinhado/canônico e perdia a
  geometria RAW que realmente sustentou a decisão;
- a janela congelava `_display_last_overlay_context`, que podia pertencer a
  outro repaint/latest-frame;
- o repaint terminal só substituía classificações se
  `live_luminous_only=false`, permitindo semântica visual stale.

Implementação:
- `_run_live_semantic_job()` devolve também `raw_frame` e
  `tracking_geometry`;
- o precomputed payload transporta os dois sem reconsultar estado live;
- o auto-check congela o RAW do payload;
- `frame_id` é derivado do `frame_token` do próprio snapshot;
- nova evidência pendente:
  `_display_f3_pending_ng_tracking_geometry`;
- `montar_contexto_overlay_snapshot_display_f3()` aceita geometria rastreada
  explícita e projeta essa geometria para a rotação visual sem consultar o
  tracker live;
- `freeze_ng_evidence()` aceita `overlay_context` explícito;
- o terminal renderer sempre substitui o espelho anterior pelas
  `effective_classifications` da análise final;
- o snapshot NG persiste `tracking_geometry` e `overlay_context`;
- DEBUG técnico prefere a geometria da evidência congelada à geometria live.

Contrato D-072:

~~~text
TRACKING/SEMANTIC SNAPSHOT N
  raw_frame N
  geometry N
  analysis N
  frame_token N
        |
        +-> NG confirmado
               |
               v
        FROZEN NG SNAPSHOT N
          câmera = raw_frame N
          ROIs   = geometry N
          cores  = analysis N
          vermelho = confirmed_failed N
~~~

A câmera física pode continuar avançando somente para presença/EMPTY, mas nada
do frame N+1 pode alterar a evidência visual terminal N.

Regressões:
- semantic payload preserva RAW e cópia independente da geometria;
- auto-check exige RAW antes do registro NG;
- snapshot overlay rastreado ignora geometria fixa quando existe geometria
  explícita do frame;
- freeze prefere contexto atômico ao último overlay live;
- repaint terminal substitui classificação live stale pela análise final;
- DEBUG congelado prefere geometria da evidência à geometria live.

CI:
- passo dedicado `Run D-072 atomic NG snapshot regressions`: PASS;
- todos os gates focados anteriores até strict mask/segregation: PASS;
- bloco amplo histórico permanece com os mesmos 7 FAIL + 1 ERROR já existentes.

Resultado:
- IMPLEMENTADO;
- RETESTE FÍSICO PENDENTE.

Não repetir:
- não reconstruir evidência NG usando `camera_frame_atual`;
- não usar `analysis_frame` alinhado como frame visual terminal quando tracking
  ON dispõe do RAW correspondente;
- não usar `_display_last_overlay_context` como autoridade da geometria do NG;
- não manter `live_visual_classifications` antigas depois que a análise
  terminal foi confirmada;
- não parar a aquisição da câmera: EMPTY/rearme continuam live;
- não alterar D-065/D-066 para resolver problema de apresentação.

---

## 07/10/2026 — Reteste pós-D-072: H1 desalinhado com Rastreamento Automático LIGADO

**Escopo obrigatório deste defeito:** somente **Rastreamento Automático do Display F3 LIGADO**.

O comportamento com **Rastreamento Automático DESLIGADO** pertence a outro
caminho operacional e não deve ser alterado, ajustado ou usado como alvo desta
investigação.

**Resultado físico:** FAIL DE ALINHAMENTO — o reteste terminal D-072 não chegou
a ser executado.

Cenário:
- projeto `CM_500_L`;
- CHECK lógico H1;
- câmera 1920x1080;
- visual 180°;
- placa presente;
- H1 fisicamente aceso;
- máscaras visivelmente fora do centro dos segmentos reais;
- UI permaneceu em
  `LOCK ESTRUTURAL • ALINHANDO SEGMENTOS • MÁSCARA CLÁSSICA`.

Evidência do DEBUG técnico:
- frame manual congelado: `1151`;
- resumo do clique: 3 máscaras live ON e 23 OFF;
- gate produtivo bloqueado por energia considerada OFF;
- tracking:
  - `enabled=true`;
  - `locked=true`;
  - frame `1138`;
  - `source_type=neural_filter_pose`;
  - `reason=locked_neural_filter_pose`;
  - rotação ~3.321°;
  - escala ~0.92935;
- prior neural / filtro:
  - `filter_corner_source=contour_quad`;
  - `selected_snap_error_px=134.306`;
  - limite de snap = 180 px;
  - confiança ~0.2539;
  - erro dos quatro cantos contra os anchors neurais:
    69.368 / 185.439 / 254.799 / 332.456 px;
  - erro médio = 210.516 px;
  - erro máximo = 332.456 px;
  - apesar disso, `projective_pose_ready=true` e reprojeção interna ~0.0001 px;
- refinamento luminoso:
  - 7 segmentos ON esperados;
  - 6 componentes luminosos observados;
  - validação base-core = 3/7, mínimo exigido = 4;
  - somente 1 landmark luminoso local;
  - coarse match = 5;
  - final match = 0;
  - `fit_failure_stage=refined_affine_rejected`;
  - `luminous_grid_not_fitted`;
- autoridade espacial:
  - `spatial_alignment_required=true`;
  - `spatial_alignment_ready=false`;
  - `spatial_alignment_source=projective_filter_structural`;
- pipeline observado:
  - worker de tracking ~559.66 ms de idade;
  - semântica usou frame 1118 quando a câmera já estava no 1144;
  - gap = 26 frames;
  - idade total semântica ~925.17 ms;
  - `normal_fresh=false`;
  - `accepted_for_runtime=false`.

Leitura técnica:
- o fail-closed está funcionando: o sistema NÃO declarou alinhamento espacial
  pronto e não registrou H1 com geometria ainda incorreta;
- o problema está no caminho de tracking ON antes da decisão semântica terminal;
- o lock estrutural `neural_filter_pose` aceitou uma pose grosseira cuja
  geometria ainda divergia fortemente dos anchors neurais;
- a reprojeção projectiva próxima de zero não prova alinhamento físico, pois ela
  mede a consistência da homografia com os próprios quatro cantos fornecidos;
- o refinamento luminoso percebeu a inconsistência e rejeitou a pose em vez de
  promovê-la;
- a idade/gap do pipeline também precisa permanecer sob observação, pois pode
  agravar o deslocamento visual entre o frame live e a última geometria
  publicada.

Impacto sobre D-072:
- D-072 continua **IMPLEMENTADA / PENDENTE DE RETESTE FÍSICO**;
- este teste não chegou ao BLUE/NG e portanto não valida nem invalida o freeze
  terminal atômico;
- o bloqueio atual ocorre antes: aquisição/alinhamento H1 com tracking ON.

Próxima investigação:
- atuar somente no proprietário geométrico do tracking ON;
- revisar aceitação/seleção do quadrilátero estrutural e sua coerência com o
  prior neural antes de publicar a pose;
- medir a influência da idade da geometria sobre o preview;
- preservar o refinamento luminoso fail-closed;
- NÃO alterar Hybrid, regras ON/OFF, autoridade de energia, CHECKS ou thresholds
  semânticos para compensar geometria ruim;
- NÃO modificar o caminho com Rastreamento Automático DESLIGADO.

---

## 07/10/2026 — D-073: gate do snap passa a validar a pose projetiva publicada

**Escopo:** somente Rastreamento Automático LIGADO.

Correção aplicada ao defeito físico registrado no reteste pós-D-072.

Diagnóstico consolidado:
- a pose neural estrutural era aceita por `selected_snap_error_px=134.306`
  contra limite 180 px;
- esse valor pertencia ao affine usado para orientar a correspondência;
- os cantos projetivos realmente publicados tinham erro médio 210.516 px e
  máximo 332.456 px contra os anchors neurais;
- portanto o gate validava uma geometria e o renderer/ROI recebia outra;
- o luminous tracking detectava a inconsistência depois e falhava fechado em
  `refined_affine_rejected`.

Implementação D-073 em `display_f3_object_tracking.py`:
- constrói a homografia candidata antes da seleção final;
- mede os quatro `current_points` projectivos contra os quatro anchors neurais;
- `snap_error_px` passa a representar a geometria que será publicada;
- `affine_snap_error_px` fica explícito apenas como diagnóstico;
- `projective_snap_error_px`, `projective_corner_error_max_px` e
  `snap_source` tornam a decisão auditável;
- candidato projetivo acima do mesmo `runtime_max_snap_error_px` é rejeitado
  com `neural_pose_projective_snap_rejected`;
- não foi criado novo threshold;
- fallback/reacquisition já existentes continuam responsáveis pela próxima
  tentativa.

Regressão adicionada:
`test_projective_pose_rejects_geometry_that_only_affine_snap_accepts`.

CI focado:
- neural geometry tracking: PASS;
- pipeline latency: PASS;
- D-025: PASS;
- luminous tracking: PASS;
- live visual sync: PASS;
- D-072 atomic NG: PASS;
- ROI parity: PASS;
- D-042: PASS;
- strict mask/segregation: PASS.

Bloco amplo histórico:
- 127 testes;
- 7 FAIL + 1 ERROR;
- mesma lista conhecida do baseline anterior;
- nenhuma falha nova causada pela D-073.

Estado: **IMPLEMENTADA / PENDENTE DE RETESTE FÍSICO**.

Não repetir:
- não usar reprojeção ~0 da própria homografia como prova de alinhamento físico;
- não validar affine e depois publicar homografia sem validar seus cantos;
- não compensar geometria ruim alterando Hybrid, energia ou thresholds ON/OFF;
- não alterar o caminho com Rastreamento Automático DESLIGADO.

## 23/10/2026 — D-079: manter pose H1 validada até saída da placa

**Estado:** CÓDIGO ALTERADO / RETESTE FÍSICO PENDENTE.

O H1 com `luminous_segment_grid` e >=3 IDs distintos validados registra
pose CURRENT→CANÔNICO por placa. Com tracking ON, BLUE/USB/FM/AUX podem
reutilizar somente essa transformação após conclusão do H1, sem exigir
segmentos luminosos para recalibrar em cada CHECK. A origem própria
`h1_cycle_luminous_geometry` não é nova prova óptica; mantém
`evidence_current=False`. Reset de pose por rearme ou configuração descarta a
âncora. Presença, energia e julgamento continuam isolados da pose reutilizada.

A rede neural de pose existente continua como prior na aquisição H1. Não foi
adicionado modelo de classificação de imagem completa ou retreinamento neural;
essas opções requerem dataset de banco físico e validação separada.

**Próximo teste:** verificar se o H1 alinha com cada nova PCI, permanece alinhado
até AUX mesmo nas fases sem luz e invalida corretamente após remoção e EMPTY.

**Integração no auto-check:** o gate de stale lock reconhece somente a origem
`h1_cycle_luminous_geometry` com H1 efetivamente concluído, mesmo CHECK e
alinhamento espacial pronto. LOCK temporal comum permanece bloqueado.

## 23/10/2026 — D-080: prioridade de pose para H1 curto

H1 de ~3 s: o worker observado durou 3417,21 ms no alinhamento e perdeu a janela
física. Apenas no primeiro CHECK H1 com rastreamento ON, o alinhamento faz
neural/ORB e refino luminoso sem AKAZE/template estrutural mais caro. Falha
continua sem LOCK, aguardando frame atual; não altera critérios de OK/NG nem
autoridades de presença/energia. Outros CHECKS seguem fallback completo.
**Reteste físico obrigatório:** H1 com máscara alinhada antes de 3 s, saída
para BLUE somente se H1 julgado, nova placa com outra posição.

## 23/10/2026 — D-081: handoff raw semântico/energia de BLUE intermitente

H1 passou com rastreamento ON e pose alinhada. BLUE real tinha MASK_024
esperado ON e fisicamente OFF; o diagnóstico registrou gate físico powered,
mas outro snapshot ficou neutro `0/30` e bloqueado ao coincidir com fase
OFF do pisca. O worker de semântica entregava RAW congelado, porém o campo
que o gate energético usa ainda apontava para o RAW latest-frame. Corrigido
esse emparelhamento durante o consumo de `ready_semantic`; após a análise,
a autoridade volta ao RAW live. Não força NG, não reaproveita semântica de
frames stale fora da janela já existente. Exigir reteste real BLUE NG e OK.

## 23/10/2026 — H1 tracking ON: 29/30 por MASK_021 com conflito semântico

Modo: tracking ON.
Cenário: CM_500_L, H1 nominal, contorno/máscaras alinhados e energia ON.
Sintoma/evidência: H1 AGUARDANDO; 29 conformes, uma incerta
(`MASK_021`, esperado OFF). Snapshot híbrido: CNN OFF 0,722676
versus físico same-mask ON 0,608, `strong_source_conflict`.
Gate produtivo liberado; policy `SEARCHING/classificacao_hibrida_incerta`.
Gabarito exato H1 30/30 no frame diagnóstico distinto, sem autoridade.
Hipótese: variabilidade geométrica/halo ou referência física local
discrepante para a máscara 021; não se demonstrou falha de scheduler.
Tentativa: inspeção da política D-065, sem alterar algoritmo nem thresholds.
Resultado: FAIL físico / PENDENTE DE RETESTE; ainda não existe solução
validada. Não promover 29/30 a OK, nem atribuir autoridade a gabarito exato.
Próximo passo: avaliar evidência e amostras same-mask da 021 em capturas
consecutivas com tracking ON/OFF antes de alteração semântica.

## 23/10/2026 — D-082: H1 29/30, fonte física ON sem emissão no núcleo

Modo: tracking ON. Revisado conflito MASK_021 neural OFF vs físico ON.
Implementada aferição empírica core same-mask (`inner_v_mean`),
disponível ao híbrido quando geometria móvel está ativa. Só faixas ON/OFF
reais não sobrepostas têm poder de desautorizar o classificador físico;
a CNN precisa concordar com a faixa óptica ou continua INCERTO.
Nenhum algoritmo de reconhecimento de imagem inteira nem threshold novo.
Tracking OFF permanece intacto. Pendente de reteste físico com H1 OK,
BLUE NG MASK_024, segmento ON indevido e baixa emissão.

**CI D-082:** suíte neural/same-mask no tracking branch (72 PASS antes de
adicionar caso explícito de ON indevido). NG em segmento esperado ON, conflito
forte preservado e H1 com halo simulado passaram. JIG permanece pendente.

## 23/10/2026 09:43 -04:00 — Reteste D-082 FAIL; D-083 arbitragem fraca

H1 ainda 29/30, mas a máscara problemática mudou de MASK_021 (agora
correta) para MASK_020. Lock/alinhamento e energia OK. Híbrido travou
com físico ON 0,9883 + núcleo 251,0306 (ON ref ≥106,2529, OFF ≤0),
CNN OFF fraco 0,606771 marcado `certain=true` pelo limiar OFF.
D-083 usa o limiar ON forte já calibrado no modelo para diferenciar
CNN fraca de desacordo realmente forte e priorizar físico same-mask
corroborado pelo núcleo, apenas com tracking ON. Não usar estado esperado
para arbitragem; NG real permanece. Nenhuma fonte nova ou loop.
**Estado:** reteste físico ainda pendente.

**Validação automática de D-083:** 77/77 testes neurais PASS (run 39964478950).
Suíte F3 ampla com 7 falhas e 1 erro preexistentes (run 39964479008).
Reteste real de H1 com rastreamento ON e BLUE NG MASK_024 continua pendente.

## 26/10/2026 — Etapa 2: fotografias reais com tracking opt-in

Seis PNGs reais de CM_500_L em
`tests/fixtures/display_f3/CM_500_L/` (commit `ac69c2a4`),
5 OK e 1 BLUE NG MASK_024. O operador já aplicou rotação de 180°.
Adicionados manifesto, teste de integridade, métricas fotométricas e
comparação BLUE com registro translacional diagnóstico; sem política OK/NG
nova e sem alterar runtime. A configuração canônica, CNN e poses geométricas
por fotografia não estão no repositório; por isso o replay semântico fica
BLOCKED de modo explícito, até fornecer esses recursos de engenharia.

## 26/10/2026 — Replay offline real: dataset íntegro, modelo/config ausentes

Run 40316106768: 81/81 PASS, seis imagens FullHD e rotação adicional 0°.
BLUE OK 40022 pixels V>=200, BLUE NG 32699; deslocamento relativo estimado
6,09/-55,086 pixels pela correlação luminosa. A diferença física existe,
mas a identidade MASK_024 exige geometria real para vincular a variação.
Classificação produtiva offline bloqueada: arquivo `odin_display_projects.json`
e assets privados (ONNX, CHECK photos e poses por imagem) ausentes.
Regra das duas tentativas: não alterar novos thresholds sem reproduzir
o defeito usando a foto real e o projeto/modelo originais.

## 26/10/2026 — Etapa 2: auditoria com configuração/ONNX real (somente offline)

ZIP privado recebido: projeto CM_500_L de 30 máscaras/5 CHECKS,
modelo ONNX íntegro e 5 fotos de referência. Replay CNN isolado sobre
os **JPGs de referência**, não sobre os seis PNGs de fixtures:
H1 26/30, BLUE 11/30, USB 30/30, FM 12/30, AUX 30/30.

A foto de referência BLUE tem luminosidade em posição distinta de seus
`mask_overrides_reference`: zero das 18 regiões ON contém pixels V>=200.
O modelo ONNX sozinho também manteve segmentos luminosos do H1 e FM em
INCERTO. A hipótese de 'foto congelada resolve tudo' não foi comprovada:
além da captura, geometria e arbitragem same-mask continuam necessárias.
Nenhuma alteração no runtime; não atualizar configuração produtiva com
estes dados sem validar os próprios frames de produção.

## 26/10/2026 — Etapa 2: estimador OFFLINE de geometria em snapshots

Para eliminar dependência de digitação manual das poses dos 6 PNGs, o
avaliador offline agora consegue estimar translação de geometria canônica
por correlação entre pixels luminosos e máscaras ON/OFF esperadas, avaliando
orientação 0/180 DAS MÁSCARAS, não da fotografia já rotacionada.
Requer evidência contrastante e rejeita giro ambíguo. Uma pose estimada
não vira LOCK do runtime: resultados semânticos são `PROVISIONAL`, nunca
validação de OK/NG industrial. ZIP privado é montado apenas em diretório
temporário; não versionado. Sem mudanças em F2/produção F3.

## 26/10/2026 — Etapa 2: 6 fotografias reais, geometria e híbrido

Replay privado completo: cinco imagens boas 30/30 na leitura fotométrica
diagnóstica, BLUE NG 29/30 somente MASK_024. Registro afim das máscaras
exigiu rotação 180°, escala aproximada X 0,74 / Y 0,79 e deslocamento.
Para o BLUE NG foi reutilizada a pose do BLUE OK, corrigindo apenas
o movimento interfoto (+6,-55) pixels.

A autoridade híbrida existente NÃO reproduziu os seis rótulos: ficou
INCERTA em 6/6, inclusive na MASK_024 defeituosa do BLUE.
Essa divergência não foi encoberta por thresholds ou aprovação de maioria.
O replay confirma que capturar fotos por si só não corrige a fusão.
Nenhum runtime produtivo foi alterado, e o ZIP não foi versionado.

## 26/10/2026 — Snapshots F3 Etapa 3: evidência por máscara antes da fusão

Os seis PNGs físicos do projeto CM_500_L já foram medidos na Etapa 2:
5 OK 30/30 em fotometria e BLUE NG 29/30 (MASK_024), mas 6/6
INCERTO na fusão híbrida. Uma translação isolada não resolve a pose,
que exigiu orientação das máscaras 180 graus e escala X/Y distintas.

A primeira intervenção da Etapa 3 é somente diagnóstico no replay
privado, incluindo núcleo ON/OFF calibrado, decisão CNN, proveniência
same-mask e motivo de bloqueio por MASK_ID. Preserva rastreamento OFF,
analisador F3, gate físico, política de NG e executor único. Não
considerar as 6 fotos aprovadas até novo replay real com o ZIP privado.

## 26/10/2026 — Etapa 3: ZIP privado reanalisado e correção restrita ao rastreamento ON

Arquivo privado `enviar(1).zip` recebido novamente e analisado **localmente**;
não versionar configuração, JPEGs nem ONNX. SHA-256 dos pesos confere
com os metadados. CHECKS salvos: H1, BLUE, USB, FM e AUX, 30 máscaras.

Inspeção offline independente do código de produção, sobre **as cinco fotos
de referência do próprio projeto** (não os seis snapshots reservados):
CNN classificou conforme H1 23/30, BLUE 12/30, USB 15/30, FM 12/30 e AUX
14/30. A maioria dos erros é ON real interpretado como INCERTO por causa
do limite ON calibrado `0.809613`; não baixar esse limite.
Todas as 27 máscaras que possuem par local ON/OFF apresentam separação
de intensidade média medida sobre seus próprios ROIs nas referências;
`MASK_020` não tem OFF e `MASK_002`/`MASK_003` não têm ON.
Esses valores são diagnóstico de referências, **não validação dos seis
snapshots de produção**.

Mudança limitada: em `src/platform/display_f3_neural_runtime.py`, com
geometria rastreada e par ON/OFF local fisicamente calibrado,
`physical_low_light` pode ser reconciliado ao estado ON/OFF do núcleo
quando não há veto neural forte. Se o núcleo indicar OFF em máscara
esperada ON, mantém divergência NG; CNN forte contrária, falta de par,
faixas sobrepostas e tracking OFF não ganham exceção. Não foram alterados
pesos, thresholds, F2, sequência, gates, temporização nem executor.

Pendente: executar as seis imagens reservadas do GitHub junto com o
ZIP privado e geometrias da Etapa 2 para verificar se os bloqueios
restantes podem ser resolvidos sem falso OK. A restrição de acesso
binário às imagens do GitHub neste ambiente impediu esse replay.

## 26/10/2026 — Reteste real H1 (tracking ON): 29/30, MASK_008 — correção pontual

Evidência do operador: `Texto colado(20261026-150130).txt` e captura
1920x1080, H1 visivelmente aceso. Placa PRESENTE/energia CONFIRMADA,
gate produtivo LIBERADO. Rastreamento H1 com 7/7 emissões associadas e
homografia experimental ECC estável (a ECC não participa da decisão).
Resultado H1: 29/30 máscaras, **MASK_008 INCERTA**, sem avanço.
A máscara tinha expected ON, física ON confiança 0.841, CNN INCERTA
P(ON)=0.626. O núcleo produziu OFF porque OFF ceiling=251.4503 e
ON floor=251.7147 (gap 0.2644 no canal V 8-bit), com leitura atual
251.3566. Esse núcleo quase saturado não fornece margem física
suficiente para vetar a classificação local multifeature.

Mudança restrita à qualificação `_same_mask_core_emission_evidence`:
só aceitar o núcleo binário como veto quando seu intervalo ON/OFF
contiver folga >=2 níveis V **e** >= à dispersão intra-classe observada
nos exemplos locais da mesma MASK_ID. Intervalos formalmente separados
mas mais estreitos do que essas variações são `unavailable` em vez de
OFF/ON autoritativos; não forçam aprovação e deixam a CNN e a prova
multifeature existente resolver sem falso veto. ON/OFF fisicamente
bem separados preservam os julgamentos e NG, inclusive MASK_024.
Sem mudança no limiar CNN, metadados, pesos, F2, clocks,
presença/energia, rastreamento OFF ou temporização.

Estado de validação: **PENDENTE DE RETESTE FÍSICO** com H1 OK
e BLUE NG MASK_024. Exigir registro da MASK_ID reprovada e
eventual decisão NG/OK; CI unitária não substitui placa física.

## 26/10/2026 — Reteste físico H1: bloqueio real MASK_020, não MASK_008

Segundo DEBUG do operador `Texto colado(20261026-151312).txt`.
A correção de saturação da MASK_008 teve efeito: essa máscara foi
`physical_resolved_neural_uncertain` = ON. O novo bloqueio único foi
**MASK_020**, expected ON, classificado INCERTO por
`strong_source_conflict`; CNN dizia OFF com p_OFF=0.504946 e
p_ON=0.495054, muito longe da evidência forte. Físico ON 0.9854,
separação 0.9907, distância ON=6.7607 versus OFF=1447.1783.
Núcleo estava em 251.0197, com OFF max 17.2862 e ON min 252.1907:
apenas ~0.5% abaixo do limite inferior da faixa ON, mas mais de
233 níveis acima da faixa OFF. Placa presente e energizada, 29/30,
1 incerta. A autoridade `f3_current_check_exact_photo` indicava 30/30,
porém é SOMENTE DIAGNÓSTICA e não entra na decisão. Visual live
usava mapa físico independente, não o híbrido, ocultando a MASK_020
da identificação na câmera.

Correção: em tracking ON, apenas para ON físico muito forte (confiança
>=0.95, separação >=0.95), com par ON/OFF local completo e fortemente
separado (gap>=100 no canal V), núcleo nos últimos 1% da faixa para ON
e CNN OFF realmente fraca (P_ON>=0.45 e confiança abaixo do ON
calibrado), a fonte física ON resolve a discordância. Não usa estado
esperado: ON inesperado continua NG. Sem par local, core insuficiente,
neural forte, tracking OFF e segmento físico OFF não são promovidos.
Mesmo frame segue exigindo prova de placa ligada; nenhum override de
gate, temporização, sequência ou pesos CNN. Status visual passa a
exibir explicitamente a MASK_ID INCERTA no início da faixa.

**Validação física PENDENTE**: repetir H1 real e BLUE NG/024 antes
de considerar a correção liberada. Testes de contrato não representam
validação com câmeras reais.

## 26/10/2026 — D-084 / Foto congelada por primeiro verde (F3 tracking ON)

**Solicitação de produção:** ao surgir pelo menos uma máscara verde na
câmera ao vivo, capturar o frame (não salvar JPEG nem tirar foto com outra
câmera), analisar ON/OFF das 30 máscaras congeladas, e voltar a acompanhar
a câmera após a decisão. Em H1 de cerca de três segundos, não esperar
um lote de leituras pesadas sobre frames escuros; para BLUE intermitente,
preservar a fase luminosa capturada mesmo que o preview já tenha apagado.

**Contrato implementado:** somente rastreamento ON e geometria com LOCK /
alinhamento válido. No *único worker HIGH* de tracking, a amostra leve
existente de emissão da câmera calcula os verdes do RAW e ROIs daquele
mesmo frame. Zero verdes -> não enfileira CNN. Primeiro verde ->
snapshot RAW + geometria + frame de análise + token imutáveis, enviado ao
único worker semântico; não recebe mais jobs semânticos enquanto houver
outro em voo. Ao receber resultado, o runtime avalia a captura congelada
para presença/energia e julgamento, sem substituir a câmera latest-frame.
Na próxima oportunidade, pode capturar novo frame. Em CHECK intermitente,
o snapshot com evidência luminosa explícita mantém o hold temporal já
limitado por idade/gap e CHECK atual.

**Segurança:** o primeiro verde dispara CAPTURA, **não aprovação**. As regras
de 30/30, falha inesperada ON, proteção contra OFF/transição, confirmação
de defeito intermitente, segregação terminal e rearmamento permanecem.
Um frame inicial com apenas um LED ON pode estar no meio do acendimento;
por isso não dispensar confirmação produtiva de NG. O primeiro snapshot
válido pula apenas a espera artificial de transição para a análise do
CHECK; não pula gate físico/energia, manual entry, nem critérios semânticos.
Tracking OFF e F2 preservados. Nenhum novo timer, thread, câmera, fila,
modelo, threshold ou persistência de imagem.

**Validação física: PENDENTE**: verificar H1 OK em até três segundos,
BLUE OK, BLUE NG MASK_024 e retrigger após voltar da análise. Incluir
identidade de frame de captura e idade no DEBUG de produção.

## 26/10/2026 — Reteste D-084: operador informou que captura não mudou o comportamento

**Resultado físico informado:** "Acho que não foi não, continua a mesma
coisa". **FAIL funcional relatado**, sem novo DEBUG/frame ID. O commit D-084
passou nos testes, porém o gatilho estava somente dentro de
`_run_live_tracking_heavy_job`, DEPOIS de `align_frame_for_f3` e warp.
Portanto a detecção de verde não eliminava o custo de localização pesada;
a preview latest-frame já conhecia o verde enquanto a análise aguardava.

**Correção do caminho quente (somente tracking ON):** após renderizar o
preview, usa exatamente a amostra luminosa cacheada da imagem exibida.
Se a geometria pertencer ao CHECK atual, estiver validada há no máximo
600 ms / 10 frames, e houver pelo menos um verde amostrado no mesmo
token, congela uma cópia do RAW e envia imediatamente para o mesmo
executor semântico HIGH com ROIs do último tracking confirmado.
Sem repetir ORB/warp nessa captura; sem outro worker, nem nova aprovação.
Frames escuros/sem lock/pose stale continuam no caminho de tracking pesado.
O retorno continua versionado e passa pelos gates produtivos habituais.

**PENDENTE reteste físico:** registrar `_display_f3_first_green_snapshot_debug`
(`capture_path=preview_green_direct_to_semantic`) e
`_display_auto_last_decision_trace.frozen_tracking_snapshot`, medir
H1 e verificar BLUE NG MASK_024. A correção não garante o primeiro LOCK
quando ele próprio custar mais que a janela de H1.

### Complemento do reteste D-084 — hold visual e telemetria da foto rápida

A fotografia agora usa a amostra de verde do preview com frame/token iguais.
Quando `preview_green_direct_to_semantic` dispara, o último frame exibido
fica **visualmente congelado** durante a CNN; camera service e gates
continuam processando RAW/latest. A imagem libera ao término do worker,
na troca do CHECK ou após 2,5 s de limite de apresentação, sem suspender
nenhum processamento. Este hold de análise é distinto do freeze NG terminal.

`DEBUG TÉCNICO` agora coleta `first_green_snapshot` do runtime com
`capture_path`, `frame_token`, `pose_age_ms` e `mask_ids`.
Se esse campo estiver ausente, não houve captura no caminho rápido; os
logs de pose e de espelho live permitem investigar o bloqueio. **Ainda
pendente de teste físico na máquina.**

## 26/10/2026 — D-084 PASS físico / D-085 correção do espelho geométrico

Testes reais do operador, com rastreamento automático F3 ligado e captura
por primeiro segmento verde:
- Tela `image(20261026-164525).png`: placa OK passou pelos cinco CHECKS;
  Total 1 / OK 1 / NG 0, indicador PLACA APROVADA.
- Tela `image(20261026-164637).png`: placa NG interrompida em BLUE,
  H1 concluído, `29/30`, **MASK_024 esperado ON / detectado OFF**;
  Total 2 / OK 1 / NG 1, indicador PLACA NG.

**D-084 validada funcionalmente** para essa amostra de duas placas; não
declarar latência medida, nem certificação estatística.

**D-085**: o visor desenhava barras não correspondentes às que a câmera
ao vivo exibia. A causa não era a CNN: o esquema A..G podia usar ordem
numérica MASK_ID sem a topologia de barras da geometria rastreada. O
snapshot NG com tracking ON não publicava `readout_slot_mask_ids`;
no frame live, o mapeamento vinha da geometria canônica em vez da
geometria móvel exibida. Agora o visor deriva os 28 slots da mesma
lista `visual_masks` e da mesma rotação do frame para tracking ON live
e frozen. O latch NG atualiza o visor com o snapshot visual atômico
antes de congelá-lo.

**PENDENTE**: reteste físico de paridade câmera/visor em OK e NG/024.
Nenhuma alteração no julgamento híbrido ou F2.

## 26/10/2026 — D-086: NG congelado após troca e recaptura de EMPTY

Operador confirmou BLUE NG MASK_024 e informou que o resultado permanecia
congelado mesmo após atualizar a foto PLACA FORA DO SUPORTE.

Análise do controle: o guard de rastreamento permitia retorno antecipado
quando `locked=True` e `evidence_current=False`, antes de percorrer
a verificação do suporte vazio durante rearme. A última pose de uma placa
não significa ocupação atual do suporte. Durante o handoff terminal,
`waiting_empty` e `waiting_new_board` agora precedem esse filtro:
o frame RAW recente segue para a única autoridade física de rearme, sem
recalcular CHECK nem restaurar estado de outra placa. Confirmação EMPTY
em 2 leituras continua obrigatória; nenhuma simplificação de segurança.

O DEBUG TÉCNICO agora expõe `terminal_rearm` para saber se a análise de
EMPTY está realmente consumindo frames ou sem separação fotométrica.
**Reteste físico pendente**, sobretudo caso de troca rápida em que
nenhum frame de EMPTY é observado.

## 26/10/2026 — D-087 / falha visual do congelamento por primeiro verde

A função `_f3_snapshot_preview_hold_active` havia sido colocada na
classe Window, porém o tracking ON instala diretamente
`tracked_window_update` na instância real e ignora a versão da
classe. Assim a imagem continuava sendo redesenhada apesar de haver
snapshot em análise. Outra inconsistência: `geometry_token=id(geometry)`
produzia uma cache key incompatível com a exigida no disparo rápido
(`("tracked", id(geometry))`), e o contexto não era salvo na janela.

Corrigida a precedência do hold no renderer ativo, o token compartilhado
e a publicação da mesma amostra à captura. Não criar segundo timer/
worker, não alterar ON/OFF, NG/OK, referências, F2 ou tracking OFF.
**Reteste físico pendente** para verificar se o hold é visível nas
capturas rápidas e se libera após decisão ou após 2,5 s de proteção.

## 26/10/2026 — D-088 / estado OFF sem LOCK e visor com luz fantasma

**Relato real:** captura `image(20261026-173944).png` com a placa no suporte
e display apagado, aparentemente igual à referência de PLACA DESLIGADA.
A câmera dizia `RASTREAMENTO F3 • PROCURANDO PLACA • h1_fast_acquisition_unlocked`
e não mostrava nenhuma máscara; o estado continuava `IDENTIFICANDO...`,
enquanto o visor esquemático exibia várias barras verdes de uma amostra
anterior. **FAIL físico de apresentação**, sem DEBUG de identidade/score.

**Causas verificadas no código:**
1. Com tracking ligado, a ausência de LOCK bloqueia o processo semântico por
segurança, mas também deixa de atualizar normalmente o rótulo informativo da
referência física OFF/EMPTY.
2. O caminho `tracked_window_update` desenhava RAW sem ROIs quando não havia
LOCK, porém não invalidava a memória luminosa do `VISOR DO DISPLAY`.
Assim surgiam verdes sem qualquer máscara correspondente na câmera.

**Correção D-088:** o visor neutraliza a evidência luminosa imediatamente na
perda de LOCK, mantendo o arranjo de 28 barras + FM + decimal. A autoridade
física existente observa OFF/EMPTY no worker HIGH já instalado, no máximo
uma vez a cada 650 ms, publicando a informação no Tk somente a partir de
resultado recente e mantendo `allow_auto=False`. Um candidato de CHECK sem
LOCK não é promovido a decisão; não há novo classificador, executor ou
mudança em CNN, conformidade e segurança de NG/rearme.

**Estado:** testes de código aprovados na suíte neural; o reconhecimento
da foto real e a paridade visual durante acendimento continuam **PENDENTES
DE RETESTE** no JIG. A referência pode permanecer INDEFINIDA se suas
evidências físicas não forem suficientes; não forçar `OFF` por ausência
de luz ou por simples ausência de LOCK.

## 26/10/2026 — D-089: terceiro H1 não segura foto; MASK_008 ainda incerta

**Evidência:** screenshot `image(20261026-180759).png` e DEBUG
`Texto colado(20261026-180802).txt`. Operador testou uma placa OK
aprovada, uma NG reprovada e terceira OK aguardando H1. A tela mostra
LOCK, sete segmentos verdes, 29/30 conformes e MASK_008 incerta.
`first_green_snapshot=null` mesmo com
`auto_decision_trace.frozen_tracking_snapshot=true` e
`snapshot_trigger_source=tracked_same_frame_live_green`.

**Causa:** a foto do tracking HIGH foi enviada antes do próximo repaint
da preview; somente a captura rápida pós-repaint criava
`_display_f3_first_green_visual_hold`. A future semântica já existente
bloqueava a rota rápida, portanto a análise usava snapshot mas a câmera
visual continuava viva/piscando.

**D-089:** antes de armar o hold visual, publicar na janela a foto RAW do
mesmo payload junto com a geometria exata do próprio worker. Depois disso
o renderer existente suspende repaints até retorno semântico ou timeout
visual de segurança. As duas rotas de captura usam o mesmo mecanismo
visual, com diagnóstico `capture_path` distinguindo worker/preview.

**Outro achado independente:** MASK_008 não fecha H1 por incerteza
genuína da autoridade híbrida. A foto de CHECK exato 30/30 não pode
substituir o híbrido sem regressão de NG. Nenhuma mudança de rótulo ou
threshold foi feita sem prova física. H1 deve repetir captura verde após
resultado SEARCHING, não esperar indefinidamente na captura antiga.

**CI:** 113/113 testes da suíte neural aprovados; as falhas de workflow
de arquitetura/ROI e Windows permanecem iguais às anteriores.
**Reteste real:** confirmar "FOTO CONGELADA • ANALISANDO CHECK" na
captura H1 e avanço OK; se continuar 29/30, avaliar nova evidência
da MASK_008 em frames reais, separadamente do hold visual.

## 27/10/2026 — D-090 / primeiro verde BLUE intermitente

Pedido: fotografar o primeiro segmento verde também no BLUE, congelar
a imagem apresentada e analisar as 30 máscaras do snapshot para evitar
observar a piscada durante o processamento.

Diagnóstico: os capturadores D-084 e D-089 já eram genéricos para o
CHECK atual, inclusive BLUE; já havia aceite temporal de snapshot
luminoso quando a fase ao vivo volta a OFF. Os dois caminhos armavam
latches visuais separados e dependiam de repaint adicional para
mostrar FOTO CONGELADA.

Mudança: uma rotina compartilhada de hold para preview e worker,
com legenda imediata, frame-token e máscara imutáveis e DEBUG
intermittent/trace de origem. Sem novo timer, job, thread, CNN,
limiar de aprovação ou alteração de persistência.

Segurança: uma foto com verde não basta para concluir BLUE NG
se outros segmentos ainda estiverem acendendo. Permanece a
autoridade semântica de fase ON íntegra e três confirmações de NG
em amostras ON. Testes verificam foto BLUE exibida antes do hold
e aceite da foto ON do mesmo CHECK durante a fase OFF posterior,
rejeitando CHECK diferente ou amostra atrasada.

CI neural 115/115 PASS. Reteste físico pendente.

## 27/10/2026 — D-091 / câmera e visor com vermelho stale no USB

**Evidência:** screenshot `image(20261027-120108).png`; display no
frame ao vivo visualmente apagado, geometria H1 mantida para a mesma
placa, fase USB ainda analisando, status de conformidade 17/30 com
divergências. Sobreposição da câmera e visor mostravam diversas barras
vermelhas, mas operador confirmou que NÃO era placa NG e que a decisão
produtiva estava correta.

**Causa no código:** em `_render_classic_luminous_preview` as máscaras
de `effective_confirmed_failed_mask_ids` tinham prioridade vermelha
sobre o estado óptico de `live_visual_mask_ids`, mesmo em preview live.
`_display_readout_mask_state` fazia a mesma coisa antes de consultar
a amostragem visual. Além disso, `aplicar_emissao_visual_ao_vivo_f3`
preenchia máscaras sem evidência atual usando mapas físicos obtidos
de outros frames/sem token.

**Correção:** D-091 reserva vermelho somente ao snapshot NG terminal
por `terminal_ng_evidence`, publicado no fluxo de freeze e repintura
terminal. A câmera ao vivo e o visor mantêm a mesma amostra de luz do
frame; OFF atual não conserva divergência vermelha antiga nem verde
físico de amostra defasada. ROIs não amostradas ficam neutras,
salvo evidência física comprovada do mesmo frame. Indicadores FM/decimal
seguem o mesmo contrato. Sem alteração de autoridade semântica.

**Validação:** regressões para render USB desligado, sem red/stale,
NG terminal vermelho, readout de 30 máscaras e exclusão de classes
físicas sem token de mesmo frame. Requer reteste físico na máquina.

## 27/10/2026 — D-092 / H1 28/30 reconhecido mas parado em NG 3/6

Relato: H1 real NG por MASK_017 e MASK_020 apagadas. No RAW rastreado
com análise produtiva o motor já confirmou 28/30 (5 ON / 25 OFF);
`auto_decision_trace.policy_decision=ng`,
`policy_reason=h1_hibrido_divergencia_confirmada`, energia produtiva
confirmada (5 votos, mínimo 4). A auditoria manual faz sua PRÓPRIA
reclassificação do frame posterior e mostrou gate bloqueado,
não representando o gate produtivo desse NG. O gargalo real era
`DISPLAY_AUTO_NG_STABLE_FRAMES=6`, longo para H1 ~3s.

Correção: módulo de prova `display_f3_ng_fast_confirmation.py`
independente da classificação. H1 com rastreamento e consenso
CNN + fonte física same-mask nas mesmas falhas, maioria dos ON
esperados realmente ON e sem qualquer INCERTO pode finalizar NG
em 3 tokens distintos, mesmo conjunto de falhas. Sem prova plena
recaí na confirmação normal de 6. BLUE mantém proteção intermitente;
nenhum threshold ONNX alterado; fotos antigas ou repetidas não
viram votos novos. Status intermediário diferencia validando NG
de NG terminal confirmado.

Suíte neural CI 119/119 PASS incluindo fluxo real de 4 entradas
101,101,102,103 (primeira repetida) ⇒ somente 3 evidências.
Reteste físico ainda pendente.

## 27/10/2026 — D-093 / FAIL físico D-092: apenas uma foto CNN H1

**Evidência real:** `image(20261027-124745).png` e DEBUG
`Texto colado(20261027-124750).txt`. H1 28/30 com 17/20 OFF;
`fast_ng_consensus=true`, apenas 1/3;
`registration_attempted=false`. O RAW decidido foi token 414,
a energia/espelho ao vivo registraram tokens posteriores, como
417/424, e a auditoria manual clicada usa frame 457 com outra energia.
Não é falha da CNN nem prova de que a placa está desligada.

**Causa da tentativa anterior:** D-092 ainda esperava três CNNs
frescas e independentes na janela física H1 de ~3 segundos.
A captura pelo primeiro verde é atômica e o caminho de CNN/track
é assíncrono; não há garantia de entregar três resultados.

**Correção D-093:** a mesma autoridade física canônica preserva,
em histórico limitado de 18 frames, votos same-mask que ela já
avalia no preview. O decisor de CHECK só usa a sequência como
corroboração de um snapshot CNN híbrido que já deu NG certo:
três tokens posteriores a ele, mesmo H1, energia/pose confirmados
e idêntico padrão por máscara, sem reclassificar cena ou repetir CNN.
Um retorno tardio do snapshot RAW ao gate não sobrescreve frames
físicos mais novos. Não criar loops/jobs/cache de imagem nem reduzir
segurança de BLUE, presença, H1 desligado ou tracking OFF.

**CI neural:** 121/121 PASS, incluindo pipeline terminal e retorno
de RAW antigo. **Reteste físico D-093 pendente.**

## 27/10/2026 — D-094 / D-093 FAIL em 2/3 mesmo com fontes distintas

O teste real CM_500_L/H1 mostra 28/30, MASK_017/MASK_020
em OFF, sem contador NG. `auto_decision_trace` do snapshot
frame 368: `fast_ng_consensus=true`, 2 tokens CNN e 1 token
físico qualificado, mas `fast_ng_distinct_frames=2`.
A D-093 já havia preservado evidência física, porém a soma
por `max(2,1)` ignorava a identidade distinta dos frames.

D-094 combina os tokens físicos e semânticos em um único
conjunto para confirmação. Os 3 votos exigem 3 capturas RAW
únicas e frescas do mesmo H1. A leitura física continua
dependendo de mesma máscara, padrão e gate; CNN mantém
consenso forte. Não usar 2/3 diretamente como NG.

**Reteste industrial D-094:** aguarda execução.

## 27/10/2026 — D-095 / sem LOCK e sem máscaras no início do H1

Reteste real após D-094 mostra painel `AGUARDANDO H1`, câmera
captando H1 brilhante, mas `RASTREAMENTO F3 • PROCURANDO PLACA`:
sem contorno nem máscaras verdes. DEBUG frame 629, worker 625,
`object_tracking.locked=false`, `reason=h1_fast_acquisition_unlocked`;
filtro escuro detectado, 0 componentes luminosos globalmente
identificados (`luminous_components_insufficient`), apesar de
`dynamic_range=235` e threshold 105,3.
O worker demorou 202ms e o FPS observado foi 14,73;
isso não demonstra por si só atraso da CNN.

No H1, `fast_acquire` corta os resgates AKAZE/template
full-HD; sem componentes separados, a aquisição dependia
de nova foto que só chegava no fim dos cerca de 3 s de H1.

D-095 acrescenta ao MESMO detector de pose luminosa a
corroboração por núcleos ON e correspondência por ID usando
a homografia/afim candidata do filtro atual. Não usar
retângulo genérico como prova, nem mostrar máscara fixa
durante SEARCHING. Reteste e tempo até primeiro LOCK
continuam pendentes.

## 27/10/2026 — D-095 FAIL parcial; D-096 diagnóstico do quórum de H1

Na foto real `image(20261027-140743).png` o sistema já
congelou captura H1, exibiu cinco acesos e reconheceu
MASK_017/MASK_020 OFF. O rastreamento foi obtido no
frame 341 (LOCK luminoso, cinco anchors, 227,53 ms de
worker), mas a decisão produtiva documentada é de frame
106, `policy_decision=ng`, com somente dois tokens
distintos de confirmação: câmera 106 e 122 (1 CNN + 1
físico). Não confundir frame manual 355 com o snapshot
do motor produtivo.

D-095 resolveu pelo menos a falta de LOCK naquele instante,
mas não encerrou o NG H1 no equipamento. A análise repetida
já superou duas tentativas: aplicar o protocolo de parada
de `AGENTS.md`, sem mudar thresholds, exigir novo
reconhecimento do texto H1 nem criar outra autoridade.

D-096 instrumenta o método canônico existente
`tokens_corrobacao_fisica_h1` com diagnóstico opcional,
somente leitura: contagem/tokens do histórico recente,
primeiro token rejeitado, motivos objetivos (idade
>45 frames, energia, presença, alinhamento, same-mask,
divergência de segmento), e tokens aceitos. A informação
aparece no `auto_decision_trace`. O cálculo e retorno
dos votos permanecem idênticos. Reteste físico pendente.

## 27/10/2026 — D-096 FAIL de campo, D-097 observabilidade da amostragem física

No reteste com H1 parcial e tracking ON, a CNN + árbitro físico confirmaram NG pelos segmentos 017/020 (`camera/288`, 28/30). O estado permaneceu `validando NG 2/3`. A telemetria D-096 comprovou **apenas um registro físico posterior** no buffer, `camera/300`, aceito. `history_exhausted_before_quorum` significa falta de amostras disponíveis — não veto do terceiro frame. Na auditoria subsequente a câmera já estava no frame 350; a tela preservava evidência anterior. Não se deve usar o frame 350 manual para invalidar o NG produtivo do 288 nem ignorar a exigência de capturas independentes.

Instrumentação D-097 no proprietário `F3PowerAuthority.apply`: eventos de append/substituição/atraso/reset/ausência de token, e contadores limitados por assinatura (projeto, CHECK). `auto_decision_trace.fast_ng_physical_sampling_diagnostics` e o campo live `power_history_sampling` do DEBUG manual os expõem, distinguindo snapshot semântico antigo dos eventos físicos recentes. Dados são observacionais, sem alterar 3/3, CNN, energia, tracking, scheduler ou UI de produção.

A próxima investigação deve distinguir se faltam chamadas físicas durante os ~3 s de H1, se o buffer está sendo limpo por presença não confirmada, ou se os frames disponíveis chegam após a fase H1. Não adicionar outro classificador ou reduzir quórum para 2. Reteste físico e isolamento de segurança pendentes.

## 27/10/2026 — D-097 FAIL reteste: falta de execução física durante semantic HIGH; D-098 pendente

Reteste físico `image(20261027-160649).png` / `Texto colado(20261027-160641).txt`: tracking ON e H1 com 5/7 segmentos acesos; CNN híbrida detectou `MASK_017` e `MASK_020` OFF, `policy_decision=ng`, frame semântico `camera/87`. Uma única confirmação same-mask `camera/101` (28 classificações) foi aceita. D-097 comprova `history_reset=1` exclusivamente na troca inicial de assinatura, `frame_added=1`, nenhum frame posteriormente rejeitado/limpo, e 2/3 até depois da mudança física de fase (clique manual em 137 não energizado).

A cadeia canônica mostra a lacuna: `F3RuntimeCoordinator._choose_path` seleciona `render_only` quando `_heavy_executor_busy`; `_render_preview_display_f3_once` não executa autoridade de energia/presença. A semântica HIGH ocupa o único executor; o buffer temporal D-093/D-094 só recebe uma observação física quando o ciclo completo finalmente volta a rodar. Não há três observações same-mask disponíveis durante H1 em três segundos. Não repetir mudanças de debounce, reduzir quórum, usar sampler visual como segunda autoridade ou reprocessar frame manual tardio.

Próxima intervenção arquitetural D-098 (não implementada): alimentar o MESMO proprietário de energia com dois snapshots físicos RAW distintos e frescos do CHECK enquanto o processamento semântico acontece, sem computação pesada no Tk, sem worker/timer adicional, com prova de presença/LOCK e check/frame coerentes e coleção de evidências limitada. O decisor continua o mesmo, com 3/3 e `effective_confirmed_failed_mask_ids`. Primeiro testar H1 NG e OK + BLUE NG MASK_024/OFF/rearme.

## 27/10/2026 — D-098 / janela RAW pós-CNN com inspeção física na mesma HIGH

O reteste `image(20261027-161846).png` / `Texto colado(20261027-161922).txt` confirmou H1 NG 017/020 em `camera/707`, mas `2/3`: histórico físico `120,218,304,721`, dos quais apenas 721 é posterior ao snapshot. O resultado manual tardio do próprio ID 721 não constitui prova adicional.

Corrigida a lacuna temporal sem diminuir 3/3: `F3PowerAuthority` mantém janela estritamente limitada de 2 fotografias RAW físicas posteriores ao snapshot H1, capturadas por `F3RuntimeCoordinator` quando o executor está ocupado (só cópia, sem imagem processada no Tk), identidade da câmera checada antes/depois, alinhamento/LOCK obrigatórios. O mesmo job HIGH que executa a CNN verifica as capturas com `_generic_live_mask_energy` da fonte física canônica e filtra os votos pela função `tokens_corrobacao_fisica_h1`. Ingestão ocorre exclusivamente na mesma autoridade física antes da decisão semântica, com idempotência por token e proteção de CHECK/rearme. Não cria worker, timer, nova regra de segmentação ou nova fonte de decisão.

`fast_ng_raw_burst_diagnostics` expõe captured/accepted tokens e estado para a próxima coleta de DEBUG. Testes direcionados D-098 e py_compile passaram no CI; cobertura total da suíte permanece bloqueada por falha tracking OFF em módulo fora do escopo. **Teste industrial D-098 pendente**, incluindo H1 NG/OK, H1 OFF, BLUE NG 024 e rearme.

## 27/10/2026 — D-099 teste explícito de H1 NG com uma captura; banner de avanço

Sem novo teste físico da D-098, o operador optou por **experimento 1/1** para o caso H1 NG de consenso híbrido forte. A alteração é exclusivamente no limiar `DISPLAY_AUTO_H1_CONSENSUS_NG_FRAMES` da via elegível de H1; não flexibiliza consenso CNN/mesma máscara, energia, LOCK, geometria, failed IDs, nem a regra normal de seis análises de NG. O pacote de capturas adicionais D-098 não é montado enquanto o limiar for 1. Mantém os testes D-098 para a configuração histórica de 3/3.

A ausência de indicação visual na própria câmera após sucesso foi atendida no evento `check_advanced`: tarja verde `CHECK APROVADO • PRÓXIMO: ...` no canvas direito, 1,7 s e teardown com hide/resultado terminal; eventos bloqueados não geram tarja.

**Estado:** CI direcionado D-099 passou; validação física e avaliação de falsos NG pendentes.

## 02/12/2026 — H1 correto não avança: conflito híbrido 27/30 (FAIL)

**Cenário informado pelo operador:** CM_500_L, CHECK_001/H1, tracking ON, display visualmente H1 correto, AGUARDANDO H1, TOTAL/OK/NG=0. DEBUG manual de 13:52:30 (Manaus), frame 393, hash 57bdf0aab757d1a62d3293a5. O resultado esperado é avanço H1→BLUE. Não é reteste conclusivo de H1 NG D-099.

**Evidência produtiva:** `auto_last_frame_token=camera/357`, `last_auto_analysis.reason=check_hibrido_incerto`, 27/30; `policy_reason=classificacao_hibrida_incerta`. Gate presença/energia liberado. MASK_008: CNN OFF 0,510028 + físico OFF 0,7878; núcleo 250,1343, OFF ceiling 251,4503, ON floor 251,7147; gap 0,2644 < mínimo confiável 249,946 (referências OFF muito dispersas). MASK_009: CNN OFF 0,592062 + físico ON 0,928; núcleo 249,8262, OFF ceiling 30,1656, ON floor 252,1286. MASK_020: CNN OFF 0,639093 + físico ON 0,9852; núcleo 251,1086, OFF ceiling 5,2985, ON floor 252,1907. Ambas INCERTAS por strong_source_conflict.

**Proveniência:** tracking luminoso LOCK no frame 362 com 7/7 anchors e núcleos validados; espelho visual do frame 370 reconhece os sete IDs esperados. Não combinar essas evidências de frames posteriores com o julgamento anterior do 357. O frame manual 393 apresenta gabarito da foto 30/30, aprendizado físico legado 19/30 em geometria não equivalente, homografia experimental ECC 0,9834 e erro médio 107,39→0,19 px; nenhum desses cálculos autoriza substituir a semântica produtiva. DirectShow ativo, 15,39 FPS, sem timeout de probe; não há prova causal de regressão pelo seletor de câmera.

**Diagnóstico do código:** em `F3HybridCheckAnalyzer`, a exceção near-ON exige probabilidade CNN ON >=0,45, confiança e separação físicas >=0,95 e distância ao ON floor <=1% da faixa. MASK_009 e MASK_020 não atendem a todos os critérios. `_same_mask_core_emission_evidence` corretamente recusa calibrar MASK_008 com gap quase nulo. Possível referência OFF contaminada ou geometria local incorreta deve ser verificada; não há prova suficiente para descartar automaticamente amostras.

**Ação desta etapa:** registro e diagnóstico apenas; nenhum threshold, modelo, regra OK/NG, geometria ou scheduler alterado. Pela recorrência, evitar novo ajuste de limiar sem evidência. Próxima validação: coletar RAW e geometria das máscaras do MESMO snapshot semântico, referências locais ON/OFF da 008/009/020 e comparar H1 correto com H1 real defeituoso (inclusive 017/020), OFF e BLUE NG 024. Confirmar 30/30 antes do avanço e nenhum falso OK. Manter operação supervisionada até validação física.
