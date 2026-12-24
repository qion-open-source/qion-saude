# Licenciamento

Padrão canônico do domínio **Licenciamento**. Verificador: `scripts/check_licenca_conformance.py`
(regras LC1–LC5). A política vale para todo arquivo rastreado pelo Git.

## As três licenças

| Licença | Vale para |
|---|---|
| AGPL-3.0-or-later | O código e tudo que não tem outra licença declarada |
| CC-BY-SA-4.0 | A documentação: os `.md` de `docs/`, da raiz e de `.claude/`, e `scripts/loadtest/README.md` |
| LicenseRef-QiON-Marca | A marca QiON: nome, logotipos e ícones (`LICENSES/LicenseRef-QiON-Marca.txt`) |

Exceções com licença própria: `CODE_OF_CONDUCT.md` (CC-BY-4.0, do Contributor Covenant) e os componentes de
terceiros de `app/static/vendor/` (ver abaixo).

## Fonte única: `REUSE.toml`

A licença de cada arquivo é declarada em `REUSE.toml` (especificação REUSE 3.x), por caminho; a última
anotação que casa vence. Não há cabeçalho SPDX em cada arquivo: com mais de mil arquivos, o cabeçalho
tornaria o diff impossível de revisar. Cabeçalhos por arquivo podem ser acrescentados depois sem mudar a
licença.

Para cobrir um arquivo novo, confira se algum `path` de `REUSE.toml` já o casa. Se o arquivo tem licença
diferente da do padrão (`**`), acrescente uma anotação **depois** das existentes. Cada licença citada precisa
do texto em `LICENSES/<identificador>.txt`.

## Terceiros

Biblioteca de terceiros só entra em `app/static/vendor/<nome>/`, com o texto da licença ao lado, uma anotação
em `REUSE.toml` e uma linha em `THIRD_PARTY_NOTICES.md`. A aplicação não carrega script, folha de estilo
nem fonte de servidor externo (CDN).

## Marca configurável

A marca fica toda em `app/static/img/marca/` (anotação `LicenseRef-QiON-Marca` em `REUSE.toml`). O sistema usa
cinco arquivos dessa pasta, com nomes neutros: `icone.png` (menu lateral e barra do celular), `logo.png` (telas
de acesso, exibido em 116 × 40), `favicon.png`, `icon-192.png` e `icon-512.png` (aba do navegador e aplicativo
instalado). Os demais arquivos da pasta são o kit oficial da marca (`qion-*`), de onde os cinco saem
(`scripts/generate_icons.py`).

O nome vem em camadas: o padrão do código (`QiON`, em `app/marca.py`), depois o fornecedor ou distribuidor
pelo `.env` e, por cima, o administrador da clínica na tela "Identidade do sistema"
(`/identity/configuracoes/identidade`, aberta pelo card de mesmo nome em `/identity/configuracoes`; guardado no
banco, tabela `marca_config`, com registro na auditoria; "Restaurar padrão" volta ao nome do `.env`).
A tela de configuração inicial (`/identity/setup`) mostra sempre o nome do `.env`. Todo uso passa por `nome_sistema()` (o nome que a clínica vê) ou `nome_suporte()` (quem dá
suporte), lidos na hora do uso. Quem distribui uma versão modificada troca a marca sem mexer no código:

- `QUION_MARCA_NOME` — nome exibido nas telas, nos e-mails, nas mensagens de WhatsApp, nos PDFs, no motivo da
  assinatura digital e no manifesto do aplicativo. De 2 a 20 caracteres (letras, números, espaço e `. & ' -`);
  vazio ou inválido = `QiON`, com aviso no log quando inválido.
- `QUION_SUPORTE_NOME` — quem dá suporte ("contate o suporte …" e notificações de importação). Mesmas regras.
- `QUION_MARCA_DIR` — pasta (caminho absoluto) com os cinco arquivos; substitui `app/static/img/marca/` inteira.
  Pasta inexistente impede a inicialização; arquivo faltando gera aviso no log.

As imagens também vêm em camadas: os arquivos oficiais de `app/static/img/marca/`, depois `QUION_MARCA_DIR` e, por
cima, as que o administrador aplica na mesma tela "Identidade do sistema": ícone quadrado (pelo menos 512 × 512) e
logotipo horizontal (pelo menos 80 pixels de altura, de 2 a 5 vezes mais largo que alto), em PNG, JPEG ou WebP até
2 MB, regravados em PNG; o favicon e os ícones 192 e 512 saem do ícone. Ficam na pasta de dados
(`uploads_perfil/marca_sistema/`, que já entra no backup), com prévia antes de aplicar e registro na auditoria;
"Restaurar padrão" volta às imagens da instalação. Os endereços das imagens levam a versão (`?v=`), e o service
worker e a página offline mudam junto. No iPhone, o ícone de quem já instalou o sistema só muda reinstalando.
A tela mostra a imagem em uso e o nome do arquivo enviado (colunas `icone_arquivo` e `logo_arquivo`); o card de
Configurações mostra a situação: "Configurado" (nome, ícone e logotipo escolhidos na tela), "Incompleto" ou "Não
configurado".

Identificadores internos (`window.QiON` no JavaScript, prefixo `QUION_` das variáveis, nomes de cache do service
worker, mensagens de console) não são exibição da marca e ficam como estão.

## Página "Sobre"

A página pública `/sobre` (sem login; link no menu lateral e na tela de entrada) mostra o nome do sistema, a
versão, quem dá suporte, o `NOTICE` e o endereço do código-fonte, e serve em texto puro `/sobre/licenca`
(`LICENSE`), `/sobre/terceiros` (`THIRD_PARTY_NOTICES.md`) e `/sobre/marca`
(`LICENSES/LicenseRef-QiON-Marca.txt`). É o aviso legal da interface (AGPLv3, §5(d)) e o caminho para o
código de quem usa pela rede (§13). O endereço vem de `QUION_CODIGO_FONTE_URL`; vazio ou inválido usa o
repositório oficial (`app/routers/sobre.py`). Quem roda uma versão modificada aponta para o código dessa
versão. A troca de marca não remove a página.

## Regras

| Regra | O que verifica |
|---|---|
| LC1 | Existem `LICENSE`, `NOTICE`, `REUSE.toml`, `THIRD_PARTY_NOTICES.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` e `SECURITY.md`; `LICENSE` é a AGPL; cada licença citada em `REUSE.toml` tem texto em `LICENSES/` |
| LC2 | Todo arquivo rastreado casa com alguma anotação de `REUSE.toml` (isentos: `LICENSES/` e arquivos `LICENSE*`/`LICENCE*`/`COPYING*`); em `app/static/vendor/`, só vale anotação cujo caminho começa ali, nunca a geral `**` (item 18.15) |
| LC3 | Nenhum template, `sw.js` ou CSS carrega recurso de servidor externo; links `<a href>` não contam |
| LC4 | Nenhum template, página de `app/static/` ou `sw.js` escreve o nome `QiON` fixo (usar `{{ nome_sistema() }}`) nem aponta para arquivo do kit `img/marca/qion-*`; `QiON.` seguido de nome (namespace JavaScript) e comentários `{# #}` não contam |
| LC5 | Nenhum texto de `app/**/*.py` contém o nome `QiON` fixo (usar `app/marca.py`); docstrings, comentários e o padrão em `app/marca.py` não contam |

Conferência completa da especificação REUSE: `reuse lint`.
