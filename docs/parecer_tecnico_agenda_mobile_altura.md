# Parecer Técnico — Altura do Calendário da Agenda em Mobile

**Status:** parecer técnico para decisão — não é prompt de execução
**Contexto:** segundo ajuste pós-implementação da Fase C de `docs/archive/prompt_adaptacao_mobile.md`; complementar a `docs/parecer_tecnico_agenda_mobile_blocos.md` (D1–D4 ainda não executadas)
**Autor da análise:** verificação direta do código em `C:\Dev\qion` + captura do dispositivo (2026-07-23)

---

## 1. Problema

Com o CSS atualizado chegando ao dispositivo (diagnóstico de cache confirmado), a view `timeGridDay` renderiza o calendário com **altura de ~300px** — apenas ~2 horas visíveis (07h–09h), com rolagem interna própria — enquanto o restante da tela fica vazio. O usuário não vê os agendamentos do dia sem interagir com um scroll aninhado dentro do card.

## 2. Causa-raiz verificada no código

| # | Achado | Evidência |
|---|---|---|
| 1 | A instância **principal** do FullCalendar é criada **sem a opção `height`** | `calendario.html:97-239` (config completa: `locale`, `initialView`, `headerToolbar`, `slot*`, `editable`, fontes, callbacks — nenhum `height`/`contentHeight`/`aspectRatio`) |
| 2 | Sem `height`, o FullCalendar 6 dimensiona o calendário por **`aspectRatio` (default 1.35)**: altura ≈ largura do contêiner ÷ 1.35. Em desktop (~900px+ úteis) isso rende ~700px — por isso o problema nunca apareceu; num card de ~400px rende **~296px**, exatamente o observado na captura | comportamento documentado do FullCalendar + captura |
| 3 | O excedente de slots (07h–19h, 48 slots de 15 min) fica atrás de um **scroller interno** do FullCalendar — em touch, scroll aninhado dentro do scroll da página: o gesto ora rola a página, ora rola o card | consequência do achado 2 |
| 4 | O **mini-calendário** já usa `height: 'auto'` (expande à altura natural do conteúdo, sem scroller interno) — o padrão correto existe no próprio arquivo | `calendario.html:246` |
| 5 | O CSS mobile não impõe altura alguma a `#fc-container` — a causa é exclusivamente a config JS, não o CSS | `calendar.css:242-263` |
| 6 | Sintoma secundário visível na captura: a toolbar do calendário comprime `prev/next + Hoje` sobre o título ("Hoje" sobrepõe "23 de julho de 2026") — a `headerToolbar` mobile foi reduzida, mas não há regra de quebra de linha para `.fc-toolbar` no breakpoint | captura + `calendar.css:242-263` (sem regra para `.fc-toolbar`) |

## 3. Parecer

**Correção trivial, de baixo risco, no lugar certo.** A solução canônica do FullCalendar para mobile é `height: 'auto'`: o calendário assume a altura natural de todos os slots (~1.100–1.200px para 07h–19h em slots de 15 min) e a rolagem passa a ser **uma só — a da página**, eliminando o scroll aninhado. O dia inteiro fica acessível com gesto natural; o cabeçalho sticky da agenda (`agenda-sticky-header`) preserva as ações durante a rolagem.

Aplicar **somente em mobile** (`height: IS_MOBILE ? 'auto' : undefined` — a flag `IS_MOBILE` já existe em `calendario.html:62`), preservando o comportamento desktop atual por `aspectRatio`, que é adequado lá.

**Alternativa descartada:** altura de viewport (`calc(100dvh - deslocamentos)`) com scroller interno — mantém o "app de uma tela", mas conserva o scroll aninhado em touch, exige sincronizar deslocamentos (top bar, header sticky, título) e conflita com o empilhamento de blocos aprovado no parecer anterior (mini-cal e legenda abaixo do calendário pedem fluxo natural de página, não altura travada).

**Interação com o parecer de blocos:** as duas mudanças tocam o mesmo par de arquivos (`calendario.html` + `calendar.css`) e a mesma experiência; com `height: 'auto'`, o mini-cal e a legenda empilhados ficam após ~1.100px de calendário — reforçando a utilidade do scroll suave pós-toque no mini-cal (D2 daquele parecer) também no sentido inverso (âncora/atalho para o topo é desnecessário; o `gotoDate` + scroll já resolve). Recomenda-se **um único prompt e um único lote** para os dois pareceres.

## 4. Recomendações

1. **R1 — `height: 'auto'` em mobile** na instância principal (`IS_MOBILE`), desktop inalterado.
2. **R2 — Toolbar com quebra** no breakpoint: `.fc .fc-toolbar { flex-wrap: wrap; row-gap }` + redução de `--cal-font-title`, eliminando a sobreposição do achado 6.
3. **R3 — Execução consolidada** com as decisões D1–D4 de `parecer_tecnico_agenda_mobile_blocos.md` em um único prompt (`docs/archive/prompt_agenda_mobile_blocos.md`), evitando dois ciclos de release sobre os mesmos arquivos.

## 5. Decisões a confirmar (com recomendação)

| # | Decisão | Recomendação (default) |
|---|---|---|
| **D1** | Estratégia de altura em mobile | **`height: 'auto'`** (rolagem única da página). Alternativa `100dvh` com scroller interno descartada pelos motivos do §3 |
| **D2** | Correção da toolbar (R2) no mesmo lote | **Sim** — mesmo arquivo, sintoma visível na mesma captura |
| **D3** | Prompt único consolidando este parecer + blocos (D1–D4 do parecer anterior) | **Sim** — mesmos arquivos, um só ciclo de verificação no dispositivo |

## 6. Conclusão

A altura insuficiente decorre da ausência de `height` na instância principal do FullCalendar — o `aspectRatio` default, inofensivo no desktop, colapsa o calendário em viewport estreita. `height: 'auto'` condicionado a `IS_MOBILE` resolve com uma linha, alinha o calendário principal ao padrão já usado pelo mini-cal e harmoniza com o layout em blocos aprovado. Confirmadas D1–D3 (e mantidas D1–D4 do parecer de blocos), gero o prompt consolidado.
