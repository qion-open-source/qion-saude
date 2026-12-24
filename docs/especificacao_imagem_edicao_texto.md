# Especificação Técnica e Funcional — Inserção de Imagens no Editor de Texto Rico (Quill) — QiON

**Versão:** 1.0 (revisão oficial da proposta preliminar `especificacao_imagem_edicao_texto.md` recebida em 2026-07-24)
**Status:** aprovada — decisões D1–D6 confirmadas em 2026-07-24 (todas nos defaults recomendados); prompt executável em `docs/archive/prompt_imagem_edicao_texto.md`
**Nota de revisão (2026-11-03):** desde a PR #118, a limpeza de HTML rico fica em
`app/services/html_seguro.py` (`limpar_html_rico`, `_TAGS`, `_ATRIBUTOS`, `_filtrar_atributo`), fonte
única de exibição, PDF, importação e editores; `app/jinja_filters.py` só a chama. As citações a
`jinja_filters.py`, `_SANITIZE_TAGS`, `_SANITIZE_ATTRS` e `_sanitize_html` nas seções 2 e 3 descrevem o
código de 2026-07-24. O Quill 2.0.3 (desde a PR #196; antes, 1.3.7) é servido de `app/static/vendor/quill/` (decisão D5), não do CDN
citado em F1.
**Escopo:** permitir ao usuário inserir e organizar imagens de forma fluida (colar, arrastar, selecionar) durante a edição de texto rico nos campos `prontuarios.conteudo`, `prontuario_modelos.conteudo` e `pop_modelos.conteudo`, com renderização fiel em tela e nos PDFs gerados por WeasyPrint.

---

## 1. Visão Geral e Princípios

1. **Reuso máximo da stack existente** — Quill (1.3.7 em julho de 2026; 2.0.3 desde a PR #196), FastAPI, Pillow + pillow-heif, WeasyPrint ≥ 61, SQLite puro. Nenhuma dependência nova de backend; nenhuma biblioteca JS de terceiros além do próprio Quill (sem `quill-image-uploader` — ver §3, C7); desde a PR #197, também o Quill Resize Module 2.2.2 (`app/static/vendor/quill-resize-module/`).
2. **Imagem nunca em Base64 no banco** — o HTML armazenado em `conteudo` contém apenas `<img src="...">` apontando para arquivo em disco. O SQLite permanece leve (WAL, I/O rápido).
3. **Imagem clínica não é arquivo público** — imagens de prontuário são dado clínico sensível (LGPD). Armazenamento no diretório de dados (`QUION_DATA_DIR`), nunca em `app/static/`; entrega somente por rota autenticada.
4. **Operações de imagem não bloqueiam o event loop** — processamento Pillow segue o padrão v1.34.0 (`run_in_threadpool`, mesmo racional de `services/pdf_utils.py`).
5. **Conformidade canônica vinculante** — `docs/design_system.md`, `docs/js_architecture.md`, `docs/template_architecture.md`, `docs/padroes_canonicos.md`; `python scripts/check_conformance.py` com saída 0 e `pytest` verde ao fim de cada lote.

---

## 2. Estado Atual Verificado (fatos do código — v1.35.0)

| # | Fato | Evidência |
|---|---|---|
| F1 | Quill 1.3.7 é carregado via **CDN** (cdnjs) em quatro telas: `prontuarios/editor.html:75`, `prontuarios/modelos/form.html:50`, `pops/form.html:90`, `documentos/editor.html:193`. | templates citados |
| F2 | O JS compartilhado `app/static/js/pages/quill-editor.js` inicializa o editor (toolbar bold/italic/underline, listas, headers) e injeta `quill.root.innerHTML` no campo `conteudo` via evento `formdata`. O editor da Ficha de Evolução usa script inline próprio em `prontuarios/editor.html:77-197` com a mesma mecânica. | arquivos citados |
| F3 | O sanitizador central `_sanitize_html` (`app/jinja_filters.py:21-43`, nh3) **não permite a tag `<img>`** — `_SANITIZE_TAGS` contém apenas tags de texto. Qualquer imagem inserida hoje seria **removida** na exibição (`prontuarios/visualizar.html:43`, `prontuarios/assinar.html:33`, `partials/pacientes/perfil_clinico/evolucao_lista.html:12`, `documentos/visualizar.html:63`) e no PDF de POPs (`pops_pdf.py` chama `_sanitize`). | `jinja_filters.py:21-37` |
| F4 | O PDF do WeasyPrint é gerado com `base_url` fixo no diretório estático: `weasyprint.HTML(..., base_url=_STATIC_DIR.as_uri() + "/")` (`app/services/pdf_utils.py:7-11`). Imagens fora de `app/static/` não resolvem sem tratamento adicional. | `pdf_utils.py:11` |
| F5 | Anexos clínicos existentes são gravados em `pasta_quion()/anexos` (diretório de dados — `app/sync/paths_frozen.py:23-27`), **não** em `app/static/`, e entregues por rotas autenticadas com `FileResponse` (`app/routers/atendimento.py:1176-1228`). | arquivos citados |
| F6 | `app/services/arquivos_util.py` já concentra a infraestrutura de validação/gravação: `pillow_heif.register_heif_opener()`, allowlist `_MIME_IMAGEM_PIL` (jpeg, png, webp, gif, bmp, tiff, heic/heif), validação abrindo com Pillow, `MAX_BYTES_POR_ARQUIVO = 20 MB`, `salvar_bytes()` com nome `uuid4`. | `arquivos_util.py:13-120` |
| F7 | `prontuarios.conteudo` **não é convertido em PDF hoje** — a proposta preliminar afirmava o contrário. Prontuários são exibidos em tela e assinados via hash SHA-256; apenas Documentos (`documentos_pdf.py`) e POPs (`pops_pdf.py`) geram PDF a partir de HTML do Quill. | ausência de referência a prontuário em `documentos_pdf.py`/`pdf_utils.py` |
| F8 | Em VPS/produção, `/static` é servido **diretamente pelo nginx, sem autenticação e com cache longo** (v1.34.0). Tudo em `app/static/` é público. | infraestrutura v1.34.0 |
| F9 | `app.mount("/static", StaticFiles(...))` em `app/main.py:130`; a folha de impressão é `app/static/css/pdf.css` (exceção canônica às regras de token de tela). | arquivos citados |
| F10 | Tabelas envolvidas: `prontuarios` e `prontuario_modelos` (migration `005_prontuarios.sql`, recriada em `027_prontuarios_multi.sql`) e `pop_modelos` (migration `056_pops.sql`). Última migration: **057**. | migrations citadas |

---

## 3. Correções sobre a Proposta Preliminar (registro de revisão)

| # | Item da proposta | Correção |
|---|---|---|
| C1 | Armazenar em `app/static/uploads/...` e retornar "URL pública". | **Rejeitado.** Em VPS o nginx serve `/static` publicamente sem autenticação (F8) — imagem de prontuário ficaria exposta na internet (violação LGPD). Em build PyInstaller, `app/static` fica dentro do diretório do executável (não é área de dados, não entra em backup). Armazenar em `pasta_quion()/uploads_editor/` e servir por rota autenticada (§4.2–4.3), como já fazem os anexos (F5). |
| C2 | "Quill substitui pela tag `<img src=...>` e pronto". | **Incompleto.** O sanitizador nh3 removeria a tag (F3). É obrigatório estender `_SANITIZE_TAGS`/`_SANITIZE_ATTRS` com `img` e atributos restritos, com filtro de `src` (§4.5). |
| C3 | "Imagens carregam instantaneamente no WeasyPrint". | **Incompleto.** O `base_url` aponta para `static/` (F4); imagens no diretório de dados exigem reescrita de `src` para URI local de arquivo na montagem do HTML do PDF (§4.6). |
| C4 | Nome de tabela `prontuario_modelos_` (com underscore final). | **Corrigido:** `prontuario_modelos` (F10). |
| C5 | "Campos que depois serão convertidos em PDF". | **Parcial.** Vale para `pop_modelos` (e para Documentos); `prontuarios` não gera PDF hoje (F7) — o requisito de PDF aplica-se ao pipeline existente de POPs e, se D2 confirmada, ao de Documentos. |
| C6 | Exemplo de código: `ImageOps` usado sem import; salva em `uploads/pop_modelos` mas retorna URL `/static/uploads/pops/`; menção a `httpx` no frontend (biblioteca Python). | **Substituído** pela especificação normativa do §4 (a implementação será escrita pelo executor com base nela, não no exemplo). |
| C7 | Dependência `quill-image-uploader`. | **Rejeitado.** O projeto não usa build/Node e vem eliminando dependências externas de frontend (FullCalendar vendorizado na v1.33.0). Handler próprio de ~40 linhas em `quill-editor.js` cobre toolbar, paste e drop (§4.4). |
| C8 | Limite de 5 MB. | **Ajustado** para o padrão do projeto: `MAX_BYTES_POR_ARQUIVO = 20 MB` (F6) na entrada; a conversão WebP reduz drasticamente o tamanho persistido. |
| C9 | "1200px — perfeito para A4 em 300 DPI". | **Justificativa corrigida:** A4 útil (~17 cm de mancha) a 300 DPI exigiria ~2000 px. 1200 px ≈ 180 DPI na largura total da página — nitidez adequada para documentos clínicos e POPs com arquivo pequeno. Mantido o valor de 1200 px, com a justificativa correta. |

---

## 4. Arquitetura Proposta

### 4.1 Armazenamento em disco

- Diretório: `pasta_quion() / "uploads_editor" / {contexto}` onde `{contexto}` ∈ `prontuarios | prontuario_modelos | pop_modelos` (subpastas por **contexto**, não por id de registro: no momento do upload o registro pode ainda não existir — a imagem é enviada antes do primeiro salvamento do formulário).
- Nome do arquivo: `uuid4().hex + ".webp"` (mesmo padrão de `salvar_bytes()` — F6). Sem dado pessoal no nome.
- O diretório entra automaticamente no backup diário do VPS por residir no diretório de dados.

### 4.2 Endpoint de upload — `POST /api/editor/imagens/{contexto}`

- **Router:** `app/routers/api.py` (ou módulo novo `app/routers/editor_imagens.py`, a critério do executor — manter padrão Router → Service; não há Repository: persistência é em filesystem, sem tabela — ver D4).
- **Service novo:** `app/services/editor_imagens.py`.
- **Auth:** `Depends(get_current_user)` (mesmo padrão de `app/routers/pops.py:89`). `{contexto}` validado contra a allowlist do §4.1 (404 para valor desconhecido).
- **Entrada:** `UploadFile` multipart. Validações no service:
  - MIME em `_MIME_IMAGEM_PIL` (reuso de `arquivos_util` — F6); rejeitar SVG (já deliberadamente fora da allowlist do projeto — XSS armazenado);
  - tamanho ≤ `MAX_BYTES_POR_ARQUIVO`;
  - conteúdo validado abrindo com Pillow (mesmo padrão de `validar_apenas`);
  - desde o item 25.4, no máximo `MAX_PIXELS_IMAGEM` (64 milhões de pixels), conferido pelo cabeçalho antes de
    decodificar (`abrir_imagem` em `arquivos_util.py`, a mesma de anexos, logomarca, assinatura e imagens da
    instalação); acima disso, `400` com a mensagem de megapixels.
- **Processamento (dentro de `run_in_threadpool` — princípio §1.4):**
  1. `ImageOps.exif_transpose()` (corrige orientação de fotos de celular);
  2. redimensionar mantendo proporção se largura > **1200 px** (`Image.Resampling.LANCZOS`);
  3. achatar transparência/paleta (`RGBA`/`P` → `RGB` sobre fundo branco — fundo branco, não preto, pois o destino é documento impresso);
  4. GIF animado: persistir apenas o primeiro frame (PDF não anima; evita WebP animado no WeasyPrint);
  5. salvar `WEBP, quality=80, optimize=True`.
- **Resposta:** `201` com JSON `{"url": "/api/editor/imagens/{contexto}/{arquivo}"}`. Erros: `400` (tipo/conteúdo inválido), `413` (tamanho), `422` (multipart malformado).

### 4.3 Endpoint de entrega — `GET /api/editor/imagens/{contexto}/{arquivo}`

- `Depends(get_current_user)` + `FileResponse(media_type="image/webp")` (padrão de `atendimento.py:1176`).
- `{arquivo}` validado por regex `^[0-9a-f]{32}\.webp$` — elimina path traversal por construção.
- Nível de acesso: **qualquer usuário autenticado**, independentemente do papel (ver D3 e a justificativa lá).
- Header `Cache-Control: private, no-store`: imagem de prontuário e de documento não fica guardada no navegador nem em proxy (item 24.112; antes `private, max-age=86400`).

### 4.4 Frontend — Quill

- Toda a lógica em `app/static/js/pages/quill-editor.js` (e no bloco do editor de Ficha de Evolução em `prontuarios/editor.html`, que hoje tem script inline próprio — F2), em conformidade com `docs/js_architecture.md`. Nenhum novo script inline.
- Três gatilhos, todos convergindo para a mesma função `enviarImagem(file)`:
  1. **Toolbar:** adicionar botão `image` ao array `_toolbar` com handler customizado (abre `<input type="file" accept="image/*">`);
  2. **Colar (`Ctrl+V`):** interceptar `paste` com `clipboardData.files`;
  3. **Arrastar:** interceptar `drop` no `.ql-editor`.
- `enviarImagem`: `fetch` `POST` multipart same-origin (cookie de sessão já autentica); durante o upload, inserir placeholder/indicador; ao receber a URL, `quill.insertEmbed(range.index, 'image', url)`; em erro, remover placeholder e exibir mensagem no padrão canônico de erro do formulário.
- Interceptar e **descartar** a inserção Base64 nativa do Quill (comportamento default no paste) para garantir o princípio §1.2.
- O `{contexto}` do endpoint é declarado pelo template via atributo `data-*` no contêiner do editor (sem hardcode no JS compartilhado).

### 4.5 Sanitização (nh3) — `app/services/html_seguro.py`

- `_TAGS` inclui `img`.
- `_ATRIBUTOS["img"] = {"src", "alt", "width", "height", "style"}` (`style` guarda o `max-height` da
  logomarca e da assinatura dos modelos).
- **Filtro de `src` obrigatório** (`_filtrar_atributo`, passado como `attribute_filter` ao nh3): aceita somente valores iniciados por `/api/editor/imagens/` ou `/static/` (`_SRC_PREFIXOS_PERMITIDOS`) e as três rotas de imagem de perfil interpoladas pelos modelos — `/profissional/assinatura/<arquivo>`, `/identity/configuracoes/perfil/logomarca/<arquivo>` e `/pessoas-juridicas/<id>/logomarca/<arquivo>` (`IMG_SRC_ASSINATURA_RE`, `IMG_SRC_LOGOMARCA_PF_RE`, `IMG_SRC_LOGOMARCA_PJ_RE`, também usadas por `pdf_utils.py`); qualquer outro valor (URLs externas, `data:`, `javascript:`) ⇒ atributo removido. Isso neutraliza exfiltração por imagem externa e XSS.
- Desde o item 25.4, o `src` também só tem letras sem acento, números, `_`, `.`, `/` e `-`, e nenhum `..`
  (`_SRC_CARACTERES_RE`): o navegador e o PDF desfazem `..`, `%2e` e `\`, e o endereço sairia da pasta ou chamaria
  outra rota com o cookie de quem abriu o documento.
- **Classes:** desde o item 25.4, o `class` só guarda as classes que o editor grava (`_CLASSE_DO_EDITOR_RE`:
  `ql-align-*`, `ql-indent-1` a `ql-indent-8`, `ql-font-*`, `ql-size-*`, `ql-direction-rtl`, `ql-code-block`,
  `ql-code-block-container` e `ql-syntax`); as demais saem, porque classe do sistema (`notification`, `d-none`) cobre
  a tela ou esconde nela o texto que vai ao PDF.
- Exibição (`jinja_filters._sanitize_html`), PDF de documentos e de POPs (`documentos_pdf.py`, `pops_pdf.py`), importação (`importacao_lote.sanitizar_html_confiavel`) e gravação usam `limpar_html_rico`, então a regra vale para todos. Na implantação (Fluxo 2), `remover_imagens_sem_origem` ainda tira as `<img>` que ficaram sem `src`, com aviso.

### 4.6 PDF — WeasyPrint

- **Resolução de caminho:** nova função utilitária (em `pdf_utils.py` ou service próprio) que, na montagem do HTML do PDF, reescreve `src="/api/editor/imagens/{contexto}/{arquivo}"` → URI local `(pasta_quion()/"uploads_editor"/{contexto}/{arquivo}).as_uri()`, validando o nome contra a mesma regex do §4.3 e a existência do arquivo (imagem ausente ⇒ remover a tag, nunca quebrar a geração). Aplicada **após** a sanitização, análoga à `_resolver_imagens_pdf` existente (`pops_pdf.py:20-26`).
- **Segunda barreira (item 25.4):** `gerar_bytes_pdf` passa ao WeasyPrint um `url_fetcher` próprio (subclasse de
  `weasyprint.URLFetcher`) que só abre `data:` e arquivo de `app/static/`, de `pasta_quion()/uploads_editor/` e de
  `pasta_quion()/uploads_perfil/`; o resto não é lido e a imagem fica de fora do PDF. Piso `weasyprint>=70.0` e
  `Pillow>=13.0.0` no `requirements.txt` (`tests/test_pisos_do_requirements.py`).
- **CSS de impressão** (`app/static/css/pdf.css` — exceção canônica de folha de impressão):

```css
.conteudo-editor img {
    max-width: 100%;
    height: auto;
    display: block;
    margin: 12px auto;
    page-break-inside: avoid;
    break-inside: avoid;
}
```

- Sem `border-radius` decorativo do rascunho original (documento clínico/regulatório impresso).

### 4.7 Exibição em tela

- As telas que já renderizam `conteudo | sanitize_html | safe` (F3) passam a exibir as imagens sem mudança estrutural. Adicionar regra equivalente ao §4.6 na folha de tela apropriada (via classes canônicas de `components.css`/`utilities.css` — sem `style=""` estático), limitando `max-width: 100%`.

### 4.8 Vendorização do Quill (D5)

- Recomenda-se migrar Quill 1.3.7 do CDN para `app/static/vendor/quill/` (js + css + cache-busting `?v={{ _sv }}`), pelo mesmo racional da FullCalendar na v1.33.0: instalação desktop (PyInstaller) deve funcionar **sem internet** — hoje o editor inteiro quebra offline (F1). Escopo tecnicamente independente desta feature, mas recomendado no mesmo ciclo.

---

## 5. Modelo de Dados

**Nenhuma migration necessária.** O HTML com `<img>` é armazenado nas colunas `conteudo` existentes (F10). Não criar tabela de rastreio de imagens na v1 (ver D4 — imagens órfãs).

**Limitação registrada (assinatura de prontuário):** o hash SHA-256 do prontuário cobre o HTML — portanto a **URL** da imagem — mas não os **bytes** do arquivo. Como o nome é UUID imutável e não há rota de sobrescrita (upload sempre gera arquivo novo), o risco prático é baixo; formalizar hash de bytes fica fora de escopo (registrado para eventual evolução do módulo de assinatura).

---

## 6. Matriz de Escopo e Permissões

| Tela / campo | Upload (POST) | Visualização da imagem |
|---|---|---|
| Ficha de Evolução — `prontuarios.conteudo` (`prontuarios/editor.html`) | usuário autenticado com acesso à tela (RBAC atual da rota do editor permanece o gate) | qualquer autenticado (D3) |
| Modelos de Evolução — `prontuario_modelos.conteudo` (`prontuarios/modelos/form.html`) | idem — hoje restrito a administrador/colaborador | qualquer autenticado |
| Modelos de POP — `pop_modelos.conteudo` (`pops/form.html`) | idem — RBAC atual do módulo POPs | qualquer autenticado |

O upload não cria vínculo com registro; o controle de **quem edita o quê** permanece integralmente nas rotas de formulário existentes (nenhuma permissão nova).

---

## 7. Decisões (confirmadas em 2026-07-24 — implementar conforme a coluna de recomendação)

| # | Decisão | Confirmada |
|---|---|---|
| D1 | Largura máxima da imagem persistida. | **1200 px** (≈180 DPI em A4 — C9). |
| D2 | Incluir também `documentos.conteudo` no escopo? O editor de Documentos usa o mesmo Quill (`documentos/editor.html:193`) e o mesmo sanitizador; o pipeline `documentos_pdf.py` já tem `_resolver_imagens_pdf`. Custo marginal baixo. | **Sim** — mesmo lote de frontend/sanitização; contexto `documentos` na allowlist do §4.1. |
| D3 | Nível de acesso do `GET` de imagens: (a) qualquer autenticado; (b) herdar RBAC/ownership da entidade vinculada. (b) exigiria tabela de vínculo imagem↔registro (a imagem nasce antes do registro existir) e resolução de ownership por contexto — complexidade alta. | **(a) qualquer autenticado.** Nome UUID de 128 bits não enumerável + sessão obrigatória. Registrar como limitação consciente frente ao ownership estrito de prontuários. |
| D4 | Imagens órfãs (usuário envia e não salva o formulário, ou remove a imagem do texto): (a) aceitar acúmulo na v1; (b) rotina de limpeza que varre as colunas `conteudo` e remove arquivos não referenciados há > N dias. | **(a) na v1**, com (b) especificada como tarefa futura de manutenção (script em `scripts/`, execução manual/agendada). |
| D5 | Vendorizar Quill 1.3.7 (§4.8) neste ciclo? | **Sim** — pré-requisito prático para desktop offline. |
| D6 | Limite de upload. | **20 MB** na entrada (padrão do projeto — C8); persistido sempre WebP q80 ≤ 1200 px. |

---

## 8. Testes (pytest — padrões canônicos vinculantes)

Conforme os padrões de 2026-07-21 (fixtures de `tests/conftest.py`, `QUION_TESTING=true`, sem rede, sem lifespan real, timeout 30 s):

1. Upload feliz: PNG/JPEG/HEIC → `201`, arquivo `.webp` criado no diretório do contexto (usar `tmp_path` + monkeypatch de `pasta_quion`), largura ≤ 1200 px, orientação EXIF corrigida.
2. Rejeições: MIME fora da allowlist (`400`), SVG (`400`), payload > limite (`413`), contexto desconhecido (`404`), sem sessão (`401`/redirect padrão).
3. Entrega: `GET` autenticado retorna `image/webp`; nome fora da regex → `404`; sem sessão → bloqueado.
4. Sanitização: `<img src="/api/editor/imagens/prontuarios/<uuid>.webp">` preservado; `src` externo/`data:`/`javascript:` removido; `onerror` removido.
5. PDF: HTML com imagem gera PDF sem erro com o arquivo presente; imagem ausente não quebra a geração (tag removida).
6. Regressão: conteúdo legado sem imagens renderiza idêntico (tela e PDF de POPs).

---

## 9. Critérios de Aceite

- [ ] Colar (`Ctrl+V`), arrastar e botão de toolbar inserem imagem nos editores em escopo, sem Base64 no `conteudo`.
- [ ] Foto HEIC de iPhone e print de tela PNG são aceitos e convertidos para WebP ≤ 1200 px.
- [ ] Nenhuma imagem de editor gravada em `app/static/`; arquivos residem em `pasta_quion()/uploads_editor/` e só são servidos autenticados.
- [ ] Imagens aparecem na visualização de Ficha de Evolução, no Perfil Clínico (linha do tempo) e no PDF de POPs (e de Documentos, se D2 = sim), sem cortes de página no meio da imagem.
- [ ] `src` externo, `data:` e handlers de evento são eliminados pela sanitização (tela e PDF).
- [ ] `pytest` completo verde; `python scripts/check_conformance.py` com saída 0.
- [ ] Comportamento existente 100% preservado: rotas, `hx-*`, IDs/`name`s (hooks `btn-*`), SSR, editores sem imagem.

## 10. Guardrails

- Escopo mínimo: nada de refatoração oportunista em `quill-editor.js`, `jinja_filters.py` ou pipelines de PDF além do especificado.
- Não modificar `app/database.py`, `app/sync/paths_frozen.py`, `app/whatsapp/dispatcher.py`.
- Em ambiguidade real não coberta por D1–D6, perguntar antes de decidir.
- Commits convencionais (`feat(editor): ...`, `feat(pdf): ...`, `test(editor): ...`).
