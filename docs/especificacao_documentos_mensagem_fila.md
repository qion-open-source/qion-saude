# Implementação de envio de documentos via WhatsApp Business

---

## Contexto

Você está trabalhando no sistema **QiON**, uma aplicação de gestão clínica monousuário (FastAPI + SQLite + HTMX). A arquitetura segue o padrão **Router → Service → Repository**, com templates Jinja2 e partials HTMX.

O módulo de **WhatsApp Business** já possui infraestrutura de fila (`mensagem_fila`), dispatcher assíncrono, rate limiting e integração com a Meta Cloud API (upload de mídia incluso). O objetivo agora é permitir que documentos finalizados ou assinados digitalmente sejam enviados como anexos via WhatsApp, utilizando templates pré-cadastrados.

---

## Objetivo Geral

Implementar a funcionalidade de **"Enviar mensagem"** na página de visualização de um documento (`/documentos/{id}`), que:

1. Exibe um botão de ação conforme o status do documento.
2. Abre um modal para configurar o envio:
   - Seleção do arquivo anexo (dependendo do status).
   - Escolha de um template de mensagem do WhatsApp (tabela `whatsapp_templates`). Para simplicar, o ideal é definir um template default a ser utilizado para eliminar a necessidade dessa escolha.
   - Data/hora de envio (imediato ou programado).
3. Enfileira a mensagem na tabela `mensagem_fila` com os parâmetros adequados, incluindo o `media_id` do arquivo (obtido via upload para a Meta) ou o caminho/identificador para que o dispatcher faça o upload no momento do envio (decida a melhor abordagem).
4. O dispatcher existente (`app/whatsapp/dispatcher.py`) deve ser estendido para suportar o envio de mensagens com anexos, utilizando o template selecionado e os parâmetros personalizados.

---

## Requisitos Funcionais

### 1. Botão "Enviar mensagem"

- **Visível apenas quando:**
  - `documento.status` for `finalizado` ou `assinado`.
- **Indisponível (oculto ou desabilitado) para:**
  - `rascunho` e `cancelado`.
- O botão deve estar posicionado ao lado dos demais botões de ação no cabeçalho da página (`ui.page_header`), com o label **"Enviar mensagem"**  usando `btn-primary`.

### 2. Modal de configuração de envio

Ao clicar no botão, um modal (`modal-overlay`) deve ser aberto com os seguintes campos:

#### a) **Arquivo anexo** (seleção obrigatória)

- **Para status = `finalizado`:**
  - Campo **desabilitado** (apenas exibição) mostrando o nome do arquivo do PDF sem assinatura digital (tipo `impressao` na tabela `documentos_arquivos`).
  - *Label:* "Assinado QiON". Usar Texto de Apoio discreto: "PDF sem assinatura digital".

- **Para status = `assinado`:**
  - Campo do tipo **radio**, permitindo escolher **apenas um** arquivo entre:
    1. **"Assinado QiON"** → arquivo com tipo = `impressao` (Usar Texto de Apoio discreto: "PDF sem assinatura digital").
    2. **"Assinado ICP-Brasil"** → arquivo com tipo = `assinado_icp` (Usar Texto de Apoio discreto: "PDF com assinatura digital").
  - *Label do grupo:* "Selecione o arquivo a ser enviado".
  - Caso algum dos tipos não exista para o documento, o respectivo radio deve ser desabilitado com uma nota "Arquivo não disponível".

- **Em ambos os casos:**
  - O campo deve armazenar internamente o `id` do registro em `documentos_arquivos` que será usado para recuperar o arquivo.

#### b) **Template de mensagem** (obrigatório)

- *Label:* "Template do WhatsApp".
- *Componente:* `<select>` populado com os templates ativos da tabela `wapp_templates` (considere apenas os templates com status = `APROVADO` – coluna `status` – ou aqueles que estejam disponíveis para uso). Exiba o `nome` do template.
- Caso não haja templates cadastrados, exiba uma mensagem de aviso e desabilite o envio até que um template seja criado.
- O ideal é definir e usar um template default para eliminar a necessidade dessa escolha (decida a melhor abordagem).

#### c) **Data e hora de envio**

- *Label:* "Data e hora de envio".
- *Componente:* `<input type="datetime-local">` com valor padrão **agora** (data/hora atual no fuso horário do servidor, ou UTC – mantenha consistência com o que já é usado no sistema).
- O usuário pode alterar para uma data futura (envio programado).
- **Regra (item 24.124):** data e hora vazias, iguais ou anteriores ao momento do clique valem como envio imediato, com a hora da submissão; só a data futura fica programada. A regra é do servidor (`hora_do_envio` em `app/services/mensageria.py`) e vale também para a fila de mensagens (nova mensagem e editar); a tela não recusa hora passada.

#### d) **Parâmetros do template** (opcional, dependendo do template)

- O sistema deve identificar quais parâmetros o template selecionado exige (campo `template_params` ou similar na tabela `whatsapp_templates`? – verificar schema). 
- Para simplificar, a princípio pode-se pré-definir os parâmetros com valores do documento e da pessoa associada, sem exibir campos adicionais no modal. Exemplo:
  - `{{nome_pessoa}}` → `documento.pessoa_nome`
  - `{{titulo_documento}}` → `documento.titulo`
  - `{{numero_documento}}` → `documento.numero_documento`
  - `{{link_documento}}` → URL pública do documento (decida a melhor abordagem). 
- O template exige parâmetros mapeáveis, a implementação pode permitir que o usuário digite texto livre de acordo com as regras da Meta. Preencher automaticamente com os campos disponíveis e registrar um `JSON` de `template_params` na fila. O dispatcher deve substituir os placeholders no corpo da mensagem (se o template for do tipo "texto" com placeholders). Verifique como o dispatcher atual lida com templates.

#### e) **Botões de ação**

- "Cancelar" → fecha o modal sem ação.
- "Enviar" → valida os campos, enfileira a mensagem e fecha o modal, exibindo "Mensagem enviada com sucesso." no envio imediato ou "Mensagem programada com sucesso." no envio programado (a resposta traz `programada`).

---

### 3. Enfileiramento da mensagem

A mensagem deve ser inserida na tabela `mensagem_fila` com os seguintes campos preenchidos:

- `pessoa_id` = id da pessoa para quem a mensagem será enviada (a mesma pessoa do documento).
- `tipo` = `template` (ou outro tipo – verificar constante usada no sistema).
- `numero_destino` = número de telefone da pessoa associada ao documento. **Atenção:** O número deve estar no formato internacional (ex.: `5511999999999`) – aplicar normalização.
- `template_nome` = nome do template selecionado.
- `template_params` = JSON com os parâmetros preenchidos (ex.: `{"nome": "João", "documento": "Laudo"}`).
- `agendado_para` = data/hora escolhida (se for agora, utilizar `agora()` de `app/utils.py`; ver `docs/padroes_canonicos.md` §13).
- `status` = `pendente`.
- `tentativas` = 0.
- `max_tentativas` = valor padrão (ex.: 5).
- `anexos` (ou usar `media_id`?) – **Decisão:** Para não modificar o schema existente, você pode adicionar uma coluna `anexo_referencia` (TEXT) para armazenar o `id` do `documentos_arquivos` ou um caminho. Ou, alternativamente, estender `template_params` para incluir `{"anexos": X}` (decida a melhor abordagem). Verifique se o dispatcher consegue interpretar. Se for necessário, proponha uma migration para adicionar `anexo_tipo` e `anexo_id` na `mensagem_fila`.
- **Importante:** O dispatcher deve ser capaz de localizar o arquivo físico (caminho armazenado em `documentos_arquivos.caminho` – verificar schema atual) e realizar o upload para a Meta para obter o `media_id` antes de enviar a mensagem.

---

### 4. Estender o Dispatcher

- O dispatcher atual (`app/whatsapp/dispatcher.py`) já possui lógica para enviar mensagens de texto e templates. Adicione suporte a anexos:
  - Ao processar um item da fila, verifique se existe referência a um anexo (via `template_params` ou campo específico: `anexos`?).
  - Se houver, faça o upload do arquivo para a Meta WhatsApp API (endpoint `/media`) e obtenha o `media_id`.
  - Utilize o `media_id` na chamada de envio de mensagem (template com componente de mídia, ou mensagem de mídia separada – siga a documentação da Meta para envio de mídia com template).
  - Atualize o status da fila conforme sucesso/erro.

- **Tratamento de erros:** Se o upload falhar, registre o erro e re-tente conforme a política de retry existente.

---

### 5. Feedback ao usuário

- Após enfileirar, o usuário deve receber um *toast* ou *alert* de sucesso.
- Se houver erro (ex.: número de telefone inválido, template não encontrado, etc.), exibir mensagem de erro clara.

---

### 6. Integração com a página de visualização

- A página `visualizar.html` (router `documentos`) deve ser atualizada para incluir o botão e o modal.
- O modal deve ser incluído em um partial separado (para manter organização).

---

## Especificações Técnicas

### Rotas a serem criadas/modificadas

- **GET** `/documentos/{id}` – já existe; apenas adicionar o botão condicional.
- **POST** `/documentos/{id}/enviar-whatsapp` – nova rota que recebe os dados do modal (arquivo_id, template_nome, agendado_para) e enfileira a mensagem.
  - Deve validar permissões (status do documento).
  - Deve buscar o documento, a pessoa e o arquivo.
  - Deve construir os parâmetros do template.
  - Deve inserir na `mensagem_fila`.

### Schemas

- Criar schema Pydantic para requisição: `EnvioWhatsAppRequest` com campos:
  - `documento_id: int`
  - `arquivo_id: int`
  - `template_nome: str`
  - `agendado_para: datetime` (opcional, default = now)
- Schema de resposta pode ser um simples `{"ok": bool, "mensagem": str}`.

### Services

- **`DocumentoService`**: deve ter método `obter_arquivo_para_envio(documento_id, arquivo_id)` que retorna o caminho do arquivo e o tipo.
- **`WhatsAppService`** (ou similar): deve ter método `enfileirar_mensagem_com_anexo(documento_id, arquivo_id, template_nome, agendado_para)` que:
  - Busca o documento e a pessoa.
  - Valida se o documento está em status permitido.
  - Verifica se o arquivo existe.
  - Prepara os parâmetros do template (ex.: nome da pessoa, título do documento).
  - Insere na fila.
  - Retorna o ID da fila.

### Repository

- **`DocumentoRepository`**: adicionar método para buscar documento com pessoa e arquivos anexos.
- **`MensagemFilaRepository`**: já deve existir; usar para inserir.

### Templates/HTML

- **`visualizar.html`**: adicionar o botão e o modal (ou incluir via `{% include %}`).
- **Modal**: utilizar a estrutura existente de modais (`modal-overlay`, `modal-box`).

### JavaScript

- Adicionar lógica no `documentos.js` (ou criar um específico) para:
  - Abrir/fechar modal.
  - Preencher dinamicamente os campos de arquivo conforme o status (usando dados do documento injetados no HTML, ou via requisição AJAX).
  - Enviar o formulário via HTMX ou fetch (recomenda-se HTMX para manter consistência, com `hx-post`).
  - Validar data/hora.
  - Exibir feedback.

### Validações

- O número de telefone deve estar presente e ser válido (formato internacional).
- O template deve existir e estar ativo.
- O arquivo selecionado deve pertencer ao documento e ser de um tipo permitido.
- Data de envio vazia, igual ou anterior ao momento do envio vira envio imediato (item 24.124).

---

## Considerações sobre a Tabela `documentos_arquivos`

Suponha que a tabela tenha, no mínimo, as colunas:

- `id` (INTEGER PRIMARY KEY)
- `documento_id` (INTEGER REFERENCES documentos(id))
- `tipo` (TEXT) – valores: `impressao`, `assinado_icp`
- `caminho` (TEXT) – caminho absoluto ou relativo para o arquivo PDF no sistema de arquivos.
- `hash` (TEXT) – hash do arquivo (?). Validar objetivo do campo.
- `criado_em` (DATETIME)

Ajuste a implementação conforme o schema real (verifique migrations).

---

## Extensões Futuras (não obrigatórias agora)

- Permitir que o usuário edite os parâmetros do template manualmente.
- Histórico de envios.
- Opção de reenvio.

---

## Critérios de Aceitação

1. O botão "Enviar mensagem" aparece apenas para documentos com status `finalizado` ou `assinado`.
2. O modal exibe corretamente as opções de arquivo conforme o status.
3. A seleção do template é obrigatória e só lista templates ativos.
4. O envio programado é respeitado (data futura).
5. Após o envio, a mensagem é inserida na fila com todos os dados necessários.
6. O dispatcher processa a fila e envia a mensagem com o anexo corretamente (teste manual ou com mock a ser realizado posteriormente).
7. O usuário recebe feedback visual adequado.
8. O código segue os padrões do projeto (verificadores de conformidade passam).
9. Nenhuma regressão nas funcionalidades existentes.

---

## Orientações Adicionais

- Utilize os serviços e repositórios existentes sempre que possível.
- Para a integração com o WhatsApp, consulte o módulo `app/whatsapp/` e reutilize funções de envio, rate limiting, etc.
- Mantenha a arquitetura limpa: routers chamam services, services usam repositories.
- Escreva testes unitários para os novos serviços e integração (se solicitado).
- Atualize a documentação interna se necessário.

---

## Perguntas a serem respondidas durante a implementação

1. Como a tabela `documentos_arquivos` armazena o arquivo (BLOB ou caminho)? Isso impacta o upload.
2. O dispatcher atual suporta envio de mídia? Se não, estenda-o.
3. Onde fica o mapping entre parâmetros do template e valores do documento? Pode ser fixo por enquanto.
4. Como lidar com templates que exigem parâmetros não disponíveis? Pode-se ignorar ou usar placeholders vazios.

---

**Nota:** Esta implementação faz parte do processo de implantação da integração com WhatsApp Business, mas não trata da integração em si (webhooks, opt-in, etc.). Foque apenas no fluxo de envio de documentos como anexos.