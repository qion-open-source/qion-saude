# CLAUDE.md — Diretrizes para o Claude Code — QiON

## Versão Python

Este projeto requer **Python 3.12+**.

A PEP 701 (Python 3.12) permite backslashes dentro de expressões f-string `{...}`.
**Não reescrever** `\"` ou `\'` dentro de f-strings para `chr(34)`/`chr(39)` — essa sintaxe é intencional e válida.

---

## Visão Geral do Sistema

**QiON** é um sistema de gestão clínica **multiusuário** (desde a v1.25.0; papéis `administrador`,
`profissional`, `colaborador` — permissões por papel são vinculantes), desktop-first, com a decisão
confirmada de evoluir progressivamente as telas para mobile-first, rodando em `127.0.0.1:8000`, com
deploy adicional em VPS (nginx + systemd) para múltiplas instâncias/clientes.
Sem Docker, sem multi-tenant entre instâncias. CI só de conformidade (`.github/workflows/conformidade.yml`,
em PR e push em `main`); deploy por workflows acionados manualmente (`workflow_dispatch`), sem execução
automática; sem `pytest` em CI. Dados locais em `QUION_DATA_DIR` (sem OneDrive).
Ator técnico (ação automática sem pessoa, como o webhook de pagamento) se identifica por e-mail
reservado, com `ativo=0` e papel `colaborador` (`obter_usuario_sistema()` e `EMAIL_USUARIO_SISTEMA`
em `app/repositories/identity.py`), nunca por um valor novo de `usuarios.papel`: o `CHECK` da coluna
aceita só os três papéis, e mudá-lo exige recriar a tabela central `usuarios`.

---

## Stack

| Camada | Tecnologia |
|---|---|
| Backend | Python 3.12+ + FastAPI ≥ 0.137.2 + Uvicorn |
| Banco | SQLite 3 — WAL mode, sem ORM, acesso via `sqlite3` stdlib em `app/database.py` |
| Frontend | HTMX 1.9.12 + Jinja2 + CSS vanilla (bibliotecas de terceiros em `app/static/vendor/`, sem CDN) |
| Testes | pytest ≥ 9.0 + pytest-asyncio (`asyncio_mode = auto`) |
| Interpretador | Python do venv do projeto — `.venv/Scripts/python.exe` (Windows) ou `.venv/bin/python` (Linux/macOS); nunca o `python` do PATH. Hooks e gate de commit usam `scripts/python_venv.sh` |

---

## Arquitetura

Padrão: **Router → Service → Repository**

```
app/
├── routers/       # FastAPI routers — apenas HTTP (request/response)
├── services/      # Lógica de negócio — sem dependência de HTTP
├── repositories/  # Acesso ao banco — apenas SQL puro via sqlite3
├── schemas/       # Pydantic schemas por domínio
├── whatsapp/      # Módulos de integração Meta WhatsApp Business API
├── sync/          # paths_frozen.py — resolução de caminhos de dados
├── migrations/    # Arquivos SQL versionados (001_, 002_, ...)
├── templates/     # Jinja2 HTML + partials HTMX
└── static/        # CSS, JS, vendor (CodeMirror)
```

**Routers:** a lista completa está nos `include_router` de `app/main.py` e na tabela "Routers" do `README.md`
(conferida por `scripts/check_readme_freshness.py`).

---

## Banco de Dados e Caminhos de Dados

- Arquivo: `caminho_banco()` → `QUION_DATA_DIR/qion.db` ou `<raiz_projeto>/data/qion.db`
- `QUION_DATA_DIR` define o diretório de dados em qualquer ambiente. Sem esta variável, o fallback é `<raiz_projeto>/data/`. OneDrive **não é suportado** como sincronizador de dados.
- `PRAGMA foreign_keys = ON` obrigatório em toda conexão
- `PRAGMA journal_mode = WAL` ativado no bootstrap
- Transações de escrita usam `BEGIN IMMEDIATE` (proteção TOCTOU)
- Migrations incrementais: `app/migrations/001_identity.sql`, `002_pessoas.sql`, etc.
- Migration já instalada (presente na última tag `vX.Y.Z`) não muda o SQL: só linha inteira de comentário (`--`), com decisão de Augusto registrada; SQL novo vai em migration nova (regra BR18, `docs/padroes_canonicos.md` §14).
- **Nunca usar ORM.** Sempre SQL direto via `sqlite3`.

---

## Política de Conformidade Canônica (VINCULANTE)

Os padrões do QiON são **vinculantes** em qualquer tarefa. Antes de alterar `.css`, `.js`, `.html`,
`app/repositories/*.py`, `deploy/` ou `docs/runbook_*.md`, leia `docs/padroes_canonicos.md` e o padrão do domínio:

- **UI/CSS:** `docs/design_system.md` — verificador `scripts/check_ui_conformance.py`
- **JavaScript:** `docs/js_architecture.md` — verificador `scripts/check_js_conformance.py`
- **HTML/Jinja2:** `docs/template_architecture.md` — verificador `scripts/check_html_conformance.py`
- **CRUD/Lista gerenciável:** `docs/especificacao_crud_lista_gerenciavel.md` — verificador `scripts/check_html_conformance.py` (regras CR*); ler ao criar ou auditar qualquer interface de lista/CRUD
- **Lista gerenciável — navegação por âncora:** `docs/design_system.md` § Navegação por âncora e destaque de linha — verificador `scripts/check_html_conformance.py` (regras L1-L4); toda `<tr>` de lista usa `id="{slug}-row-{{ obj.id }}"` (L2) dentro de `div#tabela-{slug}` com `aria-live="polite"` (L1), botão "Limpar" usa `data-clear` (L3), e "← Voltar"/redirect pós-edição de páginas de registro propagam `?_anchor={slug}-row-{id}` (L4)
- **Backend/Repositórios:** `docs/especificacao_crud_lista_gerenciavel.md` §5.1 — verificador `scripts/check_backend_conformance.py` (regras BR*); LIKE em colunas de texto usa `normalize(col) LIKE normalize(?)`, nunca `LIKE ?` puro nem `LIKE '%' || ?`
- **Python (lint):** `pyproject.toml` `[tool.ruff]` — verificador `scripts/check_python_conformance.py` (roda `ruff check .` e `ruff format --check .` e soma os checks custom `check_a3`/`check_a4` de duplicação; o formatador fica fora do `PostToolUse`; ruff fixado em `requirements-dev.txt`); regras `E`/`W`/`F`/`I`/`UP`/`B`/`TID` (`TID252` = imports relativos banidos, `ban-relative-imports = "all"`), `line-length = 120`, `target-version = "py312"`; sem regras `D` (docstring)
- **PDF/Papelaria:** `docs/papelaria_documentos.md` (+ `docs/design_system.md` § Folha de Impressão) — verificador `scripts/check_pdf_conformance.py` (regras PDF1/PDF2); valores de cor/tamanho/fonte de papelaria só entram como variável `--pdf-*` no `:root` de `pdf.css`, nunca como valor literal; `{{ var | safe }}` em template WeasyPrint só para variáveis pré-sanitizadas/pré-montadas (allowlist no verificador)
- **Deploy/Certificados:** `docs/runbook_deploy_multicliente.md` — verificador `scripts/check_deploy_conformance.py` (regras DP1 e DP2); DP1: origem atrás da Cloudflare usa só Cloudflare Origin CA: nada de `certbot`/Let's Encrypt em `deploy/`, `docs/runbook_*.md` e `.github/workflows/` (histórico em `docs/archive/`, `docs/prompt_*` e `CHANGELOG.md` fica fora); DP2: todo `*.sh` rastreado e `.githooks/*` com modo `100755` no Git (`git update-index --chmod=+x`, nunca `chmod` no disco)
- **Licenciamento:** `docs/licenciamento.md` — verificador `scripts/check_licenca_conformance.py` (regras LC1–LC5); licença de todo arquivo declarada em `REUSE.toml`; recurso de terceiros só de `app/static/vendor/`, nunca de CDN; nome exibido só por `app/marca.py` (`nome_sistema()`/`nome_suporte()`, LC4/LC5)
- **Testes:** `CLAUDE.md` § Padrões Canônicos de Testes — verificador `scripts/check_tests_conformance.py` (regras T1–T5; T6 e T7 são regras de processo e ficam fora); nada do banco real (`data/qion.db`) nem de rede de verdade em teste (`httpx` só com `transport=`), banco só pelas fixtures de `tests/conftest.py` (exceções na lista `T2_PERMITIDOS` do verificador), `bcrypt.gensalt(rounds=4)`, timeout local com comentário de justificativa, `@pytest.mark.integration` só em `tests/integration/` e nada de `time.sleep` nem `asyncio.sleep` com espera
- **Casos de teste manual:** `docs/especificacao_testes_manuais_qion.md` §3.1 — verificador `scripts/check_casos_conformance.py` (regras CT1–CT4); quem muda tela ou regra de papel confere o caso dela em `tests/manual/`

Regras de ouro:

- **Verde obrigatório e commit por lote:** ao fim de **cada lote**, rode os **testes afetados** (regra T6) + `.venv/Scripts/python.exe scripts/check_conformance.py` (saída **0**) e faça o commit convencional (`feat(...)`, `fix(...)`, `refactor(...)`). Só então avance ao próximo lote. **Antes do push e da Draft PR**, rode a **suíte completa** com `.venv/Scripts/python.exe -m pytest -n auto` (verde obrigatório). Os hooks (`.claude/settings.json`, via `scripts/python_venv.sh`) também rodam `check_conformance.py` automaticamente em cada edição (`PostToolUse`) e no encerramento (`Stop`); corrija qualquer não conformidade realimentada. O arquivo `docs/prompt_*.md` que originou a execução é commitado **isoladamente**, num commit `docs(...)` contendo só ele, no início da execução: já na branch criada no Gate e antes do primeiro commit de código (precedente: PR #274). Nunca fica como arquivo não rastreado (`??` no `git status`) após o último commit da execução. O arquivamento em `docs/archive/` (via `git mv`) acontece depois, pelo Passo 1 de `docs/prompt_governanca_versao.md`, como para qualquer outro prompt concluído.
- **Atribuição de IA nos commits:** a ferramenta de IA nunca entra como `Co-Authored-By` nem como autora do commit, e nunca acrescenta `Signed-off-by`; o uso é declarado com a linha `Assisted-by: Claude Code` (configurada em `.claude/settings.json`, chave `attribution.commit`). No comando, o título vai num `-m '...'` e a linha `Assisted-by` em outro `-m '...'`. O commit de versão (Passo 9 de `docs/prompt_governanca_versao.md`) leva também o modelo em uso, `Assisted-by: Claude Code:<modelo>`, forma que o `CONTRIBUTING.md` prefere; o `.claude/settings.json` fica sem o modelo porque ele muda de uma sessão para outra. Política completa: `CONTRIBUTING.md`, seção "Contribuições feitas com ajuda de inteligência artificial".
- **Nunca realizar bump de versão.** O bump é sempre ação exclusiva e independente do usuário, executada via `docs/prompt_governanca_versao.md`. Não incluir passos de bump, tag ou atualização de CHANGELOG em nenhum plano de implementação. Exceção: quando um item pedir, corrigir uma linha errada de entrada já publicada do `CHANGELOG.md` na própria entrada; a linha que registra a correção entra na versão seguinte, pelo Passo 6.1 de `docs/prompt_governanca_versao.md`.
- **Fronteiras de escopo:** `style` inline → domínio UI/CSS; conteúdo `<script>` → JS; estrutura/herança/
  macros/acessibilidade estrutural → HTML; SQL em repositórios → Backend. Não trate o mesmo problema em dois domínios.
- **Regra é checagem executável:** uma regra nova só vira canônica quando entra em `scripts/check_*_conformance.py`.
  Mudar padrão = alterar o `.md` **e** o verificador no mesmo commit.
- **Verificador de regra estrutural: validar contra o estado pós-lote, não só o inicial.** Quando,
  dentro da mesma sequência de lotes de uma execução, um lote anterior introduz uma nova estrutura de
  DOM/CSS/JS (ex.: um `<div>` wrapper) que um verificador de um lote posterior (`check_*_conformance.py`)
  vai varrer, validar o algoritmo desse verificador contra o repositório já no estado **pós**-lote-anterior
  — nunca só contra o estado inicial, antes de qualquer lote ter rodado. Um algoritmo de profundidade
  fixa/primeiro-fechamento (ex.: parar no primeiro `</div>` encontrado) pode reportar falsos "0
  violações" se a estrutura ao redor mudar entre o momento em que foi desenhado/testado e o momento em
  que passa a rodar contra o código já modificado pelos lotes anteriores. Caso real: `check_h12()`
  (`scripts/check_html_conformance.py`), cujo desenho original parava no primeiro `</div>` após o
  `<input>` — que passou a ser o do `.field-clear-wrap` recém-criado pelo Lote 1 da mesma execução, nunca
  alcançando o `<input type="hidden">` companion real, um nível de `<div>` acima. Corrigido com um
  parâmetro `start_depth` em `_enclosing_block()`, para pular níveis de wrapper conhecidos.
- **Sinalização coevolutiva:** se, durante qualquer execução, você notar que uma memória sua
  (pasta de memória do Claude Code) ou um padrão canônico documentado no repositório (`CLAUDE.md`,
  `docs/padroes_canonicos.md`, `docs/design_system.md`, `docs/js_architecture.md`,
  `docs/template_architecture.md`, `docs/especificacao_crud_lista_gerenciavel.md`, regras BR*, ou
  qualquer `docs/especificacao_*.md`) diverge do que você encontrou ou implementou, registre isso
  explicitamente no relatório final da execução — mesmo que a correção em si fique fora do escopo do
  lote atual. O mesmo vale quando, durante a execução, você identificar um padrão de defeito
  semelhante ao que está corrigindo presente em **outro módulo** do sistema (mesmo sem tocá-lo):
  registre isso explicitamente no relatório final como achado/candidato a um prompt futuro — nunca
  silenciar só porque está fora do lote atual. Nunca silenciar uma divergência ou um achado deste
  tipo só porque não é o objetivo da tarefa corrente. Complementa, não substitui, a varredura
  sistemática do Passo 8.3 de `docs/prompt_governanca_versao.md`.
- Preserve sempre: comportamento, rotas, `hx-*`, IDs/`name`s (incl. `id="btn-*"` de JS) e a PWA (`sw.js`).

---

## Padrões Canônicos de Testes (VINCULANTE)

Todo teste novo deve nascer conforme às regras abaixo. Diagnóstico e infraestrutura:
`docs/prompt_estabilizacao_suite_testes.md`. Verificador de T1 a T5: `scripts/check_tests_conformance.py`
(T6 e T7 são regras de processo e ficam fora dele).

- **T1 — Isolamento total:** testes nunca leem/escrevem `data/qion.db` nem outro arquivo da
  pasta de dados real, nunca fazem chamada de rede e nunca dependem do lifespan real da
  aplicação (loops WhatsApp, `run_migrations`, verificação ICP). O `tests/conftest.py` define
  `QUION_TESTING=true` antes de qualquer import de `app.*`; o lifespan desvia quando a flag está
  ativa. A fixture autouse `_quion_data_dir_isolado` aponta `QUION_DATA_DIR` para uma pasta
  temporária vazia em cada teste; por isso `app/` calcula a pasta de dados (`pasta_quion()`,
  `caminho_banco()`) na hora do uso, nunca no import (regra BR16 de `scripts/check_backend_conformance.py`,
  guarda `tests/test_caminhos_no_uso.py`; itens 17.35 e 17.46). O `tests/conftest.py` também põe no ambiente
  chaves de cifragem de teste (`CHAVES_FERNET_TESTE`), para `app/` nunca gravar chave nova no `.env` da raiz,
  tira do ambiente as variáveis de proxy (e põe `NO_PROXY=*`) e as que apontam outro repositório Git (`GIT_DIR` e
  afins: com elas, o `git` do teste mexeria no repositório real; item 19.155) e recusa resolução de nome
  (`getaddrinfo`, `gethostbyname`, `gethostbyname_ex`) e conexão (`socket.socket.connect`) fora do loopback; a fixture
  autouse
  `_t1_sem_rede_e_sem_env` falha o teste que tentou rede de verdade ou criou ou mudou o `.env` da raiz, mesmo quando
  o código testado engole o erro, e acusa na montagem do teste a tentativa feita antes dele por uma fixture de
  módulo ou de sessão, com o ID do teste anterior do mesmo processo na mensagem: a tentativa na desmontagem de uma
  fixture de módulo aparece na montagem do teste seguinte, que com `-n auto` muda com a distribuição (itens 19.121,
  19.131, 19.134 e 19.139; guarda `tests/test_isolamento_rede_e_env.py`). Limites da
  guarda: não vê `connect_ex`, `sendto`, `gethostbyaddr` e `getnameinfo` (usados por `socket.getfqdn`, que o
  `smtplib` e o `email.utils.make_msgid` chamam com o nome da própria máquina), conexão a IP numérico pelo laço
  assíncrono do Windows (Proactor), conexão aberta fora do Python (extensão em C, subprocesso) nem a tentativa feita
  na desmontagem de uma fixture depois do último teste do processo. Arquivo do repositório lido por teste parte de
  `Path(__file__)`, nunca de caminho relativo à pasta de onde o `pytest` é chamado: de outra pasta, a busca numa
  pasta que não existe passa sem achar nada (item 19.138; guarda `tests/test_caminhos_a_partir_do_arquivo.py`). A
  guarda olha `Path`, `PurePath`, `PurePosixPath`, `PureWindowsPath`, `open` e `os.path.join` (1º argumento ou
  `file=`; no `join`, nos `Path` e no `joinpath`, o seguinte quando o 1º é a pasta atual), `glob.glob`, `glob.iglob`,
  `os.listdir`, `os.scandir`, `os.walk`, `shutil.copy`, `copy2`, `copyfile`, `copytree`, `move` e `rmtree` (chamados
  pelo módulo, ou `glob` importado com `from`; 2 primeiros argumentos), `/` e `joinpath` a partir da pasta atual
  (`Path()`, `Path(".")`, `Path.cwd()`, `os.getcwd()`) e o comando de `subprocess` sem `cwd=` (1º argumento ou
  `args=`; lista, texto partido nos espaços ou nome com um deles no mesmo arquivo); acusa texto fixo, f-string que
  começa por texto fixo e nome com texto fixo no mesmo arquivo (todas as atribuições do nome, com ou sem anotação, sem
  olhar o escopo), com `./` ou `\`, quando a 1ª pasta é do repositório pelo `git ls-files`; fora de um repositório Git
  o teste falha dizendo isso. Fica de fora caminho montado com `/` a partir de texto fixo ou vindo de outro arquivo,
  pasta atual guardada num nome (`AQUI = Path.cwd()`), comando montado com `"...".split()`, função importada com
  `from` (fora o `glob`) ou com outro nome e `os.chdir` antes da leitura (itens 19.140, 19.148 e 19.154).
- **T2 — Fixtures canônicas obrigatórias:** usar exclusivamente as fixtures de `tests/conftest.py` —
  `db_conn` (SQLite `:memory:`, clonado por `Connection.backup` de template session-scoped com as
  migrations aplicadas 1×/sessão), `db_conn_com_dados`, `client`, `client_autenticado` e o helper
  `criar_usuario_com_papel`. `db_conn_wal` é exclusiva para testes de locking/journal_mode.
  Proibido abrir conexão própria com banco em arquivo ou rodar migrations manualmente por teste.
  Exceções (lista `T2_PERMITIDOS` do verificador): `tests/conftest.py`, os testes de migration
  (`tests/test_migration_*.py`) e `tests/test_database.py`, que conferem as próprias migrations, e os
  testes em que o código testado abre a própria conexão com o banco em arquivo: implantação
  (`tests/routers/test_implantacao.py`, `tests/services/implantacao/conftest.py`,
  `tests/services/implantacao/test_orquestrador.py` e
  `tests/scripts/test_criar_profissionais_implantacao.py`) e despachante do WhatsApp
  (`tests/whatsapp/test_dispatcher.py`, sobre a fixture `db_path_arquivo`). A fixture autouse
  `_transacao_fechada_nas_rotas` falha o teste em que uma requisição terminou bem deixando aberta uma gravação sem
  commit que ela mesma abriu (em produção, `get_db` fecha a conexão e a gravação se perde; item 3.39 do painel
  WhatsApp). Ela confere a troca de `get_db` por um gerador sem parâmetros no app de um `TestClient` criado no teste,
  feita por atribuição, `update`, `setdefault` ou `|=` (item 3.67); a troca por outra forma (função comum, gerador
  com parâmetros) avisa com `UserWarning`, apontando a linha de quem trocou, e passa sem conferência (item 3.62;
  guarda `tests/test_guarda_transacao_rotas.py`). Limites da
  guarda: não vê cliente de escopo de módulo ou de sessão, cliente ASGI que não é `TestClient`, dicionário de trocas
  reatribuído depois de criar o cliente, troca feita por método de `dict` chamado pela classe
  (`dict.__setitem__(trocas, ...)`, `dict.update(trocas, ...)`; item 3.69) nem gravação por outra conexão, e a
  exceção da rota não chega à troca original (o embrulho fecha o gerador com `close()`).
- **T3 — bcrypt barato:** usar o hash pré-computado do `conftest.py` (`gensalt(rounds=4)`,
  1×/sessão). Nunca chamar `bcrypt.hashpw` com custo de produção dentro de teste.
- **T4 — Timeout e marcadores:** timeout global de 30 s/teste (`pytest-timeout` em `pytest.ini`).
  Teste que exija mais tempo declara timeout local explícito e justificado num comentário na
  linha do marcador ou na linha de cima. Testes de integração
  vivem em `tests/integration/` com `@pytest.mark.integration`.
  No Windows o estouro encerra o processo inteiro do worker (no `pytest -n auto` aparece como
  "worker crashed"). Nos testes, todo PDF do WeasyPrint é gerado um processo por vez (trava em
  `pytest_collection_finish`, `tests/conftest.py`); o limite próprio de 25 s, contado desde o pedido da trava
  (espera + PDF), encerra o processo com a pilha num arquivo (itens 17.36 e 17.44).
- **T5 — Sem dormência real:** proibido `time.sleep`/espera de rede; tempo, API Meta e ICP são
  simulados via mock/monkeypatch. Espera com tempo máximo (`evento.wait(timeout=…)`) não é dormência:
  volta assim que o evento chega (o tempo máximo só pesa quando o teste já falhou) e fica fora da T5.
- **T6 — Consolidação:** ao fim de cada lote, os **testes afetados** ficam verdes e
  `.venv/Scripts/python.exe scripts/check_conformance.py` sai **0**. Testes afetados = (a)
  arquivos de teste criados ou alterados no lote; (b) `tests/<camada>/` de cada camada tocada —
  `app/routers/`, `app/services/`, `app/repositories/` e `app/whatsapp/` para o diretório
  homônimo; `app/templates/` e `app/static/` para `tests/routers/`; `scripts/` para
  `tests/scripts/`; `deploy/` para `tests/deploy/`; (c) os arquivos de `tests/` que citam pelo
  nome um módulo ou arquivo tocado (`git grep -l <nome> -- tests/`); (d) para `app/routers/`, também
  os guardas `tests/test_rotas_*.py`, que leem todas as rotas e não citam módulo pelo nome. Roda a
  **suíte completa** o lote que toca `tests/conftest.py`, `pytest.ini`, `requirements*.txt`,
  `app/database.py`, `app/main.py`, `app/settings.py`, `app/dependencies.py`, `app/migrations/` ou
  `app/templates/base.html`. Lote só de `docs/*.md` dispensa `pytest`. A suíte completa roda uma
  vez por execução, antes do push, com `.venv/Scripts/python.exe -m pytest -n auto`
  (pytest-xdist). Falha que só aparece em paralelo é defeito de isolamento (T1/T2): reexecutar o
  teste em série (`-p no:xdist`) para diagnóstico, nunca contornar com retry, `skip` ou
  agrupamento. A suíte deve permanecer determinística em série e em paralelo.
- **T7 — Teste antes da implementação (lotes com lógica):** em lotes que tocam código com
  ramificação real (não CRUD trivial), em qualquer módulo — `app/services/`, `app/repositories/`,
  `app/routers/`, `app/whatsapp/`, `scripts/`, `deploy/` e os demais —, escrever os testes do lote
  a partir da especificação **antes** de escrever a implementação. Rodar a suíte do lote e
  confirmar que a falha é do tipo certo para o caso:
  - `AssertionError` quando o que o teste chama já existe (comportamento errado ou ausente);
  - `AttributeError` levantado no corpo do teste quando o nome é novo num módulo que já existe
    (acessar `modulo.nome_novo` pelo módulo importado no topo do arquivo, nunca
    `from modulo import nome_novo`);
  - `ModuleNotFoundError` no corpo do teste quando o módulo é novo (import dentro de cada teste,
    não no topo do arquivo); `ImportError` (cannot import name), também no corpo do teste, quando
    o import é `from pacote import modulo_novo` e o pacote já existe;
  - `TypeError` no corpo do teste quando o teste passa um parâmetro novo a uma função que já
    existe (argumento inesperado);
  - `sqlite3.OperationalError` no corpo do teste quando a coluna ou a tabela vem de migration nova
    do mesmo lote (de preferência, a migration fica num lote anterior ao dos testes que a usam);
  - "DID NOT RAISE" quando o teste usa `pytest.raises` para uma recusa nova (conta como falha de
    asserção);
  - `TypeError` "missing 1 required positional argument" no corpo do teste quando o teste chama sem
    um parâmetro que a função antiga ainda exige (parâmetro removido ou que passa a ser opcional);
    com dois ou mais parâmetros faltando, o Python escreve no plural ("missing 2 required
    positional arguments") e o prompt dita a mensagem com o número certo;
  - `TypeError` "object … can't be used in 'await' expression" no corpo do teste quando a função
    passa a `async` (o teste faz `await` no que o código antigo ainda devolve como valor comum);
  - a exceção de domínio levantada pelo próprio código antigo (ex.: `GatewayIndisponivelError`,
    `CredencialAusenteError`) quando o caminho antigo ainda roda e para nesse erro antes da
    asserção; o prompt dita o nome exato da exceção e a contagem (precedente dos três últimos
    casos: PR #356).

  Nunca erro de coleta (`ERROR collecting`), `SyntaxError`, fixture inexistente ou import no topo
  do arquivo de teste, que indicam teste malformado, não uma falha real; nem `skip` ou
  `pytest.importorskip`. Só então implementar até verde. Não se aplica a lotes só de
  UI/CSS/template (cobertos pelos `check_*_conformance.py`).
- **Cobertura:** `.venv/Scripts/python.exe -m pytest tests/repositories/ --cov=app.repositories --cov-report=term-missing` mede
  cobertura em `app/repositories/`, prioridade por ser SQL puro sem ORM (regressão silenciosa mais
  cara ali). Sem gate de cobertura mínima configurado ainda.

---

## Regras Gerais

- Não realizar refatorações, reformatações ou correções de estilo oportunistas em arquivos que não sejam o alvo explícito da tarefa.
- Não adicionar features, abstrações ou error handling para cenários hipotéticos.
- Comentários apenas quando o **porquê** é não-óbvio (restrição oculta, workaround específico).
- Docstrings e blocos de comentário multiline seguem a mesma disciplina do porquê-não-óbvio acima: docstring curta é aceita quando explica um porquê que o nome e o código não mostram (restrição oculta, contrato de algo compartilhado, como as fixtures de `tests/conftest.py`), nunca para repetir o que o código já diz. O docstring de módulo em scripts standalone de `scripts/` (invocados via `python scripts/<nome>.py`, nunca importados por outro módulo) traz motivação, escopo e uso. As docstrings que já existem ficam: nada de limpeza em massa, e mexer em docstring fora do alvo da tarefa é refatoração oportunista (primeira regra desta seção). Nenhum verificador confere esta regra (o ruff roda sem as regras `D`).
- Toda execução de prompt canônico termina com push da branch para o remoto e abertura/atualização
  de PR em modo draft, conforme `docs/protocolo_branch_push_pr_prompts.md` — nunca ficar retida só
  localmente.

---

## Documentos públicos não citam cliente (snapshot de publicação)

O código vai ser publicado sob AGPLv3 por um snapshot sem histórico, gerado por `scripts/exportar_publicacao.py`.
Entra no snapshot todo arquivo rastreado, menos os caminhos de `publicacao/exclusoes.txt` (`docs/archive/`,
`docs/prompt_*.md`, `docs/clientes/` e outros); os prompts listados em `publicacao/prompts_publicos.txt` voltam a
entrar. Regra completa: `docs/protocolo_editorial_documentacao.md` §9.

- Arquivo público (código, `deploy/`, `scripts/`, `tests/`, `.github/`, `CLAUDE.md` e `docs/` fora das exclusões)
  não cita cliente real: nome de clínica ou de pessoa, slug, domínio, conta de provedor, bucket ou IP. Use os
  marcadores `<cliente>`, `<conta>`, `<slug>` e `<dominio>`, também no nome do arquivo.
- O detalhe real de cada cliente fica em `docs/clientes/<cliente>/`, fora do snapshot. O doc público aponta para
  `docs/clientes/<cliente>/<arquivo>.md` com o marcador, nunca com o nome.
- Prompt listado em `publicacao/prompts_publicos.txt` segue a mesma regra.
- Arquivo público fora de `docs/` e do `CHANGELOG.md` não cita documento que fica fora do snapshot (todo
  documento de `docs/` listado em `publicacao/exclusoes.txt`): no lugar do caminho, escreva o porquê e o item do painel.
  O exportador conta a citação como achado, e `tests/scripts/test_exportar_publicacao.py` tem a guarda; em `docs/`
  e no `CHANGELOG.md` ela é registro histórico e sai só como aviso (itens 19.137 e 19.158). A própria
  `publicacao/exclusoes.txt` e o ponteiro `docs/clientes/<cliente>/` com marcador não contam como citação.
- A lista de padrões proibidos é privada (`<qion-operacao>/publicacao/padroes_proibidos.txt`). Nunca copie um
  padrão dela para este repositório, commit, PR ou relatório.
- Verificador: `scripts/exportar_publicacao.py --verificar`, fora de `check_conformance.py` porque depende da lista
  privada e leva cerca de 40 s no Windows. Não há hook de push: o snapshot público só sai pelo próprio exportador,
  que recusa padrão proibido, e a barreira diária do `qion-operacao` confere a `main`. Quando a execução cria
  ou altera arquivo público e o `qion-operacao` existe ao lado deste repositório (ou em `QION_OPERACAO_DIR`), rode
  `.venv/Scripts/python.exe scripts/exportar_publicacao.py --verificar` depois do último commit e antes do push
  (confere o `HEAD`; saída **0**). Sem o `qion-operacao`, registre no relatório final que a conferência não rodou.
  A barreira diária do `qion-operacao` continua como segunda linha.

---

## Ambiente da máquina de desenvolvimento

As regras do ambiente de desenvolvimento (lock órfão em `.git/index.lock` depois de leitura pela ponte da
Cowork, recusas do classificador de auto mode do Claude Code e fins de linha em disco no Git for Windows)
ficam em `C:\Dev\CLAUDE.md`, fora deste repositório. O Claude Code carrega esse arquivo antes deste em toda
sessão aberta em `C:\Dev` ou numa pasta abaixo dela (item 17.19). Sessão em outra máquina, como a revisão na
nuvem, não tem esse arquivo.

---

## Chamadas à API de provedor de nuvem (Vultr, DigitalOcean)

Decisão de Augusto (28/09/2026, item 19.16). Cada cliente tem a própria conta no provedor.

- Só pelos scripts versionados em `deploy/` (`prova_provisionamento_vultr.py`, `provisionar_cliente*.py`,
  `desprovisionar_cliente.py`, `listar_clientes_provedores.py`); nunca `curl`, `Invoke-RestMethod` ou
  `doctl` avulso que crie, altere ou destrua recurso.
- Leitura e planejamento (sem `--executar`) rodam sem aprovação.
- Toda execução que cria ou remove recurso: mostrar a Augusto o plano impresso pelo modo sem `--executar`
  (conta, região, plano, custo estimado, teto; na remoção, o que será removido) e esperar a aprovação
  explícita dele para aquela execução. A aprovação não vale para outra execução.
- Teto de custo por execução (`--teto-usd`). A prova destrói o que criou mesmo em falha; `RECURSO ÓRFÃO`
  na saída = avisar Augusto na hora.
- Credenciais só do cofre de operação (`qion-operacao`, sops+age), decifradas em memória pelos scripts;
  nunca em variável de ambiente permanente, arquivo em claro, log ou saída.
- Access Control por IP da API key desligado (IP dinâmico), compensado por chave de escopo mínimo por
  conta de cliente.

---

## Arquivos Críticos — não modificar sem instrução explícita

- `app/database.py` — gerenciamento de conexão e migrations
- `app/sync/paths_frozen.py` — resolução de caminhos de dados
- `app/whatsapp/dispatcher.py` — worker assíncrono de fila
