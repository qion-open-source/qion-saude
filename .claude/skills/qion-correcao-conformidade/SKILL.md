---
name: qion-correcao-conformidade
description: Corrige uma violação de conformidade do QiON apontada por scripts/check_*_conformance.py, pelo hook de conformidade ou por um código de regra (BR*, CR*, H*, L*, J*, PDF*, A*, R*, GF*, DP*, LC*, T*), seguindo as 3 fases de docs/padroes_canonicos.md §11 — correção no código, ajuste de memória/padrão/verificador e varredura de reincidência em módulos análogos (delegada ao subagente qion-varredura-reincidencia). Use ao receber uma violação ou um código de regra para corrigir. Não faz bump, tag, deploy nem arquivamento de documento.
---

# Correção de violação de conformidade (QiON)

Esta skill é um ponteiro. O procedimento é `docs/padroes_canonicos.md` §11; leia-o inteiro antes de
agir e siga-o. Nada aqui substitui ou resume as regras dele.

## Antes de começar

1. Identifique o código da regra e o `arquivo:linha` da violação (saída do verificador ou do hook).
2. Localize o documento e o verificador do domínio pela tabela do §1 de `docs/padroes_canonicos.md`
   (o índice injetado no início da sessão, gerado por `scripts/gerar_indice_regras.py`, dá o
   verificador de cada código).
3. Se a correção vier de um `docs/prompt_*.md`, as regras do prompt prevalecem sobre esta skill.

## Execução

- **Fase 1 (código):** siga o §11 Fase 1.
- **Fase 2 (memória, padrão, verificador):** siga o §11 Fase 2. Regra nova em verificador só com
  prompt dedicado, salvo se o prompt da execução pedir.
- **Fase 3 (reincidência):** para o item 3.2, delegue ao subagente `qion-varredura-reincidencia`,
  passando o código da regra e o `arquivo:linha` original. Confira a lista de módulos inspecionados
  que ele devolve antes de aceitar a tabela; se a lista for rasa, peça nova varredura. Depois aplique
  3.3 e 3.4 do §11 no contexto principal.

Organize o trabalho em lotes, com as regras de ouro do `CLAUDE.md` (verde obrigatório e commit por
lote; T6/T7).

## Limites

- Não faz bump, tag, deploy nem atualização de `CHANGELOG.md` (`CLAUDE.md`, regras de ouro).
- Não decide arquivamento de documento.
- Não copia regras do §11 nem de documentos de padrão para esta skill ou para a resposta.
