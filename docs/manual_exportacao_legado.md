# Manual de exportação — dados de sistema legado para o QiON

Para quem exporta os dados do sistema antigo da clínica e monta o pacote de implantação. Diz o
formato de cada arquivo, como exportar do PostgreSQL, como conferir o pacote antes de enviar e
como ler a lista de erros que volta. O funcionamento da importação do lado do QiON está em
`docs/manual_implantacao.md`; as regras técnicas, em `docs/especificacao_rotinas_importacao.md`.

As regras próprias do sistema de origem de cada clínica (códigos de situação, itens que não
entram, campos que a clínica decidiu não importar) são combinadas com a operação QiON e enviadas
junto com este manual. Elas completam este manual; não mudam o formato dos arquivos.

**Assessoria da equipe QiON.** A equipe QiON pode ajudar quem exporta a escrever os códigos SQL de
exportação do sistema antigo e fazer os testes de importação do pacote, como assessoria à clínica na
criação e no envio dos arquivos. Nesses testes, a cópia do pacote fica só na máquina da operação
QiON, nunca vai por e-mail e é apagada depois que a clínica passa a usar o QiON. A importação final
e oficial é sempre feita pela tela do QiON, com o usuário administrador logado. A lista de erros
continua chegando a quem exporta sem dado de paciente (seção 8).

---

## 1. O pacote

Um arquivo `.zip` com 10 arquivos CSV e a pasta `anexos/`, **todos na raiz do `.zip`**:

```
pacote.zip
├── 01_pessoas.csv
├── 02_pacientes.csv
├── 03_servicos.csv
├── 04_agendamentos.csv
├── 05_agendamento_servicos.csv
├── 06_agendamento_anexos.csv
├── 07_prontuarios.csv
├── 08_documentos.csv
├── 09_operadoras.csv
├── 10_paciente_anexos.csv
└── anexos/
    ├── 12345/exame.pdf
    └── ...
```

- Os 10 arquivos são obrigatórios. Um arquivo sem dados leva só a linha de cabeçalho.
- Compacte **o conteúdo** da pasta de exportação (selecione os arquivos e a pasta `anexos/`), não
  a pasta inteira. Com a pasta em volta, o QiON não encontra os arquivos.
- O `00_profissionais.csv` **não** vai no pacote enviado pela tela do QiON: o administrador liga
  cada profissional do legado a um usuário do QiON na tela de DE-PARA, e o QiON grava esse
  arquivo. Se ele vier no pacote, é substituído.
- O `.zip` não tem limite fixo de tamanho (o envio é feito em partes), mas informe o tamanho à
  operação QiON antes do envio: o servidor precisa de espaço livre de pelo menos 2 vezes o `.zip`.

---

## 2. Formato de todos os arquivos

- **Codificação UTF-8** (com ou sem BOM). Arquivo em outra codificação é recusado inteiro.
- **Separador `;`** (ponto e vírgula).
- **Aspas duplas** em todo campo que tenha `;`, aspas ou quebra de linha. Uma aspa dentro do campo
  é escrita dobrada (`""`). Atenção às entidades de HTML, como `&nbsp;` e `&aacute;`: elas têm `;`
  e o campo precisa estar entre aspas. O mais seguro é pôr aspas em todos os campos de texto.
- **Primeira linha = cabeçalho**, com os nomes de coluna exatamente como na seção 4, na mesma
  ordem. Cabeçalho diferente faz o arquivo inteiro ser recusado.
- **Datas** no formato `AAAA-MM-DD` (ex.: `2026-03-15`). **Data e hora** no formato
  `AAAA-MM-DD HH:MM:SS`, em 24 horas, sem fração de segundo e sem fuso (ex.:
  `2026-03-15 14:30:00`), no horário local da clínica. **Hora** no formato `HH:MM` ou `HH:MM:SS`.
  A data precisa existir: `2026-02-30` é recusada.
- **Números decimais com ponto** e sem separador de milhar (ex.: `1250.50`).
- **Campo vazio** é nada entre os dois `;`. Não escreva `NULL`, `null` nem `-`.
- **Identificadores** (todas as colunas que terminam em `_legado`) são texto e precisam ser
  idênticos em todos os arquivos: mesmo valor, sem espaços, sem zeros à esquerda em um arquivo e
  não em outro.
- **Limite de 16 MB por campo.** Um campo maior faz o arquivo ser recusado.
- **Nunca abra nem salve os CSV no Excel.** Ele troca identificadores longos por números
  arredondados (sem volta) e telefones por notação científica (`5,5119E+12`).
- Linhas totalmente vazias são ignoradas.

---

## 3. A mesma seleção em todos os arquivos

Defina uma vez quais pessoas, pacientes e agendamentos entram, e gere todos os arquivos a partir
dessa mesma seleção. Toda chave citada num arquivo precisa existir no arquivo de origem dela:

| Arquivo | Coluna | Precisa existir em |
|---|---|---|
| `02_pacientes.csv` | `pessoa_id_legado` | `01_pessoas.csv` (`id_legado`) |
| `04_agendamentos.csv` | `paciente_id_legado` | `02_pacientes.csv` (`id_legado`) |
| `04_agendamentos.csv` | `operadora_id_legado` (quando preenchida) | `09_operadoras.csv` (`id_legado`) |
| `05_agendamento_servicos.csv` | `agendamento_id_legado` | `04_agendamentos.csv` (`id_legado`) |
| `05_agendamento_servicos.csv` | `servico_codigo` | `03_servicos.csv` (`codigo`) |
| `06_agendamento_anexos.csv` | `agendamento_id_legado` | `04_agendamentos.csv` (`id_legado`) |
| `07_prontuarios.csv` | `agendamento_id_legado` e `paciente_id_legado` | `04_agendamentos.csv` e `02_pacientes.csv` |
| `08_documentos.csv` | `pessoa_id_legado` | `01_pessoas.csv` (`id_legado`) |
| `10_paciente_anexos.csv` | `paciente_id_legado` | `02_pacientes.csv` (`id_legado`) |

Outras regras de seleção:

- **Uma pessoa, um paciente:** a mesma `pessoa_id_legado` não pode aparecer duas vezes no
  `02_pacientes.csv`.
- **Prontuário sempre ligado a um agendamento do pacote**, e o paciente do prontuário é o mesmo do
  agendamento. Prontuário sem agendamento não entra.
- **Profissional:** use a mesma chave para o mesmo profissional em `04`, `08` e `10`
  (`usuario_id_legado`). Cada chave diferente vira uma linha na tela de DE-PARA e precisa de um
  usuário ativo no QiON, criado antes do envio.

---

## 4. Arquivo por arquivo

Coluna marcada com **(obrigatória)** não pode ficar vazia; as demais podem.

### 4.1 `01_pessoas.csv`

`id_legado;cpf;nome_completo;data_nascimento;sexo;email;telefone;cep;logradouro;numero;complemento;bairro;cidade;estado`

- `id_legado` **(obrigatória)**: única no arquivo.
- `cpf`: com ou sem pontuação. O mesmo CPF duas vezes no arquivo é erro. CPF com dígito
  verificador errado entra assim mesmo, com aviso, para a clínica corrigir depois. CPF que já
  existe no QiON liga a linha à pessoa já cadastrada, sem mudar o cadastro dela.
- `nome_completo` **(obrigatória)**: o QiON grava em maiúsculas.
- `data_nascimento`: `AAAA-MM-DD`.
- `sexo`: `M`, `F`, `X` ou vazio.
- `email`: só e-mail real. E-mail inventado para preencher campo obrigatório do legado fica vazio.
- `telefone`: um número só, com DDD (ex.: `16999998888` ou `(16) 99999-8888`). Telefone que não
  é válido entra como veio, com aviso, e essa pessoa não recebe mensagens de WhatsApp. Um telefone
  repetido em mais de 5 registros do `01` (em geral o da clínica ou da recepção) não é importado em
  nenhum deles: essas pessoas entram sem telefone, com aviso, para que as mensagens de vários
  pacientes não vão para um número só. Corrija na origem quando der.
- `cep`, `logradouro`, `numero`, `complemento`, `bairro`, `cidade`: texto como no legado.
- `estado`: sigla da UF com 2 letras (ex.: `SP`) ou vazio.

### 4.2 `02_pacientes.csv`

`id_legado;pessoa_id_legado;codigo_legado;observacoes`

- `id_legado` **(obrigatória)**.
- `pessoa_id_legado` **(obrigatória)**: existe no `01`; não se repete.
- `codigo_legado`: número ou código do paciente na clínica (fica como código do paciente no QiON).
- `observacoes`: texto simples, sem HTML.

### 4.3 `03_servicos.csv`

`codigo;descricao`

- `codigo` **(obrigatória)**: até 20 caracteres.
- `descricao` **(obrigatória)**: até 255 caracteres.
- O mesmo código duas vezes com descrições diferentes é erro; com a mesma descrição, a repetição
  é ignorada com aviso.

### 4.4 `04_agendamentos.csv`

`id_legado;usuario_id_legado;paciente_id_legado;data_hora_inicio;data_hora_fim;observacoes;status;operadora_id_legado`

- `id_legado` **(obrigatória)**: única no arquivo.
- `usuario_id_legado` **(obrigatória)**: chave do profissional (seção 3).
- `paciente_id_legado` **(obrigatória)**: existe no `02`.
- `data_hora_inicio` e `data_hora_fim` **(obrigatórias)**: `AAAA-MM-DD HH:MM:SS`; o fim é
  depois do início.
- `observacoes`: texto simples, sem HTML.
- `status` **(obrigatória)**: um destes valores, em minúsculas e sem acento: `agendado`,
  `confirmado`, `em_espera`, `em_atendimento`, `concluido`, `faltou`, `remarcado`, `desmarcado`,
  `cancelado`. A correspondência entre os códigos de situação do legado e estes valores é
  combinada com a clínica.
- `operadora_id_legado`: vazia = atendimento particular; preenchida = existe no `09`.
- Dois agendamentos do mesmo profissional no mesmo horário entram, com aviso.
- **Agenda futura e WhatsApp:** agendamento com `status` `agendado` ou `confirmado` e início
  depois do momento da importação gera só o lembrete de WhatsApp da véspera da consulta, sem a
  mensagem de confirmação; os dois `status` têm o mesmo efeito. O lembrete só é criado quando a
  clínica já tem no QiON um modelo de mensagem de lembrete de consulta aprovado pelo WhatsApp e o
  paciente tem telefone; sem esse modelo, a importação segue e nenhum lembrete é criado. Antes de
  exportar a agenda futura, confirme com a operação QiON qual `status` usar nela (`agendado` ou
  `confirmado`).

### 4.5 `05_agendamento_servicos.csv`

`agendamento_id_legado;servico_codigo;quantidade;valor_unitario`

- `agendamento_id_legado` **(obrigatória)**: existe no `04`.
- `servico_codigo` **(obrigatória)**: existe no `03`.
- `quantidade` **(obrigatória)**: número inteiro de 1 a 999.
- `valor_unitario` **(obrigatória)**: preço de uma unidade, de 0 a 999999999.99, com ponto
  (ex.: `150.00`). Com mais de duas casas decimais, o QiON arredonda para centavos.
- Cada linha vira um item do atendimento. O total do atendimento é a soma de
  `quantidade × valor_unitario` das linhas dele; repetir uma linha soma o item de novo.

### 4.6 `06_agendamento_anexos.csv`

`agendamento_id_legado;arquivo_origem;nome_original`

- `agendamento_id_legado` **(obrigatória)**: existe no `04`.
- `arquivo_origem` **(obrigatória)**: caminho do arquivo **dentro de `anexos/`**, com `/` para
  separar pastas (ex.: `12345/exame.pdf`). O nome tem de ser idêntico ao do arquivo no `.zip`,
  inclusive maiúsculas e acentos. Caminho absoluto (`C:/...`, `/...`), com `..` ou com `\` é
  recusado. A mesma dupla `agendamento_id_legado` e `arquivo_origem` em mais de um registro entra
  uma vez só; as repetições viram aviso.
- `nome_original`: nome que aparece no QiON. Vazio = o mesmo de `arquivo_origem`. **A extensão
  deste nome decide o tipo do arquivo.**
- Tipos aceitos: `.pdf`, `.jpg`, `.jpeg`, `.png`, `.webp`, `.gif`, `.bmp`, `.tif`, `.tiff`,
  `.heic`, `.heif`, `.doc`, `.docx`, `.odt`, `.rtf`, `.txt`, `.xls`, `.xlsx`, `.ods`, `.csv`,
  `.dcm`, `.zip`, `.stl` (modelo 3D), `.rar` e `.mp4`. O conteúdo precisa ser mesmo daquele tipo
  (um `.pdf` precisa ser um PDF).
- Tamanho máximo: **20 MB por arquivo**; `.stl`, `.rar` e `.mp4` até **100 MB**.
- Arquivo acima do limite: tire a linha e o arquivo do pacote. A clínica guarda o original fora do
  QiON.
- Extensão fora da lista ou ausente (o sistema de origem não guarda o tipo, ou grava `.jfif`, por
  exemplo): exporte o nome como ele está e avise a operação QiON. Antes do envio, a operação confere
  o conteúdo de cada anexo, grava a extensão certa em `nome_original` e tira do pacote o que não é
  de um tipo da lista; a clínica guarda esses originais fora do QiON. Até lá, o pré-validador
  (seção 7) acusa esses anexos.

### 4.7 `07_prontuarios.csv`

`id_legado;agendamento_id_legado;paciente_id_legado;conteudo;data_atendimento;hora_inicio;hora_fim`

- `id_legado` **(obrigatória)**: única no arquivo.
- `agendamento_id_legado` **(obrigatória)**: existe no `04`.
- `paciente_id_legado` **(obrigatória)**: o mesmo paciente do agendamento.
- `conteudo` **(obrigatória)**: texto ou HTML do prontuário. Quebras de linha são aceitas, com o
  campo entre aspas. Imagens com endereço externo ou embutidas não são importadas. Conteúdo que veio
  do legado com uma aspa simples antes e depois do HTML (`'<p>…</p>'`) entra sem essas duas aspas,
  com aviso.
- `data_atendimento` **(obrigatória)**: `AAAA-MM-DD`.
- `hora_inicio`, `hora_fim`: `HH:MM` ou `HH:MM:SS`.

### 4.8 `08_documentos.csv`

`id_legado;usuario_id_legado;pessoa_id_legado;titulo;tipos_compativeis;conteudo;data_hora_emissao`

- `id_legado` **(obrigatória)**: única no arquivo.
- `usuario_id_legado` **(obrigatória)**: chave do profissional (seção 3).
- `pessoa_id_legado` **(obrigatória)**: existe no `01`.
- `titulo` **(obrigatória)**: texto simples, sem HTML.
- `tipos_compativeis` **(obrigatória)**: texto curto que classifica o documento (ex.: `atestado`,
  `declaracao`, `laudo`). É texto livre, não é lista em JSON.
- `conteudo` **(obrigatória)**: **só o corpo do documento**, sem cabeçalho, rodapé nem assinatura
  do sistema antigo. Imagens com endereço externo ou embutidas não são importadas. Uma aspa simples
  antes e depois do HTML é tirada, com aviso, como no `07`.
- `data_hora_emissao` **(obrigatória)**: `AAAA-MM-DD HH:MM:SS`.
- O documento importado é histórico: aparece no QiON como "Importado", só para leitura (não é
  editado, finalizado nem impresso). O original assinado continua guardado pela clínica fora do
  QiON.

### 4.9 `09_operadoras.csv`

`id_legado;nome`

- `id_legado` **(obrigatória)**: única no arquivo.
- `nome` **(obrigatória)**: nome da operadora ou convênio. Um nome igual ao de uma operadora já
  cadastrada no QiON (sem diferença de maiúsculas e acentos) usa a que já existe.

### 4.10 `10_paciente_anexos.csv`

`paciente_id_legado;usuario_id_legado;data_aquisicao;arquivo_origem;nome_original`

- `paciente_id_legado` **(obrigatória)**: existe no `02`.
- `usuario_id_legado`: vazio ou a chave do profissional (seção 3).
- `data_aquisicao` **(obrigatória)**: `AAAA-MM-DD`.
- `arquivo_origem` e `nome_original`: as mesmas regras do `06` (seção 4.6); aqui a repetição é a
  mesma dupla `paciente_id_legado` e `arquivo_origem`.

---

## 5. Os arquivos da pasta `anexos/` e o `.zip`

- **Nomes sem acento.** Na pasta `anexos/`, use nomes só com letras sem acento, números, `-`, `_`
  e `.` (ex.: o número do anexo no legado mais a extensão: `12345/98765.pdf`). O nome que a clínica
  vê no QiON vem de `nome_original`, que pode ter acento.
- **Compactador.** Alguns compactadores gravam nomes com acento num formato antigo do Windows; o
  servidor lê outro nome e o anexo aparece como "não encontrado". O 7-Zip grava no formato certo.
  O pré-validador (seção 7) avisa quando o `.zip` tem esse problema.
- **7-Zip.** É gratuito: baixe em `https://www.7-zip.org` ou, no Windows, instale com
  `winget install --id 7zip.7zip`. O instalador não põe o `7z` no PATH; na linha de comando, use
  `"C:\Program Files\7-Zip\7z.exe"` ou acrescente a pasta ao PATH. Depois de compactar, teste o
  `.zip` (`7z t pacote.zip`, ou "Testar" no 7-Zip) antes de rodar o pré-validador.
- Compacte o conteúdo, não a pasta (seção 1).

---

## 6. Exportar do PostgreSQL

### 6.1 Pelo `psql` (recomendado)

O comando `\copy` com `FORMAT csv` já põe aspas onde precisa (campo com `;`, aspas ou quebra de
linha), dobra as aspas internas e escreve campo vazio para valor nulo. Exemplo para um arquivo (a
consulta é ilustrativa; os nomes de tabela e coluna dependem do sistema de origem):

```
\copy (SELECT p.codigo::text AS id_legado, p.cpf AS cpf, p.nome AS nome_completo, to_char(p.nascimento, 'YYYY-MM-DD') AS data_nascimento, ... FROM ... WHERE ...) TO 'C:/exportacao/pacote/01_pessoas.csv' WITH (FORMAT csv, HEADER true, DELIMITER ';', ENCODING 'UTF8')
```

- Dê a cada coluna o nome exato do cabeçalho com `AS`, na ordem da seção 4. O `HEADER true` usa
  esses nomes na primeira linha.
- Datas: `to_char(coluna, 'YYYY-MM-DD')`. Data e hora: `to_char(coluna, 'YYYY-MM-DD HH24:MI:SS')`.
  Hora: `to_char(coluna, 'HH24:MI')`.
- Valores: `coluna::numeric(12,2)` (sai com ponto). Identificadores: `coluna::text`.
- O `\copy` precisa caber numa linha só. No Windows, use `/` no caminho do arquivo.

### 6.2 Pelo pgAdmin

Na ferramenta de consulta, a exportação do resultado para CSV segue as preferências de saída CSV
(separador, aspas e quando usar aspas). Ajuste para separador `;`, aspas `"` e aspas em todos os
campos, e confira que a primeira linha traz os nomes das colunas. Os nomes dessas opções mudam
entre versões do pgAdmin: por isso, rode sempre o pré-validador no resultado.

---

## 7. Conferir o pacote antes de enviar

O QiON fornece o pré-validador `pre_validar_pacote_implantacao.py` (no repositório, em
`scripts/`). Ele roda com Python 3.10 ou mais novo, sem instalar nada, e não envia nada pela rede:

```
python pre_validar_pacote_implantacao.py pacote.zip
```

Ele confere o que o servidor só veria depois do envio completo: os 10 arquivos na raiz, UTF-8,
cabeçalho, número de colunas, as referências da seção 3 e os anexos (caminho, nome idêntico, tipo
e tamanho), além dos nomes com acento gravados no formato antigo. Confere também duas regras que
derrubam muitos registros de uma vez: paciente repetido no `02` (a mesma `pessoa_id_legado` em mais
de um registro; o QiON recusa o segundo, e os agendamentos, prontuários e anexos dele caem junto) e
agendamento do `04` cujo `data_hora_fim` não é posterior ao `data_hora_inicio`. E erros que o QiON
também recusa: `id_legado` vazio no `01`, `02`, `04`, `07`, `08` ou `09`; `id_legado` repetido no
`01`, `04`, `07`, `08` ou `09`; data do `04` e do `08` fora do formato `AAAA-MM-DD HH:MM:SS`, e do
`01`, `07` e `10` fora do formato `AAAA-MM-DD`, ou inexistente (como 30 de fevereiro); e data vazia
no `07`, no `08` ou no `10` (no `01` ela pode ficar vazia). Avisa ainda o
telefone do `01` repetido em mais de 5 registros e o `conteudo` do `07` ou do `08` com uma aspa simples
antes e depois do HTML (as duas regras da seção 4). Imprime o tamanho
e o sha256 do `.zip` (informe os dois à operação QiON), a quantidade de registros de cada arquivo,
quantas chaves de profissional existem e uma linha por problema:

```
severidade;arquivo;registro;linha_fisica;campo;chave;tipo
```

- **Erro** impede a importação; corrija na exportação e gere o pacote de novo. Não edite os CSV à
  mão depois de gerados.
- **Aviso** não impede; leia e decida com a clínica.
- Sai com código 1 quando há erro e 0 quando não há.
- Dos dados, ele mostra só a chave do registro (coluna `chave`: a primeira coluna do arquivo, o
  `id_legado` ou a chave que liga ao outro arquivo), para achar o caso no legado mesmo depois de uma
  nova exportação; nunca nomes, CPF, contatos, conteúdo ou nomes de arquivo.
- Ele avisa quantos arquivos de `anexos/` nenhum CSV cita e quantos bytes ocupam; o QiON não os
  importa e eles só aumentam o envio. Gere o pacote só com os anexos citados ou grave uma cópia sem
  eles com `--sem-anexos-nao-citados <novo.zip>` (o original não muda; rode o pré-validador de novo
  na cópia e informe o sha256 dela).
- Ele **não** substitui a validação do QiON. CPF, sexo, UF, status, números, horas e os outros
  campos obrigatórios são conferidos na validação feita depois do envio (seção 8). As datas do `04`
  só são conferidas quando `usuario_id_legado` e `paciente_id_legado` estão preenchidos, como no
  QiON; o fim só é comparado com o início quando as duas datas são válidas.
- Um `id_legado` repetido é sempre acusado aqui. O QiON só o acusa quando o primeiro registro com
  aquela chave foi aceito; corrija de qualquer forma, porque a chave repetida também confunde os
  arquivos que apontam para ela.

**Registro e linha física.** O QiON numera os registros contando o cabeçalho como 1. Um registro
com quebra de linha dentro das aspas (comum em `conteudo` de prontuários e documentos) ocupa
várias linhas no editor de texto; por isso o número informado pelo QiON pode ser menor que a linha
mostrada pelo editor. O pré-validador mostra os dois: `registro` (o mesmo número do QiON) e
`linha_fisica` (a linha onde o registro começa no editor).

---

## 8. Depois do envio: a lista de ocorrências

Depois do envio, o QiON faz uma validação completa sem gravar nada e mostra as ocorrências
agrupadas. A lista que chega a quem exporta é um CSV com as colunas
`entidade;linha;severidade;campo;tipo`, sem valores dos dados dos pacientes:

- `entidade` diz o arquivo (`pessoas` = `01`, `pacientes` = `02`, `servicos` = `03`,
  `agendamentos` = `04`, `agendamento_servicos` = `05`, `agendamento_anexos` = `06`,
  `prontuarios` = `07`, `documentos` = `08`, `operadoras` = `09`, `paciente_anexos` = `10`).
- `linha` é o número do registro (seção 7).
- Ocorrência `erro` bloqueia a importação até o pacote ser corrigido e enviado de novo; `aviso` e
  `info` não bloqueiam.

Nenhum dado de paciente circula por e-mail ou mensagem: só arquivo, linha e tipo do problema.
