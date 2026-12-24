import ast
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_APP = Path(__file__).resolve().parents[2] / "app"
_TELEFONE = "+5511988887777"


def _agendamento(db):
    db.execute("UPDATE pessoas SET telefone = ? WHERE id = 2", (_TELEFONE,))
    db.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status) "
        "VALUES (1, 1, 'atendimento', '2099-01-05T09:00:00', '2099-01-05T09:30:00', 'agendado')"
    )
    db.commit()
    return db.execute("SELECT MAX(id) FROM agendamentos").fetchone()[0]


# Item 19.180: atrás do nginx o app só vê 127.0.0.1; o consentimento guarda o endereço de quem pediu.
@pytest.mark.parametrize(
    ("caminho", "corpo"),
    [
        ("/atendimento/{agendamento}/optin-conceder", {}),
        ("/mensageria/optin/conceder", {"data": {"pessoa_id": "2", "numero": _TELEFONE}}),
        ("/pessoas/2/optin", {"data": {"numero": _TELEFONE, "nome": "Paciente Teste"}}),
        ("/whatsapp/optin/2", {"json": {"numero": _TELEFONE}}),
    ],
    ids=["atendimento", "mensageria", "pessoas", "whatsapp"],
)
def test_consentimento_guarda_o_endereco_de_quem_pediu(client_autenticado, db_conn_com_dados, caminho, corpo):
    caminho = caminho.format(agendamento=_agendamento(db_conn_com_dados))
    atras_do_nginx = TestClient(client_autenticado.app, client=("127.0.0.1", 50000), cookies=client_autenticado.cookies)

    resp = atras_do_nginx.post(caminho, headers={"X-Real-IP": "203.0.113.9"}, **corpo)

    assert resp.status_code == 200
    origens = [r["ip_origem"] for r in db_conn_com_dados.execute("SELECT ip_origem FROM wapp_optin")]
    assert origens == ["203.0.113.9"]


def _le_o_host_do_pedido(no: ast.AST) -> bool:
    return (
        isinstance(no, ast.Attribute)
        and no.attr == "host"
        and isinstance(no.value, ast.Attribute)
        and no.value.attr == "client"
    )


def test_so_origem_do_pedido_le_o_endereco_da_conexao():
    pontos = [
        arquivo.relative_to(_APP).as_posix()
        for arquivo in sorted(_APP.rglob("*.py"))
        for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8")))
        if _le_o_host_do_pedido(no)
    ]

    assert pontos == ["dependencies.py"]
