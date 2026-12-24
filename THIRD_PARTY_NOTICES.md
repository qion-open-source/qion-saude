# Componentes de terceiros

O QiON usa bibliotecas de terceiros, cada uma sob a própria licença. Este arquivo lista o que vem junto
com o código e o que é instalado pelo `pip`. A licença de cada arquivo do repositório está em `REUSE.toml`
(política em `docs/licenciamento.md`).

## Distribuídos junto com o código (`app/static/vendor/`)

Estes arquivos são servidos pela própria aplicação, sem CDN, e mantêm o texto da licença ao lado.

| Componente | Versão | Caminho | SPDX | Copyright | Texto da licença |
|---|---|---|---|---|---|
| HTMX | 1.9.12 | `app/static/vendor/htmx/` | 0BSD | htmx contributors (o `LICENSE` do pacote não traz linha de copyright) | `app/static/vendor/htmx/LICENSE`, `LICENSES/0BSD.txt` |
| Font Awesome Free — CSS | 6.7.2 | `app/static/vendor/fontawesome/css/` | MIT | 2024 Fonticons, Inc. | `app/static/vendor/fontawesome/LICENSE.txt`, `LICENSES/MIT.txt` |
| Font Awesome Free — fontes | 6.7.2 | `app/static/vendor/fontawesome/webfonts/` | OFL-1.1 | 2024 Fonticons, Inc. | `app/static/vendor/fontawesome/LICENSE.txt`, `LICENSES/OFL-1.1.txt` |
| FullCalendar Standard Bundle | 6.1.11 | `app/static/vendor/fullcalendar/` | MIT | 2021 Adam Shaw; 2015-present Jason Miller (Preact, embutido; abaixo) | `LICENSES/MIT.txt` |
| Quill Resize Module (`@botom/quill-resize-module`) | 2.2.2 | `app/static/vendor/quill-resize-module/` | MIT | 2017 rollup-starter-lib contributors (linha do `LICENSE` do pacote; autor do pacote: Edwar Diaz) | `app/static/vendor/quill-resize-module/LICENSE`, `LICENSES/MIT.txt` |
| Quill | 2.0.3 | `app/static/vendor/quill/` | BSD-3-Clause; o `quill.min.js` é BSD-3-Clause AND MIT AND Apache-2.0 (bibliotecas embutidas, abaixo) | 2017-2024 Slab; 2014 Jason Chen; 2013 salesforce.com | `LICENSES/BSD-3-Clause.txt`, `LICENSES/MIT.txt`, `LICENSES/Apache-2.0.txt` |
| Quill Table Better (`quill-table-better`) | 1.2.3 | `app/static/vendor/quill-table-better/` | MIT; o `quill-table-better.js` é MIT AND BSD-3-Clause AND Apache-2.0 AND MPL-2.0 (bibliotecas embutidas, abaixo) | 2024 attoae | `app/static/vendor/quill-table-better/LICENSE`, `LICENSES/MIT.txt`, `LICENSES/BSD-3-Clause.txt`, `LICENSES/Apache-2.0.txt`, `LICENSES/MPL-2.0.txt` |

O pacote do Font Awesome Free declara `(CC-BY-4.0 AND OFL-1.1 AND MIT)`: código sob MIT, fontes sob OFL-1.1 e
ícones sob CC BY 4.0. O QiON distribui o CSS e as fontes; os ícones em SVG do pacote não são distribuídos.
A atribuição dos ícones é a do cabeçalho de `app/static/vendor/fontawesome/css/all.min.css` e a do
`LICENSE.txt` ao lado dele.

O `index.global.min.js` do FullCalendar Standard Bundle 6.1.11 traz embutido o Preact 10.12.1 (`~10.12.1` no
`package.json` do `@fullcalendar/core` 6.1.11), MIT, copyright 2015-present Jason Miller. O texto da licença está
em `LICENSES/MIT.txt`.

O `quill.min.js` do Quill 2.0.3 traz embutidas as bibliotecas de que o Quill depende (versões declaradas no
`package.json` de cada pacote, conferidas no npm), cada uma com a própria licença:

| Biblioteca embutida | Versão declarada | SPDX | Copyright |
|---|---|---|---|
| parchment | ^3.0.0 | BSD-3-Clause | 2015-2021 Jason Chen; 2022-2024 Slab, Inc. |
| quill-delta | ^5.1.0 | BSD-3-Clause (texto do `LICENSE` do pacote; o `package.json` dele declara MIT) | 2022 Slab, Inc. |
| eventemitter3 | ^5.0.1 | MIT | 2014 Arnout Kazemier |
| lodash-es | ^4.17.21 | MIT | OpenJS Foundation and other contributors |
| lodash.clonedeep | ^4.5.0 | MIT | jQuery Foundation and other contributors |
| lodash.isequal | ^4.5.0 | MIT | JS Foundation and other contributors |
| fast-diff | ^1.3.0 | Apache-2.0 | 2006 Google Inc. (Diff Match and Patch, de Neil Fraser, reduzido pelo fast-diff) |

As três bibliotecas lodash são baseadas no Underscore.js, copyright Jeremy Ashkenas, DocumentCloud and
Investigative Reporters & Editors. O fast-diff não traz arquivo `NOTICE`. Os textos das licenças estão em
`LICENSES/BSD-3-Clause.txt`, `LICENSES/MIT.txt` e `LICENSES/Apache-2.0.txt`.

O `quill-table-better.js` 1.2.3 traz embutidas as bibliotecas abaixo (versões declaradas no `package.json` de
quem as pede, conferidas no npm). O Quill não vai junto: o módulo usa o `quill.min.js` já carregado na tela.

| Biblioteca embutida | Versão declarada | SPDX | Copyright |
|---|---|---|---|
| quill-delta | ^5.1.0 (pelo Quill) | BSD-3-Clause (texto do `LICENSE` do pacote; o `package.json` dele declara MIT) | 2022 Slab, Inc. |
| lodash.merge | ^4.6.2 | MIT | OpenJS Foundation and other contributors |
| lodash.clonedeep | ^4.5.0 (pelo quill-delta) | MIT | jQuery Foundation and other contributors |
| lodash.isequal | ^4.5.0 (pelo quill-delta) | MIT | JS Foundation and other contributors |
| fast-diff | ^1.3.0 (pelo quill-delta) | Apache-2.0 | 2006 Google Inc. (Diff Match and Patch, de Neil Fraser, reduzido pelo fast-diff) |
| iro.js (`@jaames/iro`) | ^5.5.2 | MPL-2.0 | 2016-2021 James Daniel |
| iro-core (`@irojs/iro-core`) | ^1.2.1 (pelo iro.js) | MPL-2.0 | James Daniel (o pacote não traz linha de copyright) |
| Preact (embutido no iro.js) | ^10.0.0 (pelo iro.js) | MIT | 2015-present Jason Miller |

As três bibliotecas lodash são baseadas no Underscore.js (copyright acima). O iro.js e o iro-core formam o seletor
de cor das janelas de propriedades da tabela e da célula, que o QiON não liga; vão no arquivo sem alteração, e o
código-fonte deles está nos pacotes `@jaames/iro` e `@irojs/iro-core` do npm (MPL-2.0, §3.2). Os textos das
licenças estão em `LICENSES/MIT.txt`, `LICENSES/BSD-3-Clause.txt`, `LICENSES/Apache-2.0.txt` e
`LICENSES/MPL-2.0.txt`.

## Instalados pelo `pip` (não vêm no repositório)

Pacotes de `requirements.txt`, e `psutil` e os `pytest*` de `requirements-dev.txt`, nas versões instaladas no
ambiente de desenvolvimento. Dependências indiretas têm licença própria e não estão listadas aqui.

| Pacote | Versão | Licença |
|---|---|---|
| fastapi | 0.141.1 | MIT |
| uvicorn | 0.52.1 | BSD-3-Clause |
| jinja2 | 3.1.6 | BSD-3-Clause |
| python-multipart | 0.0.32 | Apache-2.0 |
| python-dotenv | 1.2.2 | BSD-3-Clause |
| httpx | 0.28.1 | BSD-3-Clause |
| pydantic | 2.13.4 | MIT |
| phonenumbers | 9.0.36 | Apache-2.0 |
| cryptography | 50.0.0 | Apache-2.0 OR BSD-3-Clause |
| Pillow | 13.0.0 | MIT-CMU |
| pillow-heif | 1.5.0 | BSD-3-Clause (as rodas trazem bibliotecas de terceiros, com licenças próprias, no pacote instalado) |
| bcrypt | 5.0.0 | Apache-2.0 |
| itsdangerous | 2.2.0 | BSD-3-Clause |
| nh3 | 0.3.6 | MIT |
| titlecase | 2.4.1 | MIT |
| weasyprint | 70.0 | BSD-3-Clause |
| pyphen | 0.17.2 | GPL-2.0-or-later OR LGPL-2.1-or-later OR MPL-1.1 |
| qrcode | 8.2 | BSD-3-Clause |
| pyhanko | 0.36.2 | MIT |
| pyhanko-certvalidator | 0.31.4 | MIT |
| psutil | 7.2.2 | BSD-3-Clause |
| pytest | 9.1.1 | MIT |
| pytest-asyncio | 1.4.0 | Apache-2.0 |
| pytest-timeout | 2.4.0 | MIT |

O `pyphen` é oferecido sob três licenças alternativas (GPL-2.0-or-later, LGPL-2.1-or-later ou MPL-1.1), à
escolha de quem o usa.
