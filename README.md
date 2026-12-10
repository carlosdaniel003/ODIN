# ODIN

Sistema desktop de **visão computacional para inspeção industrial de placas eletrônicas**, desenvolvido em **Python, OpenCV e Tkinter**.

A branch `display` reúne três áreas do mesmo produto:

- uma área de **engenharia e parametrização**, usada para câmera, imagens, ROIs, referências e diagnóstico;
- a **Produção F2**, voltada à inspeção de LEDs e segmentos de uma placa;
- a **Produção Display F3**, voltada à inspeção automática de uma sequência configurável de estados do display.

F2 e F3 compartilham componentes de baixo nível — câmera, extração de características, geometria de ROI e utilitários de visão —, mas possuem **projetos, estado operacional, ciclo produtivo e regras de decisão separados**.

> Este README documenta o comportamento atual da branch `display`.

### Interface ODIN - LED (`display-tracking-on`)

Migração Qt iniciada: instale `requirements-qt.txt` e execute
`python main.py --qt` para interface visual, câmera ao vivo e análise manual de engenharia (projetos, referências e calibração F2 com salvamento explícito), além do ciclo F2 em validação explícita, com registros separados da produção. O gate obrigatório de testes Qt é `python tests/run_qt_led_validation.py`; a promoção da interface permanece bloqueada até testes sem skips e validação física, conforme `docs/QT_MIGRATION.md`. A entrada padrão
continua industrial/Tkinter. Consulte [plano e limites da migração](docs/QT_MIGRATION.md).

A tela principal passa a usar a identificação **ODIN - LED**, sem os botões
Display F3 e Detectar LEDs Automático. A ação de inspeção F2, o atalho F3 e a
lógica existente de análise/câmera são preservados. A barra reorganiza os
controles em duas linhas abaixo de 1200 px; abaixo de 800 px de altura o
painel usa um perfil compacto.

O tema industrial usa fundos azul-petróleo, bordas ciano, cabeçalho vetorial
ODIN - LED e ações destacadas. O painel de resultado acompanha a câmera e as
quatro visões técnicas; debug, log e histórico ocupam faixas de largura
integral. Verde, vermelho e âmbar continuam representando estados reais da
inspeção. Não são adicionadas métricas simuladas, dependências, threads ou
alterações de classificação. O tema compartilhado alcança as páginas
internas e a Produção F2.

Seleção de câmera, seleção de ROIs, configurações e gerenciamento de
projetos LED são páginas internas `PaginaInterna`, montadas na raiz Tk
existente. O cabeçalho Voltar e Esc delegam ao controlador da página, que
preserva as ações de confirmação/cancelamento e a liberação da câmera.
A Produção F2 mantém sua tela interna já existente. Enter/F2/F3 não acionam
a produção enquanto uma página de edição está aberta; Ctrl+Enter confirma
as configurações. A janela do sistema para selecionar arquivos e os
diálogos de confirmação continuam nativos. Os editores auxiliares
especializados não foram migrados nesta etapa.


## Documentação obrigatória para desenvolvimento

Qualquer agente de IA que trabalhe neste repositório deve começar por `AGENTS.md` e seguir os documentos canônicos em `docs/`.

- `docs/ARCHITECTURE.md` — responsabilidades e direção estrutural;
- `docs/ENGINEERING_RULES.md` — regras para correções, features e refatorações;
- `docs/PERFORMANCE.md` — invariantes de runtime e responsividade;
- `docs/AI_WORKFLOW.md` — processo de trabalho por etapas;
- `docs/DECISIONS.md` — decisões arquiteturais aceitas;
- `docs/F3_MIGRATION.md` — ordem de modernização do F3;
- `docs/F3_PHYSICAL_VALIDATION_LOG.md` — histórico cronológico de testes físicos, falhas, correções e retestes do Display F3.
- `docs/F3_AUTOMATIC_TRACKING_LOG.md` — diário de engenharia do rastreamento automático F3, incluindo tentativas, regressões, soluções aceitas, caminhos abandonados e pendências.

**Plataformas alvo: Windows e Linux desktop.** A composição canônica usa
classes `Desktop*`. Os shims/classes Raspberry e a infraestrutura GPIO foram
removidos da árvore produtiva após a auditoria da migração.

---

## Visão geral

O ODIN foi construído para reduzir a dependência da inspeção puramente visual em placas com LEDs e displays. O sistema transforma referências reais capturadas da própria montagem em parâmetros de comparação e mantém a decisão rastreável por meio de métricas, overlays e ferramentas de debug.

O fluxo geral é:

```mermaid
flowchart LR
    A[Câmera ou imagem] --> B[Projeto e resolução]
    B --> C[ROIs / máscaras]
    C --> D[Extração de características]
    D --> E[Classificação óptica]
    E --> F{Modo}
    F -->|F2| G[Resultado da placa]
    F -->|F3| H[CHECK atual]
    H --> I[Sequência de CHECKS]
    I --> J[Resultado da placa]
```

A aplicação possui captura ao vivo, seleção visual de câmera, projetos por produto, resolução mestre, referências ópticas, ROIs circulares e segmentadas, visualização técnica, logging, persistência de configuração e execução desktop em Windows/Linux.

---

# 1. Inicialização e arquitetura

O ponto de entrada canônico é `main.py`, que chama `main_desktop.py` e cria
`DesktopProductionApp`. Em Linux, antes de iniciar a interface, o bootstrap
prepara uma área de configuração local persistente.

```text
main.py
  └─ main_desktop.py
      └─ DesktopProductionApp
          ├─ DesktopBaseODINApp
          ├─ DesktopODINApp
          ├─ área de engenharia / parametrização
          ├─ Produção F2
          ├─ Produção Display F3
          ├─ serviços de câmera Windows/Linux
          └─ persistência
```

A organização principal do código é:

| Camada | Responsabilidade |
| --- | --- |
| `src/core` | classificação, extração de features, geometria de ROI, regras ópticas e renderização |
| `src/models` | estruturas de dados de seleção, features, métricas e resultados |
| `src/infra` | câmera, configuração, arquivos, resultados e logs |
| `src/ui` | interface principal e janelas operacionais |
| `src/platform` | composição do produto, F2, F3, Windows/Linux, câmera e extensões de runtime |
| `tests` | testes unitários e de regressão dos fluxos de visão, câmera, F2 e F3 |
| `.github/workflows` | validações automatizadas específicas por subsistema |

A classe `DesktopProductionApp` é composta por mixins. No F3, diversas camadas
são instaladas em ordem deliberada para separar presença física, análise de
máscara, estabilidade, performance e apresentação. O comportamento descrito
neste README considera o **encadeamento final**, e não apenas as
implementações-base isoladas.

---

# 2. Núcleo de visão computacional

## 2.1 Características extraídas

A análise não depende somente da média de brilho de uma ROI. O extrator trabalha principalmente no espaço HSV e calcula informações como:

| Grupo | Exemplos |
| --- | --- |
| Intensidade | `v_mean`, `v_max`, `v_min`, `v_std`, `v_p90`, `v_p95`, `v_p99` |
| Saturação | `s_mean`, `s_std`, `s_p90` |
| Cor | `h_mean` |
| Centro x entorno | `center_to_ring_v`, `center_to_ring_s` |
| Emissão forte | percentuais de pixels acima de 220, 235, 245 e 250 |
| Glow | `glow_score` |
| Geometria | áreas total, interna e de anel |

O `ReferenceLedClassifier` compara as características atuais com referências reais de **ACESO** e **APAGADO**, combinando distância entre referências, votos por métricas, brilho, pico, contraste e glow.

## 2.2 Geometrias de ROI

O ODIN suporta diferentes geometrias sem converter tudo para um círculo:

- círculo;
- segmento retangular rotacionado;
- segmento livre/poligonal.

A mesma geometria é preservada na edição, persistência, adaptação de resolução, análise e overlay.

## 2.3 Estado POUCA LUZ

O motor também possui suporte a `POUCA LUZ`. Quando habilitado por uma referência válida, esse estado indica que existe emissão, mas ela não apresenta a qualidade luminosa esperada.

Na apresentação visual atual:

- **verde** representa `ACESO`;
- **azul** representa `APAGADO` em resultados/NG do fluxo principal;
- **amarelo** representa `POUCA LUZ`.

A classe `POUCA LUZ` não é tratada como uma placa conforme.

---

# 3. Área de engenharia e parametrização

Antes da produção, a aplicação pode ser usada para preparar o projeto e verificar o comportamento óptico.

Entre as funções disponíveis estão:

- carregar imagem estática;
- iniciar câmera ao vivo;
- escolher visualmente a câmera antes da operação;
- selecionar ROIs manualmente;
- detectar automaticamente pontos luminosos;
- criar círculos, segmentos rotacionados e segmentos livres;
- salvar conjuntos de ROIs por projeto;
- capturar referências reais;
- configurar resolução mestre;
- alterar parâmetros de câmera ao vivo quando suportados pelo hardware;
- visualizar canal V, mapa de intensidade, máscara e ROI ampliada;
- consultar métricas e debug textual detalhado.

![Tela principal do ODIN](docs/images/01-odin-dashboard.png)

---

# 4. Produção F2

A Produção F2 é o fluxo operacional para validar LEDs/segmentos configurados em um **Projeto LED**.

Ela é aberta pelo botão `PRODUÇÃO F2` ou pela tecla **F2**.

## 4.1 Configuração do F2

Um Projeto LED reúne as máscaras fixas, referências e resolução associadas ao produto. Os projetos são mantidos pelo `ConfigRepository` e pela extensão de projetos LED.

As referências ópticas do F2 são organizadas por estado:

| Referência | Obrigatória | Uso |
| --- | ---: | --- |
| ACESO | Sim | padrão óptico de emissão correta |
| APAGADO | Sim | padrão óptico sem emissão |
| POUCA LUZ | Não | diagnóstico de emissão abaixo do padrão |

Cada estado aceita até **3 amostras ativas**, que podem pertencer ao projeto atual ou ter escopo global. Quando existem várias amostras, as features ativas são agregadas para formar o perfil usado pelo classificador.

## 4.2 Referências físicas de presença do F2

Além das referências ópticas de LED, o F2 possui três referências visuais próprias por projeto:

1. **Placa fixa ligada**;
2. **Placa fixa desligada**;
3. **Placa fora do suporte**.

Quando as três estão configuradas, elas formam a autoridade de presença do ciclo automático. A comparação considera intensidade e bordas da cena e exige separação suficiente entre as referências para evitar decisões por empate visual.

Se as referências físicas não estiverem disponíveis, existe um fallback visual para detectar remoção da placa usando a cena e a região do fixture sem transformar esse fallback na regra normal quando o conjunto 3/3 está pronto.

## 4.3 Análise da placa no F2

O `OperationEngine` prepara o frame uma vez, converte para HSV e analisa todas as ROIs ativas usando o classificador por referência.

O resultado geral é simples:

```text
TODAS AS ROIs = ACESO  ->  PLACA OK
qualquer APAGADO       ->  PLACA NG
qualquer POUCA LUZ     ->  PLACA NG
```

O F2 também aplica uma guarda física de emissão. Ela busca evidência de núcleo luminoso e emissão real antes de aceitar determinados casos como `ACESO`, reduzindo falsos positivos causados por reflexo ou brilho espalhado de LEDs próximos.

Quando a referência `ACESO` do projeto apresenta núcleo de baixa saturação e anel colorido, a guarda física também exige coerência cromática entre núcleo e anel. Uma região intensamente iluminada por reflexo, mas que perdeu essa assinatura, é tratada como `APAGADO`, ainda que seus pixels estejam muito brilhantes. A regra é condicionada à referência para não exigir núcleo esbranquiçado de LEDs genuinamente coloridos e não altera o classificador compartilhado com o F3.

## 4.4 Análise automática do F2

O modo automático monitora continuamente as ROIs e pode iniciar a inspeção sem pressionar Enter quando existe evidência luminosa estável suficiente.

O disparo automático não substitui os controles manuais. **Enter e teclado numérico** continuam disponíveis quando aplicáveis.

Após uma análise concluída, o automático é bloqueado para impedir a reinspeção da mesma placa. O novo ciclo exige a sequência física:

```mermaid
flowchart TD
    A[Aguardando placa] --> B[Placa detectada / emissão válida]
    B --> C[Inspeção F2]
    C --> D[Resultado OK ou NG]
    D --> E[Placa já analisada]
    E --> F[Suporte vazio confirmado]
    F --> G[Nova placa presente confirmada]
    G --> A
```

A nova placa pode entrar no suporte já ligada; não existe obrigação de passar primeiro pelo estado desligado para rearmar o automático.

## 4.5 Status e overlay do F2

Durante o automático, o painel informa o estado físico da placa e pode exibir as ROIs diretamente no vídeo.

O status de presença diferencia placa ligada, placa desligada, suporte vazio e placa já analisada. Após OK ou NG, enquanto o sistema aguarda a troca física, o status principal mostra de forma responsiva:

```text
PLACA JÁ ANALISADA
COLOQUE OUTRA PLACA
```

O texto reserva duas linhas reais e ajusta o tamanho da fonte conforme a largura do painel para evitar corte em telas menores.

## 4.6 F2 no Linux

No Linux, a geometria produtiva do F2 é protegida por uma regra específica: **640x480**.

Durante a Produção F2:

- o serviço é preparado para 640x480;
- frames com outra resolução são rejeitados;
- a sincronização dinâmica das máscaras é bloqueada;
- uma renegociação inesperada do driver não pode redimensionar ou deslocar as ROIs da placa em produção.

Essa trava é específica do F2/Linux. No Windows, essa regra fixa de 640x480 não é aplicada.

---

# 5. Produção Display F3

O F3 é um modo de produção independente destinado a validar uma **sequência de estados do display**.

Ele é aberto pelo botão `DISPLAY F3` ou pela tecla **F3**.

O F3 possui:

- repositório de projetos próprio;
- máscaras próprias;
- CHECKS próprios;
- contadores próprios;
- janela operacional própria;
- referências e aprendizado próprios;
- máquina de estados própria;
- ciclo de remoção/rearme próprio.

O F3 não usa o progresso do F2 para avançar sua sequência. Se o F2 estiver aberto, o F3 não inicia simultaneamente.

## 5.1 Projeto Display

Os projetos Display ficam em `data/config/odin_display_projects.json` e utilizam schema próprio.

Cada projeto contém:

- nome;
- resolução mestre;
- máscaras;
- ordem dos CHECKS;
- estado esperado de cada máscara em cada CHECK.

Os estados configuráveis de uma máscara dentro de um CHECK são:

| Estado | Significado |
| --- | --- |
| `on` | deve estar ACESA |
| `off` | deve estar APAGADA |
| `ignore` | não participa da decisão daquele CHECK |

Um projeto novo utiliza por padrão os nomes:

```text
H1 -> BLUE -> AUX -> USB
```

Essa lista é apenas o padrão inicial. A sequência é configurável e o runtime trabalha pelos IDs/ordem dos CHECKS, permitindo outros nomes e novos CHECKS.

### Autoridade geométrica das máscaras

Com **Rastreamento Automático do Display desativado**, a seção **Máscaras** do
Projeto Display é a única autoridade de posição, tamanho e formato das ROIs na
câmera ao vivo. Se uma máscara for movida, redimensionada ou tiver seu formato
alterado nessa seção, a geometria fixa usada pela produção acompanha essa
alteração.

Geometrias desenhadas dentro de CHECKS ou referências visuais pertencem somente
à respectiva foto de referência/treinamento. Elas podem localizar a mesma
`MASK_xxx` em outra posição na foto, mas não deslocam a máscara produtiva da
câmera. Com tracking ativado, o tracker projeta a geometria canônica da seção
**Máscaras** para a pose atual da placa.

O **contorno da placa** desenhado em **Placa + Máscaras** também faz parte da
geometria canônica visível. Com tracking desativado, esse contorno aparece fixo
na câmera ao vivo na mesma resolução/orientação das máscaras. Com tracking
ativado e LOCK válido, o mesmo contorno canônico é projetado para a pose atual da
placa. Contornos locais de CHECK/referência continuam restritos ao treinamento e
não substituem o contorno live.

### VISOR DO DISPLAY: 28 barras ou 30 máscaras

O VISOR mantém as quatro posições de sete segmentos (28 barras A..G).
Quando o Projeto Display contém dois indicadores circulares adicionais,
o F3 apresenta também o FM e o ponto decimal: 30 máscaras reais, cada
uma com seu próprio MASK_ID, estado óptico e resultado por CHECK.
O mapeamento mantém a topologia das barras pela geometria e identifica
as duas máscaras circulares novas sem renumerar os segmentos antigos.
Os projetos com somente 28 máscaras continuam compatíveis.

## 5.2 Aprendizado semântico do F3

O F3 mantém referências ópticas e fotografias reais dos CHECKS, mas o runtime
produtivo atual usa uma autoridade híbrida por `MASK_xxx`.

Para cada máscara ativa, duas fontes são observadas no mesmo frame/geometria:

- **CNN/ONNX**, que produz ON, OFF ou INCERTO com probabilidades;
- **aprendizado físico da mesma máscara**, construído das fotografias reais dos
  CHECKS e da referência BOARD_OFF, que produz ON, OFF ou POUCA LUZ.

`F3HybridCheckAnalyzer` é a única autoridade semântica final. Uma CNN incerta
pode ser resolvida por evidência física local confiável da mesma máscara; duas
fontes fortes em desacordo resultam em INCERTO. O classificador físico não roda
como segunda autoridade paralela nem como fallback silencioso.

Esse contrato vale para todos os CHECKS configurados — H1, BLUE, AUX, USB e
CHECKS adicionais criados no projeto — sem lista hardcoded de nomes.

NG não é uma classe treinada. O sistema primeiro estima o estado físico do
segmento e depois compara deterministicamente:

```text
observado == esperado → conforme
observado != esperado → divergência
```

Treino e recalibração da CNN continuam offline; o runtime não aprende
automaticamente com as próprias decisões.

## 5.3 Referências físicas e visuais do F3

O F3 trabalha com dois níveis diferentes de fotografia de referência.

### Referências do projeto

São capturadas duas cenas físicas:

1. **PLACA DESLIGADA NO SUPORTE**;
2. **PLACA FORA DO SUPORTE**.

Elas ajudam a determinar presença/remoção e estado físico da placa.

### Referência de cada CHECK

Cada CHECK pode possuir uma fotografia visual própria da cena naquele estado. Essa imagem é usada por diferentes componentes do F3 para comparação física, sonda positiva, diagnóstico e apoio à identificação visual.

### ROI da referência visual

As referências visuais podem utilizar uma ROI normalizada. A mesma região é recortada na referência e no frame ao vivo, reduzindo a influência de áreas da cena que não ajudam a distinguir os estados.

As comparações finais de presença possuem caminhos que trabalham **ROI primeiro e em resolução cheia**, antes das reduções usadas para acelerar partes do matching.

### Memória visual de CHECKS e referências

As fotografias de CHECK e as imagens cadastradas em **Referências Visuais** não
são tratadas como gabaritos de cena inteira para decidir H1/BLUE/USB/AUX por
similaridade global. Cada imagem pode manter:

- o contorno local da placa/filtro;
- as máscaras locais alinhadas aos mesmos IDs de segmento;
- o estado observado/ensinado de cada segmento, incluindo ACESO e APAGADO.

O fluxo conceitual da identificação é:

```text
frame ao vivo
→ região delimitada pelo contorno da placa
→ normalização/alinhamento da região de interesse
→ correspondência dos mesmos IDs de máscara/segmento
→ comparação do padrão ON/OFF aprendido
→ conformidade semântica do CHECK
```

O objetivo é reconhecer o **padrão do display dentro da placa**, não o fundo,
suporte, iluminação global ou pixels irrelevantes ao redor. Matching da cena
inteira pode auxiliar presença, localização grosseira ou diagnóstico, mas não
pode ser um segundo veto semântico depois que o padrão das máscaras está
corretamente alinhado.

D-031 continua valendo: para um CHECK estar semanticamente conforme, todas as
máscaras esperadas `on` precisam estar ON e todas as esperadas `off` precisam
estar OFF; máscaras `ignore` não participam. Assim, quando H1 possui exatamente
o padrão aprendido após alinhamento válido, a identidade H1 está reconhecida e
nenhum score global da fotografia pode negar essa conformidade. Gates físicos,
frescor e rearme continuam protegendo o registro produtivo contra evidência
stale ou ciclo inválido.

A geometria desenhada dentro da fotografia continua sendo geometria local de
treinamento/referência. Ela ajuda a localizar o mesmo segmento naquela imagem,
mas não substitui a geometria live canônica da seção **Máscaras** definida em
D-036.

### Presença quando a fotografia global fica ambígua

D-042 remove um deadlock importante do F3. A fotografia global continua podendo
confirmar **PLACA** ou **EMPTY**, mas ela não precisa atingir sozinha um score
absoluto para que o runtime sequer considere a evidência dos segmentos.

Quando a cena global está ambígua, a leitura semântica live das mesmas máscaras
pode ser calculada como **evidência pré-gate**. Um padrão configurado completo
continua sendo a forma mais específica de confirmar presença e identidade.

D-044 cobre o caso defeituoso: a placa não deixa de existir só porque um
segmento que deveria acender falhou. Se a autoridade física de energia já
publicou `powered_confirmed=true` por votação multi-máscara, a
`F3PresenceAuthority` pode confirmar somente **OCUPAÇÃO** mesmo sem encontrar um
CHECK 100% conforme. Nesse modo, `matched_check_ids` permanece vazio: presença
não é transformada em identidade nem em resultado.

Essa promoção significa somente **PRESENÇA**. Ela não aprova H1/BLUE/USB/AUX.
Depois dela, o analyzer estrito ainda precisa julgar todas as máscaras ativas do
CHECK atual. Se EMPTY estiver confirmado, EMPTY sempre vence qualquer evidência
de segmentos.

Assim, o fluxo deixa de formar o ciclo impossível:

```text
presença global ambígua
→ não calcula/aceita energia das máscaras
→ máscaras corretas ficam sem autoridade
→ presença nunca é destravada
```

e passa a ser:

```text
cena global + observação semântica das máscaras
→ F3PresenceAuthority decide PLACA x EMPTY
→ energia produtiva recebe presença
→ analyzer estrito decide o CHECK
```

## 5.4 Separação entre estado físico e julgamento das máscaras

Uma regra central do F3 atual é que **presença física e análise de máscara são informações diferentes**.

O estado físico pode impedir que o sistema registre OK/NG ou avance um CHECK, mas as máscaras do CHECK atual permanecem em leitura e podem continuar atualizando overlay e diagnóstico.

Isso evita um deadlock em que uma comparação global da cena chama a placa de `OFF` e, ao mesmo tempo, impede o próprio analisador de enxergar que os segmentos do display estão acesos.

Estados como **suporte vazio** e **referências indisponíveis** permanecem bloqueios absolutos. Um falso `OFF` pode ser reconciliado somente quando existe evidência positiva real nas máscaras do CHECK atual.

## 5.5 Análise automática do F3

O fluxo conceitual atual é:

```mermaid
flowchart TD
    A[Frame novo] --> B[Estado físico / presença]
    B --> C[Leitura contínua das máscaras]
    C --> D[Classificação semântica]
    D --> E{CHECK conforme?}
    E -->|Não há evidência suficiente| F[Continuar buscando]
    E -->|Inconsistência confirmada| G[NG conforme política]
    E -->|Conforme + gate físico válido| H[Registrar CHECK]
    H --> I{Último CHECK?}
    I -->|Não| J[Avançar para o próximo]
    J --> A
    I -->|Sim| K[PLACA OK]
```

A implementação possui cache de referências, gate por frame novo e cadência adaptativa para evitar que o Tkinter acumule callbacks quando uma análise demora mais que o intervalo nominal.

## 5.6 Primeiro CHECK e aprovação positiva

O primeiro CHECK da sequência funciona como **referência inicial do ciclo**. O runtime também reconhece `H1` semanticamente quando aplicável, mas a lógica não depende exclusivamente desse nome.

O primeiro CHECK **não gera NG automático**. Se ele ainda não estiver conforme, o sistema continua procurando a condição de referência.

O F3 possui uma sonda positiva que pode comparar o frame com o gabarito visual exato do CHECK esperado. Essa sonda é usada para capturar rapidamente um estado positivo e **não gera NG**.

No encadeamento final atual, a camada `display_f3_single_frame_approval` estabelece:

```text
CHECK aprovado = 1 frame positivo válido
```

Essa regra vale para qualquer CHECK atual ou futuro. Ela reduz apenas o número de frames positivos necessários; não remove os gates físicos, a exigência de conformidade das máscaras nem as validações de contexto.

O NG continua usando debounce conservador e não é transformado em uma reprovação instantânea por essa otimização.

## 5.7 Regras de NG do F3

O F3 foi construído para evitar reprovar uma placa apenas porque ainda não conseguiu identificar um estado.

Entre as proteções do runtime:

- leitura ambígua continua em busca em vez de inventar uma decisão;
- no primeiro CHECK, divergência não vira NG automático;
- uma máscara esperada ACESA aparecer APAGADA não basta para declarar defeito se toda a placa também parece desligada;
- para confirmar esse tipo de NG, deve existir evidência independente de que a placa está realmente energizada;
- um segmento ACESO onde deveria estar APAGADO é uma inconsistência semântica;
- POUCA LUZ, quando a classe está disponível e é identificada onde não deveria ocorrer, é tratada como condição de falha;
- o estado visual de cena inteira não é, sozinho, autoridade para declarar um NG de máscara;
- para CHECKS posteriores, um produto defeituoso pode provar que **chegou ao
  CHECK atual** sem precisar parecer um produto BOM: a autoridade de transição
  compara somente máscaras cujo ON/OFF mudou do CHECK anterior para o atual e
  exige maioria estrita dessas mudanças já no padrão do destino;
- essa assinatura de transição não decide NG. Ela apenas libera o analyzer
  canônico e o debounce NG já existente para julgar as divergências do CHECK.

Exemplo BLUE: se 17 das 18 máscaras esperadas ON acenderam e uma máscara, como
`MASK_024`, permaneceu OFF, energia pode continuar confirmada e a assinatura das
mudanças H1 → BLUE pode provar que BLUE realmente chegou. O analyzer então vê a
máscara faltante e, após a estabilidade NG existente, reprova a placa. A foto de
cena inteira não precisa reconhecer um BLUE perfeito para que um BLUE defeituoso
seja testável.

A política separa `SEARCHING`, `OK` e `NG`, com gate de confiança e estabilidade próprios.

## 5.8 CHECK transitório e estados rápidos

O runtime identifica CHECKS transitórios, como BLUE/Bluetooth/BT, e possui caminhos de captura rápida para não perder um estado que aparece por pouco tempo.

Mesmo nesses casos, o fast path não transforma `PLACA DESLIGADA`, `PLACA FORA DO SUPORTE` ou referência indisponível em autorização automática. A aceleração só ocorre quando existe evidência positiva compatível com uma placa ligada.

## 5.9 Latch do ciclo energizado

Depois que o primeiro CHECK é confirmado, o F3 pode memorizar que a placa pertence a um ciclo energizado.

Isso resolve um problema comum de visão global: durante a troca entre estados, quase toda a imagem continua parecida com a fotografia da placa desligada e o matcher de cena pode oscilar temporariamente para `OFF`.

Nesse período, o status pode assumir semanticamente:

```text
PLACA NO SUPORTE • LIGADA • AGUARDANDO <CHECK>
```

Essa memória **não aprova o próximo CHECK**. Ela mantém o ciclo físico coerente até que o CHECK atual produza sua própria evidência.

O latch é limpo quando ocorre resultado terminal, suporte vazio, descarte, fechamento ou início de uma nova sessão F3.

## 5.10 Status ANÁLISE VISUAL

O F3 possui um status paralelo explicitamente identificado como **ANÁLISE VISUAL**.

Ele compara a cena ao vivo com:

- PLACA FORA DO SUPORTE;
- PLACA DESLIGADA NO SUPORTE;
- fotografias configuradas dos CHECKS.

A comparação utiliza as ROIs visuais quando existentes, trabalha com ranking de similaridade e possui fallback relativo quando nenhuma referência atinge o threshold absoluto, mas uma delas vence as demais com separação suficiente.

Para evitar que uma fotografia de CHECK vença apenas porque placa, suporte e fundo são muito parecidos, existe ainda um desempate visual que compara, **na mesma ROI do CHECK**, a fotografia do CHECK contra a fotografia da placa desligada.

Exemplos de mensagens:

```text
ANÁLISE VISUAL: PLACA FORA DO SUPORTE • 94%
ANÁLISE VISUAL: PLACA DESLIGADA NO SUPORTE • 96%
ANÁLISE VISUAL: CHECK BLUE • 91%
ANÁLISE VISUAL: referências muito próximas • identificando...
```

Esse status é **estritamente informativo**:

```text
não usa o estado esperado das máscaras
não registra OK ou NG
não avança CHECK
não rearma ciclo
não altera resultado
não interfere no F2
```

## 5.11 Resultado e rearme do F3

Resultado terminal e rearme físico formam um único contrato visual. Enquanto a
placa anterior ainda aguarda retirada, a interface não pode voltar a apresentar
H1 como se um novo ciclo estivesse liberado.

No caso manual **SEGREGAR PLACA**, botão, tecla **1** e **NumPad 1** usam a mesma
ação canônica. A primeira segregação válida contabiliza `TOTAL + 1 / NG + 1`,
desabilita novas segregações e mantém a apresentação terminal **vermelha** até
`PLACA FORA DO SUPORTE / EMPTY` ser confirmado. O painel principal, os cards
dos CHECKS, os contornos dos painéis de câmera/visor e os status de rearme
permanecem vermelhos; os cards mostram `SEGREGADO`.

Esse vermelho representa o **resultado terminal da placa**. Durante esse latch,
a câmera ao vivo, o contorno da placa, todas as máscaras e todos os elementos
configurados no VISOR DO DISPLAY são apresentados em vermelho (28 barras ou
30 máscaras incluindo os indicadores FM e decimal). Isso é somente um override de
apresentação: a classificação e a telemetria internas continuam preservando o
ON/OFF físico real e não alteram a lógica de decisão.

No **NG automático/congelado**, a regra visual é diferente do SEGREGAR. O frame
que confirmou o NG permanece congelado, mas somente as máscaras presentes em
`effective_confirmed_failed_mask_ids` ficam vermelhas tanto sobre a câmera
quanto no VISOR DO DISPLAY. As demais continuam usando verde/verde escuro de
acordo com o ON/OFF físico observado. Divergências ainda em validação ou presentes
apenas em `effective_failed_mask_ids` bruto não recebem vermelho terminal.

Isso garante que, por exemplo, um BLUE com `MASK_024` persistentemente apagada
mostre somente o segmento 24 em vermelho, sem transformar `MASK_004` ou
`MASK_007` transitórias em defeitos visuais finais. Câmera e visor consomem a
mesma lista confirmada do mesmo frame que fechou o NG.

O repaint terminal não depende apenas do último frame live já desenhado. Depois
que o latch de NG é levantado, o F3 reafirma câmera e visor usando o **frame exato
que fechou o debounce** e os IDs confirmados daquela mesma análise. Isso evita que
o freeze preserve uma imagem imediatamente anterior à confirmação e deixe a
falha em verde escuro. O DEBUG mantém também o estado visual realmente congelado
antes de qualquer reconstrução diagnóstica.

Depois de EMPTY, a tela passa explicitamente a **COLOQUE OUTRA PLACA** e mantém
SEGREGAR bloqueado. Somente a confirmação física da nova placa libera H1 e
reativa o botão/atalho para o próximo ciclo.

O automático não pode iniciar uma nova inspeção apenas porque a máquina de CHECKS voltou ao primeiro item. O rearme físico ocorre em duas etapas:

```mermaid
flowchart LR
    A[Resultado da placa] --> B[Aguardar suporte vazio]
    B --> C[EMPTY estável]
    C --> D[Aguardar nova placa]
    D --> E[Nova placa estável]
    E --> F[Novo ciclo liberado]
```

A confirmação de suporte vazio e a confirmação da nova placa removem as memórias do ciclo anterior, impedindo que a mesma placa já analisada seja processada novamente.

## 5.12 Debug Técnico do F3

A análise técnica manual mantém duas evidências do mesmo clique em `ANALISAR`:

1. um **frame bruto congelado**, usado pelos cálculos;
2. um **print dos pixels visíveis da tela PRODUÇÃO DISPLAY F3**, usado somente para apresentação e compartilhamento.

O print é capturado antes de o próprio botão `ANALISAR` mudar de estado. Em seguida, o sistema analisa o CHECK atual e já enfileira, no mesmo `F3HeavyVisionExecutor`, a geração do relatório técnico completo sobre o frame bruto congelado. A análise do CHECK usa prioridade `NORMAL`; o relatório diagnóstico usa `LOW`, preservando a prioridade do runtime produtivo.

O botão `DEBUG TÉCNICO` **não inicia visão computacional, não reconstrói overlay, visor ou status e não consulta a câmera ao vivo**. Ele apenas abre o print já capturado. Enquanto o relatório ainda estiver sendo produzido, a janela pode ser aberta normalmente e `COPIAR DEBUG` permanece desabilitado até o texto ficar pronto.

A janela oferece:

- `COPIAR DEBUG` — copia o relatório técnico estático do mesmo frame;
- `COPIAR IMAGEM` — copia o print como imagem nativa para o clipboard do sistema, permitindo colar com Ctrl+V em aplicativos compatíveis, como WhatsApp;
- `FECHAR` — fecha somente a apresentação do debug.

Esse caminho continua estritamente diagnóstico:

```text
ANALISAR
  = print imediato da tela
  + frame bruto congelado
  + CHECK atual
  + relatório técnico enfileirado

DEBUG TÉCNICO
  = apresentação do print já capturado
  + ações de cópia
  + zero nova análise

não registra OK/NG
não avança CHECK
não altera debounce
não rearma a placa
não modifica a Produção F2
```

O relatório completo não é renderizado como milhares de linhas na interface; ele permanece disponível para cópia.

## 5.13 Executor pesado do F3

O F3 possui um executor canônico para tarefas pesadas assíncronas:
`F3HeavyVisionExecutor`.

Ele mantém **um único worker**, fila limitada e prioridades. Atualmente passam
por ele tracking ORB/AKAZE, classificação semântica automática do CHECK, análise
manual, DEBUG e previews pesadas. O frame analisado é privado do motor: a câmera
ao vivo continua exibindo sempre o frame mais recente.

A prioridade alta permanece reservada para compute operacional puro. As
autoridades stateful já possuem proprietários explícitos; qualquer migração para
`HIGH` deve enviar somente requests/snapshots sem Tkinter e aplicar o resultado
de volta ao runtime se o contexto ainda for atual.

## 5.14 Coordenador do runtime F3

O ciclo periódico do Display F3 é coordenado por `F3RuntimeCoordinator`.

Ele é instalado por último no bootstrap e possui o scheduler periódico do F3.
Isso substitui a antiga combinação de scheduler base + cancelamentos e
reagendamentos externos.

O coordenador diferencia:

- frame novo;
- frame repetido;
- análise devida;
- tracking com segunda metade pendente;
- configuração aberta;
- rearme;
- executor pesado ocupado;
- callback leve ou caro.

Frame repetido e análise ainda não devida fazem apenas repaint. CONFIGURAR usa
cadência de fundo e invalida tracking/classificação pendentes antes de abrir.
Após um callback caro, o próximo tick recebe um intervalo de idle para permitir
mouse, teclado e repaint do Tkinter.

O coordenador não decide OK/NG e não implementa tracking, presença, energia ou
CHECKS. Ele orquestra os proprietários canônicos descritos abaixo.

## 5.15 Autoridades canônicas do runtime F3

O runtime produtivo possui uma composição explícita em
`F3RuntimeAuthorities`:

~~~text
F3RuntimeAuthorities
├── F3TrackingAuthority
│   └── F3DisplayObjectTracker
├── F3PresenceAuthority
├── F3PowerAuthority
├── F3CheckAnalyzerAuthority
│   └── F3TrackedRawCheckAnalyzer
└── F3StateMachineAuthority
    └── DisplayCheckSequenceRuntime
~~~

Essa composição é instalada depois das camadas históricas de compatibilidade e
antes do `F3RuntimeCoordinator`.

O estado físico, presença e energia são cacheados por frame/projeto/CHECK/rearme.
Assim, se mais de um adapter histórico consultar o mesmo frame, todos recebem o
mesmo snapshot em vez de repetir matching e decisão física.

Presença é resolvida antes de energia; energia não pode declarar uma placa
presente. A sequência de CHECKS continua armazenada no
`DisplayCheckSequenceRuntime`, mas suas mutações produtivas passam pela facade
`F3StateMachineAuthority` no runtime final.

Os módulos históricos `fix/v2/final/guard/compat` ainda podem fornecer
algoritmos e adaptação durante a migração. Eles não representam novas
autoridades. A remoção dos resíduos comprovadamente substituídos é uma etapa
posterior e separada.


## 5.16 Tracking guiado por segmentos luminosos

No F3, as coordenadas desenhadas são geometria canônica, não posição fixa na câmera.
O contorno configurado pode representar o filtro preto: ele delimita a região de
busca, enquanto os segmentos realmente acesos do CHECK atual refinam a posição do
display dentro dessa região.

O tracking não utiliza mais três slots/imagens dedicadas de rotação 90°/180°/270°.
O contorno canônico salvo em **Placa + Máscaras** é a geometria estrutural
persistida; imagens, contornos e máscaras específicos daqueles slots angulares não
participam mais do runtime.

```text
frame RAW
  -> contorno/filtro atual
  -> localizar placa/display
  -> refinar pose dos segmentos
  -> reprojetar todas as máscaras configuradas (28 ou 30)
  -> F3HybridCheckAnalyzer
       -> CNN/ONNX + aprendizado físico same-mask
       -> ON / OFF / POUCA LUZ / INCERTO
       -> comparação expected x observed
       -> CHECK OK / NG / BUSCANDO
```

O refinamento não procura segmentos apagados. Um ON esperado ausente ou uma
emissão extra não derruba automaticamente a pose quando os demais landmarks
sustentam o encaixe.

Com a autoridade híbrida D-065, **tracking ON e tracking OFF usam exatamente a
mesma autoridade semântica e a mesma state machine de decisão**. A diferença é
somente a origem da geometria:

```text
TRACKING OFF
  -> máscaras fixas do Projeto Display
  -> F3HybridCheckAnalyzer
  -> decisão produtiva

TRACKING ON
  -> máscaras canônicas reprojetadas pela pose rastreada
  -> F3HybridCheckAnalyzer
  -> a mesma decisão produtiva
```

O tracking não pode reclassificar ON/OFF, transformar evidência luminosa de pose
em conformidade, criar uma segunda regra de H1 ou vetar/aprovar CHECK depois que
a autoridade híbrida decidiu. Ele pode apenas impedir análise quando ainda não
existe LOCK/frescor geométrico suficiente para saber onde as ROIs estão. O
processamento usa o mesmo job de tracking no `F3HeavyVisionExecutor`, sem criar
outro loop ou worker.

### 5.16.1 Aquisição neural de pose

Quando existe um modelo local de pose validado para o Projeto Display, a primeira
aquisição não começa mais pagando ORB/AKAZE em Full HD. O caminho rápido é:

```text
frame RAW
  -> Tiny CNN local (192x108)
  -> quatro âncoras aproximadas do contorno canônico
  -> detector estrutural do filtro preto
  -> CNN escolhe somente a correspondência/orientação do quadrilátero
  -> pose CURRENT -> CANÔNICO
  -> refino luminoso já existente
  -> máscaras reprojetadas
  -> F3HybridCheckAnalyzer
```

A saída bruta da CNN **não vira LOCK diretamente**. O retângulo/filtro detectado
no frame fornece a geometria final; o prior neural apenas remove a ambiguidade de
orientação/correspondência. Isso impede que a rede de tracking invente geometria
sem suporte óptico estrutural.

Se o ONNX de pose estiver ausente, incompatível ou não validado, o runtime cai
automaticamente para ORB -> fluxo temporal -> AKAZE -> template, preservando o
tracking anterior.

O treino é offline e usa somente as fotos + contornos já configurados no F3:

```bash
python scripts/treinar_f3_tracking_neural.py --preflight
python scripts/treinar_f3_tracking_neural.py
```

O artefato local fica em `data/models/f3_tracking/` (ou junto à configuração
do JIG fora do layout do repositório) e é consumido em produção pelo OpenCV DNN.


---

# 6. F2 x F3

| Característica | Produção F2 | Produção Display F3 |
| --- | --- | --- |
| Finalidade | validar conjunto de LEDs/segmentos | validar sequência de estados de um display |
| Atalho | F2 | F3 |
| Projeto | Projeto LED / `ConfigRepository` | Projeto Display / `DisplayProjectRepository` |
| Máscaras | círculos e segmentos | máscaras Display com estado por CHECK |
| Estado esperado | normalmente emissão correta de todas as ROIs | `on`, `off` ou `ignore` por CHECK |
| Referências ópticas | ACESO/APAGADO + POUCA LUZ opcional | aprendizado F3 próprio de ACESO/APAGADO + POUCA LUZ opcional |
| Presença física | 3 referências: ligada, desligada, fora | placa desligada + fora do suporte + referências visuais dos CHECKS |
| Julgamento | todas as ROIs precisam estar ACESAS | CHECK atual precisa satisfazer suas máscaras e gates |
| Ciclo automático | resultado -> suporte vazio -> nova placa | sequência de CHECKS -> resultado -> EMPTY -> nova placa |
| Resultado da placa | OK/NG | OK/NG |
| Estado pós-análise | `PLACA JÁ ANALISADA / COLOQUE OUTRA PLACA` | `PLACA JÁ ANALISADA / COLOQUE OUTRA PLACA` |
| Armazenamento operacional | separado do F3 | separado do F2 |

A separação é intencional. O compartilhamento acontece em primitivas de visão e infraestrutura; as regras produtivas não devem vazar de um modo para o outro.

---

# 7. Câmera

## 7.1 Seleção de câmera

Antes de iniciar a câmera ou uma produção sem câmera ativa, o ODIN pode abrir um seletor visual. O seletor procura dispositivos nos índices configurados, mostra previews e fixa o índice escolhido para impedir que o runtime troque silenciosamente para outra câmera.

No Windows, a descoberta tenta **DirectShow** primeiro para obter a prévia sem depender da inicialização do Media Foundation quando DirectShow funciona. **Media Foundation** e backend automático permanecem como fallback; a descoberta não força propriedades de captura no Windows. O índice e a resolução real do primeiro frame continuam sendo registrados. No Linux, o sistema trabalha com a pilha V4L2 e os backends disponíveis no ambiente.

No Windows, após detectar a primeira câmera utilizável, o worker de descoberta oferece uma curta oportunidade de seleção antes de iniciar a busca potencialmente bloqueante por outros índices. Ao confirmar, o serviço aguarda obrigatoriamente o `release()` do seletor; com backend de prévia comprovado usa um intervalo de assentamento menor, enquanto backends desconhecidos mantêm a espera conservadora anterior. Para resolução mestre alta, o backend da prévia só assume prioridade se tiver entregue exatamente a resolução exigida; as demais tentativas permanecem disponíveis como fallback. O Linux mantém seu fluxo anterior.

## 7.2 Linux: V4L2 e GStreamer

O backend Linux possui descoberta por `/dev/v4l/by-id` e `/dev/videoN` e pode construir candidatos com:

- GStreamer + MJPG;
- GStreamer + YUY2;
- V4L2 direto + MJPG;
- V4L2 direto + YUY2;
- backend automático como fallback quando permitido.

Quando uma resolução mestre está travada, o candidato precisa realmente entregar aquela resolução. Frames com resolução diferente da negociada podem fazer o serviço rejeitar a pipeline e procurar outro backend.

As pipelines GStreamer são configuradas para descartar buffers antigos, reduzindo atraso acumulado no vídeo ao vivo.

## 7.3 Resolução mestre

Projetos podem manter uma resolução mestre para que as ROIs usem o mesmo sistema de coordenadas da captura em que foram parametrizadas.

A camada de resolução mestre pode reiniciar/travar o serviço de câmera quando necessário. No F2/Linux existe a regra adicional de produção fixa em 640x480 descrita anteriormente.

## 7.4 Controles ao vivo

A tela de configurações pode aplicar controles de câmera ao vivo, quando o dispositivo/backend suporta o recurso, sem exigir reinicialização do stream para cada alteração. O runtime também expõe o perfil efetivamente negociado — resolução, FPS, formato, backend e índice — para diagnóstico.

## 7.5 Tela sempre ativa no Linux

Durante a execução em sessão gráfica Linux, o ODIN tenta impedir screensaver, DPMS e suspensão por inatividade usando os mecanismos disponíveis no sistema. Ao encerrar a aplicação, as configurações anteriores são restauradas quando possível.

---

# 8. Controles de operação

A operação canônica é exclusivamente desktop Windows/Linux e não depende de
GPIO. Os controles produtivos são tratados pela interface e pelo teclado.

Controles principais:

| Contexto | Controle |
| --- | --- |
| Tela principal | `F2` abre Produção F2 |
| Tela principal | `F3` abre Produção Display F3 |
| F2 | `Enter` / `KP Enter` pode disparar inspeção manual |
| F2 | `F1` ou `Esc` retorna/fecha a operação |
| F3 | `F3` ou `Esc` fecha o modo F3 |
| F3 | `1` descarta a placa e contabiliza NG |
| F3 | `Enter`, `KP Enter` e `F2` não são gatilhos de inspeção do F3 |

---

# 9. Persistência e arquivos de runtime

## Configuração principal / Projetos LED do F2

A configuração principal utiliza `odin_pci_config.json`.

No Linux, `linux_local_config_bootstrap.py` define por padrão uma área persistente fora do repositório:

```text
~/.config/odin/
```

Ela pode ser substituída por `ODIN_CONFIG_DIR`. Na primeira execução, configurações legadas da pasta do projeto podem ser migradas; depois disso, atualizações do Git não devem sobrescrever a calibração local.

## Arquivos do Display F3

Por padrão, o F3 utiliza:

```text
data/config/odin_display_projects.json
data/config/odin_display_learning.json
data/config/odin_display_project_presence.json
data/config/odin_display_check_presence.json
```

As imagens das referências físicas/visuais são mantidas em diretórios associados aos respectivos arquivos de configuração, incluindo:

```text
display_project_presence/
display_check_presence/
```

## Referências físicas do F2

As fotografias de presença do F2 são mantidas sob o diretório de configuração, separadas por projeto:

```text
f2_board_presence/<projeto>/
```

## Resultados NG

A persistência de resultados grava fotografias **somente de placas NG** quando a opção correspondente está habilitada. A gravação é assíncrona e usa uma fila limitada para não bloquear a inspeção produtiva.

O destino padrão fica em:

```text
data/resultados/ng/
```

## Logs de produção

Os logs ficam em:

```text
data/logs/log_producao.txt
```

O repositório de log realiza rotação por quantidade de registros, mantendo arquivos anteriores para histórico operacional.

---

# 10. Instalação

## Windows

```bash
git clone https://github.com/carlosdaniel003/ODIN.git
cd ODIN
git checkout display
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Em Windows, `requirements.txt` instala `opencv-python`, além de `numpy` e `Pillow`.

## Linux

O repositório possui um instalador para a pilha de câmera Linux:

```bash
bash scripts/instalar_backend_camera_linux.sh
```

Ele prepara componentes como OpenCV do sistema, `v4l-utils` e plugins do GStreamer. O script também executa o diagnóstico de câmera ao final.

Para iniciar:

```bash
bash scripts/iniciar_odin_linux.sh
```

O launcher procura, nesta ordem, `.venv`, `venv` e `python3` do sistema e grava informações de inicialização em `data/logs/odin_launcher.log`.

Também é possível executar diretamente:

```bash
python main.py
```

---

# 11. Diagnóstico de câmera

O projeto possui utilitários específicos para investigação de câmera.

No Linux:

```bash
python scripts/diagnosticar_camera_linux.py
python scripts/diagnosticar_camera_linux.py --testar
```

O diagnóstico informa OpenCV, disponibilidade de GStreamer, dispositivos de vídeo, candidatos de backend e, quando solicitado, testa captura/resolução/FPS.

Também existe `diagnosticar_camera_lumus.py`, voltado ao diagnóstico de dispositivos no Windows por diferentes índices/backends e capaz de salvar frames válidos para comparação.

---

# 12. Testes

A suíte usa `unittest` e cobre desde funções ópticas isoladas até regressões de câmera, persistência, geometria, F2 e F3.

Para executar localmente:

```bash
python -m unittest discover -s tests
```

Entre os grupos de testes existentes estão:

- classificação, features, ROI circular/segmentada/livre e visualização;
- seleção, rotação e resolução da câmera;
- resolução mestre e persistência de projetos;
- F2 automático, ciclo, presença, rearme, guarda física e resolução Linux;
- arquitetura e isolamento do F3;
- sequência de CHECKS e transições;
- referências físicas e visuais do F3;
- H1/sonda positiva e fast gate;
- análise de máscaras, autoridade e gabaritos;
- ciclo energizado, deadlock físico e rearme;
- estabilidade final e aprovação em um frame;
- debug técnico, performance e status visual.

Os workflows em `.github/workflows` separam validações de câmera, launcher Linux, resolução mestre, F2 e diferentes contratos do F3.

---

# 13. Estrutura resumida do repositório

```text
ODIN/
├── .github/
│   └── workflows/               # CI por subsistema
├── assets/                      # identidade visual
├── data/
│   ├── config/                  # configurações e projetos
│   ├── logs/                    # logs de produção/runtime
│   └── resultados/              # fotografias NG
├── docs/
│   └── images/                  # imagens da documentação
├── scripts/                     # launcher e diagnóstico Linux
├── src/
│   ├── core/                    # visão e regras ópticas
│   ├── infra/                   # câmera, arquivos e persistência
│   ├── models/                  # modelos de domínio
│   ├── platform/                # F2, F3, Windows/Linux e runtime
│   └── ui/                      # interface desktop
├── tests/                       # testes unitários/regressão
├── config.py
├── main.py
├── requirements.txt
├── linux_local_config_bootstrap.py
├── diagnosticar_camera_lumus.py
└── estrutura_projeto.md
```

---

# 14. Princípios de segurança operacional do runtime

Algumas regras aparecem repetidamente no código porque são contratos do produto:

1. **F2 e F3 não devem interferir um no outro.**
2. Uma incerteza visual não deve ser convertida automaticamente em defeito.
3. Presença física e conformidade óptica são evidências diferentes.
4. A mesma placa não deve iniciar dois ciclos automáticos consecutivos sem remoção/rearme.
5. Uma renegociação de câmera não deve alterar silenciosamente a geometria das ROIs.
6. Debug e status informativos não devem modificar o resultado produtivo.
7. Otimizações de performance não podem reduzir as validações físicas/semânticas exigidas pelo fluxo.
8. A arquitetura nova deve assumir Windows/Linux desktop; Raspberry é legado transitório.

---

# 15. Estado atual da branch `display`

A branch já possui, de forma funcional e integrada:

- câmera ao vivo e seleção visual de dispositivo;
- parametrização por projeto;
- ROIs circulares, segmentos rotacionados e segmentos livres;
- referências múltiplas e resolução mestre;
- Produção F2 manual e automática;
- detecção de presença e ciclo de troca de placa no F2;
- Produção Display F3 com sequência de CHECKS;
- análise automática de máscaras no F3;
- referências físicas e visuais por projeto/CHECK;
- ROI para comparação visual;
- status informativo de análise visual;
- proteção contra falso OFF, falso disparo e reinspeção da mesma placa;
- snapshot de debug técnico do F3;
- persistência de resultados NG e logs;
- adapters específicos para câmera Linux/Windows;
- suíte extensa de testes de regressão.

O desenvolvimento atual está concentrado em robustez óptica, estabilidade de ciclo e comportamento de produção, especialmente na separação entre **estado físico da placa**, **estado semântico das máscaras** e **apresentação visual ao operador**.

---

## Autor

**Carlos Daniel**  
Desenvolvedor de Software | Técnico em Eletrônica

GitHub: [carlosdaniel003](https://github.com/carlosdaniel003)
