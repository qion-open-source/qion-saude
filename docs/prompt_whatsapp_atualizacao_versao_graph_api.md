# Prompt para Atualizar a Versão da Graph API (Meta) no Módulo WhatsApp do QiON

## INÍCIO DO PROMPT

> **Gate de execução:** Não escreva código antes de (1) ler todos os arquivos de referência listados abaixo, (2) apresentar o plano de execução e (3) obter aprovação explícita.

---

## Contexto e Objetivo

`app/whatsapp/api_client.py` (linha 12) fixa a versão da Graph API do Meta usada por toda comunicação com a Cloud API do WhatsApp (envio de mensagem de texto, envio de template, upload de mídia, listagem de templates, verificação de número):

```python
_BASE_URL = "https://graph.facebook.com/v19.0"
```

Essa é a **única ocorrência** deste valor no projeto (fora de documentação) — as seis funções do módulo (`enviar_mensagem_texto`, `enviar_template`, `fazer_upload_midia`, `listar_templates`, `verificar_numero`, e o cliente HTTP interno `_get_client()`) dependem dela via `base_url` do `httpx.AsyncClient`.

`v19.0` foi lançada pela Meta em janeiro/2024 (achado do `docs/parecer_tecnico_whatsapp_implantacao_multicliente.md`, item 1.7, registrado em 2026-07-10). A Meta mantém cada versão da Graph API ativa por aproximadamente 2 anos a partir do lançamento — em 22/07/2026 (data deste prompt), `v19.0` já ultrapassou essa janela e corre risco real de descontinuação, o que quebraria silenciosamente toda a integração WhatsApp em produção (envio de mensagens, templates, mídia) sem aviso prévio no código. Esta correção foi apontada durante a orientação de implantação do WhatsApp Business para um novo cliente e registrada como pendência de manutenção: não bloqueia aquele cliente especificamente, mas é risco de descontinuação para toda a base instalada (cliente clássico `app.qion.site` + todos os clientes multicliente).

**Objetivo deste prompt:** atualizar `_BASE_URL` para a versão estável vigente da Graph API, confirmada nas fontes oficiais no momento da execução — e reduzir a chance de esta dívida se repetir silenciosamente, com um teste de regressão simples.

**Stack inegociável:** Python 3.12+, `httpx`. Este prompt altera apenas `app/whatsapp/api_client.py` e adiciona um teste em `tests/whatsapp/`. Não é mudança de schema, não requer migration.

**Fora de escopo (tratar separadamente, não neste prompt):** bump de versão do QiON (`version.txt`, `CHANGELOG.md`, tag, push, deploy) segue o protocolo já canônico em `docs/prompt_governanca_versao.md` — não duplicar aqui. Este prompt entrega apenas a mudança de código e o teste; a release em si (se/quando decidida) é execução separada desse outro protocolo.

---

## Arquivos de Referência (leia primeiro, nesta ordem)

- `app/whatsapp/api_client.py` — linha 12 (`_BASE_URL`): valor a atualizar; linhas 16-23 (`_get_client()`): consumidor único da constante, via `httpx.AsyncClient(base_url=_BASE_URL, ...)`.
- `docs/parecer_tecnico_whatsapp_implantacao_multicliente.md` — item 1.7 (Achado 4): evidência original do problema (versão desatualizada, janela de ~2 anos de vida útil por versão).
- `tests/whatsapp/test_dispatcher.py` (linhas 158, 182, 223, 247, 276) e `tests/test_lifespan.py` (linhas 30, 59): confirmam que os testes existentes fazem mock direto das funções de `api_client` (ex.: `enviar_mensagem_texto`) ou do módulo inteiro — nenhum teste hoje depende do valor literal de `_BASE_URL`; a mudança não deve quebrar nenhum teste existente.

---

## Diagnóstico (evidência já levantada — não repetir a investigação)

- `_BASE_URL = "https://graph.facebook.com/v19.0"` é a única linha do projeto (fora de `docs/`) que referencia uma versão de Graph API — confirmado por busca textual em todo o repositório (`v19\.0|graph\.facebook\.com|_BASE_URL`), sem outras ocorrências em código.
- Nenhum teste faz asserção sobre o valor de `_BASE_URL` ou sobre a URL completa das chamadas — os mocks interceptam as funções de mais alto nível (`api_client.enviar_mensagem_texto` etc.), então a troca do valor da constante não quebra a suíte existente.
- Pesquisa realizada em 22/07/2026 aponta `v21.0` como a versão estável mais recentemente confirmada — **mas este dado pode estar defasado no momento em que este prompt for executado**, já que a Meta lança novas versões periodicamente e o hiato entre esta pesquisa e a execução é desconhecido. Não assumir `v21.0` sem reconfirmar (ver D1).

---

## Decisões a confirmar

**D1 — Qual versão fixar.** Não é uma escolha de negócio, é um dado factual a verificar no momento da execução: antes de editar o código, confirmar via fontes oficiais da Meta (ex.: `developers.facebook.com/docs/graph-api/guides/versioning` e a referência da WhatsApp Cloud API) qual é a versão estável mais recente disponível **na data em que este prompt for executado** — não usar `v21.0` (achado desta pesquisa, 22/07/2026) sem reconfirmar. Recomendação: adotar a versão estável mais recente confirmada nessa checagem, evitando escolher uma versão já próxima do fim da própria janela de suporte só para "ficar um passo à frente" da atual.

**D2 — Extrair o número de versão para uma constante nomeada separada.** Recomendação (default: sim) — substituir a linha única por duas constantes:

```python
_GRAPH_API_VERSION = "vXX.0"  # confirmar conforme D1
_BASE_URL = f"https://graph.facebook.com/{_GRAPH_API_VERSION}"
```

isolando o número de versão em um ponto nomeado e fácil de localizar (`grep _GRAPH_API_VERSION`) na próxima atualização — mesmo arquivo, sem novo módulo, sem mudança de comportamento em nenhuma chamada. Esta dívida ficou parada por mais de dez dias sem ninguém notar (achado registrado em 10/07, ainda não corrigido em 22/07); um ponto nomeado reduz a chance de repetição, mas não resolve sozinho — ver D3.
Alternativa de menor escopo, caso prefira não introduzir a constante: apenas trocar o literal da versão dentro da string existente, mantendo `_BASE_URL` como está. Ambas resolvem o bug atual.

**D3 — Teste de regressão para evitar recorrência silenciosa.** Recomendação (default: sim): adicionar um teste unitário simples que falha se `_BASE_URL`/`_GRAPH_API_VERSION` referenciar `v19.0` — funciona como lembrete ativo da suíte para revisar a versão periodicamente; não é verificação de rede, não chama a Meta, é apenas uma trava testável sobre o valor da constante.

---

## Plano de Execução

Lote único — mudança pequena, isolada e sem impacto de schema:

1. **Confirmar a versão-alvo (D1).** Consultar as fontes oficiais da Meta no momento da execução para determinar a versão estável vigente da Graph API. Registrar a versão encontrada e a fonte consultada no resumo apresentado antes do commit.
2. **Atualizar `app/whatsapp/api_client.py`** conforme D1 e D2: trocar `_BASE_URL` (linha 12) para a versão confirmada, extraindo `_GRAPH_API_VERSION` como constante separada se D2 for aprovada como recomendada.
3. **Adicionar teste de regressão** (D3) — novo arquivo `tests/whatsapp/test_api_client.py` (não existe hoje; confirmar antes de criar).
4. Rodar `pytest tests/ -q --tb=short` (suíte completa) e `python scripts/check_conformance.py` — confirmar saída 0 neste último, embora a mudança não toque UI/JS/HTML/backend com regras BR* (é um valor de configuração Python puro).

Sem alterações em `app/routers/whatsapp.py`, `app/services/whatsapp_config.py`, `app/repositories/whatsapp_config.py`, templates ou JS — mudança cirúrgica, isolada em `api_client.py` + teste novo.

---

## Testes

Novo arquivo `tests/whatsapp/test_api_client.py`:

- Importar `app.whatsapp.api_client` e verificar que `_BASE_URL` (ou `_GRAPH_API_VERSION`, conforme D2) **não** é mais `"v19.0"`.
- Verificar que o valor segue o formato esperado (`vNN.0`, `N` inteiro) — proteção simples contra erro de digitação na string.
- Sem chamada de rede real, sem mocks de `httpx` — verificação estática do valor da constante, roda em milissegundos.

Rodar `pytest tests/ -x -q` (suíte inteira, não só o arquivo novo) e `python scripts/check_conformance.py` ao final, conforme os Padrões Canônicos de Testes do projeto (isolamento total do ambiente real, sem chamada de rede, sem `time.sleep` — este teste já nasce conforme, por não depender de nada disso).

---

## Critérios de Aceite

- [ ] Versão-alvo confirmada nas fontes oficiais da Meta na data de execução (D1), não assumida da pesquisa deste prompt sem reconfirmar
- [ ] `_BASE_URL` em `app/whatsapp/api_client.py` atualizado para a versão confirmada
- [ ] Se D2 aprovada: `_GRAPH_API_VERSION` extraída como constante nomeada separada
- [ ] Novo teste `tests/whatsapp/test_api_client.py` cobrindo D3 (versão não é mais v19.0 + formato válido)
- [ ] `pytest` verde (suíte completa, não só o novo teste)
- [ ] `python scripts/check_conformance.py` retorna 0
- [ ] Nenhum outro arquivo além de `app/whatsapp/api_client.py` e o teste novo foi alterado
- [ ] Bump de versão/CHANGELOG **não** executado por este prompt — fica para execução separada de `docs/prompt_governanca_versao.md`, quando decidido

---

## Guardrails

- **Escopo mínimo:** não tocar em `app/routers/whatsapp.py`, `services/whatsapp_config.py`, `repositories/whatsapp_config.py`, templates, JS ou qualquer outro módulo — a mudança é isolada em `api_client.py` + teste novo.
- **Não misturar com release:** não editar `version.txt`, `CHANGELOG.md`, `setup.iss` ou `README.md` — esse fluxo pertence exclusivamente a `docs/prompt_governanca_versao.md`, executado depois, como decisão separada.
- **Não reintroduzir configuração via variável de ambiente:** a versão da Graph API é constante de código, não configuração de cliente — não criar `QUION_WAPP_GRAPH_API_VERSION` nem equivalente; isso contrariaria a decisão já tomada de mover config WhatsApp para o banco (v1.25.0) e adicionaria superfície de configuração desnecessária para um valor igual em todas as instâncias.
- **Não confirmar D1 de memória:** verificar as fontes oficiais no momento da execução, mesmo que este prompt sugira `v21.0` como referência da pesquisa de 22/07/2026 — o hiato entre a redação e a execução deste prompt pode tornar esse valor obsoleto.
- **Em ambiguidade real, pergunte antes de decidir.**
- **Nunca expor segredos** — esta mudança não toca tokens nem credenciais, apenas a URL base pública da API.
- **Commit convencional:** `fix(whatsapp): atualizar versão da Graph API do Meta em api_client.py`.

## FIM DO PROMPT
