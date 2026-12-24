import re

import pytest
from fastapi.routing import iter_route_contexts

from app.dependencies import criar_cookie_sessao, usuario_id_visibilidade
from app.main import app
from app.utils import agora
from tests.conftest import criar_usuario_com_papel

# Item 25.8 (F10-03): toda rota que filtra pelo profissional, com o endereço pedido e o que se compara. "nome" confere
# o nome do paciente do outro profissional na resposta; "numeros" compara os números dos cartões do painel.
_ROTAS = {
    "/agendamentos/": ("/agendamentos/", "nome"),
    "/agendamentos/buscar": ("/agendamentos/buscar", "nome"),
    "/api/pacientes": ("/api/pacientes", "nome"),
    "/atendimento/relatorio": ("/atendimento/relatorio", "nome"),
    "/atendimento/relatorio/buscar": ("/atendimento/relatorio/buscar", "nome"),
    "/dashboard/agendamentos/bloco/{periodo}": ("/dashboard/agendamentos/bloco/hoje", "numeros"),
    "/dashboard/documentos/bloco/{periodo}": ("/dashboard/documentos/bloco/hoje", "numeros"),
    "/documentos/": ("/documentos/", "nome"),
    "/documentos/buscar": ("/documentos/buscar", "nome"),
    "/documentos/pessoa/{pessoa_id}": ("/documentos/pessoa/{pessoa_alfa}", "nome"),
    "/documentos/pessoa/{pessoa_id}/buscar": ("/documentos/pessoa/{pessoa_alfa}/buscar", "nome"),
}
_DO_OUTRO = "Beta Oculto"


def _dependencias(dependant):
    for sub in dependant.dependencies:
        yield sub.call
        yield from _dependencias(sub)


def test_tabela_tem_toda_rota_que_filtra_pelo_profissional():
    com_filtro = {
        rota.path
        for rota in iter_route_contexts(app.routes)
        if hasattr(rota, "dependant") and usuario_id_visibilidade in _dependencias(rota.dependant)
    }
    assert com_filtro == set(_ROTAS)


def _paciente(db, nome):
    pessoa_id = db.execute("INSERT INTO pessoas (nome_completo) VALUES (?)", (nome,)).lastrowid
    paciente_id = db.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa_id,)).lastrowid
    return pessoa_id, paciente_id


@pytest.fixture
def dois_profissionais(db_conn_com_dados):
    db = db_conn_com_dados
    alfa = criar_usuario_com_papel(db, "profissional", "alfa@teste.com")
    beta = criar_usuario_com_papel(db, "profissional", "beta@teste.com")
    pessoa_alfa, paciente_alfa = _paciente(db, "Alfa Visivel")
    pessoa_beta, paciente_beta = _paciente(db, _DO_OUTRO)
    hoje = agora().date().isoformat()
    for usuario_id, paciente_id in ((alfa, paciente_alfa), (beta, paciente_beta)):
        db.execute(
            "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status, tipo) "
            "VALUES (?, ?, ?, ?, 'concluido', 'atendimento')",
            (usuario_id, paciente_id, f"{hoje}T00:10:00", f"{hoje}T00:20:00"),
        )
    # O documento do outro sobre o paciente Alfa testa a página de documentos da pessoa.
    for usuario_id, pessoa_id, titulo in (
        (alfa, pessoa_alfa, "Doc Alfa"),
        (beta, pessoa_beta, f"Doc {_DO_OUTRO}"),
        (beta, pessoa_alfa, f"Doc {_DO_OUTRO} no Alfa"),
    ):
        db.execute(
            "INSERT INTO documentos (usuario_id, pessoa_id, titulo, tipos_compativeis, conteudo, status) "
            "VALUES (?, ?, ?, 'paciente', '<p>x</p>', 'rascunho')",
            (usuario_id, pessoa_id, titulo),
        )
    db.commit()
    return {"alfa": alfa, "pessoa_alfa": pessoa_alfa}


def _ver(client, usuario_id, endereco):
    client.cookies.set("qion_session", criar_cookie_sessao(usuario_id))
    resp = client.get(endereco)
    assert resp.status_code == 200
    return resp.text


def _numeros(texto):
    return re.findall(r'<div class="stat-value">\s*(\d+)\s*</div>', texto)


@pytest.mark.parametrize("rota", sorted(_ROTAS))
def test_profissional_ve_so_o_que_e_dele(client, dois_profissionais, rota):
    endereco, forma = _ROTAS[rota]
    endereco = endereco.format(pessoa_alfa=dois_profissionais["pessoa_alfa"])
    alfa = dois_profissionais["alfa"]
    do_profissional = _ver(client, alfa, endereco)

    # Com o filtro desligado, o mesmo pedido mostra o dado do outro: a diferença vem do filtro, não do cenário.
    app.dependency_overrides[usuario_id_visibilidade] = lambda: None
    try:
        sem_filtro = _ver(client, alfa, endereco)
    finally:
        app.dependency_overrides.pop(usuario_id_visibilidade)

    if forma == "nome":
        assert _DO_OUTRO not in do_profissional
        assert _DO_OUTRO in sem_filtro
    else:
        assert _numeros(do_profissional)
        assert _numeros(do_profissional) != _numeros(sem_filtro)
