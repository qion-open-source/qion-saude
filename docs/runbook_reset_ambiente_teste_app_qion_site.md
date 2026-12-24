# Runbook para Reset Completo do Ambiente de Teste em Produção (`app.qion.site`)

> **Revisão 2 (2026-09-03).** Corrige 6 divergências encontradas na execução de 2026-09-03 da
> Revisão 1 (2026-08-31) + incorpora um terceiro diretório de arquivos que a Revisão 1 não
> cobria. Histórico de execuções ao final do documento.
>
> **Revisão 3 (2026-09-03).** A divergência de código do 3º diretório foi corrigida
> (`_PROJETO_DIR` → `pasta_quion()` em `app/services/documentos_pdf.py`, `documentos_icp.py`,
> `documentos.py` e `app/whatsapp/dispatcher.py` — ver
> `docs/archive/prompt_correcao_caminho_documentos_pasta_quion.md`). Os PDFs de `documentos` agora
> vivem em `/var/qion/data/documentos/`, ao lado de `anexos/` e `uploads_perfil/` — sem
> tratamento especial. D7 deixa de existir; §1.4, Lotes 1/4/6 e Critérios de aceite
> atualizados.
>
> **Revisão 4 (2026-11-14).** Inclui as pastas e arquivos de dados criados depois de setembro
> (`uploads_editor/`, `logs/`, `tmp/`, `implantacao_*.json` e `qion.db.pre-implantacao-*`),
> arquiva tudo numa pasta única por reset, copia `uploads_editor/` à mão no backup (o
> `deploy/backup.sh` não a copia) e troca a lista fixa de tabelas da checagem final pela
> comparação com um banco recém-criado pelas migrations.
>
> **Revisão 5.** O `deploy/backup.sh` passou a copiar `uploads_editor/`, a devolver a pasta do dia
> ao dono `qion` quando roda como `root` e a apagar depois de 30 dias as cópias com ponto
> (`<data>.0300-cron`). O Lote 2 deixa de copiar `uploads_editor/` à mão.
>
> **Revisão 6 (2026-11-24).** Inclui `uploads_wapp/` (mídia recebida pelo WhatsApp, gravada por
> `app/whatsapp/midias.py` desde a v1.73.0) nas mesmas listas de `uploads_editor/`: levantamento,
> backup, arquivamento, recriação vazia, checklist, critérios de aceite e guardrails.
>
> **Revisão 7 (2026-12-14).** Inclui os arquivos de lote `implantacao_<lote>.vivo` (trava do pipeline,
> item 24.141) e `implantacao_<lote>.validacao.db` (+ `-wal`, `-shm`, `-journal`; cópia do banco usada
> pela validação, item 24.142) no levantamento, nos itens esperados, no arquivamento, no checklist e nos
> critérios de aceite (item 24.150).

## INÍCIO DO RUNBOOK

**Gate de execução:** este runbook executa operações **destrutivas** sobre a instância
`app.qion.site`. Não execute nenhum comando destrutivo (Lote 4 em diante) antes de (1) ler
os arquivos de referência abaixo, (2) rodar a Verificação Pré-Reset (Lote 1) e registrar o
estado atual, e (3) apresentar o plano e o estado atual ao usuário (Augusto) e obter
aprovação explícita — mesmo que este documento já esteja aprovado como metodologia, o
estado do servidor no momento da execução pode ter mudado desde a última rodada.

---

## 0. Contexto e fundamentação (natureza da instância)

`app.qion.site` é, por definição documentada em `docs/runbook_deploy_producao_beta.md`
(objetivo no topo do arquivo), um **ambiente de teste em produção permanente**:

> "QiON operacional em `https://app.qion.site` como ambiente de teste em produção
> permanente — testes de UI/UX, implantação de sistemas legados, controle e persistência
> de sessões, uso integral das funcionalidades do sistema, configuração de infraestrutura,
> avaliação de performance e segurança, e demais validações necessárias à qualidade de
> serviço dos clientes QiON. O banco pode ser resetado e semeado quantas vezes forem
> necessárias ao longo do ciclo de vida do sistema — nunca é (nem automaticamente "vira")
> a instância real de um cliente."

Ou seja: **não existe estado de "dado real" a proteger nesta instância.** Isso muda a
natureza do gate de segurança frente ao runbook irmão
`docs/archive/prompt_reset_producao_uso_real.md` (arquivado): aquele runbook foi escrito
para o momento único de transição "pré-lançamento → uso real" e termina cadastrando um
administrador real (Lote 6) para fechar a instância ao público. **Este runbook é o oposto
em intenção final:** o objetivo é devolver `app.qion.site` a um estado limpo e **reaberto
para o próximo ciclo de testes manuais**, começando pelo próprio cadastro do administrador
de teste como primeiro passo do roteiro E2E — não pelo Claude Code.

---

## 1. Diagnóstico técnico (Revisão 2 — 2026-09-03, corrige 6 divergências da Revisão 1)

1. **Gate de primeiro acesso:** `GET/POST /identity/setup` (`app/routers/identity.py`,
   `get_setup`/`post_setup`) só renderiza/aceita o formulário de cadastro se
   `repo.contar_usuarios_ativos(conn) == 0`; caso contrário redireciona para
   `/identity/login`. A query real é `SELECT COUNT(*) FROM usuarios WHERE ativo = 1`
   (`app/repositories/identity.py`). **Consequência:** zerar a tabela `usuarios` (ou o
   banco inteiro) reabre `/identity/setup` — e a próxima pessoa que acessar essa rota vira
   administrador. Desde o item 19.43 (v1.54.0), o cadastro também exige o código de primeiro
   acesso de uso único cujo hash fica em `QUION_PRIMEIRO_ACESSO_HASH` no `.env`; sem o hash, o
   `/identity/setup` responde 403. O registro de uso fica no banco, então um banco novo aceita
   de novo o código do hash vigente: o Lote 5 gera um código novo a cada reset.
2. **`QUION_ADMIN_SECRET`** (`app/settings.py`) não é gate de setup — é a chave de
   assinatura do cookie de sessão. Rotacioná-la invalida sessões residuais de rodadas de
   teste anteriores, mas não bloqueia `/identity/setup`.
3. **Migrations rodam automaticamente no startup** via `run_migrations()`
   (`app/database.py`, chamado no lifespan). Um `qion.db` ausente/vazio é recriado do
   zero com o schema completo na próxima subida do serviço — nenhuma migration manual é
   necessária.
4. **Dados da aplicação sob `/var/qion/data/` (`pasta_quion()`).** A Revisão 4 levantou o que
   o código grava ali (`grep -rn "pasta_quion()" app scripts deploy`; funções conferidas na `main` em
   `83390521`):

   | Caminho | Origem no código | No `backup.sh`? |
   |---|---|---|
   | `qion.db` (+ `-wal`, `-shm`) | `caminho_banco` em `app/sync/paths_frozen.py` | sim |
   | `anexos/` | `_pasta_anexos` em `app/services/atendimento.py` e `app/services/pessoas.py`; `implantacao/loader_*_anexos.py` | sim |
   | `uploads_perfil/` | `_pasta_uploads` em `app/services/pessoas_juridicas.py` e `app/services/profissional.py`; `_resolver_tag_imagem_perfil` em `app/services/pdf_utils.py` | sim |
   | `documentos/` | `_caminho_pdf` em `documentos_pdf.py`, `_caminho_icp` em `documentos_icp.py` | sim |
   | `uploads_editor/<contexto>/` (imagens de prontuários e modelos) | `pasta_contexto` em `app/services/editor_imagens.py` | sim (Revisão 5) |
   | `uploads_wapp/AAAA-MM/` (mídia recebida pelo WhatsApp) | `_PASTA` em `app/whatsapp/midias.py` | sim (Revisão 6) |
   | `logs/implantacao_<lote>.log` | `_escrever_log_arquivo` em `implantacao/orquestrador.py` | não |
   | `tmp/implantacao/` (pacotes enviados) | `_pasta_base` em `implantacao/upload.py` | não |
   | `implantacao_<lote>.progresso.json` | `_caminho_progresso` em `implantacao/orquestrador.py` | não |
   | `implantacao_<lote>.compensacao.json` | `caminho_manifesto` em `implantacao/compensacao.py` | não |
   | `implantacao_<lote>.vivo` (trava do pipeline) | `_caminho_marca_viva` em `implantacao/orquestrador.py` | não |
   | `implantacao_<lote>.validacao.db` (+ `-wal`, `-shm`, `-journal`) | `_caminho_copia_validacao` em `implantacao/orquestrador.py` | não |
   | `qion.db.pre-implantacao-<timestamp>` (cópia inteira do banco) | `_fazer_backup_fisico` em `implantacao/orquestrador.py` | não |
   | `icp_brasil_bundle.pem` / `.bak` (cadeia pública, **preservar**, §1.6) | §1.6 | — |

   Detalhes dos quatro primeiros (herdados das Revisões 1 a 3):
   - `/var/qion/data/qion.db` — inclui, entre outras, as tabelas `pessoas`, `pacientes`,
     `agendamentos`, `documentos`, `paciente_anexos`, `operadoras`,
     `transacoes_financeiras`, `log_auditoria`.
   - `/var/qion/data/anexos/` e `/var/qion/data/uploads_perfil/` — CONFIRMADO no código:
     `app/sync/paths_frozen.py:pasta_quion()` resolve via `QUION_DATA_DIR`
     (`/var/qion/data`), e é dentro dele que `app/services/atendimento.py`,
     `pessoas.py`, `pessoas_juridicas.py`, `profissional.py` e `pdf_utils.py` gravam
     anexos de atendimento/paciente e uploads de perfil (logomarca/assinatura).
     `QUION_FILES_DIR`/`/var/qion/files/` é uma variável e um caminho **mortos** — só
     existem comentados em `deploy/setup-vps.sh` ("descomente se a aplicação vier a ler
     esta variável"), a aplicação nunca lê essa variável nem grava nesse caminho.
   - **`/var/qion/data/documentos/`** — PDFs de impressão e assinados (ICP-Brasil) de
     `documentos`. Até 2026-09-03, `app/services/documentos_pdf.py`, `documentos_icp.py`,
     `documentos.py` e `app/whatsapp/dispatcher.py` resolviam esse caminho via
     `_PROJETO_DIR = Path(__file__).parent.parent.parent` (raiz de **instalação** do app,
     `/opt/qion` no VPS), fora de `/var/qion/data/`. A correção de código de 2026-09-03
     (`docs/archive/prompt_correcao_caminho_documentos_pasta_quion.md`) trocou a base para
     `pasta_quion()`; o diretório real passou a ser `/var/qion/data/documentos/`, sem
     tratamento especial no reset. A pasta legada `/opt/qion/data/documentos/` (e o
     arquivo `documentos.testes-20260903-173604/` gerado pela limpeza de 2026-09-03) pode
     ser removida manualmente do VPS quando conveniente — não é mais lida pela aplicação.
5. **Backup existente:** `deploy/backup.sh` (cron diário 03:00). Copia `qion.db`, `anexos/`,
   `uploads_perfil/`, `documentos/` (`DOCUMENTOS_DIR="$DATA_DIR/documentos"` desde a correção
   de 2026-09-03), `uploads_editor/` (Revisão 5) e `uploads_wapp/` (Revisão 6) para
   `/var/qion/backups/<data>/`, envia ao B2 quando configurado e avisa o Healthchecks. Pode ser
   chamado manualmente a qualquer momento, como `root` ou com `sudo -u qion`.
6. **`icp_brasil_bundle.pem` (+ `icp_brasil_bundle.bak`)** vivem em `/var/qion/data/`
   (mesmo diretório do `qion.db`) mas são a cadeia pública ICP-Brasil, não dado de teste —
   **nunca devem ser apagados ou arquivados junto com o banco**.
7. **WhatsApp Business e certificado ICP A1** ficam configurados dentro do próprio
   `qion.db` (cifrados com Fernet). Zerar o banco remove essa configuração de teste; isso é
   esperado.
8. **Cron do backup diário no crontab de `qion`** (item 19.94 do Backlog QiON): o passo 12 do
   `deploy/setup-vps.sh` instala as linhas no crontab de `qion`, como o `cloud-init` dos clientes.
   O `app.qion.site`, instalado antes, passou as linhas do crontab de `root` para o de `qion` em
   01/12/2026. O checklist final confere a linha em `crontab -l -u qion`.

---

## 2. Arquivos de referência (leia antes de executar)

```
docs/runbook_deploy_producao_beta.md                 (metodologia — ambiente de teste permanente, Fases 1-8)
docs/runbook_seed_app_qion_site.md                    (Passo 9 — ponto de origem deste runbook)
docs/archive/prompt_reset_producao_uso_real.md        (runbook irmão — NÃO usar o Lote 6 dele; este runbook substitui o objetivo final)
docs/runbook_restore_backup.md                        (caso seja necessário reverter a partir do backup)
docs/archive/prompt_limpeza_arquivos_orfaos_documentos.md     (histórico do achado do 3º diretório, execução de 2026-09-03)
docs/archive/prompt_correcao_caminho_documentos_pasta_quion.md (correção de código _PROJETO_DIR → pasta_quion(), 2026-09-03)
deploy/backup.sh                                      (DATA_DIR, ANEXOS_DIR, UPLOADS_PERFIL_DIR, DOCUMENTOS_DIR, UPLOADS_EDITOR_DIR, MIDIAS_WAPP_DIR, BACKUP_ROOT)
app/services/editor_imagens.py                        (uploads_editor/)
app/whatsapp/midias.py                                (uploads_wapp/)
app/services/implantacao/orquestrador.py              (logs/, implantacao_*.progresso.json, implantacao_*.vivo, implantacao_*.validacao.db*, qion.db.pre-implantacao-*)
app/services/implantacao/upload.py                    (tmp/implantacao/)
app/services/implantacao/compensacao.py               (implantacao_*.compensacao.json)
app/routers/identity.py                               (get_setup, post_setup — gate por contar_usuarios_ativos)
app/repositories/identity.py                          (contar_usuarios_ativos)
app/settings.py                                       (admin_secret / QUION_ADMIN_SECRET)
app/database.py                                       (run_migrations — recria schema em banco vazio)
app/migrations/061_paciente_anexos.sql                 (tabela incluída na checagem final)
```

**Pré-requisito de acesso:** chave SSH `qion_deploy` (`~/.ssh/qion_deploy`) com acesso
`root@<IP-do-Droplet>`. O IP não fica registrado neste runbook: obtenha-o no painel da DigitalOcean ou com
`deploy/listar_clientes_provedores.py` no momento da execução.

---

## 3. Decisões de execução

- **D1 — Reset completo sempre autorizado nesta instância, mas nunca silencioso.** Não
  existe pré-condição de "zero usuário real" a verificar — a própria natureza da instância
  (§0) autoriza o reset a qualquer momento, mesmo com dado de teste presente. O Lote 1
  **registra** o estado atual no relatório final, e o Lote 4 (destrutivo) só roda após
  esse estado ser apresentado ao usuário e aprovado.
- **D2 — Arquivar, não apagar de forma irrecuperável.** Tudo o que a tabela do §1.4 lista
  como dado (exceto `icp_brasil_bundle.*`) é movido por `mv` (mesmo disco, sem cópia) para uma
  pasta única por reset, `/var/qion/data/reset-testes-<SUFIXO>/`, em vez de `rm`. "Remover do
  servidor" é satisfeito no sentido funcional: nenhum arquivo de pessoa/paciente continua
  acessível pela aplicação — mas a pasta arquivada permanece fora do caminho ativo, como rede
  de segurança. Arquivamentos antigos (`*.testes-*`, `reset-testes-*`) nunca são movidos nem
  apagados pelo reset; o Lote 1 só os lista com o tamanho. Apagamento físico definitivo dos
  arquivados é passo separado e explícito, não o padrão deste runbook.
- **D3 — Preservar `icp_brasil_bundle.pem` E `icp_brasil_bundle.bak`.** Nunca incluir esses
  arquivos em nenhuma operação de limpeza (a Revisão 1 só citava o `.pem` — corrigido).
- **D4 — Rotacionar `QUION_ADMIN_SECRET` é recomendado, não obrigatório.** Passo opcional
  no Lote 5.
- **D5 — Nenhum cadastro de administrador faz parte deste runbook.** O estado final
  esperado é `/identity/setup` respondendo **200** com o banco vazio — pronto para que o
  cadastro do administrador de teste seja o **primeiro passo manual** do próximo roteiro
  de testes E2E. Instância de teste permanente pode ficar com `/identity/setup` à espera
  do primeiro cadastro pelo tempo que for necessário até o próximo teste começar: a rota
  só aceita o código de primeiro acesso novo do Lote 5.
- **D6 — Relatar `paciente_anexos` na checagem final.**
- **D7 (Revisão 2 — RESOLVIDA na Revisão 3, 2026-09-03).** Exigia arquivar
  `/opt/qion/data/documentos/` separadamente enquanto a divergência de código de §1.4 não
  fosse corrigida. A correção foi aplicada
  (`docs/archive/prompt_correcao_caminho_documentos_pasta_quion.md`): `documentos/` agora vive sob
  `/var/qion/data/` e o Lote 4 o trata como os outros dois diretórios, sem passo dedicado.

---

## 4. Plano de execução em lotes

### Lote 1 — Verificação pré-reset (somente leitura)

Todos os comandos por SSH usam `ssh ... 'bash -s' <<'EOF' ... EOF` (Revisão 4): evita a
conversão de caminhos do Git Bash (argumentos começando por `/`) e os problemas de aspas.

```bash
ssh -i ~/.ssh/qion_deploy root@<IP-do-Droplet> 'bash -s' <<'EOF'
set -u
DB=/var/qion/data/qion.db
systemctl status qion --no-pager | head -5
echo '--- conteúdo de /var/qion/data ---'
ls -la /var/qion/data/
echo '--- tamanho por item ---'
du -sh /var/qion/data/* 2>/dev/null
echo '--- tabelas com linhas ---'
for t in $(sqlite3 "$DB" "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"); do
  n=$(sqlite3 "$DB" "SELECT COUNT(*) FROM \"$t\";")
  [ "$n" -gt 0 ] && echo "$t=$n"
done
echo '--- usuarios ativos ---'
sqlite3 "$DB" "SELECT COUNT(*) FROM usuarios WHERE ativo = 1;"
echo '--- cron do backup ---'
crontab -l -u root 2>/dev/null | grep backup.sh || true
crontab -l -u qion 2>/dev/null | grep backup.sh || true
EOF
```

Itens esperados em `/var/qion/data/`: `qion.db` (e `-wal`/`-shm`), `icp_brasil_bundle.pem`,
`icp_brasil_bundle.bak`, `anexos/`, `uploads_perfil/`, `documentos/`, `uploads_editor/`,
`uploads_wapp/`, `logs/`, `tmp/`, `implantacao_*.progresso.json`, `implantacao_*.compensacao.json`,
`implantacao_*.vivo`, `implantacao_*.validacao.db*`, `qion.db.pre-implantacao-*` e arquivamentos antigos
(`*.testes-*`, `reset-testes-*`). **Qualquer
outro item: pare e pergunte** antes de seguir.

A saída registra a versão em produção (`systemctl status`), os itens e tamanhos de
`/var/qion/data/`, as tabelas com linhas e os arquivamentos antigos (D2).

Apresente esse estado ao usuário antes de prosseguir ao Lote 4 (D1). Se o resultado for
inesperado, pare e pergunte antes de assumir que é seguro seguir.

---

### Lote 2 — Backup do ciclo de testes atual

```bash
ssh -i ~/.ssh/qion_deploy root@<IP-do-Droplet> 'bash -s' <<'EOF'
set -euo pipefail
DEST=/var/qion/backups/$(date +%Y-%m-%d)
[ -e "$DEST" ] && mv "$DEST" "$DEST.0300-cron"
/opt/qion/deploy/backup.sh
ls -la "$DEST"
sqlite3 "$DEST/qion.db" "PRAGMA integrity_check;"
EOF
```

O backup roda como `root` (o cron deste servidor roda no crontab de `qion` desde o item 19.94); o script
devolve a pasta do dia ao dono `qion` (Revisão 5). A pasta das 03:00 é preservada por `mv`
(`<data>.0300-cron`) e sai na limpeza de 30 dias do `backup.sh`.

Esperado: `integrity_check` = `ok`; backup em `/var/qion/backups/<data-de-hoje>/`, com dono `qion`,
com `qion.db`, `anexos/`, `uploads_perfil/`, `documentos/`, `uploads_editor/` e `uploads_wapp/` (cada um só se
não-vazio na origem), enviado ao B2 quando configurado.

---

### Lote 3 — Parar o serviço

```bash
ssh -i ~/.ssh/qion_deploy root@<IP-do-Droplet> 'bash -s' <<'EOF'
systemctl stop qion
EOF
```

Confirme `systemctl status qion` mostrando `inactive (dead)` antes de prosseguir.

---

### Lote 4 — Arquivar banco e pastas de dados (destrutivo — requer aprovação explícita antes de rodar)

```bash
ssh -i ~/.ssh/qion_deploy root@<IP-do-Droplet> 'bash -s' <<'EOF'
set -euo pipefail
D=/var/qion/data
SUFIXO=$(date +%Y%m%d-%H%M%S)
ARQ="$D/reset-testes-$SUFIXO"
mkdir "$ARQ"
for item in qion.db qion.db-wal qion.db-shm anexos uploads_perfil documentos uploads_editor uploads_wapp logs tmp; do
  [ -e "$D/$item" ] && mv "$D/$item" "$ARQ/"
done
for f in "$D"/implantacao_*.progresso.json "$D"/implantacao_*.compensacao.json "$D"/implantacao_*.vivo \
         "$D"/implantacao_*.validacao.db* "$D"/qion.db.pre-implantacao-*; do
  [ -e "$f" ] && mv "$f" "$ARQ/"
done
mkdir -p "$D/anexos" "$D/uploads_perfil" "$D/documentos" "$D/uploads_editor" "$D/uploads_wapp"
chown qion:qion "$D/anexos" "$D/uploads_perfil" "$D/documentos" "$D/uploads_editor" "$D/uploads_wapp"
chown qion:qion "$ARQ"
chmod 700 "$ARQ"
echo "SUFIXO_USADO=$SUFIXO"
ls -la "$D"
du -sh "$ARQ"
EOF
```

(`logs/` e `tmp/` não são recriados: a aplicação cria as duas quando precisar, com
`mkdir(parents=True, exist_ok=True)` em `_escrever_log_arquivo` (`implantacao/orquestrador.py`) e
em `iniciar_pacote` (`implantacao/upload.py`).)

Confirme na saída do `ls` que:
- `icp_brasil_bundle.pem` e `icp_brasil_bundle.bak` **continuam** em `/var/qion/data/` (D3).
- `reset-testes-<sufixo>/` existe com `qion.db` e as pastas/arquivos que existiam (arquivado, não
  apagado), e os arquivamentos antigos continuam onde estavam (D2).
- Os cinco diretórios ativos (`anexos/`, `uploads_perfil/`, `documentos/`, `uploads_editor/`,
  `uploads_wapp/`) estão vazios — **este é o passo que satisfaz "arquivos vinculados a pessoas e pacientes
  removidos do servidor"**.

---

### Lote 5 — Subir o serviço com banco vazio + hardening opcional

Antes de subir o serviço, gere um código de primeiro acesso novo e grave o hash no `.env`
(item 19.43):

```bash
ssh -i ~/.ssh/qion_deploy root@<IP-do-Droplet> 'bash -s' <<'EOF'
python3 /opt/qion/deploy/codigo_primeiro_acesso.py
EOF
```

A saída tem 2 linhas: o código (entregue só a Augusto, que fará o cadastro de teste; mostrado
apenas no terminal da sessão, nunca em arquivo, commit, PR, log ou relatório) e
`Linha do .env da instância: QUION_PRIMEIRO_ACESSO_HASH=<hash>` (com rótulo na frente; extraia só
o trecho `QUION_PRIMEIRO_ACESSO_HASH=<hash>`, por exemplo com
`grep -o 'QUION_PRIMEIRO_ACESSO_HASH=[0-9a-f]\{64\}'`). Não redirecione a saída para arquivo
no servidor: se precisar, capture em variável. Grave a linha no `.env`, trocando `<hash>`:

```bash
ssh -i ~/.ssh/qion_deploy root@<IP-do-Droplet> 'bash -s' <<'EOF'
grep -q '^QUION_PRIMEIRO_ACESSO_HASH=' /opt/qion/.env \
  && sed -i 's/^QUION_PRIMEIRO_ACESSO_HASH=.*/QUION_PRIMEIRO_ACESSO_HASH=<hash>/' /opt/qion/.env \
  || echo 'QUION_PRIMEIRO_ACESSO_HASH=<hash>' >> /opt/qion/.env
grep -c '^QUION_PRIMEIRO_ACESSO_HASH=[0-9a-f]\{64\}$' /opt/qion/.env
EOF
```

Esperado: `1`.

```bash
ssh -i ~/.ssh/qion_deploy root@<IP-do-Droplet> 'bash -s' <<'EOF'
sudo -u qion /opt/qion/venv/bin/python /opt/qion/deploy/conferir_segredo_de_sessao.py /opt/qion/.env \
  && systemctl start qion
EOF
sleep 3
curl -s -o /dev/null -w "%{http_code}\n" https://app.qion.site/identity/setup
```

Esperado: **200** (formulário de setup, banco vazio, pronto para o primeiro passo manual
do próximo roteiro E2E) — não 303 (o que indicaria que `usuarios` não foi zerado
corretamente). **Se já vier 303 aqui mesmo sem ninguém ter cadastrado nada, investigue —
não é o esperado neste ponto do runbook** (diferente de um 303 encontrado bem depois, já
esperado se o admin de teste já tiver sido cadastrado). **403** indica que o hash do código de
primeiro acesso não foi gravado no `.env` (início deste lote).

Verifique que a aplicação subiu sem erro de migration:

```bash
ssh -i ~/.ssh/qion_deploy root@<IP-do-Droplet> 'bash -s' <<'EOF'
journalctl -u qion --no-pager -n 30
EOF
```

**Opcional (D4) — rotacionar `QUION_ADMIN_SECRET`** (invalida as sessões abertas do ciclo de
testes anterior; recomendado em todo reset):

```bash
ssh -i ~/.ssh/qion_deploy root@<IP-do-Droplet> 'bash -s' <<'EOF'
NOVO=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
sed -i "s/^QUION_ADMIN_SECRET=.*/QUION_ADMIN_SECRET=$NOVO/" /opt/qion/.env
sudo -u qion /opt/qion/venv/bin/python /opt/qion/deploy/conferir_segredo_de_sessao.py /opt/qion/.env \
  && systemctl restart qion
EOF
```

Não imprima o valor gerado em log persistente; para confirmar a troca, use
`grep -c QUION_ADMIN_SECRET /opt/qion/.env` (só confirma que a linha existe), sem exibir o
conteúdo.

**Não execute nenhum cadastro em `/identity/setup` (D5).** Esse passo é manual e reservado
para quem for iniciar o próximo roteiro de testes E2E.

---

### Lote 6 — Verificação final

Checklist a confirmar e reportar:

- [ ] `curl -s -o /dev/null -w "%{http_code}\n" https://app.qion.site/identity/setup` → `200`.
- [ ] `sqlite3 /var/qion/data/qion.db 'SELECT COUNT(*) FROM usuarios;'` → `0`.
- [ ] Tabelas com linhas no servidor **iguais** às de um banco recém-criado pelas mesmas
      migrations (substitui a lista fixa das Revisões 1 a 3; inclui `paciente_anexos`, D6).
      Primeiro gere, na máquina local, a lista do banco recém-criado:

      ```bash
      .venv/Scripts/python.exe - <<'EOF'
      import os, sqlite3, tempfile
      d = tempfile.mkdtemp()
      os.environ["QUION_DATA_DIR"] = d
      from app.database import run_migrations
      run_migrations()
      conn = sqlite3.connect(os.path.join(d, "qion.db"))
      nomes = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
      for t in nomes:
          n = conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
          if n:
              print(f"{t}={n}")
      EOF
      ```

      `run_migrations()` imprime uma linha `[DB] Migration aplicada: ...` por migration no
      stdout; ao comparar, ignore-as (`grep -v '^\[DB\]'`) e fique só com as linhas
      `tabela=contagem`. Em 2026-11-14 as duas listas eram `categorias_financeiras=13`,
      `pop_categorias=6` e `schema_migrations=81`.

      Depois rode no servidor o mesmo laço de "tabelas com linhas" do Lote 1. **As duas listas
      têm de ser iguais** (mesmas tabelas, mesmas contagens); tabela a mais no servidor é dado
      que sobrou: pare e reporte. Se a importação de `app.database` falhar por falta de variável
      de ambiente, registre o erro, rode a lista só no servidor e confirme contagem `0` em
      `usuarios`, `pessoas`, `pacientes`, `agendamentos`, `documentos`, `paciente_anexos`,
      `prontuarios`, `operadoras`, `transacoes_financeiras`, `log_auditoria`, `mensagem_fila`,
      `implantacao_lotes` e `implantacao_mapa`.
- [ ] `ls -A` vazio em `/var/qion/data/anexos/`, `uploads_perfil/`, `documentos/`,
      `uploads_editor/` e `uploads_wapp/`; `logs/` e `tmp/` ausentes ou vazias (a aplicação as recria).
- [ ] Nenhum `implantacao_*.progresso.json`, `implantacao_*.compensacao.json`, `implantacao_*.vivo`,
      `implantacao_*.validacao.db*` nem `qion.db.pre-implantacao-*` em `/var/qion/data/`.
- [ ] `icp_brasil_bundle.pem` e `icp_brasil_bundle.bak` presentes e íntegros em
      `/var/qion/data/`.
- [ ] O backup diário (`backup.sh`) está no crontab de `qion` (`crontab -l -u qion`) e não no de
      `root` (`crontab -l -u root`) (§1.8).
- [ ] Backup do ciclo anterior preservado em `/var/qion/backups/` e a pasta
      `reset-testes-<sufixo>/` (e os arquivamentos antigos, intocados) sob `/var/qion/data/`.
- [ ] Nenhum administrador cadastrado — `/identity/setup` aberto para o próximo teste
      manual (D5), protegido pelo código de primeiro acesso novo do Lote 5, entregue só a
      Augusto.

Produza um relatório final resumindo: estado pré-reset (Lote 1), confirmação de backup
(Lote 2), resultado do checklist acima, e o sufixo usado no arquivamento (para localizar
a pasta `reset-testes-<sufixo>/` numa eventual necessidade de consulta).

---

## 5. Critérios de aceite

- [ ] Lote 1 executado e estado pré-reset registrado no relatório final antes de qualquer
      comando destrutivo.
- [ ] Backup do ciclo anterior existente e íntegro (`integrity_check` sem erro) antes do `mv`.
- [ ] `qion.db`, `anexos/`, `uploads_perfil/`, `documentos/`, `uploads_editor/`, `uploads_wapp/`, `logs/`,
      `tmp/`, `implantacao_*.json`, `implantacao_*.vivo`, `implantacao_*.validacao.db*` e
      `qion.db.pre-implantacao-*` do ciclo anterior arquivados em
      `reset-testes-<sufixo>/` (não apagados de forma irrecuperável) — D2.
- [ ] `icp_brasil_bundle.pem` e `.bak` preservados — D3.
- [ ] Os cinco diretórios ativos (`anexos/`, `uploads_perfil/`, `documentos/`,
      `uploads_editor/`, `uploads_wapp/`) vazios.
- [ ] Serviço `qion` ativo e `/identity/setup` respondendo `200` logo após o reset.
- [ ] Tabelas com linhas no servidor iguais às de um banco recém-criado pelas migrations,
      confirmado via checklist do Lote 6.
- [ ] Nenhum administrador cadastrado pelo Claude Code — D5.
- [ ] Nenhum segredo (chave gerada, conteúdo de `.env`) impresso em log ou output
      persistido, exceto o código de primeiro acesso do Lote 5 (uso único, entregue só a
      Augusto).

---

## 6. Guardrails

- **Nunca apague `icp_brasil_bundle.pem` nem `icp_brasil_bundle.bak`.**
- **Prefira `mv` a `rm`** em qualquer operação sobre `qion.db` ou as pastas de dados
  (`anexos/`, `uploads_perfil/`, `documentos/`, `uploads_editor/`, `uploads_wapp/`, `logs/`, `tmp/`) —
  reversibilidade manual é a rede de segurança deste runbook (D2). Se o usuário pedir
  apagamento físico definitivo dos arquivos arquivados, trate como um pedido novo e
  explícito, não como parte automática deste reset.
- **Nunca mova nem apague `reset-testes-*` e `*.testes-*` de resets anteriores.**
- **Não cadastre nenhum administrador** em `/identity/setup` — isso é reservado ao início
  manual do próximo roteiro de testes E2E (D5).
- **Não modifique código da aplicação.** Este runbook é puramente operacional (SSH +
  comandos de sistema/SQLite); nenhuma alteração em `app/`, migrations ou templates faz
  parte deste escopo.
- **Não exponha segredos** (`QUION_ADMIN_SECRET`, conteúdo de `.env`, tokens) em output de
  comando, log ou no relatório final.
- Em qualquer ambiguidade real (IP do Droplet incerto, backup falhando, contagens do Lote 1
  muito acima do esperado, serviço não voltando a `200` após o Lote 5), **pare e pergunte
  antes de decidir.**

---

## Histórico de execuções

| Data | Sufixo | Resultado resumido |
|---|---|---|
| 2026-09-03 | `testes-20260903-170831` | Revisão 1 do runbook. Reset completo executado com sucesso (banco + `anexos`/`uploads_perfil`). Revisão coevolutiva pós-execução encontrou 6 divergências (ver §1 desta Revisão 2) + o terceiro diretório `/opt/qion/data/documentos/` (38 arquivos/8,4MB órfãos), limpo separadamente no mesmo dia via `docs/archive/prompt_limpeza_arquivos_orfaos_documentos.md` (sufixo `testes-20260903-173604`). Admin de teste cadastrado às 17:14, roteiro E2E iniciado. Esta Revisão 2 incorpora todos os achados para a próxima execução já vir correta de primeira. |
| 2026-09-03 | — (sem reset) | Correção de código `_PROJETO_DIR` → `pasta_quion()` aplicada (`docs/archive/prompt_correcao_caminho_documentos_pasta_quion.md`). Diretório de PDFs de `documentos` passou de `/opt/qion/data/documentos/` para `/var/qion/data/documentos/`. Revisão 3: D7 resolvida, §1.4 / Lotes 1/4/6 / Critérios de aceite atualizados para tratar `documentos/` como os demais diretórios sob `/var/qion/data/`. Nenhum reset de ambiente executado nesta entrada. |
| 2026-11-14 | `reset-testes-20261114-084304` | Primeira execução pela Revisão 4, versão 1.66.0 em produção. Antes: 10 usuários ativos, 16 pacientes, 20 prontuários, 39 agendamentos, 1849 linhas em `log_auditoria`, `anexos/` 19 MB, `documentos/` 2,9 MB, `logs/` e um `qion.db.pre-implantacao-*` de 2,1 MB (sem `uploads_editor/`, `tmp/` nem `implantacao_*.json`). Backup do dia com `integrity_check` `ok` (rodado como `root`: o cron das 03:00 já criara a pasta do dia, preservada como `<data>.0300-cron`). Arquivados em `reset-testes-<sufixo>/`: `qion.db`, `anexos/`, `documentos/`, `uploads_perfil/`, `logs/` e o `qion.db.pre-implantacao-*`; arquivamentos de 2026-09-03 intocados. Depois: tabelas com linhas iguais às do banco recém-criado (`categorias_financeiras=13`, `pop_categorias=6`, `schema_migrations=81`), `usuarios=0`, `/identity/setup` `200`, código de primeiro acesso e `QUION_ADMIN_SECRET` rotacionados, backup no crontab de `root`. Achados: `deploy/backup.sh` não copia `uploads_editor/`; a saída de `codigo_primeiro_acesso.py` traz rótulo na linha do hash; `run_migrations()` imprime no stdout. |

## FIM DO RUNBOOK
