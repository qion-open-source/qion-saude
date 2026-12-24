# Como contribuir com o QiON

Obrigado pelo interesse em contribuir. Este guia resume o que é preciso para uma contribuição ser aceita.

## Relatar um defeito ou sugerir uma melhoria

Abra uma issue pelo formulário que se aplica (**Defeito**, **Melhoria** ou **Resultado de ciclo de testes**) e use só dados
fictícios. Para testar no seu computador, siga `docs/runbook_ambiente_teste_comunitario.md`, que monta uma instalação com
uma clínica inventada. O caminho da issue até o fechamento está em `docs/protocolo_gestao_defeitos_qion.md`. Falha de
segurança, de permissão ou com dado de paciente não vai em issue: siga o [SECURITY.md](SECURITY.md).

## Antes de uma mudança grande

Abra uma issue descrevendo o problema e a proposta antes de escrever o código. Assim a direção é combinada
antes do trabalho, e ninguém perde tempo com uma mudança que não vai entrar.

## Ambiente de desenvolvimento

A instalação e a execução local estão descritas no [README](README.md). O projeto exige Python 3.12 ou
superior e usa o interpretador do ambiente virtual do próprio projeto (`.venv`). Depois de criar o `.venv`,
siga os dois passos do README: ligue uma vez por clone a conferência de antes do commit
(`git config core.hooksPath .githooks`) e confira o WeasyPrint gerando um PDF pequeno.

## Antes de abrir o pull request

- `scripts/check_conformance.py` deve terminar com saída 0 (os domínios conferidos estão em `CHECKERS`, no
  próprio script; veja `docs/padroes_canonicos.md`).
- `pytest -n auto` deve terminar verde.
- Todo arquivo novo precisa estar coberto por `REUSE.toml` (regra LC2 do verificador de licenciamento;
  veja `docs/licenciamento.md`).

## Como a sua contribuição entra no projeto

Este repositório recebe uma cópia de cada versão, gerada a partir do repositório de trabalho do projeto (que
é privado porque também guarda a operação das instalações). Por isso o pull request não é mesclado aqui:

1. O pull request é revisado aqui, com a conformidade automática e a assinatura DCO.
2. Aceito, ele é aplicado no repositório de trabalho com a sua autoria e o seu `Signed-off-by` preservados.
3. A versão seguinte traz a mudança para cá. O commit da versão cita você com `Co-authored-by` e o
   `CHANGELOG.md` registra a contribuição.
4. O pull request é fechado com um comentário que aponta a versão em que a mudança entrou.

## Assinatura de origem (DCO)

Toda contribuição segue o [Developer Certificate of Origin 1.1](https://developercertificate.org/). Assine
cada commit com `git commit -s`, que acrescenta a linha `Signed-off-by: Seu Nome <seu@email>`.

Ao assinar, você declara, em resumo, que: (a) escreveu a contribuição, ou (b) ela se baseia em trabalho sob
uma licença compatível e você pode enviá-la sob essa licença, ou (c) ela veio de alguém que declarou (a) ou
(b) e você não a alterou; e que entende que a contribuição e a sua assinatura ficam registradas de forma
pública e podem ser redistribuídas segundo a licença do projeto. O texto oficial, em inglês, é o que vale.

## Contribuições feitas com ajuda de inteligência artificial

Você pode usar ferramentas de inteligência artificial (IA) para escrever código, testes ou documentação. Nesse
caso:

1. **Você responde pela contribuição como autor.** A contribuição é sua: leia, entenda e teste tudo o que a
   ferramenta produziu antes de enviar. Não envie o que você não saberia explicar e defender em revisão.
2. **Só uma pessoa assina o DCO.** A linha `Signed-off-by` é sempre de uma pessoa natural. Nunca permita que a
   ferramenta acrescente essa linha em seu nome, nem registre a ferramenta como coautora (`Co-authored-by`) ou
   como autora do commit. Configure a ferramenta para não inserir essas linhas automaticamente (no Claude Code,
   o `.claude/settings.json` deste repositório já faz isso).
3. **Declare o uso.** Acrescente ao commit uma linha `Assisted-by: <ferramenta>`, de preferência com o modelo:
   `Assisted-by: <ferramenta>:<modelo>` (ex.: `Assisted-by: Claude Code:claude-opus-4`). Admite-se mais de uma
   linha e declaração equivalente na descrição do pull request. Ferramentas comuns (editor, corretor
   ortográfico, formatador) não precisam ser declaradas. A ausência da declaração é sinalizada na revisão; a
   responsabilidade do item 1 não se altera.
4. **Licença e origem.** Ao assinar o DCO, você confirma que a contribuição pode ser enviada sob a licença do
   projeto. Não envie trecho que a ferramenta reproduziu de outro projeto com licença incompatível, nem código
   de terceiros sob NDA. Na dúvida, reescreva ou pergunte na issue.
5. **Nada sensível na ferramenta.** Nunca insira dado pessoal real (de paciente, colaborador ou cliente),
   segredo, senha, chave, token ou código de terceiros sob confidencialidade em ferramenta de IA. Use dados
   sintéticos ou anonimizados. O envio a serviço de IA é compartilhamento com terceiro e pode configurar
   transferência internacional de dados.
6. **A revisão é a mesma.** A contribuição feita com IA passa pela mesma revisão, pelos mesmos testes e pela
   mesma verificação de conformidade de qualquer outra, com revisor humano registrado. A equipe pode recusar
   contribuição que pareça gerada sem revisão.

## Licença das contribuições

- Código entra como **AGPL-3.0-or-later**.
- Documentação (arquivos `.md`) entra como **CC-BY-SA-4.0**.

## Marca

O nome QiON, os logotipos e os ícones não estão licenciados pela AGPLv3. Quem publicar um fork deve trocar o
nome e os ativos de marca; veja `LICENSES/LicenseRef-QiON-Marca.txt`.

## Projeto aberto e operação da QiON

Este repositório é o projeto aberto. Os scripts de `deploy/`, os workflows `.github/workflows/deploy-*.yml` e os
runbooks `docs/runbook_deploy_*.md` são ferramentas da operação gerenciada da QiON (veja `deploy/README.md` e a
seção "Projeto aberto e operação da QiON" do `README.md`). Contribuições neles são bem-vindas; mudanças que
dependam das contas da QiON (zona `qion.site`, repositórios, segredos) ficam a critério da QiON. Issues e pull
requests tratam do código; uma instalação feita por terceiro é de responsabilidade de quem a fez.

## Dados de pacientes

**Nunca** cole dado real de paciente em issue, pull request, captura de tela ou log. Use dados fictícios.

## Segurança e conduta

- Vulnerabilidades: siga o [SECURITY.md](SECURITY.md); não abra issue pública.
- Convivência: este projeto adota o [Código de Conduta](CODE_OF_CONDUCT.md).
