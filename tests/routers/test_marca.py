import logging
import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.main as main
from app import marca
from app.settings import settings


def test_montar_marca_serve_arquivos_da_pasta_configurada(tmp_path):
    for nome in marca.ARQUIVOS_MARCA:
        (tmp_path / nome).write_bytes(b"marca-propria")
    aplicacao = FastAPI()
    main._montar_marca(aplicacao, str(tmp_path))

    resp = TestClient(aplicacao).get("/static/img/marca/icone.png")

    assert resp.status_code == 200
    assert resp.content == b"marca-propria"


def test_montar_marca_avisa_arquivo_faltando(tmp_path, caplog):
    (tmp_path / "icone.png").write_bytes(b"x")
    with caplog.at_level(logging.WARNING, logger="app.main"):
        main._montar_marca(FastAPI(), str(tmp_path))

    avisos = [r.getMessage() for r in caplog.records if r.name == "app.main" and r.levelno == logging.WARNING]
    assert any("logo.png" in a for a in avisos)


def test_montar_marca_pasta_inexistente_impede_inicializacao(tmp_path):
    with pytest.raises(RuntimeError):
        main._montar_marca(FastAPI(), str(tmp_path / "nao-existe"))


def test_montar_marca_sem_pasta_nao_monta_nada():
    aplicacao = FastAPI()
    antes = len(aplicacao.routes)
    main._montar_marca(aplicacao, "")
    assert len(aplicacao.routes) == antes


def test_avisa_nome_invalido(monkeypatch, caplog):
    monkeypatch.setattr(settings, "marca_nome", "<x>")
    with caplog.at_level(logging.WARNING, logger="app.main"):
        main._avisar_nomes_invalidos()
    assert any("QUION_MARCA_NOME" in r.getMessage() for r in caplog.records)

    caplog.clear()
    monkeypatch.setattr(settings, "marca_nome", "Clínica Exemplo")
    monkeypatch.setattr(settings, "suporte_nome", "")
    with caplog.at_level(logging.WARNING, logger="app.main"):
        main._avisar_nomes_invalidos()
    assert not [r for r in caplog.records if r.name == "app.main"]


def test_manifesto_usa_nome_da_marca(client, monkeypatch):
    monkeypatch.setattr(settings, "marca_nome", "Clínica Exemplo")
    resp = client.get("/manifest.webmanifest")

    assert resp.headers["content-type"].startswith("application/manifest+json")
    corpo = resp.json()
    assert corpo["name"] == "Clínica Exemplo Gestão de Atendimentos"
    assert corpo["short_name"] == "Clínica Exemplo"
    assert [i["src"] for i in corpo["icons"]] == [
        "/static/img/marca/icon-192.png?v=m0",
        "/static/img/marca/icon-512.png?v=m0",
    ]


@pytest.mark.parametrize("nome", marca.ARQUIVOS_MARCA)
def test_arquivos_de_marca_servidos_da_pasta_unica(client, nome):
    assert client.get(f"/static/img/marca/{nome}").status_code == 200


def test_arquivos_soltos_antigos_nao_sao_mais_servidos(client):
    assert client.get("/static/favicon.png").status_code == 404


def test_login_usa_nome_da_marca(client, monkeypatch):
    monkeypatch.setattr(settings, "marca_nome", "Clínica Exemplo")
    resp = client.get("/identity/login")

    assert resp.status_code == 200
    assert "Clínica Exemplo" in resp.text
    assert "/static/img/marca/logo.png" in resp.text
    assert re.findall(r"\bQiON\b(?!\.\w)", resp.text) == []


def test_pagina_autenticada_usa_nome_da_marca(client_autenticado, monkeypatch):
    monkeypatch.setattr(settings, "marca_nome", "Clínica Exemplo")
    resp = client_autenticado.get("/agendamentos/")

    assert resp.status_code == 200
    assert "Clínica Exemplo" in resp.text
    assert "/static/img/marca/icone.png" in resp.text
    assert re.findall(r"\bQiON\b(?!\.\w)", resp.text) == []


def test_offline_e_sw_sem_nome_fixo(client):
    offline = client.get("/offline")
    sw = client.get("/sw.js")

    assert "QiON" not in offline.text
    assert "/static/img/marca/icone.png" in offline.text
    assert "QiON" not in sw.text.replace("qion-", "")
    assert "'/static/img/marca/favicon.png?v=m0'" in sw.text
    assert "const SHELL_V = 'v23';" in sw.text


class _SemFechar:
    def __init__(self, conn):
        self._conn = conn

    def __getattr__(self, nome):
        return getattr(self._conn, nome)

    def close(self):
        pass


def test_inicio_do_servidor_carrega_o_nome_gravado(db_conn, monkeypatch):
    monkeypatch.setattr(marca, "_TELA", {"nome": None}, raising=False)
    monkeypatch.setattr(main, "get_connection", lambda: _SemFechar(db_conn))
    db_conn.execute("UPDATE marca_config SET nome = 'Clínica Lua' WHERE id = 1")
    db_conn.commit()

    main._carregar_identidade()

    assert marca.nome_sistema() == "Clínica Lua"
