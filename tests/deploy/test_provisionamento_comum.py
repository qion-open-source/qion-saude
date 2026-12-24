import functools
import importlib.util
import io
import logging
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

_MODULO_PATH = Path(__file__).parent.parent.parent / "deploy" / "provisionamento_comum.py"

_KNOWN_HOSTS = "github.com ssh-ed25519 AAAAchave1\ngithub.com ecdsa-sha2-nistp256 AAAAchave2"
_PRIVADA_FALSA = "-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n-----END OPENSSH PRIVATE KEY-----\n"
_CERT_FALSO = "-----BEGIN CERTIFICATE-----\nCERT-FAKE\n-----END CERTIFICATE-----\n"
_CHAVE_ORIGIN_FALSA = "-----BEGIN PRIVATE KEY-----\nKEY-FAKE\n-----END PRIVATE KEY-----\n"
_HASH_TESTE = "a" * 64


@functools.cache
def _comum():
    spec = importlib.util.spec_from_file_location("provisionamento_comum_teste", _MODULO_PATH)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _gerar(
    slug,
    dominio,
    privada=_PRIVADA_FALSA,
    cert_pem=_CERT_FALSO,
    key_pem=_CHAVE_ORIGIN_FALSA,
    primeiro_acesso_hash=_HASH_TESTE,
):
    comum = _comum()
    dk = comum.deploy_key_github
    return comum.gerar_cloud_init(
        slug,
        "v0.0.0-teste",
        "contato@teste.com",
        "admin-secret",
        Fernet.generate_key().decode(),
        dominio,
        dk.url_git_ssh(dk.repo_git()),
        privada,
        _KNOWN_HOSTS,
        cert_pem,
        key_pem,
        primeiro_acesso_hash=primeiro_acesso_hash,
    )


def test_gerar_cloud_init_devolve_texto_e_nao_grava_arquivo():
    deploy_dir = _MODULO_PATH.parent
    antes = set(deploy_dir.glob("_gerado_cloud-init-*"))
    conteudo = _gerar("clientetestedisco", "app.clientetestedisco.com")

    assert isinstance(conteudo, str)
    assert "KEY-FAKE" in conteudo
    assert set(deploy_dir.glob("_gerado_cloud-init-*")) == antes


def test_gerar_cloud_init_grava_chave_fernet_valida():
    conteudo = _gerar("clientetestefernet", "app.clientetestefernet.com")
    linha = next(linha for linha in conteudo.splitlines() if linha.strip().startswith("QUION_WAPP_FERNET_KEY="))
    valor = linha.split("=", 1)[1]

    assert valor != ""
    assert valor != "__WAPP_FERNET_KEY__"
    Fernet(valor.encode())


def test_gerar_cloud_init_grava_public_base_url_com_dominio_publico():
    conteudo = _gerar("clientetestedominio", "app.clientetestedominio.com")
    assert "QUION_PUBLIC_BASE_URL=https://app.clientetestedominio.com" in conteudo
    assert "__DOMINIO_PUBLICO__" not in conteudo


def test_gerar_cloud_init_clona_repositorio_qion_sem_mascarar_falha(monkeypatch):
    monkeypatch.delenv("QION_REPO_GIT", raising=False)
    conteudo = _gerar("clienteteste", "app.clienteteste.com")
    linha_clone = next(linha for linha in conteudo.splitlines() if "git clone" in linha)

    assert "seu-org" not in conteudo
    assert "qion-releases" not in conteudo
    assert "--exclude='.git'" not in conteudo
    assert "|| true" not in linha_clone
    assert "--depth" not in linha_clone
    assert "git@github.com:ACAMODESTO/qion.git" in linha_clone
    assert "QION: clone falhou" in conteudo
    assert re.findall(r"__[A-Z_]+__", conteudo) == []


def test_gerar_cloud_init_clona_repositorio_configurado_sem_mascarar_falha(monkeypatch):
    monkeypatch.setenv("QION_REPO_GIT", "outra-org/qion")
    conteudo = _gerar("clienteteste", "app.clienteteste.com")
    linha_clone = next(linha for linha in conteudo.splitlines() if "git clone" in linha)

    assert "|| true" not in linha_clone
    assert "--depth" not in linha_clone
    assert "git@github.com:outra-org/qion.git" in linha_clone
    assert re.findall(r"__[A-Z_]+__", conteudo) == []


def test_gerar_cloud_init_embute_chave_e_known_hosts_em_yaml_valido():
    yaml = pytest.importorskip("yaml")
    privada, _publica = _comum().deploy_key_github.gerar_par_chave("clienteteste-qion")
    conteudo = _gerar("clienteteste", "app.clienteteste.com", privada)

    dados = yaml.safe_load(conteudo)
    arquivos = {item["path"]: item for item in dados["write_files"]}
    chave = next(item for caminho, item in arquivos.items() if caminho.endswith("/id_ed25519"))
    known_hosts = next(item for caminho, item in arquivos.items() if caminho.endswith("/known_hosts"))

    assert chave["content"] == privada
    assert chave["permissions"] == "0600"
    assert chave["owner"] == "qion:qion"
    assert chave["defer"] is True
    assert known_hosts["content"] == _KNOWN_HOSTS + "\n"
    assert known_hosts["defer"] is True
    assert all(isinstance(passo, str) for passo in dados["runcmd"])


def test_gerar_cloud_init_bootcmd_antes_de_write_files():
    conteudo = _gerar("clientetestebootcmd", "app.clientetestebootcmd.com")
    assert conteudo.index("bootcmd:") < conteudo.index("write_files:")


def test_gerar_cloud_init_grava_script_base_e_pems_recebidos():
    yaml = pytest.importorskip("yaml")
    dados = yaml.safe_load(_gerar("clientetestebase", "app.clientetestebase.com"))
    arquivos = {item["path"]: item for item in dados["write_files"]}

    script = arquivos["/opt/qion-bootstrap/preparar-base-cliente.sh"]
    cert = arquivos["/etc/ssl/qion-origin/origin.pem"]
    chave = arquivos["/etc/ssl/qion-origin/origin-key.pem"]

    assert script["permissions"] == "0700"
    assert script["content"].startswith("#!/bin/bash")
    assert "qion-base-pronta" in script["content"]
    assert cert["content"] == _CERT_FALSO
    assert cert["permissions"] == "0644"
    assert chave["content"] == _CHAVE_ORIGIN_FALSA
    assert chave["permissions"] == "0600"


def test_gerar_cloud_init_runcmd_chama_base_antes_do_clone():
    conteudo = _gerar("clientetesteordem", "app.clientetesteordem.com")
    idx_base = conteudo.index("bash /opt/qion-bootstrap/preparar-base-cliente.sh")
    idx_clone = conteudo.index("git clone")
    assert idx_base < idx_clone


def test_gerar_cloud_init_env_mantem_owner_qion():
    yaml = pytest.importorskip("yaml")
    dados = yaml.safe_load(_gerar("clientetesteenv", "app.clientetesteenv.com"))
    arquivos = {item["path"]: item for item in dados["write_files"]}
    assert arquivos["/opt/qion/.env"]["owner"] == "qion:qion"


def test_gerar_cloud_init_yaml_valido():
    yaml = pytest.importorskip("yaml")
    dados = yaml.safe_load(_gerar("clientetesteyaml", "app.clientetesteyaml.com"))
    assert "bootcmd" in dados
    assert "write_files" in dados
    assert "runcmd" in dados


def test_gerar_cloud_init_ultimo_runcmd_grava_marcador_de_conclusao():
    yaml = pytest.importorskip("yaml")
    ultimo = yaml.safe_load(_gerar("clientetestemarcador", "app.clientetestemarcador.com"))["runcmd"][-1]
    assert "/var/lib/qion/provisionamento-concluido" in ultimo
    assert "date -u" in ultimo


def test_gerar_cloud_init_bootcmd_e_runcmd_sem_and_redirect():
    # cloud-init roda bootcmd/runcmd com /bin/sh (dash): '&>' vira "id qion &" em segundo plano +
    # ">/dev/null" vazio (sai 0), então o "|| useradd" nunca dispara.
    yaml = pytest.importorskip("yaml")
    dados = yaml.safe_load(_gerar("clientetestesh", "app.clientetestesh.com"))

    for item in dados["bootcmd"] + dados["runcmd"]:
        assert "&>" not in item


def test_bootcmd_cria_usuario_sob_dash_de_verdade():
    if not shutil.which("dash"):
        pytest.skip("dash não disponível nesta máquina para validar o comportamento real do /bin/sh do cloud-init")
    yaml = pytest.importorskip("yaml")
    dados = yaml.safe_load(_gerar("clientetestedash", "app.clientetestedash.com"))

    script = "\n".join(
        item.replace("id qion", "false").replace("useradd -r -s /bin/bash -d /opt/qion qion", "echo CRIOU")
        for item in dados["bootcmd"]
    )
    resultado = subprocess.run(["dash", "-c", script], capture_output=True, text=True)

    assert "CRIOU" in resultado.stdout


def test_desfazer_executa_em_ordem_inversa_e_esvazia(caplog):
    comum = _comum()
    chamadas = []
    desfazer = comum.Desfazer(logging.getLogger("teste_desfazer"))
    desfazer.registrar("origin-ca id=c1", lambda: chamadas.append("revogar") or True)
    desfazer.registrar("deploy-key id=7", lambda: chamadas.append("remover") or True)

    assert desfazer.executar() == []
    assert chamadas == ["remover", "revogar"]
    assert desfazer.executar() == []
    assert chamadas == ["remover", "revogar"]
    assert "RECURSO ÓRFÃO" not in caplog.text


def test_desfazer_falha_ou_excecao_vira_recurso_orfao_e_continua(caplog):
    comum = _comum()
    chamadas = []

    def _explode():
        chamadas.append("explode")
        raise RuntimeError("detalhe-que-nao-deve-aparecer")

    desfazer = comum.Desfazer(logging.getLogger("teste_desfazer"))
    desfazer.registrar("origin-ca id=c1", lambda: chamadas.append("revogar") or True)
    desfazer.registrar("deploy-key id=7", lambda: chamadas.append("remover") and False)
    desfazer.registrar("instância id=i1", _explode)

    assert desfazer.executar() == ["instância id=i1", "deploy-key id=7"]
    assert chamadas == ["explode", "remover", "revogar"]
    assert "RECURSO ÓRFÃO: instância id=i1" in caplog.text
    assert "RECURSO ÓRFÃO: deploy-key id=7" in caplog.text
    assert "detalhe-que-nao-deve-aparecer" not in caplog.text


def test_preparar_console_reconfigura_para_utf8(monkeypatch):
    comum = _comum()
    saida = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    erro = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    monkeypatch.setattr(comum.sys, "stdout", saida)
    monkeypatch.setattr(comum.sys, "stderr", erro)

    comum.preparar_console()

    assert saida.encoding == "utf-8"
    assert erro.encoding == "utf-8"
    print("→ Ó", file=saida)


def test_poll_status_usa_dormir_injetado_e_para_em_active(monkeypatch):
    comum = _comum()
    respostas = [{"result": {"ssl": {"status": "pending_validation"}}}, {"result": {"ssl": {"status": "active"}}}]

    class _Resposta:
        def __init__(self, payload):
            self._payload = payload

        def json(self):
            return self._payload

    monkeypatch.setattr(comum.httpx, "get", lambda *_a, **_k: _Resposta(respostas.pop(0)))
    sonos = []

    log = logging.getLogger("teste_poll")
    status = comum.poll_status("t", "z", "h", log, tentativas=5, intervalo_s=7, dormir=sonos.append)

    assert status == "active"
    assert sonos == [7]


class _RespostaCf:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def test_cadastrar_custom_hostname_usa_dcv_http_e_hostname_como_origem(monkeypatch):
    comum = _comum()
    capturado = {}

    def _post(url, json=None, **_k):
        capturado["url"], capturado["json"] = url, json
        return _RespostaCf(200, {"success": True, "result": {"id": "ch-1"}})

    monkeypatch.setattr(comum.httpx, "post", _post)

    hostname_id = comum.cadastrar_custom_hostname("t", "z", "app.cliente.com", "cliente.origins.qion.site")

    assert hostname_id == "ch-1"
    assert capturado["url"].endswith("/zones/z/custom_hostnames")
    assert capturado["json"] == {
        "hostname": "app.cliente.com",
        "ssl": {"method": "http", "type": "dv"},
        "custom_origin_server": "cliente.origins.qion.site",
    }
    assert "custom_origin_sni" not in capturado["json"]


def test_criar_registro_origem_cria_a_com_proxy(monkeypatch):
    comum = _comum()
    capturado = {}

    def _post(url, json=None, **_k):
        capturado["url"], capturado["json"] = url, json
        return _RespostaCf(200, {"success": True, "result": {"id": "rec-1"}})

    monkeypatch.setattr(comum.httpx, "post", _post)

    assert comum.criar_registro_origem("t", "z", "cliente.origins.qion.site", "192.0.2.7") == "rec-1"
    assert capturado["url"].endswith("/zones/z/dns_records")
    assert capturado["json"]["type"] == "A"
    assert capturado["json"]["name"] == "cliente.origins.qion.site"
    assert capturado["json"]["content"] == "192.0.2.7"
    assert capturado["json"]["proxied"] is True


def test_criar_registro_origem_erro_vira_provisionamento_error(monkeypatch):
    comum = _comum()
    erro = {"success": False, "errors": [{"code": 10000, "message": "Authentication error"}]}
    monkeypatch.setattr(comum.httpx, "post", lambda *_a, **_k: _RespostaCf(403, erro))

    with pytest.raises(comum.ProvisionamentoError):
        comum.criar_registro_origem("t", "z", "cliente.origins.qion.site", "192.0.2.7")


def test_checar_cloudflare_livre_consulta_hostname_e_registro(monkeypatch):
    comum = _comum()
    chamadas = []

    def _get(url, params=None, **_k):
        chamadas.append((url.rsplit("/", 1)[-1], params))
        ocupado = url.endswith("/dns_records")
        return _RespostaCf(200, {"success": True, "result": [{"id": "x"}] if ocupado else []})

    monkeypatch.setattr(comum.httpx, "get", _get)

    livres = comum.checar_cloudflare_livre("t", "z", "app.cliente.com", "cliente.origins.qion.site")

    assert livres == {"custom_hostname_livre": True, "registro_origem_livre": False}
    assert chamadas == [
        ("custom_hostnames", {"hostname": "app.cliente.com"}),
        ("dns_records", {"name": "cliente.origins.qion.site"}),
    ]


def test_ligar_cloudflare_registra_desfazer_do_registro_quando_hostname_falha(monkeypatch):
    comum = _comum()
    removidos = []
    monkeypatch.setattr(comum, "criar_registro_origem", lambda *_a: "rec-1")

    def _cadastrar(*_a):
        raise comum.ProvisionamentoError("simulado")

    monkeypatch.setattr(comum, "cadastrar_custom_hostname", _cadastrar)
    monkeypatch.setattr(comum, "remover_registro_dns", lambda _t, _z, rid: removidos.append(rid) or True)
    log = logging.getLogger("teste_ligar")
    desfazer = comum.Desfazer(log)

    with pytest.raises(comum.ProvisionamentoError):
        comum.ligar_cloudflare("t", "z", "app.cliente.com", "cliente.origins.qion.site", "192.0.2.7", desfazer, log)
    assert desfazer.executar() == []
    assert removidos == ["rec-1"]


class _RespostaHttp:
    def __init__(self, status_code):
        self.status_code = status_code


def test_verificar_acesso_externo_aceita_redirect_sem_seguir(monkeypatch):
    comum = _comum()
    capturado = {}

    def _get(url, **kwargs):
        capturado["url"], capturado["kwargs"] = url, kwargs
        return _RespostaHttp(307)

    monkeypatch.setattr(comum.httpx, "get", _get)
    sonos = []

    codigo = comum.verificar_acesso_externo("app.cliente.com", logging.getLogger("t"), dormir=sonos.append)

    assert codigo == 307
    assert capturado["url"] == "https://app.cliente.com/"
    assert capturado["kwargs"]["follow_redirects"] is False
    assert sonos == []


def test_verificar_acesso_externo_repete_ate_responder(monkeypatch):
    comum = _comum()
    respostas = [comum.httpx.ConnectError("recusado"), 522, 200]

    def _get(*_a, **_k):
        resposta = respostas.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        return _RespostaHttp(resposta)

    monkeypatch.setattr(comum.httpx, "get", _get)
    sonos = []

    codigo = comum.verificar_acesso_externo(
        "app.cliente.com", logging.getLogger("t"), tentativas=5, intervalo_s=9, dormir=sonos.append
    )

    assert codigo == 200
    assert sonos == [9, 9]


def test_verificar_acesso_externo_devolve_ultimo_codigo_quando_esgota(monkeypatch):
    comum = _comum()
    monkeypatch.setattr(comum.httpx, "get", lambda *_a, **_k: _RespostaHttp(522))
    sonos = []

    codigo = comum.verificar_acesso_externo(
        "app.cliente.com", logging.getLogger("t"), tentativas=3, intervalo_s=1, dormir=sonos.append
    )

    assert codigo == 522
    assert codigo not in comum.HTTP_ACESSO_OK
    assert sonos == [1, 1]


def test_verificar_acesso_externo_sem_resposta_devolve_none(monkeypatch):
    comum = _comum()

    def _get(*_a, **_k):
        raise comum.httpx.ReadTimeout("tempo esgotado")

    monkeypatch.setattr(comum.httpx, "get", _get)

    codigo = comum.verificar_acesso_externo(
        "app.cliente.com", logging.getLogger("t"), tentativas=2, dormir=lambda _s: None
    )

    assert codigo is None


def test_gerar_cloud_init_grava_hash_do_codigo_de_primeiro_acesso_no_env():
    conteudo = _gerar("clientetestecodigo", "app.clientetestecodigo.com")

    assert f"QUION_PRIMEIRO_ACESSO_HASH={_HASH_TESTE}" in [linha.strip() for linha in conteudo.splitlines()]


@pytest.mark.parametrize("valor", ["", "abc", "A" * 64, "g" * 64])
def test_gerar_cloud_init_recusa_hash_de_primeiro_acesso_invalido(valor):
    with pytest.raises(_comum().ProvisionamentoError, match="primeiro acesso"):
        _gerar("clientetestehash", "app.clientetestehash.com", primeiro_acesso_hash=valor)


def test_listar_custom_hostnames_filtra_o_hostname_exato(monkeypatch):
    comum = _comum()
    chamadas = []
    resultado = [{"id": "ch-1", "hostname": "app.cliente.com"}, {"id": "ch-2", "hostname": "x.app.cliente.com"}]

    def _get(url, params=None, **_k):
        chamadas.append((url.rsplit("/", 1)[-1], params))
        return _RespostaCf(200, {"success": True, "result": resultado})

    monkeypatch.setattr(comum.httpx, "get", _get)

    assert comum.listar_custom_hostnames("t", "z", "app.cliente.com") == [resultado[0]]
    assert chamadas == [("custom_hostnames", {"hostname": "app.cliente.com"})]


def test_listar_registros_dns_filtra_o_nome_exato(monkeypatch):
    comum = _comum()
    chamadas = []
    resultado = [{"id": "rec-1", "name": "cliente.origins.qion.site"}, {"id": "rec-2", "name": "outro.qion.site"}]

    def _get(url, params=None, **_k):
        chamadas.append((url.rsplit("/", 1)[-1], params))
        return _RespostaCf(200, {"success": True, "result": resultado})

    monkeypatch.setattr(comum.httpx, "get", _get)

    assert comum.listar_registros_dns("t", "z", "cliente.origins.qion.site") == [resultado[0]]
    assert chamadas == [("dns_records", {"name": "cliente.origins.qion.site"})]


def test_listar_registros_dns_erro_vira_provisionamento_error(monkeypatch):
    comum = _comum()
    erro = {"success": False, "errors": [{"code": 10000, "message": "Authentication error"}]}
    monkeypatch.setattr(comum.httpx, "get", lambda *_a, **_k: _RespostaCf(403, erro))

    with pytest.raises(comum.ProvisionamentoError):
        comum.listar_registros_dns("t", "z", "cliente.origins.qion.site")


# Item 24.118 do Backlog QiON: site do nginx do cliente gravado em /etc/nginx/sites-available/qion pelo write_files.
def test_gerar_cloud_init_grava_o_site_do_nginx_do_cliente():
    yaml = pytest.importorskip("yaml")
    dados = yaml.safe_load(_gerar("clientetestesite", "app.clientetestesite.com"))
    arquivos = {item["path"]: item for item in dados["write_files"]}

    caminhos = sorted(arquivos)
    assert "/etc/nginx/sites-available/qion" in caminhos
    site = arquivos["/etc/nginx/sites-available/qion"]

    assert site["permissions"] == "0644"
    assert site.get("owner", "root:root") == "root:root"
    assert "    server_name clientetestesite.origins.qion.site;" in site["content"].splitlines()
    assert "    ssl_certificate     /etc/ssl/qion-origin/origin.pem;" in site["content"].splitlines()
    assert "    ssl_certificate_key /etc/ssl/qion-origin/origin-key.pem;" in site["content"].splitlines()
