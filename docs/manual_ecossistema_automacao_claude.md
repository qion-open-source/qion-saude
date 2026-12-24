# Manual — Ecossistema de automação do Claude Code no QiON

> **Natureza deste arquivo:** Manual/guia de referência (§2.12 de
> `docs/protocolo_editorial_documentacao.md`) — catálogo por ponteiro dos componentes que automatizam
> o trabalho do Claude Code neste repositório. **Não** é padrão canônico (não tem verificador) e não
> repete regra nenhuma: cada linha aponta para o arquivo que implementa o componente e para o
> documento que o define. Origem: §R7.3 de `docs/relatorio_mapeamento_ecossistema_automacao_claude.md`,
> criado como Manual (e não Protocolo) por decisão de Augusto em 2026-09-23.

## Componentes

| Componente | Tipo | Onde mora | Como é invocado | Documento que referencia | Runtime |
|---|---|---|---|---|---|
| Índice de regras no início da sessão | hook `SessionStart` | `.claude/settings.json` → `scripts/claude_session_start_indice_hook.py` | automático em `startup\|resume\|clear\|compact`; falha aberta (nunca bloqueia) | `docs/padroes_canonicos.md` §3a | Claude Code |
| Gate de conformidade por edição | hook `PostToolUse` | `.claude/settings.json` → `scripts/claude_conformance_hook.py` | automático após `Edit\|Write\|MultiEdit`; roda só o(s) verificador(es) do domínio do arquivo editado; sai 2 com violação | `docs/padroes_canonicos.md` §2 (camada 2), §3a | Claude Code |
| Gate de conformidade no encerramento | hook `Stop` | `.claude/settings.json` → `scripts/claude_conformance_hook.py --stop` | automático antes de encerrar o turno; roda a suíte completa; sai 2 com violação no 1º disparo e, na reentrada (`stop_hook_active`), libera com aviso ao usuário e deixa o gate ao pre-commit; avisa sem bloquear prompt `docs/prompt_*.md` não rastreado | `docs/padroes_canonicos.md` §2 (camada 2), §3a | Claude Code |
| Amarrador de conformidade | script de suporte | `scripts/check_conformance.py` | chamado pelos hooks acima, pelo `.githooks/pre-commit` e manualmente (`--only <domínio>`); os verificadores de domínio que ele executa estão em `docs/padroes_canonicos.md` §1 | `docs/padroes_canonicos.md` §1, §2, §3c; `CLAUDE.md` (regras de ouro) | Claude Code, git, manual |
| Gate de commit | hook git | `.githooks/pre-commit` → `scripts/check_conformance.py --quiet` | automático no `git commit`, com `core.hooksPath` apontando para `.githooks` | `docs/padroes_canonicos.md` §2 (camada 3), §3b | git (qualquer autor) |
| Gerador do índice de regras | script de suporte | `scripts/gerar_indice_regras.py` | chamado pelo hook `SessionStart`; também avulso | `docs/padroes_canonicos.md` §3a | Claude Code, manual |
| Frescor da memória do Claude Code | script de suporte (consultivo, sempre `exit 0`) | `scripts/check_claude_memory_freshness.py` | manual, no Passo 8.3 de `docs/prompt_governanca_versao.md` | `docs/protocolo_revisao_memoria_claude_code.md` § Quando revisar | manual |
| Veracidade das pendências na memória | script de suporte (consultivo, sempre `exit 0`) | `scripts/check_claude_memory_pendencias.py` | manual, no Passo 8.3 de `docs/prompt_governanca_versao.md` | `docs/protocolo_revisao_memoria_claude_code.md` § Quando revisar | manual |
| `qion-correcao-conformidade` | skill | `.claude/skills/qion-correcao-conformidade/SKILL.md` | automática por descrição ou manual (`/qion-correcao-conformidade <código>`) | `docs/padroes_canonicos.md` §11 (nota de manutenção) | Claude Code |
| `qion-varredura-reincidencia` | subagente somente-leitura | `.claude/agents/qion-varredura-reincidencia.md` | delegado pela skill acima (Fase 3.2) ou por pedido explícito | `docs/padroes_canonicos.md` §11 (nota de manutenção), §3.5 | Claude Code |

## Fora do repositório

- Skills de conta do usuário existem e aparecem também na lista de skills do Claude Code. As de
  prefixo `qion-` cuja descrição começa com "Só para a Cowork" não se aplicam ao Claude Code e não
  devem ser invocadas por ele.
- A memória do Claude Code deste projeto fica sob `%USERPROFILE%\.claude` (caminho exato em
  `docs/protocolo_revisao_memoria_claude_code.md` § Onde a memória vive), fora do git.
- `.claude/settings.local.json` é gitignorado e específico da máquina; não faz parte deste catálogo.

## Manutenção

Ao criar, remover ou renomear skill, subagente, hook ou script de suporte do ecossistema, atualize
este manual no mesmo commit.
