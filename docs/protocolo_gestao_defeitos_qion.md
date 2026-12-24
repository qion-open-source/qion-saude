# Protocolo de Gestão de Defeitos — QiON

> Como um defeito é registrado, triado, corrigido e fechado. Os critérios de criticidade e a regressão dirigida estão em
> `docs/especificacao_testes_manuais_qion.md` §6; aqui ficam o registro, os rótulos e o caminho até o fechamento.

Status: vigente desde dezembro de 2026, por decisões de 18/11/2026 (itens 6.1, 6.2, 6.4 e 6.7 do backlog). Substitui o
registro em planilha e a numeração própria de defeito, que nunca chegaram a ser usados.

---

## 1. Onde registrar

| O que você encontrou | Onde registrar |
|---|---|
| Defeito comum | Issue no repositório público `qion-open-source/qion-saude`, pelo formulário **Defeito** |
| Ideia ou mudança | Issue no mesmo repositório, pelo formulário **Melhoria** |
| Resultado de uma rodada de testes | Issue no mesmo repositório, pelo formulário **Resultado de ciclo de testes** |
| Alguém vê ou muda dado que não devia, ou dado de paciente aparece onde não devia | **Nunca em Issue.** Siga o `SECURITY.md` (aviso privado ou e-mail) |

- O número da Issue (`#N`) é o número do defeito. Não há outra numeração.
- **Nunca** entra dado real: nome, telefone, CPF, foto, documento, nome de clínica ou endereço do servidor dela. Vale para
  texto, captura de tela e log. Defeito visto numa clínica é refeito com dado fictício antes de virar Issue.
- Os formulários ficam em `.github/ISSUE_TEMPLATE/`. Eles só exigem os campos obrigatórios em repositório público.
- Enquanto o repositório público não abre, o defeito segue pelo painel de backlog do projeto.

## 2. Campos do defeito

Os campos são os do formulário **Defeito** (`.github/ISSUE_TEMPLATE/defeito.yml`), que é a fonte única. Eles cobrem a lista de
`docs/especificacao_testes_manuais_qion.md` §6.1. Outra pessoa tem de conseguir repetir o problema só com o que está escrito.

## 3. Rótulos

Quem abre a Issue não escolhe rótulo: o formulário põe o tipo e a triagem põe o resto.

| Rótulo | Cor | Significado |
|---|---|---|
| `defeito` | `d73a4a` | Algo não funciona como deveria |
| `melhoria` | `a2eeef` | Ideia ou mudança |
| `ciclo-de-teste` | `c5def5` | Resultado de uma rodada de testes manuais |
| `sev:bloqueante` | `b60205` | Segura a versão inteira |
| `sev:alta` | `d93f0b` | Segura o módulo |
| `sev:media` | `fbca04` | Incorreto, mas contornável |
| `sev:baixa` | `0e8a16` | Só aparência ou texto |
| `status:triado` | `bfd4f2` | Criticidade confirmada e próximo passo escrito na Issue |
| `status:em-correcao` | `5319e7` | Correção em andamento |
| `status:aguardando-reteste` | `f9d0c4` | Correção pronta, falta outra pessoa repetir o teste |
| `reteste-ok` | `0e8a16` | Reteste feito por outra pessoa e aprovado |
| `coevolutivo` | `006b75` | Deixa uma regra, um teste ou um verificador novo |

O módulo é o rótulo `mod:<prefixo>`, em minúsculas, com os prefixos de `docs/especificacao_testes_manuais_qion.md` §3.2
(ex.: `mod:age`), todos na cor `ededed`.

**Criar ou atualizar os rótulos** (uma vez, antes de abrir o repositório; pode ser repetido sem estrago). Na raiz do
repositório, no Git Bash:

```bash
REPO=qion-open-source/qion-saude
sed -nE 's/^\| `([^`]+)` \| `([0-9a-f]{6})` \| (.*) \|$/\1|\2|\3/p' docs/protocolo_gestao_defeitos_qion.md |
  while IFS='|' read -r nome cor texto; do
    gh label create "$nome" --color "$cor" --description "$texto" --force --repo "$REPO" < /dev/null
  done
sed -nE 's/^\| `([A-Z]{3})` \| ([^|]+) \| [^|]* \| [^|]* \| .*$/\1|\2/p' docs/especificacao_testes_manuais_qion.md |
  while IFS='|' read -r prefixo area; do
    gh label create "mod:$(echo "$prefixo" | tr 'A-Z' 'a-z')" --color ededed --description "$area" --force --repo "$REPO" < /dev/null
  done
```

## 4. Caminho do defeito

| Etapa | Quem | O que acontece |
|---|---|---|
| 1. Aberto | Quem testou | Issue pelo formulário, sem rótulo `status:` |
| 2. Triado | Claude Code, com confirmação de Augusto | Confere se dá para repetir, se há dado real e se já existe outra igual; põe `sev:`, `mod:` e `status:triado` e o marco (milestone) da versão |
| 3. Em correção | Claude Code | Prompt com nome descritivo, que cita `#N` no texto; `status:em-correcao` |
| 4. Aguardando reteste | Claude Code | Correção na `main`, com os testes e a conformidade verdes; `status:aguardando-reteste` |
| 5. Fechado | Ver seção 5 | Fechamento à mão, com a versão em que saiu |

- **Dado real ou falha de permissão numa Issue aberta:** apague a Issue inteira na hora (só editar deixa o texto antigo no
  histórico dela), leve o caso ao canal privado do `SECURITY.md` e avise quem abriu.
- **Reteste que falha:** a Issue continua aberta, ou é reaberta, e volta para `status:triado` com uma nota do motivo.

## 5. Fechamento

Toda Issue fecha **à mão**. A correção acontece no repositório privado do projeto e chega ao público como um commit por
versão, então nada fecha a Issue sozinho.

- **`sev:bloqueante` e `sev:alta`:** só depois que **outra pessoa**, e não quem corrigiu, repete o cenário original e põe
  `reteste-ok`.
- **`sev:media` e `sev:baixa`:** quando sai a versão com a correção.
- Pull request e commit citam a Issue com `Refs #N`. Nunca use `Fixes #N` nem `Closes #N`.
- O comentário de fechamento diz a versão e o que ficou de aprendizado: a regra, o teste ou o verificador novo, ou por que
  não coube nenhum.

## 6. Liberar uma versão

O marco (milestone) tem o número da versão. Ela não sai com `sev:bloqueante` aberto no marco, nem com `sev:alta` aberto num
módulo que mudou. A regressão dirigida depois da correção segue `docs/especificacao_testes_manuais_qion.md` §6.4.
