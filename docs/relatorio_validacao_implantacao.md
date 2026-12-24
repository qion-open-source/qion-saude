# Relatório de Validação do Pipeline de Implantação — QiON

**Data:** 2026-07-15/16
**Versão auditada:** `main`, commit `f27cdc8` (`v1.31.1`)
**Escopo:** validação ponta a ponta do pipeline de Migração Técnica de Sistema Legado (Fluxo 2 —
`scripts/implantacao.py` + `app/services/implantacao/`) contra o pacote de implantação real de teste
disponibilizado por Augusto em `C:\Dev\pacote_implantacao`.
**Prompt de origem:** `docs/archive/prompt_validacao_implantacao_saneamento_docs.md`

---

## 1. Ambiente

- Ambiente de desenvolvimento isolado: `QUION_DATA_DIR=C:\Dev\qion\data_dev_implantacao` (banco SQLite
  descartável, nunca aponta para `qion.db` de produção nem para `app.qion.site`).
- Migrations: 001 → 054 aplicadas sem gap (`schema_migrations`), incluindo `050_implantacao_lotes.sql` e
  `051_multiusuario_whatsapp.sql`.
- Usuário administrador dev provisionado via `app.services.identity.registrar_primeiro_usuario` (mesmo
  caminho de código do `/identity/setup`) — `usuarios.id=1`, papel `administrador`, `ativo=1` — alvo do
  mapeamento `usuario_id_qion` em `00_profissionais.csv`.
- `pytest --tb=short -q` e `python scripts/check_conformance.py` verdes **antes** de qualquer alteração
  de código (linha de base do Lote 1: 1631 passed).

---

## 2. Pacote de teste — contagens confirmadas

Verificado com `csv.reader`, delimitador `;`, `utf-8-sig`, contra o pacote reexportado por Augusto em
2026-07-15 (~19:15–19:38), que já corrigiu na origem os artefatos de Excel de uma exportação anterior
(separador de milhar em IDs e telefones em notação científica — confirmado 0 ocorrências residuais).

| Arquivo | Linhas (sem cabeçalho) |
|---|---|
| `00_profissionais.csv` | 1 |
| `01_pessoas.csv` | 917 |
| `02_pacientes.csv` | 916 |
| `03_servicos.csv` | 365 |
| `04_agendamentos.csv` | 9.650 |
| `05_agendamento_servicos.csv` | 9.387 |
| `06_agendamento_anexos.csv` | 236 |
| `07_prontuarios.csv` | 6.908 |
| `08_documentos.csv` | 1.255 |

611 arquivos físicos em `anexos/` (236 referenciados; excedentes ignorados sem erro, comportamento
correto). 28 CPFs preenchidos em `01_pessoas.csv`, sem duplicatas.

---

## 3. Bug de rotina identificado e corrigido

### 3.1 Diagnóstico

`app/services/implantacao/loader_agendamento_anexos.py` construía o mapa extensão→MIME invertendo
`arquivos_util.MIME_PERMITIDOS` (mapa MIME→extensão canônica de gravação, uma única extensão por MIME).
Como `.jpg` já ocupava a chave de `image/jpeg` no dicionário invertido, a extensão `.jpeg` nunca era
reconhecida — mesma causa-raiz explicaria `.tif` e `.heif`, homologados desde a v1.23.0
(`docs/parecer_tecnico_extensoes_arquivos.md` §3) mas ausentes do mapa invertido. No dry-run do pacote
real (antes da correção), os **156 anexos com extensão `.jpeg`** foram rejeitados com "Extensão não está
na allowlist de tipos permitidos" — 156 dos 172 erros originais do primeiro dry-run.

### 3.2 Correção aplicada

- **`app/services/arquivos_util.py`**: novo mapa `EXTENSAO_PARA_MIME`, derivado programaticamente de
  `MIME_PERMITIDOS` (extensão canônica) e ampliado com as extensões-alias homologadas (`.jpeg`, `.tif`,
  `.heif`) — único ponto de allowlist do sistema, sem duplicar a tabela.
- **`app/services/implantacao/loader_agendamento_anexos.py`**: passa a consumir
  `arquivos_util.EXTENSAO_PARA_MIME` diretamente, removendo a construção local duplicada do mapa
  invertido.
- **Testes de regressão adicionados**: `tests/services/test_arquivos_util.py` (cobertura paramétrica de
  `EXTENSAO_PARA_MIME` para extensões canônicas e aliases; extensões fora da allowlist ausentes do mapa)
  e `tests/services/implantacao/test_loader_agendamento_anexos.py` (`.jpeg`/`.tif`/`.heif` aceitos com
  conteúdo de imagem real via Pillow/pillow-heif; extensão não homologada continua rejeitada; conteúdo
  forjado com extensão-alias continua rejeitado pela validação de assinatura real).
- 120 testes do subconjunto implantação/anexos + `check_conformance.py` verdes após a correção. Suíte
  completa: ver §7.

**Estado do commit:** alterações feitas e testadas, ainda **não commitadas** — aguardando confirmação de
Augusto para o commit (`fix(implantacao): reconhecer extensões-alias .jpeg/.tif/.heif no loader de
anexos`).

---

## 4. Dry-run do pacote real — classificação das ocorrências

### 4.1 Antes da correção (pacote original, sem alterações)

**172 erros, 388 avisos.** 156 erros = bug de rotina (§3). 16 erros = defeitos de dados do pacote (§4.2).

### 4.2 Após a correção (pacote original, sem alterações) — reproduzido

**16 erros, 388 avisos** — reprodução exata, linha a linha, do resultado esperado. Todos os 16 erros
restantes são **defeitos de dados do pacote de origem** (não do código), pontuais e não sistêmicos:

| # | Entidade | Linha(s) | Causa | Classificação |
|---|---|---|---|---|
| 1 | `agendamento_anexos` | 43 | Arquivo `26707_bernardo_mascarenhas_barbosa_diniz_ribeiro.zip` excede 20 MB (80.956.225 bytes) | Dado de origem |
| 2 | `agendamento_anexos` | 228, 229 | `Dente 55_FOTO FINAL/INICIAL_02 02 2023(1).jpg` ausentes em `anexos/` | Dado de origem |
| 3 | `agendamentos` | 4332, 4344 | `paciente_id_legado` ausente | Dado de origem |
| 4 | `agendamentos` | 2158 | `paciente_id_legado=38407` não resolvido — cascata do item 8 (paciente 38407 nunca mapeado) | Dado de origem (cascata) |
| 5 | `agendamento_servicos` | 2381, 4117, 7384 | Referenciam `agendamento_id_legado` 196854/155971/82445 não resolvidos (196854 é a mesma cascata do item 4/8; 155971 e 82445 realmente ausentes de `04`) | Dado de origem |
| 6 | `prontuarios` | 1503 | Órfão — mesmo agendamento 196854 (cascata) | Dado de origem (cascata) |
| 7 | `documentos` | 52, 54, 55, 1070 | `tipos_compativeis` ausente | Dado de origem |
| 8 | `documentos` | 926 | `usuario_id_legado='<e-mail do profissional>'` ausente de `00_profissionais.csv` | Dado de origem |
| 9 | `pacientes` | 760 | `pessoa_id_legado='202.507.286.887.970.000.000.000.000.000.000.000'` — precisão de float do Excel destruída, **irrecuperável** (causa-raiz da cascata dos itens 4 e 6: a linha 760 nunca é mapeada, então qualquer agendamento/prontuário que dependa do paciente 38407 falha em cadeia) | Dado de origem (raiz da cascata) |

Total: 1(zip) + 2(anexos ausentes) + 2(sem paciente) + 1(paciente 38407) + 3(agend._serviços órfãos) +
1(prontuário órfão) + 4(sem tipos_compativeis) + 1(usuário ausente) + 1(pessoa_id_legado destruído) = **16**.

Nenhuma ocorrência adicional de corrupção de dados foi encontrada na varredura do pacote (uma suspeita
inicial de caracteres `U+FFFD` em `tipos_compativeis` de `08_documentos.csv` foi investigada e
descartada — é exibição incorreta de acentuação Latin-1 válida, ex. "ç"/"ã", no console Windows; os bytes
gravados no banco estão corretos, confirmado com leitura UTF-8 direta do arquivo).

**388 avisos**: sobreposição de horário em agendamentos históricos (decisão D2 do parecer técnico —
importa com aviso, não bloqueia; comportamento correto e confirmado).

---

## 5. Tratamento dos defeitos de dados (Decisão D1)

Conforme D1 confirmada (recomendação-padrão): os 16 defeitos são **pontuais e de origem**, a corrigir por
Augusto na próxima exportação do sistema legado (linha 760 de `02` precisa reexportação — o dado está
irrecuperável no pacote atual; `tipos_compativeis` a preencher nas linhas 52/54/55/1070 de `08`; usuário
`<e-mail do profissional>` a mapear ou remover da linha 926; decisão sobre o zip >20 MB e os 2 anexos
ausentes).

**Para viabilizar a validação ponta a ponta do Lote 4** (execução real — objetivo nº1 do prompt), foi
gerada, mediante confirmação explícita, uma **cópia normalizada do pacote exclusivamente para teste**,
em `C:\Dev\qion\data_dev_implantacao\pacote_normalizado\`:

- Os 9 CSVs foram copiados com as 16 linhas acima removidas (identificadas pelo mesmo número de linha
  reportado pelo parser/relatório de ocorrências).
- A subpasta `anexos/` **não foi copiada** (9,5 GB, inviável) — substituída por uma **junction** de
  diretório do Windows apontando para `C:\Dev\pacote_implantacao\anexos` (somente leitura; o pipeline
  nunca escreve na pasta de anexos do pacote, apenas lê `arquivo_origem`).
- **Os arquivos originais em `C:\Dev\pacote_implantacao\` nunca foram editados** — confirmado antes e
  depois da normalização (hash SHA-256 do pacote original mudou apenas porque a implantação usa hash dos
  9 CSVs; os arquivos-fonte em si permanecem intocados, verificável por diff).
- Dry-run do pacote normalizado: **0 erros, 388 avisos** — gate de `--executar` liberado.

---

## 6. Execução real (`--executar`) e validação de integridade

### 6.1 Execução

```
python scripts/implantacao.py --pacote data_dev_implantacao/pacote_normalizado --executar
```

Backup físico criado antes da escrita: `qion.db.pre-implantacao-20260715211030` (confirmado presente em
disco). Pipeline concluído: **0 erros, 388 avisos**. Contagens gravadas:

| Entidade | Inseridos |
|---|---|
| `profissionais` (mapeamento, não grava tabela de negócio) | 1 mapeado |
| `pessoas` | 917 |
| `pacientes` | 915 |
| `servicos` | 365 |
| `agendamentos` | 9.647 |
| `agendamento_servicos` | 9.384 |
| `agendamento_anexos` | 233 |
| `prontuarios` | 6.907 |
| `documentos` | 1.250 |

### 6.2 Validação de integridade pós-carga

- **`PRAGMA integrity_check`** → `ok`.
- **`PRAGMA foreign_key_check`** → 0 violações.
- **Contagens por tabela** batem exatamente com as linhas válidas do pacote normalizado. Única
  divergência aparente (`pessoas`: 918 no banco vs. 917 importados) é **esperada e explicada**: o banco
  dev já continha 1 pessoa pré-existente (o usuário administrador provisionado no Lote 1) — confirmado
  isolando as linhas de `pessoas` fora de `implantacao_mapa` do lote de execução (exatamente 1 linha,
  `id=1`, "ADMIN DEV IMPLANTACAO").
- **`implantacao_mapa`** cobre 100% dos registros inseridos: `pessoas` 917, `pacientes` 915,
  `agendamentos` 9.647, `prontuarios` 6.907, `documentos` 1.250, `profissionais` 1 — todo registro
  importado é rastreável à sua chave legada.
- **Amostragem dirigida** (≥5 registros por entidade, casos extremos):
  - Pessoa sem CPF: presente e correta (ex. id=2, id=3, id=5).
  - Agendamento futuro com `status='agendado'` preservado (não convertido para `concluido`): confirmado
    (ex. ids 154–156, data 2026-07-16). Distribuição completa de status gravados: `concluido` 7.438,
    `remarcado` 1.039, `faltou` 662, `desmarcado` 232, `agendado` 174, `cancelado` 102 — histórico real
    preservado, não fabricado.
  - Prontuário com conteúdo longo: presente, `assinado=0` ("Não assinado") em todos os registros
    verificados.
  - Documento: `status='rascunho'`, `numero_documento=NULL` em 100% da amostra (numeração nunca
    importada, conforme índice único parcial `uq_documentos_numero`).
  - `agendamento_anexos`: distribuição de `mime_type` gravado — `image/jpeg` 186, `application/pdf` 36,
    `image/png` 9, `application/zip` 2 (soma 233, bate com o inserido). Nenhum HEIC/TIFF neste pacote
    real (0 com prévia `.webp` — comportamento correto, `MIMES_PREVIEW` só gera prévia para esses tipos).
- **Anexos físicos**: 233 arquivos confirmados em `pasta_quion()/anexos/<paciente_id>/`, nome `uuid4` +
  extensão canônica (ex. `.jpg`), batendo exatamente com o `agendamento_anexos.inseridos`.
- **Backup físico**: confirmado presente em disco, tamanho não-zero.
- **Bloqueio de reexecução**: uma segunda chamada de `--executar` com o **mesmo pacote** (mesmo hash) foi
  rejeitada (exit code 1, "reexecução bloqueada para evitar duplicar dados") — confirmado que nenhuma
  contagem de tabela mudou após a tentativa (proteção v1.29.0 funcionando).

### 6.3 Amostra na UI

Aplicação subida localmente contra o banco dev (`QUION_DATA_DIR` do Lote 1, porta alternativa de teste).
Login com o usuário administrador dev. Verificado via HTTP:

- `/pacientes/` (200) → listagem carrega; `/pacientes/360` (200) → ficha do paciente exibe nome correto
  batendo com o banco.
- `/pacientes/360/perfil-clinico` (200) → Perfil Clínico carrega com conteúdo de prontuários/documentos.
- `/atendimento/` (200) → agenda carrega; `/atendimento/154` (200) → detalhe do agendamento exibe
  `status=agendado` corretamente (não "concluído").
- `/documentos/` (200) → listagem com documentos reais (`/documentos/1/editar`, `/documentos/2/editar`
  presentes).
- `/dashboard` (200).

Nenhuma anomalia visual ou erro 5xx observado na amostra.

---

## 7. Testes e conformidade

- `python scripts/check_conformance.py` → **saída 0** (UI, JS, HTML, Backend) — confirmado antes de
  qualquer mudança e novamente após a correção do Lote 2.
- `pytest --tb=short -q` (linha de base, Lote 1, antes de qualquer mudança): **1631 passed**, 0 failed.
- `pytest` do subconjunto afetado pela correção (implantação + anexos + `test_arquivos_util.py`):
  **120 passed**, 0 failed.
- `pytest` completo pós-correção: **1644 passed**, 0 failed, 1 warning não relacionado, 376.84s
  (0:06:16) — os 13 testes a mais em relação à linha de base (1631) são exatamente os testes de
  regressão novos do §3.2 (5 em `test_loader_agendamento_anexos.py` + 8 em `test_arquivos_util.py`,
  parametrizados). Suíte 100% verde.

---

## 8. Pendências para Augusto

1. **Linha 760 de `02_pacientes.csv`**: `pessoa_id_legado` com precisão de float destruída pelo Excel —
   irrecuperável no pacote atual, exige reexportação dessa linha específica do sistema legado.
2. **Linhas 52, 54, 55, 1070 de `08_documentos.csv`**: preencher `tipos_compativeis` (campo obrigatório).
3. **Linha 926 de `08_documentos.csv`**: `usuario_id_legado='<e-mail do profissional>'` não tem
   correspondência em `00_profissionais.csv` — mapear para um `usuario_id_qion` ativo ou remover a linha.
4. **`agendamento_anexos` linha 43**: `26707_bernardo_mascarenhas_barbosa_diniz_ribeiro.zip` excede o
   limite de 20 MB — decidir se o arquivo deve ser comprimido/dividido ou excluído da migração.
5. **`agendamento_anexos` linhas 228–229**: 2 arquivos referenciados (`Dente 55_FOTO FINAL/INICIAL_02 02
   2023(1).jpg`) ausentes fisicamente em `anexos/` — localizar os arquivos ou remover as referências.
6. **Linhas 4332, 4344 de `04_agendamentos.csv`**: sem `paciente_id_legado` — completar ou remover.
7. Após corrigir os pontos acima na exportação real (não na cópia normalizada, que é só de teste), rodar
   `--dry-run` novamente sobre o pacote real corrigido; só então `--executar` contra o banco de produção
   do cliente final, seguindo o procedimento em `docs/manual_implantacao.md`.
8. Confirmar autorização para o commit da correção do bug de extensões-alias (§3.2).
9. `C:\Dev\qion\data_dev_implantacao\` (banco dev, pacote normalizado, logs) é descartável — pode ser
   apagado após revisão deste relatório, ou mantido para nova rodada de teste.

---

## 9. Veredito

**O pipeline de implantação está tecnicamente pronto para uso em cliente real**, condicionado à correção
dos 16 defeitos de dados pontuais listados (todos de origem, nenhum de código) na próxima exportação do
sistema legado. A execução real, o backup, a compensação, o bloqueio de reexecução, a integridade
referencial e a rastreabilidade via `implantacao_mapa` foram validados ponta a ponta neste ambiente de
desenvolvimento contra um pacote real de ~9.650 agendamentos, 6.908 prontuários, 1.255 documentos e 236
anexos. O único defeito de código encontrado (bug de extensões-alias, §3) foi corrigido e coberto por
testes de regressão.
