# Plano de Ação Unificado de Implantação QiON

## 1. Plano de Ação Unificado (9 fases)

Organizado em fases sequenciais com responsáveis explícitos (**C** = cliente, **Q** = QiON, **C+Q** = colaborativo) e dependências declaradas.

### Fase 0 — Formalização Jurídica e Contratual
> Pré-requisito de todas as demais fases. Sem contrato assinado, nenhuma conta é criada em nome do cliente.

- [ ] **0.1** Elaborar proposta comercial com escopo, modelo de cobrança (setup + mensalidade + custos de terceiros) e SLA. *(Q)*
- [ ] **0.2** Assinar **Contrato de Prestação de Serviços de Integração Técnica**, com objeto explícito ("integração, configuração e manutenção evolutiva do QiON"), excluindo termos como "hospedagem" ou "revenda". *(C+Q)*
- [ ] **0.3** Anexar ao contrato o **Termo de Tratamento de Dados (LGPD)** declarando: cliente = Controlador; QiON = Operador; finalidades específicas; base legal. *(C+Q)*
- [ ] **0.4** Coletar **Termo de Aceite** autorizando o QiON a atuar como Partner técnico nas contas Meta, Cloudflare e provedor de VPS (Vultr) e no repositório GitHub da Landing Page do cliente, com a ciência do cliente sobre o acesso do designer a esse repositório (Anexo IV.2.e do contrato). *(C)*
- [ ] **0.5** Emitir NFS-e de setup inicial após assinatura. *(Q)*

### Fase 1 — Titularidades e Contas do Cliente
> O cliente cria as contas em seu próprio CNPJ; o QiON recebe acesso delegado.

- [ ] **1.1** Registrar domínio do cliente (ex.: `clinicaexemplo.com.br`) em nome do cliente (Registro.br ou similar). *(C)*
- [ ] **1.2** Criar conta de e-mail corporativa do cliente (Zoho/Google Workspace) — será usada como contato oficial nas contas Meta, Cloudflare e VPS. *(C)*
- [ ] **1.3** **Escolher a região da Vultr**, o provedor de VPS da QiON (`docs/contrato_prestacao_servicos.md` §3.4 e Anexo I.2), conforme os critérios de custo e latência do cliente. *(C+Q)*
- [ ] **1.4** Criar conta no provedor escolhido em nome do cliente (billing owner = cliente). *(C)*
- [ ] **1.5** Convidar o QiON como **Member** com permissões de criação/gerenciamento de instâncias no provedor escolhido. *(C)*
- [ ] **1.6** Criar conta na **Cloudflare** em nome do cliente e adicionar a zona do domínio. *(C)*
- [ ] **1.7** Convidar o QiON como parceiro técnico na zona DNS específica. *(C)*
- [ ] **1.8** Criar conta na **Meta Business Platform** (`business.facebook.com/overview`) com razão social, endereço legal, site oficial e CNPJ. *(C+Q)*
- [ ] **1.9** Armazenar todas as credenciais (logins, tokens, chaves) em **cofre de senhas corporativo** do cliente (1Password/Bitwarden). *(C+Q)*
- [ ] **1.10** Criar o repositório `landing-page` no GitHub do cliente (ex.: `github.com/<cliente>/landing-page`), numa organização ou na conta pessoal do cliente — a escolha é sempre do cliente. *(C)*
- [ ] **1.11** Convidar o QiON para o repositório `landing-page`: numa organização, como colaborador externo com permissão `Maintain`; numa conta pessoal (sem papéis por colaborador), como colaborador com escrita, ficando as configurações do repositório com o dono da conta. Convidar também o designer, com usuário próprio e permissão de escrita (`Write` numa organização; colaborador numa conta pessoal), sem fork, com ciência do cliente no Termo de Aceite (Anexo IV.2.e). *(C)*
- [ ] **1.12** Configurar branch protection em `main` (exige PR + review) — numa conta pessoal, quem configura é o dono da conta; em repositório privado no plano Free a regra fica "Not enforced" e vale como regra de processo, com o hook `.githooks/pre-push` do modelo recusando push na `main`. *(C+Q)*

### Fase 2 — Identidade Visual e Ativos Digitais
> Pré-requisito da Landing Page, do portfólio Meta e dos documentos do QiON.

- [ ] **2.1** Definir ou revisar identidade visual do cliente (logomarca, paleta, tipografia). *(C+Q)*
- [ ] **2.2** **Criar Landing Page institucional** do cliente na stack canônica de `docs/especificacao_landing_page_stack.md` (React 19 + TypeScript + Vite 7 + Tailwind CSS 4 + Wouter + pnpm, componentes próprios), fundada a partir do `landing-page-modelo`:
  - Repositório próprio do cliente: `github.com/<cliente>/landing-page` (titularidade jurídica do cliente, numa organização ou na conta pessoal; QiON como colaborador — `Maintain` numa organização)
  - Conteúdo editável via Markdown ou CMS headless (ex.: Sanity, Contentful) — opcional
  *(Q)*
- [ ] **2.3** **Deploy da Landing Page** em **Cloudflare Pages**, conforme `docs/especificacao_landing_page_stack.md` § "Convenções de deploy":
  - Conectar o projeto Pages ao repositório `landing-page` do cliente (OAuth do GitHub do cliente)
  - Build command `pnpm build`, diretório de saída `dist/public`, branch de produção `main`
  - `client/public/_redirects` (`/* /index.html 200`) presente; `NODE_VERSION` e `PNPM_VERSION` fixados no painel
  - Domínio customizado: `www.<dominio-cliente>` ou `<dominio-cliente>` raiz
  *(Q)* — *depende de 1.6, 1.7, 1.10, 1.11*
- [ ] **2.4** Cadastrar e submeter à aprovação o **portfólio empresarial** do cliente na Meta (documentos de CNPJ, endereço, site). *(Q)* — *depende de 2.1 e 2.3*

### Fase 3 — Infraestrutura Técnica (Provisionamento QiON)
> Executado via `deploy/provisionar_cliente_vultr.py`, na região da Vultr escolhida na Fase 1.3.

- [ ] **3.1** Executar **Fase 0 do runbook** (conta do cliente no provedor, credenciais no cofre de
  operação — por conta de cliente, repetível) e conferir com a **Fase 2** (prova automatizada de
  provisionamento, por conta, antes do 1º cliente real). **Fase 1** (Cloudflare for SaaS) é
  execução única, já realizada para o ambiente QiON operacional em `https://app.qion.site` como
  ambiente de teste em produção permanente — não repetir; conferir com
  `python deploy/origin_ca_cloudflare.py verificar` antes do 1º cliente real (item 19.33). *(Q)*
- [ ] **3.2** Rodar o script de provisionamento:
  `deploy/provisionar_cliente_vultr.py --conta <conta> --slug <cliente> --dominio <dominio> --release-tag <tag>`
  (`--snapshot-id <id>` opcional, só se a conta tiver montado um)
  *(Q)* — *depende de 1.4, 1.5, 1.6, 1.7*
- [ ] **3.3** Orientar o cliente a criar o **CNAME** (`<dominio> → gateway.qion.site`) no DNS provedor dele. *(C)* — *orientação do QiON*
- [ ] **3.4** Validar `ssl.status == active` no Custom Hostname da Cloudflare. *(Q)*
- [ ] **3.5** Confirmar acesso: `curl -s -o /dev/null -w "%{http_code}" https://<dominio>/` → 200 ou um redirect (301, 302, 307 ou 308) para a tela de login/setup. *(Q)*
- [ ] **3.6** Instalar bundle ICP-Brasil (`scripts/icp_bundle.py deploy` + `icp_schedule.py install`). *(Q)*
- [ ] **3.7** Configurar **bucket de backup** (Backblaze B2) em nome do cliente, com credenciais restritas ao ambiente do cliente. *(C+Q)* — *depende de 1.4*
- [ ] **3.8** Ajustar `deploy/backup.sh` para enviar backups criptografados ao bucket do cliente (retenção de 30 dias). *(Q)*
- [ ] **3.9** Confirmar cron de backup diário (`crontab -l` como usuário `qion`). *(Q)*
- [ ] **3.10** Gerar e entregar ao cliente as chaves mestras: `QUION_ICP_FERNET_KEY` e `QUION_WAPP_FERNET_KEY` (armazenar no cofre do cliente). *(Q)*
- [ ] **3.11** Ligar o monitoramento na conta indicada no Anexo I do contrato: Uptime da DigitalOcean para o domínio do cliente (`docs/runbook_monitoramento.md` §2) e aviso de backup parado no Healthchecks (Fase 7.2 de `docs/runbook_deploy_producao_beta.md`); na Vultr não há alerta de CPU, RAM ou disco (`docs/runbook_monitoramento.md` §1.2). *(C+Q)* — *depende de 3.5 e 3.7*

### Fase 4 — Integração WhatsApp Business (Meta)
> Conforme `docs/manual_implantacao_whatsapp_meta.md`. Executado em tela compartilhada com o cliente.

- [ ] **4.1** Contratar **telefone WAPP** (chip/SIP) via brdid ou operadora local. *(C)*
- [ ] **4.2** Desvincular o número do WhatsApp Messenger/Business app pessoal (Configurações → Conta → Excluir minha conta). *(C)*
- [ ] **4.3** Criar **WABA** em Configurações da Empresa → Contas do WhatsApp → Adicionar → "Criar nova conta". *(C+Q)*
- [ ] **4.4** Vincular **método de pagamento** (cartão corporativo do cliente) em Configurações da Empresa → Pagamentos. *(C)*
- [ ] **4.5** Adicionar o número de telefone ao WABA e verificar por SMS/voz. *(C+Q)*
- [ ] **4.6** Criar **App** no Meta for Developers (tipo Empresa, nome `QiON - [Cliente]`), vinculado ao Business Manager do cliente. *(Q como Partner — Opção 2 do runbook)*
- [ ] **4.7** Gerar **System User Token** permanente com as permissões `whatsapp_business_messaging` e `whatsapp_business_management` — bastam as 2, porque o QiON não chama a API do portfólio de negócios; `business_management` é opcional e só entra se alguma chamada voltar erro de permissão (código 200) — ver `docs/manual_implantacao_whatsapp_meta.md`, Etapa 6. *(Q)*
- [ ] **4.8** Configurar **Webhook** (`https://<dominio>/whatsapp/webhook`) com Verify Token e o campo `messages` assinado (mensagens recebidas, botões e status de entrega e leitura); `message_template_status_update` é opcional, o QiON não lê esse campo — passo a passo em `docs/manual_implantacao_whatsapp_meta.md`, Etapa 8. *(Q)*
- [ ] **4.9** Registrar e submeter **templates HSM** mínimos: `confirmacao_agendamento`, `lembrete_consulta`, `envio_documento`, `envio_nova_senha`, `envio_convite_usuario`. *(Q)*
- [ ] **4.10** Inserir credenciais cifradas no QiON via `/identity/configuracoes/whatsapp` (Phone Number ID, WABA ID, token, Verify Token e Webhook Secret = Chave Secreta do Aplicativo da Meta; ficam no banco, não no `.env`). *(Q)*
- [ ] **4.11** Executar **testes de ponta a ponta**: envio de mensagem, recebimento via webhook, sincronização de templates. *(Q)*

### Fase 5 — Identidade Digital (ICP-Brasil)
- [ ] **5.1** Orientar o cliente a adquirir **Certificado A1** em autoridade certificadora credenciada. *(C)*
- [ ] **5.2** Registrar o certificado A1 no QiON (upload do arquivo `.pfx` + senha de uso único, nunca armazenada). *(C+Q)*
- [ ] **5.3** Validar emissão de documento de teste com assinatura ICP-Brasil. *(Q)*

### Fase 6 — Migração de Dados Legados
- [ ] **6.1** Conceder ao cliente acesso à **documentação de implantação de sistemas legados** (formato, campos obrigatórios, exemplos). *(Q)*
- [ ] **6.2** Cliente gera ou envia arquivos com dados do sistema legado no formato documentado. *(C)*
- [ ] **6.3** Executar rotina de importação (`scripts/implantacao.py` ou módulo equivalente). *(Q)*
- [ ] **6.4** Validar importação com o cliente (conferência amostral + relatório de divergências). *(C+Q)*
- [ ] **6.5** Registrar aceite formal da migração. *(C)*

### Fase 7 — Configuração Operacional do Sistema
> Primeiro acesso via `/identity/setup` cria o administrador inicial, com o código de primeiro acesso de uso único que a QiON entrega ao cliente (o provisionador o mostra só no resumo final; sem ele, o `/identity/setup` responde 403). Procedimento: `docs/runbook_deploy_multicliente.md`, Fase 4.

- [ ] **7.1** Cadastrar usuário **administrador** do QiON (primeiro acesso `/identity/setup`, com o código de primeiro acesso entregue pela QiON). *(C)*
- [ ] **7.2** Emitir convites para colaboradores e profissionais. *(C)*
- [ ] **7.3** Implantar **Base de Conhecimento "Evolução"** (modelos de ficha clínica). *(Q)*
- [ ] **7.4** Cadastrar categorias de **POPs** (Procedimentos Operacionais Padrão). *(C+Q)*
- [ ] **7.5** Implantar **Base de Conhecimento "POPs"**. *(Q)*
- [ ] **7.6** Implantar **Base de Conhecimento "Documentos"** (modelos de documentos). *(Q)*
- [ ] **7.7** Cadastrar **serviços** oferecidos pela clínica. *(C)*
- [ ] **7.8** Configurar **preços de serviços particulares**. *(C)*
- [ ] **7.9** Cadastrar **categorias financeiras**. *(C)*
- [ ] **7.10** Cadastrar **calendário de feriados e recessos**. *(C)*

### Fase 8 — Capacitação e Go-Live
- [ ] **8.1** Elaborar material de capacitação específico para o cliente (vídeos, POPs internos). *(Q)*
- [ ] **8.2** Executar **capacitação** para uso do QiON (administrador, profissionais, colaboradores). *(Q)*
- [ ] **8.3** Realizar **simulado de operação** (agendamento → atendimento → documento → cobrança). *(C+Q)*
- [ ] **8.4** Formalizar **liberação do sistema** para uso em produção (e-mail de go-live). *(Q)*

### Fase 9 — Operação Contínua
- [ ] **9.1** Monitorar dispatcher WhatsApp e webhook. *(Q)*
- [ ] **9.2** Executar **renovação mensal automática** do bundle ICP-Brasil (`icp_schedule.py`). *(Q — automático)*
- [ ] **9.3** Aplicar **atualizações de versão** do QiON via `deploy/atualizar_clientes.py` + `deploy/atualizar_clientes_vultr.py` ou workflow do GitHub Actions. *(Q)*
- [ ] **9.4** Executar **manutenção programada de performance** (periódica, conforme SLA). *(Q)*
- [ ] **9.5** Executar **manutenção programada de segurança** (periódica, conforme SLA). *(Q)*
- [ ] **9.6** Emitir fatura mensal de manutenção e evolução (SaaS Técnico). *(Q)*

---

## 2. Recomendações de governança

### 2.1 Documentação técnica a criar/atualizar

| Artefato | Ação | Prioridade |
|---|---|---|
| `docs/runbook_deploy_multicliente_vultr.md` | **Criado** — espelho do `runbook_deploy_multicliente.md` para a Vultr. | — |
| `deploy/provisionar_cliente_vultr.py` | **Criado** — script espelho do `provisionar_cliente.py` para a Vultr. | — |
| `deploy/atualizar_clientes_vultr.py` | **Criado** — rolling update em clientes Vultr. | — |
| `docs/especificacao_landing_page_stack.md` | **Criado** — documento canônico da stack (React 19 + TS + Vite 7 + Tailwind 4 + Wouter + pnpm, componentes próprios), estrutura de referência ancorada no `landing-page-modelo`, convenções de deploy Cloudflare Pages, titularidade e repositório. Fonte única de verdade da § 2.3. | — |
| `docs/playbook_implantacao.md` | **Criado** só com a seção de onboarding de landing page; a consolidação deste plano de ação como fonte única de verdade do processo de onboarding continua pendente (escopo no início do playbook). | Alta |
| `docs/runbook_deploy_multicliente.md` | **Atualizado** — cita a Vultr como provedor de cliente novo e aponta para o `runbook_deploy_multicliente_vultr.md`. | — |
| `implantacao_qion.md` | **Não criado** — o arquivo nunca existiu no repositório. A stack da Landing Page está no `docs/especificacao_landing_page_stack.md` e a Vultr, no `docs/runbook_deploy_multicliente_vultr.md`. | — |

### 2.2 Provedor de VPS

A QiON oferece a cliente novo só a Vultr (`docs/contrato_prestacao_servicos.md` §3.4). O cliente escolhe a região
(Anexo I.2 do contrato) pelos critérios de custo e latência; São Paulo é a recomendada para usuários no Brasil
(`docs/proposta_comercial.md`). A DigitalOcean continua com suporte técnico no código (`deploy/provisionar_cliente.py`,
`docs/runbook_deploy_multicliente.md`) para quem implanta o QiON por conta própria, mas não entra na proposta a cliente
novo.

### 2.3 Landing Page — convenções canônicas

Fonte única de verdade: **`docs/especificacao_landing_page_stack.md`** (stack canônica, estrutura de referência
ancorada no `landing-page-modelo`, convenções de deploy Cloudflare Pages, convenção de
domínio, titularidade e repositório, pipeline de conformidade). Não duplicar aqui os detalhes de
build/estrutura/repositório — mantê-los só naquele documento evita a divergência que este bloco
acumulou (build command e estrutura desatualizados frente ao código real).

Pontos decididos, refletidos naquele documento:

- **Repositório**: próprio do cliente, `github.com/<cliente>/landing-page`, de titularidade jurídica
  do cliente, numa organização ou na conta pessoal do cliente (à escolha dele), com o QiON como
  colaborador — `Maintain` numa organização — e o designer com escrita, sem fork
  (`docs/contrato_prestacao_servicos.md` cláusula 9.5 / Anexo I.3 / Anexo IV). A alternativa
  "monorepo `qion-landings/<slug>`" foi descartada.
- **Deploy**: Cloudflare Pages — `pnpm build` → `dist/public`, branch `main`, `client/public/_redirects`
  (`/* /index.html 200`) obrigatório, `NODE_VERSION` / `PNPM_VERSION` fixados no painel.
- **Domínio**: Landing Page no domínio raiz (ou `www.`); QiON no subdomínio `app.`, mesma zona
  Cloudflare do cliente.
- **Governança**: `docs/especificacao_landing_page_stack.md` é vinculante, **com verificador
  automático** (`pnpm lint` / `pnpm run verify`, ver `docs/especificacao_landing_page_stack.md` §
  Governança e § Pipeline de conformidade); mudança de padrão da stack = mudar aquele `.md` no mesmo
  commit.

### 2.4 Checklist por cliente

Manter um `docs/clientes/<slug>/checklist.md` por cliente, derivado deste plano, com datas e responsáveis preenchidos — rastreabilidade jurídica e operacional.

### 2.5 Versão do playbook

Este plano deve ser versionado junto com o QiON. Mudança no playbook = mudança no runbook técnico = mesmo commit.

---

## 3. Resumo de custos por cliente

| Item | Provedor | Custo mensal |
|---|---|---|
| VPS dedicada (2GB/1vCPU/50GB) | Vultr (São Paulo) | ~US$ 6–12 |
| Cloudflare Custom Hostname (a partir do 101º) | Cloudflare | US$ 0,10 |
| Cloudflare Pages (Landing Page) | Cloudflare | Gratuito (plano Free) |
| Certificado Origin CA por cliente | Cloudflare | R$ 0 |
| Object Storage (backup) | Backblaze B2 | ~US$ 2,5–5 |
| **Total por cliente** | | **US$ 9–17/mês** |

---

## 4. Saída canônica esperada

Após a criação dos artefatos listados em §2.1:

1. `python scripts/check_conformance.py` continua aplicável aos artefatos técnicos do QiON (HTML/JS/CSS/Python).
2. O playbook (`docs/playbook_implantacao.md`) é documento de processo, fora do escopo do verificador, mas deve seguir a mesma disciplina de "mudança de padrão = mudar o `.md` e o artefato executável no mesmo commit" (`docs/padroes_canonicos.md § 5`).
3. A Landing Page, por ser projeto separado (React/Vite), tem seu próprio regime de conformidade, documentado em `docs/especificacao_landing_page_stack.md`: **vinculante, com verificador automático** (`pnpm lint`, `pnpm check`, `pnpm build`, `pnpm format:check`, compostos em `pnpm run verify`).