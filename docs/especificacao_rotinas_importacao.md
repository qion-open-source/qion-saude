# Especificação Técnica: Rotinas de Importação de Dados no QiON

**Versão:** 2.4 — revisada em 2026-11-03 (item 24.4: calibração do conteúdo importado e documento importado
somente leitura). Revisões anteriores: v2.3, 2026-11-03 (item 24.5); v2.2, 2026-09-14 (migrations até 067); v2.1, 2026-07-16 (base: QiON 1.31.1, migrations até 054).
**Documento complementar:** `docs/archive/parecer_tecnico_rotinas_importacao.md` (parecer de arquitetura
que fundamentou a v2.0 — arquivado como registro histórico; ver §7 para as decisões revisadas desde então)

> **Nota:** desde a implementação do autoatendimento web (Fases 1–8, confirmadas mescladas em
> `main`), o Fluxo 2 descrito neste documento pode ser executado tanto via CLI (equipe QiON,
> ver `docs/manual_implantacao.md`) quanto via interface web (autoatendimento do cliente,
> especificação técnica completa em `docs/especificacao_rotinas_importacao_autonoma.md`). As
> regras de negócio, validações e garantias transacionais descritas abaixo (§4) são as mesmas
> para os dois caminhos — a diferença está apenas em como a execução é disparada e acompanhada.

---

## 1. Objetivo

Definir os requisitos para um **Módulo de Importação de Dados** capaz de receber dados de sistemas legados e adequá-los automaticamente aos padrões do banco do QiON (chaves, obrigatoriedades, tipos, domínios de status e política de arquivos), por meio de dois fluxos distintos:

1. **Carga Rápida (Substituição de Digitação)** — upload de CSV via UI para popular tabelas de apoio.
2. **Migração Técnica (Implantação de Sistema Legado)** — pipeline sequencial de migração de dados históricos na implantação de novos clientes.

---

## 2. Regras Críticas de Negócio

### 2.1 Chaves relacionais (vinculante)

Não é permitido reaproveitar as chaves primárias (PK) e estrangeiras (FK) do sistema legado na estrutura final. O QiON gera seus próprios identificadores (`INTEGER PRIMARY KEY AUTOINCREMENT`, padrão de todas as tabelas). As chaves legadas são usadas **apenas como mapeamento temporário (de-para)** durante a migração e devem ser persistidas na tabela de mapeamento `implantacao_mapa` (ver §4.4) para auditoria e reexecução.

### 2.2 Vocabulário de status (correção sobre a versão 1.0)

Os status são **códigos internos em minúsculas** definidos por constraints `CHECK`; os rótulos em português existem apenas na UI:

| Entidade | Código interno a gravar | Rótulo UI | Fonte |
|---|---|---|---|
| `agendamentos` | conforme CSV, validado contra o domínio do `CHECK` | (varia conforme status) | `CHECK` em `app/migrations/016_agendamentos_tipo.sql:15-19` |
| `prontuarios` | `assinado = 0` (não há coluna `status`) | "Não assinado" | `app/migrations/027_prontuarios_multi.sql:16` |
| `documentos` | `rascunho` + `importado = 1` | "Importado" | `CHECK` em `app/migrations/038_documentos_status_finalizado.sql:23-24`; coluna em `079_documentos_importado.sql` |

### 2.3 Formato CSV canônico (ambos os fluxos)

- Codificação **UTF-8 com ou sem BOM** (`utf-8-sig`); arquivo em Latin-1/Windows-1252 deve ser rejeitado com mensagem orientando o "Salvar como CSV UTF-8" do Excel (comportamento já implementado em `app/services/servicos_importacao.py:55-67`).
- Delimitador **`;`** (ponto e vírgula), com **suporte a aspas duplas (RFC 4180)** para campos que contenham `;`, aspas ou quebras de linha. Os dois fluxos leem pelo mesmo `csv.reader` da stdlib, em `app/services/leitura_csv.ler_registros`.
- Limite de **16 MB por campo** (`LIMITE_CAMPO_CSV`, `app/services/leitura_csv.py:4`). Campo maior faz o arquivo ser recusado, com o número do registro.
- Primeira linha = cabeçalho, com nomes de colunas exatos definidos nos layouts (§3.2 e §4.3). Cabeçalho divergente → rejeição do arquivo inteiro.
- Datas em ISO 8601: `YYYY-MM-DD` para datas, `YYYY-MM-DD HH:MM:SS` para data-hora e `HH:MM` ou `HH:MM:SS` para hora. No Fluxo 2, a data precisa existir no calendário (`data_valida`, `data_hora_valida` e `hora_valida`, `app/services/implantacao/common.py:110-125`). Na gravação dos agendamentos, `data_hora_inicio` e `data_hora_fim` passam para o formato da tela da Agenda, `YYYY-MM-DDTHH:MM`, sem segundos (`data_hora_agenda`, `common.py:118-120`; a migração 081 converte os já gravados): a Agenda compara data-hora como texto e, com espaço, o agendamento importado sumia da visão Dia (a do celular) e da checagem de conflito de horário.
- Decimais com ponto, sem separador de milhar (`float()` em `app/services/implantacao/loader_agendamento_servicos.py:44`).
- O número de linha das ocorrências é o número do **registro**, contando o cabeçalho como 1 (`app/services/implantacao/parser.py:62`), não a linha física: um registro com quebra de linha entre aspas ocupa várias linhas no editor de texto.
- Linhas totalmente vazias são ignoradas.

### 2.4 Sanitização por campo (correção sobre a versão 1.0)

A sanitização deve ser **configurável por campo**, com dois perfis:

- **`texto_simples`** (padrão): remoção de tags HTML, caracteres de controle e prefixos de fórmula (`= + - @`), como já implementado em `servicos_importacao._sanitizar` (`app/services/servicos_importacao.py:47-52`).
- **`html_confiavel`**: para campos `conteudo` de `prontuario_modelos` e `documento_modelos` (HTML de editor rico). Remove apenas caracteres de controle e elementos perigosos (`<script>`, `<style>`, atributos `on*`, URLs `javascript:`), preservando a marcação estrutural. Aplicar o perfil `texto_simples` a esses campos destruiria o conteúdo dos modelos.

**Aspas simples em volta do HTML (itens 24.70 e 24.129):** antes do perfil `html_confiavel`, o conteúdo que chega inteiro entre uma aspa simples antes e outra depois (`'<p>…</p>'`, com espaços em volta, se houver) perde as duas aspas, com o aviso "Conteúdo HTML entre aspas simples — aspas removidas" na linha (`tirar_aspas_do_html`, `app/services/importacao_lote.py:88-92`). Vale para a importação pelas telas (modelos de prontuário e de documento, POPs), em que o aviso aparece na prévia, e para o `conteudo` do `07` e do `08` da importação de legado (`conteudo_importado`, `app/services/implantacao/common.py`). Aspa dentro do HTML (`<p>'A'</p>`) não muda.

**Estado no Fluxo 2 (2026-11-03):** o perfil `texto_simples` ainda não é aplicado. `titulo` (`08`) e `observacoes` (`02` e `04`) são gravados como vieram, só sem espaços nas pontas (`loader_documentos.py:48`, `loader_pacientes.py:75`, `loader_agendamentos.py:196`, em `app/services/implantacao/`). O `conteudo` de `07` e `08` passa pelo perfil `html_confiavel` (`sanitizar_html_confiavel`, `app/services/importacao_lote.py:84-85`, que chama `app/services/html_seguro.limpar_html_rico`). Remover tags e decodificar entidades nos campos de texto simples é o IMP-05, previsto no item 24.4.

---

## 3. Fluxo 1 — Carga Rápida (Substituição de Digitação)

### 3.1 Padrão de referência (já implementado para `servicos`)

O comportamento canônico é o do módulo de importação de serviços, que deve ser **generalizado, não duplicado**:

- Rotas: `GET /servicos/importar`, `POST /servicos/importar/analisar`, `POST /servicos/importar/confirmar` (`app/routers/servicos.py:88-139`).
- Serviço: `app/services/servicos_importacao.py` — análise → preview (novos/atualizados/erros/avisos) → confirmação com `BEGIN IMMEDIATE` + `rollback` em exceção.
- UI: `app/templates/servicos/importacao.html` (dropzone), partials `partials/servicos/preview_importacao.html` e `resultado_importacao.html`, JS `app/static/js/pages/servicos-importacao.js`, CSS `app/static/css/importacao.css`.
- Testes: `tests/services/test_servicos_importacao.py`.

Requisitos preservados do padrão: limite de **2 MB** por arquivo, extensão `.csv` obrigatória, preview obrigatório antes da gravação (duas etapas), relatório de erros por linha (`linha / campo / motivo`), avisos de duplicidade intra-arquivo ("última ocorrência vence"), transação única por confirmação.

### 3.2 Escopo de tabelas e layouts

| Tabela | Cabeçalho do CSV | Chave natural (dedup/upsert) | Observações |
|---|---|---|---|
| `servicos` | `codigo;descricao` | `codigo` (UNIQUE no banco) | Já implementado. Upsert; código existente inativo → erro por linha. |
| `prontuario_modelos` | `titulo;descricao;conteudo` | `titulo` normalizado | `conteudo` com perfil `html_confiavel` (§2.4). `descricao` opcional. |
| `documento_modelos` | `titulo;descricao;tipos_compativeis;conteudo` | `titulo` normalizado | `tipos_compativeis` é `NOT NULL` (`app/migrations/006_documentos.sql:9`) — obrigatório e não vazio. `conteudo` com perfil `html_confiavel`. |
| `calendario` | `titulo;data_programada;tipo;padrao` | (`titulo`, `data_programada`) | `tipo ∈ {PONTUAL, FIXO, MOVEL}` com default `PONTUAL`; `padrao` obrigatório quando `tipo ≠ PONTUAL` (colunas da migration 015). `data_programada` em `YYYY-MM-DD`. |
| `usuarios` (profissionais) | `usuario_id_legado;nome_completo;email;cpf` | `email` | Tela `/identity/usuarios/importar` (só administrador), com as regras de `app/services/implantacao/criacao_profissionais.py` (item 24.46). Diferenças do padrão: e-mail de usuário ativo já cadastrado não é atualizado (conta como "já cadastrado"); chave, e-mail ou CPF repetido no arquivo é erro da linha repetida, não "última ocorrência vence"; e-mail de usuário inativo e CPF de pessoa com usuário de outro e-mail são erro por linha. |

Como as tabelas de modelos e calendário **não possuem UNIQUE natural no banco**, a deduplicação por chave natural ocorre em nível de serviço: linha cujo valor da chave já exista em registro **ativo** → **atualização** (upsert); registro existente **inativo** → erro por linha pedindo reativação manual (mesmo comportamento de `servicos`).

### 3.3 Validações pré-carga (por arquivo, antes de qualquer escrita)

1. **Arquivo:** extensão `.csv`, tamanho ≤ 2 MB, codificação (§2.3).
2. **Esquema:** cabeçalho exato; número de colunas por linha (via `csv.reader`).
3. **Campo:** obrigatoriedade, limites de tamanho, domínio (`tipo` do calendário, formato de data), sanitização por perfil.
4. **Consistência:** duplicidades intra-arquivo (aviso), conflito com registros inativos (erro por linha).

Linhas com erro **não bloqueiam** as demais: o preview informa exatamente o que será gravado e o que será rejeitado; a confirmação grava apenas as válidas, em transação única.

### 3.4 Estrutura de implementação

Motor genérico em `app/services/importacao_lote.py` orientado por **descritores de layout** (um por tabela: colunas, perfis de sanitização, validadores, chave natural, função de upsert no repositório correspondente). Rotas de importação adicionadas aos routers já existentes de cada módulo (`prontuarios.py`, `documentos.py`, `calendario.py`), reutilizando template e partials genéricos parametrizados. `servicos_importacao.py` passa a ser um descritor do motor genérico (mantendo rotas e comportamento externos intactos). Detalhamento no parecer, §4.

---

## 4. Fluxo 2 — Migração Técnica (Implantação de Sistema Legado)

### 4.1 Modalidade de execução

A implantação tem duas modalidades, com o mesmo pipeline (`app/services/implantacao/orquestrador.py`):

1. **Envio pela tela** (autoatendimento, `docs/especificacao_rotinas_importacao_autonoma.md`): o administrador envia o `.zip` em `GET /implantacao/pacotes` (tela desde a PR #121), faz o DE-PARA de profissionais, que grava o `00_profissionais.csv` (`app/services/implantacao/mapeamento_usuarios.py:52-55`), e o dry-run roda sozinho; a execução exige confirmação na tela. O `.zip` traz os arquivos `01` a `10` e a pasta `anexos/` na raiz.
2. **Script CLI offline** (`scripts/implantacao.py`), com a aplicação parada, consumindo um **pacote de implantação** (diretório com os 11 CSVs numerados + subdiretório `anexos/`). Justificativa e alternativas no parecer, §4.2. O script opera em dois modos:

- `--dry-run` (default): executa **todas** as validações e produz o relatório, sem escrever nada.
- `--executar`: exige dry-run limpo na mesma versão do pacote; realiza backup físico prévio (§5.2) e grava.

As regras para quem exporta os dados do legado (formato, seleção, anexos, exportação do PostgreSQL) estão em `docs/manual_exportacao_legado.md`; o pré-validador `scripts/pre_validar_pacote_implantacao.py` confere o pacote na máquina de quem exporta, antes do envio.

### 4.2 Pipeline de execução (sequência obrigatória, revisada)

| Etapa | Entidade | Dependências (FKs reais) |
|---|---|---|
| 0 | `profissionais` (mapeamento) | usuários QiON já existentes |
| 1 | `pessoas` | — |
| 2 | `pacientes` | `pessoas` |
| 3 | `servicos` | — |
| 4 | `agendamentos` | `pacientes`, `profissionais` (§4.5) |
| 5 | `agendamento_servicos` | `agendamentos`, `servicos` |
| 6 | `agendamento_anexos` | `agendamentos` + arquivos físicos |
| 7 | `prontuarios` | `agendamentos`, `pacientes` (usuário herdado do agendamento) |
| 8 | `documentos` | `pessoas`, `profissionais` |
| 9 | `paciente_anexos` | `pacientes` (+ `profissionais`, opcional) |

**Revisão (QiON multiusuário, docs/especificacao_identity_multiusuario.md):** a premissa de "usuário QiON único provisionado" não vale mais — uma instalação pode ter vários usuários reais (administrador/colaborador/profissional). O pipeline **não cria** usuários novos (cadastro continua exclusivo do fluxo de convite/`/identity/setup`), mas passa a exigir um arquivo de mapeamento `00_profissionais.csv` (§4.3) ligando cada profissional legado a um `usuario_id` QiON **já existente e ativo**. `agendamentos` e `documentos` resolvem o dono de cada linha por esse mapa; `prontuarios` e `agendamento_anexos` herdam o dono do agendamento a que pertencem (sem coluna própria). Ausência de mapeamento para um profissional legado referenciado por qualquer linha do pacote é erro pré-carga, bloqueando o pacote inteiro (decisão D5 — `docs/archive/prompt_identity_multiusuario.md`).

### 4.3 Layouts dos arquivos do pacote

Todos com o formato canônico do §2.3. Colunas `*_legado` carregam as chaves do sistema de origem (nunca gravadas como PK/FK finais).

| Arquivo | Cabeçalho |
|---|---|
| `00_profissionais.csv` | `usuario_id_legado;usuario_id_qion` — mapeamento puro, não cria linha em nenhuma tabela de negócio; só valida que `usuario_id_qion` existe e está ativo e registra o de-para em `implantacao_mapa` (entidade `profissionais`). |
| `01_pessoas.csv` | `id_legado;cpf;nome_completo;data_nascimento;sexo;email;telefone;cep;logradouro;numero;complemento;bairro;cidade;estado` |
| `02_pacientes.csv` | `id_legado;pessoa_id_legado;codigo_legado;observacoes` |
| `03_servicos.csv` | `codigo;descricao` (mesmo layout do Fluxo 1 — tabela híbrida) |
| `04_agendamentos.csv` | `id_legado;usuario_id_legado;paciente_id_legado;data_hora_inicio;data_hora_fim;observacoes;status;operadora_id_legado` |
| `05_agendamento_servicos.csv` | `agendamento_id_legado;servico_codigo;quantidade;valor_unitario` |
| `06_agendamento_anexos.csv` | `agendamento_id_legado;arquivo_origem;nome_original` (`arquivo_origem` relativo à subpasta `anexos/` do pacote; dono herdado do agendamento) |
| `07_prontuarios.csv` | `id_legado;agendamento_id_legado;paciente_id_legado;conteudo;data_atendimento;hora_inicio;hora_fim` (dono herdado do agendamento) |
| `08_documentos.csv` | `id_legado;usuario_id_legado;pessoa_id_legado;titulo;tipos_compativeis;conteudo;data_hora_emissao` |
| `09_operadoras.csv` | `id_legado;nome` — obrigatório (pode ter zero linhas de dados); carregado **antes** de `04_agendamentos.csv` na ordem de etapas do orquestrador, apesar do sufixo numérico do nome do arquivo |
| `10_paciente_anexos.csv` | `paciente_id_legado;usuario_id_legado;data_aquisicao;arquivo_origem;nome_original` — obrigatório (pode ter zero linhas de dados); anexo direto do paciente, sem agendamento associado; `usuario_id_legado` opcional (vazio → `criado_por = NULL`); `arquivo_origem` relativo à mesma subpasta `anexos/` do pacote (compartilhada com `06_agendamento_anexos.csv`) |

No envio pela tela o `00_profissionais.csv` não vem no pacote: o DE-PARA o grava e substitui o que vier. `tipos_compativeis` (`08`) é texto livre (ex.: `laudo, declaracao`), usado na busca de documentos (`app/repositories/documentos.py:177`); não é JSON nem é validado. Em `05`, cada linha vira um item do atendimento, e o total é `SUM(quantidade * valor_unitario)` por agendamento (`app/repositories/financeiro.py:457`).

### 4.4 Mapeamento de-para e auditoria (novas tabelas — migration 050)

- **`implantacao_lotes`**: um registro por execução (`id`, `iniciado_em`, `finalizado_em`, `modo` dry-run/executar, `status` `CHECK IN ('em_andamento','concluido','falhou')`, `pacote_hash`, `resumo_json`).
- **`implantacao_mapa`**: de-para persistente (`lote_id` FK, `entidade`, `chave_legada`, `id_qion`, `criado_em`; `UNIQUE(lote_id, entidade, chave_legada)`). Usado durante o pipeline para resolver FKs e, após, como trilha de auditoria da origem de cada registro.
- **`implantacao_origens`** e **`implantacao_chaves`** (migration 089, item 24.45): a origem é a base legada, com nome dado no DE-PARA (ou `--origem` na linha de comando) e gravada no lote (`implantacao_lotes.origem_id`). A chave legada de `pessoas`, `pacientes`, `operadoras`, `agendamentos`, `prontuarios` e `documentos` fica guardada por origem (`PRIMARY KEY (origem_id, entidade, chave_legada)`, a primeira importação vale). Numa nova importação da mesma origem, a linha já importada é pulada e o de-para do lote aponta para o registro existente (seguindo `mesclada_em_id`/`mesclado_em_id`); registro apagado depois vira `aviso` e a linha é pulada, e também as que dependem dela; `05` e `06` de agendamento já importado são pulados; `10` de paciente já importado é pulado quando há anexo com o mesmo nome e tamanho. O nome da origem é comparado sem diferenciar maiúsculas nem acentos (`normalize()`, como o nome das operadoras; item 24.122). Os lotes executados antes da migration 089 ficam na origem `Importação inicial`.
- **`implantacao_ocorrencias`**: log estruturado por linha (`lote_id`, `entidade`, `linha`, `severidade` `CHECK IN ('erro','aviso','info')`, `campo`, `mensagem`, `tipo` (texto sem valores do pacote, desde a migração 078)).

### 4.5 Regras de negócio por entidade (alinhadas ao schema real)

- **`pessoas`:** `nome_completo NOT NULL`; `cpf` opcional porém `UNIQUE` — CPF já existente no banco vincula a pessoa existente (merge por CPF, sem sobrescrever dados já cadastrados) e registra ocorrência `info`; `sexo ∈ {M,F,X}`; `estado` ∈ UFs válidas (CHECKs de `030_pessoas_nome_nonnull.sql`). CPF duplicado **dentro do pacote** → erro pré-carga. Telefone válido é gravado em E.164 (`+55…`, `phone_validator.normalizar_e164_cadastro`, a mesma regra do cadastro pela tela: o celular sem o 9 é gravado com o 9); telefone inválido é gravado como veio, sem bloquear a linha. As mensagens de WhatsApp já recebidas desse número e ainda sem pessoa passam a apontar para a pessoa importada, e também as já enviadas a esse número sem pessoa que não estão mais na fila (`vincular_conversa_sem_pessoa`, item 3.22). Pessoa inserida com telefone válido recebe consentimento de WhatsApp (`origem='importacao'`), a mesma regra do cadastro pela tela (item 3.34), inclusive quem não é paciente (um responsável, por exemplo); telefone inválido não registra e gera ocorrência `aviso`; telefone vazio não registra nem avisa. Pessoa vinculada por CPF já existente (merge) não recebe nesta etapa, porque os dados dela não mudam. Contagem `optins_registrados` na etapa `pessoas` do relatório.
- **`pacientes`:** `pessoa_id UNIQUE` — uma pessoa só pode ter um registro de paciente; `codigo_legado` gravado em `pacientes.codigo` (migration 046).
- **`servicos`:** tabela híbrida; mesmas regras do Fluxo 1 (upsert por `codigo`).
- **`operadoras`:** nome obrigatório (vazio → erro pré-carga da linha); `id_legado` duplicado no arquivo → erro. Nome já existente no banco alvo (comparação normalizada — trim/case/acento-insensível, `normalize()`) é **reaproveitado** (registra o de-para para o `id` existente, não duplica); senão, insere com `ativo=1`. Nunca atualiza o nome de uma operadora já existente.
- **`agendamentos`:** gravar `tipo='atendimento'` fixo (única gravação válida para este loader, já que `paciente_id_legado` é obrigatório e a `CHECK` de pareamento tipo/paciente exige `paciente_id NOT NULL` para `tipo='atendimento'`); `status` obrigatório, lido do CSV e validado contra os 9 valores da `CHECK` de status (migration 016) — vazio ou fora do domínio gera erro pré-carga da linha, mesmo padrão dos demais campos obrigatórios da entidade (não bloqueia o arquivo inteiro); respeitar também `CHECK (data_hora_inicio < data_hora_fim)`. A escrita ocorre via repositório, **sem** a validação de conflito de horário do fluxo interativo (`agendar` em `app/services/atendimento.py`); sobreposições históricas geram ocorrência `aviso`, não erro (decisão D2 do parecer, a confirmar). `operadora_id_legado` vazio → `operadora_id = NULL` (particular); preenchido é resolvido contra `09_operadoras.csv`; valor não mapeado → erro de linha. Agendamento importado com status `agendado` ou `confirmado` **e** `data_hora_inicio` no futuro (no momento da execução) enfileira só o lembrete em `mensagem_fila` via `app/services/atendimento.enfileirar_mensagens_agendamento` com `confirmacao=False` (mesma função pública usada pelo fluxo interativo — promovida de `_enfileirar_mensagens_agendamento`; sem a confirmação imediata desde 10/11/2026) — o lembrete só é criado quando a instância tem modelo de mensagem aprovado ligado à finalidade `lembrete_consulta`; sem ele, nada entra na fila e só um aviso vai para o log (`app/repositories/atendimento.py:420-427`); importação histórica (data no passado) não dispara mensagens. Contagem `mensagens_enfileiradas` na etapa `agendamentos` do relatório.
- **`pacientes` — opt-in automático de WhatsApp (decisão D3a):** todo paciente importado cuja pessoa tenha telefone válido recebe consentimento automático em `wapp_optin` (`origem='importacao'`, número normalizado via `phone_validator.normalizar_e164`, registrado por `optin_manager.registrar_optin_sync` — nunca `INSERT` direto, preservando a trilha em `wapp_audit_log`). Telefone ausente/inválido → não registra, ocorrência `aviso`, paciente importado normalmente. Registro já existente para `(pessoa_id, numero)` — ativo ou revogado — **não é sobrescrito** (evita reativar consentimento revogado); revogado, neste ou em outro número da mesma pessoa (item 25.2), gera ocorrência `aviso`. Contagem `optins_registrados` na etapa `pacientes` do relatório. Desde o item 3.34 a etapa `pessoas` já registra o consentimento de toda pessoa inserida com telefone válido; aqui ele só é novo para o paciente cuja pessoa já existia no banco (merge por CPF), e é só esse caso que entra na contagem da etapa `pacientes`. As duas etapas usam a mesma função (`app/services/implantacao/optin_importacao.py`).
- **`agendamento_servicos`:** `quantidade` de 1 a 999, `valor_unitario` de 0 a 999999999.99, arredondado para centavos; `servico_codigo` resolvido contra `servicos` já importados/existentes.
- **`agendamento_anexos`:** ingestão dos arquivos físicos reutilizando a política única de anexos de `app/services/arquivos_util.py`: allowlist `MIME_PERMITIDOS` e mapa `EXTENSAO_PARA_MIME` — o tipo vem da extensão de `nome_original` (ou de `arquivo_origem`, quando `nome_original` está vazio; `loader_agendamento_anexos.py:40` e `:77`), porque o pacote não traz o tipo —, validação por conteúdo real (magic bytes/decodificação Pillow; `validar_apenas` no dry-run, `salvar_bytes` no executar), armazenamento em `pasta_quion()/anexos/<paciente_id>/` com nome `uuid4`, e geração de prévia `.webp` para HEIC/HEIF/TIFF em `caminho_preview` (migration 049). Arquivo referenciado no CSV e ausente no pacote, com tipo não homologado ou excedendo 20 MB → erro pré-carga da linha. `arquivo_origem` é relativo à subpasta `anexos/` do pacote e não pode sair dela: caminho absoluto, com letra de unidade ou com `..` é erro (`caminho_anexo_no_pacote`, `app/services/implantacao/common.py:40-50`); nome ausente que só difere de um existente por maiúsculas ou acentos é apontado na mensagem (`erro_anexo_ausente`, `common.py:79-86`).
- **`prontuarios`:** `agendamento_id NOT NULL` — todo prontuário deve referenciar um agendamento do pacote; prontuário órfão → erro pré-carga (alternativa via decisão D3 do parecer). Gravar `assinado=0` ("Não assinado"); `conteudo` e `data_atendimento` obrigatórios. Imagens com endereço externo ou embutidas (`data:`) saem do `conteudo`, com aviso (`common.conteudo_importado`).
- **`documentos`:** vinculados a **`pessoas`** (`pessoa_id`), não a pacientes. Gravar `status='rascunho'`, `numero_documento=NULL` (índice único parcial `uq_documentos_numero` — a numeração é do QiON, não do legado). Contrato com quem exporta (decisão de 2026-11-02): o `conteudo` traz só o corpo do documento, sem cabeçalho, rodapé nem assinatura (`docs/manual_exportacao_legado.md` §4.8). O loader corta o conteúdo no primeiro marcador `<!-- assinatura -->` ou numa linha `---`, com aviso; uma linha horizontal (`<hr>`), padrão real dos rodapés legados (IMP-08), não corta nada e gera aviso para conferir se o exportador cumpriu o contrato. Imagens com endereço externo ou embutidas (`data:`) saem do `conteudo`, com aviso (IMP-09). `titulo` vira texto simples (sem tags e com entidades HTML decodificadas, IMP-05), assim como `conteudo_texto_simples`. O documento é gravado com `importado = 1` (IMP-10): histórico somente leitura, que não finaliza, não edita, não remove e não imprime; a tela mostra "Importado". O original assinado fica guardado pela clínica fora do QiON.
- **`paciente_anexos`:** anexo direto do paciente (migration 061), sem depender de agendamento. `paciente_id_legado` resolvido contra `02_pacientes.csv`; não encontrado → erro pré-carga da linha. `usuario_id_legado` opcional (sistemas legados tipicamente não rastreiam quem anexou um arquivo solto do paciente): vazio → `criado_por = NULL`; preenchido e não encontrado em `00_profissionais.csv` → erro pré-carga da linha, mesmo padrão de `operadora_id_legado` em `04_agendamentos.csv`. `data_aquisicao` obrigatório, validado no formato `YYYY-MM-DD` (§2.3) — ausente ou fora do formato → erro pré-carga da linha; a rota interativa (`app/routers/pacientes.py`) também confere a data no serviço (`conferir_data` de `app/services/_validacao_utils.py`, item 1.122). Arquivo físico, allowlist de tipos e geração de prévia `.webp` seguem a mesma política de `agendamento_anexos` (§4.5), compartilhando a subpasta `anexos/` do pacote. Inserção via `app.repositories.pessoas.inserir_anexo_paciente` (reaproveitado da rota interativa, sem `INSERT` SQL duplicado no loader).

### 4.6 Validação pré-carga (obrigatória, três camadas, fail-fast)

1. **Esquema por arquivo:** presença dos arquivos obrigatórios, cabeçalhos, tipos, obrigatoriedades, domínios (espelhando os CHECKs do banco).
2. **Consistência intra-pacote:** unicidade de `id_legado` por arquivo, CPFs duplicados, integridade referencial cruzada (toda FK legada referenciada deve existir no arquivo da entidade-mãe), existência física de todo anexo referenciado, confinado à subpasta `anexos/` (§4.5).
3. **Consistência contra o banco:** colisões de CPF/`servicos.codigo` classificadas (merge/upsert/erro conforme §4.5).

Qualquer **erro** em qualquer camada impede a execução (`--executar` recusa pacote com dry-run sujo). Avisos não impedem.

O pré-validador `scripts/pre_validar_pacote_implantacao.py` repete, na máquina de quem exporta e antes do envio, a camada 1 (arquivos, UTF-8, cabeçalho, número de colunas) e parte da camada 2 (referências entre arquivos e anexos: caminho, nome, extensão e tamanho). Não substitui o dry-run. Mostra a chave de cada registro com problema (primeira coluna) e conta os arquivos de `anexos/` que nenhum CSV cita; só grava alguma coisa com `--sem-anexos-nao-citados <novo.zip>`, uma cópia do pacote sem esses arquivos (o original não muda); `tests/scripts/test_pre_validar_pacote_implantacao.py` falha se os cabeçalhos, extensões e limites dele divergirem dos do servidor.

---

## 5. Transações, Erros e Rollback

- **Fluxo 1:** transação única por confirmação (`BEGIN IMMEDIATE` … `commit`/`rollback`), padrão já implementado em `servicos_importacao.executar` (`app/services/servicos_importacao.py:174-200`).
- **Fluxo 2:** backup físico prévio de `qion.db` (e cópia de segurança nula de `anexos/` — a implantação só **adiciona** arquivos) + **uma transação por lote** com `SAVEPOINT` por etapa do pipeline. Falha em qualquer etapa → `ROLLBACK` total + remoção compensatória dos arquivos físicos já copiados (registrados em manifesto de compensação) + lote marcado `falhou`. Detalhamento no parecer, §5.
- Toda execução (ambos os fluxos) registra resultado em log estruturado; o Fluxo 2 adicionalmente persiste em `implantacao_lotes`/`implantacao_ocorrencias` e gera relatório legível no diretório de dados.

---

## 6. Critérios de Aceite

1. As quatro tabelas do Fluxo 1 possuem rotina de importação com preview, comportamento e UI idênticos ao padrão de `servicos`.
2. Parser CSV aceita campos com `;`, aspas e quebras de linha (RFC 4180) em ambos os fluxos.
3. Nenhuma PK/FK legada é gravada como identificador final; todo registro implantado é rastreável via `implantacao_mapa`.
4. Dry-run do Fluxo 2 não altera banco nem storage e produz relatório completo de erros/avisos.
5. Falha no meio do pipeline de implantação deixa banco e storage exatamente no estado anterior (verificável por hash do backup).
6. Anexos importados respeitam a allowlist vigente, validação por conteúdo real e geração de prévia (paridade com o upload interativo).
7. `pytest` verde e `python scripts/check_conformance.py` com saída 0 ao fim de cada lote de implementação.

---

## 7. Decisões (confirmadas — implementadas)

As decisões D1–D5 originalmente propostas no parecer técnico (`docs/archive/parecer_tecnico_rotinas_importacao.md`
§7) foram confirmadas e implementadas, com uma revisão relevante sobre a recomendação original de D1:

- **D1 (revisada — multiusuário).** A recomendação original do parecer ("remapear tudo para o usuário
  QiON único provisionado") foi **superada** pela introdução do QiON multiusuário
  (`docs/especificacao_identity_multiusuario.md`). O pipeline passou a exigir `00_profissionais.csv`
  (§4.2, §4.3): mapeamento explícito `usuario_id_legado;usuario_id_qion` para um usuário QiON já
  existente e ativo. `agendamentos` e `documentos` resolvem o dono de cada linha por esse mapa;
  `agendamento_anexos` e `prontuarios` herdam o dono do agendamento a que pertencem. Profissional legado
  referenciado sem mapeamento correspondente é erro pré-carga, bloqueando o pacote inteiro.
- **D2 — confirmada.** Sobreposição de horário em agendamento histórico gera ocorrência `aviso`, não
  bloqueia; a validação de conflito do fluxo interativo (`app/services/atendimento.py`) não é chamada
  pelo pipeline de implantação. Implementado em `loader_agendamentos._tem_sobreposicao`.
- **D3 — confirmada.** Prontuário sem agendamento correspondente no pacote é erro pré-carga (não gera
  agendamento sintético). Implementado em `loader_prontuarios.py`.
- **D4 — confirmada (Fluxo 1).** `prontuario_modelos`/`documento_modelos` com título já existente:
  upsert por título normalizado, consistente com `servicos`. Implementado no motor genérico de
  importação (`app/services/importacao_lote.py`).
- **D5 — revista em 2026-11-03.** Cada campo de CSV tem limite de 16 MB nos dois fluxos
  (`LIMITE_CAMPO_CSV`, `app/services/leitura_csv.py:4`); campo maior faz o arquivo ser recusado com o
  número do registro. Antes do item 24.2, o limite padrão do módulo `csv` (128 KB) derrubava a rota com
  erro 500 (IMP-03). Não há limite para o tamanho total de cada CSV; o envio pela tela exige espaço livre
  de pelo menos 20% do disco e de 2 vezes o `.zip` (`app/services/implantacao/upload.py:108-115`). O
  limite por **arquivo de anexo** continua o da política geral de anexos: 20 MB
  (`arquivos_util.MAX_BYTES_POR_ARQUIVO`) e, desde o item 24.85 (17/11/2026), 100 MB para `.stl`, `.rar`
  e `.mp4` (`arquivos_util.MAX_BYTES_ARQUIVO_GRANDE`).

Validação ponta a ponta do pipeline completo contra um pacote real (~9.650 agendamentos, 6.908
prontuários, 1.255 documentos) documentada em `docs/relatorio_validacao_implantacao.md` (2026-07-16).
