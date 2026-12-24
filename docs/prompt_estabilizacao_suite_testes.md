# Prompt para Estabilização e Aceleração da Suíte de Testes do QiON

## INÍCIO DO PROMPT

**Gate de execução:** Não escreva código antes de (1) ler os arquivos de referência abaixo, (2) apresentar plano por lotes e (3) obter aprovação.

---

## Contexto

A execução da suíte completa (`pytest`) apresenta demora excessiva e travamentos, inviabilizando o padrão do projeto de rodar a suíte inteira na consolidação de cada lote de programação. A investigação abaixo foi feita sobre o código real e cada achado deve ser confirmado antes da implementação.

## Arquivos de referência (leia primeiro)

- `tests/conftest.py` — fixtures `db_conn`, `db_conn_wal`, `db_conn_com_dados`, `client`, `client_autenticado`, helper `criar_usuario_com_papel`
- `app/main.py` — `lifespan` (linhas ~60–105) e `_verificar_icp_startup`
- `app/whatsapp/dispatcher.py` — **arquivo crítico, NÃO modificar** (apenas ler para entender o comportamento no startup)
- `app/whatsapp/templates_sync.py` — `iniciar_loop_sincronizacao`
- `app/settings.py` — carregamento do `.env` e variáveis `QUION_*`
- `app/database.py` — **arquivo crítico, NÃO modificar** (`DB_PATH`, `get_connection`, `run_migrations`)
- `pytest.ini` — configuração atual (apenas `asyncio_mode = auto` e `testpaths = tests`)
- `requirements.txt` — dependências de teste atuais (`pytest`, `pytest-asyncio`)

## Diagnóstico (estado atual já verificado — confirmar antes de implementar)

Volume: **109 arquivos de teste, ~1.622 funções de teste** (~20,7 mil linhas). Quatro causas-raiz identificadas, em ordem de gravidade:

### C1 — Testes de router inicializam o lifespan REAL da aplicação (causa dos travamentos)

As fixtures `client` e `client_autenticado` usam `with TestClient(app)`, o que dispara o `lifespan` completo de `app/main.py` a cada teste. **~409 funções de teste** usam essas fixtures. A cada boot:

1. `run_migrations()` abre conexão com o **banco real** (`.env` define `QUION_DATA_DIR=C:\Dev\qion\data` → `data/qion.db`, ~19 MB) e executa `PRAGMA journal_mode = WAL`. Se outro processo (servidor dev, outro teste, ferramenta) segurar lock, a chamada bloqueia → **travamento**.
2. `_verificar_icp_startup()` carrega e parseia o bundle PEM ICP-Brasil (~428 KB) a cada boot.
3. Quatro loops asyncio são iniciados: `iniciar_dispatcher`, `iniciar_loop_sincronizacao`, `iniciar_scheduler`, `iniciar_purge_loop`. O dispatcher executa **imediatamente** um `UPDATE mensagem_fila ... COMMIT` no banco real e roda `_ciclo()` antes do primeiro sleep; `templates_sync` executa `sincronizar()` **imediatamente** (chamada de rede à API Meta, sem controle de timeout do pytest).

**Riscos além da performance:** (a) se houver config WhatsApp ativa e mensagens pendentes no banco real, **rodar a suíte pode disparar envio real de mensagens a pacientes**; (b) os testes escrevem no banco real de desenvolvimento; (c) contenção de lock WAL entre os 409 boots e os loops concorrentes explica os travamentos intermitentes (ver `lock_audit.jsonl` na raiz).

Observação: apenas o `get_db` é sobreposto via `dependency_overrides` — o lifespan e os loops usam `app.database.get_connection()` diretamente, ignorando o override.

### C2 — 54 migrations executadas por teste (custo dominante do tempo total)

`db_conn` é function-scoped e roda `_run_migrations_in_memory` (54 arquivos SQL) a cada teste. **Medido: ~1,1 s por execução.** No pior caso (~1.600 testes usando a fixture direta ou indiretamente), só as migrations custam ~25–30 minutos de suíte.

### C3 — bcrypt com custo de produção nos testes

`bcrypt.hashpw(b"senha123", bcrypt.gensalt())` — **medido: ~0,44 s por hash** — é executado em `db_conn_com_dados` (1× por teste) e em cada chamada a `criar_usuario_com_papel`. Centenas de execuções somam minutos.

### C4 — Ausência de guarda-corpos no pytest

`pytest.ini` não define timeout (um teste travado congela a suíte inteira em silêncio), não há paralelização e não há marcadores separando testes de integração (`tests/integration/`) dos unitários.

## Decisões (a confirmar — recomendação = default)

- **D1 — Isolamento do lifespan em testes.** *Recomendado:* criar flag `testing: bool = os.getenv("QUION_TESTING", "false").lower() == "true"` em `app/settings.py`; no `lifespan` de `app/main.py`, quando `settings.testing` for verdadeiro, **pular** `run_migrations()`, `_verificar_icp_startup()` e a criação das 4 tasks (e do tunnel). `tests/conftest.py` define `os.environ["QUION_TESTING"] = "true"` **antes** de qualquer import de `app.*`. Alternativa rejeitada: sobrepor `lifespan` no conftest — mais frágil e não protege execuções acidentais de teste contra o banco real.
- **D2 — Migrations 1× por sessão.** *Recomendado:* fixture session-scoped que roda as 54 migrations uma única vez em uma conexão-template `:memory:`; `db_conn` passa a criar sua conexão via `template.backup(conn_nova)` (API `sqlite3.Connection.backup`, in-memory → in-memory, ~milissegundos). Recriar `normalize` e `PRAGMA foreign_keys=ON` na conexão nova. `db_conn_wal` mantém migrations reais em arquivo (testa journal_mode — poucos testes, custo aceitável).
- **D3 — Dependências de teste novas.** *Recomendado:* adicionar `pytest-timeout` (timeout global de 30 s por teste em `pytest.ini`, converte travamento em falha diagnosticável) e marcador `integration` registrado para `tests/integration/`. `pytest-xdist` (`-n auto`) fica como segunda fase opcional, viável após D1/D2 porque cada teste passa a ter banco em memória independente — confirmar se deseja incluí-lo já neste lote.

## Plano de execução em lotes

**Lote 1 — Isolamento (elimina travamentos e risco de efeitos no banco real):**
implementar D1. Critério: nenhum teste abre `data/qion.db` nem inicia loops WhatsApp; suíte não faz nenhuma chamada de rede.

**Lote 2 — Performance de fixtures:**
implementar D2; substituir o hash bcrypt por constante pré-computada no topo do `conftest.py` (um único `bcrypt.hashpw` com `gensalt(rounds=4)` por sessão, reutilizado em `db_conn_com_dados` e `criar_usuario_com_papel`). Testes que **verificam** senha continuam válidos pois `bcrypt.checkpw` independe do custo do salt — confirmar caso algum teste asserte custo do hash.

**Lote 3 — Guarda-corpos:**
implementar D3 (`pytest-timeout` + `timeout = 30` no `pytest.ini`; marcador `integration`; opcionalmente `pytest-xdist`). Documentar no `README.md`/`CLAUDE.md` o comando de consolidação.

**Lote 4 — Validação e medição:**
rodar a suíte completa 2× medindo duração total (`pytest --durations=25`); comparar com baseline; confirmar zero acesso ao banco real (ex.: renomear temporariamente `data/qion.db` em cópia de trabalho ou monitorar via mtime antes/depois).

## Testes (pytest)

- Novo teste garantindo que, com `QUION_TESTING=true`, o lifespan não inicia tasks nem chama `run_migrations` (mock/spy).
- Suíte existente permanece 100% verde — nenhuma alteração de comportamento de produção além do desvio condicional do lifespan.

## Critérios de aceite

- [ ] Suíte completa executa sem travamentos, do início ao fim, de forma determinística.
- [ ] Nenhum teste lê ou escreve em `data/qion.db`; nenhuma chamada de rede durante a suíte.
- [ ] Tempo total da suíte reduzido drasticamente (alvo: ordem de poucos minutos; baseline medido no Lote 4).
- [ ] `pytest` verde + `python scripts/check_conformance.py` com saída **0** ao fim de cada lote.
- [ ] `app/database.py`, `app/whatsapp/dispatcher.py` e `app/sync/paths_frozen.py` intocados.
- [ ] Comportamento de produção preservado: com `QUION_TESTING` ausente/false, lifespan idêntico ao atual.

## Guardrails

- Escopo mínimo: nada de refatoração oportunista em testes existentes; apenas `conftest.py`, `settings.py`, `main.py` (desvio condicional), `pytest.ini`, `requirements.txt` e docs.
- Preservar contratos não citados (fixtures continuam com os mesmos nomes e semântica).
- Em ambiguidade real, pergunte antes de decidir.
- Nunca expor segredos do `.env` em logs ou testes.
- Commits convencionais: `fix(tests): ...`, `chore(tests): ...`.

## FIM DO PROMPT
