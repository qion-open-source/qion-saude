# Sistema QiON

## Módulo de Documentos Filtrado

### Especificação 

**Contexto:** O sistema QiON possui um **Módulo de Documentos** que permite criar, editar, imprimir (PDF padrão QiON), assinar digitalmente (PDF padrão ICP-Brasil) e enviar documentos via WhatsApp. Esses documentos são sempre vinculados a uma **Pessoa** como destinatária.

Por outro lado, o sistema possui o **Módulo de Atendimentos**, onde os Pacientes (registros da tabela `pacientes` vinculados à tabela `pessoas`) são cadastrados, agendados e atendidos. Regra de negócio: todo paciente é, obrigatoriamente, uma pessoa.

**Objetivo:** Incluir um botão chamado **"Documentos"** nos cabeçalhos de duas telas do sistema para permitir o acesso direto ao Módulo de Documentos, já contextualizado e filtrado para a pessoa do paciente em questão.

**Aplicações/Telas Alvo:**

* **Detalhes do Agendamento:** Rota `atendimento/{id}` | Template: `app/templates/atendimento/agendamentos/detalhes.html`
* **Ficha do Paciente:** Rota `pacientes/{id}` | Template: `app/templates/pacientes/detalhes.html`

---

### Requisitos Funcionais

#### 1. Comportamento da Listagem Filtrada

Ao clicar no botão "Documentos", o usuário deve ser direcionado para uma listagem de documentos filtrada pelo ID da pessoa do paciente (`pacientes.pessoa_id`). Por se tratar de uma visão exclusiva de uma única pessoa, as diferenças em relação à listagem geral (`documentos/`) são:

* O nome da pessoa (paciente) deve ser exibido em destaque no cabeçalho da página.
* A coluna **"Pessoa"** deve ser ocultada da tabela/lista.
* O campo de busca global não deve filtrar por nome da pessoa (já que a lista é exclusiva), mas deve continuar funcionando normalmente para os demais campos.
* *Nota:* Todas as outras funcionalidades e ações da listagem padrão devem ser preservadas.

#### 2. Fluxo de Criação (Primeiro Documento)

Se não houver nenhum documento cadastrado para a pessoa do paciente, o sistema deve redirecionar o usuário diretamente para o formulário de inclusão de novo documento, pulando a listagem vazia.

#### 3. Regras do Formulário de Inclusão/Edição

Ao carregar o formulário a partir deste fluxo contextualizado, o campo "Pessoa" do documento deve ser preenchido automaticamente com a pessoa do paciente.

* O campo de seleção da pessoa deve ser ocultado ou ficar desabilitado para o usuário.
* Caso o campo seja ocultado, o nome da pessoa/paciente deve ser apresentado de forma clara no cabeçalho do formulário.

#### 4. Controle de Fluxo e Navegação (Retorno)

Após concluir uma ação, o sistema deve saber para onde retornar o usuário (se para a listagem específica do paciente ou para a listagem geral de `documentos/`). O fluxo de retorno deve ser tratado nas seguintes rotas:

* `documentos/novo`
* `documentos/{id}/editar`
* `documentos/{id}/finalizar`
* `documentos/{id}` (Visualização)

#### 5. Permissões por papel (revisão de 12/11/2026)

Regra definida por Augusto na planilha de controle de permissões do módulo Documentos, depois dos testes com usuários reais. "Todos" = qualquer documento; "o próprio" = só quando o usuário conectado é o profissional responsável pelo documento (`documentos.usuario_id`), qualquer que seja o papel.

| Rota | Botão ou campo | profissional | colaborador | administrador |
|---|---|---|---|---|
| `documentos/` | Novo documento | todos | todos | todos |
| `documentos/novo` | Voltar, Salvar | todos | todos | todos |
| `documentos/novo` | Profissional responsável | o próprio | todos | todos |
| `documentos/{id}/editar` | Voltar | todos | todos | todos |
| `documentos/{id}/editar` | Salvar | o próprio | todos | todos |
| `documentos/{id}/editar` | Finalizar | o próprio | o próprio | o próprio |
| `documentos/{id}/finalizar` | Voltar | todos | todos | todos |
| `documentos/{id}/finalizar` | Editar | o próprio | todos | todos |
| `documentos/{id}/finalizar` | Remover | o próprio | o próprio | todos |
| `documentos/{id}/finalizar` | Finalizar | o próprio | o próprio | o próprio |
| `documentos/{id}` (finalizado) | Voltar | todos | todos | todos |
| `documentos/{id}` (finalizado) | Reabrir | o próprio | o próprio | todos |
| `documentos/{id}` (finalizado) | Assinar com ICP-Brasil | o próprio | o próprio | o próprio |
| `documentos/{id}` (finalizado) | Enviar via WhatsApp | o próprio | todos | todos |
| `documentos/{id}` (finalizado) | Cancelar | o próprio | o próprio | todos |
| `documentos/{id}` (finalizado) | Imprimir | o próprio | todos | todos |
| `documentos/{id}` (assinado) | Voltar | todos | todos | todos |
| `documentos/{id}` (assinado) | Ver PDF assinado (ICP-Brasil) | o próprio | todos | todos |
| `documentos/{id}` (assinado) | Verificar | o próprio | todos | todos |
| `documentos/{id}` (assinado) | Enviar via WhatsApp | o próprio | todos | todos |
| `documentos/{id}` (assinado) | Cancelar | o próprio | o próprio | todos |
| `documentos/{id}` (assinado) | Imprimir | o próprio | todos | todos |

Na lista `documentos/` o profissional só vê os próprios documentos, por isso "todos" e "o próprio" são a mesma coisa para ele nessa lista.

**Leitura pelo Perfil Clínico (revisão de 12/11/2026, achado 13).** Quem abre o Perfil Clínico de um paciente vê todos os dados dele, qualquer que seja o papel. Para o profissional, abrir o Perfil Clínico exige ao menos um agendamento próprio com o paciente (`_acesso_permitido` em `app/routers/pacientes.py`). Com isso ele também abre, em documento de outro profissional desse paciente, a tela `documentos/{id}` só para leitura (sem Editar, Reabrir, Cancelar, Remover, Assinar com ICP-Brasil e Enviar via WhatsApp), o PDF (`documentos/{id}/imprimir`) e o PDF assinado (`documentos/{id}/download-icp`). A regra fica em `pode_ler_documento` (`app/services/documentos.py`). As ações da tabela acima não mudam.

Pontos que a planilha não lista, decididos pela mesma regra:

* No rascunho, `documentos/{id}` mostra os mesmos botões de `documentos/{id}/finalizar` (Editar, Remover e Finalizar).
* Na edição, o campo "Profissional responsável" continua só para leitura: quem edita não troca o responsável, e o documento fica em rascunho até o responsável finalizar e assinar.
* Na lista, quem pode editar e não é o responsável vê "Editar" e "Ver"; só o responsável vê "Finalizar".

Para que serve: colaborador e administrador preparam documentos para qualquer profissional; o administrador trata documentos pendentes de profissionais que saíram da clínica (remove o rascunho, reabre ou cancela o finalizado), sem nunca finalizar nem assinar pelo responsável.

**Decisão revogada.** Até 12/11/2026, editar, reabrir e enviar pelo WhatsApp eram exclusivos do responsável, e o colaborador não abria `documentos/{id}/finalizar` de outro profissional (testes "edição de conteúdo é exclusiva do autor" e "reabrir não ganha exceção de papel"). Essa regra foi um erro de especificação e deixa de valer. O servidor e os botões seguem a tabela acima com as mesmas regras de `app/utils.py`: `eh_dono_ou_gestor` (responsável, colaborador ou administrador) para editar, salvar, abrir a finalização e enviar pelo WhatsApp; `eh_dono_ou_administrador` para reabrir, remover e cancelar; só o responsável para finalizar e assinar.

**Remover só o rascunho (nota de 20/12/2026, item 25.7 do painel "Backlog QiON — Sequenciamento", achado F4-04 da auditoria 360° da v1.83.3).** O servidor só remove documento em rascunho: finalizado, assinado e cancelado são recusados com "Só documento em rascunho pode ser removido", também em pedido feito direto, sem a tela. O documento cancelado já foi finalizado e pode ter sido assinado e entregue ao paciente; a linha, o PDF assinado e a auditoria ficam.

**Certificado vencido (nota de 20/12/2026, item 25.7, achado F4-03).** O certificado ICP-Brasil ativo conta como vencido a partir do dia da validade, a mesma regra da tela Certificado digital. Com ele vencido, o botão "Assinar com ICP-Brasil" some, o documento finalizado avisa o responsável e manda para Certificado digital, e o servidor recusa a assinatura antes de gerar o PDF (o pyHanko assina com certificado vencido, e o validador do ITI recusa o arquivo). A importação recusa certificado já vencido e mantém o certificado ativo anterior.
