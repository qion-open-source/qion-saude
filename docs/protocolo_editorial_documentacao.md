# Protocolo Editorial da Documentação — QiON

> Formaliza, para a documentação (`docs/*.md`), o mesmo tipo de normatização que
> `docs/padroes_canonicos.md` aplica ao código: uma taxonomia de funções documentais, uma regra de
> nomenclatura (prefixo) por função, um critério de arquivamento (isento ou não) por função, e um
> protocolo de execução de renomeação que garante integridade referencial. Aprovado por Augusto em
> 2026-09-03, a partir da proposta levantada contra o estado real do repositório (68 arquivos em
> `docs/`, v1.52.1). Este documento é ele mesmo Protocolo (função §2.4) — isento de arquivamento
> enquanto o processo editorial aqui descrito continuar em uso.

---

## 1. Princípio de nomenclatura

**A denominação "padrão canônico" (e variações — "documento canônico", "especificação técnica
canônica") é reservada a documentos com verificador automático real**: um script
`scripts/check_*_conformance.py` referenciado na tabela-mestre de `docs/padroes_canonicos.md` §1
que aplica as regras daquele documento. É uma regra negativa de vocabulário, não uma exigência de
prefixo — nenhum documento sem verificador pode se autodenominar "canônico" em título ou corpo; a
função real (Especificação, Protocolo, Plano de ação etc.) é que domina.

Exceção terminológica deliberada: **"procedimento canônico"** (função §2.3) é uma categoria
distinta e igualmente legítima — refere-se a um *procedimento* que aciona ou pertence ao aparato de
verificação automática, não a um *padrão* de conteúdo verificado. As duas usam "canônico" com
sentidos diferentes e ambas são corretas; a violação é um documento **sem nenhum vínculo** com o
aparato de verificação se autodenominando canônico.

---

## 2. Taxonomia de funções documentais

Catorze funções. Cada uma define: identificação, prefixo de nomenclatura, e regra de arquivamento.

### 2.1 Documento-mestre

Amarra os domínios canônicos e descreve as camadas de enforcement — o índice normativo do sistema
inteiro. Singular por natureza.

- **Prefixo:** nenhum — nome fixo.
- **Arquivamento:** isento, permanente, por definição.
- **Membro:** `docs/padroes_canonicos.md`.

### 2.2 Padrão canônico de referência

Documento normativo de um domínio técnico específico, com verificador automático real que aplica
suas regras (`scripts/check_*_conformance.py`, referenciado na tabela-mestre de
`padroes_canonicos.md` §1).

- **Prefixo:** nenhum obrigatório — nome descritivo do domínio. Os quatro primeiros membros somam 237
  referências cruzadas; forçar um prefixo exigiria reescrever centenas de pontos de referência por
  ganho puramente cosmético (ver §5, casos grandfathered).
- **Arquivamento:** isento, permanente enquanto o verificador existir e estiver ativo em
  `check_conformance.py`. Se um verificador for descontinuado, o documento correspondente é
  **rebaixado** — perde a denominação "canônico" e passa a Especificação (§2.5).
- **Membros:** `design_system.md`, `js_architecture.md`, `template_architecture.md`,
  `papelaria_documentos.md`, `licenciamento.md`.
- **Grandfathered:** `especificacao_crud_lista_gerenciavel.md` pertence *funcionalmente* aqui
  (verificadores `CR*`/`L*`/`BR*`) mas mantém o prefixo `especificacao_` e o título "Especificação
  Técnica Canônica" — exceção documentada em nota interna do próprio arquivo (ver §6, decisão 1).

### 2.3 Procedimento canônico permanente

Procedimento reutilizável, invocado sob demanda, que aciona ou pertence ao aparato de verificação
automática. Nunca associado a uma execução única.

- **Identificação:** autodeclaração explícita no próprio texto de que não segue o ciclo
  gerado → executado → arquivado. Sem essa autodeclaração, todo `prompt_*.md` é, por padrão,
  execução única (§2.10) — a autodeclaração é o que distingue esta função da 2.10.
- **Prefixo:** `prompt_` (mantido — ver §6, decisão 3, para a razão de não migrar para
  `procedimento_`). A permanência é sinalizada por uma nota "Natureza deste arquivo" no topo do
  documento, não pelo nome do arquivo.
- **Arquivamento:** isento, permanente enquanto o procedimento continuar em uso ativo.
- **Membros:** `prompt_governanca_versao.md`, `prompt_validacao_conformidade_por_rota.md`.

### 2.4 Protocolo

Procedimento ou template administrativo reutilizável e recorrente, sem vínculo com os verificadores
de código — governa uma atividade documental/administrativa, não a conformidade do software.

- **Identificação:** define campos/etapas de um processo recorrente que não invoca
  `check_*_conformance.py`.
- **Prefixo:** `protocolo_`.
- **Arquivamento:** isento, permanente enquanto o processo administrativo que descreve continuar
  ativo.
- **Membros:** `protocolo_gestao_defeitos_qion.md`, `protocolo_revisao_memoria_claude_code.md`,
  `protocolo_branch_push_pr_prompts.md`, `protocolo_governanca_github.md`,
  `protocolo_editorial_documentacao.md` (este documento).

### 2.5 Especificação

Define o comportamento funcional de um módulo/domínio de negócio — "o que o sistema deve fazer".
Pode ter verificação indireta (via regras de outro domínio), mas não tem verificador próprio
dedicado.

- **Prefixo:** `especificacao_`.
- **Arquivamento:** não isento — arquivada quando suplantada por um padrão canônico ou por outra
  especificação que a torna obsoleta. Critério objetivo: existe um documento mais novo que cobre o
  mesmo escopo e tem status normativo igual ou superior.
- **Membros:** os `especificacao_*.md` de `docs/` (ver `padroes_canonicos.md` para o índice vivo).

### 2.6 Plano de ação

Organiza um objetivo maior (implantação, migração) em fases/tarefas sequenciais com responsáveis
explícitos.

- **Prefixo:** `plano_`.
- **Arquivamento:** não isento, mas por decisão humana, não automática — arquivado quando todas as
  fases estiverem concluídas **e** Augusto confirmar que não há mais valor de referência viva.
- **Membro:** `plano_acao_unificado_implantacao.md`.

### 2.7 Modelo comercial/contratual

Templates jurídicos/comerciais reutilizados por cliente novo.

- **Prefixos (subtipos):** `contrato_` / `proposta_`.
- **Arquivamento:** isento na prática enquanto o modelo estiver em uso — arquivado só se
  descontinuado/substituído por nova minuta.
- **Membros:** `contrato_prestacao_servicos.md`, `proposta_comercial.md`.

### 2.8 Relatório

Documenta o resultado de uma atividade já executada (auditoria, validação, migração, revisão).

- **Prefixo:** `relatorio_`.
- **Arquivamento:** não isento — arquivado quando (a) suplantado por um relatório mais recente do
  mesmo escopo, ou (b) o sistema/versão que documenta deixou de existir. Exceção: relatórios que
  são reescritos a cada execução do processo que reportam (ex. `relatorio_revisao_memoria_claude_code.md`)
  permanecem como documento vivo, sobrescrito, não arquivado a cada rodada.

### 2.9 Parecer técnico

Avalia a viabilidade de ou responde a uma pergunta técnica específica, concluindo com uma
recomendação ou decisão — distinto de Relatório por ser um julgamento, não um registro de resultado.

- **Prefixo:** `parecer_tecnico_`.
- **Arquivamento:** não isento — arquivado quando a decisão nele contida estiver implementada **e**
  não houver mais valor de rastreabilidade.

### 2.10 Prompt de execução única

Instrução para uma execução específica do Claude Code — nasce, é executado, e (confirmada a
implementação) é arquivado na próxima passagem de governança de versão.

- **Prefixo:** `prompt_` — o default de tudo que não se encaixa em nenhuma função acima.
- **Arquivamento:** não isento — é a regra, não a exceção. Candidato a `git mv docs/archive/` assim
  que a implementação for confirmada, no Passo 1.3 de `docs/prompt_governanca_versao.md`.

### 2.11 Runbook reexecutável

Procedimento técnico operacional de infraestrutura/dados, com passos/comandos explícitos, repetido
sob demanda — geralmente sem relação com a execução de uma única feature.

- **Prefixo:** `runbook_`.
- **Arquivamento:** isento, permanente enquanto o ambiente/infra que descreve permanecer em uso.
  Arquivado só quando o ambiente for desativado.

### 2.12 Manual/guia de referência

Material descritivo abrangente — cataloga opções/variáveis ou orienta um processo com decisões
humanas, sem ser uma sequência linear de comandos (o que o distingue de Runbook).

- **Prefixo:** `manual_`.
- **Arquivamento:** não isento — arquivado só quando o processo que descreve deixa de existir.

### 2.13 Documento de apoio/insumo de auditoria

Material de trabalho que alimenta diretamente uma seção normativa (padrão canônico, procedimento)
mas não é, ele mesmo, vinculante — é o registro de como se chegou à regra, não a regra.

- **Prefixo:** `analise_`.
- **Arquivamento:** não isento, critério mais permissivo que Prompt — arquivado quando a normativa
  que originou estiver formalizada **e** não houver mais valor de rastreabilidade.

### 2.14 Ativo de suporte: verificador de frescor documental

Script `scripts/check_*_freshness.py` fortemente acoplado a um artefato de código/documentação
específico — mantém esse artefato honesto ao longo do tempo (frescor, não conformidade estrutural).
Não é um `docs/*.md`.

- **Prefixo:** `check_<algo>_freshness.py`.
- **Arquivamento:** não se aplica.
- **Membros e alvos:**

  | Script | Alvo que protege |
  |---|---|
  | `check_auditoria_estatica_freshness.py` | `docs/archive/relatorio_auditoria_estatica_360*.md` (trimestral) |
  | `check_changelog_tags_freshness.py` | `CHANGELOG.md` × tags `git tag --list` |
  | `check_claude_memory_freshness.py` | Memória do Claude Code (`CLAUDE_MEMORY_DIR`, doc-mãe: `docs/protocolo_revisao_memoria_claude_code.md`) |
  | `check_cloudflare_ips_freshness.py` | `deploy/nginx-http.conf` + `deploy/cloud-init-cliente.yaml.tmpl` × `cloudflare.com/ips-v4/v6` |
  | `check_cofre_env_freshness.py` | `.env.dev.enc` × `.env` local (doc-mãe: `docs/runbook_gestao_segredos.md`) |
  | `check_readme_freshness.py` | `README.md` × sinais reais do repositório |
  | `check_whatsapp_api_freshness.py` | `app/whatsapp/api_client.py` (`_GRAPH_API_VERSION_VERIFICADA_EM`) |
  | `check_claude_memory_pendencias.py` | Alegações de status na memória do Claude Code (mesmo `CLAUDE_MEMORY_DIR` e doc-mãe de `check_claude_memory_freshness.py`) |

A categoria "ativo de suporte" também cobre scripts consultivos que verificam **veracidade de
alegação** (não frescor por idade) quando fortemente acoplados ao mesmo artefato e à mesma doc-mãe
de um ativo de frescor já existente — por isso o prefixo de `check_claude_memory_pendencias.py`
diverge deliberadamente de `check_<algo>_freshness.py`.

---

## 3. Casos grandfathered

Cinco arquivos concentram o maior raio de impacto do repositório e não são renomeados,
independentemente de sua função real — o nome atual já é descritivo e o custo de renomear (soma das
referências cruzadas) supera o ganho cosmético:

| Arquivo | Refs | Função real |
|---|---|---|
| `design_system.md` | 79 | Padrão canônico de referência |
| `especificacao_crud_lista_gerenciavel.md` | 67 | Padrão canônico de referência (grandfathered sob prefixo `especificacao_`) |
| `padroes_canonicos.md` | 58 | Documento-mestre |
| `template_architecture.md` | 49 | Padrão canônico de referência |
| `js_architecture.md` | 42 | Padrão canônico de referência |

---

## 4. Protocolo de execução segura de renomeação (integridade referencial)

Para qualquer renomeação futura de arquivo em `docs/`, nesta ordem, sem pular etapas:

1. **Baseline:** `rg -c -F '<nome_atual>.md' docs scripts app tests CLAUDE.md README.md CHANGELOG.md pyproject.toml deploy start.py -g '!docs/archive/**'` — registrar a contagem antes de qualquer mudança.
2. **Mover com histórico:** `git mv docs/<antigo>.md docs/<novo>.md` — nunca `del` + criar novo
   (perde histórico de `git blame`/`git log`).
3. **Localizar cada referência:** repetir o `rg` do passo 1 em modo `-l` — cada arquivo listado
   precisa de edição.
4. **Atualizar cada ocorrência** trocando o nome antigo pelo novo — nunca com `sed -i` cego sobre
   todo o repositório de uma vez; revisar cada arquivo individualmente (uma citação em contexto
   histórico, ex. "essa lacuna existia antes de renomearmos X", deve permanecer como está).
5. **Se o arquivo renomeado for um dos domínios de `padroes_canonicos.md` §1:** atualizar também a
   tabela-mestre.
6. **Confirmar zero rastro:** repetir o `rg` do passo 1 — critério de aceite é zero ocorrências do
   nome antigo fora de `docs/archive/` (histórico congelado, nunca reescrito).
7. **Rodar `python scripts/check_conformance.py` e a suíte de testes relevante** — garantir que
   nenhum verificador ou teste dependa do caminho antigo por engano.
8. **Um commit por renomeação, nunca em lote.** Mensagem convencional:
   `docs(nomenclatura): renomear <antigo> para <novo>, atualizar N referências` — mantém cada diff
   revisável isoladamente. Renomeações de alto raio de impacto (>20 refs) devem ser commits
   dedicados e isolados, nunca agrupadas com as de baixo risco.

---

## 5. Critério de arquivamento por função (resumo)

| Função | Isenta de arquivamento? |
|---|---|
| Documento-mestre (§2.1) | Sim, permanente |
| Padrão canônico de referência (§2.2) | Sim, enquanto o verificador estiver ativo |
| Procedimento canônico permanente (§2.3) | Sim, enquanto em uso ativo |
| Protocolo (§2.4) | Sim, enquanto o processo descrito estiver ativo |
| Especificação (§2.5) | Não — suplantada por documento mais novo de escopo igual/superior |
| Plano de ação (§2.6) | Não, mas por decisão humana (fases concluídas + confirmação) |
| Modelo comercial/contratual (§2.7) | Sim na prática, enquanto em uso |
| Relatório (§2.8) | Não, exceto relatório vivo sobrescrito a cada rodada |
| Parecer técnico (§2.9) | Não — decisão implementada + sem valor de rastreabilidade |
| Prompt de execução única (§2.10) | Não — é a regra, arquivado após implementação confirmada |
| Runbook reexecutável (§2.11) | Sim, enquanto o ambiente/infra descrito estiver em uso |
| Manual/guia de referência (§2.12) | Não — processo descrito deixa de existir |
| Documento de apoio/insumo de auditoria (§2.13) | Não, critério permissivo |
| Verificador de frescor documental (§2.14) | Não se aplica (código) |

---

## 6. Decisões de casos-limite (Augusto, 2026-09-03)

1. **`especificacao_crud_lista_gerenciavel.md`** — mantido grandfathered. Prefixo
   `especificacao_` preservado apesar de a função real ser Padrão canônico de referência (§2.2);
   nota interna adicionada ao arquivo esclarecendo a exceção, sem renomear (67 referências).
2. **`especificacao_papelaria_documentos.md`** — arquivado imediatamente (não aguardou o próximo
   Passo 1.3 de governança de versão), por estar confirmadamente suplantado por
   `papelaria_documentos.md`.
3. **Prefixo `procedimento_` vs. manter `prompt_` para as duas exceções permanentes** —
   resolvido **sem renomear**: `prompt_governanca_versao.md` e
   `prompt_validacao_conformidade_por_rota.md` mantêm o nome de arquivo; cada um recebeu (ou já
   tinha) uma nota "Natureza deste arquivo" no topo declarando que não segue o ciclo
   gerado → executado → arquivado. Evita o custo de 32 referências cruzadas para
   `prompt_governanca_versao.md` sem perder a distinção funcional (§2.3).
4. **`check_claude_memory_pendencias.py` (Augusto, 2026-09-22)** — tratado como ativo de suporte
   (§2.14) sem `docs/*.md` dedicado, mesma doc-mãe (`docs/protocolo_revisao_memoria_claude_code.md`)
   do script de frescor irmão `check_claude_memory_freshness.py`, apesar de medir veracidade de
   alegação em vez de frescor por idade.

---

## 7. Renomeações executadas nesta rodada (2026-09-03)

| # | Nome atual | Nome novo | Função real | Refs atualizadas |
|---|---|---|---|---|
| 1 | `landing_page_stack.md` | `especificacao_landing_page_stack.md` | Especificação | 25 |
| 2 | `deploy_producao_beta.md` | `runbook_deploy_producao_beta.md` | Runbook | 35 |
| 3 | `deploy_multicliente.md` | `runbook_deploy_multicliente.md` | Runbook | 27 |
| 4 | `especificacao_identidade_visual_qion.md` | `prompt_identidade_visual_qion.md` | Prompt de execução única | 5 |
| 5 | `prompt_reset_ambiente_teste_app_qion_site.md` | `runbook_reset_ambiente_teste_app_qion_site.md` | Runbook | 4 |
| 6 | `metodologia_revisao_memoria_claude_code.md` | `protocolo_revisao_memoria_claude_code.md` | Protocolo | 4 |
| 7 | `configuracao.md` | `manual_configuracao.md` | Manual/guia de referência | 3 |
| 8 | `especificacao_icone_qion.md` | `prompt_implantacao_icone_qion.md` | Prompt de execução única | 2 |
| 9 | `gestao_segredos.md` | `runbook_gestao_segredos.md` | Runbook | 0 |

Cada renomeação seguiu o protocolo do §4 e gerou um commit isolado. Ver `git log` para o histórico
individual.

## 8. Lacunas conhecidas (para ciclos futuros)

1. **Verificadores de frescor documental sem doc-mãe própria** — nenhum arquivo em `docs/` cataloga
   os ativos de suporte desta seção (os de frescor e o de veracidade de alegação,
   `check_claude_memory_pendencias.py`) de forma centralizada fora deste protocolo (§2.14).
   Considerar `docs/protocolo_frescor_documental.md` se a tabela continuar crescendo.
2. **Ambiguidade estrutural entre "Manual" e "Runbook"** — as definições (§2.11/§2.12) são
   funcionalmente distintas, mas o critério é subjetivo em casos-limite (`manual_implantacao.md` tem
   passos quase tão lineares quanto um runbook). Sem resolução automática — julgamento humano caso a
   caso.

## 9. Documentos públicos e dados de cliente

Regra vinculante desde 03/11/2026 (item 19.89 do backlog), resumida no `CLAUDE.md`, seção "Documentos públicos não
citam cliente". Existe porque nome de cliente entrou duas vezes em doc público em 9 dias (itens 19.59 e 19.88,
alertas `qion-operacao#9` e `qion-operacao#10`) e só a barreira diária pegou.

1. **Vale para toda função desta taxonomia.** Todo documento que entra no snapshot de publicação (tudo fora de
   `publicacao/exclusoes.txt`) não cita cliente real: nome de clínica ou de pessoa, slug, domínio, conta de
   provedor, bucket ou IP. Use `<cliente>`, `<conta>`, `<slug>` e `<dominio>`, inclusive no nome do arquivo.
2. **Onde fica o detalhe real.** Em `docs/clientes/<cliente>/` (checklist, operação do sistema, roteiro de
   importação; modelo em `docs/clientes/_template/`). O doc público aponta para `docs/clientes/<cliente>/<arquivo>.md`
   com o marcador, sem o nome.
3. **Prompts e arquivo morto.** `docs/prompt_*.md` e `docs/archive/` ficam fora do snapshot. O prompt listado em
   `publicacao/prompts_publicos.txt` volta ao snapshot e segue o item 1: confira que ele está limpo antes de
   incluí-lo na lista. Arquivo publicado fora de `docs/` e do `CHANGELOG.md` não cita documento que fica fora
   do snapshot (todo documento de `docs/` listado em `publicacao/exclusoes.txt`): no lugar do caminho, o porquê
   e o item do painel; o exportador reprova (itens 19.137 e 19.158, 14/12/2026). A própria lista e o ponteiro
   `docs/clientes/<cliente>/` com marcador não contam como citação.
   Em `docs/` e no `CHANGELOG.md` a citação é registro histórico e sai só como aviso.
4. **Exclusão nova.** Tirar do snapshot outro arquivo ou pasta (linha nova em `publicacao/exclusoes.txt`) é decisão
   de Augusto; o caminho padrão para detalhe de cliente é o item 2.
5. **Conferência.** `scripts/exportar_publicacao.py --verificar`, com a lista privada de padrões do `qion-operacao`,
   como descrito no `CLAUDE.md`. Nunca copie um padrão da lista para um arquivo deste repositório.

## 10. Citações de código e contagens

Regra desde 01/12/2026 (itens 8.11 e 8.12 do backlog). Número de linha e contagem escritos no texto ficam
errados a cada mudança no código, e nada avisa: o levantamento de 01/12/2026 achou citações que apontavam
para a linha errada, para linha além do fim do arquivo e para arquivo que não existe mais.

1. **Documento de uso contínuo** (documento-mestre, padrão canônico, procedimento, protocolo, runbook,
   manual, `README.md` e `CLAUDE.md`): cite o código pelo arquivo e pelo nome da função, classe ou
   constante (ex.: `caminho_banco` em `app/sync/paths_frozen.py`), sem número de linha. Outro documento
   é citado pelo título da seção.
2. **Documento que registra uma análise numa data** (especificação, plano, relatório, parecer e análise):
   o número de linha vale para o código da data do documento e não é atualizado depois. Quem precisar do
   trecho hoje procura pelo nome da função.
3. **Contagem que muda com o código** (ocorrências de uma regra, laços, arquivos): não escreva o número
   num documento de uso contínuo; diga como contar (o verificador ou o comando que dá o número de hoje).
4. **Fora desta regra:** `docs/prompt_*.md` e `docs/archive/`, que registram uma execução.
