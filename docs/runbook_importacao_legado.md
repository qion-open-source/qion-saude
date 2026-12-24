# Runbook — Importação de dados de sistema legado: testes e janela definitiva

Como organizar, por cliente, os testes de importação e a importação definitiva dos dados de um
sistema legado. O funcionamento da ferramenta (os 11 arquivos, o `--dry-run`, o `--executar`, o
autoatendimento web e a restauração) está em `docs/manual_implantacao.md`; este runbook não o
repete. O roteiro e a agenda de cada cliente ficam em `docs/clientes/<slug>/roteiro_importacao.md`
(pasta fora da publicação do repositório, `publicacao/exclusoes.txt`).

---

## 1. Regras

1. **Nenhum teste no banco de produção.** Todo teste roda numa instância temporária, na conta do
   próprio cliente no provedor, na mesma versão (tag) da produção. Uma instância nova por pacote,
   destruída no mesmo dia. Na produção roda só o ciclo definitivo, uma vez por instância, na janela.
2. **Os arquivos são gerados pelo cliente**, no layout de `docs/manual_exportacao_legado.md` (os
   arquivos `01` a `10` e a pasta `anexos/`; o `00_profissionais.csv` é gravado pelo DE-PARA).
   Como assessoria, a equipe QiON pode ajudar a escrever os códigos SQL de exportação do sistema
   legado (exceção da regra 4). Ninguém edita os arquivos depois de gerados: qualquer mudança muda
   o hash do pacote e obriga a novo dry-run. Exceção: os scripts de preparação que a operação roda
   na máquina dela antes do envio (seção 4, passo 4, e o roteiro do cliente); o sha256 anotado é o
   do `.zip` depois deles. Depois do envio, só o descarte autorizado da regra 6 tira linhas do pacote.
3. **O cliente envia o pacote pelo autoatendimento web** (`docs/manual_implantacao.md` §1a). Nos
   testes (R1, R2 e ensaio), a equipe QiON pode fazer o envio como assessoria (exceção da regra 4).
   A importação definitiva e oficial, na janela, é sempre pela web, com o usuário administrador
   logado; nunca pela linha de comando. A importação (card "Importação de dados" de
   `/identity/configuracoes`) fica ligada só durante o teste ou a janela.
4. **Dados reais de pacientes.** A instância temporária é tratada como produção: acesso só do
   administrador do cliente e da operação QiON; o pacote não sai da conta do cliente e nunca vai por
   e-mail; erros vão para quem exporta só com arquivo, linha, chave do registro (a coluna `chave`
   do pré-validador) e tipo de erro, sem dado de paciente.
   **Exceção — assessoria da equipe QiON:** como assessoria ao cliente na criação e no envio dos
   arquivos, a equipe QiON pode ajudar a escrever os códigos SQL de exportação do sistema legado e
   fazer os testes de importação. Durante os testes, a cópia do pacote fica só na máquina da
   operação QiON, nunca vai por e-mail e é apagada depois do go-live do cliente. A importação final
   e oficial é sempre pela web, com o usuário administrador logado (regra 3).
5. **Congelamento antes da exportação final.** O cadastro no legado é suspenso antes de gerar o
   pacote definitivo; o que entrar no legado depois disso não é importado.
6. **Zero erro para executar, sempre.** O QiON só executa com a validação sem erro. Linha com erro só
   sai do pacote com autorização expressa da clínica, pelo descarte da tela de diagnóstico (só o
   administrador): nome de quem autorizou na clínica e frase de confirmação obrigatórios; a linha que
   depende de outra descartada (o agendamento de um paciente descartado, por exemplo) sai junto; o
   registro fica no lote e na trilha de auditoria, com as linhas para baixar e corrigir depois. Erro de
   estrutura (arquivo ou cabeçalho) e erro do DE-PARA nunca são descartados. As linhas baixadas têm
   dados de pacientes: são entregues à clínica e não saem da máquina da operação de outro jeito
   (regra 4).

---

## 2. Etapas

| Etapa | Onde | Objetivo | Critério para seguir |
|---|---|---|---|
| P — Preparação | — | Pré-requisitos da seção 3 | Todos marcados |
| R1 — Rodada 1 | Instância temporária | Primeiro pacote completo; lista de erros para quem exporta | Relatório entregue |
| R2 — Rodada 2 | Instância temporária | Pacote corrigido | Dry-run com zero erros |
| E — Ensaio geral | Instância temporária | Sequência da janela, cronometrada, no mesmo dia da semana e horário da janela | Zero erros e tempo total com folga de 50% dentro do dia |
| C — Congelamento | Legado | Cadastro de pacientes novos suspenso ao fim do expediente | Confirmado pelo cliente |
| J — Janela | Produção | Ciclo definitivo (seção 5) | Aceite do cliente por escrito |
| G — Go-live | Produção | Clínica atende no QiON | — |

---

## 3. Preparação (P)

- [ ] Conta do cliente no provedor e no cofre de operação (`docs/runbook_deploy_multicliente_vultr.md` Fase 0).
- [ ] Endereço de teste do cliente (ex.: `importacao.<dominio-do-cliente>`) com CNAME para
      `gateway.qion.site`, criado uma vez e reaproveitado em todas as rodadas.
- [ ] Remoção da instância temporária combinada (seção 4, passo 9).
- [ ] Lista de profissionais do legado de cada instância, para criar os usuários antes do envio
      (o pacote não cria usuários; `docs/manual_implantacao.md`, pré-requisitos): CSV UTF-8 com
      `usuario_id_legado;nome_completo;email;cpf`, uma linha por chave que o pacote usa nos
      arquivos `04`, `08` e `10`; e-mail obrigatório e único, CPF opcional. A mesma lista serve
      às rodadas de teste e à produção e fica só na máquina da operação (regra 4), num arquivo
      da pasta do cliente, fora da pasta do pacote e fora do `.zip`
      (ex.: `<pasta do cliente>\lista_profissionais.csv`). Antes da rodada, conferir o cabeçalho
      (os quatro nomes, nessa ordem; aspas em volta dos nomes e fim de linha CRLF, como o Excel
      grava, são aceitos) e que nenhuma chave, e-mail ou CPF aparece em duas linhas: o script recusa a lista
      inteira nesses casos, e também quando o CPF já pertence a um usuário com outro e-mail.
- [ ] 7-Zip instalado na máquina da operação (seção 4, passo 4, e roteiros dos clientes). No
      Windows: `winget install --id 7zip.7zip`; o instalador não põe o `7z` no PATH, então usar
      `"C:\Program Files\7-Zip\7z.exe"` ou acrescentar a pasta ao PATH. Conferir com `7z` sem
      argumentos (mostra a versão).
- [ ] Tamanho estimado do pacote com anexos. O envio exige espaço livre de pelo menos 20% do disco
      e de 2 vezes o tamanho descompactado do `.zip` (`concatenar_e_extrair` em
      `app/services/implantacao/upload.py`).
- [ ] Cliente e quem exporta disponíveis nas datas de todas as etapas, inclusive feriados e fim de
      semana da janela.
- [ ] Decisão das mensagens de WhatsApp (seção 7) tomada antes do ensaio.

---

## 4. Rodada de teste (R1, R2 e ensaio) — por pacote

1. Provisionar a instância temporária com o endereço de teste e a mesma tag da produção
   (runbook do provedor, Fase 3).
2. Logo depois, a operação faz o `/identity/setup` com o código de primeiro acesso que o
   provisionador mostra no resumo final (sem o código, o cadastro é recusado) e cria o
   administrador do cliente. Depois cria os profissionais pela lista da seção 3, no servidor:

   ```
   scp -i ~/.ssh/qion_deploy <lista>.csv root@<ip>:/tmp/profissionais.csv
   ssh -i ~/.ssh/qion_deploy root@<ip>
   chown qion /tmp/profissionais.csv && chmod 600 /tmp/profissionais.csv && cd /opt/qion
   sudo -u qion venv/bin/python scripts/criar_profissionais_implantacao.py --lista /tmp/profissionais.csv
   sudo -u qion venv/bin/python scripts/criar_profissionais_implantacao.py --lista /tmp/profissionais.csv --executar
   rm /tmp/profissionais.csv
   ```

   Sem `--executar`, o script só confere a lista contra o banco e mostra o que faria; qualquer
   erro para tudo antes de gravar. Cada usuário nasce ativo, com papel profissional, sem senha e
   com troca de senha obrigatória; nenhuma mensagem ou e-mail sai. Rodar de novo com a mesma
   lista não duplica (e-mail já cadastrado e ativo aparece como existente). A saída traz
   `usuario_id_legado;usuario_id_qion;email;situacao`, para o DE-PARA do passo 5. O script não
   importa o pacote: a regra 3 continua valendo.

   A mesma lista também entra pela tela **Usuários → Importar CSV** (`/identity/usuarios/importar`,
   só o administrador), sem acesso ao servidor: mesmo cabeçalho, mesmas regras e mesmo resultado,
   com a diferença de que a tela mostra as linhas com erro e grava só as válidas (o script para
   tudo). A tela não mostra o `usuario_id_qion` de cada chave: no DE-PARA, escolher o usuário pelo
   nome.

   Administrador que também atende: a linha dele na lista leva o e-mail do administrador; o script
   mostra `existente` com o `usuario_id_qion` do administrador e, no DE-PARA, a chave dele aponta
   para o administrador. Nunca pôr o e-mail do administrador na linha de outra pessoa (e-mail é
   único).

   Profissional que também está no `01` (mesmo CPF): na importação, a linha do `01` é ligada à
   pessoa criada pelo script, sem sobrescrever os dados dela (ocorrência `info` no diagnóstico,
   `carregar` em `app/services/implantacao/loader_pessoas.py`); ficam o nome e o e-mail da lista, e
   telefone, nascimento e endereço do legado não entram para essa pessoa. Se a pessoa já existia
   antes do script, ele mostra `novo (pessoa já cadastrada)` e liga o usuário a ela. Avisar a
   clínica, que completa o cadastro à mão se quiser.
3. Ligar a importação no card "Importação de dados" de `/identity/configuracoes` (administrador).
4. O cliente gera os arquivos e a pasta `anexos/`, compacta, confere com o pré-validador
   (`docs/manual_exportacao_legado.md` §7) e envia em `/implantacao/pacotes`. Na assessoria da
   regra 4, o envio do teste pode ser feito pela equipe QiON, com a cópia do pacote só na máquina
   da operação.
   Quando o pré-validador acusa extensão fora da lista no `06` ou no `10`, a operação corrige pelo
   conteúdo antes do envio, na máquina dela (Python 3.10 ou mais novo, só a biblioteca padrão):

   ```
   python scripts/corrigir_extensao_anexos_pacote.py <pacote>.zip <pasta de saída nova>
   cd <pasta de saída nova>
   7z u <caminho do pacote>.zip 06_agendamento_anexos.csv 10_paciente_anexos.csv
   7z t <caminho do pacote>.zip
   ```

   O script não muda o pacote nem os anexos. Lê os primeiros bytes de cada anexo do `06` e do `10`:
   mantém a linha que o QiON já aceita; grava em `nome_original` a extensão do tipo reconhecido
   (`.jfif` vira `.jpg`; nome sem extensão ganha a extensão no fim); tira do CSV a linha cujo
   conteúdo não é de um tipo da lista (vídeo `.mov`, `.7z`, texto sem extensão, `.stl` ou `.mp4` que
   não confere), e o arquivo fica em `anexos/` sem uso. Deixa como estão o anexo ausente ou acima do
   limite (100 MB para `.stl`, `.rar` e `.mp4`; 20 MB para os outros) e a imagem que ele não
   reconhece (o QiON abre a imagem para conferir). Grava na pasta de saída os dois CSV (registro sem
   mudança sai igual, byte a byte) e `extensoes_anexos.csv`, com o caminho de cada anexo alterado,
   tirado ou não conferido: fica só na máquina da operação (regra 4) e é apagado depois do go-live.
   Na tela, só contagens e extensões: passar à clínica quantos anexos ficaram fora, por tipo, para
   ela guardar esses originais fora do QiON. Saída 1 = pacote recusado, nada gravado: rodar o
   pré-validador e corrigir com quem exporta. Depois do `7z u`, conferir o `.zip` com `7z t` (a
   saída termina em `Everything is Ok`; qualquer outra saída = refazer a cópia do pacote) e rodar o
   pré-validador de novo no `.zip` atualizado.

   Anexos que nenhum CSV cita: depois da correção de extensões (que tira linhas do CSV e deixa
   arquivos sem uso) ou logo, quando ela não é necessária, gravar uma cópia de trabalho sem eles:

   ```
   python scripts/pre_validar_pacote_implantacao.py <pacote>.zip --sem-anexos-nao-citados <pacote sem sobras>.zip
   7z t <pacote sem sobras>.zip
   python scripts/pre_validar_pacote_implantacao.py <pacote sem sobras>.zip
   ```

   O pré-validador mostra quantos arquivos e bytes nenhum CSV cita; o original não muda. O servidor
   nunca importa anexo não citado, então nada se perde e isso não é descarte (regra 6). O anexo com
   nome parecido com o de uma linha (diferença de maiúsculas ou acento) fica na cópia. A cópia leva
   os CSV iguais byte a byte, e o sha256 a anotar é o da cópia. Melhor ainda é pedir a quem exporta
   que o pacote já venha só com os anexos citados. Os erros que vão para quem exporta saem da saída
   do pré-validador, com a coluna `chave` (regra 4).

   Anotar o tamanho do `.zip`, o sha256 final (o do cliente ou o da última cópia de trabalho,
   depois da correção de extensões e da retirada dos anexos não citados) e o tempo de envio.
5. Fazer o DE-PARA de profissionais; o dry-run roda sozinho. Guardar o relatório. Erros vão para
   quem exporta (regra 4).
6. Com erros, a clínica decide: corrigir com quem exporta e enviar de novo, ou autorizar o descarte
   das linhas com erro (regra 6). O descarte valida de novo sozinho; com erro restante, repetir até
   zerar. Anotar quantas linhas saíram, por arquivo, e quem autorizou. Com zero erros, executar.
   Anotar a duração. O `mensagens_enfileiradas` da instância temporária é sempre 0 e não serve de
   medida (seção 7).
7. Conferência por amostra (seção 6).
8. Registrar o resultado na tabela do roteiro do cliente.
9. Destruir a instância no mesmo dia, com o endereço de teste desligado da origem e o certificado
   revogado (`deploy/desprovisionar_cliente.py`, runbook do provedor, Fase 6). Os backups locais da
   instância somem com ela; nada é copiado para o B2.

**Extração demorada.** Depois do envio (passo 4), o servidor junta as partes e descompacta o pacote. A tela
espera até 20 s por chamada (`_ESPERA_EXTRACAO_S` em `app/routers/implantacao.py`, item 24.143) e, enquanto a
extração não termina, chama de novo sozinha; o pacote grande não depende mais dos 120 s do nginx nem dos cerca
de 125 s da Cloudflare. Se a conexão cair nessa hora, usar "Retomar envio" na mesma tela: ela volta a perguntar
pela extração, sem mandar as partes de novo. Se a tela mostrar "Falha inesperada ao descompactar o pacote",
procurar "Falha ao descompactar o pacote em segundo plano" no log do serviço e chamar a operação.

**Validação demorada.** A confirmação do DE-PARA (passo 5) e a do descarte (passo 6) esperam o
dry-run por até 20 s (`_ESPERA_VALIDACAO_S` em `app/routers/implantacao.py`, item 24.48). Se ele terminar
antes, a tela abre o diagnóstico. Se não, abre a tela "Acompanhamento da validação", que mostra a etapa
e abre o diagnóstico sozinha quando o dry-run termina. O dry-run segue no servidor em segundo plano, como
o executar, e a tela não depende mais dos 120 s do nginx (`proxy_read_timeout` em `deploy/nginx.conf`)
nem dos cerca de 125 s da Cloudflare (erro 524).
**Nunca repetir a ação nem enviar o pacote de novo** enquanto a validação estiver em andamento. Se a
tela de acompanhamento for fechada, o endereço `/implantacao/pacotes/<uuid>/painel/<id>` continua
valendo. Sem o endereço, consultar o lote mais recente:

```
ssh -i ~/.ssh/qion_deploy root@<ip> "sqlite3 -readonly /var/qion/data/qion.db 'SELECT id, modo, status, iniciado_em, finalizado_em FROM implantacao_lotes ORDER BY id DESC LIMIT 3;'"
```

`em_andamento`: esperar e consultar de novo. `concluido`: abrir
`/implantacao/pacotes/<uuid>/diagnostico/<id>` (`dry_run`) ou `/implantacao/pacotes/<uuid>/painel/<id>`
(`executar`); o `<uuid>` está no endereço da tela do DE-PARA. `falhou`: parar e chamar a operação.
`em_andamento` por muito mais tempo que o dry-run anterior: procurar "Falha na importação em segundo
plano" no log do serviço e chamar a operação. A validação ou o executar que para no meio não fica mais
`em_andamento` para sempre (item 24.141): o lote vira `falhou`, e o resumo diz como parou (item 24.149).
Erro com o serviço no ar: o lote vira `falhou` na hora, com "Falha inesperada (…)" no resumo (entre
parênteses vem só o tipo do erro; o detalhe fica no log do serviço). Reinício do serviço ou queda do servidor no meio: o lote vira `falhou`
na subida do serviço ou no começo da próxima importação, com "processo interrompido antes do fim" no
resumo. Nos dois casos, validar de novo. Se a própria confirmação responder "Falha
inesperada ao validar o pacote montado", o erro também está no log: chamar a operação.

**A validação roda numa cópia do banco** (item 24.142): a instância segue gravando normalmente
(agenda, cadastro, mensagens) enquanto o dry-run roda. A cópia ocupa no disco o tamanho do banco até a
validação terminar. Sem espaço livre de pelo menos duas vezes o tamanho do banco, a validação falha com
"Espaço em disco insuficiente para a cópia de validação do banco": liberar espaço e validar de novo.

No ensaio geral, o cronômetro começa na exportação do legado e para no aceite. Equipe, horário e
dia da semana são os da janela.

---

## 5. Janela definitiva (J) — por instância, na produção

Antes do dia: usuários dos profissionais criados e ativos na produção, com a mesma lista e o
mesmo script da seção 4, passo 2 (o DE-PARA fica igual ao do ensaio); o acesso de cada um sai
depois pelo botão "Enviar código de verificação" em `/identity/usuarios/<id>` (código por
WhatsApp ou e-mail), quando a clínica quiser; WhatsApp conforme a decisão da seção 7; backup
diário e cópia no B2 funcionando (`docs/runbook_deploy_producao_beta.md` Fase 7).

1. Confirmar com o cliente o congelamento do legado (etapa C).
2. O cliente exporta, gera os arquivos, confere com o pré-validador e registra o sha256 do `.zip`
   (o da última cópia de trabalho da seção 4, passo 4, quando houver correção de extensões ou
   retirada de anexos não citados).
3. Backup antes, com nome próprio (seção 8): `<data>-pre-importacao`, local e no B2.
4. Ligar a importação no card "Importação de dados" de `/identity/configuracoes`.
5. Envio, DE-PARA igual ao do ensaio e dry-run com zero erros (com o descarte da regra 6, se a
   clínica autorizar); avisos lidos. Baixar as linhas descartadas e entregá-las à clínica.
   Validação demorada: seguir "Validação demorada" da seção 4.
6. Executar. Duração comparada com o ensaio; `mensagens_enfileiradas` conferido com o esperado
   pela decisão da seção 7 (um lembrete por consulta futura com telefone, nas opções (a) e (b)).
   Ao terminar sem erro, o executar reanalisa o banco (`ANALYZE`, as estatísticas do SQLite), para
   as listas não ficarem lentas com a estatística de antes da carga.
7. Conferência por amostra (seção 6) e aceite do cliente por escrito.
8. Desligar a importação no mesmo card e fazer o backup depois: `<data>-pos-importacao`, local e no B2.
9. **Go/no-go:** sem aceite até a hora-limite do roteiro do cliente, restaurar o backup de antes
   (`docs/manual_implantacao.md` §5) e o cliente segue no legado até uma nova janela.

---

## 6. Conferência por amostra

- Contagens do relatório = linhas de dados de cada arquivo (sem o cabeçalho), menos as ignoradas
  com motivo no relatório.
- 10 pacientes sorteados pelo cliente, comparados com o legado: cadastro, agendamentos,
  prontuários e anexos (abrir cada anexo).
- Todos os agendamentos da primeira semana depois do go-live, comparados com a agenda do legado.
- 3 prontuários e 3 documentos longos, com acentos.
- Todos os avisos (sobreposição de horário e limpeza de rodapé) lidos.
- Nome repetido na lista "Este número também está em" (cadastro da pessoa) vem do legado quando o
  `01` tem pessoas com o mesmo nome e o mesmo telefone; não é defeito da tela. Contar esses grupos
  antes da rodada e combinar com o cliente se a exportação os junta (regras de exportação do
  roteiro).
- Abrir `/agendamentos/` e `/documentos/` sem filtro e anotar o tempo de cada uma. Mais de 2 s:
  reanalisar o banco à mão (seção 8) e abrir de novo; seguir só com as duas abaixo de 2 s. No
  `/var/log/nginx/qion_timing.log`, nenhum `499` nem tempo acima de 5 s nessas rotas depois do
  executar.

---

## 7. Mensagens automáticas de WhatsApp na importação

Agendamento importado com `status` `agendado` ou `confirmado` e início no futuro gera só o lembrete
da véspera, sem a confirmação imediata (decisão de 10/11/2026;
`carregar` em `app/services/implantacao/loader_agendamentos.py`); o relatório mostra o total em
`mensagens_enfileiradas`. O lembrete só é criado quando a instância tem um modelo de mensagem
aprovado ligado à finalidade `lembrete_consulta`; sem ele, nada é criado, só um aviso no log
(`enfileirar_mensagem` em `app/repositories/atendimento.py`). Por isso o `mensagens_enfileiradas` de uma instância
temporária, sem WhatsApp, é sempre 0 e não serve de medida: a base da decisão é a contagem, no `04`,
das linhas com `status` `agendado` ou `confirmado` e início depois da data da janela (cada uma gera
até 1 mensagem, se o paciente tiver telefone). Consulta cuja véspera, no horário dela, já passou
quando o `--executar` termina recebe o lembrete logo em seguida, como no agendamento pela tela.
Toda pessoa importada com telefone válido, paciente ou não, recebe consentimento automático
(`docs/manual_implantacao.md` §1); o celular sem o 9 é gravado com o 9, como no cadastro pela tela.

Todo dia às 8h, a rotina de lembretes cria o lembrete das consultas do dia seguinte com `status`
`agendado` ou `confirmado` que ainda não têm lembrete, só para paciente com telefone e
consentimento (`enfileirar_lembretes_dia_seguinte` em `app/whatsapp/scheduler.py`; o horário está em
`proximo_horario_lembretes`, no mesmo arquivo); sem modelo aprovado, ela
também não cria nada. Decisão, por cliente, antes do ensaio:

- **(a)** WhatsApp configurado, com os modelos aprovados, antes da janela: o lembrete de cada
  consulta futura entra na fila no `--executar`, para a véspera da consulta; a rotina das 8h não o
  repete.
- **(b)** Quem exporta grava a agenda futura como `confirmado` (início comparado com o momento da
  exportação, no horário local da clínica). Desde 10/11/2026 o efeito nas mensagens é o mesmo de
  (a): a importação cria o lembrete de cada consulta futura, inclusive das do dia seguinte. Exportar
  logo antes da importação.
- **(c)** Sem WhatsApp até o go-live: a importação não cria mensagem nenhuma; quando o WhatsApp for
  ligado, só a rotina das 8h passa a criar os lembretes.

Número novo do WhatsApp Business começa com limite diário de conversas iniciadas pela empresa;
confira o limite da conta do cliente antes de escolher (a).

---

## 8. Comandos de referência

Ligar e desligar a importação: card "Importação de dados" de `/identity/configuracoes`, com o
administrador logado; não precisa reiniciar. Desde a versão com a migration 090 (item 24.44), o sistema
não lê mais a linha `QUION_IMPLANTACAO_AUTOATENDIMENTO_HABILITADA` do `/opt/qion/.env`; nos servidores
que ainda a têm, ela pode sair à mão:

```bash
ssh -i ~/.ssh/qion_deploy root@<ip> "sudo -u qion sed -i '/^QUION_IMPLANTACAO_AUTOATENDIMENTO_HABILITADA=/d' /opt/qion/.env"
```

Reanalisar o banco à mão (o executar já faz isso ao terminar; serve quando uma lista continua
lenta na conferência da seção 6):

```bash
ssh -i ~/.ssh/qion_deploy root@<ip> 'sudo -u qion sqlite3 /var/qion/data/qion.db "ANALYZE;"'
```

Logs antigos da importação (item 24.66). Até a versão com a migration 088, as ocorrências da importação
gravavam no texto o CPF, a data de nascimento e o telefone das linhas com problema, na tabela de ocorrências e
no arquivo `/var/qion/data/logs/implantacao_<lote>.log`. A migration 088 limpa a tabela ao instalar a versão; o
arquivo sai à mão, uma vez em cada servidor que já recebeu importação, depois de instalada essa versão. Pode
não haver nenhum: o `ls` avisa que não achou arquivo, o `rm -f` não faz nada e o `SELECT` segue valendo.

```bash
ssh -i ~/.ssh/qion_deploy root@<ip>
ls -l /var/qion/data/logs/implantacao_*.log
rm -f /var/qion/data/logs/implantacao_*.log
sudo -u qion sqlite3 /var/qion/data/qion.db "SELECT COUNT(*) FROM implantacao_ocorrencias WHERE mensagem LIKE 'CPF ''%' OR mensagem GLOB 'CPF [0-9]*' OR mensagem LIKE 'Telefone ''%' OR (campo = 'data_nascimento' AND mensagem LIKE 'Data inválida: %');"
```

O `SELECT` tem de dar `0`; outro número: parar e avisar, sem apagar nada da tabela. As cópias do banco nos
backups (30 dias no servidor; no B2, pelo ciclo de vida da Fase 7.1 de `docs/runbook_deploy_producao_beta.md`)
ainda têm o texto antigo até saírem pela retenção.

Backup com nome próprio. O `deploy/backup.sh` grava em `/var/qion/backups/<data>` e uma segunda
execução no mesmo dia escreve na mesma pasta; por isso a pasta é renomeada logo depois. No B2 vai só o
banco da guarda: as pastas de arquivos já foram para o caminho fixo `arquivos/` no próprio `backup.sh`:

```bash
ssh -i ~/.ssh/qion_deploy root@<ip> "
  cd / &&
  sudo -u qion /opt/qion/deploy/backup.sh &&
  D=\$(date +%Y-%m-%d) &&
  sudo -u qion mv /var/qion/backups/\$D /var/qion/backups/\$D-pre-importacao &&
  sudo -u qion env RCLONE_CONFIG=/etc/qion/rclone.conf rclone copyto /var/qion/backups/\$D-pre-importacao/qion.db \
    b2:\$(cat /etc/qion/b2-destino)/\$D-pre-importacao/qion.db
"
```

Para o backup depois, troque `pre` por `pos`. Pastas com sufixo de hífen não entram na limpeza
automática de 30 dias (o `find` do `deploy/backup.sh` só pega `AAAA-MM-DD` e as cópias com ponto,
`AAAA-MM-DD.<sufixo>`); apagar à mão depois do aceite definitivo do cliente.
