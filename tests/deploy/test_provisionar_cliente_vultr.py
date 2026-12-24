import base64
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

_MODULO_PATH = Path(__file__).parent.parent.parent / "deploy" / "provisionar_cliente_vultr.py"
_spec = importlib.util.spec_from_file_location("provisionar_cliente_vultr", _MODULO_PATH)
provisionar_cliente_vultr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(provisionar_cliente_vultr)

_KNOWN_HOSTS = "github.com ssh-ed25519 AAAAchave1\ngithub.com ecdsa-sha2-nistp256 AAAAchave2"
_CERT_FALSO = "-----BEGIN CERTIFICATE-----\nCERT-FAKE\n-----END CERTIFICATE-----\n"
_CHAVE_ORIGIN_FALSA = "-----BEGIN PRIVATE KEY-----\nKEY-FAKE\n-----END PRIVATE KEY-----\n"


def _preparar_main(
    monkeypatch,
    tmp_path,
    eventos,
    falhar_criacao=False,
    falhar_resolver_ssh=False,
    snapshot_id="snapshot-teste",
    falhar_known_hosts=False,
    falhar_aguardar=False,
    falhar_hostname=False,
    executar=True,
    instancias_existentes=(),
):
    dk = provisionar_cliente_vultr.deploy_key_github
    cp = provisionar_cliente_vultr.contas_provedor
    va = provisionar_cliente_vultr.vultr_api
    oc = provisionar_cliente_vultr.origin_ca_cloudflare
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

    def _resolver_ssh(*_a, **_k):
        eventos.append(("resolver_ssh",))
        if falhar_resolver_ssh:
            raise va.VultrError("Falha ao resolver chave SSH: simulado")
        return "ssh-key-id-teste"

    def _known_hosts(_cliente):
        if falhar_known_hosts:
            raise dk.DeployKeyError("known_hosts do GitHub: simulado")
        return _KNOWN_HOSTS

    def _aguardar(*_a, **_k):
        if falhar_aguardar:
            raise va.VultrError("Instância não ficou pronta: simulado")
        return "203.0.113.10"

    def _destruir(_chave, instance_id):
        eventos.append(("destruir", instance_id))
        return True

    capturado = {}

    def _criar(_chave, **kwargs):
        capturado.update(kwargs)
        eventos.append(("criar",))
        if falhar_criacao:
            raise va.VultrError("Falha ao criar instância Vultr: simulado")
        return "instance-id-teste"

    monkeypatch.delenv("QION_REPO_GIT", raising=False)
    monkeypatch.setattr(cp, "carregar_cloudflare", lambda: {"CF_API_TOKEN": "token-teste", "CF_ZONE_ID": "zona-teste"})
    monkeypatch.setattr(cp, "carregar_conta", lambda _conta: {"PROVEDOR": "vultr", "VULTR_API_KEY": "vultr-teste"})
    monkeypatch.setattr(dk, "gerar_par_chave", _gerar_par)
    monkeypatch.setattr(dk, "known_hosts_github", _known_hosts)
    monkeypatch.setattr(dk, "registrar_deploy_key", _registrar)
    monkeypatch.setattr(dk, "remover_deploy_key", _remover)
    monkeypatch.setattr(oc, "gerar_chave_e_csr", lambda hostname: (_CHAVE_ORIGIN_FALSA, "csr-fake"))
    monkeypatch.setattr(oc, "emitir_certificado", lambda *_a, **_k: ("cert-id-teste", _CERT_FALSO))
    monkeypatch.setattr(oc, "revogar_certificado", _revogar)
    monkeypatch.setattr(va, "resolver_chave_ssh", _resolver_ssh)
    monkeypatch.setattr(va, "criar_instancia", _criar)
    monkeypatch.setattr(va, "aguardar_instancia", _aguardar)
    monkeypatch.setattr(va, "destruir_instancia", _destruir)
    pc = provisionar_cliente_vultr.provisionamento_comum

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
    monkeypatch.setattr(va, "listar_planos", lambda _chave: [{"id": "vc2-1c-2gb", "ram": 2048, "monthly_cost": 12.0}])
    permissoes = {"/instances": 200, "/ssh-keys": 200, "/plans": 200, "/snapshots": 200}
    monkeypatch.setattr(va, "verificar_permissoes", lambda _chave: permissoes)
    monkeypatch.setattr(va, "listar_instancias", lambda _chave: [{"label": nome} for nome in instancias_existentes])
    monkeypatch.setattr(provisionar_cliente_vultr.secrets, "token_hex", lambda _n: "segredo-admin-de-teste")

    (tmp_path / "qion-operacao").mkdir()
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path / "qion-operacao"))

    argv = [
        "provisionar_cliente_vultr.py",
        "--conta",
        "clienteteste",
        "--slug",
        "clienteteste",
        "--dominio",
        "app.clienteteste.com",
        "--release-tag",
        "v0.0.0-teste",
    ]
    monkeypatch.setattr(
        va,
        "resolver_regiao_plano",
        lambda _chave, regiao, plano, planos=None: (regiao or "sao", plano or "vc2-1c-2gb"),
    )

    if executar:
        argv.append("--executar")
    if snapshot_id:
        argv += ["--snapshot-id", snapshot_id]
    monkeypatch.setattr(sys, "argv", argv)
    return geradas, capturado


def test_main_registra_deploy_key_antes_de_criar_instancia(monkeypatch, tmp_path, capsys, caplog):
    eventos = []
    geradas, _capturado = _preparar_main(monkeypatch, tmp_path, eventos)

    assert provisionar_cliente_vultr.main() == 0

    assert eventos == [
        ("registrar", "ACAMODESTO/qion", "clienteteste-qion"),
        ("resolver_ssh",),
        ("criar",),
        ("dns", "clienteteste.origins.qion.site", "203.0.113.10"),
        ("hostname", "app.clienteteste.com", "clienteteste.origins.qion.site"),
    ]
    saida = capsys.readouterr()
    assert "clienteteste-qion" in saida.out
    assert "4242" in saida.out
    assert "cert-id-teste" in saida.out
    for texto in (saida.out, saida.err, caplog.text):
        assert "segredo-admin-de-teste" not in texto
        assert geradas["privada"] not in texto
        assert "OPENSSH PRIVATE KEY" not in texto
        assert _CHAVE_ORIGIN_FALSA not in texto


def test_main_remove_deploy_key_e_revoga_certificado_quando_criacao_da_instancia_falha(monkeypatch, tmp_path):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos, falhar_criacao=True)

    assert provisionar_cliente_vultr.main() == 1

    assert eventos == [
        ("registrar", "ACAMODESTO/qion", "clienteteste-qion"),
        ("resolver_ssh",),
        ("criar",),
        ("remover", "ACAMODESTO/qion", 4242),
        ("revogar", "cert-id-teste"),
    ]


def test_main_remove_deploy_key_e_revoga_certificado_quando_resolver_ssh_falha(monkeypatch, tmp_path):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos, falhar_resolver_ssh=True)

    assert provisionar_cliente_vultr.main() == 1

    assert eventos == [
        ("registrar", "ACAMODESTO/qion", "clienteteste-qion"),
        ("resolver_ssh",),
        ("remover", "ACAMODESTO/qion", 4242),
        ("revogar", "cert-id-teste"),
    ]


def test_main_sem_snapshot_passa_snapshot_id_none(monkeypatch, tmp_path):
    eventos = []
    _geradas, capturado = _preparar_main(monkeypatch, tmp_path, eventos, snapshot_id=None)

    assert provisionar_cliente_vultr.main() == 0
    assert capturado["snapshot_id"] is None


def test_main_plano_indisponivel_interrompe_antes_de_emitir_certificado(monkeypatch, tmp_path):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos)
    va = provisionar_cliente_vultr.vultr_api
    oc = provisionar_cliente_vultr.origin_ca_cloudflare

    def _resolver(_chave, _regiao, _plano, planos=None):
        raise va.VultrError("Plano indisponível: simulado")

    monkeypatch.setattr(va, "resolver_regiao_plano", _resolver)

    def _emitir_proibido(*_a, **_k):
        raise AssertionError("emitir_certificado não deveria ser chamado quando o plano é indisponível")

    monkeypatch.setattr(oc, "emitir_certificado", _emitir_proibido)

    assert provisionar_cliente_vultr.main() == 1
    assert eventos == []


def test_main_conta_provedor_trocado_levanta_erro(monkeypatch, tmp_path):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos)
    cp = provisionar_cliente_vultr.contas_provedor
    monkeypatch.setattr(cp, "carregar_conta", lambda _conta: {"PROVEDOR": "digitalocean", "DIGITALOCEAN_TOKEN": "x"})

    assert provisionar_cliente_vultr.main() == 1


def test_main_emite_certificado_com_hostname_interno_do_slug(monkeypatch, tmp_path):
    eventos = []
    capturado_cert = {}
    _preparar_main(monkeypatch, tmp_path, eventos)
    oc = provisionar_cliente_vultr.origin_ca_cloudflare

    def _emitir(_token, hostname, _csr):
        capturado_cert["hostname"] = hostname
        return "cert-id-teste", _CERT_FALSO

    monkeypatch.setattr(oc, "emitir_certificado", _emitir)

    assert provisionar_cliente_vultr.main() == 0
    assert capturado_cert["hostname"] == "clienteteste.origins.qion.site"


def test_main_revoga_certificado_quando_falha_antes_da_deploy_key(monkeypatch, tmp_path):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos, falhar_known_hosts=True)

    assert provisionar_cliente_vultr.main() == 1

    assert eventos == [("revogar", "cert-id-teste")]


def test_main_destroi_instancia_remove_chave_e_revoga_quando_aguardar_falha(monkeypatch, tmp_path):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos, falhar_aguardar=True)

    assert provisionar_cliente_vultr.main() == 1

    assert eventos == [
        ("registrar", "ACAMODESTO/qion", "clienteteste-qion"),
        ("resolver_ssh",),
        ("criar",),
        ("destruir", "instance-id-teste"),
        ("remover", "ACAMODESTO/qion", 4242),
        ("revogar", "cert-id-teste"),
    ]


def test_main_envia_cloud_init_em_memoria_sem_gravar_arquivo(monkeypatch, tmp_path):
    eventos = []
    _geradas, capturado = _preparar_main(monkeypatch, tmp_path, eventos)
    deploy_dir = _MODULO_PATH.parent
    antes = set(deploy_dir.glob("_gerado_cloud-init-*"))

    assert provisionar_cliente_vultr.main() == 0

    user_data = base64.b64decode(capturado["user_data_b64"]).decode("utf-8")
    assert "KEY-FAKE" in user_data
    assert set(deploy_dir.glob("_gerado_cloud-init-*")) == antes


def test_main_sem_executar_so_planeja_e_nao_cria_nada(monkeypatch, tmp_path, capsys):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos, executar=False)
    oc = provisionar_cliente_vultr.origin_ca_cloudflare

    def _emitir_proibido(*_a, **_k):
        raise AssertionError("emitir_certificado não deveria ser chamado sem --executar")

    monkeypatch.setattr(oc, "emitir_certificado", _emitir_proibido)

    assert provisionar_cliente_vultr.main() == 0

    assert eventos == []
    saida = capsys.readouterr().out
    assert "Plano de provisionamento:" in saida
    assert "região: sao   plano: vc2-1c-2gb" in saida
    assert "OK  custo por hora <= teto (US$ 0.05)" in saida
    assert "OK  nenhuma instância clienteteste-qion na conta" in saida
    assert "FALHA" not in saida


def test_main_instancia_com_mesmo_nome_impede_execucao(monkeypatch, tmp_path, capsys):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos, instancias_existentes=("clienteteste-qion",))

    assert provisionar_cliente_vultr.main() == 1

    assert eventos == []
    saida = capsys.readouterr().out
    assert "FALHA  nenhuma instância clienteteste-qion na conta" in saida
    assert "Planejamento falhou — nada foi criado." in saida


def test_main_custo_acima_do_teto_impede_execucao(monkeypatch, tmp_path, capsys):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos)
    monkeypatch.setattr(sys, "argv", sys.argv + ["--teto-usd", "0.01"])

    assert provisionar_cliente_vultr.main() == 1

    assert eventos == []
    assert "FALHA  custo por hora <= teto (US$ 0.01)" in capsys.readouterr().out


def test_main_desfaz_tudo_quando_custom_hostname_falha(monkeypatch, tmp_path, caplog):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos, falhar_hostname=True)

    assert provisionar_cliente_vultr.main() == 1

    assert eventos == [
        ("registrar", "ACAMODESTO/qion", "clienteteste-qion"),
        ("resolver_ssh",),
        ("criar",),
        ("dns", "clienteteste.origins.qion.site", "203.0.113.10"),
        ("hostname", "app.clienteteste.com", "clienteteste.origins.qion.site"),
        ("remover_dns", "registro-id-teste"),
        ("destruir", "instance-id-teste"),
        ("remover", "ACAMODESTO/qion", 4242),
        ("revogar", "cert-id-teste"),
    ]
    assert "RECURSO ÓRFÃO" not in caplog.text


def test_main_confere_acesso_externo_depois_do_ssl_ativo(monkeypatch, tmp_path, capsys):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos)
    pc = provisionar_cliente_vultr.provisionamento_comum
    dominios = []
    monkeypatch.setattr(pc, "verificar_acesso_externo", lambda dominio, *_a, **_k: dominios.append(dominio) or 307)

    assert provisionar_cliente_vultr.main() == 0

    assert dominios == ["app.clienteteste.com"]
    saida = capsys.readouterr().out
    assert "Acesso externo https://app.clienteteste.com/: 307" in saida
    assert "Tipo: CNAME" not in saida


def test_main_falha_sem_desfazer_quando_acesso_externo_nao_responde(monkeypatch, tmp_path, capsys):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos)
    pc = provisionar_cliente_vultr.provisionamento_comum
    monkeypatch.setattr(pc, "verificar_acesso_externo", lambda *_a, **_k: None)

    assert provisionar_cliente_vultr.main() == 1

    saida = capsys.readouterr().out
    assert "Acesso externo https://app.clienteteste.com/: sem resposta" in saida
    assert "checklist" in saida
    assert not any(evento[0].startswith(("remover", "revogar", "destruir")) for evento in eventos)


def test_main_sem_ssl_ativo_pede_cname_e_nao_confere_acesso(monkeypatch, tmp_path, capsys):
    eventos = []
    _preparar_main(monkeypatch, tmp_path, eventos)
    pc = provisionar_cliente_vultr.provisionamento_comum
    monkeypatch.setattr(pc, "poll_status", lambda *_a, **_k: "pending_validation")
    dominios = []
    monkeypatch.setattr(pc, "verificar_acesso_externo", lambda dominio, *_a, **_k: dominios.append(dominio) or 307)

    assert provisionar_cliente_vultr.main() == 0

    assert dominios == []
    assert "Tipo: CNAME" in capsys.readouterr().out


def test_apenas_poll_exige_acesso_externo(monkeypatch, tmp_path):
    _preparar_main(monkeypatch, tmp_path, [])
    pc = provisionar_cliente_vultr.provisionamento_comum
    monkeypatch.setattr(pc, "buscar_custom_hostname_id", lambda *_a: "hostname-id-teste")
    argv = ["provisionar_cliente_vultr.py", "--apenas-poll", "--slug", "clienteteste"]
    argv += ["--dominio", "app.clienteteste.com"]
    monkeypatch.setattr(sys, "argv", argv)

    monkeypatch.setattr(pc, "verificar_acesso_externo", lambda *_a, **_k: 522)
    assert provisionar_cliente_vultr.main() == 1

    monkeypatch.setattr(pc, "verificar_acesso_externo", lambda *_a, **_k: 307)
    assert provisionar_cliente_vultr.main() == 0


def _inventario(tmp_path):
    return tmp_path / "qion-operacao" / "inventario" / "certificados.json"


def _pem_real(monkeypatch, hostname="clienteteste.origins.qion.site"):
    oc = provisionar_cliente_vultr.origin_ca_cloudflare
    pem, _ = oc.gerar_autoassinado(hostname, validade_dias=30)
    monkeypatch.setattr(oc, "emitir_certificado", lambda *_a, **_k: ("cert-id-teste", pem))
    return pem


def test_main_grava_origin_ca_e_custom_hostname_no_inventario(monkeypatch, tmp_path, capsys):
    _preparar_main(monkeypatch, tmp_path, [])
    _pem_real(monkeypatch)

    assert provisionar_cliente_vultr.main() == 0

    dados = json.loads(_inventario(tmp_path).read_text(encoding="utf-8"))
    origin = dados["origin_ca"][0]
    assert origin["hostname"] == "clienteteste.origins.qion.site"
    assert (origin["provedor"], origin["conta"], origin["instancia"]) == ("vultr", "clienteteste", "instance-id-teste")
    assert (origin["nome_instancia"], origin["cert_id"]) == ("clienteteste-qion", "cert-id-teste")
    assert dados["custom_hostnames"] == [
        {"dominio": "app.clienteteste.com", "id": "hostname-id-teste", "origem": "clienteteste.origins.qion.site"}
    ]
    assert "INVENTÁRIO NÃO ATUALIZADO" not in capsys.readouterr().out


def test_main_com_pem_invalido_nao_falha_e_avisa_inventario_nao_atualizado(monkeypatch, tmp_path, capsys, caplog):
    _preparar_main(monkeypatch, tmp_path, [])

    assert provisionar_cliente_vultr.main() == 0

    assert not _inventario(tmp_path).exists()
    texto = capsys.readouterr().out + caplog.text
    assert "INVENTÁRIO NÃO ATUALIZADO" in texto
    assert "registrar-origin-ca --cert-id cert-id-teste" in texto
    assert "registrar-custom-hostname --dominio app.clienteteste.com" in texto


def test_main_nao_grava_inventario_quando_a_criacao_falha(monkeypatch, tmp_path):
    _preparar_main(monkeypatch, tmp_path, [], falhar_criacao=True)
    _pem_real(monkeypatch)

    assert provisionar_cliente_vultr.main() == 1

    assert not _inventario(tmp_path).exists()


def test_main_exibe_codigo_de_primeiro_acesso_e_grava_so_o_hash(monkeypatch, tmp_path, capsys, caplog):
    eventos = []
    _geradas, capturado = _preparar_main(monkeypatch, tmp_path, eventos)

    assert provisionar_cliente_vultr.main() == 0

    saida = capsys.readouterr()
    achado = re.search(r"Código de primeiro acesso.*: (\S+)$", saida.out, re.MULTILINE)
    assert achado, "o resumo final não mostra o código de primeiro acesso"
    codigo = achado.group(1)
    hash_esperado = hashlib.sha256(codigo.replace("-", "").encode("utf-8")).hexdigest()
    user_data = base64.b64decode(capturado["user_data_b64"]).decode("utf-8")
    assert f"QUION_PRIMEIRO_ACESSO_HASH={hash_esperado}" in user_data
    assert codigo not in user_data
    assert codigo not in saida.err
    assert codigo not in caplog.text
