# Gestão de Segredos — sops + age

O `.env` de desenvolvimento é versionado de forma cifrada em `.env.dev.enc`, usando
[sops](https://github.com/getsops/sops) com o backend [age](https://github.com/FiloSottile/age).
`sops` cifra só os **valores**; os nomes das variáveis ficam legíveis no `git diff`, o que permite
ver quais chaves mudaram ao longo do tempo sem nunca expor um valor.

**Escopo: o `.env` de desenvolvimento (`.env.dev.enc`, este documento, machine local) e o cofre de
operação (`qion-operacao`, § abaixo — credenciais de provedor de nuvem por conta de cliente e da
Cloudflare da QiON, lido pelos scripts de `deploy/`).** `/opt/qion/.env` no VPS de produção de cada
cliente continua sendo gerido manualmente (`nano` + `chmod 600`, ver
`docs/runbook_deploy_producao_beta.md` §3.6) — decisão e execução de estender o cofre para lá ficam
para uma sessão futura com acesso SSH às instâncias.

## Ferramentas

- `sops` — cifra/decifra o `.env` mantendo os nomes de variável legíveis.
- `age` — backend de criptografia assimétrica usado pelo `sops` (par de chaves pública/privada).
- Instalados via `winget install --id SecretsOPerationS.SOPS -e` e `winget install --id
  FiloSottile.age -e`.

## Onde fica a chave privada

A chave privada `age` desta máquina fica em `%USERPROFILE%\.age\qion-env.key`, **fora do
repositório** (mesmo padrão já usado para a chave SSH de deploy, `~/.ssh/qion_deploy`). Nunca é
commitada. Backup dessa chave (ex. em gerenciador de senhas) é responsabilidade manual do
operador — sem backup da chave privada, o `.env.dev.enc` cifrado se torna irrecuperável.

O destinatário (chave pública `age`) autorizado a decifrar está registrado em `.sops.yaml`, na raiz
do projeto — esse arquivo é versionado normalmente (a chave pública não é secreta).

## Decriptar numa máquina existente

Com a chave privada já presente em `%USERPROFILE%\.age\qion-env.key`:

```powershell
$env:SOPS_AGE_KEY_FILE = "$env:USERPROFILE\.age\qion-env.key"
sops decrypt --input-type dotenv --output-type dotenv .env.dev.enc > .env
```

O `.env` resultante tem os mesmos comentários e pares `chave=valor`, na mesma ordem e com os mesmos
valores do original (validado por `diff` completo, não só contagem) — **mas sem as linhas em
branco** usadas só para separação visual. O codec `dotenv` do `sops` não modela linha em branco;
isso é puramente cosmético, sem efeito funcional (nem `python-dotenv` nem o parser de
`EnvironmentFile` do systemd dão importância a linhas em branco). Reintroduzir as linhas em branco
manualmente depois de decriptar é só estética, não é necessário para o `.env` funcionar.

## Onboarding de uma máquina nova / segundo operador

1. Instalar `sops` e `age` (`winget install --id SecretsOPerationS.SOPS -e` /
   `winget install --id FiloSottile.age -e`).
2. Gerar um par de chaves `age` próprio: `age-keygen -o "$env:USERPROFILE\.age\qion-env.key"`.
   **Nunca reusar a chave privada de outra máquina/operador** — cada operador tem seu próprio par.
3. Enviar a **chave pública** (linha `Public key: age1...` impressa por `age-keygen`, ou o
   comentário `# public key:` dentro do arquivo gerado) para quem já tem acesso ao segredo — a
   chave pública não é sensível e pode trafegar por qualquer canal (chat, e-mail).
4. Quem já tem acesso adiciona o novo destinatário em `.sops.yaml` (lista `age:` em
   `creation_rules`, um por linha ou separados por vírgula, conforme a sintaxe do `sops`) e roda:
   ```powershell
   sops updatekeys .env.dev.enc
   ```
   Isso recifra as chaves de sessão do arquivo para incluir o novo destinatário, sem precisar
   decifrar e recifrar o conteúdo inteiro.
5. Commitar o `.sops.yaml` atualizado e o `.env.dev.enc` recifrado.
6. O novo operador agora consegue decriptar normalmente com sua própria chave privada.

## Girar uma chave comprometida

Se a chave privada `age` de um operador for exposta (ex. laptop perdido, vazamento):

1. Gerar um novo par de chaves `age` para esse operador (`age-keygen -o <novo-arquivo>`).
2. Remover a chave pública antiga de `.sops.yaml` e adicionar a nova.
3. Rodar `sops updatekeys .env.dev.enc` para recifrar com o novo conjunto de destinatários — isso
   revoga o acesso da chave antiga ao **próximo** `.env.dev.enc`, mas não desfaz o fato de que a
   chave antiga já teve acesso ao conteúdo até o momento da rotação.
4. Se os **valores** dentro do `.env` (não só a chave `age`) foram potencialmente expostos junto
   (ex. o laptop tinha o `.env` decifrado em disco), rotacionar também os segredos reais
   (`QUION_ADMIN_SECRET`, tokens do WhatsApp, chaves Fernet, etc.) nos sistemas de origem, atualizar
   o `.env` local com os novos valores e recifrar (`sops encrypt ...`, ver abaixo).
5. Apagar a chave privada antiga de onde estiver.
6. Commitar o `.sops.yaml` e o `.env.dev.enc` atualizados.

## Adicionar uma variável nova ao fluxo cifrado

1. Rodar a checagem de frescor (seção "Sincronizar o cofre com o .env local"); se der AVISO,
   sincronizar antes, porque decriptar por cima do `.env` apaga o que só existe nele. Depois,
   decriptar o `.env.dev.enc` atual para `.env` (ver seção acima).
2. Editar o `.env` local, adicionar a variável nova.
3. Recifrar (usar `--output` + `--filename-override`, não redirecionamento `>` do shell — nesta
   versão do `sops`, o `path_regex` de `.sops.yaml` só casa contra o nome que o `sops` recebe como
   argumento/override, nunca contra o destino de um `>`; sem `--filename-override`, o `sops` tenta
   casar `path_regex` contra `.env`, que nunca bate):
   ```powershell
   sops encrypt --filename-override .env.dev.enc --output .env.dev.enc --input-type dotenv --output-type dotenv .env
   ```
4. Conferir que o `git diff` de `.env.dev.enc` mostra o nome da nova chave em claro (esperado) e
   nenhum valor em claro (nem o novo, nem os antigos).
5. Commitar `.env.dev.enc`. Nunca commitar o `.env` em si (já é ignorado por `.gitignore`).

## Remover uma variável do fluxo cifrado

Se o `.env` local tiver chaves ou valores que o cofre não tem, **não** recifre a partir do `.env`:
isso levaria ao cofre mudanças que não foram decididas. Decifre o próprio cofre para um arquivo
temporário fora do repositório, tire só as linhas da variável e recifre a partir desse arquivo:

1. `sops decrypt --input-type dotenv --output-type dotenv --output <tmp>/antes.env .env.dev.enc`
2. Gerar `<tmp>/depois.env` sem as linhas da variável (script que não imprime valores), gravado em
   LF e sem `\r` nos valores (ver a seção seguinte).
3. `sops encrypt --filename-override .env.dev.enc --output .env.dev.enc --input-type dotenv --output-type dotenv <tmp>/depois.env`
4. Decifrar de novo para `<tmp>/conferencia.env` e comparar com `antes.env` só por nomes de chave e
   igualdade de valores (sem imprimir valor); conferir que nenhuma chave ficou com valor em claro.
5. Apagar `<tmp>`, remover a mesma linha do `.env` local à mão e commitar só o `.env.dev.enc`.

O `git diff` de `.env.dev.enc` muda todas as linhas de valor cifrado, porque o sops gera nova chave
de dados; o que importa é a conferência do passo 4. Precedente: item 19.22/19.25 (variáveis do túnel).

## Sincronizar o cofre com o .env local

O app grava sozinho no `.env` as chaves Fernet que gera na primeira vez que precisa delas (WhatsApp,
certificado ICP, pagamentos, e-mail), e o cofre não acompanha. Se o `.env` se perder com o cofre
defasado, as credenciais cifradas no banco de dev com essas chaves ficam ilegíveis.

**Rotina de frescor:** `.venv/Scripts/python.exe scripts/check_cofre_env_freshness.py --valores`
compara os nomes e, com a chave age, os valores (decifra só em memória e imprime só nomes; sem
`--valores`, compara só os nomes e não precisa da chave). Roda no Passo 8.6 de
`docs/prompt_governanca_versao.md` a cada release, e também depois de configurar pela primeira vez um
módulo que gera chave e antes de decriptar o cofre por cima do `.env`.

Quando der AVISO:

1. Decidir, chave por chave, qual lado vale. "só no .env local" e "valor no cofre com \r no fim" se
   sincronizam sem decisão; "valor diferente" e "só no cofre" exigem decisão do operador antes.
2. Decifrar o cofre para `<tmp>/antes.env`, fora do repositório.
3. Gerar `<tmp>/depois.env` a partir de `antes.env`, acrescentando ou trocando só as chaves decididas
   com o valor do `.env` local. Gravar em LF e sem `\r` nos valores (em Python, ler e gravar em
   bytes): o codec `dotenv` do sops guarda dentro do valor o `\r` de um arquivo CRLF.
4. Recifrar com `--filename-override` e `--output` (seção "Adicionar uma variável nova").
5. Rodar de novo a checagem com `--valores` (esperado: OK de nomes e valores), apagar `<tmp>` e
   commitar só o `.env.dev.enc`.

Precedente: item 19.26 (as chaves Fernet de pagamentos e de e-mail, e o `\r` que o item 19.25 deixou
nos valores).

## Verificação rápida de que a proteção é real

Sem acesso à chave privada, a decriptação deve falhar — não deve haver nenhum caminho que
recupere os valores sem a chave `age` correspondente a um destinatário de `.sops.yaml`:

```powershell
$env:SOPS_AGE_KEY_FILE = "caminho-que-nao-existe"
sops decrypt --input-type dotenv --output-type dotenv .env.dev.enc
# esperado: erro de decriptação, nenhum valor impresso
```

## Cofre de operação (`qion-operacao`)

Decisão de Augusto (28/09/2026, item 19.16): cada cliente do QiON tem a própria conta no provedor
de nuvem (Vultr, DigitalOcean); as credenciais dessas contas, e as da Cloudflare da própria QiON,
ficam num **repositório privado separado** do `qion` — `qion-operacao` — cifradas com o mesmo
mecanismo sops+age descrito acima, mas num cofre à parte. Separado porque o código do `qion` será
publicado sob AGPLv3 até 02/01/2027, como cópia limpa em `qion-open-source/qion-saude` gerada a partir
dele: nada de credencial de cliente pode estar em código que vai a público, nem mesmo cifrado.

**Onde fica:** clonado ao lado de `qion`, em `C:\Dev\qion-operacao` — ou em qualquer outro caminho,
apontado pela variável `QION_OPERACAO_DIR`. Os scripts de `deploy/` (`deploy/contas_provedor.py`)
resolvem o diretório nessa ordem: `QION_OPERACAO_DIR` se definida, senão a pasta irmã
`qion-operacao`.

**`.sops.yaml` próprio**, na raiz do `qion-operacao` — mesma sintaxe do `.sops.yaml` do `qion`
(`path_regex: \.env\..*\.enc$`), mesmo(s) destinatário(s) `age` (mesma chave privada em
`%USERPROFILE%\.age\qion-env.key`, mesmo `SOPS_AGE_KEY_FILE`); onboarding, rotação de chave
comprometida e checagem de proteção seguem exatamente as seções acima, só trocando o repositório e
os arquivos `.enc` alvo.

**Layout — um arquivo por conta:**

```
qion-operacao/
├── .sops.yaml
├── contas/
│   ├── .env.<conta-1>.enc      # PROVEDOR + chave do provedor (+ chave do B2, se houver)
│   ├── .env.<conta-2>.enc
│   └── ...
├── inventario/
│   └── certificados.json       # NÃO cifrado e NÃO secreto: Origin CA e Custom Hostnames vigentes
└── plataforma/
    └── .env.cloudflare.enc     # CF_API_TOKEN, CF_ZONE_ID — conta Cloudflare da própria QiON
```

`inventario/certificados.json` é mantido pelos scripts do `qion` (`deploy/inventario_certificados.py`,
provisionadores e `instalar_origin_ca.py`); não leva IP, chave nem token (só `cert_id`, serial, vencimento,
provedor/conta/instância e Custom Hostnames). Não passa pelo `sops`; o repositório continua privado. Commitar
depois de provisionar, rotacionar ou encerrar um cliente.

Listar os arquivos `contas/.env.*.enc` é listar as contas (`deploy/contas_provedor.listar_contas()`)
— não existe um índice separado.

**Chaves de cada arquivo:**

- `contas/.env.<conta>.enc`: `PROVEDOR` (`vultr` ou `digitalocean`) e, conforme o provedor,
  `VULTR_API_KEY` ou `DIGITALOCEAN_TOKEN`. Quando a conta tem backup externo no Backblaze B2,
  também `B2_KEY_ID`, `B2_APPLICATION_KEY` e `B2_BUCKET`: a cópia de recuperação da chave do
  servidor (só `listBuckets,listFiles,readFiles,writeFiles`, presa ao bucket), usada para
  restaurar um servidor perdido; `B2_BUCKET` é só o nome do bucket (`qion-backup-<conta>`; na conta
  do bucket legado, `qion-backup`). Com o aviso de backup parado, também `BACKUP_HEARTBEAT_URL` (numa
  conta com mais de uma instância, `BACKUP_HEARTBEAT_URL_<SLUG>`, uma por instância). A chave mestra
  da conta Backblaze nunca entra no cofre. Procedimento: Fases 7.1 e 7.2 de
  `docs/runbook_deploy_producao_beta.md`.
- `plataforma/.env.cloudflare.enc`: `CF_API_TOKEN`, `CF_ZONE_ID` — únicos, reaproveitados por todos
  os clientes independente da conta de provedor de cada um.

**Criar um arquivo de conta novo:**

```powershell
# gravar um arquivo temporário fora do repositório, em LF (evitar o \r do PowerShell — ver a
# seção "Sincronizar o cofre com o .env local" acima para a pegadinha do codec dotenv do sops)
sops encrypt --filename-override contas/.env.<conta>.enc --output contas/.env.<conta>.enc `
  --input-type dotenv --output-type dotenv <tmp>/nova-conta.env
# apagar <tmp>/nova-conta.env em seguida — nunca deixar o valor em claro no disco
```

**Como os scripts leem:** `deploy/contas_provedor.ler_cofre()` roda `sops decrypt` como subprocesso
e decifra **em memória** — nunca grava um `.env` em claro em disco, nunca imprime o valor de uma
credencial em log/exceção/relatório (só o nome da variável, quando há erro). Os scripts de `deploy/`
são a única forma automatizada de chamar a API de um provedor de nuvem — ver `CLAUDE.md` §
Chamadas à API de provedor de nuvem.

**Nunca copiar nenhum arquivo deste cofre para o `qion`** — nem cifrado. O `qion-operacao` é privado
para sempre; o código do `qion` vai a público na cópia limpa.
