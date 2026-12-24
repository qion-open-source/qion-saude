# Prompt — Identidade Visual (Logomarca) do QiON

## INÍCIO DO PROMPT

**Decisões D1–D7 confirmadas pelo usuário em 2026-08-04, conforme as recomendações abaixo. Executar os lotes na ordem.**

---

## Contexto

Projeto QiON — sistema de gestão clínica desktop-first. Stack: FastAPI + Jinja2 + SQLite. Esta tarefa regulariza o uso da logomarca oficial do QiON (fornecida pelo designer em três cores — Ciano, Branca, Preta — e três níveis de composição) dentro do sistema. É trabalho de assets estáticos + templates/CSS pontuais — sem alterações em routers, services, repositories ou schema.

**Fonte oficial dos assets:** pasta compartilhada do Google Drive "QiON" (`QiON_Logo`, `QiON_MarcaPrincipal`, `QiON_MarcaCompleta`, `QiON_Fontes`), de propriedade do designer ("Jão"). Confirmada e inspecionada em 2026-08-04.

---

## Arquivos de referência (leia primeiro)

```
app/static/qion.png                    ← master atual (2000×2000 RGBA, ícone ciano) — já correto, ver Diagnóstico
app/static/qion.ico / favicon.png / icon-192.png / icon-512.png
app/templates/base.html                ← sidebar (.sb-logo/.sb-logo-img) e topbar mobile (.mob-topbar-logo)
app/templates/identity/login.html      ← .login-logo (hoje é texto, não imagem)
app/templates/identity/setup.html
app/templates/identity/recuperar_senha.html
app/templates/identity/redefinir_senha.html
app/templates/identity/aceitar_convite.html
app/static/css/auth.css                ← .login-logo/.setup-logo/.logo (linha ≈43) e body.auth-dark (linha ≈22)
app/static/css/sidebar.css             ← .sb-logo/.sb-logo-img (linha ≈56)
app/static/css/tokens.css              ← --color-primary, --color-nav-bg, --color-bg
scripts/generate_icons.py              ← pipeline de ícones, fonte única = app/static/qion.png
docs/prompt_implantacao_icone_qion.md       ← spec irmã (ícones de instalador/PWA), já implementada
docs/padroes_canonicos.md
docs/design_system.md
```

**Não confundir com:** `app/static/uploads/logomarcas/` + campo `pj.logomarca_foto` (`app/templates/pessoas_juridicas/detalhe.html`) e `cabecalho_logomarca` em `documentos/pdf.html`/`pops/pdf.html` — essa é a logomarca da **pessoa jurídica/profissional cliente**, usada no papel timbrado dos documentos que o QiON gera para o cliente. Não é a marca do QiON e este prompt **não a altera**.

---

## Diagnóstico (estado atual verificado)

1. **Único master em uso hoje:** `app/static/qion.png` — 2000×2000, RGBA, fundo transparente. Comparado visualmente com `QiON_Logo_Ciano.png`/`.svg` do Drive: **é o mesmo ícone, mesma cor** (o mark "Q" com símbolo de power embutido) — não é uma versão divergente, apenas um export em resolução maior que o do Drive (1248×1248). Não há problema de autenticidade a corrigir, apenas de **governança de origem/local canônico**.
2. Esse master alimenta: `.sb-logo-img` (sidebar, fundo `--color-nav-bg: #1A1A1A`), `.mob-topbar-logo-img` (topbar mobile, mesmo fundo escuro) e todo `scripts/generate_icons.py` (favicon, ícones PWA, `qion.ico` do instalador).
3. **Login/Setup/Recuperar senha/Redefinir senha/Aceitar convite não usam a logomarca real.** `.login-logo`/`.setup-logo`/`.logo` (`auth.css` linha ≈43-50) é texto "QiON" estilizado em `--color-primary` (azul `#2563eb`) — nem a cor da marca (ciano) nem a tipografia oficial. Fundo dessas telas é claro (`--color-bg: #f0f2f5`, cartão `--color-surface: #fff`).
4. Existe uma variante `body.auth-dark` (`--color-nav-bg`) usada na tela de encerramento de sessão — hoje sem nenhuma logomarca.
5. **A marca oficial tem três níveis de composição**, todos entregues em Ciano/Branca/Preta × SVG/PNG/PDF/JPG:
   - `QiON_Logo` — ícone isolado (o mark "Q" + power), sem texto. É o que o app já usa no sidebar/topbar/favicon.
   - `QiON_MarcaPrincipal` — ícone + wordmark "QiON" (tipografia oficial, peso leve, "i" com ponto circular).
   - `QiON_MarcaCompleta` — ícone + wordmark + tagline "Gestão em saúde".
   Nenhum dos dois lockups com texto (`MarcaPrincipal`/`MarcaCompleta`) é usado hoje — o app recria uma aproximação manual via CSS (item 3), o que é a maior inconsistência de marca encontrada.
6. **Achado colateral (pasta OneDrive do usuário, não o Drive do designer):** contém um segundo master `qion_Logo_ciano.png` (1248×1248) e um conjunto completo de ícones pré-gerados por ferramenta externa (`android-icon-*`, `apple-icon-*`, `ms-icon-*`, `favicon.ico`, `manifest.json`, `browserconfig.xml`) — nunca integrados ao app, redundantes com `scripts/generate_icons.py`. Descartado (D5, confirmado).
7. **Tipografia da marca:** `QiON_Fontes/fontes.txt` especifica a fonte `"finalsix"` (peso 200), servida via Adobe Fonts/Typekit (`use.typekit.net/ifm2bfk.css`), fallback `Microsoft YaHei UI Light`. O QiON não carrega essa fonte hoje (usa apenas fontes de sistema — `--font` em `tokens.css`). Os lockups `MarcaPrincipal`/`MarcaCompleta` já trazem o texto **vetorizado** (não é texto real) — portanto podem ser usados como imagem sem depender da licença/CDN da Typekit. Adotar a fonte "finalsix" para texto vivo da UI é uma decisão maior, de tipografia geral do produto, e está **fora do escopo** deste prompt (ver Guardrails).
8. **Governança de acesso:** a pasta do Drive está compartilhada como "qualquer pessoa com o link pode editar", com 2 colaboradores externos. Uma vez que os arquivos sejam importados ao repositório (fonte de verdade passa a ser o Git), recomenda-se ao usuário restringir essa pasta para "somente leitura" ou revogar o link, evitando que uma edição futura no Drive divirja silenciosamente do que está versionado.

---

## Decisões (confirmadas — implementar conforme abaixo)

**D1 — Estrutura de pastas e nomenclatura no repositório.**
Confirmado: `app/static/img/marca/`, kebab-case (consistente com `icon-192.png`/`icon-512.png` já existentes), formato `qion-<nivel>-<cor>.<ext>`:

```
app/static/img/marca/
├── qion-icone-ciano.svg   / qion-icone-ciano.png
├── qion-icone-branca.svg  / qion-icone-branca.png
├── qion-icone-preta.svg   / qion-icone-preta.png
├── qion-marca-principal-ciano.svg   / .png
├── qion-marca-principal-branca.svg  / .png
├── qion-marca-principal-preta.svg   / .png
├── qion-marca-completa-ciano.svg    / .png
├── qion-marca-completa-branca.svg   / .png
└── qion-marca-completa-preta.svg    / .png
```
18 arquivos (3 níveis × 3 cores × 2 formatos). SVG = fonte de verdade (vetorial, escalável); PNG = fallback raster para `<img>` simples e para o pipeline de ícones (mesmo papel que `qion.png` hoje). Os formatos PDF/JPG entregues pelo designer são material de apoio (impressão/apresentação) e não precisam entrar no repositório — ficam arquivados na origem (Drive/OneDrive do usuário).
`app/static/qion.png` (e o `.ico`/favicons derivados) são **aposentados** deste local solto e passam a apontar para `qion-icone-ciano.png` — atualizar as ~3 referências (`base.html` ×2, `scripts/generate_icons.py`).

**D2 — Regra de aplicação por contexto (qual nível + qual cor em cada superfície).**

| Superfície | Nível | Cor | Motivo |
|---|---|---|---|
| Sidebar (`.sb-logo-img`, fundo `#1A1A1A`) | Ícone | Ciano | já em uso, contraste adequado sobre fundo escuro; mantém 1 única cor de marca em toda a UI viva |
| Topbar mobile (`.mob-topbar-logo-img`) | Ícone | Ciano | mesmo fundo do sidebar |
| Favicon / ícones PWA / `qion.ico` do instalador / taskbar | Ícone | Ciano | fundo transparente, reconhecível em qualquer tema do SO |
| Login / Setup / Recuperar senha / Redefinir senha / Aceitar convite (fundo claro) | **Marca Principal** | Ciano | substitui o texto CSS aproximado por imagem oficial — corrige cor (azul→ciano) e tipografia |
| Tela de encerramento de sessão (`body.auth-dark`, fundo escuro) | Marca Principal | Branca | único ponto de fundo escuro fora do sidebar; branca garante contraste sem depender de ciano funcionar bem em qualquer variação futura de fundo |
| Papelaria/PDF gerado pelo sistema (`cabecalho_logomarca`) | — | — | inalterado — é a marca do cliente, nunca a do QiON |
| Materiais formais do próprio QiON (manuais, apresentações, e-mail institucional, se/quando existirem) | Marca Completa | Preta (impressão) ou Ciano (tela) | uso corporativo padrão; preta evita gasto de toner colorido e funciona em fotocópia |

Regra geral: nunca recolorir a marca via CSS (`filter`, `mix-blend-mode`, `opacity` etc.) — sempre usar o arquivo do variante de cor correta. Área de proteção mínima recomendada: espaço livre ao redor da marca ≥ altura do "Q" do ícone; altura mínima de uso: 16px para o ícone isolado, 20px de altura de ícone para os lockups com texto (abaixo disso o texto perde legibilidade).

**D3 — Substituir `.login-logo`/`.setup-logo`/`.logo` (texto) pela Marca Principal (imagem) nas 5 telas de autenticação.**
Confirmado: sim — é a correção mais visível de identidade de marca encontrada neste diagnóstico.

**D4 — Fonte do pipeline de ícones (`generate_icons.py`).**
Confirmado: trocar a fonte de `app/static/qion.png` para `app/static/img/marca/qion-icone-ciano.png` (mesmo conteúdo visual, apenas no novo local canônico). Não é necessário regerar `qion.ico`/favicons imediatamente após a migração de pasta — o conteúdo é idêntico, só muda o caminho de origem no script.

**D5 — Descartar o conjunto de ícones pré-gerados encontrado no OneDrive** (`android-icon-*`, `apple-icon-*`, `ms-icon-*`, `favicon.ico`, `manifest.json`, `browserconfig.xml`) em favor do pipeline interno já homologado (`docs/prompt_implantacao_icone_qion.md`).
Confirmado: descartar — evita duas fontes de verdade para o mesmo ícone.

**D6 — Não adotar a fonte "finalsix" (Adobe Fonts/Typekit) para texto vivo da UI neste prompt.**
Confirmado: os lockups `MarcaPrincipal`/`MarcaCompleta` são sempre consumidos como imagem (SVG/PNG), nunca como texto real — evita depender de uma assinatura/CDN externa (contrário ao padrão já estabelecido do projeto de vendorizar bibliotecas — FullCalendar, Quill — para eliminar dependência de rede). Se o usuário quiser tipografia de marca em texto vivo da UI no futuro, isso é uma decisão maior de design system, tratada em prompt separado.

**D7 — Governança da pasta de origem no Google Drive.**
Confirmado: após a importação (Lote 1), o usuário revisa o compartilhamento da pasta `QiON` no Drive e restringe para leitura, ou baixa uma cópia definitiva e revoga o link de edição pública — o Git passa a ser a fonte de verdade versionada.

---

## Plano de execução em lotes

### Lote 0 — Obter os 18 arquivos (pré-requisito, fora do Git)

Baixar de `QiON_Logo/{SVG,PNG}`, `QiON_MarcaPrincipal/{SVG,PNG}` e `QiON_MarcaCompleta/{SVG,PNG}` (pasta do Drive) os arquivos `QiON_Logo_{Ciano,Branca,Preta}.{svg,png}`, `QiON_MarcaPrincipal_{Ciano,Branca,Preta}.{svg,png}` e `QiON_MarcaCompleta_{Ciano,Branca,Preta}.{svg,png}` — 18 arquivos. Renomear conforme D1 ao colocar em `app/static/img/marca/`.

### Lote 1 — Importar assets e criar a estrutura de pastas

Criar `app/static/img/marca/` com os 18 arquivos renomeados (D1). Nenhuma alteração de código neste lote.

### Lote 2 — Sidebar e topbar mobile (`base.html`, `sidebar.css`)

Atualizar os dois `<img src="/static/qion.png">` (linhas ≈40 e ≈263 de `base.html`) para `/static/img/marca/qion-icone-ciano.png`. Nenhuma mudança de CSS necessária (`.sb-logo-img`/`.mob-topbar-logo-img` já dimensionam por classe).

### Lote 3 — Telas de autenticação (D3)

Em `login.html`, `setup.html`, `recuperar_senha.html`, `redefinir_senha.html`, `aceitar_convite.html`: substituir o elemento de texto `.login-logo`/`.setup-logo`/`.logo` por `<img src="/static/img/marca/qion-marca-principal-ciano.png" alt="QiON" class="auth-logo-img">`. Em `auth.css`, remover a regra de texto (linha ≈43-50) e criar `.auth-logo-img` com altura fixa (recomendação: 40px, `object-fit: contain`) — calibrar visualmente contra o card `.login-box`/`.setup-box`.
Se a tela de encerramento de sessão (`body.auth-dark`) ganhar logo (hoje não tem), usar `qion-marca-principal-branca.png`.

### Lote 4 — Pipeline de ícones (`generate_icons.py`)

Atualizar `MASTER = STATIC / "qion.png"` para `STATIC / "img" / "marca" / "qion-icone-ciano.png"`. Remover `app/static/qion.png` do controle de versão somente após confirmar que nada mais referencia o caminho antigo (`grep -r "qion.png" app/`).

### Lote 5 — Documentação canônica

Adicionar a `docs/design_system.md` uma seção curta "Identidade Visual (Marca)" apontando para este documento (sem duplicar conteúdo). Atualizar a lista de "Docs de referência" do projeto.

Ao final de cada lote: `python scripts/check_conformance.py` saída **0** (assets estáticos não disparam o checker, mas os lotes 2-4 tocam templates/CSS/Python).

---

## Critérios de aceite

- [ ] `app/static/img/marca/` contém os 18 arquivos nomeados conforme D1.
- [ ] Sidebar e topbar mobile carregam a partir do novo caminho, sem mudança visual.
- [ ] As 5 telas de autenticação exibem a Marca Principal em ciano (imagem real, não mais texto CSS aproximado).
- [ ] `scripts/generate_icons.py` gera os mesmos 4 artefatos a partir da nova fonte, sem diferença visual.
- [ ] `app/static/qion.png` removido apenas após confirmar ausência de outras referências.
- [ ] Nenhuma alteração em `cabecalho_logomarca`, `pj.logomarca_foto` ou qualquer fluxo de papelaria do cliente.
- [ ] `python scripts/check_conformance.py` saída **0**.
- [ ] Commit convencional: `feat(marca): canoniza logomarca oficial QiON (ciano/branca/preta) e substitui texto aproximado pela marca real`.

---

## Guardrails

- **Escopo mínimo.** Não alterar `--color-primary` nem qualquer outro token de cor global — isso afetaria botões/links em todo o app e é uma decisão de design system maior, fora deste prompt.
- **Não adotar a fonte "finalsix"/Typekit** para texto vivo (D6). Lockups com texto são sempre imagem.
- **Não tocar** em `cabecalho_logomarca`, `pj.logomarca_foto`, `static/uploads/logomarcas/` nem nos templates de PDF de documentos/POPs — pertencem à marca do cliente, não à do QiON.
- **Fonte única de verdade:** todo uso futuro da marca QiON deriva de `app/static/img/marca/`. Nunca reexportar/recortar a marca manualmente fora desse conjunto.
- **Em ambiguidade real (ex.: calibração visual de tamanho do logo nas telas de auth), pergunte antes de decidir.**

## FIM DO PROMPT
