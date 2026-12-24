# Prompt para Restauração de IP Real (Cloudflare) e HSTS na Origem do QiON

## INÍCIO DO PROMPT

**Gate de execução — não escreva código antes de:** (1) ler todos os arquivos listados em "Arquivos de Referência"; (2) apresentar um plano por lotes com base no "Plano de Execução em Lotes" abaixo (ajustado após a leitura real do código); (3) obter aprovação explícita do usuário para esse plano, incluindo as respostas às "Decisões a confirmar". Só então iniciar a implementação.

### 1. Contexto

O QiON é um sistema de gestão clínica multiusuário (FastAPI + Uvicorn + SQLite puro via `sqlite3`, sem ORM, + Jinja2 + HTMX + CSS vanilla), rodando atrás da Cloudflare como proxy reverso/CDN na frente de um Droplet DigitalOcean (`app.qion.site`, NYC1) e também no fluxo multicliente (uma Droplet por cliente, provisionada via `deploy/provisionar_cliente.py` + `deploy/cloud-init-cliente.yaml.tmpl`).

Em 2026-07-24, a Fase 4 de um plano de auditoria de performance aplicou, via API da Cloudflare, um conjunto de proteções e regras de cache diretamente na zona de produção (`docs/baseline_performance.md`, `docs/runbook_perf_fase4_cloudflare.md`): WAF, Bot Fight Mode, `Always Use HTTPS`, `SSL/TLS Full (strict)`, Cache Rules para estáticos e rate limiting no login. Essa parte **já está pronta e não deve ser repetida ou alterada por este prompt** — o trabalho aqui é só o que ficou de fora, identificado numa revisão posterior do documento de configuração Cloudflare do projeto: (a) o IP real do cliente não é restaurado no Nginx antes de chegar à aplicação; (b) não há HSTS em nenhuma camada; (c) um runbook do projeto descreve números de rate limit que não são os que estão de fato ativos.

Nenhum destes três itens depende do painel da Cloudflare — são mudanças de configuração de Nginx e de um arquivo de documentação, ambos dentro do repositório.

### 2. Arquivos de Referência (leia primeiro)

- `deploy/nginx.conf` (47 linhas, fluxo "cliente clássico", copiado para `/etc/nginx/sites-available/qion` pelo `setup-vps.sh`):
  - L9-16 — bloco `server { listen 443 ssl; ... }`, com `ssl_protocols`/`ssl_prefer_server_ciphers` — é aqui que entra o HSTS (Lote 1).
  - L37-46 — `location /`: `proxy_set_header X-Real-IP $remote_addr;` (L40) e `X-Forwarded-For $proxy_add_x_forwarded_for;` (L41) — hoje `$remote_addr` é o IP de borda da Cloudflare, não o do cliente final, porque nada no Nginx restaura o IP real a partir do cabeçalho `CF-Connecting-IP`.
- `deploy/nginx-http.conf` (18 linhas, snippet de contexto `http`, copiado para `/etc/nginx/conf.d/qion.conf` pelo `setup-vps.sh` — aplica-se globalmente a todos os `server{}` do host, incluindo o de `nginx.conf`):
  - L7-10 — nota existente: **não declarar `gzip on;`** aqui (o `nginx.conf` padrão do Ubuntu já declara; duplicar quebra `nginx -t`). É o lugar natural para `set_real_ip_from`/`real_ip_header`/`real_ip_recursive`, que não têm conflito equivalente — mantém a lógica "só o que o default do Ubuntu não define" (Lote 1).
  - L16-18 — parâmetros de gzip já existentes; não alterar.
- `deploy/cloud-init-cliente.yaml.tmpl` (fluxo multicliente, gerado por `deploy/provisionar_cliente.py` — **não editar arquivos `_gerado_cloud-init-*.yaml`, só este template**):
  - L50-83 — bloco `server { listen 443 ssl; ... }` embutido inline no cloud-init (não há um `nginx-http.conf` equivalente compartilhado neste fluxo — a config é autocontida). L56-57 (`ssl_protocols`/`ssl_prefer_server_ciphers`) é onde entram HSTS e `set_real_ip_from`/`real_ip_header`/`real_ip_recursive` (Lote 2), mantendo paridade estrutural com `deploy/nginx.conf`.
  - L73-82 — mesma `location /` com `X-Real-IP $remote_addr`/`X-Forwarded-For`, mesmo problema do item acima.
- `app/jinja_filters.py:17,174` — `_BOOT_TS`/`_sv`: confirma que o cache-busting do app é por boot do processo, não relevante para este prompt além de já ter sido descartado como causa de qualquer coisa aqui — citado só para não confundir com o cache de borda (que é outro assunto, tratado em `docs/archive/prompt_fix_cache_busting_paginas_standalone.md`, fora de escopo).
- `app/routers/pessoas.py:193`, `app/routers/atendimento.py:1104`, `app/routers/mensageria.py:417`, `app/routers/whatsapp.py:196` — todos fazem `ip = request.client.host if request.client else None` para gravar IP na trilha de auditoria/registros. Depois da correção de Nginx, esses quatro pontos passam a receber o IP real automaticamente — **não precisam de nenhuma alteração de código**, ver Diagnóstico §3.2.
- `docs/runbook_perf_fase4_cloudflare.md:32-37` — seção "4. Rate limiting", descreve `qion-login-bruteforce` com números desatualizados (Lote 3).
- `docs/baseline_performance.md:122-128` — registro dos números realmente aplicados e validados ao vivo na zona `qion.site` (fonte de verdade para a correção do Lote 3).
- `requirements.txt` — confirma `uvicorn[standard]>=0.29.0`; usado no Diagnóstico §3.2 para justificar por que este prompt não mexe em `start.py`.

### 3. Diagnóstico / Estado atual já verificado

1. **Nenhum arquivo do repositório declara `set_real_ip_from`/`real_ip_header`** (grep vazio em `.conf`/`.tmpl`/`.md`). Toda a infraestrutura de produção do QiON fica atrás da Cloudflare (`Full (strict)` já ativo), então `$remote_addr` no Nginx é hoje sempre um IP de borda da Cloudflare — nunca o IP do paciente/profissional que está de fato acessando.
2. **Não é necessário alterar `start.py`/Uvicorn.** Verificação feita por introspecção direta do pacote instalado (`uvicorn==0.30.0`, compatível com o pin do projeto): `uvicorn.config.Config.__init__` já define `proxy_headers: bool = True` por padrão, e quando `forwarded_allow_ips` não é passado explicitamente, o próprio `Config` resolve o valor para `os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1")` — ou seja, o Uvicorn já confia por padrão nos cabeçalhos `X-Forwarded-*` vindos de `127.0.0.1` (o Nginx local, tanto no fluxo clássico quanto no multicliente). Uma tentativa anterior de resolver um sintoma adjacente (esquema `http`/`https` incorreto em link de convite, `docs/archive/prompt_identity_convites_usuarios.md:33,38`) havia registrado a suposição de que faltava `proxy_headers=True` no Uvicorn e decidido não mexer nisso por ser "mudança de infraestrutura maior" — essa suposição estava incompleta: o Uvicorn já está correto: **o único elo que falta é o Nginx corrigir `$remote_addr` (e por consequência `X-Forwarded-For`/`X-Real-IP`) antes de repassar para o Uvicorn**, usando o módulo `ngx_http_realip_module` com o cabeçalho `CF-Connecting-IP` que a Cloudflare já envia.
3. **HSTS não existe em nenhuma camada** — grep vazio por `Strict-Transport-Security` em todo o repositório. O `Always Use HTTPS` já ativo na Cloudflare força um redirect de borda, mas não é HSTS (não envia o cabeçalho ao navegador, não tem efeito em conexões subsequentes).
4. **`docs/runbook_perf_fase4_cloudflare.md:32-34` descreve uma regra que não é a que está de fato ativa.** A regra real, aplicada via API e validada ao vivo (`docs/baseline_performance.md:122-128`), é **2 requisições / 10 segundos por IP → bloqueio de 10 segundos** (não "10 requests / 1 min → bloqueio de 10 min" como o runbook ainda diz) — o plano Free da Cloudflare só aceita `period=10s` com `mitigation_timeout` igual ao `period`, e a API rejeitou os números originais do runbook.
5. **Lista oficial de IPs da Cloudflare** (necessária para `set_real_ip_from`) obtida diretamente de `cloudflare.com/ips-v4` e `cloudflare.com/ips-v6` nesta revisão — ver valores completos no Lote 1. Essa lista muda raramente, mas pode ficar desatualizada com o tempo; não há hoje nenhuma rotina de verificação de frescor para ela no projeto (diferente do que já existe para a versão da Graph API do WhatsApp, `scripts/check_whatsapp_api_freshness.py`) — considerar como melhoria futura, fora do escopo mínimo deste prompt.

### 4. Decisões a confirmar

- **D1 — HSTS:** aplicar `Strict-Transport-Security: max-age=15552000; includeSubDomains` (180 dias) **sem** `preload`. Recomendo não usar `preload` agora porque a submissão à lista de preload dos navegadores é de reversão lenta/difícil, e o domínio ainda está em fase beta pré-lançamento (`docs/runbook_deploy_producao_beta.md`). Confirmar `max-age` e a decisão de adiar `preload`.
- **D2 — Escopo do fix de IP real:** aplicar em **ambos** os fluxos (clássico `deploy/nginx.conf`+`deploy/nginx-http.conf` e multicliente `deploy/cloud-init-cliente.yaml.tmpl`) na mesma leva, já que são estruturalmente idênticos nesse ponto e o objetivo (IP correto na trilha de auditoria) vale igualmente para os dois. Confirmar, ou restringir a só um fluxo se houver razão de negócio para isso.
- **D3 — Correção do runbook:** além de corrigir os números na seção 4, atualizar também o comando de validação da seção 3 (hoje "11 POSTs de login em 1 min → 11º responde 429") para refletir a regra real ("3 POSTs de login em 10 s → 3º responde 429", coerente com o que `docs/baseline_performance.md:127-128` já registrou como validado). Confirmar.

### 5. Plano de Execução em Lotes

**Lote 1 — Nginx, fluxo clássico (`deploy/nginx-http.conf` + `deploy/nginx.conf`):**

1. Em `deploy/nginx-http.conf`, ao final do arquivo (após a linha 18), adicionar bloco de restauração de IP real:
   ```nginx
   # Restaura o IP real do cliente a partir do cabeçalho CF-Connecting-IP,
   # confiando apenas em conexões que chegam de um IP de borda da Cloudflare
   # (lista oficial: cloudflare.com/ips-v4 e ips-v6 — revisar periodicamente).
   set_real_ip_from 173.245.48.0/20;
   set_real_ip_from 103.21.244.0/22;
   set_real_ip_from 103.22.200.0/22;
   set_real_ip_from 103.31.4.0/22;
   set_real_ip_from 141.101.64.0/18;
   set_real_ip_from 108.162.192.0/18;
   set_real_ip_from 190.93.240.0/20;
   set_real_ip_from 188.114.96.0/20;
   set_real_ip_from 197.234.240.0/22;
   set_real_ip_from 198.41.128.0/17;
   set_real_ip_from 162.158.0.0/15;
   set_real_ip_from 104.16.0.0/13;
   set_real_ip_from 104.24.0.0/14;
   set_real_ip_from 172.64.0.0/13;
   set_real_ip_from 131.0.72.0/22;
   set_real_ip_from 2400:cb00::/32;
   set_real_ip_from 2606:4700::/32;
   set_real_ip_from 2803:f800::/32;
   set_real_ip_from 2405:b500::/32;
   set_real_ip_from 2405:8100::/32;
   set_real_ip_from 2a06:98c0::/29;
   set_real_ip_from 2c0f:f248::/32;
   real_ip_header CF-Connecting-IP;
   real_ip_recursive on;
   ```
   Isso aplica-se automaticamente a todos os `server{}` carregados no host (inclusive o de `deploy/nginx.conf`), sem precisar repetir em cada um.

2. Em `deploy/nginx.conf`, dentro do bloco `server { listen 443 ssl; ... }` (L9-16), logo após `ssl_prefer_server_ciphers off;` (L16) e antes do comentário de `client_max_body_size` (L18-19), adicionar:
   ```nginx
   add_header Strict-Transport-Security "max-age=15552000; includeSubDomains" always;
   ```
   (valor de D1; usar `always` para que o cabeçalho seja enviado mesmo em respostas de erro). Não adicionar no bloco `server { listen 80; ... }` (L3-7) — esse bloco só redireciona, HSTS não tem efeito em resposta HTTP simples.

**Lote 2 — Nginx, fluxo multicliente (`deploy/cloud-init-cliente.yaml.tmpl`):**

1. Dentro do bloco `server { listen 443 ssl; ... }` (L50-83), logo após `ssl_prefer_server_ciphers off;` (L57), adicionar o **mesmo** bloco `set_real_ip_from`/`real_ip_header`/`real_ip_recursive` do Lote 1 (aqui dentro do `server{}`, já que este template não tem um contexto `http` compartilhado equivalente ao `nginx-http.conf`) e a mesma linha `add_header Strict-Transport-Security ...` do Lote 1, antes de `client_max_body_size 50M;` (L59).
2. Atenção à indentação do YAML (bloco `content: |` com indentação literal, L42 em diante) — manter o nível de indentação das linhas vizinhas exatamente, já que é um heredoc YAML, não um arquivo `.conf` solto.
3. O comentário da L43 (`# Gerado a partir de deploy/nginx-cliente.conf.tmpl...`) é histórico — esse arquivo **não existe** no repositório (confirmado por busca; `deploy/nginx-cliente.conf.tmpl` não está presente). O bloco embutido no cloud-init (L40-83) é a única fonte real hoje; aplicar a mudança diretamente ali, como descrito acima.

**Lote 3 — Documentação (`docs/runbook_perf_fase4_cloudflare.md`):**

1. Seção "2. WAF e proteção", item 4 (L32-34): substituir a descrição da regra `qion-login-bruteforce` de "10 requests / 1 min por IP → Block por 10 min" para "2 requisições / 10 s por IP → Block por 10 s", incluindo uma nota entre parênteses citando a limitação do plano Free (period deve ser 10s, mitigation_timeout igual ao period) que motivou o ajuste — referenciar `docs/baseline_performance.md` como fonte.
2. Seção "3. Validação" (L44-49, comando de rate limit): ajustar o comentário de "11 POSTs de login em 1 min → 11º responde 429" para "3 POSTs de login em 10 s → 3º responde 429" (D3).
3. Não alterar mais nada nesse arquivo (regras de cache, WAF, SSL/TLS já estão corretas e batem com o estado real).

### 6. Testes

- Não há suíte automatizada de Nginx no projeto (pytest cobre só `app/`); a validação de sintaxe (`nginx -t`) só é possível num host com Nginx instalado — **não é possível rodar isso neste ambiente de desenvolvimento**. Antes de aplicar em qualquer VPS real, rodar manualmente `nginx -t` após copiar os arquivos alterados, e só então `systemctl reload nginx`.
- Rodar a suíte `pytest` completa e `python scripts/check_conformance.py` (saída 0) ao final do lote, como checagem de regressão padrão do projeto — nenhum arquivo Python é tocado por este prompt, então o resultado esperado é idêntico ao estado anterior (nenhuma falha nova).
- Validação funcional (manual, em VPS real, não automatizável por este prompt):
  ```bash
  # IP real restaurado — checar o log de acesso do Nginx depois do deploy;
  # $remote_addr deve deixar de ser um IP de faixa Cloudflare.
  # HSTS presente:
  curl -sI https://app.qion.site/identity/login | grep -i strict-transport-security
  ```

### 7. Critérios de aceite

- [ ] `deploy/nginx-http.conf` com o bloco `set_real_ip_from`/`real_ip_header CF-Connecting-IP`/`real_ip_recursive on` completo (15 faixas IPv4 + 7 IPv6).
- [ ] `deploy/nginx.conf` com `add_header Strict-Transport-Security "max-age=15552000; includeSubDomains" always;` no bloco `:443`, e **não** no bloco `:80`.
- [ ] `deploy/cloud-init-cliente.yaml.tmpl` com as mesmas duas mudanças, dentro do bloco `:443` embutido, respeitando a indentação YAML.
- [ ] `docs/runbook_perf_fase4_cloudflare.md` com os números corretos do rate limit (2 req/10s, bloqueio 10s) nas seções 2 e 3.
- [ ] `pytest` verde e `check_conformance.py` saída 0 (nenhuma mudança esperada nesses resultados, é checagem de regressão).
- [ ] Nenhuma alteração em `start.py`, `app/`, ou em qualquer regra/configuração no painel da Cloudflare.

### 8. Guardrails

- Escopo mínimo: só os três arquivos de config/documentação listados. Não mexer em `start.py`, não introduzir `proxy_headers`/`forwarded_allow_ips` explícitos no Uvicorn (já são o padrão de fábrica, ver Diagnóstico §3.2) — isso seria redundante e aumentaria a superfície de mudança sem necessidade.
- Não recriar, sobrepor ou remover nenhuma regra já ativa no painel Cloudflare (Cache Rules, WAF, Rate Limiting, Bot Fight Mode) — este prompt não tem escopo de painel/API Cloudflare, só de repositório.
- Não tocar no bug de cache-busting da logomarca nas páginas de auth standalone — já tem prompt próprio (`docs/archive/prompt_fix_cache_busting_paginas_standalone.md`), fora de escopo aqui.
- Em ambiguidade real (por exemplo, se `deploy/nginx-cliente.conf.tmpl` existir e divergir do bloco embutido no cloud-init), perguntar antes de decidir.
- Nunca expor segredos (nenhum arquivo tocado aqui deveria conter algum, mas confirmar antes de commitar).
- Commits convencionais: `fix(nginx): restaurar IP real do cliente via Cloudflare` / `feat(nginx): adicionar HSTS na origem` / `docs(cloudflare): corrigir números do rate limit no runbook`.

## FIM DO PROMPT
