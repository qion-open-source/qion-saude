## O que muda e por quê

Refs #

<!-- Use sempre "Refs #N". "Fixes" e "Closes" não servem aqui: a Issue fecha à mão, depois do reteste ou da versão. -->

## Como conferir

<!-- Passos para outra pessoa repetir o cenário, com dados fictícios. -->

1.

## Antes de pedir revisão

- [ ] `scripts/check_conformance.py` termina com saída 0.
- [ ] `pytest -n auto` termina verde, com teste novo para a mudança quando ela tem lógica.
- [ ] Todo commit tem a minha assinatura DCO (`git commit -s`) e, se usei IA, a linha `Assisted-by:`.
- [ ] Não há dado real de paciente, de pessoa ou de clínica no código, nos testes, nas telas nem nos logs.
- [ ] Não é correção de falha de segurança ainda não publicada (nesse caso, siga o `SECURITY.md`).

## O que aprendemos

<!-- A regra, o teste ou o verificador que impede este defeito de voltar; ou por que não coube nenhum. -->
