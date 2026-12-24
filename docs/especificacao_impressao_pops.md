# Especificação Técnica e Funcional — Módulo de Impressão de POPs (Compliance) — v1.0

> Revisão oficial da proposta original (`proposta_especificacao_impressao_pops.md`, 2026-07-23),
> corrigida e ancorada no código real do repositório (v1.33.0): `app/services/documentos_pdf.py`,
> `app/services/documentos.py`, `app/migrations/`, `docs/especificacao_crud_lista_gerenciavel.md`,
> `docs/papelaria_documentos.md`.
> Vinculada aos padrões canônicos: `docs/padroes_canonicos.md`, `docs/design_system.md`,
> `docs/js_architecture.md`, `docs/template_architecture.md` — verificáveis por
> `python scripts/check_conformance.py` (saída 0 obrigatória).

---

## 1. Visão Geral e Princípios

O módulo de **Impressão de POPs (Procedimentos Operacionais Padrão)** fornece às clínicas e
consultórios uma ferramenta ágil para **cadastrar, catalogar, pré-visualizar e imprimir** POPs
padronizados, atendendo às exigências regulatórias da **ANVISA** e dos **Conselhos de Classe**
(CRM, COFEN, CRF, CRO, CREFITO, CRP etc.).

Princípios norteadores:

* **Zero persistência de artefatos** — o PDF é gerado **on-the-fly** e transmitido diretamente ao
  navegador; nenhum registro em `documentos_arquivos`, nenhum arquivo em `data/documentos/`.
  Diferencial de fluxo em relação ao Módulo de Documentos:
  * **Documentos:** HTML → PDF → salvar em disco + `documentos_arquivos` → assinar (ICP) → download.
  * **POPs:** HTML (modelo + variáveis) → PDF em memória → `Response` HTTP inline → diálogo de impressão.
* **Reaproveitamento máximo do pipeline existente** — renderização WeasyPrint, resolução de
  cabeçalho/rodapé (PJ/PF) e interpolação de variáveis `{{tag}}` já existem no Módulo de
  Documentos e são reutilizadas com refactor mínimo (§7).
* **Catálogo leve** — apenas duas tabelas novas (`pop_categorias`, `pop_modelos`), no padrão
  CRUD com lista gerenciável (`docs/especificacao_crud_lista_gerenciavel.md`).
* **Conformidade canônica** — o módulo nasce dentro dos padrões vinculantes: arquitetura
  Router → Service → Repository, SQL puro, `BEGIN IMMEDIATE`, regra BR* (`normalize(col) LIKE normalize(?)`),
  auditoria de mutações, RBAC multiusuário e padrões canônicos de testes (pytest).

---

## 2. Estado Atual Verificado (fatos do código)

| Fato | Evidência |
|---|---|
| Pipeline de PDF existente: `_renderizar_html(variaveis)` + `_gerar_bytes_pdf(html)` (WeasyPrint, `base_url=static/`, import lazy) | `app/services/documentos_pdf.py:35,60` |
| `gerar_pdf()` de documentos **persiste** em disco e em `documentos_arquivos` — POPs **não** devem usar essa função diretamente | `app/services/documentos_pdf.py:73-146` |
| Resolução de cabeçalho PJ/PF: `_resolver_cabecalho(usuario_id, fonte, conn, pdf)` com `fonte ∈ ('auto','pf','pj')` (`_FONTES_VALIDAS`) | `app/services/documentos.py:160,424` |
| Sintaxe de interpolação existente: **`{{variavel}}`** (chaves duplas), via `conteudo.replace(f"{{{{{chave}}}}}", ...)` | `app/services/documentos.py:279` |
| Variáveis de cabeçalho/rodapé disponíveis: `cabecalho_nome`, `cabecalho_cnpj_cpf`, `cabecalho_email`, `cabecalho_telefone`, `cabecalho_endereco`, `cabecalho_logomarca`, `nome_usuario`, `nome_cidade`, `codigo_pessoa_juridica`, `ocupacao_profissional`, `especialidade_profissional`, `identidade_profissional`, `assinatura_imagem` | `app/services/documentos.py:160-211` |
| Template de impressão de referência com rodapé: `documentos/pdf.html` (`#rodape-pdf`) + `pdf.css` (folha de impressão — exceção às regras de token de tela) | `app/templates/documentos/pdf.html:37` |
| Sanitização de HTML antes do PDF: `limpar_html_rico` (importada como `_sanitize`) | `app/services/html_seguro.py`, uso em `documentos_pdf.py:15,122` e `pops_pdf.py:11,74`; o filtro de exibição `_sanitize_html` (`app/jinja_filters.py:33-34`) só chama a mesma função |
| Editor de rich text canônico dos modelos: Quill 2.0.3 (vendorizado em `app/static/vendor/quill/`; era 1.3.7 até a PR #196) + `pages/quill-editor.js`, `<textarea hidden>` como transporte | `app/templates/documentos/modelos/form.html:5,58-59,70-71` |
| RBAC por dependência: `papel_permitido("administrador", "colaborador")` (`_SO_GESTAO`); CRUD de modelos de documentos já é restrito a gestão | `app/routers/documentos.py:65,111` |
| Papéis: `usuarios.papel CHECK ('administrador','profissional','colaborador')` | `app/migrations/051_multiusuario_whatsapp.sql:42` |
| Padrão de tabela de catálogo com `criado_por` FK `usuarios(id) ON DELETE SET NULL` | `app/migrations/006_documentos.sql` (`documento_modelos`) |
| Padrão de lista gerenciável (UNIQUE nome via índice, `CHECK (ativo IN (0,1))`, índices para FKs) | `054_financeiro.sql` (`operadoras`), `048_indices_fk_faltantes.sql` |
| Migrations registradas automaticamente pelo runner — INSERT manual em `schema_migrations` é proibido | `app/database.py` |
| Última migration: `055_indice_transacoes_criado_por.sql` → **próxima livre: 056** | `app/migrations/` |
| Trilha de auditoria: `auditoria.registrar(conn, usuario_id, acao, entidade, entidade_id, antes, depois, origem)` | `app/services/auditoria.py` |
| Retorno de PDF hoje: `FileResponse(media_type="application/pdf")` — para POPs, sem arquivo em disco, usar `Response(content=bytes)` | `app/routers/documentos.py:649,709` |
| Sidebar por grupos (`sb-group`): Atendimento, Financeiro, Cadastros, **Modelos** (contém Modelos de Evolução e Modelos de Documentos) | `app/templates/base.html:48-165` |

---

## 3. Modelo de Dados — Migration `056_pops.sql`

Duas tabelas novas, no padrão do projeto: `TEXT` ISO-8601 para datas, `INTEGER 0/1` para
booleanos, `criado_em`/`atualizado_em` com `CURRENT_TIMESTAMP`, índice para toda FK,
**sem** `INSERT INTO schema_migrations`.

```sql
-- Migration 056: Módulo de POPs (catálogo de modelos para impressão sob demanda)
-- Tabelas novas: pop_categorias, pop_modelos. Nenhuma alteração em tabelas existentes.

-- ----------------------------------------------------------------------------
-- 1. CATEGORIAS DE POP (lista gerenciável)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS pop_categorias (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    nome          TEXT    NOT NULL,
    descricao     TEXT,
    ativo         INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1)),
    criado_em     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_pop_categorias_nome ON pop_categorias(nome);

-- ----------------------------------------------------------------------------
-- 2. MODELOS DE POP
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS pop_modelos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    categoria_id    INTEGER NOT NULL,
    codigo_pop      TEXT    NOT NULL,              -- Ex.: POP-BIO-001
    titulo          TEXT    NOT NULL,
    orgao_regulador TEXT,                          -- D1: texto livre com sugestões na UI
    conteudo        TEXT    NOT NULL,              -- HTML (Quill) com tags {{variavel}}
    versao          TEXT    NOT NULL DEFAULT '1.0',
    fonte_cabecalho TEXT    NOT NULL DEFAULT 'auto'
                    CHECK (fonte_cabecalho IN ('auto', 'pf', 'pj')),
    ativo           INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1)),
    criado_por      INTEGER,
    criado_em       TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em   TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (categoria_id) REFERENCES pop_categorias(id) ON DELETE RESTRICT,
    FOREIGN KEY (criado_por)   REFERENCES usuarios(id)       ON DELETE SET NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_pop_modelos_codigo      ON pop_modelos(codigo_pop);
CREATE INDEX        IF NOT EXISTS idx_pop_modelos_categoria   ON pop_modelos(categoria_id);
CREATE INDEX        IF NOT EXISTS idx_pop_modelos_criado_por  ON pop_modelos(criado_por);

-- ----------------------------------------------------------------------------
-- 3. SEED — categorias iniciais (D5: editáveis/inativáveis, sem flag de sistema)
-- ----------------------------------------------------------------------------
INSERT INTO pop_categorias (nome, descricao) VALUES
    ('Biossegurança',                    'Práticas de biossegurança e EPIs'),
    ('Limpeza e Desinfecção',            'Higienização de ambientes, superfícies e instrumentais'),
    ('Gestão de Resíduos (PGRSS)',       'Plano de Gerenciamento de Resíduos de Serviços de Saúde'),
    ('Atendimento Clínico',              'Rotinas assistenciais e de atendimento'),
    ('Emergências',                      'Condutas de emergência, incl. parada cardiorrespiratória'),
    ('Armazenamento de Medicamentos',    'Conservação de medicamentos, vacinas e termolábeis');
```

Correções em relação à proposta original: `orgao_regulador` **sem** `CHECK` engessado (SQLite não
permite alterar `CHECK` sem recriar a tabela — padrão da migration 027; a lista de conselhos é
aberta: CREFITO, CRP, CRN, CRBM…); `codigo_pop` UNIQUE via índice nomeado (padrão `operadoras`);
`CHECK (ativo IN (0,1))`; coluna `fonte_cabecalho` (a proposta omitia — sem ela não há como
escolher cabeçalho PJ/PF por modelo, como já ocorre em `documento_modelos`); índices de FK
(padrão da migration 048); seed de categorias.

---

## 4. Arquitetura e Arquivos Novos

Módulo próprio, padrão Router → Service → Repository:

```
app/
├── routers/pops.py                    # prefixo /pops
├── services/pops.py                   # regras de negócio + validações + auditoria
├── services/pops_pdf.py               # composição do PDF em memória (reuso do pipeline §7)
├── repositories/pops.py               # SQL puro (pop_categorias, pop_modelos)
├── templates/pops/
│   ├── index.html                     # lista gerenciável de POPs (filtros + lote)
│   ├── form.html                      # criar/editar modelo (Quill)
│   ├── imprimir.html                  # pré-impressão: ajuste de conteúdo + gerar PDF
│   ├── pdf.html                       # folha de impressão (derivada de documentos/pdf.html)
│   └── categorias/                    # CRUD lista gerenciável de categorias
│       ├── index.html
│       └── form.html
└── static/js/pages/pops-form.js       # somente se comportamento exceder quill-editor.js
```

`templates/pops/pdf.html` deriva de `documentos/pdf.html` **sem** os blocos de assinatura,
hash e QR code (POPs não são assinados). Usa `pdf.css` (exceção canônica de impressão).
Sem novos arquivos CSS; estilos de tela pelos canônicos existentes.

---

## 5. Requisitos Funcionais

* **RF-001 — Gestão de Catálogo de Modelos de POP:** cadastro, edição e inativação/reativação
  (nunca exclusão física) de modelos, com código (`codigo_pop`, único), título, categoria
  (obrigatória, FK), órgão regulador (opcional, texto com sugestões — D1), versão e conteúdo
  rich text (Quill, mesmo padrão de `documentos/modelos/form.html`). Conteúdo sanitizado com
  `limpar_html_rico` (`app/services/html_seguro.py`) antes da renderização do PDF.

* **RF-002 — Gestão de Categorias:** CRUD de lista gerenciável (`/pops/categorias/`) conforme
  `especificacao_crud_lista_gerenciavel.md` — busca com regra BR*, paginação HTMX, inativação
  bloqueada quando `ON DELETE RESTRICT` impedir (categoria com POPs ativos orienta o usuário).

* **RF-003 — Variáveis dinâmicas no conteúdo:** o corpo do POP suporta as tags `{{variavel}}`
  já existentes no Módulo de Documentos (sintaxe com **chaves duplas**, não `{tag}` como constava
  na proposta): `{{cabecalho_nome}}`, `{{cabecalho_cnpj_cpf}}`, `{{cabecalho_endereco}}`,
  `{{cabecalho_email}}`, `{{cabecalho_telefone}}`, `{{nome_usuario}}`, `{{nome_cidade}}`,
  `{{codigo_pessoa_juridica}}` — mais as novas, específicas de POP, resolvidas na geração:
  `{{data_emissao}}` (data corrente, `DD/MM/AAAA`), `{{versao_pop}}`, `{{codigo_pop}}`,
  `{{titulo_pop}}`, `{{categoria_pop}}`, `{{orgao_regulador}}`.

* **RF-004 — Pré-visualização e ajuste pré-impressão:** tela `/pops/{id}/imprimir` carrega o
  conteúdo do modelo no editor, permite ajuste pontual (sem persistir no catálogo) e gera o PDF
  do conteúdo ajustado via POST. A pré-visualização usa o leitor de PDF nativo do navegador
  (resposta `inline` — D3).

* **RF-005 — Geração de PDF on-the-fly:** o PDF é montado com o pipeline do Módulo de
  Documentos (§7) e devolvido como `fastapi.Response(content=pdf_bytes, media_type="application/pdf")`
  com `Content-Disposition: inline; filename="POP-XXX-vN.pdf"` e `Cache-Control: private, no-store`
  (o navegador não guarda o PDF; item 24.113). Nenhuma escrita em disco, em
  `documentos_arquivos` ou em qualquer outra tabela.

* **RF-006 — Caderno de POPs (impressão em lote):** seleção múltipla na lista gera um único PDF
  ("Caderno de POPs") via POST com os IDs selecionados: um HTML único com sumário inicial
  (código + título + versão por categoria) e `page-break` entre POPs; cabeçalho e rodapé
  repetidos em todas as páginas (comportamento nativo do WeasyPrint com o padrão de
  `documentos/pdf.html`). Apenas POPs ativos são elegíveis. Cada item do sumário exibe o número
  da página real da seção correspondente — ver RF-010.

* **RF-007 — Filtros e navegação:** lista com busca textual (código/título — regra BR*),
  filtro por categoria e por órgão regulador; item de menu no `base.html` (grupo — D2).

* **RF-008 — RBAC (revisado — D4 revogada):**
  * **`administrador`:** acesso total ao módulo — Imprimir, Editar, Ativar/Inativar modelos e
    categorias, Importar CSV (comportamento original, sem mudança).
  * **`colaborador`:** apenas "Imprimir" (individual e Caderno) e visualização da lista —
    `papel_permitido("administrador", "colaborador")` (`_SO_MODULO`). Sem acesso a Editar,
    Ativar/Inativar, Categorias de POP ou Importação CSV de modelos — todas essas rotas exigem
    `papel_permitido("administrador")` (`_SO_ADMIN`), já que importar CSV é, na prática, editar
    modelos em lote.
  * **`profissional`:** **sem acesso ao módulo** — bloqueado inclusive em listar e imprimir
    (antes permitido por D4, agora revogada). Item "POPs" some do menu lateral junto com o
    restante do grupo "Modelos".
  * **Cabeçalho/rodapé do PDF impresso por `colaborador`:** sempre os dados do usuário
    `administrador` da instância (`repo_identity.buscar_id_administrador_ativo`), no modo
    (`auto`/`pf`/`pj`) configurado em `pop_modelos.fonte_cabecalho` — nunca os dados pessoais do
    colaborador que imprimiu, já que o POP é documento institucional da clínica. Fallback para o
    `usuario_id` de quem imprime se não houver administrador ativo (não deveria ocorrer em
    produção — índice único `uq_usuarios_administrador_unico`).
  * Detalhado em `docs/archive/prompt_pops_rbac_colaborador_e_indice_paginado_caderno.md`.

* **RF-010 — Índice paginado do Caderno:** cada seção de POP no Caderno ganha um `id` HTML
  estável (`pop-secao-{codigo_pop normalizado}`); cada item do sumário vira um link ancorado
  (`href="#pop-secao-..."`) para essa seção. O número de página exibido ao lado de cada item usa
  `target-counter(attr(href url), page)` (CSS Paged Media, suportado pelo WeasyPrint instalado),
  resolvendo a página real sem gerar o PDF duas vezes — mesmo quando a ordem do sumário
  (agrupado por categoria) difere da ordem física das seções (ordem de seleção original).

* **RF-009 — Auditoria:** toda mutação do catálogo (criar/editar/inativar/reativar modelo ou
  categoria) registrada via `auditoria.registrar(...)` com `antes`/`depois`, no padrão v1.30.0+.
  A impressão em si não gera trilha (não é mutação de estado — D6).

---

## 6. Requisitos Não Funcionais

* **RNF-001 — Ausência de armazenamento:** nenhum registro em `documentos_arquivos`, nenhum
  arquivo em `data/`, nenhum artefato temporário persistente. Critério verificável por teste
  (contagem de linhas e inspeção de diretório antes/depois da geração).
* **RNF-002 — Desempenho:** geração de PDF individual ≤ 1,5 s a partir da segunda geração do
  processo (o primeiro uso paga o import lazy do WeasyPrint — comportamento já existente em
  `documentos_pdf.py:61`). Caderno com até 20 POPs ≤ 10 s.
* **RNF-003 — Padronização visual:** o PDF herda fonte, margens, cabeçalho e rodapé do padrão
  de documentos (`pdf.css` + estrutura de `documentos/pdf.html`), com rodapé exibindo
  `{{cabecalho_endereco}}` e paginação "página X de Y"; no lugar do número de documento, o
  rodapé exibe `codigo_pop` + `versao`.
* **RNF-004 — Conformidade canônica:** `pytest` verde + `python scripts/check_conformance.py`
  saída 0 ao fim de cada lote de implementação. Sem `style=""` estático, sem `<script>`/`<style>`
  inline, botões pelo sistema canônico (`.btn` + variantes de `components.css`), busca SQL com
  `normalize(...)`.
* **RNF-005 — Preservação de contratos:** nenhuma rota, template, `hx-*` ou ID existente do
  Módulo de Documentos é alterado; o refactor do §7 mantém as funções privadas atuais operando
  de forma idêntica.

---

## 7. Integração com o Pipeline de PDF (refactor mínimo)

A proposta original referia-se a um "`DocumentoPdfService`" e a uma função
`gerar_pdf_stream(conteudo_html, layout_cabecalho_rodape_id)` — **nenhum dos dois existe**.
O pipeline real e o reuso correto são:

1. **Resolução de cabeçalho** — expor `_resolver_cabecalho` (hoje privada em
   `app/services/documentos.py:160`) por meio de uma função pública fina, sem alterar a privada:

   ```python
   # app/services/documentos.py
   def resolver_cabecalho_impressao(usuario_id: int, fonte: str, conn) -> dict:
       """Wrapper público para reuso do cabeçalho PJ/PF em outros módulos de impressão."""
       return _resolver_cabecalho(usuario_id, fonte, conn, pdf=True)
   ```

2. **Renderização e bytes** — `app/services/pops_pdf.py` compõe as variáveis (cabeçalho +
   variáveis de POP do RF-003), interpola as tags no conteúdo (mesma técnica de
   `interpolar_modelo`, `documentos.py:279`), sanitiza com `limpar_html_rico`, renderiza
   `templates/pops/pdf.html` com Jinja2 e gera os bytes com WeasyPrint
   (`base_url=_STATIC_DIR.as_uri() + "/"`, import lazy — mesmo padrão de
   `documentos_pdf._gerar_bytes_pdf`). Retorna `bytes`, sem tocar disco/banco.

3. **Resposta HTTP** — o router devolve `Response(content=pdf_bytes, media_type="application/pdf",
   headers={"Content-Disposition": 'inline; filename="..."', "Cache-Control": "private, no-store"})` — diferente do fluxo de
   documentos, que usa `FileResponse` de arquivo persistido (`documentos.py:649`).

---

## 8. Rotas

| Método/Rota | Papéis | Descrição |
|---|---|---|
| `GET /pops/` | módulo | Lista gerenciável (busca BR*, filtros categoria/órgão, seleção p/ lote) |
| `GET /pops/buscar` | módulo | Busca/filtro HTMX da lista |
| `GET /pops/novo` · `POST /pops/` | admin | Criar modelo |
| `GET /pops/{id}/editar` · `POST /pops/{id}` | admin | Editar modelo |
| `POST /pops/{id}/inativar` · `POST /pops/{id}/reativar` | admin | Soft delete/reativação |
| `GET /pops/importar` + análise/confirmação | admin | Importação CSV de modelos |
| `GET /pops/{id}/imprimir` | módulo | Tela de pré-impressão (conteúdo interpolável + editor) |
| `POST /pops/{id}/pdf` | módulo | Gera PDF individual (conteúdo ajustado) — inline |
| `POST /pops/caderno` | módulo | Gera Caderno de POPs (IDs selecionados) — inline |
| `GET /pops/categorias/` + CRUD + importação | admin | Lista gerenciável de categorias |

"admin" = `Depends(papel_permitido("administrador"))` (`_SO_ADMIN`). "módulo" =
`Depends(papel_permitido("administrador", "colaborador"))` (`_SO_MODULO`) — bloqueia
`profissional` em todo o módulo (RF-008, D4 revogada).

---

## 9. Telas e UI (canônico)

1. **Lista de POPs (`pops/index.html`):** anatomia da lista gerenciável canônica — busca HTMX,
   paginação, `empty-state`, badges de categoria/órgão, checkbox de seleção por linha, botões
   "Imprimir" (linha) e "Imprimir selecionados (Caderno)" (barra de ações). Ordem canônica de
   botões (Voltar/ghost à esquerda → destrutiva → primária à direita).
2. **Formulário (`pops/form.html`):** mesmo padrão de `documentos/modelos/form.html` — Quill
   2.0.3 + `pages/quill-editor.js`, `<textarea hidden name="conteudo">`, seletor de
   `fonte_cabecalho` (Auto/PF/PJ), select de categoria (apenas ativas), campo `orgao_regulador`
   com `<datalist>` (ANVISA, CRM, COFEN, CRF, CRO, CREFITO, CRP, CRN — D1), legenda das
   variáveis suportadas (RF-003).
3. **Pré-impressão (`pops/imprimir.html`):** conteúdo já interpolado carregado no editor para
   ajuste pontual; botão primário "Gerar PDF" abre a resposta inline em nova aba, onde o usuário
   usa o leitor nativo do navegador para imprimir (D3).
4. **Menu (`base.html`):** item "POPs" no grupo **Modelos** (D2), visível a `administrador` e
   `colaborador` — o grupo "Modelos" inteiro (cabeçalho + corpo) some do menu para
   `profissional` (RF-008, D4 revogada), no mesmo padrão do grupo "Cadastros"; "Categorias de
   POP" **não** ganha item próprio — é acessada por botão na lista de POPs (mesmo padrão de
   listas auxiliares), visível apenas a `administrador`.
5. **Mobile (≥ v1.33.0):** telas novas nascem responsivas no breakpoint único de 768px,
   sem exigir adaptação posterior.

---

## 10. Testes (padrões canônicos — vinculantes)

Conforme os padrões definidos em 2026-07-21 (fixtures de `tests/conftest.py`; proibido tocar
`data/qion.db`, lifespan real, rede ou `time.sleep`):

* **Repository/Service:** CRUD de categorias e modelos (`db_conn`), unicidade de `codigo_pop`,
  `ON DELETE RESTRICT` de categoria com POPs, validações (categoria ativa obrigatória,
  `fonte_cabecalho` válida, conteúdo não-vazio), auditoria registrada com `antes`/`depois`.
* **Interpolação:** substituição de todas as variáveis do RF-003, incluindo as novas de POP;
  tag desconhecida permanece literal (comportamento atual de `interpolar_modelo`).
* **Router:** RBAC (403 para `profissional` em todo o módulo, inclusive lista/impressão; 403
  para `colaborador` em rotas de mutação/categorias/importação; 200/303 para `colaborador` em
  listar/imprimir/caderno), `POST /pops/{id}/pdf` retorna `application/pdf` com
  `Content-Disposition: inline`, caderno com múltiplos IDs, 404/409 nos casos de erro (padrão de
  códigos v1.21.0+).
* **RNF-001:** após gerar PDF, `documentos_arquivos` sem novas linhas e nenhum arquivo novo
  em diretório de dados (mock/inspeção).
* **WeasyPrint nos testes:** geração de bytes mockada (`monkeypatch`) nos testes de router —
  sem dependência de GTK/Pango no ambiente de teste; a montagem do HTML é testada de verdade.

---

## 11. Decisões (confirmadas em 2026-07-23 — implementar conforme abaixo)

| # | Decisão | Confirmado |
|---|---|---|
| D1 | Tipo do campo `orgao_regulador` | **Texto livre + `<datalist>` de sugestões** (CHECK fixo engessa: SQLite exige recriar tabela para ampliar; lista de conselhos é aberta) |
| D2 | Posição no menu lateral | **Grupo "Modelos"**, item "POPs" (junto de Modelos de Evolução e Modelos de Documentos) |
| D3 | Pré-visualização | **Resposta `inline` em nova aba** (leitor nativo do navegador) — mais simples e igual em qualquer dispositivo; modal com `<embed>` só se houver exigência de UX |
| D4 | Impressão pelo papel `profissional` | **REVOGADA** (2026-08-13, `docs/archive/prompt_pops_rbac_colaborador_e_indice_paginado_caderno.md`). Decisão original: "Permitir" (documento institucional, sem ownership clínico). Regra nova: `profissional` **sem acesso ao módulo** (nem listar, nem imprimir); `colaborador` mantém apenas Imprimir (CRUD segue restrito a `administrador`, agora incluindo Categorias de POP e Importação CSV) — ver RF-008 |
| D5 | Seed de categorias na migration | **Sim**, 6 categorias iniciais editáveis (sem flag `sistema`) |
| D6 | Auditar o ato de imprimir | **Não** (não é mutação; evitaria ruído na trilha). Se compliance futura exigir, criar ação dedicada em iteração própria |

---

## 12. Critérios de Aceite

* Migration `056_pops.sql` aplica limpa em banco novo e em banco existente; FK check do startup passa.
* CRUD de POPs e categorias funcional, com auditoria em toda mutação e RBAC conforme RF-008.
* PDF individual e Caderno gerados e entregues inline, **sem** qualquer persistência (RNF-001 verificado por teste).
* Variáveis `{{...}}` do RF-003 resolvidas corretamente nas fontes `auto`/`pf`/`pj`.
* Layout do PDF idêntico ao padrão visual de documentos (cabeçalho/rodapé/margens), sem blocos de assinatura/QR.
* Suíte `pytest` completa verde + `python scripts/check_conformance.py` com saída **0**.
* Nenhuma rota/template/ID existente do Módulo de Documentos alterado (RNF-005).

---

## 13. Fora de Escopo (desta versão)

Assinatura digital (ICP) de POPs; workflow de aprovação/revisão com histórico de versões
(o campo `versao` é declarativo, editado manualmente); anexos em POPs; importação CSV de
modelos de POP; agendamento de revisão periódica de POPs. Candidatos a iterações futuras.

---

*Documento gerado em 2026-07-23 a partir da revisão da proposta original, ancorado na base de
código v1.33.0. Decisões D1–D6 confirmadas em 2026-07-23. Prompt executável correspondente:
`docs/archive/prompt_modulo_impressao_pops.md`.*
