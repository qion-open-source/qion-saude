# Runbook — Semear `app.qion.site` com Dados Fictícios (Faker)

> Reexecutável, no mesmo espírito operacional de `docs/runbook_restore_backup.md` e
> `docs/runbook_validacao_operacional_performance.md`. `app.qion.site` é, por decisão
> explícita de Augusto (2026-08-14, ver o objetivo no topo de `docs/runbook_deploy_producao_beta.md`), ambiente de
> teste em produção permanente — o banco pode ser resetado e semeado quantas vezes forem
> necessárias, nunca é a instância real de um cliente. Este runbook gera um pacote de dados
> fictícios (`scripts/gerar_pacote_seed_faker.py`, Faker `pt_BR`) e o implanta via o pipeline
> já validado de Migração Técnica (`scripts/implantacao.py` — ver
> `docs/especificacao_rotinas_importacao.md` §4 e `docs/relatorio_validacao_implantacao.md`).

## Tabela de risco

| Passo | Tipo | Observação |
|---|---|---|
| 1 (backup) | Seguro | Só leitura do banco atual, gera cópia |
| 2 (gerar pacote) | Seguro | Roda localmente, não toca `app.qion.site` |
| 3 (dry-run) | Seguro | Não escreve no banco |
| 4 (mitigação D1) | Obrigatório | Ver §5 — nunca pular esta checagem, mesmo que uma execução anterior tenha confirmado "sem WhatsApp ativo" |
| 5 (`--executar`) | Escreve dados | Precedido de backup (passo 1) + dry-run limpo (passo 3), com rollback automático em erro |
| 6 (checagem `mensagem_fila`) | Obrigatório | Rede de segurança pós-carga, mesmo com D1 mitigado |
| 8 (validação manual) | Seguro | Só leitura via UI |
| 9 (reset para nova rodada) | Destrutivo | Referencia `docs/archive/prompt_reset_producao_uso_real.md` — não é executado por este runbook |

## Pré-requisitos

- Chave SSH `~/.ssh/qion_deploy`, acesso `root@$IP_ORIGEM` (IP do droplet de origem — ver
  `docs/baseline_performance.md`; `app.qion.site` é proxied pelo Cloudflare, só 80/443
  expostos, então SSH usa o IP direto, não o domínio — mesma ressalva de
  `docs/runbook_validacao_operacional_performance.md` §1).
- Ambiente local com o venv do projeto ativo e `Faker`/`phonenumbers` instalados
  (`pip install -r requirements-dev.txt -r requirements.txt`).
- `docs/especificacao_rotinas_importacao.md` §4.5 e `app/services/implantacao/loader_agendamento_anexos.py`
  lidos, se for a primeira execução — o pacote gerado já respeita esses formatos, mas vale
  entender o que o pipeline valida antes de rodar `--executar` contra produção.

---

## Passo 1 — Backup manual (antes de tudo)

```bash
ssh -i ~/.ssh/qion_deploy root@$IP_ORIGEM "cd / && sudo -u qion /opt/qion/deploy/backup.sh"
```

Confirme que o backup foi criado em `/var/qion/backups/<data-de-hoje>/` (contém `qion.db` e,
se houver, `files/`) antes de prosseguir. Este passo é obrigatório mesmo em ambiente
descartável — é a forma mais barata de desfazer qualquer problema do lote de seed.

**Nota (achado real, 1ª execução em 2026-08-14):** `deploy/backup.sh` (e os demais scripts
de `deploy/*.sh`) estavam implantados em `app.qion.site` com terminadores de linha CRLF,
quebrando `set -euo pipefail` sob bash (`invalid option name`) — o backup diário via cron
também estava falhando silenciosamente. Causa: os arquivos foram copiados a partir de um
working tree Windows desatualizado (o blob git já era LF via `.gitattributes`, só o checkout
local estava obsoleto). Corrigido via `rm` + `git checkout --` dos arquivos localmente e
`scp` de reenvio ao droplet (backup dos originais quebrados preservado em
`/opt/qion/deploy/.crlf-bak-20260814/`). Se este passo falhar com o mesmo erro numa próxima
rodada, verifique `file /opt/qion/deploy/backup.sh` no droplet antes de investigar outra
causa.

---

## Passo 2 — Gerar o pacote de seed (local, não toca produção)

Descubra os usuários QiON ativos do alvo (necessário para `00_profissionais.csv` — o
pipeline não cria usuários, só mapeia para usuários já existentes e ativos, ver
`docs/especificacao_rotinas_importacao.md` §4.2):

```bash
ssh -i ~/.ssh/qion_deploy root@$IP_ORIGEM \
  "sqlite3 /var/qion/data/qion.db \"SELECT id, papel FROM usuarios WHERE ativo = 1;\""
```

Gere o pacote localmente, um `--usuario-id-qion` por linha retornada acima (decisão D2 —
volume configurável; default já reaproveita a escala validada em
`docs/relatorio_validacao_implantacao.md`, ~900 pessoas):

```bash
python scripts/gerar_pacote_seed_faker.py \
  --saida ./pacote_seed_app_qion_site \
  --usuario-id-qion 1 \
  --pessoas 900 \
  --pct-agendamentos-futuros 5 \
  --teto-agendamentos-futuros 20 \
  --seed 42
```

Para uma rodada de stress futura (escalar 5×, por exemplo), basta aumentar `--pessoas` —
as demais entidades escalam proporcionalmente (D2); `--teto-agendamentos-futuros` continua
limitando o volume de agendamentos futuros independentemente da escala (D3).

---

## Passo 3 — `--dry-run` e conferência do relatório

Transfira o pacote para o droplet e rode o dry-run **antes de qualquer `--executar`**:

```bash
scp -i ~/.ssh/qion_deploy -r ./pacote_seed_app_qion_site root@$IP_ORIGEM:/tmp/pacote_seed

ssh -i ~/.ssh/qion_deploy root@$IP_ORIGEM \
  "cd /opt/qion && sudo -u qion QUION_DATA_DIR=/var/qion/data ./venv/bin/python scripts/implantacao.py --pacote /tmp/pacote_seed --dry-run"
```

Critério de aceite (§5 do prompt de origem): **zero erros** no relatório. Avisos de
sobreposição de horário são esperados e aceitáveis (mesmo comportamento documentado em
`docs/relatorio_validacao_implantacao.md` §4). Se houver qualquer erro, **não prossiga** —
o gerador não deveria produzir pacotes com erro; investigue antes de continuar (pode
indicar que `docs/especificacao_rotinas_importacao.md` mudou desde a última atualização do
gerador — sinalizar como divergência, não corrigir o loader por conta própria).

---

## Passo 4 — Mitigação D1 (WhatsApp ativo) — obrigatório, sempre reconfirmar

**Nunca pule esta checagem, mesmo que uma execução anterior deste runbook tenha confirmado
"sem WhatsApp ativo"** — a configuração pode ter sido feita entre uma rodada e outra.

```bash
ssh -i ~/.ssh/qion_deploy root@$IP_ORIGEM \
  "sqlite3 /var/qion/data/qion.db \"SELECT c.usuario_id FROM usuario_whatsapp_config c JOIN usuarios u ON u.id = c.usuario_id WHERE u.papel = 'administrador' AND c.ativo = 1;\""
```

- **Vazio** → sem WhatsApp ativo; siga para o Passo 5 (o dispatcher não processaria a fila
  de qualquer forma, mas o passo 6 continua obrigatório como rede de segurança).
- **Uma linha retornada** → WhatsApp ativo. Pare o serviço antes de `--executar` (o
  pipeline roda standalone via `sqlite3`, não depende do serviço no ar —
  `app/whatsapp/dispatcher.py` só processa a fila com o serviço `qion` de pé):

```bash
ssh -i ~/.ssh/qion_deploy root@$IP_ORIGEM "systemctl stop qion"
```

---

## Passo 5 — `--executar`

```bash
ssh -i ~/.ssh/qion_deploy root@$IP_ORIGEM \
  "cd /opt/qion && sudo -u qion QUION_DATA_DIR=/var/qion/data ./venv/bin/python scripts/implantacao.py --pacote /tmp/pacote_seed --executar"
```

O pipeline faz backup físico próprio antes de gravar (além do Passo 1), exige o dry-run
limpo do mesmo pacote (hash) e reverte tudo automaticamente em caso de erro — ver
`docs/especificacao_rotinas_importacao.md` §5. Confirme no log final: `0 erro(s)` e a
contagem de `mensagens_enfileiradas` na etapa `agendamentos`. Só o lembrete é criado (sem a
confirmação, desde 10/11/2026), e só quando a instância tem um modelo de mensagem aprovado para a
finalidade `lembrete_consulta`; sem modelo, a contagem é 0 e o log só mostra um aviso
(`enfileirar_mensagem` em `app/repositories/atendimento.py`). Com modelo, é um lembrete por agendamento futuro com
`status` `agendado` ou `confirmado`.

---

## Passo 6 — Checagem/cancelamento de `mensagem_fila` pendente (obrigatório)

Mesmo com D1 mitigado, confira o que ficou pendente antes de reiniciar o serviço:

```bash
ssh -i ~/.ssh/qion_deploy root@$IP_ORIGEM \
  "sqlite3 /var/qion/data/qion.db \"SELECT id, pessoa_id, tipo, agendado_para FROM mensagem_fila WHERE status = 'pendente';\""
```

Se houver entradas indesejadas geradas pelo seed (não deveria haver, dado D3, mas é a rede
de segurança), cancele cada uma **antes** de subir o serviço:

```bash
ssh -i ~/.ssh/qion_deploy root@$IP_ORIGEM \
  "cd /opt/qion && sudo -u qion QUION_DATA_DIR=/var/qion/data ./venv/bin/python -c \"
from app.database import get_connection
from app.services import mensageria
conn = get_connection()
mensageria.cancelar(<ID>, conn)
conn.close()
\""
```

Repita para cada `<ID>` pendente indesejado (`cancelar` em `app/services/mensageria.py`).

---

## Passo 7 — Subir o serviço

```bash
ssh -i ~/.ssh/qion_deploy root@$IP_ORIGEM "systemctl start qion && systemctl status qion --no-pager | head -5"
```

---

## Passo 8 — Checklist de validação manual (paginação/busca/performance)

Percorra as listas gerenciáveis afetadas pelo volume novo (padrão de paginação/busca em
`docs/especificacao_crud_lista_gerenciavel.md`; navegação por âncora em
`docs/design_system.md` § Navegação por âncora e destaque de linha):

- [ ] `/pacientes/` — paginação avança, busca por nome/CPF retorna resultado esperado.
- [ ] `/atendimento/` — agenda carrega, filtro por status funciona, um agendamento futuro
      abre corretamente.
- [ ] `/prontuarios/` (via ficha do paciente) — lista pagina sem erro em paciente com muitos
      registros.
- [ ] `/documentos/` — listagem pagina, busca por título funciona.
- [ ] `/servicos/` — listagem com o volume novo de códigos gerados.
- [ ] Um anexo de agendamento (`.txt` fictício) abre/baixa corretamente pela UI.
- [ ] `/dashboard` — sem erro 5xx com o volume novo.

**Nota:** este checklist exige sessão autenticada (login real) e por isso não é
executável por SSH/curl anônimo — o agente que rodar este runbook sem credenciais de login
só consegue confirmar a parte não-interativa (códigos HTTP de redirecionamento sem 5xx,
integridade do banco, arquivos físicos presentes); a navegação clicando na UI fica para
Augusto ou para quem tiver a senha do administrador de teste.

Reaproveite `docs/runbook_validacao_operacional_performance.md` para medir latência
(itens 1, 3, 5 — seguros; 4 e 6 liberados contra `app.qion.site`, ver tabela §1 daquele
runbook) se o objetivo da rodada for também validar performance, não só UI/UX.

---

## Passo 9 — Resetar para a próxima rodada

`app.qion.site` pode ser resetado e semeado novamente a qualquer momento (seção 0 do prompt
de origem). Duas opções:

- **Nova carga sobre a base atual:** gere um novo pacote (Passo 2, `--seed` diferente ou
  `--pessoas` maior para stress) e repita este runbook — o pipeline bloqueia reexecução do
  **mesmo** pacote (mesmo hash), não de pacotes novos.
- **Wipe completo antes de nova carga:** siga
  `docs/archive/prompt_reset_producao_uso_real.md` (runbook de reset já existente) até o
  ponto em que o banco fica vazio, **sem** completar o Lote 6 daquele prompt (cadastro do
  administrador real) — esta instância nunca deve receber um administrador "real" enquanto
  for ambiente de teste. Depois, rode este runbook a partir do Passo 2 com o novo
  `usuario_id_qion` do administrador de teste recém-recriado.

---

## Histórico de execuções

Registrar cada rodada nesta tabela, mais recente no topo.

| Data | `--pessoas` | Resultado resumido | Executor |
|---|---|---|---|
| 2026-08-14 | 900 | Passos 1-7 completos. Backup manual OK (após corrigir bug de CRLF em `deploy/*.sh`, ver nota do Passo 1). Dry-run e `--executar`: 0 erros, 748 avisos (sobreposição histórica), `mensagens_enfileiradas=0`. D1 reconfirmado **ativo** (mudou desde a manhã do mesmo dia) — serviço parado antes de `--executar` e religado depois. `mensagem_fila` pendente: vazia. `PRAGMA integrity_check`: ok; `foreign_key_check`: 0 violações. Contagens pós-carga: pessoas 910, agendamentos 9.482, documentos 1.254, `implantacao_mapa` 19.295. Passo 8: só a parte não-interativa validada (HTTP sem 5xx, 606 anexos físicos no disco) — checklist de UI autenticada pendente, sem credenciais de login disponíveis. | Claude Code |
