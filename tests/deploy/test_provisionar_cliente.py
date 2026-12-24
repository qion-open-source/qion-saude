import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

_MODULO_PATH = Path(__file__).parent.parent.parent / "deploy" / "provisionar_cliente.py"
_spec = importlib.util.spec_from_file_location("provisionar_cliente", _MODULO_PATH)
provisionar_cliente = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(provisionar_cliente)

_KNOWN_HOSTS = "github.com ssh-ed25519 AAAAchave1\ngithub.com ecdsa-sha2-nistp256 AAAAchave2"
_CERT_FALSO = "-----BEGIN CERTIFICATE-----\nCERT-FAKE\n-----END CERTIFICATE-----\n"
_CHAVE_ORIGIN_FALSA = "-----BEGIN PRIVATE KEY-----\nKEY-FAKE\n-----END PRIVATE KEY-----\n"


def _preparar_main(
    monkeypatch,
    tmp_path,
    eventos,
    falhar_criacao=False,
    snapshot_id="snapshot-teste",
    falhar_known_hosts=False,
    falhar_hostname=False,
    executar=True,
):
    dk = provisionar_cliente.deploy_key_github
    cp = provisionar_cliente.contas_provedor
    oc = provisionar_cliente.origin_ca_cloudflare
    geradas = {}
    gerar_real = dk.gerar_par_chave

    def _gerar_par(comentario):
        geradas["privada"], geradas["publica"] = gerar_real(comentario)
        return geradas["privada"], geradas["publica"]

    def _registrar(repo, titulo, publica):
        eventos.append(("registrar", repo, titulo))
        return 4242

    def _remover(repo, key_id):
        eventos.append(("remover", repo, key_id))
        return True

    def _revogar(_token, cert_id):
        eventos.append(("revogar", cert_id))
        return True

    def _known_hosts(_cliente):
        if falhar_known_hosts:
            raise dk.DeployKeyError("known_hosts do GitHub: simulado")
        return _KNOWN_HOSTS

    capturado = {}

    def _criar(slug, token, snapshot, cloud_init_path, regiao, tamanho):
        capturado["token"] = token
        capturado["snapshot"] = snapshot
        capturado["cloud_init_path"] = cloud_init_path
        capturado["cloud_init"] = cloud_init_path.read_text(encoding="utf-8")
        eventos.append(("criar",))
        if falhar_criacao:
            raise provisionar_cliente.ProvisionamentoError("doctl falhou: simulado")
        return "droplet-id-teste", "203.0.113.10"

    monkeypatch.setattr(provisionar_cliente.tempfile, "tempdir", str(tmp_path))
    monkeypatch.delenv("QION_REPO_GIT", raising=False)
    monkeypatch.setattr(cp, "carregar_cloudflare", lambda: {"CF_API_TOKEN": "token-teste", "CF_ZONE_ID": "zona-teste"})
    monkeypatch.setattr(
        cp, "carregar_conta", lambda _conta: {"PROVEDOR": "digitalocean", "DIGITALOCEAN_TOKEN": "do-token-teste"}
    )
    monkeypatch.setattr(dk, "gerar_par_chave", _gerar_par)
    monkeypatch.setattr(dk, "known_hosts_github", _known_hosts)
    monkeypatch.setattr(dk, "registrar_deploy_key", _registrar)
    monkeypatch.setattr(dk, "remover_deploy_key", _remover)
    monkeypatch.setattr(oc, "gerar_chave_e_csr", lambda hostname: (_CHAVE_ORIGIN_FALSA, "csr-fake"))
    monkeypatch.setattr(oc, "emitir_certificado", lambda *_a, **_k: ("cert-id-teste", _CERT_FALSO))
    monkeypatch.setattr(oc, "revogar_certificado", _revogar)
    monkeypatch.setattr(provisionar_cliente, "_criar_droplet", _criar)
    pc = provisionar_cliente.provisionamento_comum

    def _criar_registro(_token, _zona, nome, ip):
        eventos.append(("dns", nome, ip))
        return "registro-id-teste"

    def _cadastrar(_token, _zona, dominio, origem):
        eventos.append(("hostname", dominio, origem))
        if falhar_hostname:
            raise pc.ProvisionamentoError("Falha ao cadastrar Custom Hostname: simulado")
        return "hostname-id-teste"

    def _remover_registro(_token, _zona, registro_id):
        eventos.append(("remover_dns", registro_id))
        return True

    monkeypatch.setattr(pc, "criar_registro_origem", _criar_registro)
    monkeypatch.setattr(pc, "cadastrar_custom_hostname", _cadastrar)
    monkeypatch.setattr(pc, "remover_registro_dns", _remover_registro)
    monkeypatch.setattr(pc, "poll_status", lambda *_a, **_k: "active")
    monkeypatch.setattr(pc, "verificar_acesso_externo", lambda *_a, **_k: 307)
    monkeypatch.setattr(
        pc, "checar_cloudflare_livre", lambda *_a: {"custom_hostname_livre": True, "registro_origem_livre": True}
    )
    monkeypatch.setattr(oc, "verificar_configuracao", lambda *_a: {"token_ativo": {"ok": True, "obtido": "active"}})
    monkeypatch.setattr(provisionar_cliente.secrets, "token_hex", lambda _n: "segredo-admin-de-teste")

    (tmp_path / "qion-operacao").mkdir()
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path / "qion-operacao"))

    argv = [
        "provisionar_cliente.py",
        "--conta",
        "clienteteste",
        "--slug",
        "clienteteste",
        "--dominio",
        "app.clienteteste.com",
        "--release-tag",
        "v0.0.0-teste",
    ]
    if executar:
        argv.append("--executar")
    if snapshot_id:
        argv += ["--snapshot-id", snapshot_id]
    monkeypatch.setattr(sys, "argv", argv)
    return geradas, capturado


def test_main_registra_deploy_key_antes_de_criar_droplet(monkeypatch, tmp_path, capsys, caplog):
    eventos = []
    geradas, _capturado = _preparar_main(monkeypatch, tmp_path, eventos)

    assert provisionar_cliente.main() == 0

    assert eventos == [
        ("registrar", "ACAMODESTO/qion", "clienteteste-qion"),
        ("criar",),
        ("dns", "clienteteste.origins.qion.site", "203.0.113.10"),
        ("hostname", "app.clienteteste.com", "clienteteste.origins.qion.site"),
    ]
    saida = capsys.readouterr()
    for texto in (saida.out, saida.err, caplog.text):
        assert "segredo-admin-de-teste" not in texto
    assert "clienteteste-qion" in saida.out
    assert "4242" in saida.out
    assert "cert-id-teste" in saida.out
    for texto in (saida.out, saida.err, caplog.text):
        assert geradas["privada"] not in texto
        assert "OPENSSH PRIVATE KEY" not in texto
        assert _CHAVE_ORIGIN_FALSA not in texto


def test_main_remove_deploy_key_e_revoga_certificado_quando_criacao_da_droplet_falha(monkeypatch, tmp_path):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos, falhar_criacao=True)

    assert provisionar_cliente.main() == 1

    assert eventos == [
        ("registrar", "ACAMODESTO/qion", "clienteteste-qion"),
        ("criar",),
        ("remover", "ACAMODESTO/qion", 4242),
        ("revogar", "cert-id-teste"),
    ]


def test_main_sem_snapshot_usa_imagem_ubuntu_padrao(monkeypatch, tmp_path):
    eventos = []
    _geradas, capturado = _preparar_main(monkeypatch, tmp_path, eventos, snapshot_id=None)

    assert provisionar_cliente.main() == 0
    assert not capturado["snapshot"]


def test_main_conta_provedor_trocado_levanta_erro(monkeypatch, tmp_path):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos)
    cp = provisionar_cliente.contas_provedor
    monkeypatch.setattr(cp, "carregar_conta", lambda _conta: {"PROVEDOR": "vultr", "VULTR_API_KEY": "x"})

    assert provisionar_cliente.main() == 1


def test_main_emite_certificado_com_hostname_interno_do_slug(monkeypatch, tmp_path):
    eventos = []
    capturado_cert = {}
    _preparar_main(monkeypatch, tmp_path, eventos)
    oc = provisionar_cliente.origin_ca_cloudflare

    def _emitir(_token, hostname, _csr):
        capturado_cert["hostname"] = hostname
        return "cert-id-teste", _CERT_FALSO

    monkeypatch.setattr(oc, "emitir_certificado", _emitir)

    assert provisionar_cliente.main() == 0
    assert capturado_cert["hostname"] == "clienteteste.origins.qion.site"


def test_rodar_doctl_passa_token_so_no_env_do_subprocesso(monkeypatch):
    capturado = {}

    def _run(cmd, **kwargs):
        capturado["cmd"] = cmd
        capturado["env"] = kwargs.get("env")
        import subprocess as sp

        return sp.CompletedProcess(cmd, 0, stdout="ok", stderr="")

    monkeypatch.setattr(provisionar_cliente.subprocess, "run", _run)
    provisionar_cliente._rodar_doctl("compute", "droplet", "list", token="token-secreto-teste")

    assert "token-secreto-teste" not in capturado["cmd"]
    assert capturado["env"]["DIGITALOCEAN_ACCESS_TOKEN"] == "token-secreto-teste"


def test_criar_droplet_sem_snapshot_usa_imagem_ubuntu(monkeypatch, tmp_path):
    chamadas = []

    def _run_falso(cmd, **kwargs):
        chamadas.append(cmd)
        import subprocess as sp

        if cmd[:3] == ["doctl", "compute", "droplet"] and "list" in cmd:
            return sp.CompletedProcess(cmd, 0, stdout="droplet-x 203.0.113.9", stderr="")
        if cmd[:3] == ["doctl", "compute", "droplet"] and "get" in cmd:
            return sp.CompletedProcess(cmd, 0, stdout="clientex-qion", stderr="")
        return sp.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(provisionar_cliente.subprocess, "run", _run_falso)
    cloud_init_path = tmp_path / "cloud-init.yaml"
    cloud_init_path.write_text("conteudo", encoding="utf-8")

    provisionar_cliente._criar_droplet("clientex", "token-teste", "", cloud_init_path, "nyc1", "s-1vcpu-2gb")

    cmd_create = next(c for c in chamadas if "create" in c)
    assert "ubuntu-22-04-x64" in cmd_create


def test_main_revoga_certificado_quando_falha_antes_da_deploy_key(monkeypatch, tmp_path):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos, falhar_known_hosts=True)

    assert provisionar_cliente.main() == 1

    assert eventos == [("revogar", "cert-id-teste")]


def test_main_cloud_init_em_temporario_apagado_depois_de_criar(monkeypatch, tmp_path):
    eventos = []
    _geradas, capturado = _preparar_main(monkeypatch, tmp_path, eventos)

    assert provisionar_cliente.main() == 0

    assert "KEY-FAKE" in capturado["cloud_init"]
    assert capturado["cloud_init_path"].parent == tmp_path
    assert not capturado["cloud_init_path"].exists()


def test_main_cloud_init_temporario_apagado_quando_criacao_falha(monkeypatch, tmp_path):
    eventos = []
    _geradas, capturado = _preparar_main(monkeypatch, tmp_path, eventos, falhar_criacao=True)

    assert provisionar_cliente.main() == 1

    assert not capturado["cloud_init_path"].exists()


def test_main_sem_executar_so_planeja_e_nao_cria_nada(monkeypatch, tmp_path, capsys):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos, executar=False)
    oc = provisionar_cliente.origin_ca_cloudflare

    def _emitir_proibido(*_a, **_k):
        raise AssertionError("emitir_certificado não deveria ser chamado sem --executar")

    monkeypatch.setattr(oc, "emitir_certificado", _emitir_proibido)

    assert provisionar_cliente.main() == 0

    assert eventos == []
    saida = capsys.readouterr().out
    assert "Plano de provisionamento (DigitalOcean):" in saida
    assert "região: nyc1   tamanho: s-1vcpu-2gb" in saida
    assert "FALHA" not in saida


def test_main_desfaz_e_aponta_droplet_orfa_quando_custom_hostname_falha(monkeypatch, tmp_path, caplog):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos, falhar_hostname=True)

    assert provisionar_cliente.main() == 1

    assert eventos == [
        ("registrar", "ACAMODESTO/qion", "clienteteste-qion"),
        ("criar",),
        ("dns", "clienteteste.origins.qion.site", "203.0.113.10"),
        ("hostname", "app.clienteteste.com", "clienteteste.origins.qion.site"),
        ("remover_dns", "registro-id-teste"),
        ("remover", "ACAMODESTO/qion", 4242),
        ("revogar", "cert-id-teste"),
    ]
    assert "RECURSO ÓRFÃO: droplet id=droplet-id-teste" in caplog.text


def test_main_confere_acesso_externo_depois_do_ssl_ativo(monkeypatch, tmp_path, capsys):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos)
    pc = provisionar_cliente.provisionamento_comum
    dominios = []
    monkeypatch.setattr(pc, "verificar_acesso_externo", lambda dominio, *_a, **_k: dominios.append(dominio) or 307)

    assert provisionar_cliente.main() == 0

    assert dominios == ["app.clienteteste.com"]
    saida = capsys.readouterr().out
    assert "Acesso externo https://app.clienteteste.com/: 307" in saida
    assert "Tipo: CNAME" not in saida


def test_main_falha_sem_desfazer_quando_acesso_externo_nao_responde(monkeypatch, tmp_path, capsys):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos)
    pc = provisionar_cliente.provisionamento_comum
    monkeypatch.setattr(pc, "verificar_acesso_externo", lambda *_a, **_k: None)

    assert provisionar_cliente.main() == 1

    saida = capsys.readouterr().out
    assert "Acesso externo https://app.clienteteste.com/: sem resposta" in saida
    assert "checklist" in saida
    assert not any(evento[0].startswith(("remover", "revogar", "destruir")) for evento in eventos)


def test_main_sem_ssl_ativo_pede_cname_e_nao_confere_acesso(monkeypatch, tmp_path, capsys):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos)
    pc = provisionar_cliente.provisionamento_comum
    monkeypatch.setattr(pc, "poll_status", lambda *_a, **_k: "pending_validation")
    dominios = []
    monkeypatch.setattr(pc, "verificar_acesso_externo", lambda dominio, *_a, **_k: dominios.append(dominio) or 307)

    assert provisionar_cliente.main() == 0

    assert dominios == []
    assert "Tipo: CNAME" in capsys.readouterr().out


def test_apenas_poll_exige_acesso_externo(monkeypatch, tmp_path):
    _preparar_main(monkeypatch, tmp_path, [])
    pc = provisionar_cliente.provisionamento_comum
    monkeypatch.setattr(pc, "buscar_custom_hostname_id", lambda *_a: "hostname-id-teste")
    argv = ["provisionar_cliente.py", "--apenas-poll", "--slug", "clienteteste"]
    argv += ["--dominio", "app.clienteteste.com"]
    monkeypatch.setattr(sys, "argv", argv)

    monkeypatch.setattr(pc, "verificar_acesso_externo", lambda *_a, **_k: 522)
    assert provisionar_cliente.main() == 1

    monkeypatch.setattr(pc, "verificar_acesso_externo", lambda *_a, **_k: 307)
    assert provisionar_cliente.main() == 0


def _inventario(tmp_path):
    return tmp_path / "qion-operacao" / "inventario" / "certificados.json"


def _pem_real(monkeypatch, hostname="clienteteste.origins.qion.site"):
    oc = provisionar_cliente.origin_ca_cloudflare
    pem, _ = oc.gerar_autoassinado(hostname, validade_dias=30)
    monkeypatch.setattr(oc, "emitir_certificado", lambda *_a, **_k: ("cert-id-teste", pem))
    return pem


def test_main_grava_origin_ca_e_custom_hostname_no_inventario(monkeypatch, tmp_path, capsys):
    _preparar_main(monkeypatch, tmp_path, [])
    _pem_real(monkeypatch)

    assert provisionar_cliente.main() == 0

    dados = json.loads(_inventario(tmp_path).read_text(encoding="utf-8"))
    origin = dados["origin_ca"][0]
    assert origin["hostname"] == "clienteteste.origins.qion.site"
    assert (origin["provedor"], origin["conta"], origin["instancia"]) == (
        "digitalocean",
        "clienteteste",
        "droplet-id-teste",
    )
    assert (origin["nome_instancia"], origin["cert_id"]) == ("clienteteste-qion", "cert-id-teste")
    assert dados["custom_hostnames"] == [
        {"dominio": "app.clienteteste.com", "id": "hostname-id-teste", "origem": "clienteteste.origins.qion.site"}
    ]
    assert "INVENTÁRIO NÃO ATUALIZADO" not in capsys.readouterr().out


def test_main_com_pem_invalido_nao_falha_e_avisa_inventario_nao_atualizado(monkeypatch, tmp_path, capsys, caplog):
    _preparar_main(monkeypatch, tmp_path, [])

    assert provisionar_cliente.main() == 0

    assert not _inventario(tmp_path).exists()
    texto = capsys.readouterr().out + caplog.text
    assert "INVENTÁRIO NÃO ATUALIZADO" in texto
    assert "registrar-origin-ca --cert-id cert-id-teste" in texto
    assert "registrar-custom-hostname --dominio app.clienteteste.com" in texto


def test_main_nao_grava_inventario_quando_a_criacao_falha(monkeypatch, tmp_path):
    _preparar_main(monkeypatch, tmp_path, [], falhar_criacao=True)
    _pem_real(monkeypatch)

    assert provisionar_cliente.main() == 1

    assert not _inventario(tmp_path).exists()


def test_main_exibe_codigo_de_primeiro_acesso_e_grava_so_o_hash(monkeypatch, tmp_path, capsys, caplog):
    eventos = []
    _geradas, capturado = _preparar_main(monkeypatch, tmp_path, eventos)

    assert provisionar_cliente.main() == 0

    saida = capsys.readouterr()
    achado = re.search(r"Código de primeiro acesso.*: (\S+)$", saida.out, re.MULTILINE)
    assert achado, "o resumo final não mostra o código de primeiro acesso"
    codigo = achado.group(1)
    hash_esperado = hashlib.sha256(codigo.replace("-", "").encode("utf-8")).hexdigest()
    assert f"QUION_PRIMEIRO_ACESSO_HASH={hash_esperado}" in capturado["cloud_init"]
    assert codigo not in capturado["cloud_init"]
    assert codigo not in saida.err
    assert codigo not in caplog.text
