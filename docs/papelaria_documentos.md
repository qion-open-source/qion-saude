# Papelaria de Documentos — Padrão Canônico QiON

Referência para geração de PDFs no QiON (WeasyPrint). Implementada em `app/services/documentos_pdf.py`,
`app/services/documentos.py`, `app/templates/documentos/pdf.html` e `app/static/css/pdf.css`.

`documentos_pdf.py` expõe duas funções que renderizam o mesmo template com variáveis diferentes e
produzem dois artefatos independentes em `documentos_arquivos`:

| Função | Tipo em `documentos_arquivos` | QR/validação digital | Persiste em disco/banco |
|---|---|---|---|
| `gerar_pdf()` | `impressao` | Nunca (ver Decisão B) | Sim — idempotente, servida por "Imprimir" |
| `gerar_pdf_para_assinatura_icp()` | — (consumida por `documentos_icp.assinar_icp`, que grava como `assinado_icp`) | Sempre presente | Não — retorna só os `bytes` do PDF a assinar |

Os dois arquivos (`impressao` e `assinado_icp`) nunca se sobrescrevem: `assinar_icp` nunca chama
`gerar_pdf()`, e `gerar_pdf_para_assinatura_icp()` nunca toca `documentos_arquivos`.

---

## Layout canônico (ordem no corpo, de cima para baixo)

```
┌──────────────────────────────────────────────────────────────┐
│  [logo]  Doutor(a) Nome / Razão Social  (Doutor(a) só em pf) │  ← cabecalho_logomarca + cabecalho_nome
│          nome_usuario  (somente quando fonte_efetiva = pj)   │
│          CNPJ / CPF                                          │  ← cabecalho_cnpj_cpf
│          Código: NNNN  (somente quando fonte_efetiva = pj)  │  ← codigo_pessoa_juridica
│          email | telefone                                    │  ← cabecalho_email | cabecalho_telefone
│  ─────────────────────────────── 0,5 pt cinza-escuro ──────  │
├──────────────────────────────────────────────────────────────┤
│                    TÍTULO DO DOCUMENTO                       │  ← titulo_documento (caixa-alta, centrado)
│  ─────────────────────────────── 0,5 pt cinza-escuro ──────  │
├──────────────────────────────────────────────────────────────┤
│  Nome da Pessoa - CPF: 000.000.000-00  (CPF se existir)      │  ← nome_pessoa + cpf_pessoa
│  Logradouro, nº - Compl.                                     │  ← endereco_pessoa (linha 1, se existir)
│  Bairro, Cidade - UF, CEP: 00000-000                         │  ← endereco_pessoa (linha 2)
│  Sexo: M/F/Outro, Nascimento: DD/MM/AAAA - Idade: NN         │  ← sexo/data_nascimento/idade_pessoa
│  Contato: telefone - email                                    │  ← telefone_pessoa / email_pessoa
│  Responsável:                                                │  ← rótulo (só se houver responsável)
│  Nome do Responsável - CPF: 000.000.000-00                   │  ← nome/cpf_responsavel_paciente
├──────────────────────────────────────────────────────────────┤
│                                                              │
│  Conteúdo do documento                                       │  ← conteudo_documento (justificado + hífen)
│  ...                                                         │
│                                                              │
├──────────────────────────────────────────────────────────────┤
│             [assinatura_imagem]                              │
│             ─────────────── linha 1pt ───────────────────   │
│             nome_usuario                                     │
│             ocupacao_profissional                            │
│             especialidade_profissional                       │
│             identidade_profissional                          │
│             cidade, dia de mês de ano                        │
│                                                              │
│             Código de integridade (SHA-256)                  │
│             <hash_assinatura>                                │
│                                                              │
│ ┄┄┄┄┄┄┄┄┄┄┄ só no PDF assinado ICP (assinado_icp) ┄┄┄┄┄┄┄┄┄  │
│             Validação oficial (validar.iti.gov.br)           │  ← url_baixar_direto
│     [QR Code ≈ 2 × 2 cm]      [QR Code ITI ≈ 2 × 2 cm]       │  ← qrcode_data_uri | qrcode_iti_data_uri
│     "Aponte a câmera…"        "Ler QR Code" + código         │  ← lado a lado (.ass-qr-linha)
├──────────────────────────────────────────────────────────────┤
│  ─────────────────────────────── 0,5 pt cinza-escuro ──────  │
│  Logradouro, nº - Compl.                                     │  ← cabecalho_endereco (linha 1)
│  Bairro | Cidade - UF | CEP: 00000-000   · Doc. nº AAAA/NNNN│  ← cabecalho_endereco (linha 2) + número
│                                                      Pág X/Y │  ← rod-pagina (counter CSS)
└──────────────────────────────────────────────────────────────┘
```

O cabeçalho e o rodapé são elementos `running()` do WeasyPrint — aparecem em **todas as páginas**.
O bloco de assinatura/QR fica ao final do conteúdo (sem forçar última página).

O bloco "Código de integridade (SHA-256)" e a nota de rodapé de validade aparecem em **ambos** os
PDFs (impressão e assinado ICP) — servem de orientação de uso mesmo sem assinatura digital (ver
Etapa 1 do fluxo de documentos). Já os dois QR Codes de verificação/validação (`qrcode_data_uri` e
`qrcode_iti_data_uri`), a URL "Colar URL" (`url_baixar_direto`) e o `codigo_verificacao_qr` **só**
existem no PDF produzido por `gerar_pdf_para_assinatura_icp()` (tipo `assinado_icp`) — `gerar_pdf()`
(tipo `impressao`) sempre os omite, independentemente de o documento já ter `hash_assinatura`
gravado (a finalização grava esse hash antes de qualquer assinatura ICP real — ver
`app/services/documentos.py:finalizar`).

---

## Tabela de variáveis

### Cabeçalho e identidade do profissional

| Variável | Tipo | Origem | Notas |
|---|---|---|---|
| `cabecalho_nome` | str | `pessoas_juridicas.nome_fantasia` (PJ) ou `pessoas.nome_completo` (PF) | |
| `cabecalho_cnpj_cpf` | str | `fmt_cnpj()` ou `fmt_cpf()` | Sempre presente |
| `cabecalho_email` | str | PJ ou PF | Pode ser vazio |
| `cabecalho_telefone` | str | `fmt_tel()` | Pode ser vazio |
| `cabecalho_logomarca` | str (HTML) | `<img src="...">` gerado por `_fmt_logomarca()` | Inserir com `\| safe` |
| `cabecalho_endereco` | str | `_fmt_endereco_pdf()` — 2 linhas separadas por `\n` | Renderizar com `\| e \| replace('\n','<br>'\|safe) \| safe` |
| `nome_cidade` | str | PJ ou PF | Para datação da assinatura |
| `fonte_efetiva` | str | `'pj'` ou `'pf'` | Controla exibição de `nome_usuario` no cabeçalho |
| `nome_usuario` | str | `nome_proprio(pessoas.nome_completo)` | Sempre o nome da PF (profissional) |
| `ocupacao_profissional` | str | `profissional.ocupacao` | |
| `especialidade_profissional` | str | `profissional.especialidade` | |
| `identidade_profissional` | str | `profissional.identidade` | Ex.: CRM/SP 12345 |
| `assinatura_imagem` | str (HTML) | `<img src="...">` gerado por `_fmt_assinatura_imagem()` | Inserir com `\| safe` |
| `codigo_pessoa_juridica` | str | `pessoas_juridicas.codigo` | Vazio quando `fonte_efetiva == 'pf'`. Exibido no cabeçalho logo abaixo do CNPJ |

Prefixo `"Doutor(a) "` é aplicado em `pdf.html` (não no valor da variável) antes de `cabecalho_nome`
quando `fonte_efetiva == 'pf'` — mesma convenção já usada para `nome_usuario` em modo PJ.
O valor de `cabecalho_nome` usado por `interpolar_modelo` permanece sem o prefixo.

### Pessoa vinculada ao documento

| Variável | Tipo | Origem | Notas |
|---|---|---|---|
| `nome_pessoa` | str | `nome_proprio(pessoas.nome_completo)` via JOIN em `buscar_por_id` | Pode ser vazio |
| `cpf_pessoa` | str | `fmt_cpf(pessoas.cpf)` via JOIN | Vazio se CPF nulo |
| `endereco_pessoa` | str | `_fmt_endereco_pessoa()` — 2 linhas separadas por `\n`, vírgula como separador na linha 2 | `logradouro`/`complemento`/`bairro`/`cidade` passam por `nome_proprio()`; `estado`/`numero`/`cep` inalterados. Renderizar com `\| e \| replace('\n','<br>'\|safe) \| safe` |
| `sexo_pessoa` | str | `pessoas.sexo` (`M`/`F`/`X`) mapeado para `Masculino`/`Feminino`/`Outro` | Vazio se nulo |
| `data_nascimento_pessoa` | str | `fmt_data(pessoas.data_nascimento)` | Vazio se nulo |
| `idade_pessoa_calculada` | str | `calcular_idade(pessoas.data_nascimento)` convertido para `str` | Vazio se nulo |
| `telefone_pessoa` | str | `fmt_tel(pessoas.telefone)` | Vazio se nulo |
| `email_pessoa` | str | `pessoas.email` | Sem formatação; vazio se nulo |
| `nome_responsavel_paciente` | str | `nome_proprio(pessoas.nome_completo)` do responsável principal ativo (`paciente_responsaveis.principal=1 AND ativo=1`) | Vazio se `pessoa_id` não for paciente ou não houver responsável principal ativo |
| `cpf_responsavel_paciente` | str | `fmt_cpf(pessoas.cpf)` do responsável principal ativo | Vazio nas mesmas condições acima |

### Documento

| Variável | Tipo | Origem | Notas |
|---|---|---|---|
| `titulo_documento` | str | `documentos.titulo` | |
| `conteudo_documento` | str (HTML) | `documentos.conteudo` sanitizado via `nh3` | Inserir com `\| safe` |
| `numero_documento` | str | `documentos.numero_documento` | Formato `AAAA/NNNN` |
| `hash_assinatura` | str | SHA-256 hex 64 chars | Vazio em rascunho |
| `dia_assinatura` | str | `assinado_em` convertido UTC→BRT | Vazio em rascunho |
| `mes_assinatura` | str | Mês por extenso em PT-BR | |
| `ano_assinatura` | str | | |
| `qrcode_url` | str | `{BASE_URL}/documentos/{id}/verificar?hash={hash}` | **Sempre vazio** em `gerar_pdf()` (impressão); só preenchido por `gerar_pdf_para_assinatura_icp()` |
| `qrcode_data_uri` | str | PNG base64 gerado por `_gerar_qrcode_data_uri(qrcode_url)` | **Sempre vazio** em `gerar_pdf()` (impressão); só preenchido por `gerar_pdf_para_assinatura_icp()` |
| `url_baixar_direto` | str | `{BASE_URL}/documentos/{id}/baixar-icp?hash={hash}` | **Sempre vazio** em `gerar_pdf()` (impressão); só preenchido por `gerar_pdf_para_assinatura_icp()` |
| `codigo_verificacao_qr` | str | `documentos.codigo_verificacao_qr` | **Sempre vazio** em `gerar_pdf()` (impressão); só preenchido por `gerar_pdf_para_assinatura_icp()` |
| `qrcode_iti_data_uri` | str | PNG base64 gerado por `_gerar_qrcode_data_uri()` a partir de `{BASE_URL}/documentos/{id}/validar-qr/{hash}` | **Sempre vazio** em `gerar_pdf()` (impressão); só preenchido por `gerar_pdf_para_assinatura_icp()`; também vazio sem `codigo_verificacao_qr` (documento legado pré-migration 060) |
| `fonte_cabecalho` | str | `documentos.fonte_cabecalho` — `'auto'`, `'pf'` ou `'pj'` | Persiste a fonte do modelo de origem |

---

## Composição de `cabecalho_endereco`

```
Linha 1:  {logradouro}, {numero} - {complemento}
Linha 2:  {bairro} | {cidade} - {estado} | CEP: {cep}
```

Partes ausentes são omitidas sem deixar separadores órfãos (sem ` - ` no final, sem `| ` isolado).
A função `_fmt_endereco_pdf(dados)` em `services/documentos.py` implementa essa lógica.
O `_fmt_endereco` original (uma linha, ` | ` como separador) continua em uso para interpolação de modelos no editor web.

---

## Fonte `fonte_cabecalho` em `documentos`

| Valor | Comportamento |
|---|---|
| `'auto'` | Usa PJ se cadastrada; cai para PF |
| `'pj'` | Força dados da PJ (CNPJ, logo, endereço da empresa) |
| `'pf'` | Força dados pessoais (CPF, foto, endereço do profissional) |

Na criação a partir de um modelo, o editor copia o valor do modelo (`documentos-editor.js`, pela rota
`GET /documentos/modelos/{id}/conteudo-interpolado`), e `POST /documentos/novo` só grava `'pf'` ou `'pj'` para o
administrador com PJ cadastrada; nos demais casos grava `'auto'`.
Documentos criados diretamente recebem o padrão `'auto'`.

---

## Faça / Não faça

| Faça | Não faça |
|---|---|
| Alterar valores de papelaria via as variáveis `--pdf-*` no topo de `pdf.css` | Colocar valores brutos de cor/tamanho em seletores individuais de `pdf.css` |
| Testar hifenização instalando `pyphen` (listado em `requirements.txt`) | Remover `pyphen` — sem ele `hyphens: auto` é silenciosamente ignorado pelo WeasyPrint |
| Exibir `cpf_pessoa` somente quando não vazio (`{% if cpf_pessoa %}`) | Renderizar `CPF:` sem valor se o campo for vazio |
| Usar `\| e \| replace('\n','<br>') \| safe` para renderizar `cabecalho_endereco` | Usar `\| safe` diretamente sem escapar primeiro |
| Manter `ocupacao_profissional` / `especialidade_profissional` / `identidade_profissional` no bloco de assinatura | Repetir esses campos no cabeçalho — cabeçalho é timbre, não currículo |
| Usar `fonte_efetiva == 'pj'` para exibir `nome_usuario` no cabeçalho | Mostrar `nome_usuario` no cabeçalho em modo PF (seria redundante com `cabecalho_nome`) |
| Manter os 2 QR lado a lado com `--pdf-qr-tamanho` = `57pt` (≈ 2 cm; decisão de 10/11/2026) e conferir a leitura com celular no PDF impresso e na tela | Reduzir o QR abaixo de 2 cm ou voltar a empilhá-los — prejudica a leitura por câmera e empurra o rodapé para outra página |
| Usar `gerar_pdf_para_assinatura_icp()` como origem de qualquer nova assinatura digital | Reaproveitar `gerar_pdf()` (impressão) como base de assinatura — quebra a independência entre `impressao` e `assinado_icp` |
