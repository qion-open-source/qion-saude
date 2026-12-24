# Especificação Técnica: Autoatendimento Web para Migração Técnica (Fluxo 2)

**Versão:** 1.0
**Status:** Confirmado — Decisões da Seção 5 adotadas por Augusto em 2026-09-14 (aplicado o valor recomendado de cada uma, incluindo os dois valores numéricos em aberto). Fases 1, 2, 3 e 7 do artefato de acompanhamento liberadas para geração de prompt de implementação; Fases 4, 5, 6, 8 e 9 seguem bloqueadas por dependência de fase, não por decisão.
**Documentos vinculados:** `docs/especificacao_rotinas_importacao.md` (v2.2, §4 — Fluxo 2, base inalterada), `docs/manual_implantacao.md`, `CLAUDE.md`, `docs/protocolo_branch_push_pr_prompts.md`.
**Origem:** formaliza e corrige a proposta técnica entregue por Augusto em `especificacao_rotinas_importacao_autonoma.md` (documento de referência, não normativo — ver Seção 3 para a análise crítica que motivou as mudanças abaixo).

---

## 1. Objetivo e escopo

Permitir que o próprio cliente execute o **Fluxo 2 — Migração Técnica (Implantação de Sistema Legado)**, hoje descrito em `docs/especificacao_rotinas_importacao.md` §4, por interface web (UI), sem intervenção da equipe técnica QiON — preservando **integralmente** as garantias de segurança, validação e transacionalidade já implementadas em `app/services/implantacao/orquestrador.py` e descritas em §4.6/§5 do documento base.

**Fora de escopo desta especificação:**
- Qualquer alteração ao Fluxo 1 (Carga Rápida — `docs/especificacao_rotinas_importacao.md` §3).
- Qualquer alteração aos layouts de arquivo ou regras de negócio por entidade (§4.3/§4.5 do documento base permanecem autoritativos e inalterados).
- Qualquer relaxamento da validação fail-fast de três camadas (§4.6).
- Suporte a pacotes preparados para uma versão do QiON diferente da atualmente implantada na instância (ver §7 — Limitação assumida).

**Princípio orientador:** a rota CLI existente (`scripts/implantacao.py`, uso assistido pela equipe QiON) **não é substituída** — continua existindo para os casos em que a equipe QiON executa a migração diretamente. A rota web é uma **segunda porta de entrada** para o mesmo motor (`orquestrador.executar_pipeline()`), não uma reescrita dele.

---

## 2. Estado atual (referência — não duplicar o documento base)

Resumo do que já existe, com evidência `arquivo:linha`, para fundamentar as decisões das Seções 4 e 5:

- **Modelo de execução atual:** CLI offline, aplicação parada (`docs/manual_implantacao.md`, §1; `docs/especificacao_rotinas_importacao.md` §4.1). `scripts/implantacao.py` é um shim de ~47 linhas (`argparse` com `--pacote`, `--dry-run`/`--executar`) que delega tudo a `app.services.implantacao.orquestrador.executar_pipeline(pasta_pacote, executar)`.
- **`executar_pipeline()` é síncrona e bloqueante** (`orquestrador.py:213`) — `def`, não `async def`; usa `sqlite3.Connection` puro, sem `await` em nenhum ponto do arquivo. Chamá-la ingenuamente dentro de uma rota `async` do FastAPI **bloquearia o único worker do processo** (`deploy/qion.service`: `--workers 1`) para todos os usuários simultaneamente — exatamente o sintoma que o próprio changelog do projeto já documentou e corrigiu para PDF/WeasyPrint, ICP/pyHanko e bcrypt (offload em `app/routers/documentos.py`, `app/routers/identity.py` e `app/services/documentos_icp.py`, desde v1.34.0: *"Antes dessas correções, qualquer dessas operações congelava a aplicação inteira para todos os usuários simultaneamente"*).
- **Pipeline de 11 etapas em transação única com SAVEPOINT por etapa** (`orquestrador.py:55-97`): `profissionais → pessoas → pacientes → servicos → operadoras → agendamentos → agendamento_servicos → agendamento_anexos → prontuarios → documentos → paciente_anexos`.
- **Garantias já implementadas** (não recriar, apenas expor via UI): validação fail-fast de 3 camadas (§4.6 do doc base); backup físico pré-escrita via checkpoint de WAL + cópia (`qion.db.pre-implantacao-<timestamp>`); rollback total por `SAVEPOINT`/manifesto de compensação de arquivos físicos; guarda de idempotência por hash SHA-256 do pacote (`buscar_ultimo_lote_por_hash`); recuperação automática de manifesto órfão se o processo for interrompido no meio de um `--executar` (`orquestrador.py:_limpar_manifestos_orfaos`).
- **Persistência de auditoria já pronta para UI:** `implantacao_lotes` (`app/migrations/050_implantacao_lotes.sql`) — `status IN ('em_andamento','concluido','falhou')`, `resumo_json`; `implantacao_ocorrencias` — `severidade IN ('erro','aviso','info')` por linha/campo. Um painel de acompanhamento web pode ler essas tabelas diretamente, sem nenhum esquema novo.
- **Concorrência com o restante do processo:** o app já roda 4 laços assíncronos de fundo dentro do mesmo `lifespan` (`app/main.py` — `dispatcher`, `sincronizacao`, `scheduler`, `purge_loop`; nota de 01/12/2026: depois desta especificação entrou mais um, `iniciar_loop_midias`, e a lista de hoje está no `lifespan`), todos usando `asyncio.create_task`, nunca uma fila externa (Celery/RQ/Huey). Não existe *broker* (Redis ou equivalente) em nenhum lugar do repositório, nem no `requirements.txt`, nem nos scripts de `deploy/`.
- **Deploy é um único processo por cliente**, sem contêiner: `deploy/qion.service` fixa `ExecStart=... uvicorn app.main:app ... --workers 1`; `deploy/nginx.conf` fixa `client_max_body_size 110M` (era `50M` até a PR #163, item 24.85: STL, RAR e MP4 até 100 MB cada). Não há Docker, CI/CD ou multi-tenant entre instâncias (`CLAUDE.md:17-18`).
- **Escala real de anexos:** `docs/relatorio_validacao_implantacao.md:133` documenta um caso real de pacote com pasta `anexos/` de **9,5 GB** — a preocupação do documento de referência com upload de arquivos grandes é procedente e tem precedente real, não é hipotética.

---

## 3. Análise crítica do documento de referência (`especificacao_rotinas_importacao_autonoma.md` do cliente)

Esta seção documenta, para rastreabilidade, os problemas identificados no documento original que motivaram as correções desta especificação.

### 3.1 Erros

**E1 — Equivalência de garantias apresentada como já resolvida.** A tabela comparativa do documento original afirma que "Validação e Segurança" fica **"Mantida (Mesmas regras de negócio e transacionalidade)"** na coluna da proposta assíncrona, como se fosse uma consequência automática da migração para worker. Não é: preservar essas garantias sob execução concorrente com o resto da aplicação é exatamente o trabalho de engenharia que falta especificar (Seção 4.3). Tratar isso como já resolvido subestima o risco central do projeto.

**E2 — "asyncio com worker dedicado" tratado como equivalente a Celery/RQ/Huey.** O documento lista as quatro opções lado a lado como se fossem intercambiáveis. Não são: Celery/RQ/Huey exigem um *broker* (tipicamente Redis) que não existe em nenhuma camada da infraestrutura atual (Seção 2) — introduzi-lo seria um aumento real de superfície operacional (novo serviço, novo processo a monitorar, nova rotina de backup) para uma funcionalidade que roda raramente (idealmente uma vez por cliente, na implantação). "asyncio com worker dedicado", por outro lado, ainda é ambíguo: `asyncio.create_task` sozinho **não** tira uma função síncrona do caminho do event loop — é necessário descarregar a chamada numa thread de trabalho, o padrão que o próprio código-base já usa (`run_in_threadpool` nos routers e `anyio.to_thread.run_sync` em `app/services/documentos_icp.py`). O documento não faz essa distinção, que é o ponto técnico decisivo.

### 3.2 Lacunas

**L1 — Bloqueio de escrita concorrente tratado como opcional, não como requisito.** A "Abordagem 2 (Modo de Manutenção)" é apresentada como resposta a "se o acesso concorrente... for um risco impeditivo" — uma condicional. Mas o motivo histórico de a implantação rodar com a aplicação parada é precisamente esse risco, e nada mudou no modelo de concorrência do SQLite (`BEGIN IMMEDIATE`, um único escritor) entre a versão CLI e a proposta web. Para um pacote que grava milhares de linhas em uma única transação longa, com usuários reais navegando a aplicação ao mesmo tempo, isso é um requisito, não uma opção — ver D2/D3 (Seção 5).

**L2 — Duas etapas (mapeamento de usuários) tratadas com uma sequência de upload que não fecha.** O documento propõe (Passo 2) que a UI leia `usuario_id_legado` dos arquivos enviados para montar a tela de DE-PARA e só então gerar `00_profissionais.csv` — mas `00_profissionais.csv` é um dos 11 arquivos que compõem "o pacote completo" no Passo 1 (upload único do `.zip`). Não há como o cliente enviar um pacote completo (que inclui `00_profissionais.csv`) e a UI *também* gerar esse mesmo arquivo a partir da leitura dos outros. A sequência precisa de duas fases explícitas de upload/montagem — detalhado em §4.5.

**L3 — Nenhuma menção a controle de acesso ou ao caráter destrutivo/irreversível da operação.** O documento não especifica quem pode acionar a migração, nem trata do fato de que isto passa a ser uma operação de escrita em massa, autoatendida, disponível a qualquer momento (não apenas durante a implantação inicial), em uma instância que pode já ter dados reais de pacientes. Ver D1/D4 (Seção 5).

**L4 — Segurança do upload e da extração não especificada.** "Diretório temporário seguro" não define: proteção contra *zip-slip* (path traversal na descompactação), verificação de espaço em disco livre antes de extrair um `.zip` que pode conter 9,5 GB (precedente real, Seção 2), nem reaproveitamento explícito do *allowlist* de extensão/MIME já usado pelo pipeline (`arquivos_util`) para os anexos dentro do pacote.

**L5 — Limite de upload da nginx não é mencionado.** `client_max_body_size 50M` (`deploy/nginx.conf`) inviabiliza qualquer envio de arquivo único acima de 50 MB — o próprio documento pede "upload resumível (chunked)" no item seguinte, mas não conecta essa exigência ao limite existente, nem especifica se o limite deve subir (com risco de exaustão de memória/disco em um droplet de recursos pequenos, `MemoryMax=1500M`) ou se o upload em chunks pequenos evita tocar nesse limite. *Atualização 2026-12-01:* desde a PR #163 os modelos de `deploy/` aceitam `110M` por envio (`docs/parecer_tecnico_extensoes_arquivos.md`, D4); o texto acima descreve o limite da época da análise.

**L6 — Cancelamento e recuperação de falha do lado do usuário não tratados.** O CLI pode ser interrompido com Ctrl-C e tem recuperação automática de manifesto órfão na próxima execução (Seção 2). A UI não especifica se existe um botão de cancelamento, em qual fase ele é seguro, nem o que o operador vê se o processo do servidor reiniciar no meio de um `--executar` disparado por ele.

**L7 — Tratamento de avisos (não bloqueantes) na tela de diagnóstico.** O documento define corretamente que o botão de confirmação só libera com zero erros, mas não trata dos avisos — o Fluxo 2 já aceita avisos sem bloquear (§4.6 do doc base), porém, tratando-se de dados clínicos indo para uma instância em produção, uma confirmação explícita e registrada de que os avisos foram revisados tem valor de trilha de auditoria (relevante sob LGPD, dado tratar-se de dados de saúde).

**L8 — Observabilidade do lado da equipe QiON.** Removendo a equipe QiON do fluxo operacional, nada no documento propõe como a equipe fica ciente de que uma migração autoatendida está em curso ou fracassou em algum cliente — o próprio código-base já tem uma integração de e-mail transacional pronta (Brevo, adicionada para recuperação de senha) que resolve isso sem infraestrutura nova.

**L9 — Retenção/limpeza dos arquivos temporários não especificada**, nem reaproveitamento do laço `purge_loop` já existente no `lifespan` para essa finalidade.

### 3.3 Sobreposições

**S1 — As três "arquiteturas" não são alternativas mutuamente exclusivas; o documento as apresenta como se fossem.** Abordagem 1 (worker) e Abordagem 2 (lock de manutenção) resolvem problemas diferentes e complementares (assincronia/responsividade vs. integridade transacional sob concorrência) — a especificação final precisa combiná-las, não escolher uma das duas (ver §4).

**S2 — Abordagem 3 (subprocesso CLI via `subprocess.Popen`) é uma versão estritamente inferior da Abordagem 1.** Como `executar_pipeline()` já é uma função Python importável e chamável diretamente (Seção 2), invocar `scripts/implantacao.py` como processo do sistema operacional apenas adiciona: overhead de *spawn* de processo, perda de tipagem/tratamento de erro estruturado (tudo vira parsing de `stdout`/`stderr`), e uma segunda cópia do código de leitura de progresso que a Abordagem 1 já cobre nativamente. É rejeitada nesta especificação (ver §4.11), não mantida como opção paralela.

---

## 4. Arquitetura proposta (consolidada)

### 4.1 Visão geral do fluxo

```
Upload (chunks) → Extração segura → Detecção de usuario_id_legado
    → Wizard DE-PARA → Geração de 00_profissionais.csv → Pacote completo (11 arquivos)
    → Dry-run automático (thread) → Diagnóstico (erros/avisos)
    → [gate: 0 erros + avisos confirmados] → Confirmação reforçada (se aplicável)
    → Execução (thread, sob gate de manutenção) → Painel de acompanhamento (polling)
    → Conclusão (sucesso/falha) → Notificação por e-mail → Limpeza programada
```

### 4.2 Execução em segundo plano

`executar_pipeline()` é chamada **sem nenhuma alteração de assinatura ou de comportamento interno** a partir de uma rota assíncrona via `anyio.to_thread.run_sync` (implementado em `executar_pipeline_async()`, `app/services/implantacao/orquestrador.py`) — o mesmo padrão da assinatura ICP-Brasil em `app/services/documentos_icp.py`; PDF e bcrypt usam o equivalente `run_in_threadpool` nos routers. Isso evita bloquear o único worker do processo sem introduzir Celery/RQ/Huey/Redis (rejeitados — ver §4.11 e E2/§3.1). Um parâmetro opcional de *callback* de progresso pode ser adicionado ao orquestrador (aditivo, compatível com o uso atual pelo CLI) para que a rota web atualize `implantacao_lotes` etapa a etapa — a ser detalhado no prompt de implementação da Fase 1.

### 4.3 Proteção de concorrência (combina Abordagens 1+2 do documento de referência)

Durante a fase de **escrita** (`--executar`) — não durante o dry-run, que é somente leitura e seguro para rodar concorrentemente — um gate de manutenção bloqueia rotas de escrita do restante da aplicação (retornando 503 com mensagem explicativa), reaproveitando a mesma tabela `implantacao_lotes` como fonte de verdade (`status='em_andamento' AND modo='executar'`) em vez de uma flag em memória isolada — importante porque o processo pode, em tese, reiniciar. O comportamento dos laços assíncronos de fundo existentes (`dispatcher`, `scheduler`, `purge_loop`, sincronização) durante essa janela é uma decisão a confirmar (D3, Seção 5) — pausar é o padrão recomendado.

Atualização de 11/12/2026 (itens 24.141 e 24.142): o dry-run grava e desfaz numa cópia do banco, feita pelo backup online do SQLite (`_abrir_copia_para_validacao` em `app/services/implantacao/orquestrador.py`), e não segura mais a reserva de gravação do banco real; a cópia ocupa o tamanho do banco no disco enquanto a validação roda. O lote `em_andamento` sem execução viva (a trava `implantacao_<lote_id>.vivo`, segurada pelo pipeline do começo ao fim, está livre) passa a `falhou` na subida do serviço e no começo de cada importação, e o gate deixa de valer para ele.

### 4.4 Upload resumível e extração segura

Endpoint dedicado de upload em chunks (sem depender de subir `client_max_body_size` globalmente — L5/§3.2), escrita direta em disco (nunca buffer total em memória), diretório de trabalho por tentativa (`QUION_DATA_DIR/tmp/implantacao/<uuid>/`). Extração do `.zip` com validação de que todo caminho resultante permanece dentro do diretório de destino (proteção contra *zip-slip* — L4/§3.2) e checagem de espaço livre em disco antes de extrair (rejeitar com mensagem clara se insuficiente — relevante em um droplet pequeno, precedente real de pacote de 9,5 GB, Seção 2). Arquivos dentro de `anexos/` passam pelo mesmo *allowlist* de extensão/MIME já usado pelo pipeline (`arquivos_util`).

Atualização de 14/12/2026 (item 24.143): a extração vai para `extraido.tmp` e só ganha o nome `extraido` inteira, então a extração interrompida não vale como pacote pronto; uma extração por vez no processo (trava em `app/services/implantacao/upload.py`). A rota `POST /implantacao/pacotes/<uuid>/finalizar` põe a extração em segundo plano, espera até 20 s e responde `202` com `extraindo` se ela não terminou; o navegador chama de novo até receber `extraido`.

### 4.5 Wizard de mapeamento de usuários (resolve L2/§3.2)

Fluxo em duas fases, preservando o contrato de "pacote completo de 11 arquivos" que o orquestrador já espera, sem alterar `loader_profissionais.py`:

1. **Fase A:** cliente envia os 10 arquivos de dados (todos exceto `00_profissionais.csv`) + `anexos/`. O servidor extrai, dos 10 arquivos, o conjunto distinto de `usuario_id_legado` referenciados.
2. **Fase B:** UI apresenta a tela de mapeamento (usuário legado → usuário QiON ativo da instância). Ao confirmar, o servidor gera `00_profissionais.csv` server-side com o layout exato já especificado em §4.3 do documento base, e monta o pacote completo de 11 arquivos no diretório de trabalho — a partir daqui, o pipeline roda exatamente como hoje, sem nenhuma diferença de comportamento.

### 4.6 Painel de acompanhamento

Reaproveita `implantacao_lotes`/`implantacao_ocorrencias` sem esquema novo. Atualização via *polling* HTMX (`hx-trigger="every 2s"`, consistente com a stack existente — HTMX 1.9.12, sem WebSocket em nenhum outro lugar do projeto) — WebSocket é rejeitado nesta especificação por introduzir um paradigma de frontend não usado em nenhuma outra tela do QiON (§4.11).

### 4.7 Controle de acesso e liberação por cliente (resolve L3/§3.2)

Rota restrita a `administrador`. A disponibilidade do recurso em cada instância é controlada por *feature flag* (D1, Seção 5) — não fica disponível por padrão a todo cliente assim que a versão é implantada. Quando a instância já tem dados reais além do bootstrap (contagem de `pacientes` acima de um limiar pequeno), a UI exige confirmação reforçada (digitar uma frase de confirmação) e exibe um aviso de que pode se tratar de uma segunda tentativa — reaproveitando a mensagem que a guarda de idempotência por hash já produz (D4, Seção 5).

### 4.8 Auditoria e observabilidade (resolve L8/§3.2)

Início, conclusão e falha de cada execução autoatendida disparam um e-mail para o suporte QiON via a integração Brevo já existente no projeto (adicionada para recuperação de senha) — sem infraestrutura nova (D7, Seção 5).

### 4.9 Retenção e limpeza (resolve L9/§3.2)

O diretório temporário de um lote concluído com sucesso é removido logo após a confirmação da transação. Em caso de falha, é retido por um número de dias a definir (D10, Seção 5) para diagnóstico, e sua expiração é incorporada ao laço `purge_loop` já existente no `lifespan` (`app/main.py`) — não um mecanismo de limpeza novo e paralelo.

### 4.10 Cancelamento (resolve L6/§3.2)

Permitido livremente durante o dry-run (somente leitura, sem custo de reverter). Durante `--executar`, **não** é exposto cancelamento via UI nesta primeira versão — alinhado ao mecanismo de recuperação por manifesto órfão já existente, que assume que uma execução interrompida só é tratada na próxima inicialização do processo, não por uma ação explícita do usuário em pleno voo (D9, Seção 5).

### 4.11 Rejeitado explicitamente

- **Subprocesso CLI via `subprocess.Popen`** (Abordagem 3 do documento de referência) — estritamente inferior à chamada direta em thread (S2/§3.3).
- **Celery / RQ / Huey** — exigem broker inexistente na infraestrutura atual; aumento de superfície operacional desproporcional a uma funcionalidade de uso raro por instância (E2/§3.1).
- **WebSocket para o painel de acompanhamento** — paradigma de frontend não usado em nenhuma outra tela do QiON; polling HTMX é suficiente para uma barra de progresso de 11 etapas.

---

## 5. Decisões (confirmadas em 2026-09-14 — implementar conforme abaixo)

Confirmado por Augusto no chat do Cowork em 2026-09-14: aplicar a recomendação/default de cada uma das 10 decisões abaixo.

- **D1 — Liberação do recurso por instância.** Feature flag explícita por instância — suporte QiON habilita por cliente; não disponível por padrão a nenhum `administrador`.
- **D2 — Mecanismo do gate de manutenção.** Middleware global bloqueando toda rota de escrita (exceto a do próprio acompanhamento do lote) enquanto houver lote `em_andamento`/`executar`.
- **D3 — Comportamento dos laços assíncronos existentes durante a janela de `--executar`.** Pausar `dispatcher`/`scheduler`/`purge_loop`/sincronização durante a janela e retomar ao final.
- **D4 — Confirmação reforçada quando a instância já tem dados reais.** Exigir frase de confirmação digitada + aviso quando a contagem de `pacientes` exceder **5**.
- **D5 — Protocolo de upload resumível.** Chunks simples via POST sequencial numerado, sem dependência nova.
- **D6 — Limite/local de armazenamento temporário e checagem de espaço em disco.** `QUION_DATA_DIR/tmp/implantacao/<uuid>/`; recusar extração se o espaço livre projetado ficar abaixo de **20% do disco livre ou 2× o tamanho do `.zip` enviado (o que for maior)**.
- **D7 — Notificação de auditoria ao suporte QiON.** E-mail via Brevo (infraestrutura já existente) no início, na conclusão e na falha de cada execução autoatendida.
- **D8 — Confirmação de avisos não bloqueantes antes de liberar `--executar`.** Checkbox obrigatório "revisei os avisos abaixo" quando `implantacao_ocorrencias` tiver pelo menos uma linha `severidade='aviso'`, registrado para trilha de auditoria.
- **D9 — Cancelamento durante `--executar`.** Não permitido via UI nesta primeira versão (§4.10).
- **D10 — Retenção de arquivos temporários após falha.** Manter por **7 dias corridos**, expirados pelo `purge_loop` existente.

---

## 6. Critérios de aceite (nível de especificação — detalhados por fase no artefato de acompanhamento)

- [ ] `orquestrador.executar_pipeline()` continua funcionando de forma idêntica quando chamada pelo `scripts/implantacao.py` (CLI) — nenhuma mudança de comportamento ou assinatura pública observável pelo uso atual.
- [ ] Nenhuma escrita de dados ocorre fora de uma transação única com `SAVEPOINT` por etapa, nos mesmos moldes de hoje.
- [ ] Toda execução em modo `--executar` acionada pela web ocorre sob o gate de manutenção (D2/D3) — validável por teste que tenta uma escrita concorrente durante o gate e recebe 503.
- [ ] O pacote completo de 11 arquivos chega ao orquestrador exatamente no formato que ele já valida hoje — o wizard de mapeamento (§4.5) não introduz um formato de entrada alternativo dentro do pipeline.
- [ ] Toda execução autoatendida fica visível para o suporte QiON (D7) sem exigir acesso à instância do cliente.
- [ ] A rota é inacessível a qualquer papel que não seja `administrador`, e inacessível caso a *feature flag* (D1) não esteja habilitada para a instância.
- [ ] Upload de um pacote com `anexos/` na casa de gigabytes não derruba o processo nem exaure memória (validável por teste com arquivo grande sintético ou por revisão de código do caminho de streaming).

---

## 7. Compatibilidade e limitações assumidas

Esta especificação assume que o pacote enviado pelo cliente é compatível com o layout de arquivos e as regras de negócio da versão do QiON **atualmente implantada na instância** (§4.3/§4.5 do documento base). Negociação de versão de esquema entre um pacote preparado meses antes e uma instância já atualizada está **fora de escopo da v1** — fica registrada como limitação conhecida, não como lacuna a resolver agora.

---

## 8. Referências

- `docs/especificacao_rotinas_importacao.md` (v2.2) — §4 Fluxo 2 (base inalterada).
- `docs/manual_implantacao.md` — procedimento operacional atual (uso pela equipe QiON permanece documentado, em paralelo ao novo fluxo).
- `app/services/implantacao/orquestrador.py`, `scripts/implantacao.py` — motor reaproveitado sem alteração de contrato público.
- `app/migrations/050_implantacao_lotes.sql` — `implantacao_lotes`, `implantacao_ocorrencias`, `implantacao_mapa`.
- `app/services/documentos_icp.py`, `app/routers/documentos.py` e `app/routers/identity.py` — precedentes de offload de operação bloqueante para thread.
- `app/main.py:79-124` — precedente de laços assíncronos de fundo no `lifespan`.
- `docs/relatorio_validacao_implantacao.md` — precedente real de pacote com `anexos/` de 9,5 GB.
- `CLAUDE.md` — stack não-negociável, regras T6/T7, protocolo de commit/push.
- `docs/protocolo_branch_push_pr_prompts.md` — protocolo de branch/push/Draft PR aplicável a cada fase de implementação.
