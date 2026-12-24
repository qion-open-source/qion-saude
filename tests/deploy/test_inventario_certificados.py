import importlib.util
import json
from pathlib import Path

import httpx
import pytest

_RAIZ = Path(__file__).parent.parent.parent
_MODULO_PATH = _RAIZ / "deploy" / "inventario_certificados.py"
_ORIGIN_CA_PATH = _RAIZ / "deploy" / "origin_ca_cloudflare.py"
_HOST = "exemplo.origins.qion.site"
_CERT_ID = "cert-id-teste"
_DOMINIO = "app.exemplo.com.br"


def _carregar():
    spec = importlib.util.spec_from_file_location("inventario_certificados", _MODULO_PATH)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _pem(host=_HOST):
    spec = importlib.util.spec_from_file_location("origin_ca_cloudflare", _ORIGIN_CA_PATH)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo.gerar_autoassinado(host, validade_dias=30)[0]


def _entrada(mod, host=_HOST, cert_id=_CERT_ID, pem=None, **extra):
    campos = {"provedor": "vultr", "conta": "exemplo", "instancia": "inst-1", "nome_instancia": "cs-qion"}
    campos.update(extra)
    return mod.entrada_origin_ca(host, cert_id, pem or _pem(host), **campos)


class _Resposta:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class _Api:
    def __init__(self, monkeypatch, mod, certificado=None, custom=None, status=200):
        self.chamadas = []
        self.certificado = certificado
        self.custom = custom if custom is not None else []
        self.status = status
        cf = {"CF_API_TOKEN": "token-secreto-teste", "CF_ZONE_ID": "zona-teste"}
        monkeypatch.setattr(mod.contas_provedor, "carregar_cloudflare", lambda: cf)
        monkeypatch.setattr(httpx, "get", self._get)
        for metodo in ("post", "put", "patch", "delete"):
            monkeypatch.setattr(httpx, metodo, self._proibido)

    def _proibido(self, *_a, **_k):
        raise AssertionError("o inventário só pode fazer GET")

    def _get(self, url, **kwargs):
        self.chamadas.append((url, kwargs.get("params")))
        if self.status != 200:
            return _Resposta(self.status, {"success": False, "errors": ["negado"]})
        if "/certificates/" in url:
            return _Resposta(200, {"success": True, "result": self.certificado})
        return _Resposta(200, {"success": True, "result": self.custom})


def _cert_api(host=_HOST, **extra):
    return {"id": _CERT_ID, "hostnames": [host], "certificate": _pem(host), "revoked_at": None, **extra}


def test_ida_e_volta_em_bytes_utf8_sem_cr(tmp_path):
    mod = _carregar()
    caminho = tmp_path / "inventario" / "certificados.json"
    dados = {"versao": 1, "origin_ca": [_entrada(mod, nome_instancia="clínica-qion")], "custom_hostnames": []}
    mod.gravar(caminho, dados)
    bruto = caminho.read_bytes()
    assert b"\r" not in bruto and bruto.endswith(b"}\n")
    assert "clínica-qion".encode() in bruto
    assert mod.carregar(caminho) == dados
    assert list(caminho.parent.iterdir()) == [caminho]


def test_gravar_ordena_listas_pela_chave(tmp_path):
    mod = _carregar()
    dados = {"versao": 1, "origin_ca": [], "custom_hostnames": []}
    for host in ("b.origins.qion.site", "a.origins.qion.site"):
        mod.registrar_origin_ca(dados, _entrada(mod, host=host))
    mod.registrar_custom_hostname(dados, "z.com", "id-z", "b.origins.qion.site")
    mod.registrar_custom_hostname(dados, "a.com", "id-a", "a.origins.qion.site")
    mod.gravar(tmp_path / "c.json", dados)
    lido = json.loads((tmp_path / "c.json").read_text(encoding="utf-8"))
    assert [e["hostname"] for e in lido["origin_ca"]] == ["a.origins.qion.site", "b.origins.qion.site"]
    assert [e["dominio"] for e in lido["custom_hostnames"]] == ["a.com", "z.com"]


def test_carregar_ausente_com_e_sem_permissao(tmp_path):
    mod = _carregar()
    caminho = tmp_path / "nao-existe.json"
    assert mod.carregar(caminho, permitir_ausente=True) == {"versao": 1, "origin_ca": [], "custom_hostnames": []}
    with pytest.raises(mod.InventarioError):
        mod.carregar(caminho)


@pytest.mark.parametrize(
    "conteudo",
    [
        "{nao e json",
        json.dumps({"versao": 2, "origin_ca": [], "custom_hostnames": []}),
        json.dumps({"versao": 1, "origin_ca": []}),
        json.dumps({"versao": 1, "origin_ca": [{"hostname": "x"}], "custom_hostnames": []}),
        json.dumps({"versao": 1, "origin_ca": [], "custom_hostnames": [{"dominio": "x"}]}),
    ],
)
def test_carregar_invalido_levanta_inventario_error(tmp_path, conteudo):
    mod = _carregar()
    caminho = tmp_path / "c.json"
    caminho.write_text(conteudo, encoding="utf-8")
    with pytest.raises(mod.InventarioError):
        mod.carregar(caminho)


def test_entrada_le_serial_e_vencimento_do_pem():
    mod = _carregar()
    from cryptography import x509

    pem = _pem()
    cert = x509.load_pem_x509_certificate(pem.encode())
    entrada = _entrada(mod, pem=pem)
    assert entrada["serial"] == format(cert.serial_number, "X")
    assert entrada["expira_em"] == cert.not_valid_after_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert entrada["cert_id"] == _CERT_ID


def test_entrada_com_pem_invalido_levanta_inventario_error():
    mod = _carregar()
    pem_invalido = "-----BEGIN CERTIFICATE-----\nXX\n-----END CERTIFICATE-----\n"
    with pytest.raises(mod.InventarioError):
        mod.entrada_origin_ca(_HOST, _CERT_ID, pem_invalido, "vultr", "c", "i", "n")


def test_registrar_substitui_por_hostname_e_dominio():
    mod = _carregar()
    dados = {"versao": 1, "origin_ca": [], "custom_hostnames": []}
    mod.registrar_origin_ca(dados, _entrada(mod, cert_id="velho"))
    mod.registrar_origin_ca(dados, _entrada(mod, cert_id="novo"))
    mod.registrar_custom_hostname(dados, _DOMINIO, "id-1", _HOST)
    mod.registrar_custom_hostname(dados, _DOMINIO, "id-2", _HOST)
    assert [e["cert_id"] for e in dados["origin_ca"]] == ["novo"]
    assert [e["id"] for e in dados["custom_hostnames"]] == ["id-2"]


def test_atualizar_certificado_mantem_provedor_conta_e_instancia():
    mod = _carregar()
    dados = {"versao": 1, "origin_ca": [_entrada(mod, cert_id="velho")], "custom_hostnames": []}
    pem = _pem()
    assert mod.atualizar_certificado(dados, _HOST, "novo", pem) is True
    entrada = dados["origin_ca"][0]
    assert entrada["cert_id"] == "novo"
    assert entrada["serial"] == _entrada(mod, pem=pem)["serial"]
    assert (entrada["provedor"], entrada["conta"], entrada["instancia"]) == ("vultr", "exemplo", "inst-1")
    assert mod.atualizar_certificado(dados, "outro.origins.qion.site", "x", pem) is False


def test_remover_leva_junto_o_custom_hostname_da_mesma_origem():
    mod = _carregar()
    dados = {"versao": 1, "origin_ca": [_entrada(mod)], "custom_hostnames": []}
    mod.registrar_custom_hostname(dados, _DOMINIO, "id-1", _HOST)
    mod.registrar_custom_hostname(dados, "outro.com", "id-2", "outro.origins.qion.site")
    assert mod.remover(dados, _HOST) is True
    assert dados["origin_ca"] == []
    assert [e["dominio"] for e in dados["custom_hostnames"]] == ["outro.com"]
    assert mod.remover(dados, _HOST) is False


def test_registrar_provisionamento_cria_arquivo_no_diretorio_padrao(monkeypatch, tmp_path):
    mod = _carregar()
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path))
    caminho = mod.registrar_provisionamento(
        _HOST, _CERT_ID, _pem(), "vultr", "exemplo", "inst-1", "cs-qion", _DOMINIO, "id-ch"
    )
    assert caminho == tmp_path / "inventario" / "certificados.json"
    lido = mod.carregar(caminho)
    assert lido["origin_ca"][0]["hostname"] == _HOST
    assert lido["custom_hostnames"] == [{"dominio": _DOMINIO, "id": "id-ch", "origem": _HOST}]


def _argv_origin(caminho, cert_id=_CERT_ID):
    return [
        "--inventario", str(caminho), "registrar-origin-ca", "--cert-id", cert_id, "--provedor", "vultr",
        "--conta", "exemplo", "--instancia", "inst-1", "--nome-instancia", "cs-qion",
    ]  # fmt: skip


def test_cli_registrar_origin_ca_grava_com_so_get(monkeypatch, tmp_path):
    mod = _carregar()
    api = _Api(monkeypatch, mod, certificado=_cert_api())
    caminho = tmp_path / "c.json"
    assert mod.main(_argv_origin(caminho)) == 0
    assert mod.carregar(caminho)["origin_ca"][0]["cert_id"] == _CERT_ID
    assert [u.rsplit("/", 1)[1] for u, _ in api.chamadas] == [_CERT_ID]


@pytest.mark.parametrize(
    "extra",
    [{"revoked_at": "2026-01-01T00:00:00Z"}, {"hostnames": []}, {"hostnames": ["a.qion.site", "b.qion.site"]}],
)
def test_cli_registrar_origin_ca_recusa_certificado_invalido(monkeypatch, tmp_path, extra):
    mod = _carregar()
    _Api(monkeypatch, mod, certificado={**_cert_api(), **extra})
    caminho = tmp_path / "c.json"
    assert mod.main(_argv_origin(caminho)) == 1
    assert not caminho.exists()


def test_cli_registrar_origin_ca_recusa_404_sem_vazar_token(monkeypatch, tmp_path, capsys):
    mod = _carregar()
    _Api(monkeypatch, mod, status=404)
    assert mod.main(_argv_origin(tmp_path / "c.json")) == 1
    saida = capsys.readouterr()
    assert "token-secreto-teste" not in saida.out + saida.err


def test_cli_registrar_custom_hostname_grava_origem(monkeypatch, tmp_path):
    mod = _carregar()
    item = {"id": "id-ch", "hostname": _DOMINIO, "custom_origin_server": _HOST}
    api = _Api(monkeypatch, mod, custom=[item])
    caminho = tmp_path / "c.json"
    assert mod.main(["--inventario", str(caminho), "registrar-custom-hostname", "--dominio", _DOMINIO]) == 0
    assert mod.carregar(caminho)["custom_hostnames"] == [{"dominio": _DOMINIO, "id": "id-ch", "origem": _HOST}]
    assert api.chamadas[0][1] == {"hostname": _DOMINIO}


def test_cli_registrar_custom_hostname_vazio_recusa(monkeypatch, tmp_path):
    mod = _carregar()
    _Api(monkeypatch, mod, custom=[])
    caminho = tmp_path / "c.json"
    assert mod.main(["--inventario", str(caminho), "registrar-custom-hostname", "--dominio", _DOMINIO]) == 1
    assert not caminho.exists()


def test_cli_remover_inexistente_devolve_1(tmp_path):
    mod = _carregar()
    caminho = tmp_path / "c.json"
    mod.gravar(caminho, {"versao": 1, "origin_ca": [], "custom_hostnames": []})
    assert mod.main(["--inventario", str(caminho), "remover", "--hostname", _HOST]) == 1


def test_cli_remover_existente_e_listar(tmp_path, capsys):
    mod = _carregar()
    caminho = tmp_path / "c.json"
    mod.gravar(caminho, {"versao": 1, "origin_ca": [_entrada(mod)], "custom_hostnames": []})
    assert mod.main(["--inventario", str(caminho), "listar"]) == 0
    assert _HOST in capsys.readouterr().out
    assert mod.main(["--inventario", str(caminho), "remover", "--hostname", _HOST]) == 0
    assert mod.carregar(caminho)["origin_ca"] == []


def test_cli_sem_cofre_devolve_1_sem_traceback(monkeypatch, tmp_path, capsys):
    mod = _carregar()
    monkeypatch.setenv("QION_OPERACAO_DIR", str(tmp_path / "nao-existe"))
    assert mod.main(["listar"]) == 1
    assert "Traceback" not in capsys.readouterr().err
