# Padrões Canônicos do QiON — modelo de conformidade automática

Este documento amarra os padrões canônicos do QiON (os onze domínios da §1) e descreve **como**
eles passam a ser **rigorosa e automaticamente observados pelo Claude Code** em qualquer prompt.

## 1. As onze fontes de verdade (padrões)

| Domínio | Padrão (documento) | Verificador | Prompt de auditoria |
|---|---|---|---|
| UI/CSS | `docs/design_system.md` | `scripts/check_ui_conformance.py` | `docs/prompt_auditoria_conformidade_ui.md` |
| JavaScript | `docs/js_architecture.md` | `scripts/check_js_conformance.py` | `docs/prompt_auditoria_conformidade_js.md` |
| HTML/Jinja2 | `docs/template_architecture.md` | `scripts/check_html_conformance.py` | `docs/prompt_auditoria_conformidade_html.md` |
| CRUD/Lista gerenciável | `docs/especificacao_crud_lista_gerenciavel.md` | `scripts/check_html_conformance.py` (regras CR*) | — |
| Backend/Repositórios | `docs/especificacao_crud_lista_gerenciavel.md` §5.1, §6.4 | `scripts/check_backend_conformance.py` (regras BR*) | — |
| Python (lint + A3/A4/CR14) | `pyproject.toml` `[tool.ruff]` + `docs/padroes_canonicos.md § 12` | `scripts/check_python_conformance.py` (`ruff check .` + `ruff format --check .` + checks custom A3/A4/CR14) | — |
| PDF/Papelaria | `docs/papelaria_documentos.md` (+ `docs/design_system.md` § Folha de Impressão) | `scripts/check_pdf_conformance.py` (regras PDF1/PDF2) | — |
| Deploy/Certificados | `docs/runbook_deploy_multicliente.md` (Origin CA por cliente) | `scripts/check_deploy_conformance.py` (regras DP1 e DP2) | — |
| Licenciamento | `docs/licenciamento.md` (+ `REUSE.toml`) | `scripts/check_licenca_conformance.py` (regras LC1–LC5) | — |
| Testes | `CLAUDE.md` § Padrões Canônicos de Testes (T1–T7) | `scripts/check_tests_conformance.py` (regras T1–T5; T6 e T7 são de processo) | — |
| Casos de teste manual | `docs/especificacao_testes_manuais_qion.md` §3.1 (`tests/manual/`) | `scripts/check_casos_conformance.py` (regras CT1–CT4) | — |

> Os onze documentos e verificadores da tabela acima já existem no repositório — juntos, são a
> forma **executável** do padrão.

> **Regra adicional vinculante de backend/router — sem verificador automático:** rotas restritas por
> posse (dono do registro) nunca podem colapsar "não existe" (404) e "existe mas não é o dono" (403)
> em um único caso, salvo as exceções escritas do §4.7 — ver `docs/especificacao_crud_lista_gerenciavel.md`
> §4.7. Diferente das regras `BR*`/`CR*`, **não** é verificada por `check_backend_conformance.py`: o padrão é
> semântico (exige entender qual checagem cada handler faz), não detectável por regex — fica como regra
> vinculante de checklist/code review.

**Fronteiras de escopo (sem sobreposição):** estilo inline estático é do domínio UI/CSS; conteúdo de
`<script>` é do domínio JS; estrutura/herança/macros/acessibilidade estrutural é do domínio HTML.

## 2. As três camadas de enforcement

A conformidade é garantida por camadas redundantes — da mais "humana" à mais "dura":

1. **Constituição declarativa — `CLAUDE.md`.** Carregado automaticamente pelo Claude Code em toda
   sessão. Contém a *política vinculante* (seção "Política de Conformidade Canônica") que obriga ler os
   padrões e **terminar toda tarefa com o verificador verde**.
2. **Gate automático em tempo de execução — hooks do Claude Code** (`.claude/settings.json`). Rodam o
   verificador **sozinhos**, sem depender de o agente lembrar:
   - `PostToolUse` (em `Edit|Write|MultiEdit`): após cada edição de `.css/.js/.html` **e de
     qualquer `.py`**, roda o verificador do domínio afetado (`ui`/`js`/`html`/**`backend`**/**`python`**/
     `pdf`); `.py` em `app/repositories/` roda `backend` e `python` cumulativamente, e os 3 arquivos de
     papelaria (`pdf.css`, `documentos/pdf.html`, `pops/pdf.html`) somam `pdf` ao domínio da extensão da
     mesma forma; se houver violação, sai com **código 2** e devolve a mensagem ao modelo, que **deve
     corrigir antes de prosseguir**. Nesse hook o ruff ignora F401 (import sem uso) e F821 (nome
     indefinido), que aparecem no meio de uma edição em vários arquivos e somem na seguinte; o `Stop` e o
     `pre-commit` conferem as duas. Ao mover função ou query de um arquivo para outro, apague da origem
     antes de colar no destino: com as duas cópias ao mesmo tempo, o hook acusa duplicação (BR10, BR11,
     A3 ou A4) e sai com código 2.
   - `Stop`: antes de o agente encerrar o turno, roda a **suíte completa**; com violação, **bloqueia o
     encerramento** (código 2) no 1º disparo. Na reentrada (`stop_hook_active` = `true` na stdin), se a
     violação persistir, **libera o turno** (código 0) com aviso ao usuário (`systemMessage`) e deixa o
     gate ao `pre-commit` da camada 3 — evita laço até o teto de bloqueios do Claude Code. Também
     **avisa, sem bloquear**, `docs/prompt_*.md` (ou `docs/archive/prompt_*.md`) não rastreado e
     renomeação com modificação fora do índice sob `docs/` (`CLAUDE.md`, regra do prompt commitado).
3. **Gate independente do agente — `git pre-commit` + CI.** Duas partes:
   - `.githooks/pre-commit` roda o amarrador e **impede o commit** se algo estiver fora do padrão —
     vale para qualquer autor, humano ou agente, **mas só nos clones em que `core.hooksPath` foi
     ativado** (§3 b).
   - `.github/workflows/conformidade.yml` (job `conformidade`) roda o amarrador em todo PR para `main`
     ou `release/**` e em todo push nelas, sem segredo e sem ativação local — é o gate que vale para
     contribuidores externos. Não roda `pytest` (fora do escopo da CI por ora).

O ponto único que todas as camadas chamam é o **amarrador** `scripts/check_conformance.py`
(executa todos os verificadores registrados em `CHECKERS`; saída 0 = conforme, 1 = não conforme).

## 3. Ativação (uma vez)

**a) Hooks do Claude Code** — crie `.claude/settings.json` (caminho protegido; criar manualmente) com:

```json
{
  "hooks": {
    "SessionStart": [
      {
        "matcher": "startup|resume|clear|compact",
        "hooks": [
          { "type": "command", "command": "QION_SEM_VENV_SAIDA=1 bash \"${CLAUDE_PROJECT_DIR}/scripts/python_venv.sh\" \"${CLAUDE_PROJECT_DIR}/scripts/claude_session_start_indice_hook.py\"" }
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "Edit|Write|MultiEdit",
        "hooks": [
          { "type": "command", "command": "bash \"${CLAUDE_PROJECT_DIR}/scripts/python_venv.sh\" \"${CLAUDE_PROJECT_DIR}/scripts/claude_conformance_hook.py\"" }
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          { "type": "command", "command": "QION_SEM_VENV_SAIDA=1 bash \"${CLAUDE_PROJECT_DIR}/scripts/python_venv.sh\" \"${CLAUDE_PROJECT_DIR}/scripts/claude_conformance_hook.py\" --stop" }
        ]
      }
    ]
  }
}
```

O hook `SessionStart` injeta, no início de cada sessão, um índice curto (≤~80 linhas) das regras de
conformidade BR/CR/H/J/L/PDF/A com seus respectivos verificadores `check_*_conformance.py`, gerado por
`scripts/gerar_indice_regras.py`; modo de falha aberto — nunca bloqueia o início da sessão.

Os 3 hooks rodam pelo Python do venv via `scripts/python_venv.sh` (forma de shell: Git Bash no Windows). Sem venv, o `PostToolUse` bloqueia (saída 2); `SessionStart` e `Stop` saem 1 (`QION_SEM_VENV_SAIDA=1`), erro visível que não bloqueia.

**b) Gate de commit:**

```bash
git config core.hooksPath .githooks
chmod +x .githooks/pre-commit            # em Windows, o Git já executa via bash
```

**c) Verificação manual a qualquer momento:**

```bash
.venv/Scripts/python.exe scripts/check_conformance.py            # tudo
.venv/Scripts/python.exe scripts/check_conformance.py --only ui  # só um domínio
```

**d) CI de conformidade** — nada a ativar localmente: `.github/workflows/conformidade.yml` é versionado
e o GitHub o executa em PR e push em `main` e nas linhas de manutenção `release/**`.

## 4. Como qualquer prompt fica "amarrado" ao padrão

Todo prompt de execução (auditoria ou nova feature) deve abrir com o mesmo **preâmbulo vinculante**:

> Antes de qualquer alteração, leia `docs/padroes_canonicos.md` e os padrões referenciados
> (`design_system.md`, `js_architecture.md`, `template_architecture.md`). Estes padrões são
> **vinculantes**. Ao final de **cada lote**, rode `.venv/Scripts/python.exe scripts/check_conformance.py` e só conclua
> com saída **0**. Preserve comportamento, rotas, `hx-*`, IDs/`name`s e a PWA. Rode os testes afetados em cada
> lote e, antes do push, `.venv/Scripts/python.exe -m pytest -n auto` — deve ficar verde (regra T6 do `CLAUDE.md`).

Como os hooks `PostToolUse`/`Stop` rodam o verificador automaticamente, o cumprimento **não depende**
de o prompt lembrar — mas o preâmbulo deixa a regra explícita e orienta a autocorreção.

## 5. Princípio de governança

- **O documento define a intenção; o verificador define a verdade.** Toda regra nova só é "canônica"
  quando vira **checagem executável** em `scripts/check_*_conformance.py` (senão é só recomendação).
- Exceções legítimas (ex.: `style` dinâmico com `{{ }}`, páginas auth standalone) ficam **codificadas**
  no verificador, não na memória do agente.
- Mudança de padrão = mudar o `.md` **e** o verificador, no mesmo commit.
- Regras explicitamente marcadas como "vinculante, sem verificador automático" (§6, §7, §9 e §10
  abaixo) são uma categoria deliberada de exceção a este princípio — permanecem vinculantes por
  julgamento humano/agente (checklist, code review) precisamente porque sua natureza semântica não
  é capturável por regex. "Recomendação" (não vinculante) fica reservado a sugestões de estilo sem
  essa marcação explícita.

## 6. Padrão async×sync de handlers de rota (D2b — Performance, Fase 2; regra BR17)

Decisão da Fase 2 do `docs/archive/plano_auditoria_performance.md`, vinculante para todos os handlers de
rota de `app/`, inclusive os antigos (item 24.95 do Backlog QiON) — motivo: com `uvicorn --workers 1`,
qualquer chamada síncrona bloqueante dentro de um handler `async def` congela a aplicação inteira para
todos os usuários (WeasyPrint, ICP/PKCS#11, bcrypt já corrigidos — ver `app/routers/documentos.py`,
`app/services/documentos_icp.py`, `app/routers/identity.py`).

- Handler que só faz acesso a banco (SQLite via `conn`) nasce **`def`** — o Starlette já despacha
  handlers síncronos para o threadpool automaticamente, sem custo adicional de código.
- **`async def`** fica reservado a handlers que precisam de `await` real. Nesses, qualquer operação
  CPU-bound ou I/O síncrono (geração de PDF, assinatura ICP, bcrypt, chamadas de rede
  síncronas) é **obrigatoriamente** despachada fora do event loop:
  - No **router**, via `fastapi.concurrency.run_in_threadpool(func, *args, **kwargs)`.
  - Dentro de um **serviço já `async def`**, quando o bloqueio está mais profundo na chamada (o
    router já só dá `await` no serviço inteiro), via `anyio.to_thread.run_sync(func, *args)` —
    ver `app/services/documentos_icp.py:assinar_icp` como exemplo.
- **Verificador (regra BR17 de `scripts/check_backend_conformance.py`):** handler com decorador de rota
  em `app/` declarado `async def` sem `await`, `async for` nem `async with` reprova; guarda
  `tests/test_rotas_sem_await.py`. Escape: `# noqa: BR17 — <motivo>` na linha do `def`.
- O que acontece **dentro** de um `async def` com `await` real continua regra de **julgamento** —
  nenhum verificador sabe o que bloqueia: ao revisar um `async def`, perguntar explicitamente "o que
  aqui bloqueia o event loop?" em vez de confiar em lint.
- **Risco aceito — espera curta pelo banco no laço** (item 24.109 do Backlog QiON, decisão de 14/12/2026): as
  funções `async` que já usam o banco direto no laço (rotas com `await`, o middleware
  `gate_manutencao_implantacao` de `app/main.py` e os laços do WhatsApp) ficam como estão. Com WAL, leitura não
  espera; gravação espera outra terminar por até o `busy_timeout` de `app/database.py` (5 s). Isso só acontece
  quando uma gravação longa começa no meio de um ciclo (o `--executar` da importação, que em seguida segura os
  laços em `gate.aguardar_gate_livre`, ou o `ANALYZE` de domingo): uma espera, uma vez, nas gravações dos laços e
  na primeira gravação de cada mensagem no despachante (`_processar` em `app/whatsapp/dispatcher.py`); as novas
  tentativas dele esperam só `_ESPERA_BANCO_MS`. Reabrir a decisão se uma gravação longa nova rodar fora desse
  gate ou se o `busy_timeout` aumentar. Handler novo segue as regras acima.

## 7. Verificação prévia de template WhatsApp antes de ações de envio (regra vinculante, sem verificador automático)

Toda ação que dispara envio de mensagem WhatsApp — clique direto do usuário (botão) ou disparo
automático em CRUD de background — deve verificar a existência de um template `APPROVED` vinculado à
finalidade correspondente em `wapp_templates` **antes** de expor a ação ou de reportar sucesso ao
usuário. Usar sempre `app/repositories/mensageria.py:buscar_template_por_finalidade(finalidade, conn)`
— nunca duplicar a query.

- **Gatilhos manuais (clique do usuário):** o elemento de UI (botão) só aparece quando o template
  existe; se ausente, ocultar o elemento e exibir aviso `.alert` discreto e dispensável no lugar (ver
  `identity_usuarios.py` convite/nova senha, `atendimento/{id}` reenvio de confirmação/lembrete,
  `documentos/{id}` envio via WhatsApp — `docs/archive/prompt_verificacao_previa_template_whatsapp.md`). É
  proibido reportar sucesso ao usuário sem o enfileiramento de fato ter ocorrido — toda função de
  serviço que enfileira mensagem deve levantar exceção (não apenas retornar `False`/logar) quando
  chamada a partir de uma ação direta do usuário.
- **Disparo automático em CRUD de background** (ex.: criação/edição de agendamento): a ausência de
  template nunca interrompe a operação de negócio nem lança exceção ao usuário final — a operação
  principal é concluída normalmente, omitindo apenas o enfileiramento da notificação, com
  `logging.getLogger(__name__).warning(...)` registrado para auditabilidade (nunca `print`).
- **Envio por mais de um canal** (cobrança por link de pagamento: WhatsApp e e-mail, item 22.6): a ação
  continua válida enquanto **algum** canal estiver disponível. O botão só aparece quando há ao menos um
  canal e, no caso da cobrança, um emissor (credencial de pagamento ativa); sem isso, some e dá lugar a
  um aviso `.alert` com o motivo. Cada canal que não será usado aparece na tela com o motivo (sem modelo
  aprovado, sem telefone, sem e-mail, canal não configurado) antes do clique. A verificação é refeita no
  servidor antes de qualquer chamada externa: sem nenhum canal, nada é criado. O resultado de cada canal
  fica gravado (`cobranca_envios`) e é o que a tela mostra depois: nunca "enviado" para o WhatsApp sem a
  mensagem ter entrado na fila, nem para o e-mail sem a resposta do provedor. Referência:
  `app/services/pagamentos_cobranca.py` (`resumo_para_a_tela` e `emitir_cobranca`).
- Esta regra é semântica (exige distinguir "ação direta do usuário" de "efeito colateral de
  background"), não detectável por regex — fica como regra vinculante de checklist/code review, no
  mesmo espírito da regra de 404×403 da Seção 1.

## 8. Logging estruturado para observabilidade operacional (D2f)

`_log.info(...)` só chega ao `journalctl` em produção porque `app/main.py` chama
`logging.basicConfig(level=logging.INFO, ...)` no import do módulo — sem isso, o root logger fica
sem handler e nível `WARNING`, e todo `.info(...)` do app é descartado silenciosamente (`uvicorn`
só configura seus próprios loggers `uvicorn.*`, nunca o root). Achado real durante a validação
operacional de performance (`docs/runbook_validacao_operacional_performance.md`, item 2).
Operações que precisam ser auditáveis/mensuráveis em produção registram `duration_ms=<inteiro>`
na própria linha de log de sucesso — ver `app/routers/documentos.py` (`imprimir`, `assinar_icp`) —
grep-ável via `journalctl -u qion | grep "duration_ms="`.

## 9. Separação de fontes de identidade em funções de resolução compartilhadas

Funções que resolvem/montam dados "de alguém" para uso em múltiplos contextos (cabeçalho de
documento, dados de assinatura, variáveis de mensagem, etc.) frequentemente atendem, sob um único
parâmetro de identidade (ex.: `usuario_id`), dois conceitos semanticamente distintos: (a) a fonte
institucional/entidade — a quem o artefato pertence (ex.: a clínica, representada pelo
`administrador` ativo) — e (b) a fonte pessoal/individual — quem executou a ação, é o dono do
registro, ou assina (ex.: o profissional ou o dono do documento). Tratar os dois como a mesma
identidade "porque normalmente coincidem" é um padrão de defeito real: um único parâmetro
`usuario_id` compartilhado nasce correto enquanto caller e dono/entidade coincidem, e produz dado
errado silenciosamente no primeiro cenário em que um ator diferente aciona a função (ex.:
`administrador`/`colaborador` que não é dono imprimindo o documento de outro usuário). Achado real:
`app/services/documentos.py:_resolver_cabecalho`, antes da correção de 2026-08-18, usava um único
`usuario_id` tanto para o cabeçalho institucional quanto para o bloco de assinatura pessoal.

- Ao escrever ou revisar uma função de resolução (`resolver_*`, `_montar_*`, `_variaveis_*`) que
  aceita um único identificador de "usuário", perguntar explicitamente: "esta função está
  respondendo por uma única identidade, ou por duas concebivelmente diferentes (quem é o
  dono/entidade vs. quem está agindo)?" Se a resposta for "duas", a função deve aceitar parâmetros
  distintos para cada fonte — ver `_resolver_cabecalho(usuario_id, fonte, conn, *,
  usuario_id_profissional=None)` como padrão de referência: parâmetro extra opcional,
  retrocompatível, `None` preserva o comportamento anterior.
- Esta é uma regra de julgamento semântico, não detectável por regex — não existe verificador
  automático para ela (mesmo espírito do §6 e do §7 acima). Aplica-se tanto a diagnósticos de
  prompt (Regra 1 do modelo de geração de prompts) quanto a revisões de código durante execução.

## 10. Artefato gerado sob demanda e cacheado — mapear todos os pontos de entrada de geração

Quando um artefato (ex.: PDF) é gerado sob demanda na primeira solicitação e cacheado ("gerar uma
vez, reusar depois" — ver `documentos_arquivos`, `buscar_vigente_impressao`/`buscar_vigente_icp`
em `app/repositories/documentos.py` e `app/services/documentos_pdf.py`), o conteúdo definitivo do
cache depende de **quem foi o primeiro chamador a gerar**, não necessariamente de quem "deveria"
ser a fonte de verdade lógica do conteúdo. Antes de classificar uma discrepância entre "quem chama"
e "quem deveria ser a fonte de verdade" como *fora de escopo* ou *comportamento pré-existente
aceitável*, é obrigatório mapear **todos os pontos de entrada** que podem disparar a primeira
geração — não apenas o caminho mais óbvio/direto sendo discutido no momento. Achado real: a
análise inicial da correção de cabeçalho/assinatura de Documentos (2026-08-18) considerou apenas a
rota de impressão direta (`GET /documentos/{id}/imprimir`) e concluiu que o cenário "não-dono gera
o PDF pela primeira vez" seria raro; só ao rastrear também `post_finalizar`
(`app/routers/documentos.py`, geração automática e eager de PDF imediatamente após `finalizar()`,
com falha apenas logada — não propagada) ficou claro o mapeamento completo dos pontos de entrada e
o real (embora estreito) cenário de borda em que o cache é populado por um
`administrador`/`colaborador` que não é o dono.

- Para qualquer artefato com semântica de cache "primeiro a gerar define o conteúdo", ao investigar
  para um prompt ou revisar um diff, listar explicitamente todos os callers/rotas que podem
  disparar a geração (grep pelo nome da função de geração, ex.: `grep -rn "gerar_pdf(" app/`), não
  apenas o fluxo citado no pedido original.
- Regra vinculante, sem verificador automático (mesmo espírito do §6, §7 e §9 acima).

## 11. Procedimento de correção de violação de conformidade (3 fases)

Este procedimento aplica, passo a passo, o princípio de governança da Seção 5 acima a uma violação
concreta encontrada por um dos verificadores `scripts/check_*_conformance.py`. É a aplicação
operacional do padrão canônico **supremo** de aprendizado coevolutivo contínuo já declarado por
Augusto em 2026-08-18 (ver `CLAUDE.md` § "Sinalização coevolutiva" e a memória do Claude Code
`qion-claude-code-prompt-model.md`, Adendo 2026-08-18: *"o aprendizado coevolutivo contínuo —
aplicado a cada geração, execução e revisão de diff — é o padrão canônico supremo do projeto"*).
Não é um processo paralelo — é a forma concreta de aplicar esse padrão especificamente ao ciclo de
correção de uma não-conformidade estática.

> **Manutenção:** `.claude/skills/qion-correcao-conformidade/SKILL.md` e
> `.claude/agents/qion-varredura-reincidencia.md` referenciam esta seção e o §3.5 (formato da
> tabela). Ao alterar a numeração ou a estrutura das fases, revise os dois arquivos no mesmo commit.

### Fase 1 — Correção no código

Para cada violação identificada:

1. Corrigir o código (template, router, service, repository, CSS, JS) preservando 100% do
   comportamento existente (rotas, `hx-*`, IDs/`name`s, PWA).
2. Rodar `.venv/Scripts/python.exe scripts/check_conformance.py` — deve retornar 0.
3. Rodar os testes afetados e, antes do push, `.venv/Scripts/python.exe -m pytest -n auto` — deve ficar verde.
4. Adicionar teste de regressão quando aplicável.
5. Se a violação for de duplicação (DRY), extrair o código duplicado para um local comum (macro,
   utilitário, módulo) e ajustar todas as ocorrências, sem alterar comportamento.

### Fase 2 — Ajuste na memória e nos padrões canônicos

Para cada violação corrigida, identificar:

- **A violação revela uma lacuna na memória do Claude Code?** → registrar novo tópico ou
  atualização na memória local do Claude Code (não na memória da Cowork — são dois sistemas
  independentes, ver `qion-projeto-correcao-memoria.md`), no formato: `{título curto}` / Contexto /
  Regra canônica / Sintoma / Correção / Data. A propagação dessa lacuna para a memória da Cowork
  acontece pelo mecanismo já existente de "Sinalização coevolutiva" no relatório final da execução
  (`CLAUDE.md`) — não é preciso (nem correto) tentar escrever diretamente na memória da Cowork a
  partir de uma execução do Claude Code.
- **A violação revela uma lacuna no padrão canônico?** → executar ajuste no `docs/*.md`
  correspondente com diff específico (seção + trecho antes/depois).
- **A violação revela uma lacuna no verificador?** → propor nova regra no verificador com nome
  (ex.: próximo código livre do domínio), regex/lógica de detecção e exemplo de falso positivo a
  excluir — sinalizar no relatório, não implementar sem prompt dedicado, salvo se o próprio prompt
  da execução já pedir isso explicitamente.
- **A violação é de duplicação?** → avaliar se o padrão já deveria ter sido abstraído; se sim,
  criar (ou sinalizar a necessidade de) uma regra DRY no `docs/*.md` e/ou no verificador.

### Fase 3 — Varredura de reincidência em outros módulos

**Objetivo:** garantir que qualquer violação detectada seja corrigida também em todos os módulos que
compartilham o mesmo padrão, evitando correções pontuais e inconsistências futuras.

#### 3.1 Identificação do padrão violado

Para cada achado, abstrair o **padrão** que está violado — não apenas o arquivo específico.

#### 3.2 Construção do inventário de módulos análogos

Não se limitar a "módulos do mesmo tipo" — o padrão pode atravessar tipos diferentes. Montar um
inventário de ocorrências: (1) listar todos os módulos do domínio; (2) para cada módulo, identificar
os arquivos que potencialmente contêm o padrão; (3) aplicar busca por padrão via `grep`/regex que
capture a estrutura; (4) registrar os resultados numa tabela de reincidência (formato em §3.5).

> **Regra de ouro:** se o padrão aparece em 2 ou mais módulos, a correção deve ser aplicada em
> **todos** — nunca apenas no alvo atual. A exceção é quando um módulo tem uma diferença legítima de
> contexto; nesse caso, documentar a justificativa.

#### 3.3 Correção em lote

- Duplicação (DRY): extrair para o local comum e ajustar todos os módulos afetados num único lote.
- Estilo/regra canônica: aplicar a mesma correção a todos os arquivos com o padrão.
- Sempre preservar o comportamento observável.

#### 3.4 Documentação

`CHANGELOG.md`: registrar a correção em lote (versão minor, seção "Corrigido", módulos afetados) —
só na release formal via `docs/prompt_governanca_versao.md`, nunca dentro do prompt de correção em
si (regra de ouro já vigente em `CLAUDE.md`: nunca bump de versão fora da governança de versão).
Memória do Claude Code: se o padrão violado não estiver previsto nas regras canônicas, atualizar com
um novo tópico para evitar recorrência.

#### 3.5 Formato da tabela de reincidência

| Módulo análogo | Arquivo(s) | Regra violada | Status | Ação |
|---|---|---|---|---|
| ... | ... | ... | ✗/✓ | ... |

## 12. Domínio A — duplicação em Python fora de repositórios (A3/A4)

O texto original das regras **A3** e **A4** da matriz de conformidade
(`docs/analise_regras_validacao_conformidade.md`) **não sobreviveu** na análise — só restou a
classificação "mesma família de H18/BR10/BR11 (detector de duplicação)". A interpretação abaixo foi
**aprovada por Augusto** como a definição canônica: A3/A4 são a **generalização de BR10/BR11** para
todo `app/**/*.py`, não só `app/services/`/`app/repositories/`. Ambas são **vinculantes**,
verificadas por `scripts/check_python_conformance.py` (que deixou de ser um wrapper puro de `ruff` e
passou a ter checagens custom — o `ruff check .` continua rodando igual; o exit code é `1` se o ruff
falhar **ou** se houver violação A3/A4/CR14). Comparação/agrupamento via `scripts/_dup_detect.py`.
`CR14` (corpo de handler de rota duplicado entre `app/routers/*.py`) mora no mesmo arquivo — o
critério é o domínio inspecionado (Python de router), não o prefixo da regra.

### A3 — função de negócio duplicada fora de `app/repositories/`

Função de nível de módulo cujo texto (`def`/`async def` até a última linha do corpo, normalizado por
whitespace) é **idêntico** em 2+ arquivos distintos de `app/`, com as exclusões:

- `app/repositories/` — é o domínio irmão de BR10 (que cobre `app/services/*.py` raiz); pares
  inteiramente dentro de `app/services/` raiz são **deduplicados contra BR10** (não reportados duas
  vezes).
- `app/whatsapp/` — submódulo tratado à parte no projeto.
- **Handlers de rota** (funções decoradas `@router.get/post/put/patch/delete/...`) — duplicação
  **entre rotas** é escopo de `check_cr14()` (mesmo arquivo, `# noqa: CR14`), não de A3. CR14 compara
  só o **corpo** do handler (sem a assinatura), `min_lines=4`, restrito a `app/routers/*.py`; família
  coberta: `post_importar_*_analisar` (`app/routers/_importacao.py`) e `buscar_modelos`
  (`app/routers/_modelos.py`). Ver `docs/analise_regras_validacao_conformidade.md § 9 (CR14)`.

Limiar: ≥4 linhas não-vazias (o `def` conta). `noqa: A3` na linha do `def` ou no corpo.
Correção: extrair para um módulo comum (`app/**/_*_utils.py`, `app/routers/_lista_retorno.py`, ...)
e importar — ver `app/routers/_lista_retorno.py::qs_retorno_categorias`, compartilhado entre os
routers `financeiro` e `pops`.

### A4 — query SQL duplicada entre arquivos de `app/`

String contendo `SELECT`/`INSERT`/`UPDATE`/`DELETE` (para excluir `PRAGMA` e `.execute()` não-SQL)
passada como 1º argumento a `.execute(...)` — o **texto-fonte normalizado** — idêntica entre 2+
arquivos distintos de `app/`. Exclusões: `app/whatsapp/`; pares inteiramente dentro de
`app/repositories/` (deduplicados contra `BR11`); consultas triviais (< 40 caracteres normalizados).
`noqa: A4` na linha.

**A4 NÃO é "proibir SQL fora de `app/repositories/`"** — isso já é doutrina de code review
(`§6.1 Router→Service→Repository`). A4 é só **"não duplicar a mesma query"**: SQL legítimo de
submódulo que não repete nenhuma outra query fica de fora. Correção: o chamador passa a usar a
função de `app/repositories/` que já executa aquela query (ajustar a assinatura do repo se faltar só
um parâmetro; não inventar função nova se a existente serve) — ver os `loader_*.py` de
`app/services/implantacao/` chamando `pessoas`/`servicos`/`atendimento`, e `dependencies.py`/
`jinja_filters.py` usando `identity.contar_usuarios_ativos`/`identity.buscar_papel_por_id`.

## 13. Datas e horas: hora local por `agora()`, UTC só onde está escrito (item 19.80)

Vinculante para `app/`. Os servidores rodam no fuso `America/Sao_Paulo` (`timezone:` do
`deploy/cloud-init-cliente.yaml.tmpl` e passo 12 do `deploy/setup-vps.sh`; conferência em
`docs/runbook_deploy_multicliente.md`, "Fuso horário do servidor").

- **Hora local de negócio** (agenda, período padrão das listas, "hoje" das telas, lembretes e fila do
  WhatsApp, validade de certificado, ano do número do documento, data impressa no PDF, nome de arquivo
  com carimbo): sempre `agora()` de `app/utils.py` (sem fuso, na hora do servidor); a data de hoje é
  `agora().date()`. Nunca `date.today()`, `datetime.today()`, `datetime.now()` sem fuso nem
  `datetime.utcnow()` em `app/`. No teste, troque a hora no módulo que chama:
  `monkeypatch.setattr(<módulo>, "agora", lambda: datetime(...))`. Guarda:
  `tests/test_datas_pela_agora.py`.
- **UTC** (`datetime.now(UTC)` ou `CURRENT_TIMESTAMP` do SQLite): as colunas da lista `_COLUNAS_UTC` de
  `tests/test_templates_fuso.py` (as de `DEFAULT CURRENT_TIMESTAMP` e as gravadas em UTC pelo código), os
  prazos de identidade (`expira_em`, bloqueio de login), o carimbo do hash de assinatura e o horário que
  vem da Meta. Coluna nova com `DEFAULT CURRENT_TIMESTAMP`, ou gravada pelo SQL de `app/` com
  `= CURRENT_TIMESTAMP` ou `= datetime('now', …)`, entra em `_COLUNAS_UTC` (os testes de esquema e de
  atribuição do mesmo arquivo cobram, item 19.108); fora da lista ficam só `mensagem_fila.agendado_para`,
  sempre gravada em hora local, e `schema_migrations.applied_at`, que não vai para a tela.
- **Na tela e nos filtros:** coluna UTC passa por `| utc_local` antes de `fmt_dt`/`fmt_data`; filtro por
  período sobre coluna UTC usa `periodo_em_utc()` (itens 19.79 e 19.82). `TZ_BRASIL` (UTC−3 fixo) só
  converte valor UTC em hora local; não serve de relógio.
- **Não misturar:** dia, mês ou ano de negócio nunca saem de um instante UTC — use `agora()`. Precedente:
  o ano do número do documento vinha do carimbo UTC da assinatura e virava às 21h de 31/12 (corrigido no
  item 19.80). Comparar um valor UTC com um local só depois de converter um deles.

## 14. Migration aplicada só muda em linha de comentário (regra BR18, item 24.37)

Vinculante para `app/migrations/`. `run_migrations` (`app/database.py:105`) aplica cada arquivo uma vez e
guarda só o nome em `schema_migrations`, sem checksum: mudar o SQL de uma migration já instalada não chega
aos servidores e deixa o banco novo diferente dos antigos.

- A migration presente na última tag `vX.Y.Z` alcançável pelo `HEAD` não muda o SQL: correção de esquema
  ou de dado vai numa migration nova.
- Só linha inteira de comentário (`--` no começo, depois de espaços) pode mudar, e só com decisão de
  Augusto registrada (precedentes: 028 no item 24.5; 057 e 060 no item 18.28). Comentário no fim de uma
  linha de SQL conta como SQL; linha em branco não conta.
- **Verificador (regra BR18 de `scripts/check_backend_conformance.py`):** compara a árvore de trabalho com
  a última tag (`git diff --name-status <tag> -- app/migrations`) e reprova migration apagada ou com linha
  de SQL diferente; migration nova depois da tag passa. Sem tag local (clone raso), só avisa; o CI
  (`.github/workflows/conformidade.yml`) baixa o histórico com as tags (`fetch-depth: 0`). Não há escape
  por `noqa`.
