# Pasta `deploy/` — ferramentas da operação gerenciada da QiON

Os scripts, modelos e configurações desta pasta instalam e mantêm os servidores que a QiON administra para os
próprios clientes. Eles fazem parte do código publicado sob a AGPL-3.0-or-later, mas foram feitos para as contas
da QiON:

- a zona `qion.site` e o Cloudflare for SaaS (`provisionamento_comum.py`, `origin_ca_cloudflare.py`,
  `instalar_origin_ca.py`);
- o repositório de onde os servidores dos clientes baixam o código (`deploy_key_github.py`);
- as contas de provedor, de backup e de aviso de backup de cada cliente da QiON (`contas_provedor.py`,
  `backup.sh`).

Nenhum script desta pasta dá acesso a servidores de terceiros: cada um alcança só o que as chaves e os tokens de
quem o executa alcançam. A QiON não tem acesso a instalações feitas por terceiros.

## Instalar o QiON por conta própria

Siga `docs/runbook_instalacao_propria.md`: tamanho do servidor, instalação, certificado, backup, atualização e o
que não usar desta pasta. Ele parte do `setup-vps.sh`, que prepara um servidor Ubuntu 22.04 com nginx, firewall,
SSH só por chave, serviço systemd, backup e manutenção do banco, e aponta os passos iguais aos da QiON em
`docs/runbook_deploy_producao_beta.md`.

No `.env`, defina `QUION_SUPORTE_NOME` com o nome de quem dá suporte à sua instalação (o padrão é `QiON`) e, se
for publicar um fork, `QUION_MARCA_NOME` e `QUION_MARCA_DIR` (veja `docs/licenciamento.md`).

A operação, a segurança e os dados da sua instalação são de sua responsabilidade; o programa vem sem garantia
(`NOTICE` e `LICENSE`, seções 15 e 16).
