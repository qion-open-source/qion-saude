# Configuração — Variáveis de Ambiente

As variáveis de ambiente do QiON são carregadas a partir do arquivo `.env` na raiz do projeto
(via `python-dotenv`). O arquivo `.env.example` contém o esqueleto sem segredos e é versionado;
o `.env` real nunca deve ser comitado (está no `.gitignore`).

## Variáveis de aplicação (`QUION_*`)

| Variável | Descrição | Default | Obrigatória | Obs. |
|---|---|---|---|---|
| `QUION_HOST` | Endereço onde o Uvicorn escuta | `127.0.0.1` | Não | Use `0.0.0.0` em VPS com nginx |
| `QUION_PORT` | Porta do servidor | `8000` | Não | |
| `QUION_PUBLIC_BASE_URL` | URL pública da instância, sem barra final (QR Code/link de verificação de documentos assinados e link de pagamento da cobrança via WhatsApp) | `""` | Não | Vazia em dev local; em VPS é necessária para a cobrança via WhatsApp (ex.: `https://app.qion.site`) |
| `QUION_TIMEOUT_FASE1` | Timeout (s) para o banco abrir no bootstrap | `60` | Não | |
| `QUION_TIMEOUT_FASE2` | Timeout (s) para a app responder no `/health` | `120` | Não | |
| `QUION_CONTACT_EMAIL` | E-mail enviado como User-Agent na geocodificação | `""` | Não | |
| `QUION_ADMIN_SECRET` | Segredo que assina a sessão de quem entra no sistema | `""` | **Sim** | segredo. Vazio, de exemplo ou com menos de 32 caracteres: o sistema não inicia. Gere com `python -c "import secrets; print(secrets.token_hex(32))"`. Trocar o valor encerra todas as sessões |
| `QUION_PRIMEIRO_ACESSO_HASH` | Hash SHA-256 do código de primeiro acesso de uso único exigido pelo `/identity/setup` | `""` | **Sim** para o primeiro cadastro | Vazio = `/identity/setup` bloqueado (403). Os provisionadores preenchem; à mão: `python deploy/codigo_primeiro_acesso.py` |
| `QUION_SESSION_TTL_HORAS` | Duração da sessão autenticada em horas | `8` | Não | Use `168` (1 semana) em VPS |
| `QUION_DATA_DIR` | Caminho absoluto do diretório de dados (banco, anexos, uploads) | `""` | Não | Sem ela, o fallback é `<raiz_projeto>/data/` |
| `QUION_SECURE_COOKIES` | Ativa flag `Secure` nos cookies de sessão | `false` | Não | Deve ser `true` em produção HTTPS |
| `QUION_WAPP_TOKEN` | Token de acesso da Meta WhatsApp Business API | `""` | Não | segredo |
| `QUION_WAPP_PHONE_ID` | Phone Number ID do WhatsApp Business | `""` | Não | |
| `QUION_WAPP_VERIFY_TOKEN` | Token de verificação do webhook WhatsApp | `""` | Não | segredo |
| `QUION_WAPP_WEBHOOK_SECRET` | Secret de assinatura do webhook WhatsApp | `""` | Não | segredo |
| `QUION_WAPP_WABA_ID` | WhatsApp Business Account ID | `""` | Não | |
| `QUION_WAPP_FERNET_KEY` | Chave Fernet para criptografia das mensagens | `""` | Não | segredo · **auto-gerada** na 1ª execução |
| `QUION_PAGAMENTOS_FERNET_KEY` | Chave Fernet para as credenciais do Asaas cifradas no banco (cobrança por link de pagamento) | `""` | Não | segredo · **auto-gerada** no 1º uso |
| `QUION_COBRANCA_HABILITADA` | Liga a cobrança por link de pagamento (Asaas) neste servidor | `false` | Não | Só `true` liga; ver `docs/runbook_homologacao_pagamentos_asaas_sandbox.md` |
| `QUION_EMAIL_FERNET_KEY` | Chave Fernet para a API key do Brevo cifrada no banco (recuperação de senha por e-mail) | `""` | Não | segredo · **auto-gerada** no 1º uso |
| `QUION_ICP_FERNET_KEY` | Chave Fernet para criptografia dos certificados ICP | `""` | Não | segredo · **auto-gerada** na 1ª execução |
| `QUION_TSA_URL` | URL da Autoridade de Carimbo do Tempo (TSA) | `http://timestamp.iti.gov.br/` | Não | |
| `QUION_ICP_TRUST_BUNDLE_PATH` | Caminho para bundle de certificados raiz ICP-Brasil | `""` | Não | Vazio = usa o bundle padrão do sistema |
| `QUION_ICP_CHAIN_URL` | URL do arquivo compactado da cadeia ICP-Brasil (ZIP) | `""` | Não | Usado por `icp_bundle.py build --url`; URL volátil — configure conforme ITI |
| `QUION_IMPLANTACAO_SUPORTE_EMAIL` | E-mail do suporte QiON notificado no início, na conclusão e na falha de cada migração `--executar` | `""` | Não | Vazio desabilita o envio (não bloqueia a migração) |
| `QUION_MARCA_NOME` | Nome exibido nas telas, e-mails, mensagens de WhatsApp, PDFs e motivo da assinatura digital | `""` | Não | 2 a 20 caracteres (letras, números, espaço, `. & ' -`); vazio ou inválido = `QiON`; forks trocam o nome (`docs/licenciamento.md`); o administrador pode trocar pelo card "Identidade do sistema" de Configurações, que vale sobre esta variável |
| `QUION_SUPORTE_NOME` | Nome de quem dá suporte à instalação ("contate o suporte …" e notificações de importação) | `""` | Não | Mesmas regras; vazio ou inválido = `QiON` |
| `QUION_MARCA_DIR` | Pasta (caminho absoluto) com `icone.png`, `logo.png`, `favicon.png`, `icon-192.png` e `icon-512.png`, que substitui `app/static/img/marca/` | `""` | Não | Vazio usa os arquivos oficiais; pasta inexistente impede a inicialização; o administrador pode trocar as imagens pelo card "Identidade do sistema" de Configurações, que valem sobre esta pasta |
| `QUION_CODIGO_FONTE_URL` | Endereço do código-fonte mostrado na página pública `/sobre` (AGPLv3, §13) | `""` | Não | Vazio ou inválido (sem `https://`/`http://`) = `https://github.com/qion-open-source/qion-saude`; quem roda versão modificada aponta para o próprio código |

## Assinatura ICP-Brasil

### Níveis de assinatura disponíveis

O nível de assinatura PAdES é determinado automaticamente no startup e logado como `ICP-Brasil: nível de assinatura → <nível>`:

| Configuração | Nível |
|---|---|
| `QUION_TSA_URL` vazia, com ou sem bundle | **PAdES B-B** |
| Com `QUION_TSA_URL` | **PAdES B-T** |
| Com `QUION_TSA_URL` + bundle válido | **PAdES B-LT (LTV)** |

O B-LT busca na rede o emissor e a revogação pelos endereços escritos nos certificados. Desde o item 25.5, essa busca só
acontece quando o certificado de quem assina encadeia, pelas ACs que vieram no PFX ou pelas do bundle, numa AC do
bundle; senão a assinatura fica em B-T e o log diz `Certificado fora das raízes ICP-Brasil do pacote`.

A assinatura ICP é **opcional**: o sistema inicia normalmente mesmo sem nenhuma variável configurada.

### Instalar o bundle ICP-Brasil (`deploy`)

O subcomando `deploy` é a forma recomendada: instala o bundle **atomicamente** (`tmp` + `os.replace`),
faz backup do anterior (`.bak`), verifica se o conjunto de certificados mudou antes de reescrever
(**freshness check**) e grava `QUION_ICP_TRUST_BUNDLE_PATH` no `.env` de forma idempotente.

**Opção A — Download automático** (URL oficial do ITI, HTTPS + domínio gov.br obrigatórios):

```bash
python scripts/icp_bundle.py deploy --url https://acraiz.icpbrasil.gov.br/credenciadas/CertificadosAC-ICP-Brasil/ACcompactado.zip
```

A URL é volátil. Se mudar, consulte <https://www.gov.br/iti/> → Repositório → Cadeias de Certificados.

**Opção B — Offline** (recomendado em ambientes sem acesso à internet ou com firewall):

1. Acesse <https://www.gov.br/iti/> e baixe o ZIP da cadeia ICP-Brasil manualmente
2. Execute:

```bash
python scripts/icp_bundle.py deploy --from-archive cadeia_icp.zip
# ou, se já tiver extraído o ZIP:
python scripts/icp_bundle.py deploy --from-dir pasta_com_certs/
```

Após o deploy, `data/icp_brasil_bundle.pem` é criado e `QUION_ICP_TRUST_BUNDLE_PATH` é gravado no `.env`.
O bundle **nunca é versionado** (`data/` e `*.pem` estão no `.gitignore`).

### Montar o bundle sem instalar (`build`)

Para gerar um bundle em caminho customizado sem atualizar o `.env`:

```bash
python scripts/icp_bundle.py build --from-archive cadeia_icp.zip --out /caminho/bundle.pem
```

### Validar a configuração ICP

```bash
python scripts/icp_bundle.py validate
```

Verifica `QUION_ICP_FERNET_KEY`, `QUION_TSA_URL` e `QUION_ICP_TRUST_BUNDLE_PATH`, reportando OK / aviso / erro para cada variável. Retorna código de saída 0 se não houver erros duros.

### Renovação mensal automática

A cadeia ICP-Brasil é atualizada pelo ITI periodicamente. O script `scripts/icp_schedule.py`
registra uma **tarefa mensal** (dia 1, 05:00, depois do backup e da manutenção mensal do banco) que chama `icp_bundle.py deploy` usando o Python da
venv com caminhos absolutos — sem dependência de PATH global.

#### Instalar o agendamento

```bash
python scripts/icp_schedule.py install
```

- **Windows:** não suportado — o comando sai com código `1`; rode `icp_bundle.py deploy` manualmente.
- **Linux/VPS:** adiciona uma entrada cron para o usuário atual. Log redirecionado para
  `data/logs/icp_refresh.log` dentro do repositório.

O comando é **idempotente**: reinstalar substitui a tarefa existente sem duplicar.

#### Verificar situação

```bash
python scripts/icp_schedule.py status
```

Exibe os detalhes da tarefa registrada (ou avisa se não existir). Retorna código de saída `0` se
encontrada, `1` se ausente.

#### Remover o agendamento

```bash
python scripts/icp_schedule.py uninstall
```

Remove a tarefa com segurança; se não existir, encerra sem erro (idempotente).

#### O que a tarefa executa

```
<venv>/bin/python scripts/icp_bundle.py deploy
```

com `cwd` no diretório raiz do repositório. O subcomando `deploy` já é idempotente e não-fatal:
falha de rede gera apenas log e saída `1`, sem interromper a aplicação. A fonte do bundle deve
estar configurada via `QUION_ICP_CHAIN_URL` no `.env` ou, alternativamente, o bundle pode ser
atualizado manualmente com `--from-archive` ou `--from-dir` (ver seção acima).

### Política de segurança no download

O subcomando `deploy` (e `build --url`) aplica as seguintes restrições:

- **HTTPS obrigatório**: URLs `http://` são rejeitadas imediatamente.
- **Whitelist de domínio**: apenas `*.gov.br` e `acraiz.icpbrasil.gov.br` são aceitos; redirecionamentos para outros domínios são bloqueados.
- **Verificação de integridade**: o SHA-512 do ZIP é comparado contra o `hashsha512.txt` publicado pelo ITI no mesmo servidor. Se a lista não puder ser lida ou não trouxer o hash do ZIP, o download falha (`--skip-hash-check` só para diagnóstico). Como o hash vem do mesmo servidor e pelo mesmo canal do ZIP, a checagem protege contra arquivo corrompido ou truncado, não contra adulteração; quem protege contra adulteração é a lista de raízes (abaixo).
- **Certificado do site conferido**: o download usa a conferência normal do certificado do site, sem exceção (desde 02/12/2026 o `acraiz.icpbrasil.gov.br` usa um certificado aceito pelo sistema). Se a conferência falhar, o download falha e o bundle instalado continua valendo.
- **Raízes aceitas**: só entram no bundle as raízes da lista e as ACs cuja assinatura confere até uma delas, também em `--from-dir` e `--from-archive` (seção seguinte).
- **Caminho offline recomendado** em ambientes sensíveis: use `--from-dir` ou `--from-archive`.

### Raízes aceitas no bundle

Item 19.46 do Backlog QiON. `scripts/icp_bundle.py` guarda em `_RAIZES_ICP` as impressões digitais SHA-256 das
AC-Raiz da ICP-Brasil aceitas (hoje v5, v6, v7, v10, v11 e v12). Em `build`, `deploy` e `validate`:

- raiz fora da lista é descartada, com aviso no log que traz o nome e a impressão digital;
- AC intermediária só entra se a assinatura dela confere com a chave do emissor, subindo até uma raiz da lista;
  a que não confere é descartada com aviso (os nomes são comparados sem diferença de caixa nem de codificação
  do texto);
- sem nenhuma raiz da lista na fonte, o comando falha e o bundle instalado continua valendo;
- no `validate`, raiz fora da lista ou AC sem cadeia no bundle instalado é erro.

Na tarefa mensal (`deploy`), o aviso de raiz ou AC descartada e a falha do comando também vão para o aviso do
backup no Healthchecks (`/fail` com o texto, a mesma URL de `/etc/qion/backup-heartbeat.url`); servidor sem esse
arquivo fica só com o log. Ver `docs/runbook_monitoramento.md` §8.

**Quando o ITI publicar uma raiz nova** (o aviso traz "raiz fora da lista descartada"):

1. Baixar o `.crt` da raiz nova na página "Repositório AC-Raiz" do ITI
   (<https://www.gov.br/iti/pt-br/assuntos/repositorio/repositorio-ac-raiz>).
2. Calcular a impressão digital: `openssl x509 -in <arquivo>.crt -inform DER -noout -fingerprint -sha256`
   (se o arquivo for PEM, sem `-inform DER`).
3. Conferir que ela é a mesma do aviso e, quando houver, numa segunda fonte (por exemplo, a lista do Microsoft
   Trusted Root Program).
4. Acrescentar a impressão digital (minúscula, sem `:`) e o nome da raiz em `_RAIZES_ICP`, com o teste
   `tests/scripts/test_icp_bundle_raizes.py::test_lista_tem_as_6_raizes_vigentes_do_iti` ajustado, por PR.
   Raiz vencida pode sair da lista na mesma PR.

---

## Exemplos de configuração

### Desenvolvimento local (Windows)

```ini
QUION_DATA_DIR=C:\Dev\qion\data
QUION_HOST=127.0.0.1
QUION_PORT=8000
QUION_ADMIN_SECRET=<valor de secrets.token_hex(32)>
QUION_SESSION_TTL_HORAS=8
QUION_SECURE_COOKIES=false
```

### VPS (produção)

```ini
QUION_DATA_DIR=/var/qion/data
QUION_HOST=127.0.0.1
QUION_PORT=8000
QUION_ADMIN_SECRET=<valor de secrets.token_hex(32)>
QUION_PRIMEIRO_ACESSO_HASH=<hash mostrado por deploy/codigo_primeiro_acesso.py>
QUION_SESSION_TTL_HORAS=168
QUION_SECURE_COOKIES=true
```
