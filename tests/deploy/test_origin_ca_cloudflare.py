import datetime
import importlib.util
import sys
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec

_MODULO_PATH = Path(__file__).parent.parent.parent / "deploy" / "origin_ca_cloudflare.py"
_spec = importlib.util.spec_from_file_location("origin_ca_cloudflare", _MODULO_PATH)
origin_ca_cloudflare = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(origin_ca_cloudflare)

_TOKEN_TESTE = "cf-token-secreto-de-teste"


def test_hostname_interno():
    assert origin_ca_cloudflare.hostname_interno("exemplo") == "exemplo.origins.qion.site"


def test_gerar_chave_e_csr_chave_ecdsa_p256_e_csr_com_hostname_no_san():
    hostname = "clienteteste.origins.qion.site"
    chave_pem, csr_pem = origin_ca_cloudflare.gerar_chave_e_csr(hostname)

    from cryptography.hazmat.primitives import serialization

    chave = serialization.load_pem_private_key(chave_pem.encode(), password=None)
    assert isinstance(chave.curve, ec.SECP256R1)

    csr = x509.load_pem_x509_csr(csr_pem.encode())
    san = csr.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert hostname in san.get_values_for_type(x509.DNSName)
    cn = csr.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)[0].value
    assert cn == hostname


class _RespostaFalsa:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def test_emitir_certificado_monta_corpo_esperado_e_devolve_id_e_pem(monkeypatch):
    capturado = {}

    def _post(url, headers=None, json=None, **kwargs):
        capturado["url"] = url
        capturado["headers"] = headers
        capturado["json"] = json
        return _RespostaFalsa(
            201,
            {
                "success": True,
                "result": {
                    "id": "cert-id-123",
                    "certificate": "-----BEGIN CERTIFICATE-----\nfake\n-----END CERTIFICATE-----\n",
                },
            },
        )

    monkeypatch.setattr(origin_ca_cloudflare.httpx, "post", _post)

    cert_id, cert_pem = origin_ca_cloudflare.emitir_certificado(
        _TOKEN_TESTE,
        "clienteteste.origins.qion.site",
        "-----BEGIN CERTIFICATE REQUEST-----\nfake\n-----END CERTIFICATE REQUEST-----\n",
    )

    assert cert_id == "cert-id-123"
    assert "BEGIN CERTIFICATE" in cert_pem
    assert capturado["url"] == "https://api.cloudflare.com/client/v4/certificates"
    assert capturado["headers"]["Authorization"] == f"Bearer {_TOKEN_TESTE}"
    assert capturado["json"]["hostnames"] == ["clienteteste.origins.qion.site"]
    assert capturado["json"]["request_type"] == "origin-ecc"
    assert capturado["json"]["requested_validity"] == 5475


def test_emitir_certificado_erro_da_api_vira_origin_ca_error_sem_token(monkeypatch):
    monkeypatch.setattr(
        origin_ca_cloudflare.httpx,
        "post",
        lambda *a, **k: _RespostaFalsa(400, {"success": False, "errors": [{"message": "invalid csr"}]}),
    )

    with pytest.raises(origin_ca_cloudflare.OriginCaError) as exc:
        origin_ca_cloudflare.emitir_certificado(_TOKEN_TESTE, "clienteteste.origins.qion.site", "csr-fake")

    assert _TOKEN_TESTE not in str(exc.value)
    assert "invalid csr" in str(exc.value)


def test_revogar_certificado_sucesso(monkeypatch):
    monkeypatch.setattr(
        origin_ca_cloudflare.httpx,
        "delete",
        lambda *a, **k: _RespostaFalsa(200, {"success": True, "result": {"id": "cert-id-123"}}),
    )
    assert origin_ca_cloudflare.revogar_certificado(_TOKEN_TESTE, "cert-id-123") is True


def test_revogar_certificado_devolve_false_em_erro(monkeypatch):
    monkeypatch.setattr(
        origin_ca_cloudflare.httpx,
        "delete",
        lambda *a, **k: _RespostaFalsa(404, {"success": False, "errors": [{"message": "not found"}]}),
    )
    assert origin_ca_cloudflare.revogar_certificado(_TOKEN_TESTE, "cert-id-inexistente") is False


@pytest.mark.parametrize(
    "excecao",
    [
        origin_ca_cloudflare.httpx.ConnectError("caiu"),
        origin_ca_cloudflare.httpx.ConnectTimeout("lento"),
        origin_ca_cloudflare.httpx.ReadTimeout("lento"),
    ],
    ids=lambda e: type(e).__name__,
)
def test_revogar_certificado_devolve_false_em_erro_de_rede(monkeypatch, caplog, excecao):
    def _delete(*_a, **_k):
        raise excecao

    monkeypatch.setattr(origin_ca_cloudflare.httpx, "delete", _delete)

    assert origin_ca_cloudflare.revogar_certificado(_TOKEN_TESTE, "cert-id-123") is False
    assert "cert-id-123" in caplog.text
    assert _TOKEN_TESTE not in caplog.text


def test_consultar_e_descrever_falha_publicos_sem_token(monkeypatch):
    def _get(*_a, **_k):
        raise origin_ca_cloudflare.httpx.ConnectError("caiu")

    monkeypatch.setattr(origin_ca_cloudflare.httpx, "get", _get)

    assert origin_ca_cloudflare.consultar(_TOKEN_TESTE, "/x") == (0, {"errors": ["ConnectError"]})
    assert origin_ca_cloudflare.descrever_falha(0, {"errors": ["ConnectError"]}) == "HTTP 0: ConnectError"


def test_listar_paginado_junta_paginas_e_para_na_falha(monkeypatch):
    paginas = {
        1: _RespostaFalsa(200, {"success": True, "result": [{"id": "a"}], "result_info": {"total_pages": 3}}),
        2: _RespostaFalsa(200, {"success": True, "result": [{"id": "b"}], "result_info": {"total_pages": 3}}),
        3: _RespostaFalsa(403, {"success": False, "errors": ["negado"]}),
    }
    pedidos = []

    def _get(url, params=None, **_kwargs):
        pedidos.append(params)
        return paginas[params["page"]]

    monkeypatch.setattr(origin_ca_cloudflare.httpx, "get", _get)

    itens, falha = origin_ca_cloudflare.listar_paginado(_TOKEN_TESTE, "/certificates", {"zone_id": "z"})

    assert [item["id"] for item in itens] == ["a", "b"]
    assert falha == "HTTP 403: negado"
    assert [p["page"] for p in pedidos] == [1, 2, 3]
    assert all(p["zone_id"] == "z" and p["per_page"] == 50 for p in pedidos)


def test_gerar_autoassinado_tem_hostname_e_validade_de_um_dia():
    hostname = "prova202609281200.origins.qion.site"
    cert_pem, chave_pem = origin_ca_cloudflare.gerar_autoassinado(hostname, validade_dias=1)

    from cryptography.hazmat.primitives import serialization

    serialization.load_pem_private_key(chave_pem.encode(), password=None)
    cert = x509.load_pem_x509_certificate(cert_pem.encode())
    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert hostname in san.get_values_for_type(x509.DNSName)

    validade = cert.not_valid_after_utc - cert.not_valid_before_utc
    assert datetime.timedelta(hours=23) < validade <= datetime.timedelta(days=1, minutes=5)


def test_cli_revogar_sem_cofre_sai_1(monkeypatch):
    def _carregar_cloudflare():
        raise origin_ca_cloudflare.contas_provedor.ContaError("cofre ausente (simulado)")

    monkeypatch.setattr(origin_ca_cloudflare.contas_provedor, "carregar_cloudflare", _carregar_cloudflare)
    monkeypatch.setattr(sys, "argv", ["origin_ca_cloudflare.py", "revogar", "--cert-id", "cert-id-123"])

    assert origin_ca_cloudflare.main() == 1


_CF_OK = {
    "/user/tokens/verify": _RespostaFalsa(200, {"success": True, "result": {"status": "active"}}),
    "/zones/zona-teste/custom_hostnames/fallback_origin": _RespostaFalsa(
        200, {"success": True, "result": {"origin": "gateway.qion.site", "status": "active"}}
    ),
    "/zones/zona-teste/dns_records": _RespostaFalsa(200, {"success": True, "result": []}),
    "/certificates": _RespostaFalsa(
        200,
        {
            "success": True,
            "result": [
                {"id": "c1", "hostnames": ["exemplo.origins.qion.site"]},
                {"id": "c0", "hostnames": ["*.origins.qion.site", "origins.qion.site"], "revoked_at": "2026-09-29"},
            ],
        },
    ),
}


def _cf_get(respostas, chamadas):
    def _get(url, headers=None, params=None, **_kwargs):
        caminho = url.removeprefix("https://api.cloudflare.com/client/v4")
        chamadas.append((caminho, params, headers))
        return respostas[caminho]

    return _get


def test_verificar_configuracao_tudo_ok_so_com_get(monkeypatch):
    chamadas = []
    monkeypatch.setattr(origin_ca_cloudflare.httpx, "get", _cf_get(_CF_OK, chamadas))
    monkeypatch.setattr(origin_ca_cloudflare.httpx, "post", None)
    monkeypatch.setattr(origin_ca_cloudflare.httpx, "delete", None)

    resultados = origin_ca_cloudflare.verificar_configuracao(_TOKEN_TESTE, "zona-teste")

    assert {nome: item["ok"] for nome, item in resultados.items()} == {
        "token_ativo": True,
        "fallback_origin": True,
        "permissao_dns": True,
        "sem_wildcard_origem": True,
    }
    assert ("/zones/zona-teste/dns_records", {"per_page": 1}) in [(c, p) for c, p, _h in chamadas]
    assert resultados["sem_wildcard_origem"]["obtido"] == "1 ativo(s), 0 wildcard"
    assert ("/certificates", {"zone_id": "zona-teste", "page": 1, "per_page": 50}) in [(c, p) for c, p, _h in chamadas]
    assert all(h == {"Authorization": f"Bearer {_TOKEN_TESTE}"} for _c, _p, h in chamadas)


def test_verificar_configuracao_aponta_wildcard_ativo_e_fallback_pendente(monkeypatch):
    respostas = {
        **_CF_OK,
        "/zones/zona-teste/custom_hostnames/fallback_origin": _RespostaFalsa(
            200, {"success": True, "result": {"origin": "gateway.qion.site", "status": "pending_deployment"}}
        ),
        "/certificates": _RespostaFalsa(200, {"success": True, "result": [{"id": "c0", "hostnames": ["*.qion.site"]}]}),
    }
    monkeypatch.setattr(origin_ca_cloudflare.httpx, "get", _cf_get(respostas, []))

    resultados = origin_ca_cloudflare.verificar_configuracao(_TOKEN_TESTE, "zona-teste")

    assert resultados["token_ativo"]["ok"] is True
    assert resultados["fallback_origin"] == {"ok": False, "obtido": "gateway.qion.site (pending_deployment)"}
    assert resultados["sem_wildcard_origem"] == {"ok": False, "obtido": "1 ativo(s), 1 wildcard"}


def test_verificar_configuracao_conta_wildcard_da_segunda_pagina(monkeypatch):
    paginas = {
        1: _RespostaFalsa(
            200,
            {
                "success": True,
                "result": [{"id": "c1", "hostnames": ["a.origins.qion.site"]}],
                "result_info": {"total_pages": 2},
            },
        ),
        2: _RespostaFalsa(
            200,
            {
                "success": True,
                "result": [{"id": "c2", "hostnames": ["*.qion.site"]}],
                "result_info": {"total_pages": 2},
            },
        ),
    }

    def _get(url, params=None, **_kwargs):
        caminho = url.removeprefix("https://api.cloudflare.com/client/v4")
        if caminho == "/certificates":
            return paginas[params["page"]]
        return _CF_OK[caminho]

    monkeypatch.setattr(origin_ca_cloudflare.httpx, "get", _get)

    resultados = origin_ca_cloudflare.verificar_configuracao(_TOKEN_TESTE, "zona-teste")

    assert resultados["sem_wildcard_origem"] == {"ok": False, "obtido": "2 ativo(s), 1 wildcard"}


def test_verificar_configuracao_erro_http_e_de_rede_sem_token(monkeypatch):
    def _get(url, **_kwargs):
        if url.endswith("/user/tokens/verify"):
            return _RespostaFalsa(401, {"success": False, "errors": [{"code": 1000, "message": "Invalid API Token"}]})
        raise origin_ca_cloudflare.httpx.ConnectError("caiu")

    monkeypatch.setattr(origin_ca_cloudflare.httpx, "get", _get)

    resultados = origin_ca_cloudflare.verificar_configuracao(_TOKEN_TESTE, "zona-teste")

    assert all(item["ok"] is False for item in resultados.values())
    assert resultados["token_ativo"]["obtido"].startswith("HTTP 401")
    assert resultados["fallback_origin"]["obtido"] == "HTTP 0: ConnectError"
    assert all(_TOKEN_TESTE not in item["obtido"] for item in resultados.values())


def test_cli_verificar_imprime_resultado_sem_token_e_sai_0(monkeypatch, capsys):
    monkeypatch.setattr(
        origin_ca_cloudflare.contas_provedor,
        "carregar_cloudflare",
        lambda: {"CF_API_TOKEN": _TOKEN_TESTE, "CF_ZONE_ID": "zona-teste"},
    )
    monkeypatch.setattr(origin_ca_cloudflare.httpx, "get", _cf_get(_CF_OK, []))
    monkeypatch.setattr(sys, "argv", ["origin_ca_cloudflare.py", "verificar"])

    assert origin_ca_cloudflare.main() == 0

    saida = capsys.readouterr()
    assert "OK  token_ativo: active" in saida.out
    assert "OK  fallback_origin: gateway.qion.site (active)" in saida.out
    assert _TOKEN_TESTE not in saida.out + saida.err


def test_cli_verificar_sai_1_quando_alguma_verificacao_falha(monkeypatch, capsys):
    respostas = {**_CF_OK, "/user/tokens/verify": _RespostaFalsa(200, {"result": {"status": "disabled"}})}
    monkeypatch.setattr(
        origin_ca_cloudflare.contas_provedor,
        "carregar_cloudflare",
        lambda: {"CF_API_TOKEN": _TOKEN_TESTE, "CF_ZONE_ID": "zona-teste"},
    )
    monkeypatch.setattr(origin_ca_cloudflare.httpx, "get", _cf_get(respostas, []))
    monkeypatch.setattr(sys, "argv", ["origin_ca_cloudflare.py", "verificar"])

    assert origin_ca_cloudflare.main() == 1
    assert "FALHA  token_ativo: disabled" in capsys.readouterr().out


def test_verificar_configuracao_sem_permissao_de_dns(monkeypatch):
    respostas = {
        **_CF_OK,
        "/zones/zona-teste/dns_records": _RespostaFalsa(
            403, {"success": False, "errors": [{"code": 10000, "message": "Authentication error"}]}
        ),
    }
    monkeypatch.setattr(origin_ca_cloudflare.httpx, "get", _cf_get(respostas, []))

    resultados = origin_ca_cloudflare.verificar_configuracao(_TOKEN_TESTE, "zona-teste")

    assert resultados["permissao_dns"]["ok"] is False
    assert resultados["permissao_dns"]["obtido"].startswith("HTTP 403")
    assert resultados["token_ativo"]["ok"] is True
