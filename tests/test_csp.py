import logging
import re

import pytest

_RELATORIO = {
    "csp-report": {
        "document-uri": "https://clinica.exemplo.com.br/pacientes/42/editar?nome=Maria",
        "violated-directive": "script-src-attr",
        "effective-directive": "script-src-attr",
        "blocked-uri": "inline",
        "source-file": "https://clinica.exemplo.com.br/pacientes/42/editar?nome=Maria",
        "line-number": 17,
        "script-sample": "abrirModal('Maria da Silva')",
        "disposition": "enforce",
    }
}


def _limpar_vistos(monkeypatch):
    import app.csp as csp

    monkeypatch.setattr(csp, "_vistos", set())


def test_pagina_html_sai_com_a_politica_valendo(client):
    resp = client.get("/identity/login")
    assert resp.headers["content-type"].startswith("text/html")
    politica = resp.headers.get("content-security-policy", "")
    assert "default-src 'self'" in politica
    assert "report-uri /csp-relatorio" in politica
    assert re.search(r"script-src 'self' 'nonce-[A-Za-z0-9_-]{24}';", politica)
    assert "style-src 'self' 'unsafe-inline';" in politica
    assert "font-src 'self' data:;" in politica
    assert "unsafe-eval" not in politica
    assert "content-security-policy-report-only" not in resp.headers


# Item 24.120: o nonce é novo a cada página e só entra no script-src; o resto da política fica igual
def test_cada_pagina_html_sai_com_um_nonce_novo(client):
    politicas = [client.get("/identity/login").headers.get("content-security-policy", "") for _ in range(2)]
    nonces = [re.search(r"'nonce-([^']+)'", politica) for politica in politicas]
    assert all(nonces)
    assert nonces[0].group(1) != nonces[1].group(1)


def test_politica_com_nonce_so_acrescenta_o_nonce_no_script_src():
    import app.csp as csp

    esperada = csp.POLITICA.replace("script-src 'self';", "script-src 'self' 'nonce-abc';")
    assert csp.politica_com_nonce("abc") == esperada


# Item 24.120: sem o trecho do script-src a troca não acharia lugar e o nonce sumiria sem erro
def test_politica_com_nonce_recusa_politica_sem_o_trecho_do_script_src(monkeypatch):
    import app.csp as csp

    monkeypatch.setattr(csp, "POLITICA", "default-src 'self'; script-src 'self' https://exemplo.com; object-src 'none'")
    with pytest.raises(RuntimeError, match="script-src"):
        csp.politica_com_nonce("abc")


def test_novo_nonce_tem_24_caracteres_de_base64_para_endereco():
    import app.csp as csp

    nonces = {csp.novo_nonce() for _ in range(50)}
    assert len(nonces) == 50
    assert all(re.fullmatch(r"[A-Za-z0-9_-]{24}", nonce) for nonce in nonces)


def test_resposta_que_nao_e_html_sai_sem_politica(client):
    resp = client.get("/manifest.webmanifest")
    assert resp.status_code == 200
    assert "content-security-policy" not in resp.headers
    assert "content-security-policy-report-only" not in resp.headers


def test_relatorio_csp_responde_204_e_registra_sem_dado_da_tela(client, caplog, monkeypatch):
    _limpar_vistos(monkeypatch)
    with caplog.at_level(logging.WARNING, logger="app.csp"):
        resp = client.post("/csp-relatorio", json=_RELATORIO)
    assert resp.status_code == 204
    linhas = [r.getMessage() for r in caplog.records if r.name == "app.csp"]
    assert linhas == [
        "CSP (aviso): modo=enforce diretiva=script-src-attr bloqueado=inline pagina=/pacientes/:n/editar"
        " arquivo=/pacientes/:n/editar linha=17"
    ]


def test_relatorio_csp_repetido_registra_uma_vez_so(client, caplog, monkeypatch):
    _limpar_vistos(monkeypatch)
    with caplog.at_level(logging.WARNING, logger="app.csp"):
        client.post("/csp-relatorio", json=_RELATORIO)
        resp = client.post("/csp-relatorio", json=_RELATORIO)
    assert resp.status_code == 204
    assert len([r for r in caplog.records if r.name == "app.csp"]) == 1


# Item 24.120: o aviso de uma aba antiga (só relatório) não pode esconder o bloqueio igual que chega depois
def test_relatorio_csp_bloqueado_depois_do_so_relatorio_registra_os_dois(client, caplog, monkeypatch):
    _limpar_vistos(monkeypatch)
    so_relatorio = {"csp-report": dict(_RELATORIO["csp-report"], disposition="report")}
    with caplog.at_level(logging.WARNING, logger="app.csp"):
        client.post("/csp-relatorio", json=so_relatorio)
        client.post("/csp-relatorio", json=_RELATORIO)
    linhas = [r.getMessage() for r in caplog.records if r.name == "app.csp"]
    assert [linha.split(" diretiva=")[0] for linha in linhas] == [
        "CSP (aviso): modo=report",
        "CSP (aviso): modo=enforce",
    ]


def test_relatorio_csp_invalido_ou_grande_demais_nao_registra(client, caplog, monkeypatch):
    _limpar_vistos(monkeypatch)
    grande = {"csp-report": dict(_RELATORIO["csp-report"], **{"script-sample": "x" * 20000})}
    with caplog.at_level(logging.WARNING, logger="app.csp"):
        respostas = [
            client.post("/csp-relatorio", content=b"nao e json", headers={"content-type": "application/csp-report"}),
            client.post("/csp-relatorio", json={"outro": 1}),
            client.post("/csp-relatorio", json=grande),
        ]
    assert [r.status_code for r in respostas] == [204, 204, 204]
    assert [r for r in caplog.records if r.name == "app.csp"] == []


def test_resumo_guarda_so_a_origem_do_endereco_bloqueado():
    import app.csp as csp

    dados = {
        "csp-report": {
            "document-uri": "https://clinica.exemplo.com.br/agenda",
            "effective-directive": "connect-src",
            "blocked-uri": "https://outro.exemplo.com/caminho/123?cpf=1",
        }
    }
    assert csp.resumir(dados) == {
        "modo": "",
        "diretiva": "connect-src",
        "bloqueado": "https://outro.exemplo.com",
        "pagina": "/agenda",
        "arquivo": "",
        "linha": 0,
    }


def test_registro_para_depois_do_limite_de_avisos_distintos(caplog, monkeypatch):
    import app.csp as csp

    _limpar_vistos(monkeypatch)
    monkeypatch.setattr(csp, "_LIMITE_VISTOS", 2)
    with caplog.at_level(logging.WARNING, logger="app.csp"):
        gravados = [
            csp.registrar({"csp-report": {"effective-directive": f"img-src-{n}", "blocked-uri": "data"}})
            for n in range(3)
        ]
    assert gravados == [True, True, False]
    assert len([r for r in caplog.records if r.name == "app.csp"]) == 2


def test_pagina_de_erro_interno_sai_com_a_politica_valendo(client_autenticado):
    import app.csp as csp
    from app.dependencies import get_db
    from app.main import app

    def _get_db_com_erro():
        raise RuntimeError("erro simulado")
        yield  # pragma: no cover

    app.dependency_overrides[get_db] = _get_db_com_erro
    resp = client_autenticado.get("/profissional/", headers={"sec-fetch-mode": "navigate", "accept": "text/html"})
    assert resp.status_code == 500
    politica = resp.headers.get("content-security-policy", "")
    assert re.sub(r" 'nonce-[A-Za-z0-9_-]{24}'", "", politica) == csp.POLITICA
    assert "'nonce-" in politica
