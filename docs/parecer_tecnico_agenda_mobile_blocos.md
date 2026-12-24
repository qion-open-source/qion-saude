# Parecer Técnico — Agenda Mobile em Blocos (Calendário → Mini-calendário → Legenda)

**Status:** parecer técnico para decisão — não é prompt de execução
**Contexto:** ajuste pós-implementação da Fase C de `docs/archive/prompt_adaptacao_mobile.md` (agenda mobile)
**Autor da análise:** verificação direta do código em `C:\Dev\qion` + captura de tela do dispositivo (2026-07-23)

---

## 1. Objetivo

Avaliar a proposta de reorganizar a agenda em viewport mobile (≤ 768px) em três blocos empilhados, nesta ordem: (1) calendário de agendamentos, (2) mini-calendário, (3) legenda — em vez do comportamento atualmente codificado (mini-calendário e legenda ocultos).

## 2. Estado atual verificado no código — e diagnóstico da captura

**Achado central: o código já implementa a ocultação.** `calendar.css:242-263` contém o bloco `@media (max-width: 768px)` com `.mini-cal-panel { display: none; }` e `.agenda-layout { flex-direction: column; }`. A captura enviada, porém, mostra o **layout desktop antigo** (painel lateral visível à esquerda, calendário espremido à direita) — ou seja, o CSS novo **não chegou ao navegador do dispositivo**.

Diagnóstico da divergência:

| # | Achado | Evidência |
|---|---|---|
| 1 | O bloco mobile existe e está correto no repositório: mini-cal oculto, layout em coluna, header com wrap, `#fc-container` compacto | `calendar.css:242-263` |
| 2 | A captura exibe simultaneamente a **top bar mobile nova** (hambúrguer — Fase B) e o **layout de agenda antigo** — sinal de CSS parcialmente atualizado no cliente | captura + `base.html` |
| 3 | `sidebar.css` (top bar) é carregado por `base.html` **com cache-busting** `?v={{ _sv }}`; `calendar.css` é carregado no `extra_head` da agenda **sem** parâmetro de versão | `base.html:11-17` vs. `calendario.html:6` |
| 4 | Nenhum CSS de página carregado via `extra_head` usa `?v=` (calendar, dashboard, mensageria, importacao, galeria-viewer, auth) — lacuna sistêmica de versionamento, não exclusiva da agenda | grep em `app/templates` |
| 5 | O `StaticFiles` do Starlette envia `ETag`/`Last-Modified` sem `Cache-Control` — navegadores aplicam **cache heurístico** (arquivo estável há meses ganha TTL longo) e podem servir a cópia velha sem revalidar; o service worker (`networkFirstWithFallback`, `sw.js:111-121`) usa `fetch(req)`, que **passa pelo cache HTTP** do navegador | `sw.js` + comportamento padrão Starlette/navegadores |
| 6 | `SHELL_V` foi corretamente incrementado para `v14` e o FullCalendar vendorizado está precacheado — os caches do **service worker** foram purgados; o cache **HTTP** do navegador é camada independente e não é afetado por esse bump | `sw.js:1-3,27` |
| 7 | Restante da Fase C confirmado conforme prompt: `timeGridDay` default mobile sem `view` na URL, toolbar reduzida, touch inerte (`editable: !IS_TOUCH`, `dateClick` com guarda), vendor sem jsdelivr | `calendario.html:62-65,110-118,126-128,153-154,56` |

**Conclusão do diagnóstico:** a causa mais provável do sintoma da captura é **`calendar.css` obsoleto em cache** (link sem `?v={{ _sv }}` + cache heurístico), não um defeito do CSS implementado. Confirmável no aparelho com recarga forçada (ou aba anônima). Independentemente disso, a proposta de blocos abaixo **substitui** a decisão anterior de ocultar — os dois ajustes devem sair juntos.

## 3. Parecer de viabilidade

**Viável, esforço pequeno, risco baixo.** A proposta é superior à ocultação por dois motivos funcionais:

1. **O mini-calendário é o melhor navegador de dias no mobile:** tocar um dia executa `cal.gotoDate()` (`calendario.html:256-258`) — exatamente o requisito "navegação entre dias" do escopo, mais eficiente que repetidos prev/next para saltos distantes.
2. **A legenda tem valor no primeiro contato mobile** (cores de status sem tooltip de hover) e, ao final da página, não obstrui nada.

A ordem desejada (calendário → mini-cal → legenda) é obtida **somente com CSS**, sem tocar o DOM: o HTML já tem `.mini-cal-panel` (contendo `#mini-cal` e depois `.agenda-legenda`) e `.agenda-main` como irmãos em `.agenda-layout` (`calendario.html:25-48`). Com `flex-direction: column` (já aplicado) basta inverter a ordem visual com `order` e dar largura total ao painel. Dentro do painel, mini-cal e legenda já se apresentam nessa ordem, um sobre o outro, separados pela borda existente (`calendar.css:22-26`).

## 4. Impactos

- **Navegação:** ao tocar um dia no mini-cal, o calendário principal (acima) muda fora da área visível — sem um scroll automático para o topo do `#fc-container`, o usuário não percebe a mudança. Ajuste de ~3 linhas no `dateClick` do mini-cal (condicionado a `IS_MOBILE`).
- **Componentes:** nenhum novo. Overrides do mini-cal (`calendar.css:146-158`) funcionam em largura total; `prev`/`next` do mini-cal têm alvos pequenos — cobertos por bump de `min-height` sob `pointer: coarse`. A legenda em coluna única (12 itens) alonga a página; grade de 2 colunas no breakpoint corta a altura pela metade.
- **Desktop:** zero impacto — todas as regras ficam dentro do bloco `@media (max-width: 768px)` já existente.
- **Entrega ao cliente (crítico):** sem cache-busting no link, esta e futuras alterações de `calendar.css` continuarão chegando de forma errática aos dispositivos (achados 3-5). Adicionar `?v={{ _sv }}` ao link resolve para a agenda; a mesma lacuna nos demais CSS de página (achado 4) fica registrada para correção em lote próprio.

## 5. Recomendações

1. **R1 — Empilhamento CSS-only** no bloco ≤ 768px de `calendar.css`: remover `display: none`; `.agenda-main { order: 1; width: 100%; }`, `.mini-cal-panel { order: 2; width: 100%; }`. Mantém um único DOM; mini-cal e legenda seguem no mesmo card, visualmente separados pela borda existente.
2. **R2 — Cache-busting:** `calendar.css?v={{ _sv }}` em `calendario.html:6` (o `_sv` já é global — usado em `base.html`).
3. **R3 — Scroll pós-toque no mini-cal:** em `IS_MOBILE`, após `cal.gotoDate()`, rolar suavemente até `#fc-container` (respeitando `prefers-reduced-motion`).
4. **R4 — Legenda em 2 colunas** no breakpoint (grid simples em `.agenda-legenda`).
5. **R5 — Alvos de toque do mini-cal:** sob `pointer: coarse`, `min-height` dos botões e células conforme `--touch-target` (proporcionalidade avaliada na execução — célula de date picker pode ficar abaixo de 44px se a área tocável total for adequada).

## 6. Decisões a confirmar (com recomendação)

| # | Decisão | Recomendação (default) |
|---|---|---|
| **D1** | Estrutura dos blocos 2 e 3 | **CSS-only, DOM intocado** (mini-cal e legenda no mesmo card, empilhados e separados por borda). Alternativa — cards visualmente independentes — exige reestruturar o template com wrapper para preservar o desktop; custo sem ganho funcional |
| **D2** | Scroll automático ao topo do calendário após tocar dia no mini-cal (R3) | **Sim** — sem ele, a navegação pelo mini-cal parece "não funcionar" no mobile |
| **D3** | Legenda em 2 colunas no mobile (R4) | **Sim** — página mais curta, sem perda de leitura |
| **D4** | Corrigir cache-busting agora | **Sim para `calendar.css`** (mesmo lote); demais CSS de página (achado 4) em prompt futuro dedicado, fora deste escopo |

## 7. Conclusão

A proposta de blocos é tecnicamente trivial e funcionalmente melhor que a ocultação vigente — o mini-calendário passa a ser o mecanismo primário de navegação entre dias no mobile. O ponto de maior valor deste parecer, porém, é o diagnóstico: **o sintoma da captura decorre de CSS em cache, não do layout implementado** — sem a correção de versionamento (D4), qualquer ajuste de layout continuará chegando de forma inconsistente aos dispositivos. Confirmadas D1–D4, gero o prompt executável (`docs/archive/prompt_agenda_mobile_blocos.md`) no modelo canônico.
