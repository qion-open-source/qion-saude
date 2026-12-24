# Especificação Técnica: Identidade Multiusuário e RBAC no QiON

**Versão:** 1.0 — 2026-07-06 (base: QiON 1.24.5, migrations até 050)
**Documento complementar:** `docs/runbook_deploy_producao_beta.md` (motivador — beta com múltiplos profissionais no VPS DigitalOcean), `docs/especificacao_rotinas_importacao.md` (rotina de implantação impactada, §10 abaixo).
**Migration associada:** aplicada como `app/migrations/051_multiusuario_whatsapp.sql` (o rascunho original,
`docs/migration_051_rascunho_multiusuario.sql`, foi validado em SQLite real — constraints, backfill e FKs
testados — antes da cópia).

---

## 1. Objetivo

Estender `identity` para suportar múltiplos usuários por instância, mantendo o conceito central do QiON — **um consultório, múltiplos profissionais, um único conjunto de pacientes compartilhado**. Define três papéis (administrador/profissional/colaborador), regras de visibilidade de dados, guarda de rotas, seleção de usuário responsável em formulários, CRUD de usuários/profissionais, WhatsApp exclusivo do administrador e a revisão necessária na rotina de implantação de sistemas legados.

## 2. Arquivos de referência (leia primeiro)

- `app/migrations/001_identity.sql`, `014_identity_extensions.sql` — schema atual de `usuarios`.
- `app/routers/identity.py`, `app/services/identity.py`, `app/repositories/identity.py` — login, setup, sessão.
- `app/dependencies.py` — `get_current_user`, `_checar_setup_ou_login`.
- `app/templates/base.html` — menu lateral (grupos: Atendimento, Gestão, Cadastros, Modelos, Conta).
- `app/routers/pessoas_juridicas.py`, `app/routers/profissional.py`, `app/routers/mensageria.py`, `app/routers/documentos.py`, `app/routers/prontuarios.py`, `app/routers/atendimento.py`, `app/routers/pacientes.py`, `app/routers/servicos.py`, `app/routers/calendario.py`.
- `app/templates/identity/configuracoes.html` (linhas 34-40 e 62-65 — links para Empresas e WhatsApp).
- `app/migrations/034_profissional.sql`, `036_certificados_icp.sql`, `021_pessoas_juridicas.sql`/`045_multiplas_pessoas_juridicas.sql` — tabelas já escopadas por `usuario_id`.
- `scripts/implantacao.py`, `app/services/implantacao/` (13 módulos), `docs/especificacao_rotinas_importacao.md` §4.2.

## 3. Diagnóstico — estado atual já verificado

- `usuarios` (migration 001) não tem coluna de papel; qualquer linha tem acesso irrestrito a tudo que sua sessão alcançar.
- `/identity/setup` (`app/routers/identity.py:84-134`) só funciona com `contar_usuarios_ativos(conn) == 0` — não existe hoje nenhuma rota para criar um segundo usuário.
- `agendamentos`, `prontuarios`, `documentos`, `certificados_icp`, `pessoas_juridicas`, `profissional`, `usuario_horarios` **já** têm `usuario_id` e **já** são filtrados por ele nos repositórios (`repositories/agendamentos.py`, `prontuarios.py`, `documentos.py` — cláusula `usuario_id = ?` confirmada). `pessoas`, `pacientes`, `paciente_responsaveis`, `servicos`, `prontuario_modelos`, `documento_modelos`, `calendario`, `mensagem_fila` **não** têm `usuario_id` e não são filtradas — hoje são globais por padrão (não por decisão explícita, mas o efeito é o mesmo).
- `/documentos/modelos/*` vive no **mesmo** router que `/documentos/novo` (`app/routers/documentos.py`, 12 rotas prefixadas `/modelos`); o mesmo vale para `/prontuarios/modelos/*` dentro de `app/routers/prontuarios.py` (11 rotas). **Não há separação de router entre os dois** — a guarda de papel precisa ser aplicada rota a rota, não no `include_router`.
- `base.html` (linhas 39-160) tem 5 grupos de menu: Atendimento (`/agendamentos`, `/documentos`, `/mensageria/fila`), Gestão (`/dashboard`), Cadastros (`/pessoas`, `/pacientes`, `/pessoas-juridicas`, `/servicos`, `/calendario`), Modelos (`/prontuarios/modelos/`, `/documentos/modelos/`), Conta (`/identity/horarios`, `/identity/configuracoes`, `/identity/alterar-senha`). O item raiz `/atendimento` (Agenda) fica fora dos grupos.
- Rotas de criação relevantes para o item 3.5 da especificação complementar: `GET/POST /atendimento/novo` (`app/routers/atendimento.py:183,211`), `GET/POST /documentos/novo` (`app/routers/documentos.py:344,380`, template `documentos/editor.html`), `GET/POST /mensageria/fila/nova` (`app/routers/mensageria.py:113,143`, template `mensageria/fila/form.html`).
- `identity/configuracoes.html` já tem os dois pontos exatos a esconder: link "Gerenciar empresas"/"Cadastrar empresa" (linhas 34-40) e botão "Configurar WhatsApp" (linha 65).
- WhatsApp hoje é 100% `.env` global (`QUION_WAPP_TOKEN`, `WAPP_PHONE_ID` etc.) — não há tabela de configuração por usuário.
- `scripts/implantacao.py` hoje **remapeia toda FK de profissional/usuário legado para o único usuário QiON provisionado** (decisão já registrada em `especificacao_rotinas_importacao.md` §4.2, fundamentada no fato de o QiON ser mono-usuário) — essa premissa deixa de valer com múltiplos usuários.

## 4. Modelo de papéis

| Papel | Quantidade | Visibilidade de dados | Observação |
|---|---|---|---|
| `administrador` | Exatamente 1 (imposto por índice único parcial) | Todos os dados de todos os usuários | Único que configura WhatsApp Business e acessa `/pessoas-juridicas/` |
| `colaborador` | 0..N | Todos os dados de todos os usuários | Mesmas rotas do administrador, exceto `/pessoas-juridicas/` e `/identity/configuracoes/whatsapp` |
| `profissional` | 0..N | Só os próprios dados | Escopo restrito a atendimento/agendamentos/documentos/dashboard próprios |

Papel é mutável (um usuário pode mudar de papel), sempre respeitando a regra de administrador único. A troca de administrador (rebaixar o atual, promover outro) deve ocorrer em uma única transação de serviço — validado no rascunho da migration 051 que a troca atômica funciona e que qualquer tentativa de ter dois administradores simultâneos é rejeitada pelo SQLite (`uq_usuarios_administrador_unico`).

## 5. Revisão da migration 051 (rascunho anexo)

Alterações desde a primeira versão, incorporando as decisões desta conversa:

1. `usuarios.papel` agora aceita `'administrador' | 'profissional' | 'colaborador'` (era só admin/profissional).
2. Novo índice `CREATE UNIQUE INDEX uq_usuarios_administrador_unico ON usuarios(papel) WHERE papel = 'administrador'` — garante a unicidade a nível de banco, não só de aplicação.
3. `convites_usuario.papel` restrito a `'profissional' | 'colaborador'` — convite **não** promove administrador; a transferência do papel de administrador é uma operação distinta e deliberada (ver §8), não um convite genérico.
4. `usuario_whatsapp_config` — schema inalterado, mas a semântica documentada muda: passa a existir no máximo **uma** linha relevante (a do usuário com `papel = 'administrador'` vigente); a aplicação deve impedir escrita para qualquer outro `usuario_id`. SQLite não permite `CHECK` entre tabelas, então essa regra é responsabilidade da camada de serviço (ver §9).
5. `mensagem_fila.usuario_id`, `wapp_mensagens_recebidas.wapp_phone_id`, `wapp_templates.wapp_waba_id` — mantidos como estavam (dono do envio para auditoria; metadado de qual número originou, respectivamente), mas sem função de "chave de compartilhamento entre usuarios", já que só o administrador tem WhatsApp configurado. Todas as mensagens de todos os usuários devem ser enviadas a partir do número META do usuário administrador.

**D1 e D2 confirmados** — sem mudança de schema em `calendario` e `wapp_optin`.

Testes executados (SQLite real, script Python): papel `colaborador` aceito; segundo administrador rejeitado tanto por `UPDATE` isolado quanto teria sido por `INSERT`; troca de administrador em transação única funciona; convite com papel `administrador` rejeitado pelo `CHECK`; `PRAGMA foreign_key_check` limpo em todas as tabelas novas/alteradas.

## 6. Matriz de RBAC — rotas e menu

| Recurso / rota | administrador | colaborador | profissional |
|---|---|---|---|
| `/atendimento`, `/agendamentos`, `/documentos` (exceto `/modelos`), `/dashboard` | Todos os dados | Todos os dados | Só os próprios |
| `/pacientes/{id}/editar` acessado a partir de `/atendimento/{id}` | Sim | Sim | Sim (exceção explícita — ver §6.1) |
| `/pacientes/` (listagem geral) | Sim | Sim | **Oculto** |
| `/pessoas-juridicas/*` | Sim (exclusivo) | **Oculto** | **Oculto** |
| `/pessoas/{id}/mesclar*` (mesclagem de cadastros, §8) | Sim (exclusivo) | **Oculto** | **Oculto** |
| `/pessoas/duplicidades*` (lista de possíveis duplicidades, §8) | Sim (exclusivo) | **Oculto** | **Oculto** |
| `/servicos/*`, `/calendario/*` | Sim | Sim | **Oculto** |
| `/prontuarios/modelos/*`, `/documentos/modelos/*` | Sim | Sim | **Oculto** (rota a rota — mesmo router de `/documentos` e `/prontuarios`, ver §3) |
| `/mensageria/fila*` (e por extensão `templates`, `optin`, `audit-log`, `mensagens-recebidas` — nenhum desses está no menu hoje, ver nota) | Sim | Sim | **Oculto** — visualização apenas via "Perfil Clínico" |
| `/identity/configuracoes/whatsapp` | Sim (exclusivo) | **Oculto** (revisão sobre a especificação original — ver nota) | **Oculto** |
| `/identity/horarios`, `/identity/configuracoes` (+`/perfil`), `/profissional/`, `/identity/certificado`, `/identity/alterar-senha` | Só os próprios | Só os próprios | Só os próprios |
| CRUD `usuarios` / `profissionais` (novas rotas, §8) | Sim | Sim | **Oculto** — edita os próprios dados via `/identity/configuracoes` |

**Nota sobre WhatsApp e colaborador:** a especificação complementar (item 3.3) só lista `pessoas_juridicas/` como exceção para colaborador; a decisão revisada (item 2 desta mensagem) diz que a configuração do WhatsApp é exclusiva do administrador. Apliquei a decisão mais específica (exclusividade do admin) como uma segunda exceção para colaborador em `identity/configuracoes/whatsapp` — **decisão a confirmar** (D3, ver §11).

**Nota sobre mensageria além de `/mensageria/fila`:** `templates`, `optin`, `audit-log` e `mensagens-recebidas` não aparecem no menu (`base.html`) hoje — são acessados por outros caminhos (provavelmente a partir da própria tela de fila). Tratei como ocultos para `profissional` por coerência com a exclusão de `/mensageria/fila`, mas isso é inferência, não texto explícito da especificação — **decisão a confirmar** (D4).

### 6.1 Exceção `atendimento/{id}` → `pacientes/{id}/editar`

Hoje `/pacientes/` é servido por `app/routers/pacientes.py` sem filtro de papel. A exceção pedida (profissional pode editar dados do paciente a partir do atendimento, mesmo sem acesso à listagem geral de pacientes) exige uma guarda condicional por **origem da navegação**, não por rota pura — ex.: permitir `GET/POST /pacientes/{id}/editar` para profissional somente quando o `Referer`/parâmetro `ret_source` indicar que veio de `/atendimento/{id}` (padrão já usado no projeto para navegação com origem preservada, citado na visão geral do projeto — "filtro contextual por pessoa"). Implementação sugerida: um parâmetro `ret_source=atendimento` explícito na URL do link em `atendimento/{id}` (mesmo padrão de `ret_source` já usado em `pessoas_juridicas.py`/`documentos.py`), validado no router de pacientes antes de liberar a edição para papel `profissional`.

## 7. Visibilidade de dados — mudança de assinatura nos repositórios

Para `administrador`/`colaborador`, as funções que hoje recebem `usuario_id: int` obrigatório em `repositories/agendamentos.py`, `prontuarios.py`, `documentos.py` (listagens) precisam aceitar visão "todos os usuários" — ex.: `usuario_id: int | None = None`, sem a cláusula `usuario_id = ?` quando `None`. Para `profissional`, o comportamento atual (filtro obrigatório) é mantido inalterado. Isso é mudança de assinatura em cerca de 6-8 funções de listagem (não em todo o CRUD — as operações de detalhe/edição por `id` já são resolvidas por PK e não precisam mudar, exceto para adicionar uma checagem de autorização: profissional não pode abrir por URL direta um registro de outro usuário mesmo sabendo o `id`).

**Ponto de atenção de segurança:** hoje, como só existe 1 usuário, nenhuma rota de detalhe (`/agendamentos/{id}`, `/documentos/{id}` etc.) verifica se o `usuario_id` da sessão é o dono do registro — o filtro só existe nas listagens. Com múltiplos `profissional`, é preciso adicionar essa checagem também nas rotas de detalhe/edição/exclusão, ou um profissional poderia acessar o registro de outro digitando o ID na URL.

## 8. CRUD de `usuarios` e `profissionais` (item 3.7)

Novas rotas (só para `administrador`/`colaborador`):

- `GET/POST /identity/usuarios` — lista, gera convite (papel `profissional`/`colaborador`), ativa/inativa, transfere papel de administrador (operação distinta e explícita, com confirmação, dado o índice único).
- Botão de acesso a `usuario_horarios` a partir da tela do usuário — exige estender `GET/POST /identity/horarios` para aceitar um `usuario_id` de path/query quando chamado por admin/colaborador (hoje é sempre "meus horários", `app/routers/identity.py:350-412`); profissional continua só vendo os próprios.
- `/profissional/` continua sendo a tela "meus dados" do profissional logado (comportamento atual preservado). Para admin/colaborador editarem o profissional de terceiros, é necessária uma rota nova com `usuario_id` explícito no path (ex.: `/identity/usuarios/{usuario_id}/profissional`), reaproveitando `services/profissional.py` (que já recebe `usuario_id` como parâmetro — não muda a assinatura, só quem o informa: sessão vs. path).

**Código de verificação e senha nova (nota de 17/11/2026, item 1.21 do painel "Backlog Achados de Uso"):** o administrador manda ao usuário um código de 6 dígitos, válido por 10 minutos, em "Tornar usuário" e em "Enviar código de verificação" (`/identity/usuarios/{id}`); o código sai por WhatsApp ou por e-mail, e a tela diz por qual canal saiu. O usuário cria a senha em `GET /identity/recuperar-senha/codigo` (desde a v1.65.0), informando o e-mail, o código e a senha nova; o login tem o link "Já tenho um código". O "Esqueceu a senha?" (`/identity/recuperar-senha`) usa o mesmo código. Detalhes do envio em `docs/especificacao_mensageria_tipos_mensagem.md` §4.6.

**Telefone de quem tem usuário (decisão de 16/12/2026, item 25.1 do painel "Backlog QiON"):** o código de senha sai por WhatsApp para o telefone do cadastro. Por isso, o telefone de uma pessoa que tem usuário, ativo ou não, só pode ser trocado, preenchido ou apagado por ela mesma, no próprio perfil, ou pelo administrador. A regra vale na edição da pessoa, na edição do paciente e em "Vincular a cadastro existente" da conversa do WhatsApp. Os outros campos seguem como antes. Desde o item 25.22 (21/12/2026), nesses três caminhos nem a própria pessoa troca o seu telefone, e o administrador também não troca o dele: a recusa manda para o perfil, que pede a senha atual (item 25.21). O administrador segue trocando o telefone dos outros usuários. Desde o item 25.23 (21/12/2026), a mesclagem de cadastros segue a mesma regra: quando o cadastro do próprio administrador entra nela e o telefone que fica é diferente do dele, a mesclagem é recusada e a recusa manda para o perfil.

**Telas sem sessão (nota de 19/12/2026, item 25.5 do painel "Backlog QiON"):** o login conta as tentativas por e-mail digitado e endereço de origem (tabela `tentativas_login`, com o sha256 dos dois), exista a conta ou não: 5 erros seguidos fecham esse e-mail só para esse endereço por 15 minutos, e a mensagem de falha é a mesma para e-mail sem conta, usuário inativo e senha errada. A troca de senha não apaga as tentativas do endereço. O endereço vem do `X-Real-IP` que o `location /` do nginx grava; sem essa linha, o nginx repassa o valor mandado pelo visitante e o bloqueio por endereço não vale (`tests/deploy/test_nginx_x_real_ip.py` exige a linha). As colunas `usuarios.tentativas_falha` e `usuarios.bloqueado_ate` ficam sem uso. Na recuperação de senha, o campo oculto `token` sempre vem preenchido (aleatório e sem linha no banco quando não há conta, canal ou limite), cada usuário pede no máximo 3 códigos por hora, o código novo invalida os anteriores e a confirmação tem uma só mensagem para código errado, vencido ou inexistente. Desde o item 25.20 (22/12/2026), o tempo de resposta também não diz se há conta: a tela responde antes de procurar o e-mail e o código sai em seguida, em segundo plano (falha no envio só aparece no log); sem conta, o servidor faz o mesmo bcrypt, e a confirmação sem código pendente também. O nginx limita por endereço os `POST` dessas três rotas (`deploy/nginx-http.conf`; `docs/runbook_monitoramento.md` §10).

**Senha e e-mail de login com a sessão aberta (nota de 20/12/2026, item 25.6 do painel "Backlog QiON"):** `/identity/redefinir-senha` (GET e POST) só serve à troca obrigatória (`usuarios.requer_troca_senha = 1`); sem ela, manda para `/identity/alterar-senha`, que pede a senha atual, e o cookie perde a marca de troca. No perfil (`/identity/configuracoes/perfil`), trocar o e-mail de login pede a senha atual, porque esse e-mail recebe o código de recuperação; trocar, preencher ou apagar o telefone também pede, porque o código sai por WhatsApp para ele (item 25.21); o mesmo número gravado fora do padrão não conta como troca. Os outros campos seguem sem senha.

**Dado de pessoa para o profissional (nota de 20/12/2026, item 25.6 do painel "Backlog QiON"):** o profissional atende a pessoa que é paciente com agendamento dele ou responsável ativo de um paciente dele (`repositories/pessoas.pessoa_atendida_por_usuario`). Na busca de pessoa (`POST /pessoas/buscar-pessoa`) ele acha qualquer pessoa pelo nome, mas o CPF só acha, e o CPF e o telefone só aparecem, de quem ele atende. O consentimento de WhatsApp (`/pessoas/{id}/optin-widget`, `/optin` e `/optout`) de quem ele não atende responde 403 com mensagem própria; pessoa que não existe segue com 404 (§4.7 de `docs/especificacao_crud_lista_gerenciavel.md`). `GET /pacientes/novo?pessoa_id=` ignora a pessoa da URL para o profissional. No aviso de cadastro duplicado (`POST /pessoas/possiveis-duplicadas`) e na recusa por duplicidade (`POST /pessoas/novo-inline`, `POST /pacientes/novo-inline` e `POST /pacientes/novo`), quem ele não atende aparece só pelo motivo, como "Cadastro de pessoa que você não atende", sem nome, nascimento nem botão para usar o cadastro (item 25.21). Administrador e colaborador seguem como antes.

**Troca de papel (nota de 22/11/2026, itens 1.70 e 1.71 do painel "Backlog Achados de Uso"):** quem transfere o papel de administrador passa a ser colaborador (antes virava profissional). O administrador troca um usuário de profissional para colaborador, ou o contrário, pelo botão "Tornar Colaborador" ou "Tornar Profissional" da tela do usuário (`/identity/usuarios/{id}`), com tela de confirmação em `/identity/usuarios/{id}/trocar-papel`. Só o administrador faz a troca; o administrador não pode ser o alvo (o papel dele só muda pela transferência) e o usuário inativo também não. A troca fica na auditoria, com o antes e o depois, e vale no pedido seguinte, sem novo login.

**Convite ligado a cadastro existente (nota de 24/11/2026, item 3.3 do painel "Backlog Achados de Uso"):** quem envia o convite pode escolher, no campo "Cadastro já existente (opcional)", a pessoa já cadastrada que vai receber o acesso; o convidado nunca escolhe (não se liga a outra pessoa digitando o CPF dela). A pessoa precisa existir, estar ativa e não ter usuário. A escolha fica em `convites_usuario.pessoa_id` (migration 083). Editar o texto do campo depois de escolher apaga a escolha, e o envio com um id cujo texto da busca não comece pelo nome da pessoa é recusado com 422, sem gravar o convite (item 3.7 do mesmo painel). No aceite, nenhuma pessoa nova é criada: o sistema relê o cadastro e recusa se ele já tiver usuário ou se o CPF dele for diferente do digitado; completa só os campos vazios (CPF, telefone e e-mail, este com o do convite), mantém o nome do cadastro e cria o usuário com o papel do convite, sem troca de senha obrigatória. O consentimento de WhatsApp e o vínculo das conversas usam o telefone digitado no aceite, mesmo quando o cadastro guarda outro. A tela de aceite só diz que o acesso será ligado ao cadastro existente, sem mostrar dado dele. Sem pessoa escolhida, o aceite continua criando pessoa e usuário.

**Mesclagem de cadastros (nota de 24/11/2026, itens 3.4 e 3.5 do painel "Backlog Achados de Uso"):** só o administrador mescla dois cadastros de pessoa, pelo botão "Mesclar com outro cadastro" da tela da pessoa ou do paciente (`/pessoas/{id}/mesclar`). Ele escolhe o outro cadastro, qual fica e, campo a campo, de qual lado vem nome, data de nascimento, sexo, e-mail, telefone e endereço (o endereço vem inteiro de um lado; sem escolha, campo vazio no cadastro que fica recebe o do outro; o país "Brasil", que o banco preenche sozinho, não conta como endereço informado). A operação é uma transação única (`app/services/pessoas_mesclagem.py`) e não se desfaz pela tela. **Muda de dono:** usuário, paciente, responsabilidades, documentos, mensagens da fila e recebidas, lançamentos financeiros, consentimentos, histórico do WhatsApp e convites; quando os dois são pacientes, também agendamentos, fichas, anexos e responsáveis passam ao paciente que fica, que recebe nas observações as do outro e a linha "Código anterior: <código>". Responsável repetido não duplica (removido nos dois lados continua removido), quem viraria responsável de si mesma sai, e um paciente nunca fica com duas principais; do mesmo número, fica o consentimento mais recente. O CPF fica no cadastro mantido. **É recusado:** os dois com usuário, os dois com CPFs diferentes (são pessoas diferentes) e cadastro já mesclado. **O cadastro que sai** não é apagado: fica inativo e marcado (`pessoas.mesclada_em_id`; no paciente, `pacientes.mesclado_em_id`; migration 084), fora das listas de pessoas e pacientes. As telas de ver, editar e mesclar do cadastro que sai levam ao que ficou; as demais rotas com o id dele no endereço respondem 404 (rota nova com `{pessoa_id}` ou `{paciente_id}` precisa da dependência `recusar_pessoa_mesclada` ou `recusar_paciente_mesclado`, de `app/dependencies.py`; o teste-guarda `tests/test_rotas_cadastro_mesclado.py` falha enquanto não tiver), e o paciente novo não o pré-seleciona nem o aceita. A busca por número (mensagem recebida do WhatsApp, salvar contato) e o aviso de número compartilhado o ignoram (itens 3.15 a 3.17 do painel "Backlog Achados de Uso"). Documentos não mudam de conteúdo, status, assinatura nem PDF: só o vínculo. A cópia completa do cadastro que sai, os ids movidos e as linhas removidas ficam na auditoria. O alerta da mesclagem fica até o usuário fechar, e o resumo vem do registro da auditoria, não do endereço (item 3.20). Ids de pessoa ou paciente enviados por formulário que apontam para o cadastro que saiu são recusados (responsável, documento, fila e chat, consentimento, agendamento e financeiro; item 3.26), inclusive pela rota `POST /whatsapp/fila`, porque a recusa está no serviço da fila (item 3.44). Rota de escrita nova que leia do corpo um campo `pessoa…_id` ou `paciente…_id` (`pessoa_id`, `paciente_id`, `pessoa_id_existente`, `pessoa_a_id`; `ret_pessoa_id` não conta; item 1.12), ou repasse o corpo inteiro, precisa entrar no teste-guarda `tests/test_rotas_cadastro_mesclado.py`, com o teste que prova a recusa ou o motivo de não receber o id (item 1.4 do painel "Backlog Aprendizado Coevolutivo"). **Tabela nova ligada a pessoa ou paciente precisa entrar na mesclagem** (`VINCULOS_PESSOA`/`VINCULOS_PACIENTE`): o teste-guarda do esquema, em `tests/services/test_pessoas_mesclagem.py`, falha enquanto não entrar.

**Lista de possíveis duplicidades (nota de 25/11/2026, item 3.6 do painel "Backlog Achados de Uso"):** o administrador vê, pelo botão "Possíveis duplicidades" da tela de pessoas (`/pessoas/duplicidades`), os pares de cadastros que atendem aos critérios do aviso de cadastro duplicado, com o grau (forte ou médio) e o motivo, sem CPF, e-mail nem telefone. A comparação vale nos dois sentidos: e-mail ou telefone gravado fora do padrão num dos cadastros não esconde o par (item 3.36). "Comparar" abre a mesclagem. "Não é duplicidade" tira o par da lista (tabela `pessoas_nao_duplicadas`, migration 085) e pode ser desfeito na visão "Marcados como não duplicidade". Cadastros com CPFs diferentes nunca aparecem como par, nem o cadastro inativo ou já mesclado. Na mesclagem, as marcas do cadastro que sai são apagadas, não movidas, e ficam na auditoria.

## 9. WhatsApp exclusivo do administrador — impacto nos serviços

- `app/whatsapp/dispatcher.py` e `webhook_handler.py` hoje leem config do `.env` global (`settings.wapp_token` etc.). Passam a resolver a credencial via `SELECT * FROM usuario_whatsapp_config WHERE usuario_id = (SELECT id FROM usuarios WHERE papel='administrador')`.
- `mensagem_fila.usuario_id` registra **quem originou o envio** (profissional que clicou "enviar documento via WhatsApp", por exemplo), para auditoria e para RBAC de listagem — não determina a credencial usada, que é sempre a do administrador.
- `identity/configuracoes/whatsapp` (`app/routers/identity.py:238-307`) precisa de guarda `papel == 'administrador'` e passa a ler/escrever em `usuario_whatsapp_config` em vez do `.env` (mudança de fonte de dados, não só de permissão — atualmente `_gravar_env_vars` escreve direto no arquivo `.env`; migrar para tabela implica reescrever esse fluxo, incluindo cifra do token via Fernet, análogo ao já existente em `certificados_icp`/`icp_trust`).

## 10. Rotina de importação de sistemas legados (item 3.8)

`docs/especificacao_rotinas_importacao.md` §4.2 registra, como correção sobre a v1.0, que as etapas `usuarios`/`profissional` foram **removidas** do pipeline de `scripts/implantacao.py`, com toda FK legada de profissional remapeada para o único usuário QiON provisionado. Essa premissa não se sustenta mais. Revisão necessária:

- Reintroduzir uma etapa de **mapeamento profissional legado → `usuario_id` QiON**, análoga ao `implantacao_mapa` (migration 050) já usado para outras entidades. Criar uma tabela de de-para `00_profissionais.csv` no pacote de implantação, contendo a estrutura `usuario_id_legado;usuario_id_qion`. Ajuste de dependências: Revisão dos arquivos `04_agendamentos.csv` e `08_documentos.csv` para incluir a coluna `usuario_id_legado`. Isso permitirá cruzar os dados legados com o mapeamento e identificar o `usuario_id` correto que será associado no QiON. No envio pela tela (`docs/manual_implantacao.md` §1a), o pacote não leva esse arquivo: o DE-PARA grava o `00_profissionais.csv` (`app/services/implantacao/mapeamento_usuarios.py:52-55`).
- Validação obrigatória no `--dry-run`: todo `usuario_id` referenciado no mapeamento já existe, está ativo, e (dado que agora existe RBAC) tem papel compatível com dono de agendamento/prontuário/documento (ou seja, não é preciso ser `profissional` — `administrador`/`colaborador` também podem ser donos de registros clínicos).
- **Decisão (D5):** para atendimentos/prontuários/documentos legados de um profissional que ainda não tem usuário criado no QiON no momento da migração, bloquear o pacote inteiro (erro). Permitir importação para um "usuário placeholder" reatribuível violaria a regra de que todo `usuario_id` deve ser um usuário real e ativo (FK `ON DELETE RESTRICT` em `agendamentos`/`prontuarios`/`documentos`).

## 11. Decisões

**Confirmadas:**

- **D3** — Ocultar `identity/configuracoes/whatsapp` também para `colaborador` (não só `profissional`), por decorrência da exclusividade do administrador.
- **D4** — Ocultar para `profissional`, além de `/mensageria/fila`, também `templates`/`optin`/`audit-log`/`mensagens-recebidas`. Por coerência — são todas rotas de configuração/auditoria da integração, não de uso clínico do dia a dia.
- **D5** — Comportamento do pipeline de implantação para atendimentos legados de profissional sem usuário QiON ainda criado: **Bloquear**.

**A confirmar:**

- **D6** — Mecanismo exato da exceção `atendimento/{id} → pacientes/{id}/editar` (parâmetro `ret_source` vs. outra estratégia) — proposta em §6.1, a confirmar antes da implementação.

## 12. Plano de execução em lotes (sugerido)

1. Schema — copiar `docs/migration_051_rascunho_multiusuario.sql` para `app/migrations/051_multiusuario_whatsapp.sql` após D1-D6 confirmadas.
2. Camada de autorização — dependency `papel_permitido(*papeis)` em `app/dependencies.py`; aplicar rota a rota (atenção especial a `/documentos/modelos/*` e `/prontuarios/modelos/*`, que compartilham router com rotas liberadas).
3. Visibilidade de dados — `usuario_id: int | None` nas listagens de agendamentos/prontuários/documentos; checagem de dono nas rotas de detalhe/edição.
4. Menu condicional em `base.html` por papel (`{% if usuario.papel in (...) %}`).
5. CRUD `/identity/usuarios` + convites + transferência de administrador.
6. Campo de seleção de usuário em `atendimento/novo`, `documentos/novo`, `mensageria/fila/nova` (populado a partir de `profissional` + `usuarios` ativos; default = próprio quando cadastrado em `profissional`, senão obrigatório e vazio).
7. WhatsApp — migrar `.env` → `usuario_whatsapp_config`; `dispatcher`/`webhook_handler` resolvendo credencial do administrador.
8. Revisão de `scripts/implantacao.py` (mapeamento de profissional legado).
9. Testes (pytest) + `python scripts/check_conformance.py` saída 0.

## 13. Guardrails

- Escopo mínimo por lote — não refatorar oportunisticamente rotas não citadas.
- Preservar 100% do comportamento de `profissional` acessando seus próprios dados (regressão zero para o uso mono-usuário atual).
- Nunca permitir dois administradores simultâneos, mesmo sob concorrência — validado via índice único parcial, não só checagem de aplicação.
- Em ambiguidade real (D3-D6), perguntar antes de decidir.
- Seguir o padrão canônico de botões/templates (`docs/design_system.md`, `docs/template_architecture.md`) ao adicionar os campos de seleção de usuário e as novas telas de CRUD.
