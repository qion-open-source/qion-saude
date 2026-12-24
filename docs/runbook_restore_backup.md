# Runbook — Restore de Backup

> Fase 3 do `docs/archive/plano_auditoria_performance.md` (D3g). Restaura um backup gerado por
> `deploy/backup.sh` (local em `/var/qion/backups/<data>/` ou baixado do remote `b2:`: o banco de
> `b2:<destino>/<data>/` e, desde a v1.68.0, as pastas de arquivos de `b2:<destino>/arquivos/`, com
> `<destino>` = `<bucket>/<slug>`) em uma instância limpa. Use para recuperação
> de desastre ou para validar periodicamente que os backups são de fato restauráveis.

## 1. Provisionar a instância de destino

Mesmo processo do `docs/runbook_deploy_producao_beta.md` (Fases 1-6), para o `app.qion.site`, ou, no fluxo
multicliente, o provisionador do provedor da conta do cliente — `deploy/provisionar_cliente_vultr.py` (Vultr, o
provedor de cliente novo da QiON) ou `deploy/provisionar_cliente.py` (DigitalOcean) — até o ponto em que o
serviço `qion` sobe e o banco é criado vazio (`run_migrations()` no primeiro start). **Não**
acessar `/identity/setup` ainda — o restore substitui o banco antes do primeiro uso real.

Em instalação própria, sem a operação da QiON: os passos 3.1 a 3.3 de `docs/runbook_instalacao_propria.md`, com o
`.env` guardado no lugar do `.env` novo e **sem ligar o serviço** (3.4), que só sobe na seção 6. Na recuperação de um
servidor perdido, faça depois o passo 3.5, com o IP novo. No teste, não faça: o domínio continua no servidor em uso.

## 2. Parar o serviço

```bash
systemctl stop qion
```

Tire também o QiON da partida automática, **no teste e na recuperação**. Sem isso, um reinício do servidor antes da
seção 6 ligaria o serviço com os dados reais e enviaria WhatsApp repetido aos pacientes. Na recuperação, a seção 6 põe
a partida automática de volta.

```bash
systemctl disable qion
systemctl is-enabled qion    # esperado: disabled
```

Até a seção 6, não faça deploy nem rode o `deploy/atualizar_clientes_vultr.py` contra este servidor: os dois usam
`systemctl restart qion`, que liga o serviço mesmo fora da partida automática.

## 3. Copiar o backup para a instância

```bash
# Se o backup está em outra máquina/local:
scp -i ~/.ssh/qion_deploy -r ./2026-07-24 root@NOVO_IP:/tmp/restore

# Se veio do remote B2 (servidor perdido): chave do servidor no cofre do qion-operacao,
# contas/.env.<conta>.enc (B2_KEY_ID, B2_APPLICATION_KEY, B2_BUCKET); em instalação própria, no seu gerenciador de
# senhas. O servidor novo não traz o rclone:
command -v rclone >/dev/null || curl https://rclone.org/install.sh | bash
read -r B2_KEY_ID; read -rs B2_APPLICATION_KEY
read -r B2_DESTINO   # B2_BUCKET/<slug>; na conta do bucket legado, só B2_BUCKET (backups na raiz)
rclone config create b2 b2 account "$B2_KEY_ID" key "$B2_APPLICATION_KEY" --config /tmp/restore-rclone.conf > /dev/null
unset B2_KEY_ID B2_APPLICATION_KEY
rclone copy "b2:$B2_DESTINO/2026-07-24/" /tmp/restore/ --config /tmp/restore-rclone.conf
# Desde a v1.68.0 as pastas de arquivos ficam no caminho fixo arquivos/ (a versão mais recente de cada
# arquivo); num backup de antes da v1.68.0 elas já vieram no comando acima e este é dispensável.
rclone copy "b2:$B2_DESTINO/arquivos/" /tmp/restore/ --config /tmp/restore-rclone.conf
rm -f /tmp/restore-rclone.conf
```

A pasta do dia local (`/var/qion/backups/<data>/`) é completa: os hardlinks são arquivos comuns para o
`scp` e o `cp`. No B2, com o banco de uma data antiga, `arquivos/` traz também arquivos enviados depois
dela e arquivos já apagados no sistema: ficam no disco sem aparecer nas telas.

## 4. Restaurar o banco e os arquivos clínicos

```bash
# Banco: substituir o arquivo (o antigo, vazio/corrompido, pode ser removido)
cp /tmp/restore/qion.db /var/qion/data/qion.db
rm -f /var/qion/data/qion.db-wal /var/qion/data/qion.db-shm  # se existirem, de um estado anterior
chown qion:qion /var/qion/data/qion.db

# Arquivos clínicos: as 5 pastas que o deploy/backup.sh copia (uploads_editor = imagens do editor de texto;
# uploads_wapp = mídia recebida pelo WhatsApp)
for pasta in anexos uploads_perfil documentos uploads_editor uploads_wapp; do
  if [ -d "/tmp/restore/$pasta" ]; then
    rm -rf "/var/qion/data/$pasta"
    cp -a "/tmp/restore/$pasta" "/var/qion/data/$pasta"
    chown -R qion:qion "/var/qion/data/$pasta"
  fi
done

# Marca da instalação (só se o backup tiver marca/): volta para /var/qion/marca, fora de /var/qion/data
if [ -d /tmp/restore/marca ]; then
  rm -rf /var/qion/marca
  cp -a /tmp/restore/marca /var/qion/marca
  chown -R qion:qion /var/qion/marca
fi
```

O `.env` não vem no backup. Com `marca/` restaurada, grave de novo `QUION_MARCA_NOME` e
`QUION_MARCA_DIR=/var/qion/marca` (Fase 4.1 de `docs/runbook_deploy_multicliente_vultr.md`, passo 3)
antes do passo 6. Sem a pasta, não grave `QUION_MARCA_DIR` (num `.env` guardado que já a tenha, apague a linha): com
a variável e sem a pasta, o serviço não inicia.

## 5. Verificar integridade antes de subir o serviço

```bash
sqlite3 /var/qion/data/qion.db "PRAGMA integrity_check;"
# Esperado: ok — se não for, o backup está corrompido; tentar uma data anterior.
```

## 6. Subir o serviço e validar

Com o `.env` real, o QiON começa a enviar sozinho assim que sobe: as mensagens de WhatsApp pendentes no backup e, às
8h, os lembretes do dia seguinte. Escolha o caso **antes** de ligar o serviço.

**Teste: cortar a saída antes de ligar.** O servidor em uso continua enviando, e o de teste repetiria tudo. Com o
backup já copiado (seção 3), como root no servidor de teste:

```bash
ufw deny out 443/tcp
ufw status | grep '443/tcp.*DENY OUT'    # esperado: a regra aparece (e a mesma para v6)
curl -s -m 5 -o /dev/null https://graph.facebook.com && echo 'PARE: a saída está aberta' || echo 'saída cortada'
```

Só siga com "saída cortada". O corte vale para WhatsApp, e-mail e pagamentos, e fica até o servidor ser apagado.

**Recuperação de um servidor perdido.** Confirme no provedor que o servidor antigo está desligado: dois ligados enviam
em dobro. O backup também não sabe o que o servidor antigo enviou depois dele. Veja quantas mensagens já passaram da
hora e cancele-as, para não repetir:

```bash
sqlite3 /var/qion/data/qion.db "SELECT COUNT(*) FROM mensagem_fila WHERE status IN ('pendente','processando')
  AND datetime(agendado_para) <= datetime('now','localtime');"
sqlite3 /var/qion/data/qion.db "UPDATE mensagem_fila SET status = 'cancelado', cancelado_em = CURRENT_TIMESTAMP,
  erro_mensagem = 'Cancelada na restauração do backup' WHERE status IN ('pendente','processando')
  AND datetime(agendado_para) <= datetime('now','localtime');"
chown qion:qion /var/qion/data/qion.db*
```

As que ainda não tinham saído precisam ser reenviadas pela tela.

**Antes das 8h, se a contagem não deu 0, espere passar das 8h para ligar** (`date` mostra a hora do servidor). Às 8h o
QiON cria de novo o lembrete cancelado de um atendimento de amanhã e, como a hora dele já passou, envia na mesma hora.
Ligado depois das 8h, ele só cria lembretes no dia seguinte e não repete esses. Com a contagem em 0, pode ligar já.

Ligado depois das 8h, o QiON também deixa de criar, só naquele dia, o lembrete de amanhã que ainda não estiver na fila.
São poucos casos: o lembrete normal é criado junto com o agendamento.

**Ligar, no teste.** A partida automática continua desligada. O primeiro comando confere o
`QUION_ADMIN_SECRET` do `.env`: recusado, o QiON não sobe.

```bash
sudo -u qion /opt/qion/venv/bin/python /opt/qion/deploy/conferir_segredo_de_sessao.py /opt/qion/.env \
  && systemctl start qion
systemctl status qion
```

**Ligar, na recuperação.** O comando liga o serviço e devolve a partida automática:

```bash
sudo -u qion /opt/qion/venv/bin/python /opt/qion/deploy/conferir_segredo_de_sessao.py /opt/qion/.env \
  && systemctl enable --now qion
systemctl is-enabled qion    # esperado: enabled (sem isso, o QiON não volta depois de um reinício)
systemctl status qion
```

Validação funcional (comparar com os números do backup de origem, anotados antes de
restaurar):

```bash
sqlite3 /var/qion/data/qion.db "
SELECT 'agendamentos', COUNT(*) FROM agendamentos
UNION ALL SELECT 'documentos', COUNT(*) FROM documentos
UNION ALL SELECT 'pacientes', COUNT(*) FROM pacientes
UNION ALL SELECT 'usuarios', COUNT(*) FROM usuarios;
"
```

- [ ] Contagens por tabela batem com o backup de origem.
- [ ] Login (`https://<dominio>/identity/login`; no teste, pelo túnel, `http://localhost:8000`) funciona com um
      usuário conhecido.
- [ ] Um documento/POP já assinado abre e imprime corretamente e um anexo de paciente abre (valida `documentos/` e `anexos/` restaurados).

## 7. Só na recuperação: refazer o que não vem no backup

No teste, pule esta seção: o backup do teste não pode ir para a conta real.

O servidor novo faz só o backup local. A chave, o destino e o aviso ficavam em `/etc/qion`, que não entra no backup.
Faça os passos abaixo **depois** das checagens da seção 6, porque o primeiro envio troca o banco do dia no B2. O
bucket, as regras, a chave e o check já existem: refaça só a parte do servidor, em
`docs/runbook_deploy_producao_beta.md`. Servidor que não usava o B2 pula os passos 1 e 2.

1. **Backup externo:** o passo 5 de "7.1 Backup externo no Backblaze B2", com a mesma chave e o mesmo destino da
   seção 3 deste runbook (`B2_DESTINO`). Esperado: "Upload B2 OK".
2. **Aviso de backup parado:** o passo 4 de "7.2 Aviso de backup parado (Healthchecks)", com a mesma URL do check,
   guardada no cofre ou no seu gerenciador de senhas. Esperado: o check volta a "up".
3. **ICP-Brasil**, se a instalação assina com certificado digital. Confira o arquivo da cadeia e a tarefa mensal:

   ```bash
   ls -l /var/qion/data/icp_brasil_bundle.pem
   crontab -u qion -l | grep icp_bundle
   ```

   Faltou um dos dois: faça a "Fase 5 — ICP-Brasil: bundle e agendamento". Sem o arquivo, a assinatura continua
   saindo, mas sem os dados que permitem conferi-la a longo prazo (PAdES B-T em vez de B-LT). Servidor criado pelo
   provisionador já vem com os dois.

No dia seguinte, confira o backup automático: `tail -3 /var/log/qion-backup.log`.

## 8. Critério de saída

Restore só é considerado válido com as três checagens do passo 6 confirmadas e, na recuperação, com a partida
automática de volta (`systemctl is-enabled qion` mostra `enabled`) e a seção 7 feita.
Reexecutar este runbook periodicamente (ex.: trimestralmente, em instância descartável) é a única forma
real de saber se os backups protegem o negócio — um backup nunca testado é uma suposição.
