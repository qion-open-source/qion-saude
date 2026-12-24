import pytest

from app.services import calendario as svc_cal
from app.services import documentos as svc_doc
from app.services import financeiro as svc_fin
from app.services import prontuarios as svc_pr
from app.services import servicos as svc_srv


def _criar_operadora(conn):
    return svc_fin.criar_operadora("Operadora Repetida", conn)


def _criar_categoria(conn):
    return svc_fin.criar_categoria("Categoria Repetida", "despesa", conn)


def _criar_servico(conn):
    return svc_srv.criar("REP01", "Serviço Repetido", conn)


def _criar_evento(conn):
    return svc_cal.criar_evento(1, "Evento Repetido", "PONTUAL", None, "2026-12-24", conn)


def _criar_modelo_documento(conn):
    return svc_doc.criar_modelo("Modelo Repetido", "desc", "geral", "<p>texto</p>", 1, conn)


def _criar_modelo_ficha(conn):
    return svc_pr.criar_modelo("Ficha Repetida", "Desc", "<p>HTML</p>", conn)


_CASOS = [
    pytest.param(
        _criar_operadora,
        svc_fin,
        "definir_ativo_operadora",
        "SELECT ativo FROM operadoras WHERE id = ?",
        "operadora",
        id="operadora",
    ),
    pytest.param(
        _criar_categoria,
        svc_fin,
        "definir_ativo_categoria",
        "SELECT ativo FROM categorias_financeiras WHERE id = ?",
        "categoria_financeira",
        id="categoria",
    ),
    pytest.param(
        _criar_servico, svc_srv, "definir_ativo", "SELECT ativo FROM servicos WHERE id = ?", "servicos", id="servico"
    ),
    pytest.param(
        _criar_evento, svc_cal, "definir_ativo", "SELECT ativo FROM calendario WHERE id = ?", "calendario", id="evento"
    ),
    pytest.param(
        _criar_modelo_documento,
        svc_doc,
        "definir_ativo_modelo",
        "SELECT ativo FROM documento_modelos WHERE id = ?",
        "documento_modelos",
        id="modelo_documento",
    ),
    pytest.param(
        _criar_modelo_ficha,
        svc_pr,
        "definir_ativo_modelo",
        "SELECT ativo FROM prontuario_modelos WHERE id = ?",
        "prontuario_modelos",
        id="modelo_ficha",
    ),
]


def _auditorias(conn, entidade, registro_id):
    return conn.execute(
        "SELECT COUNT(*) FROM log_auditoria WHERE entidade = ? AND entidade_id = ? AND acao = 'UPDATE'",
        (entidade, registro_id),
    ).fetchone()[0]


@pytest.mark.parametrize(("criar", "modulo", "funcao", "leitura", "entidade"), _CASOS)
def test_desativar_duas_vezes_deixa_inativo_e_audita_uma_vez(
    db_conn_com_dados, criar, modulo, funcao, leitura, entidade
):
    registro_id = criar(db_conn_com_dados)
    definir = getattr(modulo, funcao)
    definir(registro_id, False, db_conn_com_dados, usuario_id=1)
    definir(registro_id, False, db_conn_com_dados, usuario_id=1)
    assert db_conn_com_dados.execute(leitura, (registro_id,)).fetchone()[0] == 0
    assert _auditorias(db_conn_com_dados, entidade, registro_id) == 1


@pytest.mark.parametrize(("criar", "modulo", "funcao", "leitura", "entidade"), _CASOS)
def test_ativar_o_que_ja_esta_ativo_nao_grava_nem_audita(db_conn_com_dados, criar, modulo, funcao, leitura, entidade):
    registro_id = criar(db_conn_com_dados)
    getattr(modulo, funcao)(registro_id, True, db_conn_com_dados, usuario_id=1)
    assert db_conn_com_dados.execute(leitura, (registro_id,)).fetchone()[0] == 1
    assert _auditorias(db_conn_com_dados, entidade, registro_id) == 0


@pytest.mark.parametrize(("criar", "modulo", "funcao", "leitura", "entidade"), _CASOS)
def test_ativar_depois_de_desativar_volta_a_ativo(db_conn_com_dados, criar, modulo, funcao, leitura, entidade):
    registro_id = criar(db_conn_com_dados)
    definir = getattr(modulo, funcao)
    definir(registro_id, False, db_conn_com_dados, usuario_id=1)
    definir(registro_id, True, db_conn_com_dados, usuario_id=1)
    assert db_conn_com_dados.execute(leitura, (registro_id,)).fetchone()[0] == 1
    assert _auditorias(db_conn_com_dados, entidade, registro_id) == 2


def _na_agenda(conn, servico_id):
    return conn.execute("SELECT exibir_agendamento FROM servicos WHERE id = ?", (servico_id,)).fetchone()[0]


def test_adicionar_a_agenda_duas_vezes_deixa_na_agenda_e_audita_uma_vez(db_conn_com_dados):
    servico_id = _criar_servico(db_conn_com_dados)
    svc_srv.definir_exibir_agendamento(servico_id, True, db_conn_com_dados, usuario_id=1)
    svc_srv.definir_exibir_agendamento(servico_id, True, db_conn_com_dados, usuario_id=1)
    assert _na_agenda(db_conn_com_dados, servico_id) == 1
    assert _auditorias(db_conn_com_dados, "servicos", servico_id) == 1


def test_adicionar_a_agenda_cheia_o_que_ja_esta_nela_nao_recusa(db_conn_com_dados):
    for numero in range(10):
        db_conn_com_dados.execute(
            "INSERT INTO servicos (codigo, descricao, exibir_agendamento) VALUES (?, ?, 1)",
            (f"AG{numero:02d}", f"Na agenda {numero}"),
        )
    db_conn_com_dados.commit()
    ja_na_agenda = db_conn_com_dados.execute("SELECT id FROM servicos WHERE codigo = 'AG00'").fetchone()[0]
    svc_srv.definir_exibir_agendamento(ja_na_agenda, True, db_conn_com_dados, usuario_id=1)
    assert _na_agenda(db_conn_com_dados, ja_na_agenda) == 1
    fora = _criar_servico(db_conn_com_dados)
    with pytest.raises(ValueError, match="Limite de 10"):
        svc_srv.definir_exibir_agendamento(fora, True, db_conn_com_dados, usuario_id=1)
    assert _na_agenda(db_conn_com_dados, fora) == 0


def test_categoria_do_sistema_segue_recusada(db_conn_com_dados):
    categoria_id = db_conn_com_dados.execute("SELECT id FROM categorias_financeiras WHERE sistema = 1").fetchone()[0]
    with pytest.raises(ValueError, match="sistema"):
        svc_fin.definir_ativo_categoria(categoria_id, False, db_conn_com_dados, usuario_id=1)
