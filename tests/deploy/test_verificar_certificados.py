import datetime
import importlib.util
import ssl
from pathlib import Path

import httpx
import pytest
from cryptography import x509

_RAIZ = Path(__file__).parent.parent.parent
_MODULO_PATH = _RAIZ / "deploy" / "verificar_certificados.py"
_ORIGIN_CA_PATH = _RAIZ / "deploy" / "origin_ca_cloudflare.py"
_TOKEN = "token-fictício-sem-valor-9f3a"
_ZONA = "zona-fictícia"
_HOST = "app.qion.site"
_CUSTOM = "app.cliente.example"


def _carregar():
    spec = importlib.util.spec_from_file_location("verificar_certificados", _MODULO_PATH)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _pem(host, validade_dias):
    spec = importlib.util.spec_from_file_location("origin_ca_cloudflare", _ORIGIN_CA_PATH)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo.gerar_autoassinado(host, validade_dias=validade_dias)[0]


def _agora():
    return datetime.datetime.now(datetime.UTC)


class _Resposta:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class _Api:
    def __init__(
        self, monkeypatch, origin=None, custom=None, status_origin=200, status_custom=200, dns=None, status_dns=200
    ):
        self.origin = origin if origin is not None else []
        self.custom = custom if custom is not None else []
        self.dns = dns
        self.status = {"/certificates": status_origin, "/custom_hostnames": status_custom, "/dns_records": status_dns}
        self.chamadas = []
        monkeypatch.setattr(httpx, "get", self._get)

    def _get(self, url, **kwargs):
        if url.endswith("/certificates"):
            chave = "/certificates"
        elif url.endswith("/dns_records"):
            chave = "/dns_records"
        else:
            chave = "/custom_hostnames"
        params = kwargs.get("params") or {}
        self.chamadas.append((chave, params))
        status = self.status[chave]
        if status != 200:
            return _Resposta(status, {"success": False, "errors": ["negado"]})
        if chave == "/dns_records":
            if self.dns is None:
                registro = {"type": "A", "name": params["name"], "proxied": True, "content": "192.0.2.10"}
                return _Resposta(200, {"success": True, "result": [registro], "result_info": {"total_pages": 1}})
            return _Resposta(200, {"success": True, "result": self.dns, "result_info": {"total_pages": 1}})
        paginas = self.origin if chave == "/certificates" else self.custom
        pagina = params.get("page", 1)
        itens = paginas[pagina - 1] if paginas else []
        return _Resposta(200, {"success": True, "result": itens, "result_info": {"total_pages": max(len(paginas), 1)}})


def _item(cert_id, host, validade_dias, **extra):
    return {"id": cert_id, "certificate": _pem(host, validade_dias), "revoked_at": None, **extra}


@pytest.mark.parametrize(
    "dias,esperado",
    [
        (31, "OK"),
        (30, "AVISO"),
        (15, "AVISO"),
        (14, "ALERTA"),
        (8, "ALERTA"),
        (7, "CRITICO"),
        (0, "CRITICO"),
        (-1, "CRITICO"),
    ],
)
def test_classificar_devolve_nivel_da_origem_quando_dias_informados(dias, esperado):
    mod = _carregar()

    assert mod.classificar(dias, "origem") == esperado


@pytest.mark.parametrize(
    "dias,esperado",
    [(31, "OK"), (20, "OK"), (15, "OK"), (14, "ALERTA"), (8, "ALERTA"), (7, "CRITICO"), (-1, "CRITICO")],
)
def test_classificar_devolve_nivel_da_borda_quando_dias_informados(dias, esperado):
    mod = _carregar()

    assert mod.classificar(dias, "borda") == esperado


def _res(mod, nivel):
    return mod.Resultado(nivel, "borda", _HOST, "x")


@pytest.mark.parametrize(
    "niveis,esperado",
    [(["OK", "OK"], 0), (["OK", "AVISO"], 1), (["ALERTA", "OK"], 1), (["AVISO", "CRITICO", "OK"], 2), ([], 2)],
)
def test_codigo_saida_resume_niveis_quando_resultados_informados(niveis, esperado):
    mod = _carregar()

    assert mod.codigo_saida([_res(mod, n) for n in niveis]) == esperado


def test_verificar_origin_ca_pagina_e_ignora_revogados_quando_ha_duas_paginas(monkeypatch):
    mod = _carregar()
    revogado = _item("revogado", "x.qion.site", 400, revoked_at="2026-01-01T00:00:00Z")
    api = _Api(monkeypatch, origin=[[_item("c1", _HOST, 400), revogado], [_item("c2", "b.qion.site", 400)]])

    resultados = mod.verificar_origin_ca(_TOKEN, _ZONA, _agora())

    assert [r.nivel for r in resultados] == ["OK", "OK"]
    assert all("revogado" not in r.detalhe for r in resultados)
    assert [c[1]["page"] for c in api.chamadas] == [1, 2]
    assert all(c[1]["zone_id"] == _ZONA and c[1]["per_page"] == 50 for c in api.chamadas)


def test_verificar_origin_ca_alerta_com_id_e_serial_quando_vence_em_10_dias(monkeypatch):
    mod = _carregar()
    item = _item("cert-10", _HOST, 11)
    _Api(monkeypatch, origin=[[item]])
    serial = format(x509.load_pem_x509_certificate(item["certificate"].encode()).serial_number, "X")

    resultados = mod.verificar_origin_ca(_TOKEN, _ZONA, _agora())

    assert len(resultados) == 1
    assert resultados[0].nivel == "ALERTA"
    assert "cert-10" in resultados[0].detalhe
    assert serial in resultados[0].detalhe


def test_verificar_origin_ca_critico_com_status_quando_api_responde_403(monkeypatch):
    mod = _carregar()
    _Api(monkeypatch, status_origin=403)

    resultados = mod.verificar_origin_ca(_TOKEN, _ZONA, _agora())

    assert len(resultados) == 1
    assert resultados[0].nivel == "CRITICO"
    assert "HTTP 403" in resultados[0].detalhe


def test_verificar_origin_ca_critico_quando_nao_ha_certificados_ativos(monkeypatch):
    mod = _carregar()
    _Api(monkeypatch, origin=[[]])

    resultados = mod.verificar_origin_ca(_TOKEN, _ZONA, _agora())

    assert [r.nivel for r in resultados] == ["CRITICO"]


@pytest.mark.parametrize("certificado", [None, "isto não é um PEM"])
def test_verificar_origin_ca_critico_no_item_quando_pem_ausente_ou_invalido(monkeypatch, certificado):
    mod = _carregar()
    ruim = {"id": "ruim", "certificate": certificado, "revoked_at": None}
    _Api(monkeypatch, origin=[[ruim, _item("bom", _HOST, 400)]])

    resultados = mod.verificar_origin_ca(_TOKEN, _ZONA, _agora())

    assert sorted(r.nivel for r in resultados) == ["CRITICO", "OK"]
    assert any("ruim" in r.detalhe for r in resultados if r.nivel == "CRITICO")


def test_verificar_custom_hostnames_ok_quando_status_e_ssl_ativos(monkeypatch):
    mod = _carregar()
    _Api(monkeypatch, custom=[[{"hostname": _CUSTOM, "status": "active", "ssl": {"status": "active"}}]])

    resultados, hostnames = mod.verificar_custom_hostnames(_TOKEN, _ZONA)

    assert [r.nivel for r in resultados] == ["OK"]
    assert hostnames == [_CUSTOM]


def test_verificar_custom_hostnames_critico_com_status_quando_ssl_pendente(monkeypatch):
    mod = _carregar()
    item = {"hostname": _CUSTOM, "status": "active", "ssl": {"status": "pending_validation"}}
    _Api(monkeypatch, custom=[[item]])

    resultados, hostnames = mod.verificar_custom_hostnames(_TOKEN, _ZONA)

    assert resultados[0].nivel == "CRITICO"
    assert "active" in resultados[0].detalhe and "pending_validation" in resultados[0].detalhe
    assert hostnames == [_CUSTOM]


def test_verificar_custom_hostnames_critico_quando_api_responde_403(monkeypatch):
    mod = _carregar()
    _Api(monkeypatch, status_custom=403)

    resultados, hostnames = mod.verificar_custom_hostnames(_TOKEN, _ZONA)

    assert [r.nivel for r in resultados] == ["CRITICO"]
    assert "HTTP 403" in resultados[0].detalhe
    assert hostnames == []


@pytest.mark.parametrize(
    "dias,erro,nivel",
    [
        (60, None, "OK"),
        (10, None, "ALERTA"),
        (0, ssl.SSLCertVerificationError("vencido"), "CRITICO"),
        (0, TimeoutError(), "CRITICO"),
    ],
)
def test_verificar_borda_classifica_quando_leitura_injetada(dias, erro, nivel):
    mod = _carregar()
    agora = _agora()

    def ler(host):
        if erro:
            raise erro
        return agora + datetime.timedelta(days=dias, hours=1)

    resultados = mod.verificar_borda([_HOST], agora, ler)

    assert [r.nivel for r in resultados] == [nivel]
    if erro:
        assert type(erro).__name__ in resultados[0].detalhe


def test_hosts_borda_une_sem_repetir_e_ordena_quando_ha_extras():
    mod = _carregar()

    hosts = mod.hosts_borda([_CUSTOM, "qion.site"], ["a.example", _CUSTOM])

    assert hosts == sorted({_CUSTOM, "qion.site", "a.example"})


def test_ler_hosts_arquivo_ignora_vazias_e_comentarios_quando_arquivo_lido(tmp_path):
    mod = _carregar()
    arquivo = tmp_path / "hosts.txt"
    arquivo.write_bytes("# domínios públicos\n  b.example  \n\n#a.example\nc.example\n".encode())

    assert mod.ler_hosts_arquivo(arquivo) == ["b.example", "c.example"]


def _preparar_main(monkeypatch, validades):
    mod = _carregar()
    monkeypatch.setenv("CF_API_TOKEN", _TOKEN)
    monkeypatch.setenv("CF_ZONE_ID", _ZONA)
    custom = {"hostname": _CUSTOM, "status": "active", "ssl": {"status": "active"}}
    _Api(monkeypatch, origin=[[_item("c1", _HOST, 400)]], custom=[[custom]])

    def ler(host):
        validades.append(host)
        return _agora() + datetime.timedelta(days=60)

    monkeypatch.setattr(mod, "ler_validade_tls", ler)
    return mod


def test_main_borda_inclui_hosts_do_arquivo_e_custom_hostnames_quando_hosts_arquivo(monkeypatch, tmp_path):
    validades = []
    mod = _preparar_main(monkeypatch, validades)
    arquivo = tmp_path / "hosts.txt"
    arquivo.write_bytes(b"qion.site\nwww.qion.site\n")

    codigo = mod.main(["--hosts-arquivo", str(arquivo)])

    assert codigo == 0
    assert sorted(validades) == sorted([_CUSTOM, "qion.site", "www.qion.site"])


def test_main_critico_de_configuracao_e_segue_checagens_quando_hosts_arquivo_inexistente(monkeypatch, tmp_path, capsys):
    validades = []
    mod = _preparar_main(monkeypatch, validades)

    codigo = mod.main(["--hosts-arquivo", str(tmp_path / "nao-existe.txt")])

    saida = capsys.readouterr().out
    assert codigo == 2
    linhas = [linha for linha in saida.splitlines() if linha.startswith("CRITICO") and "configuracao" in linha]
    assert len(linhas) == 1 and "lista de hosts ilegível: FileNotFoundError" in linhas[0]
    assert "origin-ca" in saida and validades == [_CUSTOM]


def test_main_borda_so_dos_custom_hostnames_quando_sem_hosts(monkeypatch):
    validades = []
    mod = _preparar_main(monkeypatch, validades)

    assert mod.main([]) == 0
    assert validades == [_CUSTOM]


def test_main_simulacao_critica_quando_dias_simulados_vencem_tudo(monkeypatch, capsys):
    mod = _carregar()
    monkeypatch.setenv("CF_API_TOKEN", _TOKEN)
    monkeypatch.setenv("CF_ZONE_ID", _ZONA)
    custom = {"hostname": _CUSTOM, "status": "active", "ssl": {"status": "active"}}
    _Api(monkeypatch, origin=[[_item("c1", _HOST, 41)]], custom=[[custom]])
    monkeypatch.setattr(mod, "ler_validade_tls", lambda host: _agora() + datetime.timedelta(days=60))

    codigo = mod.main(["--simular-dias", "20000"])

    assert codigo == 2
    assert "simula" in capsys.readouterr().out.lower()


def test_main_usa_ambiente_e_nao_vaza_token_quando_variaveis_definidas(monkeypatch, capsys):
    mod = _carregar()
    monkeypatch.setenv("CF_API_TOKEN", _TOKEN)
    monkeypatch.setenv("CF_ZONE_ID", _ZONA)

    def cofre():
        pytest.fail("não deve consultar o cofre quando o ambiente tem as credenciais")

    monkeypatch.setattr(mod.contas_provedor, "carregar_cloudflare", cofre)
    custom = {"hostname": _CUSTOM, "status": "active", "ssl": {"status": "active"}}
    _Api(monkeypatch, origin=[[_item("c1", _HOST, 400)]], custom=[[custom]])
    monkeypatch.setattr(mod, "ler_validade_tls", lambda host: _agora() + datetime.timedelta(days=60))

    codigo = mod.main([])

    saida = capsys.readouterr()
    assert codigo == 0
    assert _TOKEN not in saida.out and _TOKEN not in saida.err


def test_main_critico_de_credencial_quando_cofre_falha(monkeypatch, capsys):
    mod = _carregar()
    monkeypatch.delenv("CF_API_TOKEN", raising=False)
    monkeypatch.delenv("CF_ZONE_ID", raising=False)

    def cofre():
        raise mod.contas_provedor.ContaError("cofre indisponível")

    monkeypatch.setattr(mod.contas_provedor, "carregar_cloudflare", cofre)

    codigo = mod.main([])

    saida = capsys.readouterr()
    assert codigo == 2
    assert "CRITICO" in saida.out and "credencial" in saida.out
    assert "Traceback" not in saida.err


def test_main_critico_com_traceback_sem_token_quando_erro_inesperado(monkeypatch, capsys):
    mod = _carregar()
    monkeypatch.setenv("CF_API_TOKEN", _TOKEN)
    monkeypatch.setenv("CF_ZONE_ID", _ZONA)

    def falha(*_args, **_kwargs):
        raise RuntimeError(f"falha com {_TOKEN}")

    monkeypatch.setattr(mod, "verificar_origin_ca", falha)

    codigo = mod.main([])

    saida = capsys.readouterr()
    assert codigo == 2
    assert "Traceback" in saida.out and "RuntimeError" in saida.out
    assert any(linha.startswith("CRITICO") and "erro inesperado" in linha for linha in saida.out.splitlines())
    assert "Resumo: 0 OK, 0 AVISO, 0 ALERTA, 1 CRITICO" in saida.out
    assert _TOKEN not in saida.out and _TOKEN not in saida.err


_ORIGEM = "cliente.origins.qion.site"
_INVENTARIO_PATH = _RAIZ / "deploy" / "inventario_certificados.py"


def _inventario(tmp_path, origin=(("cert-1", _ORIGEM),), custom=((_CUSTOM, "ch-1", _ORIGEM),)):
    spec = importlib.util.spec_from_file_location("inventario_certificados", _INVENTARIO_PATH)
    inv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(inv)
    dados = {"versao": 1, "origin_ca": [], "custom_hostnames": []}
    for cert_id, host in origin:
        entrada = inv.entrada_origin_ca(host, cert_id, _pem(host, 400), "vultr", "conta", "inst", "nome")
        inv.registrar_origin_ca(dados, entrada)
    for dominio, hostname_id, origem in custom:
        inv.registrar_custom_hostname(dados, dominio, hostname_id, origem)
    caminho = tmp_path / "certificados.json"
    inv.gravar(caminho, dados)
    return caminho


def _item_h(cert_id, host, validade_dias, **extra):
    return _item(cert_id, host, validade_dias, hostnames=[host], **extra)


def _custom_api(dominio=_CUSTOM, hostname_id="ch-1", origem=_ORIGEM):
    return {"id": hostname_id, "hostname": dominio, "custom_origin_server": origem}


def _conferir(mod, caminho):
    return mod.conferir_inventario(_TOKEN, _ZONA, caminho)


def _niveis(resultados):
    return sorted((r.nivel, r.host) for r in resultados)


def test_inventario_em_dia_com_a_api_e_ok(monkeypatch, tmp_path):
    mod = _carregar()
    _Api(monkeypatch, origin=[[_item_h("cert-1", _ORIGEM, 400)]], custom=[[_custom_api()]])
    resultados = _conferir(mod, _inventario(tmp_path))
    assert {r.tipo for r in resultados} == {"inventario"}
    assert {r.nivel for r in resultados} == {"OK"}
    assert len(resultados) == 2


def test_origin_ca_do_inventario_ausente_na_api_e_critico(monkeypatch, tmp_path):
    mod = _carregar()
    _Api(monkeypatch, origin=[[_item_h("outro", "outro.origins.qion.site", 400)]], custom=[[_custom_api()]])
    resultados = _conferir(mod, _inventario(tmp_path))
    assert ("CRITICO", _ORIGEM) in _niveis(resultados)
    assert ("ALERTA", "outro.origins.qion.site") in _niveis(resultados)


def test_origin_ca_do_inventario_revogado_na_api_e_critico(monkeypatch, tmp_path):
    mod = _carregar()
    revogado = _item("cert-1", _ORIGEM, 400, revoked_at="2026-10-01T00:00:00Z")
    _Api(monkeypatch, origin=[[revogado]], custom=[[_custom_api()]])
    resultados = _conferir(mod, _inventario(tmp_path))
    assert ("CRITICO", _ORIGEM) in _niveis(resultados)


def test_origin_ca_ativo_na_api_e_fora_do_inventario_e_alerta(monkeypatch, tmp_path):
    mod = _carregar()
    orfao = _item_h("orfao", "orfao.origins.qion.site", 400)
    _Api(monkeypatch, origin=[[_item_h("cert-1", _ORIGEM, 400), orfao]], custom=[[_custom_api()]])
    resultados = _conferir(mod, _inventario(tmp_path))
    assert [r.nivel for r in resultados if r.host == "orfao.origins.qion.site"] == ["ALERTA"]
    assert "CRITICO" not in {r.nivel for r in resultados}


def test_custom_hostname_ausente_na_api_e_critico(monkeypatch, tmp_path):
    mod = _carregar()
    _Api(monkeypatch, origin=[[_item("cert-1", _ORIGEM, 400)]], custom=[[]])
    resultados = _conferir(mod, _inventario(tmp_path))
    assert ("CRITICO", _CUSTOM) in _niveis(resultados)


def test_custom_hostname_com_origem_diferente_e_critico(monkeypatch, tmp_path):
    mod = _carregar()
    _Api(
        monkeypatch, origin=[[_item("cert-1", _ORIGEM, 400)]], custom=[[_custom_api(origem="outra.origins.qion.site")]]
    )
    resultados = _conferir(mod, _inventario(tmp_path))
    assert ("CRITICO", _CUSTOM) in _niveis(resultados)


def test_custom_hostname_na_api_e_fora_do_inventario_e_alerta(monkeypatch, tmp_path):
    mod = _carregar()
    extra = _custom_api(dominio="extra.example", hostname_id="ch-2")
    _Api(monkeypatch, origin=[[_item("cert-1", _ORIGEM, 400)]], custom=[[_custom_api(), extra]])
    resultados = _conferir(mod, _inventario(tmp_path))
    assert ("ALERTA", "extra.example") in _niveis(resultados)


def test_inventario_ilegivel_e_critico(monkeypatch, tmp_path):
    mod = _carregar()
    api = _Api(monkeypatch)
    resultados = _conferir(mod, tmp_path / "nao-existe.json")
    assert [r.nivel for r in resultados] == ["CRITICO"]
    assert api.chamadas == []


@pytest.mark.parametrize("quebrar", ["origin", "custom"])
def test_consulta_que_falha_e_critico(monkeypatch, tmp_path, quebrar):
    mod = _carregar()
    falhas = {
        "status_origin": 500 if quebrar == "origin" else 200,
        "status_custom": 500 if quebrar == "custom" else 200,
    }
    _Api(monkeypatch, origin=[[_item("cert-1", _ORIGEM, 400)]], custom=[[_custom_api()]], **falhas)
    resultados = _conferir(mod, _inventario(tmp_path))
    assert "CRITICO" in {r.nivel for r in resultados}
    assert {r.tipo for r in resultados} == {"inventario"}


def test_main_com_inventario_inclui_linhas_antes_do_resumo(monkeypatch, tmp_path, capsys):
    mod = _carregar()
    monkeypatch.setenv("CF_API_TOKEN", _TOKEN)
    monkeypatch.setenv("CF_ZONE_ID", _ZONA)
    custom = {"hostname": _CUSTOM, "status": "active", "ssl": {"status": "active"}, **_custom_api()}
    _Api(monkeypatch, origin=[[_item_h("cert-1", _ORIGEM, 400)]], custom=[[custom]])
    monkeypatch.setattr(mod, "ler_validade_tls", lambda host: _agora() + datetime.timedelta(days=60))

    codigo = mod.main(["--inventario", str(_inventario(tmp_path))])

    saida = capsys.readouterr().out
    assert codigo == 0
    assert saida.count(" inventario ") == 2
    assert saida.index(" inventario ") < saida.index("Resumo:")


def test_main_sem_inventario_nao_emite_linhas_inventario(monkeypatch, capsys):
    mod = _carregar()
    monkeypatch.setenv("CF_API_TOKEN", _TOKEN)
    monkeypatch.setenv("CF_ZONE_ID", _ZONA)
    custom = {"hostname": _CUSTOM, "status": "active", "ssl": {"status": "active"}}
    _Api(monkeypatch, origin=[[_item("cert-1", _ORIGEM, 400)]], custom=[[custom]])
    monkeypatch.setattr(mod, "ler_validade_tls", lambda host: _agora() + datetime.timedelta(days=60))
    assert mod.main([]) == 0
    assert "inventario" not in capsys.readouterr().out


def _registro_dns(tipo="A", proxied=True, nome=_ORIGEM):
    return {"type": tipo, "name": nome, "proxied": proxied, "content": "192.0.2.10"}


def _conferir_com_dns(monkeypatch, tmp_path, origin=None, **api):
    mod = _carregar()
    origin = origin if origin is not None else [[_item_h("cert-1", _ORIGEM, 400)]]
    _Api(monkeypatch, origin=origin, custom=[[_custom_api()]], **api)
    return _conferir(mod, _inventario(tmp_path))


def test_origin_ca_que_cobre_outro_hostname_e_critico(monkeypatch, tmp_path):
    resultados = _conferir_com_dns(monkeypatch, tmp_path, origin=[[_item_h("cert-1", "outro.origins.qion.site", 400)]])
    linha = [r for r in resultados if r.host == _ORIGEM]
    assert [r.nivel for r in linha] == ["CRITICO"]
    assert "outro.origins.qion.site" in linha[0].detalhe


def test_registro_de_origem_ausente_e_critico(monkeypatch, tmp_path):
    resultados = _conferir_com_dns(monkeypatch, tmp_path, dns=[])
    assert ("CRITICO", _ORIGEM) in _niveis(resultados)


def test_registro_de_origem_sem_proxy_e_critico(monkeypatch, tmp_path):
    resultados = _conferir_com_dns(monkeypatch, tmp_path, dns=[_registro_dns(proxied=False)])
    assert ("CRITICO", _ORIGEM) in _niveis(resultados)


def test_consulta_de_dns_negada_e_critico_com_status(monkeypatch, tmp_path):
    resultados = _conferir_com_dns(monkeypatch, tmp_path, status_dns=403)
    linha = [r for r in resultados if r.host == _ORIGEM]
    assert [r.nivel for r in linha] == ["CRITICO"]
    assert "HTTP 403" in linha[0].detalhe


def test_registro_cname_com_proxy_e_ok(monkeypatch, tmp_path):
    resultados = _conferir_com_dns(monkeypatch, tmp_path, dns=[_registro_dns(tipo="CNAME")])
    assert ("OK", _ORIGEM) in _niveis(resultados)


def test_main_com_inventario_nao_imprime_conteudo_do_registro_dns(monkeypatch, tmp_path, capsys):
    mod = _carregar()
    monkeypatch.setenv("CF_API_TOKEN", _TOKEN)
    monkeypatch.setenv("CF_ZONE_ID", _ZONA)
    custom = {"hostname": _CUSTOM, "status": "active", "ssl": {"status": "active"}, **_custom_api()}
    _Api(monkeypatch, origin=[[_item_h("cert-1", _ORIGEM, 400)]], custom=[[custom]])
    monkeypatch.setattr(mod, "ler_validade_tls", lambda host: _agora() + datetime.timedelta(days=60))

    codigo = mod.main(["--inventario", str(_inventario(tmp_path))])

    saida = capsys.readouterr()
    assert codigo == 0
    assert "192.0.2.10" not in saida.out and "192.0.2.10" not in saida.err


def test_main_sem_inventario_nao_consulta_dns_records(monkeypatch):
    mod = _carregar()
    monkeypatch.setenv("CF_API_TOKEN", _TOKEN)
    monkeypatch.setenv("CF_ZONE_ID", _ZONA)
    custom = {"hostname": _CUSTOM, "status": "active", "ssl": {"status": "active"}}
    api = _Api(monkeypatch, origin=[[_item("cert-1", _ORIGEM, 400)]], custom=[[custom]])
    monkeypatch.setattr(mod, "ler_validade_tls", lambda host: _agora() + datetime.timedelta(days=60))

    assert mod.main([]) == 0
    assert "/dns_records" not in {chave for chave, _ in api.chamadas}
