import json

import pytest

from app.repositories import pops as repo
from app.services import pops as svc
from tests.services.concorrencia import outro_pedido_na_leitura


def _dados_modelo(**overrides):
    dados = {
        "categoria_id": 1,
        "codigo_pop": "POP-BIO-001",
        "titulo": "Higienização de mãos",
        "orgao_regulador": "ANVISA",
        "conteudo": "<p>Conteúdo do procedimento</p>",
    }
    dados.update(overrides)
    return dados


# ── Categorias ────────────────────────────────────────────────────────────


def test_criar_categoria_persiste_e_audita(db_conn_com_dados):
    categoria_id = svc.criar_categoria("Odontologia", "POPs odontológicos", db_conn_com_dados, usuario_id=1)
    categoria = repo.buscar_categoria_por_id(categoria_id, db_conn_com_dados)
    assert categoria["nome"] == "Odontologia"

    log = db_conn_com_dados.execute(
        "SELECT dados_depois FROM log_auditoria WHERE entidade='pop_categorias' AND entidade_id=? AND acao='CREATE'",
        (categoria_id,),
    ).fetchone()
    assert log is not None
    assert json.loads(log["dados_depois"])["nome"] == "Odontologia"


def test_criar_categoria_nome_vazio_rejeitado(db_conn_com_dados):
    with pytest.raises(ValueError, match="obrigatório"):
        svc.criar_categoria("   ", None, db_conn_com_dados)


def test_criar_categoria_duplicada_rejeitada(db_conn_com_dados):
    with pytest.raises(ValueError, match="já existe"):
        svc.criar_categoria("Biossegurança", None, db_conn_com_dados)


def test_atualizar_categoria_persiste_e_audita_diff(db_conn_com_dados):
    categoria_id = svc.criar_categoria("Temp", "desc original", db_conn_com_dados, usuario_id=1)
    svc.atualizar_categoria(categoria_id, "Temp Editada", "desc nova", db_conn_com_dados, usuario_id=1)
    categoria = repo.buscar_categoria_por_id(categoria_id, db_conn_com_dados)
    assert categoria["nome"] == "Temp Editada"

    log = db_conn_com_dados.execute(
        "SELECT dados_antes, dados_depois FROM log_auditoria "
        "WHERE entidade='pop_categorias' AND entidade_id=? AND acao='UPDATE' ORDER BY id DESC LIMIT 1",
        (categoria_id,),
    ).fetchone()
    antes = json.loads(log["dados_antes"])
    depois = json.loads(log["dados_depois"])
    assert antes["nome"] == "Temp"
    assert depois["nome"] == "Temp Editada"


def test_atualizar_categoria_inexistente_rejeitada(db_conn_com_dados):
    with pytest.raises(ValueError, match="não encontrada"):
        svc.atualizar_categoria(99999, "X", None, db_conn_com_dados)


def test_inativar_e_reativar_categoria(db_conn_com_dados):
    categoria_id = svc.criar_categoria("Temp", None, db_conn_com_dados)
    svc.inativar_categoria(categoria_id, db_conn_com_dados, usuario_id=1)
    assert repo.buscar_categoria_por_id(categoria_id, db_conn_com_dados)["ativo"] == 0

    svc.reativar_categoria(categoria_id, db_conn_com_dados, usuario_id=1)
    assert repo.buscar_categoria_por_id(categoria_id, db_conn_com_dados)["ativo"] == 1


def test_inativar_categoria_inexistente_rejeitada(db_conn_com_dados):
    with pytest.raises(ValueError, match="não encontrada"):
        svc.inativar_categoria(99999, db_conn_com_dados)


# ── Modelos ───────────────────────────────────────────────────────────────


def test_criar_modelo_persiste_e_audita(db_conn_com_dados):
    modelo_id = svc.criar_modelo(_dados_modelo(), db_conn_com_dados, usuario_id=1)
    modelo = repo.buscar_modelo_por_id(modelo_id, db_conn_com_dados)
    assert modelo["codigo_pop"] == "POP-BIO-001"
    assert modelo["categoria_nome"] == "Biossegurança"

    log = db_conn_com_dados.execute(
        "SELECT dados_depois FROM log_auditoria WHERE entidade='pop_modelos' AND entidade_id=? AND acao='CREATE'",
        (modelo_id,),
    ).fetchone()
    assert log is not None


def test_criar_modelo_titulo_obrigatorio(db_conn_com_dados):
    with pytest.raises(ValueError, match="Título"):
        svc.criar_modelo(_dados_modelo(titulo="  "), db_conn_com_dados)


def test_criar_modelo_codigo_obrigatorio(db_conn_com_dados):
    with pytest.raises(ValueError, match="Código"):
        svc.criar_modelo(_dados_modelo(codigo_pop=""), db_conn_com_dados)


def test_criar_modelo_categoria_obrigatoria(db_conn_com_dados):
    with pytest.raises(ValueError, match="Categoria"):
        svc.criar_modelo(_dados_modelo(categoria_id=0), db_conn_com_dados)


def test_criar_modelo_categoria_inexistente_rejeitada(db_conn_com_dados):
    with pytest.raises(ValueError, match="não encontrada"):
        svc.criar_modelo(_dados_modelo(categoria_id=99999), db_conn_com_dados)


def test_criar_modelo_categoria_inativa_rejeitada(db_conn_com_dados):
    categoria_id = svc.criar_categoria("Inativa", None, db_conn_com_dados)
    svc.inativar_categoria(categoria_id, db_conn_com_dados)
    with pytest.raises(ValueError, match="inativa"):
        svc.criar_modelo(_dados_modelo(categoria_id=categoria_id), db_conn_com_dados)


def test_criar_modelo_conteudo_vazio_rejeitado(db_conn_com_dados):
    with pytest.raises(ValueError, match="conteúdo"):
        svc.criar_modelo(_dados_modelo(conteudo="<p><br></p>"), db_conn_com_dados)


def test_criar_modelo_fonte_cabecalho_invalida_rejeitada(db_conn_com_dados):
    with pytest.raises(ValueError):
        svc.criar_modelo(_dados_modelo(fonte_cabecalho="invalida"), db_conn_com_dados)


def test_criar_modelo_codigo_duplicado_rejeitado(db_conn_com_dados):
    svc.criar_modelo(_dados_modelo(), db_conn_com_dados)
    with pytest.raises(ValueError, match="já existe"):
        svc.criar_modelo(_dados_modelo(titulo="Outro"), db_conn_com_dados)


def test_atualizar_modelo_persiste_e_audita_diff(db_conn_com_dados):
    modelo_id = svc.criar_modelo(_dados_modelo(), db_conn_com_dados, usuario_id=1)
    novos_dados = _dados_modelo(titulo="Título Editado", versao="2.0")
    svc.atualizar_modelo(modelo_id, novos_dados, db_conn_com_dados, usuario_id=1)
    modelo = repo.buscar_modelo_por_id(modelo_id, db_conn_com_dados)
    assert modelo["titulo"] == "Título Editado"
    assert modelo["versao"] == "2.0"

    log = db_conn_com_dados.execute(
        "SELECT dados_antes, dados_depois FROM log_auditoria "
        "WHERE entidade='pop_modelos' AND entidade_id=? AND acao='UPDATE' ORDER BY id DESC LIMIT 1",
        (modelo_id,),
    ).fetchone()
    antes = json.loads(log["dados_antes"])
    depois = json.loads(log["dados_depois"])
    assert antes["titulo"] == "Higienização de mãos"
    assert depois["titulo"] == "Título Editado"


def test_atualizar_modelo_inexistente_rejeitado(db_conn_com_dados):
    with pytest.raises(ValueError, match="não encontrado"):
        svc.atualizar_modelo(99999, _dados_modelo(), db_conn_com_dados)


def test_atualizar_modelo_categoria_inativa_rejeitada(db_conn_com_dados):
    modelo_id = svc.criar_modelo(_dados_modelo(), db_conn_com_dados)
    categoria_id = svc.criar_categoria("Inativa", None, db_conn_com_dados)
    svc.inativar_categoria(categoria_id, db_conn_com_dados)
    with pytest.raises(ValueError, match="inativa"):
        svc.atualizar_modelo(modelo_id, _dados_modelo(categoria_id=categoria_id), db_conn_com_dados)


def test_atualizar_modelo_codigo_duplicado_de_outro_modelo_rejeitado(db_conn_com_dados):
    svc.criar_modelo(_dados_modelo(codigo_pop="POP-BIO-001", titulo="A"), db_conn_com_dados)
    modelo_id_b = svc.criar_modelo(_dados_modelo(codigo_pop="POP-BIO-002", titulo="B"), db_conn_com_dados)
    with pytest.raises(ValueError, match="já existe"):
        svc.atualizar_modelo(modelo_id_b, _dados_modelo(codigo_pop="POP-BIO-001", titulo="B"), db_conn_com_dados)


def test_atualizar_modelo_mesmo_codigo_permitido(db_conn_com_dados):
    modelo_id = svc.criar_modelo(_dados_modelo(), db_conn_com_dados)
    svc.atualizar_modelo(modelo_id, _dados_modelo(titulo="Título Novo"), db_conn_com_dados)
    assert repo.buscar_modelo_por_id(modelo_id, db_conn_com_dados)["titulo"] == "Título Novo"


def test_inativar_e_reativar_modelo(db_conn_com_dados):
    modelo_id = svc.criar_modelo(_dados_modelo(), db_conn_com_dados, usuario_id=1)
    svc.inativar_modelo(modelo_id, db_conn_com_dados, usuario_id=1)
    assert repo.buscar_modelo_por_id(modelo_id, db_conn_com_dados)["ativo"] == 0

    svc.reativar_modelo(modelo_id, db_conn_com_dados, usuario_id=1)
    assert repo.buscar_modelo_por_id(modelo_id, db_conn_com_dados)["ativo"] == 1


def test_inativar_modelo_inexistente_rejeitado(db_conn_com_dados):
    with pytest.raises(ValueError, match="não encontrado"):
        svc.inativar_modelo(99999, db_conn_com_dados)


def test_inativar_categoria_nao_afeta_modelos_existentes(db_conn_com_dados):
    modelo_id = svc.criar_modelo(_dados_modelo(), db_conn_com_dados)
    svc.inativar_categoria(1, db_conn_com_dados)
    modelo = repo.buscar_modelo_por_id(modelo_id, db_conn_com_dados)
    assert modelo["ativo"] == 1
    assert modelo["categoria_id"] == 1


# ── listar_orgaos_para_form (D1) ────────────────────────────────────────────


def test_listar_orgaos_para_form_uniao_canonicos_e_em_uso(db_conn_com_dados):
    svc.criar_modelo(_dados_modelo(codigo_pop="POP-X", titulo="X", orgao_regulador="CFM"), db_conn_com_dados)

    orgaos = svc.listar_orgaos_para_form(db_conn_com_dados)
    assert set(svc.ORGAOS_REGULADORES_CANONICOS) <= set(orgaos)
    assert "CFM" in orgaos


def test_listar_orgaos_para_form_dedup_case_insensitive_preserva_grafia_canonica(db_conn_com_dados):
    svc.criar_modelo(_dados_modelo(codigo_pop="POP-Y", titulo="Y", orgao_regulador="anvisa"), db_conn_com_dados)

    orgaos = svc.listar_orgaos_para_form(db_conn_com_dados)
    assert orgaos.count("ANVISA") == 1
    assert "anvisa" not in orgaos


def test_listar_orgaos_para_form_ordenado_alfabeticamente(db_conn_com_dados):
    orgaos = svc.listar_orgaos_para_form(db_conn_com_dados)
    assert orgaos == sorted(orgaos)


def test_listar_orgaos_para_form_dedup_ignora_acento(db_conn_com_dados):
    svc.criar_modelo(
        _dados_modelo(codigo_pop="POP-V1", titulo="V1", orgao_regulador="Vigilância Sanitária"), db_conn_com_dados
    )
    svc.criar_modelo(
        _dados_modelo(codigo_pop="POP-V2", titulo="V2", orgao_regulador="VIGILANCIA SANITARIA"), db_conn_com_dados
    )

    orgaos = svc.listar_orgaos_para_form(db_conn_com_dados)
    vigilancias = [o for o in orgaos if o in ("Vigilância Sanitária", "VIGILANCIA SANITARIA")]
    assert len(vigilancias) == 1


def test_listar_orgaos_para_form_manter_preserva_grafia_com_acento(db_conn_com_dados):
    svc.criar_modelo(
        _dados_modelo(codigo_pop="POP-V3", titulo="V3", orgao_regulador="VIGILANCIA SANITARIA"), db_conn_com_dados
    )

    orgaos = svc.listar_orgaos_para_form(db_conn_com_dados, manter="Vigilância Sanitária")
    assert "Vigilância Sanitária" in orgaos
    assert "VIGILANCIA SANITARIA" not in orgaos


# ── limpeza de HTML ao gravar ─────────────────────────────────────────────────

_HTML_PERIGOSO = '<p>Texto</p><img src="x" onerror="alert(1)">'


def test_criar_modelo_limpa_html_perigoso(db_conn_com_dados):
    modelo_id = svc.criar_modelo(_dados_modelo(conteudo=_HTML_PERIGOSO), db_conn_com_dados, usuario_id=1)
    conteudo = repo.buscar_modelo_por_id(modelo_id, db_conn_com_dados)["conteudo"]
    assert "onerror" not in conteudo
    assert "<p>Texto</p>" in conteudo


def test_atualizar_modelo_limpa_html_perigoso(db_conn_com_dados):
    modelo_id = svc.criar_modelo(_dados_modelo(), db_conn_com_dados, usuario_id=1)
    svc.atualizar_modelo(modelo_id, _dados_modelo(conteudo=_HTML_PERIGOSO), db_conn_com_dados, usuario_id=1)
    conteudo = repo.buscar_modelo_por_id(modelo_id, db_conn_com_dados)["conteudo"]
    assert "onerror" not in conteudo
    assert "<p>Texto</p>" in conteudo


_INATIVAR_CATEGORIA = "UPDATE pop_categorias SET ativo = 0 WHERE id = ?"


def test_criar_modelo_confere_a_categoria_dentro_da_transacao(db_conn_com_dados, monkeypatch):
    conn = db_conn_com_dados
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_categoria_por_id", conn, _INATIVAR_CATEGORIA, (1,))
    with pytest.raises(ValueError, match="inativa"):
        svc.criar_modelo(_dados_modelo(), conn)
    assert repo.buscar_modelo_por_codigo("POP-BIO-001", conn) is None


def test_atualizar_modelo_confere_a_categoria_dentro_da_transacao(db_conn_com_dados, monkeypatch):
    conn = db_conn_com_dados
    modelo_id = svc.criar_modelo(_dados_modelo(), conn)
    nova = svc.criar_categoria("Nova", None, conn)
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_categoria_por_id", conn, _INATIVAR_CATEGORIA, (nova,))
    with pytest.raises(ValueError, match="inativa"):
        svc.atualizar_modelo(modelo_id, _dados_modelo(categoria_id=nova, titulo="Editado"), conn)
    assert repo.buscar_modelo_por_id(modelo_id, conn)["titulo"] == "Higienização de mãos"
