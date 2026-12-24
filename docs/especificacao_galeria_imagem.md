# Especificação Técnica — Módulo de Visualização de Imagens Clínicas (Aba "Galeria" do Perfil Clínico)

**Status:** revisão técnica (substitui a versão anterior deste arquivo)
**Stack de referência:** FastAPI + Jinja2 + HTMX 1.9 + CSS vanilla + JS modular `window.QiON` (SQLite puro, sem ORM)

---

## 0. Resumo das correções em relação à versão anterior

A versão anterior foi auditada contra o código real (`app/templates/`, `app/routers/`, `app/repositories/`, `app/static/`, migrations). Os pontos abaixo foram corrigidos.

| # | Problema na versão anterior | Correção |
|---|---|---|
| 1 | Caminho do template citado como `app/templates/partials/perfil_clinico/galeria.html` | O caminho real é `app/templates/partials/pacientes/perfil_clinico/galeria.html` (segmento `pacientes/` fazia falta) |
| 2 | Rota descrita como "em `pacientes`/`atendimento`" (ambíguo) | A rota é única e pertence exclusivamente a `app/routers/pacientes.py:511-526` (`GET /pacientes/{paciente_id}/perfil-clinico/galeria`) — não há rota equivalente em `atendimento` |
| 3 | "Código atual" citava a tabela `prontuario_anexos` como parte do contexto da Galeria | `prontuario_anexos` existe no schema (`app/migrations/005_prontuarios.sql`) mas está **deliberadamente fora do escopo** de Arquivos/Galeria por decisão prévia do usuário (`docs/especificacao_perfil_clinico.md`, Aba 5/6) — não referenciar, não incluir via `UNION` |
| 4 | Endpoint de download citado como `/atendimento/{id}/anexos/{anexo_id}/baixar` | O parâmetro correto é `{agendamento_id}`, não `{id}`: `GET /atendimento/{agendamento_id}/anexos/{anexo_id}/baixar` (`app/routers/atendimento.py:929-951`) |
| 5 | Não citava as funções de dados já existentes | Já existem `svc.contar_imagens_paciente`/`svc.listar_imagens_paciente` (`app/services/pessoas.py:368-376`) sobre `repo.contar_imagens_por_paciente`/`repo.listar_imagens_por_paciente` (`app/repositories/atendimento.py:501-527`), filtrando `mime_type LIKE 'image/%'` e ordenando por `ag.data_hora_inicio DESC` — a base já existe, falta estendê-la (filtros, não recriar) |
| 6 | "Chips de categoria" nos filtros do topo | Não existe (nem nunca existiu) coluna de categoria em `agendamento_anexos` (`app/migrations/004_atendimento.sql:36-48`: apenas `nome_arquivo_original`, `mime_type`, `tamanho_bytes`, `criado_em`, `criado_por`). Sem uma coluna real, não há o que exibir como chip — ver Decisão D1 |
| 7 | "Painel lateral... com edição inline (HTMX) dos campos editáveis" nos metadados | Não existe nenhum campo editável em `agendamento_anexos` hoje (mesma tabela do item 6) — não há "legenda" ou "categoria" para editar. Removido; o painel de metadados é somente leitura (data do atendimento, link de origem) — ver Decisão D2 se o usuário quiser introduzir um campo de legenda no futuro |
| 8 | Cabeçalho da linha do tempo com "nome do serviço" | Um agendamento pode ter **múltiplos** serviços (`agendamento_servicos` é tabela de associação N:N com `quantidade`/`valor_unitario`, `app/migrations/004_atendimento.sql:23-34`) — não existe "o serviço" singular. Corrigido para listar todos os serviços do agendamento (JOIN com `agendamento_servicos`/`servicos`), truncando se houver mais de um |
| 9 | Módulo JS novo nomeado `galeria_viewer.js` (snake_case) | Viola a convenção real de nomenclatura kebab-case por tela (`app/static/js/pages/*.js`: `perfil-clinico-galeria.js`, `documentos-editor.js` etc., `docs/js_architecture.md §2`). Já existe `app/static/js/pages/perfil-clinico-galeria.js` para esta mesma tela — estender esse arquivo, não criar um novo |
| 10 | `window.QiON.galeriaViewer` (camelCase solto) | Viola a regra J3 de `docs/js_architecture.md` (namespace por módulo: `QiON.<Modulo>`, ex. `QiON.UI`, `QiON.Format`). Corrigido para `QiON.GaleriaViewer` |
| 11 | Fundo do viewer em tela cheia como cor hexadecimal fixa (`#0b0e12`) | Viola a regra de tokens do design system (`docs/design_system.md`; cores vivem em `app/static/css/tokens.css`, nunca hardcoded em template/CSS de tela). Corrigido: criar um novo token `--color-viewer-bg` em `tokens.css` e referenciá-lo via `var()` |
| 12 | Miniaturas "~160px" sem amarração ao código | Já existe a variável CSS `--galeria-thumb-size` (`app/static/css/layout.css:322`, default `120px`, hoje sem nenhum ponto de ajuste) — bastam alterar o default ou setar a variável, não recriar a grade |
| 13 | Painel de comparação lado a lado com zoom/pan sincronizado tratado como item obrigatório do mesmo peso que os demais | É a funcionalidade de maior custo de implementação da lista (estado de dois painéis, sincronização de transform, sem canvas/WebGL). Rebaixado para Decisão D3 (confirmar se entra nesta rodada ou fica para uma iteração futura) |
| 14 | Suporte a toque (pinça, arrastar, swipe) listado como requisito obrigatório sem ressalva | QiON é um sistema desktop (Electron/PyInstaller); não há política de suporte a touch documentada em `docs/padroes_canonicos.md`. Mantido como "boa prática recomendada", mas rebaixado de obrigatório para Decisão D4 |

---

## 1. Objetivo

Transformar a aba **Galeria** do Perfil Clínico (rota `GET /pacientes/{paciente_id}/perfil-clinico/galeria`, template `app/templates/partials/pacientes/perfil_clinico/galeria.html`) de uma grade plana de miniaturas com modal simples em um **módulo de visualização de imagens clínicas** (radiografias, fotos clínicas, exames de imagem) voltado ao acompanhamento da **evolução do estado clínico do paciente** ao longo do tempo.

## 2. Estado atual (verificado no código)

- **Backend:** `svc.listar_imagens_paciente`/`contar_imagens_paciente` (`app/services/pessoas.py:368-376`) chamam `repo.listar_imagens_por_paciente`/`contar_imagens_por_paciente` (`app/repositories/atendimento.py:501-527`), que filtram `agendamento_anexos` por `mime_type LIKE 'image/%'` via JOIN com `agendamentos` (`ag.paciente_id = ?`), ordenados por `ag.data_hora_inicio DESC`, paginados (`app/utils.py:paginar`).
- **Router:** `app/routers/pacientes.py:511-526` (`perfil_clinico_galeria`) monta o contexto via `_ctx_galeria` (linhas 62-66) e renderiza o partial acima, sem receber nenhum parâmetro de filtro hoje (apenas `page`).
- **Template:** grade simples (`.galeria-grid` → `.galeria-thumb` → `.galeria-img`, `app/static/css/layout.css:319-345`) com paginação numerada padrão (`partials/paginacao.html`) e um modal único (`#modal-galeria-imagem`) que mostra a imagem em tamanho grande e o nome do arquivo como legenda.
- **JS:** `app/static/js/pages/perfil-clinico-galeria.js` — um único listener de clique delegado que preenche o `<img>` do modal e chama `QiON.UI.abrirModal('modal-galeria-imagem')`. Nenhum zoom, rotação, navegação por teclado, filmstrip ou comparação existe hoje.
- **Infra reaproveitável:** `QiON.UI.abrirModal`/`fecharModal` (`app/static/js/modules/ui.js`, seção "Modal helpers", com o handler de `data-modal-open`/`data-modal-close`) já cobre abrir/fechar overlay — a nova experiência de tela cheia deve se apoiar nisso (ou em um overlay próprio seguindo o mesmo padrão), não introduzir uma biblioteca externa.
- **Nomes de hoje:** desde 17/11/2026 (item 1.35 do painel "Backlog Achados de Uso") as funções de dados da Galeria se chamam `contar_galeria_paciente`/`listar_galeria_paciente` (`app/services/pessoas.py`) e `contar_galeria_por_paciente`/`listar_galeria_por_paciente` (`app/repositories/atendimento.py`); os nomes `*_imagens_paciente` e `*_imagens_por_paciente` citados neste documento (correção 5, esta seção e o §4) são os da época da auditoria, assim como os números de linha. O nome mudou porque a Galeria passou a trazer também PDF.

## 3. Restrições de stack (inegociáveis)

HTMX 1.9 + Jinja2 + CSS vanilla + JS modular em `window.QiON`, seguindo `docs/js_architecture.md` (namespace `QiON.<Modulo>`, arquivos kebab-case em `pages/`, sem `var`, sem `<script>` inline, sem `import`/`export`). **Sem frameworks novos, sem bibliotecas externas de viewer, sem canvas/WebGL obrigatório** — zoom/pan/ajustes de imagem devem ser feitos com CSS transforms e `filter`. SQL puro (`sqlite3`), sem ORM; qualquer nova coluna exige migration numerada incremental.

## 4. Backend / dados

- Estender `repo.listar_imagens_por_paciente`/`contar_imagens_por_paciente` para continuar aceitando `paciente_id` + paginação, preservando a ordenação atual (`ag.data_hora_inicio DESC`).
- Incluir na resposta os dados já necessários para o agrupamento por data e para o cabeçalho de cada grupo: `ag.data_hora_inicio`, `ag.id` (já retornados hoje) — mais os nomes de serviço via JOIN com `agendamento_servicos`/`servicos` (ver correção #8).
- O agrupamento por data (mais recente primeiro) pode ser feito inteiramente na renderização Jinja (`groupby` sobre a lista já ordenada por `data_hora_inicio`), sem exigir uma nova consulta agregada.
- Nunca alterar o arquivo original: a visualização é sempre não destrutiva; o download preserva o binário original (`caminho_arquivo` já é absoluto desde o upload — `app/services/atendimento.py:13` — sem necessidade de resolução adicional).

## 5. Grade (aba Galeria) — linha do tempo clínica

Substituir a grade plana atual por uma linha do tempo agrupada:

- Agrupamento por data do atendimento (cabeçalho: data + serviço(s) do agendamento, truncando se houver mais de um — ver correção #8), mais recente no topo.
- Contagem de resultados visível no topo do card.
- Thumbnails maiores: ajustar o default de `--galeria-thumb-size` (`app/static/css/layout.css:322`) de `120px` para algo em torno de `160px`, mantendo `object-fit: cover` (já aplicado) e legenda truncada abaixo de cada miniatura.
- Estado vazio orientativo: o texto atual "Nenhuma imagem encontrada." pode permanecer, complementado com uma dica de como anexar imagens pelo atendimento.
- Manter a paginação existente (`partials/paginacao.html`), com os filtros aplicados via HTMX no mesmo partial (`#perfil-clinico-conteudo`), seguindo o padrão já usado pelas demais abas do Perfil Clínico.

## 6. Visualizador (substitui o modal atual)

Substituir o modal simples (`#modal-galeria-imagem`) por um **viewer em tela cheia**, como módulo `QiON.GaleriaViewer` dentro do arquivo já existente `app/static/js/pages/perfil-clinico-galeria.js` (correção #9/#10):

**Estrutura visual**
- Overlay ocupando toda a viewport, fundo escuro via novo token `--color-viewer-bg` (definido em `app/static/css/tokens.css`, não hardcoded — correção #11).
- Pode reaproveitar a mecânica de `QiON.UI.abrirModal`/`fecharModal` como base (mostrar/esconder via `display`) ou usar uma estrutura própria equivalente — não introduzir dependência nova.

**Navegação**
- Filmstrip inferior com todas as imagens do resultado filtrado (ordem cronológica); clique navega; item ativo destacado.
- Setas ← → (botões + teclado), `Esc` fecha, `Home`/`End` primeira/última.
- Cabeçalho do viewer: nome do paciente, data da imagem, legenda (nome do arquivo), posição ("3 de 12").

**Ferramentas de imagem (não destrutivas, resetadas ao trocar de imagem)**
- Zoom: roda do mouse, botões +/−, duplo clique alterna ajustar-à-tela ↔ 100%; tecla `0` reseta. Pan por arrastar quando ampliado.
- Rotação em incrementos de 90° (relevante para radiografias fotografadas em orientação incorreta).
- Brilho e contraste via sliders usando `filter: brightness()/contrast()`.
- Inversão (negativo) via `filter: invert(1)` — útil para leitura de radiografias.
- Botão "Restaurar" limpa todos os ajustes de uma vez.
- Download do arquivo original, reaproveitando o endpoint existente `/atendimento/{agendamento_id}/anexos/{anexo_id}/baixar`.

**Metadados**
- Painel lateral recolhível, somente leitura: data do atendimento e link para o agendamento de origem (correção #7 — sem edição inline, pois não há campo editável na tabela hoje).

## 7. UX / acessibilidade / qualidade

- Alvos de clique ≥ 40px no viewer; ícones com `aria-label`; foco preso no overlay enquanto aberto (focus trap) e devolvido à miniatura de origem ao fechar.
- Respeitar `prefers-reduced-motion`: sem transições animadas (mesmo padrão já usado em `.galeria-thumb`, `app/static/css/layout.css:343-345`).
- Imagens grandes: `loading="lazy"` nas miniaturas (novo — não implementado hoje); no viewer, pré-carregar apenas as vizinhas (anterior/próxima).
- Exibir aviso quando a imagem não carregar (arquivo removido/corrompido), sem quebrar o viewer.
- Nenhum texto do viewer menor que 12px; contraste AA sobre o fundo escuro do novo token.

## 8. Decisões a Confirmar

| # | Decisão | Recomendação (default) |
|---|---|---|
| **D1** | Filtro por categoria de imagem, citado na versão anterior mas sem coluna de dados que o suporte | Não implementar filtro por categoria nesta rodada — exigiria nova coluna + migration, fora do escopo atual. Se desejado no futuro, tratar como pedido separado |
| **D2** | Painel de metadados editável (legenda), citado na versão anterior mas sem coluna de dados que o suporte | Painel somente leitura nesta rodada (data + link do agendamento). Campo de legenda editável fica para pedido futuro explícito, caso o usuário confirme a necessidade |
| **D3** | Modo de comparação lado a lado (dois painéis, zoom/pan sincronizado) | Implementar nesta rodada, mas como último item do lote de JS (maior custo/risco) — se o prazo apertar, pode ser adiado para uma iteração seguinte sem bloquear o restante do viewer |
| **D4** | Suporte completo a gestos de toque (pinça, swipe) | Tratar como boa prática desejável, não bloqueante — QiON é majoritariamente utilizado em desktop; degradar graciosamente (mouse/teclado sempre funcionais) é aceitável se o suporte a toque não for trivial |

## 9. Entregáveis e verificação

- Templates: `galeria.html` reescrito (grade agrupada + filtros) e o viewer (pode viver no mesmo arquivo, como partial interno, ou em um partial próprio).
- CSS: novo token `--color-viewer-bg` em `tokens.css`; regras novas do viewer/filmstrip em `layout.css` (ou arquivo de tela equivalente do design system), usando somente tokens existentes/novos — nunca cor hardcoded.
- JS: estender `app/static/js/pages/perfil-clinico-galeria.js` com o módulo `QiON.GaleriaViewer`, preservando o listener de clique já existente ou substituindo-o de forma equivalente.
- Testes `pytest` para: filtros de listagem da galeria (paginação, ordenação), agrupamento por data (se implementado no service), sem quebrar os testes já existentes das demais abas do Perfil Clínico.
- Rodar `python scripts/check_conformance.py` e `pytest` — ambos devem passar antes de concluir.
- Atualizar `CHANGELOG.md` (arquivo já existe na raiz do projeto).

**Revisão de 16/11/2026 (achado 14):** a Galeria passa a mostrar também PDFs, e o visualizador passa a ser usado na tela do agendamento e na aba Arquivos. Regras em `docs/especificacao_perfil_clinico.md` §3.4.

**Fora de escopo (mesmo com as melhorias acima):** suporte a DICOM nativo, medições calibradas (régua/ângulo), anotações sobre a imagem, IA. Se algum desses parecer de alto valor, apenas listar como sugestão futura, sem implementar.
