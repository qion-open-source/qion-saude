# Especificação — Templates de Mensagem WhatsApp (Meta Cloud API)

**Escopo:** mecânica técnica genérica da Meta Cloud API (estrutura de componentes, upload de
mídia, payload de envio, limites) **e** o catálogo formal — já redigido — dos templates a
cadastrar na Meta, um por finalidade canônica. Usado por todas as instâncias/clientes da
plataforma, incluindo o ambiente de testes perpétuo `https://qion.site/`.

**Convenção de nome:** `especificacao_<modulo>.md` (ao lado de
`especificacao_integracao_pagamentos_whatsapp.md:6`).

> **Nota normativa.** O catálogo de finalidades, o contrato de variáveis por finalidade e a
> categoria Meta de cada template são definidos em
> `docs/especificacao_mensageria_tipos_mensagem.md` §2 e §4.7 e implementados como fonte única
> em `app/whatsapp/finalidades.py` (`FINALIDADE_LABELS`, `CONTRATO_VARIAVEIS_DESCRICAO`). Este
> documento é a referência de **mecânica técnica** e o **catálogo formal já redigido** dos
> templates; qualquer alteração de contrato de variáveis deve ser feita primeiro naquele
> documento (e em `finalidades.py`) e só então propagada para cá.

> **Redação sujeita a revisão de Augusto antes do cadastro na Meta.** Este documento formaliza
> a estrutura e um rascunho de texto para cada template. Ele **não** autoriza o cadastro real:
> a submissão à Meta consome tentativas de revisão e o texto final (tom de voz de clínica de
> saúde) é decisão de negócio. Nenhum template do QiON foi cadastrado ou aprovado na Meta até
> a data desta revisão (2026-09-10).

---

## 1. Conceitos e componentes

No QiON, a tabela `wapp_templates` armazena os templates como cache sincronizado com a Meta
(`app/whatsapp/templates_sync.py`). Para um template aparecer no `<select>` de vinculação de
finalidade e ser usado em envios, ele precisa ter `status = 'APPROVED'`.

Um template é composto por **componentes**:

| Componente | Papel | Observações |
|---|---|---|
| `HEADER` | Cabeçalho opcional | `format` ∈ `TEXT` \| `IMAGE` \| `VIDEO` \| `DOCUMENT` \| `LOCATION`. No QiON só se usa `TEXT` (sem variável) e `DOCUMENT` (anexo PDF via upload de mídia). **Não existe `format: "MEDIA"`.** |
| `BODY` | Corpo da mensagem | Único componente obrigatório. Placeholders `{{1}}`, `{{2}}`, … numerados **a partir de `{{1}}`, dentro do próprio componente**. |
| `FOOTER` | Rodapé opcional | **Sempre texto fixo, sem variável.** Definido na criação do template; nunca recebe `parameters` no envio. |
| `BUTTONS` | Botões opcionais | Tipos usados no QiON: `URL` (estático ou com **1** variável ao final da URL) e `QUICK_REPLY` (resposta rápida, tratada pelo webhook). |

**Numeração de placeholders é por componente.** Cada componente (`HEADER`, `BODY`, `BUTTONS`)
numera suas próprias variáveis a partir de `{{1}}` — a sequência **não** é global. Um botão
`URL` com variável usa `{{1}}` dentro do componente `BUTTONS`, independentemente de quantos
`{{n}}` o `BODY` tenha.

**Botão `URL` com variável:** a Meta permite **no máximo uma** variável dinâmica por botão
`URL`, e ela tem de estar **ao final da URL** (a Meta concatena o valor recebido no envio ao
prefixo fixo registrado no template). Ex.: `https://app.suaclinica.com.br/documentos/{{1}}`.
No envio, o QiON passa apenas o **último segmento** do path como valor
(`app/whatsapp/finalidades.py::montar_componentes_finalidade`, parâmetro `botao_url`).
Limitação: o sufixo tem de caber em **um** segmento (sem `/`); uma finalidade futura com cauda
dinâmica de mais de um segmento precisa de outro contrato antes de usar `botao_url`. Hoje nenhuma
precisa (`/pagamentos/r/<token>` e `/identity/aceitar-convite/<token>`).

**Idioma:** todos os templates do QiON são `pt_BR`.

---

## 2. Limites de caracteres e de estrutura (Meta)

Valores da plataforma Meta (podem ser ajustados pela própria Meta ao longo do tempo — confirmar
na documentação oficial se um texto for rejeitado na submissão):

| Elemento | Limite |
|---|---|
| `HEADER` texto | 60 caracteres, sem variável no QiON |
| `BODY` texto | 1024 caracteres — contando o texto **já substituído** das variáveis no envio, não só os placeholders |
| `FOOTER` texto | 60 caracteres, sem variável |
| Texto de botão (`URL` / `QUICK_REPLY`) | 25 caracteres |
| URL base do botão `URL` | 2000 caracteres, no máximo 1 variável, ao final |
| Botões por template | até 10 no total; combinações de `QUICK_REPLY` com `URL`/`PHONE_NUMBER` têm regras de ordenação da Meta |

Consequência prática para o preenchimento por posição: como o limite de 1024 do `BODY` conta o
texto final, variáveis longas (endereço completo da clínica, conteúdo livre digitado pelo
operador em `mensagem_livre`) precisam de folga no texto fixo do template.

---

## 3. Versão da Graph API

A versão vigente da Graph API do Meta é a definida em
`app/whatsapp/api_client.py::_GRAPH_API_VERSION` — **fonte da verdade única**. No momento desta
revisão (2026-09-10) o valor é `v25.0` (constante irmã
`_GRAPH_API_VERSION_VERIFICADA_EM = "2026-07-22"` no mesmo arquivo registra a última
confirmação manual).

Nos exemplos de endpoint abaixo, `vXX.0` é um marcador: **consulte a constante no código-fonte
antes de copiar qualquer URL para um teste ou integração externa.** Não fixe um número de
versão em documento nem em nova integração — o histórico do projeto mostra esta dívida se
repetindo (`docs/parecer_tecnico_whatsapp_implantacao_multicliente.md` §1.7 →
`docs/prompt_whatsapp_atualizacao_versao_graph_api.md`); referenciar a constante evita a
terceira ocorrência.

---

## 4. Envio com anexo — Etapa 1: upload do arquivo para a Meta

Só se aplica a templates com `HEADER` `format: DOCUMENT` (`envio_documento`,
`envio_documento_aceite`). O QiON já tem o PDF em disco
(`documentos_arquivos.caminho_arquivo`); o dispatcher faz o upload no momento do envio para
obter um `media_id`.

**Endpoint:**
`POST https://graph.facebook.com/vXX.0/{WA_PHONE_NUMBER_ID}/media`

**Headers:**
```
Authorization: Bearer {ACCESS_TOKEN}
Content-Type: multipart/form-data
```

**Body (form-data):**
- `file`: conteúdo binário do PDF
- `type`: `application/pdf`
- `messaging_product`: `whatsapp`

**Resposta de sucesso:**
```json
{
  "id": "1234567890123456"
}
```

Esse `id` é o `media_id`, válido por ~30 dias enquanto não usado. Referência no código:
`app/whatsapp/api_client.py::fazer_upload_midia`.

---

## 5. Envio — Etapa 2: payload da mensagem com template

**Endpoint:**
`POST https://graph.facebook.com/vXX.0/{WA_PHONE_NUMBER_ID}/messages`

**Headers:**
```
Authorization: Bearer {ACCESS_TOKEN}
Content-Type: application/json
```

### 5.1 Regras do array `components` do envio

- **`header` com documento:** um único parâmetro `{"type": "document", "document": {"id": "<media_id>", "filename": "<nome>.pdf"}}`. O parâmetro de HEADER de anexo **não** usa o tipo `media` nem uma chave `media` — esse formato não existe na Meta Cloud API. Confirmado em `app/whatsapp/dispatcher.py:145-157` (substitui `document.id` pelo `media_id` do upload) e `app/whatsapp/finalidades.py:120-134`.
- **`body`:** a quantidade de `parameters` tem de ser **exatamente igual** ao número de placeholders `{{n}}` do `BODY` aprovado. Divergência → a Meta rejeita o envio.
- **Texto dos `parameters` do `body`:** vai sempre em uma linha. `montar_componentes_finalidade` troca quebra de linha, tabulação e espaços repetidos por um espaço (`app/whatsapp/finalidades.py::_sanear_parametro_texto`). A recusa desses caracteres pela Meta (erro 132018) está a confirmar na documentação oficial da Meta.
- **`button` (URL com variável):** componente próprio, separado do `body`: `{"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": "<sufixo>"}]}`. O `<sufixo>` é só o trecho que a Meta concatena após o prefixo fixo da URL do template (`app/whatsapp/finalidades.py:142-151`).
- **`button` (QUICK_REPLY):** **não** gera componente no envio — o botão é estático, definido só na criação do template. A resposta do contato chega pelo webhook como `type: "button"` e é tratada em `app/whatsapp/webhook_handler.py::_processar_botao`.
- **`footer`:** **nunca** aparece no payload de envio. FOOTER é sempre texto fixo do template; a API não aceita `parameters` em FOOTER, nem vazio.

### 5.2 Payload genérico (template com HEADER DOCUMENT + BODY)

```json
{
  "messaging_product": "whatsapp",
  "to": "5511988887777",
  "type": "template",
  "template": {
    "name": "envio_documento",
    "language": { "code": "pt_BR" },
    "components": [
      {
        "type": "header",
        "parameters": [
          {
            "type": "document",
            "document": { "id": "media_abc123", "filename": "doc_DOC-2026-001.pdf" }
          }
        ]
      },
      {
        "type": "body",
        "parameters": [
          { "type": "text", "text": "Maria Oliveira" },
          { "type": "text", "text": "Termo de Consentimento" },
          { "type": "text", "text": "Dr. Carlos Mendes" },
          { "type": "text", "text": "Clínica Vida" }
        ]
      }
    ]
  }
}
```

### 5.3 Regra da janela de 24 horas

Fora da janela de atendimento de 24 h iniciada pelo contato, **todo envio exige template
aprovado**. A **única** exceção é a finalidade `mensagem_resposta` (transporte `texto`, texto
livre), aceita **apenas** enquanto houver mensagem recebida daquele número nas últimas 24 h —
validado no service (`app/services/mensageria.py::criar`, via
`repo.existe_mensagem_recebida_na_janela`). Ver `docs/especificacao_mensageria_tipos_mensagem.md`
§2 e §4.5. `mensagem_resposta` não usa template e por isso não tem entrada no catálogo abaixo.

---

## 6. Catálogo formal de templates por finalidade

Um template por finalidade vinculável (UNIQUE parcial `uq_wapp_tpl_finalidade`). **Nome técnico
do template = a própria chave de finalidade**, para rastreabilidade 1:1 com
`wapp_templates.finalidade`. Todos `language: pt_BR`.

A contagem de `{{n}}` do `BODY` de cada template **tem de bater** com o contrato da finalidade
(`app/whatsapp/finalidades.py::CONTRATO_VARIAVEIS`) — a vinculação em `/mensageria/templates/`
valida isso (`app/services/mensageria.py::atualizar_finalidade_template`).

Legenda do mapeamento: origem real do valor que o QiON injeta em cada posição, no momento do
enfileiramento.

---

### 6.1 `confirmacao_agendamento` — Envio de Confirmação do Agendamento

- **Categoria Meta:** `UTILITY` · **Idioma:** `pt_BR` · **HEADER:** nenhum · **Botões:** nenhum
- **Contrato (BODY, 4 variáveis):** 1 Nome do paciente · 2 Data/hora do atendimento · 3 Nome do profissional · 4 Endereço da clínica

**JSON de criação:**
```json
{
  "name": "confirmacao_agendamento",
  "language": "pt_BR",
  "category": "UTILITY",
  "components": [
    {
      "type": "BODY",
      "text": "Olá {{1}}! Seu atendimento está confirmado para {{2}} com {{3}}. Local: {{4}}. Em caso de imprevisto, avise a clínica com antecedência.",
      "example": {
        "body_text": [
          ["João Silva", "12/06/2026 às 14:30", "Dra. Ana Souza", "Rua das Flores, 123 - Centro"]
        ]
      }
    },
    {
      "type": "FOOTER",
      "text": "QiON - Gestao de Atendimentos"
    }
  ]
}
```

**Payload de envio (exemplo):**
```json
{
  "messaging_product": "whatsapp",
  "to": "5511988887777",
  "type": "template",
  "template": {
    "name": "confirmacao_agendamento",
    "language": { "code": "pt_BR" },
    "components": [
      {
        "type": "body",
        "parameters": [
          { "type": "text", "text": "João Silva" },
          { "type": "text", "text": "12/06/2026 às 14:30" },
          { "type": "text", "text": "Dra. Ana Souza" },
          { "type": "text", "text": "Rua das Flores, 123 - Centro" }
        ]
      }
    ]
  }
}
```

**Mapeamento (`app/services/atendimento.py::_variaveis_confirmacao_lembrete`):**
- `{{1}}` → `agendamentos.paciente_nome` (`pessoas.nome_completo` do paciente)
- `{{2}}` → `agendamentos.data_hora_inicio`, formatada `dd/mm/aaaa "às" HH:MM`
- `{{3}}` → nome curto do profissional + `profissional.identidade` quando houver
- `{{4}}` → `endereco` de `resolver_clinica_mensagem` (`app/services/documentos.py`): PJ ativa ou PF do administrador ativo, em uma linha. O lembrete do scheduler (`app/whatsapp/scheduler.py`) usa a mesma função.

> **Divergência a decidir (não resolvida neste documento).** `app/whatsapp/webhook_handler.py:15`
> inclui `confirmacao_agendamento` em `_FINALIDADES_CONFIRMACAO_PRESENCA` — ou seja, o webhook
> **já aceitaria** uma resposta "Confirmar Presença" vinda da mensagem de confirmação. O
> contrato §4.7 de `especificacao_mensageria_tipos_mensagem.md`, porém, lista o botão quick
> reply **apenas** para `lembrete_consulta`. Este catálogo segue o §4.7 (confirmação sem
> botão). Se a intenção for permitir confirmar presença já pela mensagem de confirmação,
> adicionar aqui um `QUICK_REPLY "Confirmar Presença"` idêntico ao de `lembrete_consulta` — e
> alinhar o §4.7.

---

### 6.2 `lembrete_consulta` — Envio de Lembrete de Atendimento

- **Categoria Meta:** `UTILITY` · **Idioma:** `pt_BR` · **HEADER:** nenhum
- **Botões:** 1 `QUICK_REPLY` — "Confirmar Presença"
- **Contrato (BODY, 4 variáveis):** idênticas a `confirmacao_agendamento` (1 Nome do paciente · 2 Data/hora · 3 Nome do profissional · 4 Endereço da clínica)

**JSON de criação:**
```json
{
  "name": "lembrete_consulta",
  "language": "pt_BR",
  "category": "UTILITY",
  "components": [
    {
      "type": "BODY",
      "text": "Olá {{1}}! Passando para lembrar do seu atendimento em {{2}} com {{3}}, em {{4}}. Podemos confirmar a sua presença?",
      "example": {
        "body_text": [
          ["João Silva", "amanhã às 14:30", "Dra. Ana Souza", "Rua das Flores, 123 - Centro"]
        ]
      }
    },
    {
      "type": "FOOTER",
      "text": "QiON - Gestao de Atendimentos"
    },
    {
      "type": "BUTTONS",
      "buttons": [
        { "type": "QUICK_REPLY", "text": "Confirmar Presença" }
      ]
    }
  ]
}
```

**Payload de envio (exemplo):** idêntico ao de `confirmacao_agendamento` (só `body`, 4
parâmetros) — o `QUICK_REPLY` **não** gera componente no envio.
```json
{
  "messaging_product": "whatsapp",
  "to": "5511988887777",
  "type": "template",
  "template": {
    "name": "lembrete_consulta",
    "language": { "code": "pt_BR" },
    "components": [
      {
        "type": "body",
        "parameters": [
          { "type": "text", "text": "João Silva" },
          { "type": "text", "text": "amanhã às 14:30" },
          { "type": "text", "text": "Dra. Ana Souza" },
          { "type": "text", "text": "Rua das Flores, 123 - Centro" }
        ]
      }
    ]
  }
}
```

**Interatividade:** o clique em "Confirmar Presença" chega ao webhook como `type: "button"`,
é correlacionado pelo `context.id` (WAMID da mensagem original em `mensagem_fila`) e dispara
a transição `agendado → confirmado` do agendamento
(`app/whatsapp/webhook_handler.py::_processar_confirmacao_presenca`;
`especificacao_mensageria_tipos_mensagem.md` §4.8). Clique após `data_hora_inicio` é ignorado
com registro em `wapp_audit_log`.

**Mapeamento:** idêntico a `confirmacao_agendamento`.

---

### 6.3 `envio_documento` — Envio de Documento sem Aceite

- **Categoria Meta:** `UTILITY` · **Idioma:** `pt_BR`
- **HEADER:** `DOCUMENT` (PDF anexado via upload de mídia em tempo de envio, feito pelo código — ver §4) · **Botões:** nenhum
- **Contrato (BODY, 4 variáveis):** 1 Nome da pessoa · 2 Título do documento · 3 Nome do profissional · 4 Nome da clínica

**JSON de criação:**
```json
{
  "name": "envio_documento",
  "language": "pt_BR",
  "category": "UTILITY",
  "components": [
    {
      "type": "HEADER",
      "format": "DOCUMENT",
      "example": { "header_handle": ["4::YXBwbGljYXRpb24vcGRm"] }
    },
    {
      "type": "BODY",
      "text": "Olá {{1}}! {{3}} disponibilizou o documento *{{2}}* referente ao seu atendimento em {{4}}. O arquivo segue em anexo.",
      "example": {
        "body_text": [
          ["Maria Oliveira", "Termo de Consentimento", "Dr. Carlos Mendes", "Clínica Vida"]
        ]
      }
    },
    {
      "type": "FOOTER",
      "text": "QiON - Gestao de Atendimentos"
    }
  ]
}
```

**Payload de envio (exemplo):** ver §5.2 (é o payload genérico desta finalidade).

**Mapeamento (`app/services/mensageria.py::criar_envio_documento`):**
- `HEADER` → `media_id` do upload do PDF (`documentos_arquivos`), injetado pelo dispatcher em `document.id` (placeholder `__upload_pendente__` até o upload); `document.filename` = `doc_<numero_documento>.pdf`
- `{{1}}` → `documentos.pessoa_nome` (`pessoas.nome_completo`)
- `{{2}}` → `documentos.titulo`
- `{{3}}` → nome curto do profissional + `profissional.identidade` quando houver
- `{{4}}` → `nome` de `resolver_clinica_mensagem` com a `fonte_cabecalho` do documento (nome da clínica: PJ ativa ou PF do administrador ativo)

---

### 6.4 `envio_documento_aceite` — Envio de Documento com Aceite

- **Categoria Meta:** `UTILITY` · **Idioma:** `pt_BR`
- **HEADER:** `DOCUMENT` · **Botões:** 1 `QUICK_REPLY` — "Concordar"
- **Contrato (BODY, 4 variáveis):** idênticas a `envio_documento`

**JSON de criação:**
```json
{
  "name": "envio_documento_aceite",
  "language": "pt_BR",
  "category": "UTILITY",
  "components": [
    {
      "type": "HEADER",
      "format": "DOCUMENT",
      "example": { "header_handle": ["4::YXBwbGljYXRpb24vcGRm"] }
    },
    {
      "type": "BODY",
      "text": "Olá {{1}}! {{3}} disponibilizou o documento *{{2}}* ({{4}}) para leitura e concordância. Revise o arquivo em anexo e toque em \"Concordar\" para registrar o seu aceite.",
      "example": {
        "body_text": [
          ["Maria Oliveira", "Termo de Consentimento", "Dr. Carlos Mendes", "Clínica Vida"]
        ]
      }
    },
    {
      "type": "BUTTONS",
      "buttons": [
        { "type": "QUICK_REPLY", "text": "Concordar" }
      ]
    }
  ]
}
```

**Payload de envio (exemplo):** idêntico a `envio_documento` (`header` document + `body` com
4 parâmetros); o `QUICK_REPLY` não gera componente no envio.

**Interatividade:** o clique em "Concordar" chega ao webhook como `type: "button"` e grava um
registro de aceite imutável (timestamp, WAMID, número) vinculado ao documento em
`documento_aceites` — base de não repúdio
(`app/whatsapp/webhook_handler.py::_processar_aceite_documento`; migration
`058_finalidades_mensageria.sql`; `especificacao_mensageria_tipos_mensagem.md` §4.8).

**Tela do documento:** `GET /documentos/{id}` mostra, logo abaixo dos dados do documento, o estado do
último envio não cancelado de cada finalidade (`buscar_ultimo_envio_aceite` e
`buscar_ultimo_envio_documento` em `app/repositories/documento_aceites.py`): o cartão "Aceite pelo
WhatsApp" (aceite registrado, aguardando aceite, envio não concluído ou envio programado; o aceite
registrado tem prioridade) e o cartão "Envio pelo WhatsApp" do `envio_documento` (enviado, entregue,
lido, envio não concluído ou envio programado).

**Mapeamento:** idêntico a `envio_documento`.

---

### 6.5 `mensagem_livre` — Envio de Mensagem com Texto Livre

- **Categoria Meta:** `UTILITY` · **Idioma:** `pt_BR` · **HEADER:** nenhum · **Botões:** nenhum
- **Contrato (BODY, 4 variáveis):** 1 Nome da pessoa · 2 Conteúdo digitado pelo operador · 3 Nome do profissional · 4 Nome da clínica

Transporte `template` (fora da janela de 24 h) ou `texto` (janela ativa) — ver
`especificacao_mensageria_tipos_mensagem.md` §2. O template abaixo é o usado no transporte
`template`.

**JSON de criação:**
```json
{
  "name": "mensagem_livre",
  "language": "pt_BR",
  "category": "UTILITY",
  "components": [
    {
      "type": "BODY",
      "text": "Olá {{1}}! {{3}} ({{4}}) enviou uma mensagem:\n\n{{2}}",
      "example": {
        "body_text": [
          ["João Silva", "Sua próxima sessão pode ser remarcada para sexta-feira, 10h?", "Dra. Ana Souza", "Clínica Vida"]
        ]
      }
    }
  ]
}
```

**Payload de envio (exemplo):**
```json
{
  "messaging_product": "whatsapp",
  "to": "5511988887777",
  "type": "template",
  "template": {
    "name": "mensagem_livre",
    "language": { "code": "pt_BR" },
    "components": [
      {
        "type": "body",
        "parameters": [
          { "type": "text", "text": "João Silva" },
          { "type": "text", "text": "Sua próxima sessão pode ser remarcada para sexta-feira, 10h?" },
          { "type": "text", "text": "Dra. Ana Souza" },
          { "type": "text", "text": "Clínica Vida" }
        ]
      }
    ]
  }
}
```

**Mapeamento (`app/services/mensageria.py::_variaveis_mensagem_livre`):**
- `{{1}}` → `pessoas.nome_completo` (quando há `pessoa_id`; senão vazio)
- `{{2}}` → texto digitado pelo operador no formulário Nova Mensagem (`mensagem_fila.corpo`)
- `{{3}}` → nome curto do profissional logado + `profissional.identidade` quando houver
- `{{4}}` → `nome` de `resolver_clinica_mensagem` (nome da clínica: PJ ativa ou PF do administrador ativo, não de quem envia)

---

### 6.6 `enviar_nova_senha` — Envio de Nova Senha

- **Categoria Meta:** `AUTHENTICATION` · **Idioma:** `pt_BR` · **HEADER:** nenhum
- **Contrato (BODY, 1 variável):** 1 Código de verificação

**Botão CTA:**
- **Tipo:** "Copiar código" (`sub_type: "url"`, padrão de templates `AUTHENTICATION` da Meta)
- **Texto do Botão:** "Copiar código"
- **Parâmetro:** o próprio código de verificação de 6 dígitos (mesmo valor do BODY) — nunca um
  sufixo de URL

**JSON de criação:**
```json
{
  "name": "enviar_nova_senha",
  "language": "pt_BR",
  "category": "AUTHENTICATION",
  "components": [
    {
      "type": "BODY",
      "text": "{{1}} é o seu código de verificação do QiON. Ele expira em 10 minutos.",
      "example": {
        "body_text": [
          ["482913"]
        ]
      }
    },
    {
      "type": "BUTTONS",
      "buttons": [
        { "type": "OTP", "otp_type": "COPY_CODE", "text": "Copiar código" }
      ]
    }
  ]
}
```

**Payload de envio (exemplo):** o código aparece 2x — no `body` e no parâmetro do botão.
```json
{
  "messaging_product": "whatsapp",
  "to": "5511988887777",
  "type": "template",
  "template": {
    "name": "enviar_nova_senha",
    "language": { "code": "pt_BR" },
    "components": [
      {
        "type": "body",
        "parameters": [
          { "type": "text", "text": "482913" }
        ]
      },
      {
        "type": "button",
        "sub_type": "url",
        "index": "0",
        "parameters": [
          { "type": "text", "text": "482913" }
        ]
      }
    ]
  }
}
```

**Mapeamento (`app/services/identity.py::solicitar_codigo_redefinicao_senha` →
`enfileirar_codigo_via_template`):**
- `{{1}}` (BODY) → código de verificação de 6 dígitos gerado por `gerar_codigo_verificacao()`,
  hash bcrypt persistido em `codigos_verificacao_whatsapp` (TTL de 10 minutos, `_CODIGO_VERIF_TTL_MINUTOS`)
- botão "Copiar código" → mesmo código (`montar_componentes_finalidade(..., botao_codigo=codigo)`)
- a senha do usuário-alvo só é trocada depois, quando o código é verificado
  (`app/services/identity.py::verificar_codigo_e_redefinir_senha`) — nunca transportada pelo WhatsApp

> **Resolvido (Ciclo 6, 2026-09-10/11 — `prompt_redesenhar_senha_whatsapp_codigo_verificacao_nucleo.md`
> commit `1517973` e este prompt).** A Meta reclassificou este template de `UTILITY` para
> `AUTHENTICATION`, proibindo o formato antigo de 2 variáveis com a senha real em texto puro. O
> fluxo foi redesenhado para um código de verificação de 6 dígitos com TTL de 10 minutos — nunca
> mais transportando a senha pelo WhatsApp.

---

### 6.7 `recuperar_senha` — Recuperação de Senha

- **Categoria Meta:** `AUTHENTICATION` · **Idioma:** `pt_BR` · **HEADER:** nenhum
- **Contrato (BODY, 1 variável):** 1 Código de verificação

**Botão CTA:**
- **Tipo:** "Copiar código" (`sub_type: "url"`, padrão de templates `AUTHENTICATION` da Meta)
- **Texto do Botão:** "Copiar código"
- **Parâmetro:** o próprio código de verificação de 6 dígitos (mesmo valor do BODY) — nunca um
  sufixo de URL

**JSON de criação:**
```json
{
  "name": "recuperar_senha",
  "language": "pt_BR",
  "category": "AUTHENTICATION",
  "components": [
    {
      "type": "BODY",
      "text": "{{1}} é o seu código de verificação do QiON. Ele expira em 10 minutos.",
      "example": {
        "body_text": [
          ["482913"]
        ]
      }
    },
    {
      "type": "BUTTONS",
      "buttons": [
        { "type": "OTP", "otp_type": "COPY_CODE", "text": "Copiar código" }
      ]
    }
  ]
}
```

**Payload de envio (exemplo):** igual a `enviar_nova_senha` (código no `body` e no botão).

**Mapeamento (`app/services/identity.py::recuperar_senha` → `solicitar_codigo_com_canal` →
`enfileirar_codigo_via_template`):**
- `{{1}}` (BODY) → código de verificação de 6 dígitos
- botão "Copiar código" → mesmo código
- `recuperar_senha` roda depois da resposta da tela (item 25.20 do painel "Backlog QiON"), então quem
  pede não sabe se o e-mail tem conta, nem pelo texto nem pelo tempo; sem WhatsApp disponível, o código
  vai por e-mail — nunca há degradação para texto livre

> **Resolvido:** mesma reclassificação `AUTHENTICATION` e o mesmo redesenho descritos em 6.6. A
> degradação para texto livre (`inserir_mensagem_recuperacao`) foi removida — a função não existe
> mais no código.

---

### 6.8 `enviar_convite` — Envio de Convite para Usuário

- **Categoria Meta:** `UTILITY` · **Idioma:** `pt_BR` · **HEADER:** nenhum
- **Contrato (BODY, 1 variável):** 1 E-mail do convidado

**Botão CTA:**
- **Tipo:** URL Dinâmica
- **Texto do Botão:** "Aceitar convite"
- **URL:** no WhatsApp Manager, escolha o tipo **Dinâmico** e digite só o começo do endereço, com a barra no fim: `https://app.suaclinica.com.br/identity/aceitar-convite/`. A própria tela acrescenta o `{{1}}` (o token do convite) e o modelo fica `https://app.suaclinica.com.br/identity/aceitar-convite/{{1}}`. Não digite o `{{1}}`: ele ficaria duplicado e o link chegaria com `{{1}}` antes do código. Pela API, use o JSON abaixo, que já traz o `{{1}}`.

**JSON de criação:**
```json
{
  "name": "enviar_convite",
  "language": "pt_BR",
  "category": "UTILITY",
  "components": [
    {
      "type": "BODY",
      "text": "Olá {{1}}! Você recebeu um convite para acessar o QiON. Toque no botão abaixo para aceitar e criar o seu acesso.",
      "example": {
        "body_text": [
          ["convidado@exemplo.com.br"]
        ]
      }
    },
    {
      "type": "BUTTONS",
      "buttons": [
        {
          "type": "URL",
          "text": "Aceitar convite",
          "url": "https://app.suaclinica.com.br/identity/aceitar-convite/{{1}}",
          "example": ["https://app.suaclinica.com.br/identity/aceitar-convite/abc123token"]
        }
      ]
    }
  ]
}
```

**Payload de envio (exemplo):**
```json
{
  "messaging_product": "whatsapp",
  "to": "5511988887777",
  "type": "template",
  "template": {
    "name": "enviar_convite",
    "language": { "code": "pt_BR" },
    "components": [
      {
        "type": "body",
        "parameters": [
          { "type": "text", "text": "convidado@exemplo.com.br" }
        ]
      },
      {
        "type": "button",
        "sub_type": "url",
        "index": "0",
        "parameters": [
          { "type": "text", "text": "abc123token" }
        ]
      }
    ]
  }
}
```

**Mapeamento (`app/services/identity_usuarios.py::enviar_convite_whatsapp`):**
- `{{1}}` (BODY) → `convites_usuario.email` do convidado (o convite não guarda nome; o e-mail é o dado injetado nesta posição — o rótulo do contrato, alinhado, é "E-mail do convidado")
- `{{1}}` (BUTTONS) → `convites_usuario.token`, usado como último segmento de `/identity/aceitar-convite/<token>`

> **Resolvido (`prompt_correcao_enviar_convite_whatsapp.md`).** As duas pendências antes
> registradas aqui foram corrigidas: (1) o rótulo do contrato foi alinhado para "E-mail do
> convidado" em `especificacao_mensageria_tipos_mensagem.md` §4.7 e `app/whatsapp/finalidades.py`;
> (2) `enviar_convite_whatsapp` passou a chamar `montar_componentes_finalidade(tpl["componentes"],
> [email], botao_url=...)`, com `botao_url = f"{settings.public_base_url}/identity/aceitar-convite/
> {token}"` e a mesma guarda de `public_base_url` vazio usada em `pagamentos_cobranca.py`. O
> catálogo acima (botão `URL` dinâmico) é o assumido pela implementação.

---

### 6.9 `envio_cobranca` — Envio de Cobrança via WhatsApp

> **Status: 10ª finalidade — backend implementado no código; desde o item 22.6 a cobrança sai pelo Asaas**
> (migrations `062`–`065`, `094` e `095`; `app/services/pagamentos_cobranca.py`,
> `app/services/pagamentos/asaas.py`, `app/routers/pagamentos_webhook.py`;
> `app/whatsapp/finalidades.py` já traz `envio_cobranca` em `FINALIDADE_LABELS` e no contrato).
> **O template em si ainda não foi redigido nem submetido à Meta** — a submissão (categoria
> `UTILITY`, decisão D2 de `especificacao_integracao_pagamentos_whatsapp.md` §0) é a próxima
> ação. O rascunho abaixo serve a essa submissão.

- **Categoria Meta:** `UTILITY` · **Idioma:** `pt_BR` · **HEADER:** nenhum
- **Contrato (BODY, 3 variáveis):** 1 Nome do paciente · 2 Valor da cobrança · 3 Data de vencimento

**Botão CTA:**
- **Tipo:** URL Dinâmica
- **Texto do Botão:** "Pagar agora"
- **URL:** no WhatsApp Manager, escolha o tipo **Dinâmico** e digite só o começo do endereço, com a barra no fim: `https://app.suaclinica.com.br/pagamentos/r/`. A própria tela acrescenta o `{{1}}` (o token da cobrança) e o modelo fica `https://app.suaclinica.com.br/pagamentos/r/{{1}}`. Não digite o `{{1}}`: ele ficaria duplicado e o link chegaria com `{{1}}` antes do código. Pela API, use o JSON abaixo, que já traz o `{{1}}`.

**JSON de criação:**
```json
{
  "name": "envio_cobranca",
  "language": "pt_BR",
  "category": "UTILITY",
  "components": [
    {
      "type": "BODY",
      "text": "Olá {{1}}! Consta um pagamento de {{2}} com vencimento em {{3}}. Toque no botão abaixo para pagar com segurança — PIX, boleto ou cartão.",
      "example": {
        "body_text": [
          ["João Silva", "R$ 250,00", "20/09/2026"]
        ]
      }
    },
    {
      "type": "BUTTONS",
      "buttons": [
        {
          "type": "URL",
          "text": "Pagar agora",
          "url": "https://app.suaclinica.com.br/pagamentos/r/{{1}}",
          "example": ["https://app.suaclinica.com.br/pagamentos/r/Ab12Cd34Ef56Gh78"]
        }
      ]
    }
  ]
}
```

**Payload de envio (exemplo):**
```json
{
  "messaging_product": "whatsapp",
  "to": "5511988887777",
  "type": "template",
  "template": {
    "name": "envio_cobranca",
    "language": { "code": "pt_BR" },
    "components": [
      {
        "type": "body",
        "parameters": [
          { "type": "text", "text": "João Silva" },
          { "type": "text", "text": "R$ 250,00" },
          { "type": "text", "text": "20/09/2026" }
        ]
      },
      {
        "type": "button",
        "sub_type": "url",
        "index": "0",
        "parameters": [
          { "type": "text", "text": "Ab12Cd34Ef56Gh78" }
        ]
      }
    ]
  }
}
```

**Mapeamento (`app/services/pagamentos_cobranca.py`):**
- `{{1}}` (BODY) → `transacoes_financeiras.pessoa_nome` (pagador)
- `{{2}}` (BODY) → `transacoes_financeiras.valor`, formatado `R$ x.xxx,xx`
- `{{3}}` (BODY) → `transacoes_financeiras.data_vencimento`, formatada `dd/mm/aaaa`
- `{{1}}` (BUTTONS) → token opaco `secrets.token_urlsafe(16)` de uma rota de redirecionamento do QiON (`GET /pagamentos/r/{token}`, `app/routers/pagamentos_webhook.py`), que encaminha para o link da cobrança no Asaas (`invoiceUrl`). A URL do Asaas **não** vai direta no botão — o QiON intermedeia com token próprio.

---

## 7. Sincronização e uso no QiON (resumo para o desenvolvedor)

- `app/whatsapp/templates_sync.py::sincronizar` lê `GET /{WABA_ID}/message_templates` (todas as páginas) e grava na tabela **`wapp_templates`** com `INSERT ... ON CONFLICT(nome, idioma)`: um template por nome e idioma (índice único `uq_wapp_tpl_nome_idioma`, migration 070); template recriado na Meta com o mesmo nome atualiza a linha existente e mantém a finalidade. Depois de uma listagem completa e não vazia, remove, com auditoria (origem `sistema`), o que a Meta não lista mais e não tem finalidade (decisão D3, 19/10/2026). Template com status `PENDING_DELETION` ou `DELETED` na listagem conta como ausente (item 2.3, 23/10/2026): pela Meta, template excluído fica `PENDING_DELETION` por até 30 dias, e o CHECK de `wapp_templates.status` não aceita esses valores. Os outros status da Meta que o CHECK não aceita são convertidos na sincronização, sem migration (item 3.6, 31/10/2026): `IN_APPEAL` e `LIMIT_EXCEEDED` viram `REJECTED` e `ARCHIVED` vira `PAUSED`; nenhum deles permite envio (documentação oficial da Meta, "message_template_status_update webhook reference", consultada em 31/10/2026). Status desconhecido não é gravado: a linha fica como estava e o erro vai para o log. Ao fim de cada sincronização, os modelos com finalidade passam de novo pelas conferências da vinculação (`motivo_modelo_incompativel`); o que não atende mais à finalidade (modelo recriado na Meta com outro formato, ou vinculado antes de uma conferência nova) é desvinculado, com auditoria (`UPDATE`, origem `sistema`) e o motivo no log, e o botão "Sincronizar modelos" avisa quais foram (item 4.17); as mensagens `pendente` da fila com esse modelo e essa finalidade, montadas para o modelo antigo, são canceladas na mesma transação, com o motivo em `erro_mensagem`, auditoria (`UPDATE`, origem `sistema`) e o registro `mensagem_cancelada` (motivo `modelo_desvinculado`) na auditoria do WhatsApp, e o aviso do botão diz quantas foram; a que já está em `processando` segue, e o despachante só envia a mensagem que ainda está `pendente` quando ele a pega, para a cancelada depois da leitura do ciclo não sair (item 4.20); os modelos sem finalidade que a Meta não lista mais saem antes dessa conferência, e um modelo desvinculado nela que a Meta também não lista mais sai na sincronização seguinte. A sincronização grava em `wapp_templates.wapp_waba_id` o WABA da configuração ativa (item 2.5); a gravação fica em `app/repositories/mensageria.py::gravar_template_sincronizado`. Loop diário em `iniciar_loop_sincronizacao`.
- Exclusão: `POST /mensageria/templates/{id}/excluir`, só administrador (`app/whatsapp/templates_sync.py::excluir_template`). Apaga primeiro na Meta (`DELETE /{WABA_ID}/message_templates` com `name` e `hsm_id`, só aquele idioma) e depois no QiON, com auditoria (decisão D4, 23/10/2026). Bloqueada quando o template tem finalidade ou há mensagem `pendente`/`processando` na fila com o mesmo nome. Pela documentação oficial da Meta ("Template management", consultada em 23/10/2026), template aprovado excluído deixa o nome bloqueado por 30 dias.
- Vinculação finalidade ↔ template: `/mensageria/templates/`, com validação de contagem de `{{n}}` do BODY contra o contrato da finalidade (`app/services/mensageria.py::atualizar_finalidade_template`). Só templates `status = 'APPROVED'` recebem finalidade; a UNIQUE parcial `uq_wapp_tpl_finalidade` garante no máximo um template por finalidade. Para `enviar_convite` e `envio_cobranca`, a vinculação também exige que o 1º botão do modelo seja de URL dinâmica terminada em `/{{1}}`, sem outro `{{` (nem `%7B%7B`) antes (item 4.13); fora disso, a tela recusa com a explicação. Para `enviar_nova_senha` e `recuperar_senha`, exige que o 1º botão seja o de código: `OTP`, como o modelo é criado, ou `URL` com `{{1}}`, como a Meta devolve esse botão na listagem dos modelos (item 4.15). Para `envio_documento` e `envio_documento_aceite`, exige o cabeçalho de mídia do tipo Documento (`HEADER` com `format` `DOCUMENT` na listagem), que leva o PDF; nas outras finalidades, recusa o cabeçalho de mídia (`DOCUMENT`, `IMAGE`, `VIDEO` ou `GIF`), que o envio não preenche; cabeçalho de texto sem variável passa (itens 4.16 e 4.18). Em qualquer finalidade, recusa também o que o modelo pede no envio e o envio não manda, que a Meta recusa com o erro 132000 (documentação oficial da Meta, "WhatsApp error codes" e "Template components", consultadas em 14/12/2026; item 4.18): cabeçalho de texto com variável, cabeçalho de localização (`LOCATION`) e botão com variável — URL com `{{` (ou `%7B%7B`), botão de código (`OTP`) ou de cupom (`COPY_CODE`) — fora do 1º botão das finalidades de link ou de código, que é o único que o envio preenche. As conferências ficam em `app/whatsapp/finalidades.py::motivo_modelo_incompativel` e valem também na reconferência da sincronização (item 4.17).
- Montagem dos componentes no enfileiramento: `app/whatsapp/finalidades.py::montar_componentes_finalidade` (header document opcional + body por posição + botão CTA URL opcional). O upload do PDF e a injeção do `media_id` em `document.id` acontecem no `app/whatsapp/dispatcher.py` (arquivo crítico — não alterar sem instrução).
- **Não há UI de mapeamento configurável de variáveis** (fora de escopo — `especificacao_mensageria_tipos_mensagem.md` §4.7): o preenchimento é por posição, em código, contratual e validado.
- Prévia da mensagem renderizada nas telas: `app/services/mensageria.py::montar_preview_mensagem` (substitui `{{n}}` do BODY pelos parâmetros salvos). O template é o do idioma salvo na mensagem (`template_params.idioma`); com o mesmo nome em mais de um idioma, `app/repositories/mensageria.py::buscar_template_aprovado` escolhe o idioma pedido, depois `pt_BR`, depois a ordem alfabética (item 2.4).
- Mensagens recebidas (`app/whatsapp/webhook_handler.py`): o número de quem escreve é gravado em `wapp_mensagens_recebidas.de_numero` com `+` (a Meta manda sem; a migration 071 corrigiu as antigas) e a pessoa é procurada pelas variantes de `app/whatsapp/phone_validator.py::variantes_numero` (com e sem `+` e, no celular brasileiro, com e sem o nono dígito). Número sem pessoa aparece no chat como "Não cadastrado", com atalho para `/pacientes/novo?telefone=`; ao cadastrar um paciente com telefone ou incluir o telefone dele, as mensagens já recebidas desse número passam a apontar para ele (item 3.4, W10). O webhook também grava o nome do perfil do WhatsApp (`contacts[].profile.name`, ligado ao número pelo `wa_id`) em `wapp_mensagens_recebidas.perfil_nome` (migration 075): é o nome que a pessoa escolheu, mostrado como "~nome" no chat só enquanto o número não está cadastrado. O botão "Salvar contato" da conversa (administrador e colaborador) cria a pessoa só com nome (sugerido pelo perfil, editável e obrigatório) e telefone, sem data de nascimento e sexo, e liga as mensagens já recebidas; não registra consentimento: a clínica o registra depois, em "Nova mensagem", antes de enviar o template (item 3.18). Todo cadastro ou alteração que grava o telefone de uma pessoa (paciente, pessoa, “Salvar contato”, primeiro acesso, convite, perfil e importação) chama a mesma função, `app/repositories/mensageria.py::vincular_conversa_sem_pessoa`, que liga a essa pessoa as mensagens recebidas e também as enviadas sem pessoa ao mesmo número (a resposta dentro da janela de 24 h), menos as que ainda estão na fila (`pendente` ou `processando`); assim a conversa “Não cadastrado” do número some da lista e o histórico da pessoa fica inteiro. A migration 076 ligou as enviadas antes desta versão (item 3.22).
- Número da conversa e cadastro (itens 3.26 e 3.27, decisões de Augusto de 29/10/2026): a conversa de número não cadastrado oferece também “Vincular a cadastro existente” (administrador e colaborador; `POST /mensageria/chat/vincular-contato/abrir` e `POST /mensageria/chat/vincular-contato`), que busca a pessoa por nome ou CPF e liga a ela as mensagens do número (`app/services/pessoas.py::vincular_contato_whatsapp`): se a pessoa não tem telefone, o número é gravado; se tem outro, o QiON pergunta antes de trocar; não registra consentimento (como o “Salvar contato”). Trocar ou incluir o telefone na edição da pessoa ou do paciente registra o consentimento do número novo com origem `sistema`, como no cadastro (item 3.19), mas nunca desfaz uma revogação. A revogação vale para a pessoa, em qualquer número dela, e só acaba com um consentimento dado de propósito depois (origem `manual` ou `webhook`; o automático, `sistema` ou `importacao`, não conta) (`app/repositories/mensageria.py::buscar_optin_status`, item 25.2 do painel "Backlog QiON", decisão de Augusto de 16/12/2026). Esse consentimento vale para o número em que foi dado e para número ainda sem registro: o número que ficou gravado como revogado só volta com um consentimento dado nele (item 25.18). Revogar sem nenhum registro anterior do número grava a revogação. A mensagem ainda `pendente` para o número antigo passa para o novo na mesma transação, em toda troca de telefone (pessoa, paciente, perfil, conversa e mesclagem; `app/whatsapp/fila_telefone.py`); telefone apagado cancela a pendente com o motivo. Ficam com o número de antes a resposta na janela de 24 horas (`mensagem_resposta`), a que já está em `processando` e a que foi digitada para outro número (item 25.2 do painel "Backlog QiON", decisão de Augusto de 16/12/2026). O telefone não é único (mãe e filho, casal): os detalhes da pessoa e do paciente avisam “Este número também está em: …”, sem bloquear, e a conversa de uma pessoa mostra “Este número também é de: …” com o botão para abrir a conversa de cada uma (`app/repositories/pessoas.py::listar_outras_pessoas_com_numero`, pelas mesmas variantes do número). A mensagem recebida continua indo para a pessoa de menor id com o número (`app/repositories/pessoas.py::buscar_id_por_numero`), e o histórico de cada pessoa também mostra as recebidas do número (item 3.24).
- Telefone de usuário e aviso nas outras telas (itens 3.30 e 3.31, decisão de Augusto de 31/10/2026): o telefone de usuário segue a mesma regra de consentimento do cadastro de pessoa — o primeiro acesso e o aceite de convite registram o consentimento do número com origem `sistema`, e trocar ou incluir o telefone no perfil registra o do número novo sem desfazer revogação (`app/whatsapp/optin_manager.py::registrar_optin_numero_novo`, a mesma função da edição de pessoa e de paciente). O aviso “Este número também está em: …” (`ui.aviso_numero_compartilhado`) aparece também nas listas de pessoas e de pacientes, nos responsáveis do paciente (sem citar o próprio paciente), no perfil clínico e nos detalhes do agendamento (`app/repositories/pessoas.py::anexar_outras_pessoas_com_numero` nas listas, uma consulta por página); não aparece ao profissional, que também não usa o chat.
- Quem chega sem número (`app/whatsapp/webhook_handler.py`, item 3.25): quem usa nome de usuário no WhatsApp pode escrever sem que a Meta mande o número (`from` e `wa_id` ausentes) quando a clínica não falou com aquele número nos últimos 30 dias e ele não está na agenda de contatos da conta; vem só o BSUID (`messages[].from_user_id`, com `contacts[].user_id` de reserva), formato `<país>.<até 128 letras e números>` (documentação oficial da Meta, "Business-scoped user IDs", consultada em 30/10/2026). O webhook grava o BSUID em `wapp_mensagens_recebidas.bsuid` (migration 077) sempre, também quando o número vem, e liga o nome do perfil pelo `user_id` quando não há número. Sem número, a mensagem fica com `de_numero` vazio e a conversa do chat é separada pela chave `u:<BSUID>` (`app/repositories/mensageria.py::_EVENTOS_CONVERSA_SQL`), aberta por `POST /mensageria/chat/conversa` com o `bsuid` no corpo do pedido; o chat mostra "~nome" com "Sem número" e não oferece "Nova mensagem" nem "Cadastrar paciente" (a lista de Mensagens Recebidas também não oferece "Responder" nem "Cadastrar paciente"). As mensagens recebidas sem número antes da migration 077 ficam sem BSUID.
- Resposta pelo BSUID e pedido do número (item 3.28, migration 097): na conversa sem número, com a janela de 24 horas aberta (a última mensagem da pessoa na conversa sem número, fora os avisos `system`, tem menos de 24 h; a conferência olha só as recebidas sem número, as mesmas do histórico, e o BSUID de quem escreveu com número não abre a resposta sem número, item 3.64), a resposta entra na `mensagem_fila` sem pessoa e sem número, com `bsuid_destino`, e o despachante envia com `recipient` no lugar de `to`; o botão "Pedir o número" enfileira a mensagem interativa `request_contact_info` (`pede_numero = 1`), sem modelo nem finalidade nova. Fora da janela não há resposta nem modelo: espera a pessoa escrever de novo. Quando a pessoa toca o botão, a Meta manda uma mensagem `contacts` com `origin` `contact_request`; o webhook grava o número em `wapp_mensagens_recebidas.numero_compartilhado` e a conversa sem número mostra o número com "Salvar contato", "Vincular a cadastro existente" e "Abrir a conversa pelo número" (as duas conversas seguem separadas). O aviso `user_changed_user_id` troca o BSUID antigo (`system.previous_user_id`) pelo novo (`system.user_id`) nas recebidas, nas pendentes da fila e nas respostas já enviadas pelo BSUID (sem pessoa e sem número; item 3.63), para a conversa sem número não se dividir em duas, com o registro `bsuid_trocado` na auditoria do WhatsApp (contagem à parte em `respostas_sem_numero`); as mensagens enviadas pelo número mantêm o BSUID antigo, que só registra o aviso de entrega; `user_changed_number` fica só como aviso na conversa. Os avisos `system` não abrem a janela de 24 h. Na lista de Mensagens Recebidas, a mensagem sem número dentro da janela mostra "Abrir o Chat", que leva ao Chat, onde fica a conversa sem número com a resposta (item 3.66), e o aviso `system` não mostra "Responder" (item 3.65). O `recipient_user_id` dos avisos de entrega fica em `mensagem_fila.bsuid_destino` e o aceite de documento grava o BSUID em `documento_aceites.bsuid`. Premissas na documentação oficial da Meta ("Business-scoped user IDs" e "System messages webhook reference", consultadas em 12/12/2026): `to` vence quando vêm `to` e `recipient`; os modelos de Autenticação não vão para BSUID (erro 131062); o aviso `system` não traz `contacts` e o `user_changed_user_id` não traz número; `recipient_user_id` vem sempre, menos no `failed` de envio por número.
- Entrega e leitura (`webhook_handler._processar_status`): os avisos `delivered`, `read` e `failed` do campo `messages` do webhook gravam `mensagem_fila.entregue_em` e `lido_em` (migration 072) com o horário do aviso (UTC), só em mensagem `enviado` e sem voltar atrás; `read` sem `delivered` grava os dois (documentação oficial da Meta "Status messages webhook reference", consultada em 23/10/2026: mensagem lida na tela do chat chega como entregue e lida ao mesmo tempo); `failed` antes da entrega muda a mensagem para `falhou` com o código e o título do erro da Meta. As telas mostram "Entregue" e "Lida" no lugar de "Enviado" (`partials/_macros/ui.html::status_mensagem`) (item 3.1, W7).
- Não lidas no chat: `wapp_mensagens_recebidas.lida_em` (migration 073; as recebidas antes dela contam como lidas). Abrir a conversa (`POST /mensageria/chat/conversa`, item 3.45) marca as recebidas dela como lidas e responde com `HX-Trigger: chatLido`, que atualiza a lista; a lista mostra o número de não lidas de cada conversa; o painel aberto só se atualiza sozinho com o drawer visível, para não marcar como lida uma conversa que ninguém está vendo (item 3.2, W8). O aviso `system` do WhatsApp conta como não lida de propósito (decisão do item 3.65): a clínica precisa ver, por exemplo, a troca de número; abrir a conversa o marca como lido junto com as outras.
- Confirmação de leitura na Meta (item 3.16, decisão de Augusto de 30/10/2026): quando abrir a conversa marca recebidas como lidas, o QiON também marca como lida na Meta a última delas (`app/whatsapp/api_client.py::marcar_como_lida`, `POST /{PHONE_NUMBER_ID}/messages` com `status: read` e o `wamid`), e a pessoa vê a confirmação de leitura no WhatsApp. Pela documentação oficial da Meta ("Mark messages as read", consultada em 30/10/2026), marcar uma mensagem marca também as anteriores da conversa, e só vale para recebidas há até 30 dias; por isso o QiON só envia o `wamid` da última não lida recebida nesse prazo, fora os avisos `system`, que não são mensagem da pessoa (item 3.65) (`app/repositories/mensageria.py::buscar_wamid_ultima_nao_lida` e `buscar_wamid_ultima_nao_lida_sem_numero`; vale também para quem chega sem número). A chamada roda depois da resposta (`BackgroundTasks` em `POST /mensageria/chat/conversa`), só com o WhatsApp configurado, e uma falha da Meta só vai para o log: a conversa abre e fica lida no QiON do mesmo jeito. Se a pessoa desligou a confirmação de leitura no WhatsApp, ela pode não ver os tiques azuis (comportamento do aplicativo, não descrito nessa página da Meta).
- Contador global: `GET /mensageria/chat/nao-lidas` (administrador e colaborador) alimenta o número no botão WhatsApp do menu (`base.html`), ao carregar a página, a cada 60 s com a aba visível e no evento `chatLido`; o `sw.js` não guarda essa resposta em cache (item 3.3, W9).
- O que o chat mostra das mensagens enviadas (item 3.41, achado de uso de 21/11/2026): a lista de conversas, a contagem, a prévia e o histórico do chat só mostram a mensagem enviada que já saiu para envio (`app/repositories/mensageria.py::_ENVIADA_VISIVEL_NO_CHAT_SQL`, filtro aplicado no SQL antes do limite de 50 do histórico): `enviado` e `falhou`; `pendente` ou `processando` cuja hora de envio (`agendado_para`, na hora local, como no despachante) já chegou ou que já teve tentativa (nova tentativa depois de uma falha); e `cancelado` pelo despachante porque o número não está no WhatsApp, que sempre vem de uma tentativa (desde o item 19.192, com `cancelado_em`). Somem do chat o lembrete e qualquer mensagem agendada para o futuro que ainda não teve tentativa, e o que foi cancelado antes da primeira tentativa, pela fila, ao desmarcar o agendamento, na sincronização dos modelos, quando o modelo é desvinculado, ou pelo despachante, sem consentimento ou com o atendimento que não vale mais (com `cancelado_em` e `tentativas = 0`; itens 4.20, 19.177 e 25.2); a cancelada por esses caminhos depois de uma tentativa que falhou continua no chat, porque já tentou sair (item 3.69). O histórico segue a hora de envio (`COALESCE(enviado_em, criado_em)`), a mesma da bolha. A fila (`/mensageria/fila`) continua com todas as mensagens.

---

## 8. Notas e pendências registradas

- **Divergência §4.7 × webhook (`confirmacao_agendamento`):** ver nota em 6.1.
- **`enviar_convite` (resolvido):** rótulo alinhado para "E-mail do convidado" e `botao_url` repassado no service (`prompt_correcao_enviar_convite_whatsapp.md`). Ver nota em 6.8.
- **Categoria `AUTHENTICATION` para senha (resolvido):** `enviar_nova_senha` / `recuperar_senha` foram reclassificados pela Meta e redesenhados para código de verificação de 6 dígitos — ver 6.6/6.7 (Resolvido).
- **`envio_cobranca` — botão CTA:** o comentário em `app/whatsapp/finalidades.py` menciona o `hosted_checkout_url` como sufixo; a implementação real (`pagamentos_cobranca.py`) usa um token de redirecionamento próprio do QiON (`/pagamentos/r/<token>`). Ajuste de comentário — fora do escopo desta especificação.
- **Nome histórico:** `especificacao_mensageria_tipos_mensagem.md:3` cita um rascunho `mensageria_templates_whatsApp.md` como documento substituído — arquivo inexistente em `docs/` hoje (rascunho anterior à convenção `especificacao_*.md`, provavelmente já removido). Registrado aqui apenas como desambiguação de nomes; nenhuma ação.
