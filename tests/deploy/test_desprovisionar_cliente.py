import functools
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

_MODULO_PATH = Path(__file__).parent.parent.parent / "deploy" / "desprovisionar_cliente.py"
_ORIGEM = "teste.origins.qion.site"
_DOMINIO = "app-teste.cliente.com.br"
_NOME = "teste-qion"
_ARGV_PLANO = ["desprovisionar_cliente.py", "--conta", "cliente", "--slug", "teste", "--dominio", _DOMINIO]
_ARGV_EXECUTAR = [*_ARGV_PLANO, "--executar", "--confirmar", "teste", "--backup-final", "dispensado"]


@functools.cache
def _modulo():
    spec = importlib.util.spec_from_file_location("desprovisionar_cliente_teste", _MODULO_PATH)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _inventario(conta="cliente", provedor="vultr", instancia="inst-1", dominio=_DOMINIO):
    return {
        "versao": 1,
        "origin_ca": [
            {
                "hostname": _ORIGEM,
                "cert_id": "cert-1",
                "serial": "AB",
                "expira_em": "2041-01-01T00:00:00Z",
                "provedor": provedor,
                "conta": conta,
                "instancia": instancia,
                "nome_instancia": _NOME,
            },
            {
                "hostname": "outro.origins.qion.site",
                "cert_id": "cert-9",
                "serial": "CD",
                "expira_em": "2041-01-01T00:00:00Z",
                "provedor": "vultr",
                "conta": "outro",
                "instancia": "inst-9",
                "nome_instancia": "outro-qion",
            },
        ],
        "custom_hostnames": [
            {"dominio": dominio, "id": "ch-1", "origem": _ORIGEM},
            {"dominio": "app.outro.com.br", "id": "ch-9", "origem": "outro.origins.qion.site"},
        ],
    }


def _preparar(monkeypatch, tmp_path, argv, provedor="vultr", inventario=None, estado=None, falhar=()):
    mod = _modulo()
    eventos = []
    mundo = {
        "custom_hostnames": [{"id": "ch-1", "hostname": _DOMINIO, "custom_origin_server": _ORIGEM}],
        "registros": [{"id": "rec-1", "name": _ORIGEM}],
        "instancias": [{"id": "inst-1", "label": _NOME}, {"id": "inst-9", "label": "outro-qion"}],
        "deploy_keys": [{"id": 41, "title": _NOME}, {"id": 99, "title": "outro-qion"}],
        "certificados": [
            {"id": "cert-1", "hostnames": [_ORIGEM]},
            {"id": "cert-0", "hostnames": [_ORIGEM], "revoked_at": "2026-01-01"},
            {"id": "cert-9", "hostnames": ["outro.origins.qion.site"]},
        ],
    }
    mundo.update(estado or {})
    caminho = tmp_path / "certificados.json"
    caminho.write_text(json.dumps(inventario if inventario is not None else _inventario()), encoding="utf-8")

    pc, va, dk, oc, cp, ic = (
        mod.provisionamento_comum,
        mod.vultr_api,
        mod.deploy_key_github,
        mod.origin_ca_cloudflare,
        mod.contas_provedor,
        mod.inventario_certificados,
    )

    def _tirar(lista, chave, valor, evento):
        eventos.append(evento)
        if evento[0] in falhar:
            return False
        mundo[lista] = [item for item in mundo[lista] if item[chave] != valor]
        return True

    conta = {"PROVEDOR": provedor, "VULTR_API_KEY": "vultr-teste", "DIGITALOCEAN_TOKEN": "do-teste"}
    monkeypatch.setattr(cp, "carregar_cloudflare", lambda: {"CF_API_TOKEN": "cf-teste", "CF_ZONE_ID": "zona"})
    monkeypatch.setattr(cp, "carregar_conta", lambda _conta: conta)
    monkeypatch.setattr(ic, "caminho_padrao", lambda: caminho)
    monkeypatch.setattr(dk, "repo_git", lambda: "ACAMODESTO/qion")
    monkeypatch.setattr(
        pc, "listar_custom_hostnames", lambda _t, _z, d: [i for i in mundo["custom_hostnames"] if i["hostname"] == d]
    )
    monkeypatch.setattr(pc, "listar_registros_dns", lambda _t, _z, n: [i for i in mundo["registros"] if i["name"] == n])
    monkeypatch.setattr(
        pc, "remover_custom_hostname", lambda _t, _z, i: _tirar("custom_hostnames", "id", i, ("custom_hostname", i))
    )
    monkeypatch.setattr(pc, "remover_registro_dns", lambda _t, _z, i: _tirar("registros", "id", i, ("registro", i)))
    monkeypatch.setattr(va, "listar_instancias", lambda _c: list(mundo["instancias"]))
    monkeypatch.setattr(va, "destruir_instancia", lambda _c, i: _tirar("instancias", "id", i, ("instancia", i)))
    monkeypatch.setattr(dk, "listar_deploy_keys", lambda _r: list(mundo["deploy_keys"]))
    monkeypatch.setattr(dk, "remover_deploy_key", lambda _r, i: _tirar("deploy_keys", "id", i, ("deploy_key", i)))

    def _revogar(_t, cert_id):
        eventos.append(("certificado", cert_id))
        if "certificado" not in falhar:
            for item in mundo["certificados"]:
                if item["id"] == cert_id:
                    item["revoked_at"] = "2026-10-26"
        return True

    def _consultar(_t, caminho_api, _params=None):
        cert_id = caminho_api.rsplit("/", 1)[-1]
        item = next((i for i in mundo["certificados"] if i["id"] == cert_id), None)
        return (200, {"result": item}) if item else (404, {})

    monkeypatch.setattr(oc, "listar_paginado", lambda *_a, **_k: ([dict(i) for i in mundo["certificados"]], None))
    monkeypatch.setattr(oc, "revogar_certificado", _revogar)
    monkeypatch.setattr(oc, "consultar", _consultar)
    monkeypatch.setattr(mod, "_esperar", lambda _s: eventos.append(("esperar",)))
    monkeypatch.setattr(sys, "argv", list(argv))
    return mod, eventos, mundo, caminho


def test_planejamento_lista_o_que_existe_e_nao_remove_nada(monkeypatch, tmp_path, capsys):
    mod, eventos, _mundo, caminho = _preparar(monkeypatch, tmp_path, _ARGV_PLANO)
    antes = caminho.read_bytes()

    assert mod.main() == 0

    saida = capsys.readouterr().out
    assert "remover  Custom Hostname app-teste.cliente.com.br id ch-1" in saida
    assert "remover  registro DNS teste.origins.qion.site id rec-1" in saida
    assert "remover  instância vultr id inst-1" in saida
    assert "remover  deploy key teste-qion id 41" in saida
    assert "revogar  certificado Origin CA id cert-1" in saida
    assert "cert-0" not in saida and "inst-9" not in saida and "id 99" not in saida
    assert "FALHA" not in saida
    assert eventos == []
    assert caminho.read_bytes() == antes


def test_executar_remove_na_ordem_e_tira_do_inventario(monkeypatch, tmp_path):
    mod, eventos, _mundo, caminho = _preparar(monkeypatch, tmp_path, _ARGV_EXECUTAR)

    assert mod.main() == 0

    assert eventos == [
        ("custom_hostname", "ch-1"),
        ("registro", "rec-1"),
        ("instancia", "inst-1"),
        ("deploy_key", 41),
        ("certificado", "cert-1"),
    ]
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    assert [e["hostname"] for e in dados["origin_ca"]] == ["outro.origins.qion.site"]
    assert [e["dominio"] for e in dados["custom_hostnames"]] == ["app.outro.com.br"]


def test_executar_sem_confirmar_igual_ao_slug_nao_consulta_nada(monkeypatch, tmp_path):
    argv = [*_ARGV_PLANO, "--executar", "--confirmar", "outro", "--backup-final", "dispensado"]
    mod, eventos, _mundo, _caminho = _preparar(monkeypatch, tmp_path, argv)
    monkeypatch.setattr(mod.contas_provedor, "carregar_cloudflare", lambda: eventos.append(("cloudflare",)))

    assert mod.main() == 1
    assert eventos == []


def test_executar_sem_backup_final_nao_consulta_nada(monkeypatch, tmp_path):
    argv = [*_ARGV_PLANO, "--executar", "--confirmar", "teste"]
    mod, eventos, _mundo, _caminho = _preparar(monkeypatch, tmp_path, argv)
    monkeypatch.setattr(mod.contas_provedor, "carregar_cloudflare", lambda: eventos.append(("cloudflare",)))

    assert mod.main() == 1
    assert eventos == []


def test_slug_invalido_e_recusado(monkeypatch, tmp_path):
    argv = ["desprovisionar_cliente.py", "--conta", "cliente", "--slug", "Teste X", "--dominio", _DOMINIO]
    mod, eventos, _mundo, _caminho = _preparar(monkeypatch, tmp_path, argv)

    assert mod.main() == 1
    assert eventos == []


def test_custom_hostname_com_outra_origem_bloqueia_a_execucao(monkeypatch, tmp_path, capsys):
    estado = {"custom_hostnames": [{"id": "ch-1", "hostname": _DOMINIO, "custom_origin_server": "x.origins.qion.site"}]}
    mod, eventos, _mundo, _caminho = _preparar(monkeypatch, tmp_path, _ARGV_EXECUTAR, estado=estado)

    assert mod.main() == 1
    assert "FALHA  Custom Hostname" in capsys.readouterr().out
    assert eventos == []


def test_inventario_de_outra_conta_bloqueia_a_execucao(monkeypatch, tmp_path, capsys):
    mod, eventos, _mundo, _caminho = _preparar(
        monkeypatch, tmp_path, _ARGV_EXECUTAR, inventario=_inventario(conta="producao")
    )

    assert mod.main() == 1
    assert "FALHA  inventário: conta producao = cliente" in capsys.readouterr().out
    assert eventos == []


def test_dominio_diferente_do_inventario_bloqueia_a_execucao(monkeypatch, tmp_path, capsys):
    mod, eventos, _mundo, _caminho = _preparar(
        monkeypatch, tmp_path, _ARGV_EXECUTAR, inventario=_inventario(dominio="app.cliente.com.br")
    )

    assert mod.main() == 1
    assert "FALHA  inventário: domínio app.cliente.com.br" in capsys.readouterr().out
    assert eventos == []


def test_duas_instancias_com_o_nome_do_cliente_bloqueiam_a_execucao(monkeypatch, tmp_path):
    estado = {"instancias": [{"id": "inst-1", "label": _NOME}, {"id": "inst-2", "label": _NOME}]}
    mod, eventos, _mundo, _caminho = _preparar(monkeypatch, tmp_path, _ARGV_EXECUTAR, estado=estado)

    assert mod.main() == 1
    assert eventos == []


def test_falha_num_passo_segue_os_demais_e_mantem_o_inventario(monkeypatch, tmp_path, capsys):
    mod, eventos, _mundo, caminho = _preparar(monkeypatch, tmp_path, _ARGV_EXECUTAR, falhar=("deploy_key",))
    antes = caminho.read_bytes()

    assert mod.main() == 1

    assert [evento[0] for evento in eventos] == [
        "custom_hostname",
        "registro",
        "instancia",
        "deploy_key",
        "certificado",
    ]
    saida = capsys.readouterr().out
    assert "deploy key teste-qion (id 41, repo ACAMODESTO/qion)" in saida
    assert "Inventário de certificados mantido." in saida
    assert caminho.read_bytes() == antes


def test_excecao_num_passo_vira_pendencia_e_segue(monkeypatch, tmp_path):
    mod, eventos, _mundo, _caminho = _preparar(monkeypatch, tmp_path, _ARGV_EXECUTAR)

    def _explodir(_c, _i):
        raise mod.vultr_api.VultrError("Vultr DELETE /instances/inst-1 falhou: simulado")

    monkeypatch.setattr(mod.vultr_api, "destruir_instancia", _explodir)

    assert mod.main() == 1
    assert ("deploy_key", 41) in eventos
    assert ("certificado", "cert-1") in eventos


def test_remocao_vale_pela_nova_leitura_e_nao_pela_resposta(monkeypatch, tmp_path):
    mod, _eventos, mundo, _caminho = _preparar(monkeypatch, tmp_path, _ARGV_EXECUTAR)

    def _remove_mas_responde_falso(_t, _z, hostname_id):
        mundo["custom_hostnames"] = [i for i in mundo["custom_hostnames"] if i["id"] != hostname_id]
        return False

    monkeypatch.setattr(mod.provisionamento_comum, "remover_custom_hostname", _remove_mas_responde_falso)
    assert mod.remover_custom_hostname_e_conferir("t", "z", _DOMINIO, "ch-1") is True

    mundo["registros"] = [{"id": "rec-1", "name": _ORIGEM}]
    monkeypatch.setattr(mod.provisionamento_comum, "remover_registro_dns", lambda *_a: True)
    assert mod.remover_registro_e_conferir("t", "z", _ORIGEM, "rec-1") is False


def test_nada_a_remover_sai_com_zero(monkeypatch, tmp_path, capsys):
    estado = {"custom_hostnames": [], "registros": [], "instancias": [], "deploy_keys": [], "certificados": []}
    vazio = {"versao": 1, "origin_ca": [], "custom_hostnames": []}
    mod, eventos, _mundo, _caminho = _preparar(monkeypatch, tmp_path, _ARGV_EXECUTAR, inventario=vazio, estado=estado)

    assert mod.main() == 0
    assert "Nada a remover para este cliente." in capsys.readouterr().out
    assert eventos == []


def test_so_o_inventario_sobrou_e_removido(monkeypatch, tmp_path):
    estado = {"custom_hostnames": [], "registros": [], "instancias": [], "deploy_keys": [], "certificados": []}
    mod, eventos, _mundo, caminho = _preparar(monkeypatch, tmp_path, _ARGV_EXECUTAR, estado=estado)

    assert mod.main() == 0
    assert eventos == []
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    assert [e["hostname"] for e in dados["origin_ca"]] == ["outro.origins.qion.site"]


def test_digitalocean_apaga_droplet_por_id_com_force_e_token_so_no_env(monkeypatch, tmp_path):
    mod, eventos, _mundo, _caminho = _preparar(
        monkeypatch, tmp_path, _ARGV_EXECUTAR, provedor="digitalocean", inventario=_inventario(provedor="digitalocean")
    )
    droplets = {"inst-1": _NOME, "inst-9": "outro-qion"}
    chamadas = []

    def _run(cmd, **kwargs):
        chamadas.append((cmd, kwargs["env"].get("DIGITALOCEAN_ACCESS_TOKEN")))
        if cmd[3] == "delete":
            droplets.pop(cmd[4])
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        saida = "\n".join(f"{i} {n}" for i, n in droplets.items())
        return subprocess.CompletedProcess(cmd, 0, stdout=saida, stderr="")

    monkeypatch.setattr(mod.subprocess, "run", _run)

    assert mod.main() == 0

    deletes = [cmd for cmd, _token in chamadas if cmd[3] == "delete"]
    assert deletes == [["doctl", "compute", "droplet", "delete", "inst-1", "--force"]]
    assert all(token == "do-teste" for _cmd, token in chamadas)
    assert all("do-teste" not in " ".join(cmd) for cmd, _token in chamadas)
    assert "inst-9" in droplets
    assert ("deploy_key", 41) in eventos


def test_digitalocean_confere_ate_a_droplet_sumir_da_lista(monkeypatch, tmp_path):
    mod, eventos, _mundo, _caminho = _preparar(monkeypatch, tmp_path, _ARGV_PLANO, provedor="digitalocean")
    listagens = iter(["inst-1 teste-qion", "inst-1 teste-qion", ""])

    def _run(cmd, **_kwargs):
        saida = "" if cmd[3] == "delete" else next(listagens)
        return subprocess.CompletedProcess(cmd, 0, stdout=saida, stderr="")

    monkeypatch.setattr(mod.subprocess, "run", _run)

    assert mod.remover_instancia("digitalocean", "do-teste", "inst-1") is True
    assert eventos == [("esperar",), ("esperar",)]


def test_digitalocean_delete_com_erro_nao_confere(monkeypatch, tmp_path):
    mod, _eventos, _mundo, _caminho = _preparar(monkeypatch, tmp_path, _ARGV_PLANO, provedor="digitalocean")
    chamadas = []

    def _run(cmd, **_kwargs):
        chamadas.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="Error: 404")

    monkeypatch.setattr(mod.subprocess, "run", _run)

    assert mod.remover_instancia("digitalocean", "do-teste", "inst-1") is False
    assert len(chamadas) == 1


def test_certificados_ativos_filtra_hostname_e_revogados(monkeypatch, tmp_path):
    mod, _eventos, _mundo, _caminho = _preparar(monkeypatch, tmp_path, _ARGV_PLANO)

    assert mod.certificados_ativos("t", "zona", _ORIGEM) == ["cert-1"]


def test_revogacao_vale_pela_consulta(monkeypatch, tmp_path):
    mod, _eventos, _mundo, _caminho = _preparar(monkeypatch, tmp_path, _ARGV_PLANO, falhar=("certificado",))

    assert mod.revogar_e_conferir("t", "cert-1") is False
