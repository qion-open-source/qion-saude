# Testes de carga — k6 (Fase 5)

> Fase 5 do plano de auditoria de performance (D5). **Nunca rodar contra produção** —
> `K6_BASE_URL` é obrigatória em todo cenário, sem fallback para `app.qion.site`.

## Instalar k6

```bash
# Windows (winget)
winget install k6.k6
# Linux/WSL
curl https://dl.k6.io/key.gpg | sudo gpg --dearmor -o /usr/share/keyrings/k6-archive-keyring.gpg
echo "deb [signed-by=/usr/share/keyrings/k6-archive-keyring.gpg] https://dl.k6.io/deb stable main" | sudo tee /etc/apt/sources.list.d/k6.list
sudo apt update && sudo apt install k6
```

## Variáveis de ambiente

| Variável | Obrigatória em | Descrição |
|---|---|---|
| `K6_BASE_URL` | todos | URL do ambiente de **staging** (nunca produção) |
| `K6_USER` / `K6_PASS` | `navegacao.js`, `escrita_concorrente.js`, `pdf_concorrente.js`, `stress.js` | credenciais de um usuário sintético de staging |
| `K6_PACIENTE_ID` | `escrita_concorrente.js` | id de um paciente sintético existente (default `1`) |
| `K6_DOCUMENTO_ID` | `pdf_concorrente.js` | id de um documento **finalizado ou assinado** em staging |

## Cenários

| Script | O que valida | Critério |
|---|---|---|
| `navegacao.js` | Leitura pesada (agenda/listagens), 15 VUs/10min | p95 < 400ms, 0 falhas |
| `escrita_concorrente.js` | Criação de agendamentos, 10 VUs | zero `database is locked` (Fase 1) |
| `pdf_concorrente.js` | 2 VUs gerando PDF + 5 navegando | p95 de navegação degrada ≤20% (Fase 2) |
| `login_burst.js` | 30 tentativas/min de login | 429 via edge Cloudflare (Fase 4) / sem derrubar o origin (bcrypt em threadpool, Fase 2) |
| `stress.js` | Ponto de saturação (5→100 VUs) | só relatório — sem threshold |

## Rodar

```bash
export K6_BASE_URL=https://staging.qion.site
export K6_USER=teste@staging.qion.site
export K6_PASS='senha-de-staging'

k6 run navegacao.js
k6 run escrita_concorrente.js
k6 run --env K6_DOCUMENTO_ID=42 pdf_concorrente.js
k6 run login_burst.js
k6 run stress.js
```

Detalhes de provisionamento de staging, ordem de execução recomendada e coleta de
resultados: `docs/runbook_loadtest.md`.

## Validação de sintaxe sem k6 instalado

Se k6 não estiver disponível no ambiente (ex.: sessão de desenvolvimento sem instalação
local), validar por revisão estática: os módulos usam apenas `k6/http` e `k6` (`check`,
`sleep`), sem dependências externas — qualquer erro de sintaxe JS aparece já no `import`.
Com k6 instalado, `k6 inspect <arquivo>.js` valida `options` sem executar o teste.
