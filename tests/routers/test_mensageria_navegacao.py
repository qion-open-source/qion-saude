"""Link cruzado 'Chat' nas telas de mensageria (E8/Lote 8)."""

import pytest


@pytest.mark.parametrize(
    "url",
    [
        "/mensageria/fila",
        "/mensageria/templates/",
        "/mensageria/optin/",
        "/mensageria/audit-log/",
        "/mensageria/mensagens-recebidas/",
    ],
)
def test_pagina_de_mensageria_linka_para_chat(client_autenticado, url):
    resp = client_autenticado.get(url)
    assert resp.status_code == 200
    assert 'href="/mensageria/chat"' in resp.text


# ── Card "Mensageria" removido de Configurações (achado 4) ──────────────────


def test_configuracoes_nao_tem_mais_card_de_mensageria(client_autenticado):
    resp = client_autenticado.get("/identity/configuracoes")
    assert resp.status_code == 200
    assert "Mensageria" not in resp.text
