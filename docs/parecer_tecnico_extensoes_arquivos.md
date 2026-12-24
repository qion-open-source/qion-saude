# Parecer Técnico — Extensões de Arquivo Homologadas no QiON (Armazenamento Geral e Galeria do Perfil Clínico)

**Status:** parecer técnico para decisão — não é prompt de execução
**Stack de referência:** FastAPI + Jinja2 + HTMX 1.9 + CSS vanilla + JS modular `window.QiON` (SQLite puro, sem ORM)
**Autor da análise:** verificação direta do código em `C:\Dev\qion` (routers, services, repositories, migrations, templates, JS)

---

## 1. Objetivo

Definir as extensões/MIME types a homologar em dois cenários distintos e emitir recomendação de arquitetura para viabilizá-los:

1. **Armazenamento Geral** — arquivos apenas armazenados e disponibilizados para download.
2. **Galeria do Perfil Clínico** — arquivos de imagem renderizados diretamente na grade/visualizador da aba "Galeria".

## 2. Estado atual verificado no código

**Não existe uma allowlist única de "upload genérico" no QiON.** O único mecanismo real de upload/download de arquivos de paciente é a tabela `agendamento_anexos` (`app/migrations/004_atendimento.sql:36-48`), alimentada pelo fluxo de anexos do atendimento e consumida por **duas abas do Perfil Clínico**:

- **Aba "Arquivos"** (`app/templates/partials/pacientes/perfil_clinico/arquivos_lista.html`) — lista todos os anexos do paciente, sem filtro de tipo. Esse é o cenário "Armazenamento Geral".
- **Aba "Galeria"** (`app/templates/partials/pacientes/perfil_clinico/galeria_lista.html`) — mesma fonte, com filtro `mime_type LIKE 'image/%'` (`app/repositories/atendimento.py:577`, `svc.listar_imagens_paciente`/`contar_imagens_paciente` em `app/services/pessoas.py:368-376`).

A allowlist de tipos aceitos no upload é **única para os dois cenários** e vive em `app/services/atendimento.py:21-30`:

```python
_MIME_PERMITIDOS: dict[str, str] = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "text/plain": ".txt",
}
```

Pontos relevantes confirmados no código:

| # | Achado | Evidência |
|---|---|---|
| 1 | Limite de 20 MB por arquivo, sem limite diferenciado por tipo | `_MAX_BYTES_POR_ARQUIVO = 20 * 1024 * 1024`, `app/services/atendimento.py:32` |
| 2 | Tipo do arquivo é validado **apenas pelo `Content-Type` enviado pelo cliente**, sem checagem de assinatura real (magic bytes) | `mime = arquivo.content_type or ""` seguido de `if mime not in _MIME_PERMITIDOS`, `app/services/atendimento.py:531-533` |
| 3 | `<input type="file">` do dropzone não tem atributo `accept`, aceitando qualquer arquivo no seletor do SO (a filtragem só ocorre no backend, após o envio) | `app/templates/atendimento/agendamentos/detalhes.html:274-275` |
| 4 | Galeria usa `<img>` puro — não há biblioteca de renderização, apenas o que o navegador decodifica nativamente | `app/templates/partials/pacientes/perfil_clinico/galeria_lista.html:27-30`, confirmado também em `docs/especificacao_galeria_imagem.md §2` |
| 5 | Suporte a **DICOM nativo** foi explicitamente colocado fora de escopo por decisão prévia do usuário | `docs/especificacao_perfil_clinico.md:114` ("Fora de escopo... suporte a DICOM nativo") |
| 6 | Existe uma **segunda tabela de anexos**, `prontuario_anexos` (`app/migrations/005_prontuarios.sql:35-47`), com estrutura equivalente, mas **sem nenhum código de aplicação que a use** (nenhuma ocorrência em routers/services/repositories/templates além das migrations de índice) — está deliberadamente fora do escopo de Arquivos/Galeria (`docs/especificacao_perfil_clinico.md:124`) | grep no projeto inteiro |
| 7 | `Pillow>=10.0.0` já é dependência do projeto e já é usada para validar/decodificar imagens em outros fluxos (foto de perfil, logomarca de PJ) | `app/services/profissional.py:11-12,46-52`, `app/services/pessoas_juridicas.py:12,147-153`, `requirements.txt:12` |
| 8 | Não há `python-magic`, `pillow-heif` nem `pydicom`/`pynetdicom` no projeto hoje | `requirements.txt` (25 dependências, nenhuma delas) |
| 9 | `fmt_mime` tem uma lista de rótulos amigáveis (`_MIME_LABELS`) que cobre só os 8 tipos atuais; fora dela, cai em um fallback que produz rótulos ruins para MIME longos | `app/utils.py:146-161` |
| 10 | `docs/runbook_deploy_producao_beta.md` não documenta `client_max_body_size` no nginx (relevante apenas para o deploy VPS opcional; o modo desktop-first roda em `127.0.0.1` sem proxy) | busca no arquivo, sem ocorrência |

**Conclusão do levantamento:** a base já é sólida (tabela única, upload por `UploadFile`, `BEGIN IMMEDIATE`, limite de tamanho, allowlist central) — a extensão de formatos é um trabalho de **ampliar um dicionário e adicionar validação/conversão**, não de criar um subsistema novo.

---

## 3. Parecer — extensões recomendadas

### 3.1 Cenário 1 — Armazenamento Geral (aba "Arquivos")

Como este cenário é "armazenar e disponibilizar para download", o arquivo não precisa ser decodificável pelo navegador — o critério é relevância clínica/administrativa e segurança do arquivo.

| Categoria | Extensão | MIME | Observação |
|---|---|---|---|
| Documento | `.pdf` | `application/pdf` | já suportado |
| Documento | `.docx` | `...wordprocessingml.document` | já suportado |
| Documento | `.doc` | `application/msword` | **novo** — Word legado, comum em documentos recebidos de terceiros/convênios |
| Documento | `.odt` | `application/vnd.oasis.opendocument.text` | **novo** — comum em sistemas públicos de saúde (LibreOffice) |
| Documento | `.rtf` | `application/rtf` | **novo** |
| Documento | `.txt` | `text/plain` | já suportado |
| Planilha | `.xlsx` | `...spreadsheetml.sheet` | já suportado |
| Planilha | `.xls` | `application/vnd.ms-excel` | **novo** — legado |
| Planilha | `.ods` | `application/vnd.oasis.opendocument.spreadsheet` | **novo** |
| Planilha/dados | `.csv` | `text/csv` | **novo** — exportações de laboratório/equipamentos |
| Imagem | `.jpg/.jpeg`, `.png`, `.webp`, `.gif` | — | já suportados |
| Imagem | `.bmp` | `image/bmp` | **novo** — legado de scanner |
| Imagem | `.tiff`/`.tif` | `image/tiff` | **novo** — comum em digitalizadores e alguns equipamentos de exame |
| Imagem | `.heic`/`.heif` | `image/heic`, `image/heif` | **novo** — padrão de câmera do iPhone (iOS 11+), cada vez mais comum |
| Imagem médica | `.dcm` | `application/dicom` | **novo** — padrão internacional DICOM; armazenar/baixar mesmo sem visualizador dedicado (ver §3.2) |
| Compactado | `.zip` | `application/zip` | **novo** — para estudos DICOM multi-arquivo ou pacotes de exames |

**Fora da recomendação inicial (Decisão a confirmar — D1):** áudio (`.mp3`/`.wav`) e vídeo (`.mp4`) para gravações/procedimentos dinâmicos. Tecnicamente viável (mesmo pipeline), mas com impacto de armazenamento em disco muito maior que os demais tipos — recomendo tratar como decisão separada, não incluir por default nesta rodada.

### 3.2 Cenário 2 — Galeria do Perfil Clínico

A Galeria herda o mesmo arquivo físico do Cenário 1, mas com uma restrição adicional: **o navegador precisa conseguir exibi-lo em um `<img>`**. Divido a recomendação em três níveis:

**Nível A — nativamente renderizáveis, sem nenhum trabalho extra de conversão:**
JPEG, PNG, WebP, GIF (já suportados) + **BMP** (`image/bmp`, suporte nativo universal, baixa prioridade) + **AVIF** (`image/avif`, opcional — ótima compressão, suportado por Chrome/Firefox/Edge atuais).

**Recomendo excluir explicitamente SVG da Galeria.** É formato vetorial, inadequado para fotos/exames, e introduz risco de XSS armazenado se o arquivo for aceito sem sanitização — não há ganho clínico que justifique o risco.

**Nível B — aceitos no upload, mas exigem conversão server-side para aparecer na grade (arquivo original preservado para download):**

- **HEIC/HEIF** — nenhum navegador desktop (Chrome/Firefox/Edge) decodifica nativamente; Safari decodifica, mas não se deve depender do navegador do usuário. Requer geração de uma prévia em JPEG/WebP no momento do upload.
- **TIFF** — nenhum navegador renderiza nativamente. Pillow já decodifica TIFF sem pacote adicional, bastando gerar a prévia.

**Nível C — fora do escopo desta Galeria por ora:**

- **DICOM (.dcm)** — já fica naturalmente fora do filtro `mime_type LIKE 'image/%'` (seu MIME correto é `application/dicom`, não `image/*`), então **nenhuma exclusão adicional é necessária no código**. Renderizar pixel data de DICOM exige um visualizador dedicado (ex. cornerstone.js/dwv.js), o que foi **explicitamente descartado** na especificação vigente da Galeria (`docs/especificacao_perfil_clinico.md:114`). Recomendo manter essa decisão: `.dcm` entra no Cenário 1 (armazenar/baixar via aba "Arquivos"), sem entrar na Galeria, até uma solicitação explícita de visualizador DICOM dedicado — item de alto custo, adequado para uma iniciativa própria.

---

## 4. Modificações necessárias no sistema

### 4.1 Backend

1. **`app/services/atendimento.py:21-30`** (`_MIME_PERMITIDOS`) — único ponto de allowlist do sistema; ampliar com os MIME/extensão do §3.1. Como Cenário 1 e 2 compartilham a mesma tabela, ampliar este dicionário automaticamente disponibiliza os novos tipos de imagem para a Galeria via filtro já existente — nenhuma allowlist separada é necessária.
2. **Validação real de tipo (segurança).** Hoje `mime = arquivo.content_type or ""` (linha 531) confia inteiramente no cabeçalho declarado pelo cliente. Recomendo reaproveitar o padrão já usado em `app/services/profissional.py:51-52` e `app/services/pessoas_juridicas.py` (abrir com `PIL.Image.open(...).load()`) para validar os tipos de imagem por assinatura real, e avaliar `python-magic` para os demais tipos (PDF/Office/DICOM/ZIP). Isso evita que um arquivo malicioso disfarçado de `.pdf` seja aceito só porque o navegador enviou esse `Content-Type`.
3. **Geração de prévia para Nível B (HEIC/HEIF, TIFF).** Nova coluna `caminho_preview TEXT NULL` em `agendamento_anexos` — migration **049** (próxima numeração livre após `048_indices_fk_faltantes.sql`), populada no upload convertendo para `.webp`/`.jpg` via Pillow (`pillow-heif` registra o decoder de HEIC/HEIF; TIFF já é nativo). Novo endpoint de leitura (ex. `GET /atendimento/{agendamento_id}/anexos/{anexo_id}/preview`) serve `caminho_preview`, com fallback para o arquivo original quando não houver prévia — usado pelo `<img>` da Galeria. O endpoint de download (`app/routers/atendimento.py:934-956`, `baixar_anexo`) continua servindo sempre o binário original, sem alteração de comportamento.
4. **`app/repositories/atendimento.py:577`** (`listar_imagens_por_paciente`/contagem) — nenhuma mudança de filtro é necessária se todos os tipos `image/*` homologados entrarem na Galeria (Níveis A+B). Só precisaria de ajuste se a decisão for **não** exibir HEIC/TIFF até a prévia estar pronta.
5. **Dependências novas em `requirements.txt`:** `pillow-heif` (decodificação HEIC/HEIF via Pillow) e, se adotada a validação de magic bytes, `python-magic` — atenção ao empacotamento PyInstaller/Windows, que pode exigir bundlar `libmagic-1.dll`. Pillow (já presente, `>=10.0.0`) decodifica TIFF/BMP nativamente, sem pacote adicional.
6. **`_MAX_BYTES_POR_ARQUIVO`** (`app/services/atendimento.py:32`, hoje 20 MB) — reavaliar apenas se ZIP de estudo DICOM completo ou vídeo forem aprovados (ver Decisão D4).
7. **`app/utils.py:146-155`** (`_MIME_LABELS`) — adicionar entradas para os novos MIME types, evitando que o fallback de `fmt_mime` (linhas 158-161) gere rótulos ilegíveis para MIME longos (ex. ODT, DOC, DICOM).

### 4.2 Frontend

1. **`app/templates/atendimento/agendamentos/detalhes.html:270,274-275`** — atualizar o texto do dropzone e considerar adicionar `accept="..."` ao `<input type="file" id="input-anexos">` com as extensões homologadas (filtro de conveniência no seletor do SO; não substitui a validação server-side do item 4.1.2).
2. **`app/templates/partials/pacientes/perfil_clinico/galeria_lista.html:22-27`** — apontar `src`/`data-galeria-src` para o novo endpoint de prévia quando existir `caminho_preview`, preservando o link de download do arquivo original no painel de metadados do viewer (`QiON.GaleriaViewer`).
3. **`app/static/js/pages/perfil-clinico-galeria.js`** — sem mudança estrutural; apenas passa a apontar para a URL de prévia, se adotada.
4. **`arquivos_lista.html`/`anexos_tabela.html`** — já usam `fmt_mime`; nenhuma mudança de template, apenas o dicionário do item 4.1.7.

### 4.3 Infraestrutura (deploy VPS opcional)

`docs/runbook_deploy_producao_beta.md` não documenta `client_max_body_size` no nginx. Caso o limite por arquivo seja aumentado no futuro (ZIP de estudo/vídeo), adicionar essa diretiva ao bloco `server`/`location` para evitar `413 Request Entity Too Large`. Não afeta o modo desktop-first padrão (`127.0.0.1`, sem proxy reverso).

---

## 5. Decisões (confirmadas por Augusto em 2026-07-03 — implementar conforme abaixo)

| # | Decisão | Confirmado |
|---|---|---|
| **D1** | Áudio (`.mp3`/`.wav`) e vídeo (`.mp4`) no Cenário 1 | **Não incluir** nesta rodada — impacto de armazenamento desproporcional; iniciativa separada se houver demanda concreta |
| **D2** | Prévia automática para HEIC/TIFF na Galeria | **Gerar prévia já nesta rodada** (Pillow + `pillow-heif`) — fotos de paciente frequentemente chegam em HEIC via iPhone |
| **D3** | Validação de magic bytes (item 4.1.2) | **Implementar já**, reaproveitando o padrão existente (`profissional.py`/`pessoas_juridicas.py`) |
| **D4** | Limite de 20 MB por arquivo | **Manter 20 MB** mesmo com DICOM/ZIP homologados nesta rodada |
| **D5** | SVG na Galeria | **Não incluir** — risco de XSS armazenado sem ganho clínico correspondente |

---

## 6. Guardrails

- Preservar 100% do comportamento do fluxo de upload/download já existente (rotas, `hx-*`, IDs usados como hooks de JS) — a mudança é aditiva sobre `_MIME_PERMITIDOS` e a criação de um endpoint de prévia, não uma reescrita do fluxo de anexos.
- Nenhuma allowlist duplicada: Cenário 1 e 2 continuam compartilhando `_MIME_PERMITIDOS` e a tabela `agendamento_anexos`; a Galeria continua derivando por filtro (`mime_type LIKE 'image/%'`), não por uma lista própria.
- Migration nova segue numeração incremental (049) e o padrão de recriação de tabela quando aplicável (SQLite não suporta `ALTER COLUMN`/novo `CHECK` — aqui basta `ALTER TABLE ADD COLUMN`, sem `CHECK`, o que é suportado nativamente).
- `prontuario_anexos` permanece fora de escopo (confirmado em `especificacao_perfil_clinico.md:124`) — não estender a política de extensões para essa tabela sem nova solicitação explícita.
- Ao final da implementação: `pytest` verde + `python scripts/check_conformance.py` saída 0.

---

## 7. Arquivos de referência (leitura obrigatória antes de implementar)

- `app/services/atendimento.py` (linhas 1-32, 519-560) — allowlist, limite de tamanho, `salvar_anexos`
- `app/repositories/atendimento.py` (linhas 437-465, 480-530, 570-630) — CRUD de anexos e query da Galeria
- `app/routers/atendimento.py` (linhas 893-988) — rotas de upload/download/remoção de anexos
- `app/migrations/004_atendimento.sql` (linhas 36-48) — schema de `agendamento_anexos`
- `app/migrations/048_indices_fk_faltantes.sql` — última migration aplicada (próxima: 049)
- `app/templates/atendimento/agendamentos/detalhes.html` (linhas 256-296) — dropzone e tabela de anexos
- `app/templates/partials/pacientes/perfil_clinico/{arquivos_lista,galeria_lista}.html` — abas do Perfil Clínico
- `app/static/js/pages/perfil-clinico-galeria.js` — viewer da Galeria
- `app/utils.py` (linhas 146-161) — `_MIME_LABELS`/`fmt_mime`
- `app/services/profissional.py` / `app/services/pessoas_juridicas.py` — padrão existente de validação de imagem via Pillow, a ser reaproveitado
- `docs/especificacao_perfil_clinico.md` (§3.2 Aba 5/6, §5) e `docs/especificacao_galeria_imagem.md` (§0 item 3, linha 114) — decisões prévias vinculantes (escopo de `prontuario_anexos` e exclusão de DICOM nativo)
- `requirements.txt` — dependências atuais (25 pacotes, nenhuma delas cobre HEIC ou magic bytes hoje)

---

## 8. Revisão de 17/11/2026 (item 24.85 do Backlog QiON)

Pedido de Augusto: aceitar `.stl` (modelo 3D), `.rar` e `.mp4`, comuns na saúde, nos anexos do
paciente e da agenda e na preparação e importação de legado. Nos pacotes exportados dos clientes havia
144 arquivos desses tipos (131 `.stl`, 8 `.rar`, 5 `.mp4`), 54 deles acima de 20 MB.

| # | Decisão | Confirmado em 17/11/2026 |
|---|---|---|
| **D1** | Vídeo | **Revogada só para `.mp4`**: aceito para armazenar e baixar. Áudio (`.mp3`/`.wav`) e outros vídeos (`.mov`, `.avi`) seguem fora |
| **D4** | Limite por arquivo | **20 MB** para os tipos de antes; **100 MB** para `.stl`, `.rar` e `.mp4` (`MAX_BYTES_ARQUIVO_GRANDE`), na tela e na importação. A nginx dos modelos de `deploy/` passa de `50M` para `110M` por envio |
| **D6** | `.stl` e `.rar` | **Aceitos** para armazenar e baixar |

Tipos novos em `app/services/arquivos_util.py`: `model/stl` (`.stl`), `application/vnd.rar` (`.rar`) e
`video/mp4` (`.mp4`). Conferência do conteúdo:

- `.stl`: texto que começa com `solid` ou binário com 84 bytes ou mais (cabeçalho de 80 bytes e a
  contagem de triângulos) em que os triângulos cabem no arquivo. A regra aceita "cabe", não "igual",
  porque o Meshmixer grava a contagem menor que o tamanho real;
- `.rar`: começa com a marca `Rar!` (versões 4 e 5);
- `.mp4`: `ftyp` a partir do byte 4.

A Galeria não muda: continua só com imagem e PDF (filtro `image/%` ou `application/pdf`). Os três
tipos novos aparecem só na lista de arquivos, com "Baixar".

Revisão de 24/11/2026 (item 3.47 do painel "Backlog Integração WhatsApp Business"): a Galeria e o
visualizador passam a mostrar também `.mp4`, com tocador; detalhes em
`docs/especificacao_perfil_clinico.md` §3.5. `.stl` e `.rar` seguem só com "Baixar".

Limites: a Cloudflare (planos Free e Pro) recusa envio acima de 100 MB, e a tela manda todos os
arquivos selecionados num envio só; por isso a tela pede um arquivo grande por vez. O servidor lê o
arquivo inteiro na memória antes de gravar, como já fazia.

Revisão de 22/11/2026 (item 24.89): medido em `app.qion.site`, a Cloudflare aceita o pedido de até
104.857.600 bytes (100 MiB) e recusa com 413 a partir de 104.857.601, contando o pedido inteiro
(arquivos e campos do formulário). Um arquivo de exatamente 100 MB não passa. O navegador confere o
tamanho antes de enviar: 20 MB por arquivo, 100 MB para `.stl`, `.rar` e `.mp4` e
`MAX_BYTES_POR_ENVIO` (100 MiB menos 64 KiB) para a soma do envio; acima disso, nada é enviado. O
envio mostra o progresso, e uma falha sem resposta do servidor aparece como aviso na tela.
