# Manual de Implantação — Migração Técnica de Sistema Legado (Fluxo 2)

Procedimento operacional para o técnico responsável por migrar dados históricos de um
sistema legado para o QiON na implantação de um novo cliente. Especificação normativa
completa em `docs/especificacao_rotinas_importacao.md` (§4); racional de arquitetura (registro
histórico) em `docs/archive/parecer_tecnico_rotinas_importacao.md`.

Testes de importação e janela definitiva de cada cliente: `docs/runbook_importacao_legado.md`.

**Pré-requisitos:**
- Aplicação QiON **parada** (o script acessa o banco diretamente via `app.database.get_connection()`).
- Setup inicial do QiON já concluído (`/identity/setup`) e todos os usuários QiON que serão donos de
  agendamentos/prontuários/documentos importados já criados e **ativos** (`usuarios.ativo = 1`). O
  pipeline não cria usuários novos — apenas mapeia cada profissional do sistema legado para um usuário
  QiON já existente via `00_profissionais.csv` (§1). Não há mais restrição de "exatamente um usuário
  ativo": o QiON é multiusuário desde a v1.25.0 (`docs/especificacao_identity_multiusuario.md`).
  Para criar esses usuários a partir de uma lista (chave do legado, nome, e-mail e CPF), ativos, sem
  senha e sem envio de mensagem: `scripts/criar_profissionais_implantacao.py`
  (`docs/runbook_importacao_legado.md`, seção 4, passo 2). O script recusa a lista inteira quando o
  cabeçalho não é exatamente `usuario_id_legado;nome_completo;email;cpf`, quando uma chave, um
  e-mail ou um CPF aparece em duas linhas, quando falta o e-mail, quando o e-mail é de um usuário
  inativo ou quando o CPF já pertence a um usuário com outro e-mail. Conferir a lista antes
  (runbook, seção 3). A mesma lista também entra pela tela Usuários → Importar CSV
  (`/identity/usuarios/importar`, só o administrador), que grava as linhas válidas e mostra as recusadas.
- Backup externo do `qion.db` atual já realizado pelo procedimento normal de backup do cliente
  (o script faz um backup adicional automaticamente, mas não substitui a rotina de backup regular).

---

## 1. Preparar o pacote de implantação

O pacote é um diretório contendo 11 arquivos CSV numerados (formato canônico: UTF-8 com ou sem BOM,
delimitador `;`, aspas duplas RFC 4180 para campos com `;`, aspas ou quebras de linha) e uma
subpasta `anexos/` com os arquivos físicos referenciados por `06_agendamento_anexos.csv` e por
`10_paciente_anexos.csv`.

**Quem exporta os dados do legado** segue `docs/manual_exportacao_legado.md` (formato, seleção, anexos,
exportação do PostgreSQL e o pré-validador `scripts/pre_validar_pacote_implantacao.py`). No envio pela
tela (§1a) o pacote **não** precisa do `00_profissionais.csv`: o DE-PARA grava o arquivo
(`gerar_csv_profissionais` em `app/services/implantacao/mapeamento_usuarios.py`) e substitui o que vier no `.zip`; quem exporta
gera só os arquivos `01` a `10` e a pasta `anexos/`.

> **Atenção — mudança de estrutura do pacote:** `10_paciente_anexos.csv` é **obrigatório** desde esta
> versão (pode conter zero linhas de dados, apenas o cabeçalho) e o hash do pacote (`calcular_hash`)
> muda de valor. Pacotes já gerados antes desta mudança precisam ser regenerados com o novo arquivo
> antes de rodar `--dry-run`/`--executar` novamente.

```
pacote_implantacao/
├── 00_profissionais.csv
├── 01_pessoas.csv
├── 02_pacientes.csv
├── 03_servicos.csv
├── 04_agendamentos.csv
├── 05_agendamento_servicos.csv
├── 06_agendamento_anexos.csv
├── 07_prontuarios.csv
├── 08_documentos.csv
├── 09_operadoras.csv
├── 10_paciente_anexos.csv
└── anexos/
    ├── arquivo1.pdf
    └── ...
```

| Arquivo | Cabeçalho |
|---|---|
| `00_profissionais.csv` | `usuario_id_legado;usuario_id_qion` — de-para puro entre o profissional do sistema legado e um usuário QiON já existente e ativo; não cria linha em nenhuma tabela de negócio |
| `01_pessoas.csv` | `id_legado;cpf;nome_completo;data_nascimento;sexo;email;telefone;cep;logradouro;numero;complemento;bairro;cidade;estado` |
| `02_pacientes.csv` | `id_legado;pessoa_id_legado;codigo_legado;observacoes` |
| `03_servicos.csv` | `codigo;descricao` |
| `04_agendamentos.csv` | `id_legado;usuario_id_legado;paciente_id_legado;data_hora_inicio;data_hora_fim;observacoes;status;operadora_id_legado` — `operadora_id_legado` vazio grava `operadora_id = NULL` (particular); preenchido é resolvido contra `09_operadoras.csv`, e valor não mapeado é erro de linha |
| `05_agendamento_servicos.csv` | `agendamento_id_legado;servico_codigo;quantidade;valor_unitario` |
| `06_agendamento_anexos.csv` | `agendamento_id_legado;arquivo_origem;nome_original` (`arquivo_origem` relativo a `anexos/`) |
| `07_prontuarios.csv` | `id_legado;agendamento_id_legado;paciente_id_legado;conteudo;data_atendimento;hora_inicio;hora_fim` |
| `08_documentos.csv` | `id_legado;usuario_id_legado;pessoa_id_legado;titulo;tipos_compativeis;conteudo;data_hora_emissao` |
| `09_operadoras.csv` | `id_legado;nome` — obrigatório (aceita zero linhas de dados); carregado antes de `04_agendamentos.csv` na execução do pipeline, apesar do sufixo numérico do arquivo. Nome já existente (comparação insensível a maiúsculas/acentos) é reaproveitado, não duplicado. |
| `10_paciente_anexos.csv` | `paciente_id_legado;usuario_id_legado;data_aquisicao;arquivo_origem;nome_original` — obrigatório (aceita zero linhas de dados); anexo direto do paciente (sem agendamento associado); `usuario_id_legado` opcional (vazio grava `criado_por = NULL`); `arquivo_origem` relativo a `anexos/`, mesma subpasta de `06_agendamento_anexos.csv` |

Todas as colunas `*_legado` carregam identificadores do sistema de origem — servem apenas para
o de-para interno da migração (`implantacao_mapa`); nunca são gravadas como identificador final.
`usuario_id_legado` em `04_agendamentos.csv` e `08_documentos.csv` é resolvido contra o mapeamento de
`00_profissionais.csv`; `agendamento_anexos` e `prontuarios` não têm coluna própria de usuário — herdam
o dono do agendamento a que pertencem. Em `10_paciente_anexos.csv`, `usuario_id_legado` tem coluna
própria mas é opcional: vazio grava `criado_por = NULL`; preenchido é resolvido contra o mesmo mapa de
`00_profissionais.csv`.

Em `04_agendamentos.csv`, o campo `status` deve refletir o histórico real do sistema legado (não é
mais gravado fixo como `concluido`); valores fora do domínio `agendado, confirmado, em_espera,
em_atendimento, concluido, faltou, remarcado, desmarcado, cancelado` são rejeitados linha a linha,
como erro que bloqueia o `--executar` até correção do pacote.

**Mensagens automáticas de WhatsApp:** todo agendamento importado com `status` `agendado` ou
`confirmado` e `data_hora_inicio` no futuro (em relação ao momento da execução do `--executar`) gera
só o lembrete da véspera, enfileirado em `mensagem_fila`; a confirmação imediata do fluxo interativo
não é enviada na importação (decisão de 10/11/2026). Importação de agenda histórica (datas passadas) nunca
dispara essas mensagens. Para que o envio efetivo não seja cancelado pelo motivo `sem_optin`, toda
pessoa importada em `01_pessoas.csv` com telefone válido (o celular sem o 9 é gravado com o 9)
recebe automaticamente consentimento de
WhatsApp (`origem=importacao`), como no cadastro pela tela — inclusive quem não é paciente (um
responsável, por exemplo). O paciente cuja pessoa já existia no banco (mesmo CPF) também recebe,
pelo telefone já cadastrado. Um opt-in já revogado manualmente pela pessoa, neste ou
em outro número, nunca é sobrescrito.

Regras de negócio por entidade, decisões de projeto (mapeamento de usuário/profissional,
tratamento de sobreposição de agenda, prontuário órfão, etc.) e a allowlist de anexos estão
detalhadas em `docs/especificacao_rotinas_importacao.md` §4.5.

### Erros comuns de exportação (planilha)

Validados numa implantação real de teste (`docs/relatorio_validacao_implantacao.md`) — verifique antes
de gerar o pacote final, especialmente se os CSVs passaram por Excel/planilha em algum momento:

- **Separador de milhar em campos `*_legado` numéricos.** O Excel formata números longos com separador
  de milhar (`.`) ao salvar/reabrir a planilha, e a precisão de ponto flutuante pode destruir
  irreversivelmente IDs legados muito longos (ex. `202.507.286.887.970.000.000.000.000.000.000.000` em
  vez do ID original). Não há correção possível após a perda de precisão — exporte campos de
  identificador sempre como **texto**, nunca como número, e reexporte a linha afetada caso o dado já
  tenha sido corrompido.
- **Telefones em notação científica.** Colunas de telefone abertas/salvas no Excel sem formatação de
  texto podem virar `5,5119E+12` em vez do número real. Mesma causa e mesma prevenção do item anterior:
  formatar a coluna como texto antes de salvar o CSV.

---

## 1a. Alternativa: autoatendimento web (sem intervenção da equipe QiON)

O cliente pode executar a migração pela própria interface web do QiON, sem precisar da equipe
QiON rodar o script CLI — ver `docs/especificacao_rotinas_importacao_autonoma.md` para a
especificação técnica completa.

**Pré-requisito:** a importação precisa estar ligada no card "Importação de dados" de
`/identity/configuracoes`, que só o administrador vê (item 24.44). Ela começa desligada, e cada
liga/desliga fica na auditoria. Desligada, as rotas `/implantacao/*` respondem 404. Durante uma
execução, o sistema não aceita gravação nenhuma, nem o desligar: desligue depois que ela terminar.

**Acesso:** administrador da instância, tela de envio do pacote em `/implantacao/pacotes`
(`app/templates/implantacao/envio.html`, desde a PR #121; na `v1.60.0` existem só as rotas de envio,
sem a tela).

**Fluxo resumido:** upload do pacote (`.zip` com os arquivos `01` a `10` da Seção 1 e a pasta `anexos/`
na raiz, sem `00_profissionais.csv`) → wizard de mapeamento de usuários (DE-PARA) e origem dos dados →
dry-run automático com diagnóstico → confirmação (frase de confirmação obrigatória se a instância
tiver mais de 5 pacientes) → execução com painel de acompanhamento em tempo real → conclusão com
log de auditoria.

**Erros e descarte autorizado:** a execução só libera com zero erros. Com erros, a tela de diagnóstico
mostra, por arquivo, quantas linhas saem por erro da própria linha e quantas por depender de uma linha
descartada (por exemplo, os agendamentos de um paciente com erro). Com autorização expressa da clínica,
o administrador informa o nome de quem autorizou, digita `DESCARTAR LINHAS` e confirma: o QiON tira
essas linhas do pacote enviado, registra o descarte (tabela `implantacao_descartes`, ligada ao lote, e
trilha de auditoria em `/identity/usuarios/auditoria`) e valida de novo; com erro restante, repete-se.
As linhas descartadas ficam para baixar na tela de diagnóstico e no painel da execução: um `.zip` com um
CSV por arquivo, no layout original, e `motivos.csv` (arquivo, linha, motivo e tipo de erro, sem valores).
Erro de estrutura (arquivo ou cabeçalho) e erro do DE-PARA (`00`) não podem ser descartados: corrija o
pacote ou refaça o mapeamento. O descarte existe só na web; a linha de comando não descarta linhas.

**Nova importação da mesma base (item 24.45):** o DE-PARA pede a origem dos dados, o nome da base do sistema
legado (a tela sugere as já usadas nesta instância). O QiON guarda, por origem, a chave legada de cada pessoa,
paciente, operadora, agendamento, prontuário e documento importado (tabela `implantacao_chaves`, migração 089).
Numa nova importação com a mesma origem, o que já entrou é pulado (contagem "Já importados antes (pulados)") e
só o novo é gravado; assim dá para importar depois as linhas corrigidas, ou uma exportação mais recente da mesma
base. Os serviços e os anexos de um agendamento já importado também são pulados; o anexo de um paciente já
importado é pulado quando o paciente já tem um anexo com o mesmo nome e o mesmo tamanho. Registro importado antes
e apagado depois não volta: a linha vira aviso e é pulada, e também as linhas que dependem dela. Cadastro mesclado
depois leva o que é novo ao cadastro que ficou. Registro que mudou no sistema legado depois de importado não é
atualizado. Outra origem não pula nada. O nome da origem vale sem diferenciar maiúsculas nem acentos:
"IMPORTACAO INICIAL" é a mesma origem que "Importação inicial" (item 24.122). As importações feitas antes da
migração 089 ficam na origem "Importação inicial".

A confirmação do DE-PARA e a do descarte esperam a validação inteira (pode levar minutos): a tela mostra
"Processando…" e trava o botão até a resposta, para não disparar uma segunda validação.

**Diferenças em relação ao fluxo CLI:** o pacote inicial não precisa conter
`00_profissionais.csv` (gerado pelo wizard); não há flag `--dry-run`/`--executar` separada — o
dry-run roda automaticamente e a execução real exige confirmação explícita na UI; retenção de
temporários e limpeza pós-sucesso seguem a mesma política do CLI (7 dias corridos via
`purge_loop`, ou remoção imediata em caso de sucesso).

**Quando usar CLI em vez de web:** instâncias sem a feature flag habilitada, ou quando a equipe
QiON preferir operar diretamente (ex.: pacotes muito grandes, diagnóstico mais aprofundado
necessário).

---

## 2. Rodar `--dry-run` e revisar o relatório

Sempre o primeiro passo — nunca altera o banco nem a pasta de anexos:

```
python scripts/implantacao.py --pacote /caminho/para/pacote_implantacao --origem "Nome da base" --dry-run
```

(`--dry-run` é o padrão; pode ser omitido.) `--origem` é o nome da base legada, o mesmo usado na tela para essa
base: com ele, uma nova importação da mesma base pula o que já entrou (§1a). Sem `--origem`, nada é pulado nem
guardado para a próxima importação.

Ao final, revise:
- A saída no terminal (contagens por entidade, total de erros/avisos).
- O relatório em texto: `QUION_DATA_DIR/logs/implantacao_<lote_id>.log`.
- Se necessário, consulte `implantacao_ocorrencias` diretamente no banco (`sqlite3 qion.db`)
  filtrando por `lote_id` para o detalhe completo linha a linha.

**Qualquer ocorrência de severidade `erro` bloqueia o `--executar` seguinte.** Corrija o pacote
(dados de origem, planilha de exportação, etc.) e rode `--dry-run` novamente até o relatório
não apresentar erros. Ocorrências de severidade `aviso` (ex.: sobreposição de horário histórica,
heurística de limpeza de rodapé/assinatura aplicada em documentos, linha horizontal `<hr>` no
conteúdo, imagem externa removida) não bloqueiam, mas devem ser
revisadas manualmente após a implantação.

---

## 3. Rodar `--executar`

Só depois de um `--dry-run` limpo (zero erros) do **mesmo pacote** (mesmo conteúdo — o script
identifica o pacote por hash SHA-256 dos 11 CSVs; qualquer alteração no pacote exige novo dry-run):

```
python scripts/implantacao.py --pacote /caminho/para/pacote_implantacao --origem "Nome da base" --executar
```

Use a mesma `--origem` do dry-run: com outra, a execução é recusada.

O script, nesta ordem:
1. Confirma o gate (dry-run concluído sem erros para este hash exato de pacote).
2. Faz checkpoint do WAL e copia `qion.db` para `qion.db.pre-implantacao-<timestamp>`
   no mesmo diretório de dados — **backup automático, não pule esta etapa nem a remova**.
3. Roda o pipeline completo (profissionais → pessoas → pacientes → serviços → agendamentos →
   agendamento_serviços → anexos → prontuários → documentos → anexos de paciente) numa única
   transação.
4. Grava tudo (dados + relatório) se, e somente se, esta execução também não encontrar erro.

Se o `--executar` falhar por qualquer motivo (condição anormal — I/O, disco cheio, etc.), o
banco e os anexos já copiados nesta execução voltam automaticamente ao estado anterior
(rollback da transação + remoção dos arquivos físicos via manifesto de compensação). O lote
fica registrado com `status='falhou'` em `implantacao_lotes`; corrija a causa raiz e repita o
processo a partir do `--dry-run`.

Se o processo for interrompido abruptamente (queda de energia, kill do processo) durante um
`--dry-run` ou um `--executar`, a subida do serviço e a **próxima** execução do script (dry-run ou
executar) acham o lote que ficou `em_andamento` sem execução viva (a trava
`QUION_DATA_DIR/implantacao_<lote_id>.vivo`, que o pipeline segura do começo ao fim, está livre),
removem os arquivos pendentes do manifesto de compensação, se houver, e marcam o lote como `falhou`
antes de prosseguir (item 24.141).

---

## 4. Verificar o relatório final

Após um `--executar` bem-sucedido, confira:
- O relatório em `QUION_DATA_DIR/logs/implantacao_<lote_id>.log` (contagens finais, duração).
- Avisos registrados (`implantacao_ocorrencias`, severidade `aviso`) — em especial:
  - Sobreposições de horário em agendamentos históricos (dado importado sem bloqueio, D2).
  - Aplicações da heurística de limpeza de rodapé/assinatura legada em documentos e documentos
    com linha horizontal (`<hr>`) — revisar o conteúdo importado manualmente.
  - Imagens com endereço externo ou embutidas removidas de documentos e prontuários.
- Suba a aplicação QiON e confira uma amostra dos dados migrados na interface (pacientes,
  agendamentos concluídos, prontuários, documentos com o selo "Importado", somente leitura).

---

## 5. Restauração manual a partir do backup físico

Em caso de corrupção catastrófica do banco após uma implantação (cenário fora do rollback
automático da transação — ex.: o próprio arquivo `qion.db` foi corrompido por um problema de
disco):

1. Pare a aplicação QiON, se estiver rodando.
2. Localize o backup mais recente relevante: `QUION_DATA_DIR/qion.db.pre-implantacao-<timestamp>`.
3. Renomeie ou mova o `qion.db` corrompido para um local seguro (não delete — pode conter
   pistas para diagnóstico).
4. Copie o backup de volta para `QUION_DATA_DIR/qion.db`.
5. Verifique a integridade: `sqlite3 qion.db "PRAGMA integrity_check;"` deve retornar `ok`.
6. Suba a aplicação e confirme que os dados anteriores à implantação foram restaurados.
7. Investigue a causa raiz antes de tentar a implantação novamente (disco, permissões, espaço
   livre) e repita o processo a partir do `--dry-run`.

Anexos gravados durante a implantação que originou o backup **não são revertidos** por esta
restauração manual do banco (a restauração cobre apenas o SQLite) — se for necessário reverter
também os arquivos físicos, use o manifesto de compensação da execução em questão (se ainda
presente em `QUION_DATA_DIR/implantacao_<lote_id>.compensacao.json`) ou remova manualmente os
arquivos referenciados em `agendamento_anexos.caminho_arquivo`/`caminho_preview` daquele lote.
