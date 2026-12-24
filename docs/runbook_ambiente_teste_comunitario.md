# Runbook — ambiente de teste com dados fictícios

Para quem vai testar o QiON no próprio computador e contar o que achou. Ao fim, você tem uma instalação só sua, com
usuários dos três papéis e uma clínica inventada dentro: pessoas, agendamentos, fichas, documentos e anexos.

**Quem cuida do quê.** Cada pessoa monta e apaga a própria instalação, quando quiser. Não existe um servidor de teste
aberto à comunidade. O sistema atende só no seu computador (`127.0.0.1`), e ninguém de fora o alcança.

## 1. Regras

1. **Nenhum dado real, em nenhum momento.** Nem o seu, nem o de um conhecido, nem o de uma clínica. Nunca copie para cá o
   banco, o backup ou o `.env` de uma instalação em uso.
2. **Não ligue serviço de verdade numa instalação com os dados fictícios.** Os telefones e os CPFs são sorteados, têm
   formato válido e podem ser de alguém, e toda pessoa fictícia entra com o consentimento do WhatsApp marcado. Com uma
   conta do WhatsApp ligada, o sistema pode escrever para desconhecidos. O mesmo vale para uma chave do Asaas de
   produção, que cria cobrança de verdade.
3. **Issue e captura de tela são públicas.** Antes de enviar, confira o que aparece: outras abas, nome do seu usuário no
   computador, notificações, senhas, chaves e o conteúdo do `.env`.
4. **Falha de permissão ou dado exposto não vai em Issue:** siga o `SECURITY.md`.

## 2. O que instalar antes

- **Git.** No Windows, o Git for Windows traz o **Git Bash**. Todos os comandos deste guia rodam nele; no macOS e no
  Linux, rodam no terminal comum.
- **Python 3.12 ou mais novo.**
- **As bibliotecas que geram PDF**, pelo guia do WeasyPrint para o seu sistema:
  <https://doc.courtbouillon.org/weasyprint/stable/first_steps.html>. Sem elas, o resto funciona, mas documentos e POPs não
  geram PDF.

## 3. Instalar

Use uma pasta só para testes, separada de qualquer outra instalação sua. Troque `<tag>` pela versão que vai testar (ex.:
`v1.90.0`).

```bash
git clone --branch <tag> https://github.com/qion-open-source/qion-saude.git qion-teste
cd qion-teste
python -m venv .venv              # macOS e Linux: python3 -m venv .venv
source .venv/Scripts/activate     # macOS e Linux: source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt
python -c "import weasyprint; weasyprint.HTML(string='<p>ok</p>').write_pdf(); print('PDF ok')"
```

O `activate` vale só para a janela aberta: ao abrir outra, entre na pasta e repita essa linha.

**Arquivo `.env`:**

```bash
cp .env.example .env
python -c "import secrets; print('QUION_ADMIN_SECRET=' + secrets.token_hex(32))"
python deploy/codigo_primeiro_acesso.py
```

Abra o `.env` num editor e troque duas linhas pelas que os comandos mostraram: `QUION_ADMIN_SECRET=` e
`QUION_PRIMEIRO_ACESSO_HASH=`. Anote o código de primeiro acesso; se o perder, rode o comando de novo e troque a linha. O
resto fica como está: com `QUION_DATA_DIR` vazio, tudo o que o sistema grava vai para a pasta `data/`, que o Git ignora.

**Ligar:**

```bash
python start.py
```

O sistema abre em `http://127.0.0.1:8000`. Deixe essa janela aberta, porque os erros aparecem nela; `Ctrl+C` desliga.

## 4. Criar os usuários

O teste precisa dos três papéis e de dois profissionais.

1. Abra `http://127.0.0.1:8000/identity/setup`, informe o código de primeiro acesso e cadastre o **administrador**.
2. No menu, abra **Convites** e envie três: dois com o papel **Profissional** e um com o papel **Colaborador**. Nada sai por
   e-mail: em **Convites pendentes**, use **Copiar mensagem** e pegue o endereço que vem nela.
3. Abra cada endereço numa janela anônima e crie a conta.
4. Entre com cada profissional, preencha os dados profissionais e os horários que a tela pedir. Sem isso a agenda dele não
   abre.

Para preencher:

- **E-mail:** `nome@example.com`. Esse domínio é reservado para exemplos e não entrega nada.
- **CPF:** tem de ser válido. Este comando sorteia um por vez:
  `python -c "from faker import Faker; print(Faker('pt_BR').cpf())"`.
- **Telefone:** invente um número com DDD. Nada é enviado enquanto a regra 2 for seguida.

Cada navegador guarda uma sessão só. Para ver dois papéis ao mesmo tempo, use um perfil do navegador para cada um.

## 5. Pôr os dados fictícios

1. Com o administrador, abra **Usuários** e o detalhe de cada profissional. O número no fim do endereço é o ID dele (ex.:
   `/identity/usuarios/2`).
2. Em outra janela, na mesma pasta e com o `activate` feito, troque `2` e `3` pelos IDs e rode:

   ```bash
   python scripts/gerar_pacote_seed_faker.py --saida data/pacote --usuario-id-qion 2 --usuario-id-qion 3 --pessoas 60
   python scripts/implantacao.py --pacote data/pacote --dry-run
   python scripts/implantacao.py --pacote data/pacote --executar
   ```

   O segundo comando só confere; o terceiro grava. Os dois têm de terminar com `0 erro(s)`. Avisos de horário sobreposto e
   de modelo de mensagem não configurado são esperados.

Com 60 pessoas entram perto de 630 agendamentos, 450 fichas e 80 documentos, o bastante para testar busca, filtro e
paginação. Para mais volume, aumente `--pessoas`.

Em **Configurações**, o selo tem de dizer **Ambiente de Desenvolvimento**. Se disser **Produção**, pare: não é a instalação
de teste.

## 6. Testar

Os casos, com os passos e o resultado esperado, estão em `tests/manual/`. Para a tabela de uma rodada:

```bash
python scripts/gerar_ciclo_testes.py --onda 0       # de 0 a 7, ou continuo
python scripts/gerar_ciclo_testes.py --modulo AGE   # um módulo só
```

As ondas seguem a ordem de dependência: comece pela 0 (`docs/especificacao_testes_manuais_qion.md` §5).

- **Celular:** use o modo de dispositivo do navegador (no Chrome, F12 e depois Ctrl+Shift+M), com 768 px de largura ou menos.
- **Certificado digital de teste.** Estes comandos criam um certificado inventado, com a senha `teste123`:

  ```bash
  MSYS_NO_PATHCONV=1 openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=Profissional de Teste" \
    -keyout data/teste.key -out data/teste.crt
  openssl pkcs12 -export -inkey data/teste.key -in data/teste.crt -out data/teste.pfx -passout pass:teste123
  ```

  Importe o `data/teste.pfx` com o profissional, em **Configurações → Certificado Digital**. Ele serve para testar as telas e
  a assinatura, mas não tem valor: o validador do ITI não o reconhece.

**O que não dá para testar aqui.** No resultado, escreva `bloqueado` e o motivo:

| Caso | Por quê |
|---|---|
| Com `ambiente: servidor` no catálogo (`CFG-02`, `IDN-07`, `J3`) | Precisa de endereço público com HTTPS |
| Que pede WhatsApp ou e-mail funcionando (`IDN-04`, `IDN-08`, `MSG-02`, `MSG-03`, `MSG-05`, `MSG-06`, `J2`, `J7`) | Precisa de conta de verdade, proibida aqui (regra 2) |
| Cobrança pelo Asaas | O aviso de pagamento não chega a um computador. O roteiro é `docs/runbook_homologacao_pagamentos_asaas_sandbox.md` |

- Nos casos que pedem só "valores de teste" do WhatsApp (`CFG-04`, `J9`), invente os valores. Nunca use os de uma conta real.
- A jornada `J6` (trazer dados de outro sistema) pede uma instalação vazia: recomece do zero (seção 8), refaça a seção 4 e
  envie pela tela o que o primeiro comando da seção 5 põe em `data/pacote`, num `.zip` com os arquivos na raiz.

## 7. Contar o que achou

Abra uma Issue em `qion-open-source/qion-saude` pelo formulário que se aplica:

- **Resultado de ciclo de testes:** a tabela da rodada preenchida.
- **Defeito:** uma Issue para cada falha, com os passos para repetir. Se houve erro na tela, junte o trecho da janela do
  `start.py`, depois de conferir que não há senha nem chave nele.

A versão está em `http://127.0.0.1:8000/sobre`. O caminho da Issue até o fechamento está em
`docs/protocolo_gestao_defeitos_qion.md`.

## 8. Recomeçar, atualizar ou apagar

**Recomeçar do zero.** Desligue o sistema com `Ctrl+C` e confira que está na pasta de teste. O comando apaga tudo o que foi
cadastrado nela, sem volta:

```bash
pwd                # tem de terminar em qion-teste
rm -rf data
python start.py
```

O `.env` continua valendo, com o mesmo código de primeiro acesso. Refaça as seções 4 e 5.

**Trocar de versão,** com o sistema desligado (o banco é atualizado sozinho na subida):

```bash
git fetch --tags
git checkout <tag>
python -m pip install -r requirements.txt -r requirements-dev.txt
python start.py
```

Para voltar a uma versão mais antiga, recomece do zero: ela não entende o banco da mais nova.

**Apagar tudo:** desligue o sistema e apague a pasta `qion-teste`.

## 9. Se algo falhar

| O que aparece | O que fazer |
|---|---|
| O sistema não inicia e fala de `QUION_ADMIN_SECRET` | Falta o valor no `.env` (seção 3) |
| A tela do primeiro cadastro está bloqueada | Falta o `QUION_PRIMEIRO_ACESSO_HASH` no `.env`; depois de gravar, desligue e ligue |
| A tela do primeiro cadastro leva ao login | Já existe usuário: entre com ele ou recomece (seção 8) |
| `Porta 8000 já está em uso` | Outra cópia está ligada. Desligue-a ou use `python start.py --port 8001` |
| Erro de biblioteca ao gerar PDF | Faltam as bibliotecas do WeasyPrint (seção 2) |
| `Nenhum dry-run concluído` | Rode antes o comando com `--dry-run`, com o mesmo pacote |
| Muitos erros na conferência, e `profissionais` com `ignorados` | O ID não é de um usuário ativo (seção 5) |
| `já foi implantado com sucesso` | Este pacote já entrou. Para mais dados, gere outro em outra pasta, com `--seed 43` |
