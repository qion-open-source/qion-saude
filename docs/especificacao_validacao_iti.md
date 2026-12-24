# Validação oficial no VALIDAR/ITI (validar.iti.gov.br)

Objetivo: descrever como um documento assinado digitalmente (ICP-Brasil) pelo QiON é validado
pelos três métodos oferecidos pelo serviço oficial do governo brasileiro
`https://validar.iti.gov.br` ("VALIDAR"), incluindo o protocolo próprio de QR Code documentado no
"Guia de Orientações aos Desenvolvedores" do ITI (`https://validar.iti.gov.br/guia-desenvolvedor.html`,
Capítulo IV — "Parâmetros para Geração de QR Codes").

## 1. Os três métodos do VALIDAR

| Método | Como o QiON atende |
|---|---|
| **Escolher Arquivo** | Upload manual do PDF assinado baixado pelo usuário — não depende de nenhuma rota específica. |
| **Colar URL** | URL impressa em texto simples no documento, apontando para `GET /documentos/{id}/baixar-icp?hash=...` — devolve o PDF assinado diretamente (sem HTML). |
| **Ler QR Code** | Segundo QR Code impresso no documento, apontando para `GET /documentos/{id}/validar-qr?hash=...`. O VALIDAR lê o QR, acrescenta os parâmetros do protocolo (`_format`, `_secretCode`) e faz `GET` na URL resultante. |

O QR Code e o link originais (`/documentos/{id}/verificar`) continuam existindo, inalterados,
como página HTML de verificação de autenticidade para uso humano direto — eles não atendem "Colar
URL" nem "Ler QR Code" porque o VALIDAR não extrai assinatura digital de uma página HTML.

## 2. Contrato da rota `GET /{documento_id}/validar-qr`

Parâmetros de query:

| Parâmetro | Origem | Descrição |
|---|---|---|
| `hash` | Impresso no QR/link | Confere com `documentos.hash_assinatura` (mesmo hash usado em `/verificar` e `/baixar-icp`). |
| `_format` | Acrescentado pelo VALIDAR | Quando igual a `application/validador-iti+json`, ativa o contrato do protocolo ITI. |
| `_secretCode` | Digitado pelo usuário no VALIDAR | Confere com `documentos.codigo_verificacao_qr`. |

O cliente real do VALIDAR não faz percent-encoding do `+` em `_format` — em query string, um `+` cru é decodificado como espaço (`application/x-www-form-urlencoded`), então o valor chega ao QiON como `"application/validador-iti json"`. A comparação normaliza espaço de volta para `+` antes de comparar (`formato.replace(" ", "+")`), tolerando tanto a forma cru quanto a devidamente escapada (`%2B`).

### Branch com `_format=application/validador-iti+json` (leitura pelo VALIDAR)

- `_secretCode` correto → `200`, corpo:
  ```json
  {
    "version": "1.0.0",
    "prescription": {
      "signatureFiles": [
        { "url": "https://.../documentos/{id}/baixar-icp?hash=..." }
      ]
    }
  }
  ```
- `_secretCode` ausente ou incorreto → `401 Not Authorized`.
- Documento inexistente ou cancelado → `404 Not Found`.

### Branch sem `_format` (D4 — tolerância adicional, não é um método novo)

Espelha `/baixar-icp`: valida `hash` e devolve o PDF assinado diretamente (`FileResponse`).
Cobre o caso de alguém colar a URL do segundo QR Code em "Colar URL" ou ler o QR com um leitor
genérico de celular em vez do leitor do próprio VALIDAR. `404` genérico para documento/hash
inválidos; `409` para documento cancelado (mesmo comportamento de `/baixar-icp` — diferente do
branch ITI, ver §3).

## 3. Exceção documentada de anti-enumeração (D2)

O padrão canônico do QiON (`/verificar`, `/baixar-icp` e o branch sem `_format` de `/validar-qr`)
sempre responde `404` genérico tanto para "documento não existe" quanto para "hash/código
incorreto", para impedir enumeração de IDs por tentativa e erro.

O protocolo do ITI exige o oposto **apenas no branch `_format=application/validador-iti+json`**:
`401` quando o `_secretCode` está incorreto (documento existe) e `404` apenas quando o documento
não existe. Essa distinção é exigida pelo consumidor externo (VALIDAR) e não pode ser contornada
sem quebrar a compatibilidade — é aceita como exceção restrita a esse único branch.

Documentos com `status='cancelado'` são tratados como `404` nas duas branches de `/validar-qr`
(com e sem `_format`), para não introduzir um terceiro código de status fora do que o protocolo do
ITI define.

## 4. Ciclo de vida de `codigo_verificacao_qr`

Campo dedicado (`documentos.codigo_verificacao_qr`, migration 060), independente de
`hash_assinatura`:

- **Nasce** em `services/documentos.py::finalizar`, no mesmo instante e na mesma transação em que
  `hash_assinatura` é gerado. 8 caracteres, alfabeto `string.ascii_uppercase + string.digits`
  (`secrets.choice`) — curto e sem ambiguidade de digitação, ao contrário do hash SHA-256 de 64
  caracteres hex (impraticável de digitar manualmente na tela do VALIDAR).
- **É zerado** junto com `hash_assinatura` em `limpar_assinatura` (reabertura) e `cancelar`.
- Serve **exclusivamente** como `_secretCode` do protocolo ITI — nunca é usado como substituto de
  `hash_assinatura` em nenhuma rota.
- É público por design (impresso no documento, ao lado do segundo QR Code), mas não deve vazar em
  logs de outros documentos nem em endpoints não relacionados.

## 5. Onde cada peça é impressa no PDF

Ver `docs/papelaria_documentos.md` para o layout geral do documento. O bloco de
validação ITI (URL de texto para `/baixar-icp` + segundo QR Code + código dedicado) é impresso
logo abaixo do bloco original de QR/hash (`/verificar`), reutilizando as classes CSS
`.ass-integridade` e `.ass-qr` do `pdf.css` — sem CSS novo.

## 6. CORS — leitura do QR Code pelo navegador do VALIDAR

O Capítulo III do Guia de Orientações aos Desenvolvedores do ITI descreve que a leitura do QR Code
é feita **a partir do próprio site do VALIDAR**: a câmera é acessada e o `GET` com
`_format=application/validador-iti+json&_secretCode=...` é disparado por JavaScript rodando no
navegador do usuário, na origem `https://validar.iti.gov.br`, contra a URL de terceiros (o QiON)
encontrada no QR Code — uma requisição cross-origin sujeita a CORS.

Sem o cabeçalho `Access-Control-Allow-Origin` na resposta, o navegador bloqueia a leitura do
corpo/status pela página do VALIDAR mesmo quando o backend responde corretamente — o `fetch()` do
lado do VALIDAR falha genericamente e a interface exibe o aviso "Utilize um QR Code compatível",
sem indicar CORS como causa. Diagnóstico completo e evidência empírica (`curl` com `Origin`,
documento `id=13` em produção): `docs/archive/prompt_fix_validar_qr_cors.md`.

`app/main.py` registra `CORSMiddleware` (Starlette/FastAPI) com `allow_origin_regex` restrito a
três origens — as únicas que o leitor de QR Code do próprio ITI usa:

| Origem | Ambiente |
|---|---|
| `https://validar.iti.gov.br` | Produção — único usado por pacientes/usuários finais |
| `https://h-validar.iti.gov.br` | Homologação |
| `https://validar.teste.iti.br` | Teste |

`allow_credentials=False` (nenhum cookie de sessão é exposto a essas origens) e
`allow_methods=["GET"]` — o middleware é transversal a todo o app, mas só adiciona o cabeçalho
quando a origem da requisição confere com a allowlist; nenhuma outra rota muda de comportamento
(status, corpo ou cabeçalhos) por causa dele. `/verificar` e `/baixar-icp` não dependem de CORS
para funcionar — não são acessados via `fetch()` cross-origin pelo VALIDAR.
