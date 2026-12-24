import io
import sqlite3

import pytest

from app.repositories import identity as repo_identity
from app.repositories import pessoas_juridicas as repo
from app.services import pessoas_juridicas as svc
from tests.services.concorrencia import banco_ocupado_na_gravacao, outro_pedido_na_leitura


def _png_minimo() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (10, 10), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _gif_minimo() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (10, 10), color=(255, 255, 255)).save(buf, format="GIF")
    return buf.getvalue()


def _seed(conn):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Clinico', '00000000000', 'c@c.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'c@c.com', 'h')")
    conn.commit()


_CNPJ_VALIDO = "11222333000181"
_CNPJ_VALIDO_2 = "11444777000161"


# ── _validar_cnpj (via criar) ─────────────────────────────────────────────────


def test_cnpj_invalido_digito_verificador_rejeitado(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="CNPJ"):
        svc.criar(1, {"cnpj": "11222333000100", "nome_fantasia": "X"}, db_conn)


def test_cnpj_todos_digitos_iguais_rejeitado(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="CNPJ"):
        svc.criar(1, {"cnpj": "00000000000000", "nome_fantasia": "X"}, db_conn)


def test_cnpj_comprimento_errado_rejeitado(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="CNPJ"):
        svc.criar(1, {"cnpj": "1234567", "nome_fantasia": "X"}, db_conn)


def test_cnpj_valido_aceito(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "Clínica"}, db_conn)
    assert isinstance(pj_id, int) and pj_id > 0
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert row["cnpj"] == _CNPJ_VALIDO


# ── nome_fantasia obrigatório ─────────────────────────────────────────────────


def test_nome_fantasia_vazio_rejeitado(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="Nome fantasia"):
        svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "   "}, db_conn)


# ── criar ─────────────────────────────────────────────────────────────────────


def test_criar_retorna_pj_id(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "Clínica A"}, db_conn)
    assert repo.buscar_por_id(pj_id, 1, db_conn) is not None


def test_criar_multiplas_pjs_mesmo_usuario(db_conn):
    _seed(db_conn)
    svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "Clínica A"}, db_conn)
    svc.criar(1, {"cnpj": _CNPJ_VALIDO_2, "nome_fantasia": "Clínica B"}, db_conn)
    assert repo.contar_todas_por_usuario(1, db_conn) == 2


# ── atualizar ─────────────────────────────────────────────────────────────────


def test_atualizar_altera_campos(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "Original"}, db_conn)
    svc.atualizar(pj_id, 1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "Atualizado"}, db_conn)
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert row["nome_fantasia"] == "ATUALIZADO"


def test_atualizar_rejeita_pj_de_outro_usuario(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    with pytest.raises(ValueError):
        svc.atualizar(pj_id, 999, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "Y"}, db_conn)


# ── codigo (campo não obrigatório) ────────────────────────────────────────────


def test_criar_com_codigo_preenchido(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X", "codigo": "PJ001"}, db_conn)
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert row["codigo"] == "PJ001"


def test_criar_sem_codigo_funciona(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert row["codigo"] is None


def test_atualizar_altera_codigo(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X", "codigo": "PJ001"}, db_conn)
    svc.atualizar(pj_id, 1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X", "codigo": "PJ002"}, db_conn)
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert row["codigo"] == "PJ002"


# ── vincular ──────────────────────────────────────────────────────────────────


def test_vincular_define_pj_ativa(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    svc.vincular(pj_id, 1, db_conn)
    pj = svc.buscar_pj(1, db_conn)
    assert pj is not None
    assert pj["id"] == pj_id


def test_vincular_rejeita_pj_inativa(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    repo.desativar(pj_id, db_conn)
    db_conn.commit()
    with pytest.raises(ValueError, match="inativa"):
        svc.vincular(pj_id, 1, db_conn)


def test_vincular_rejeita_pj_de_outro_usuario(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    with pytest.raises(ValueError):
        svc.vincular(pj_id, 999, db_conn)


# ── desvincular ───────────────────────────────────────────────────────────────


def test_desvincular_zera_pj_ativa(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    svc.vincular(pj_id, 1, db_conn)
    svc.desvincular(1, db_conn)
    assert svc.buscar_pj(1, db_conn) is None


# ── excluir ───────────────────────────────────────────────────────────────────


def test_excluir_rejeita_pj_ativa(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    svc.vincular(pj_id, 1, db_conn)
    with pytest.raises(ValueError, match="Desvincule"):
        svc.excluir(pj_id, 1, db_conn)


def test_excluir_soft_deleta_pj_desvinculada(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    svc.excluir(pj_id, 1, db_conn)
    row = db_conn.execute("SELECT ativo FROM pessoas_juridicas WHERE id = ?", (pj_id,)).fetchone()
    assert row["ativo"] == 0


def test_excluir_rejeita_pj_de_outro_usuario(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    with pytest.raises(ValueError):
        svc.excluir(pj_id, 999, db_conn)


# ── listar_pjs ────────────────────────────────────────────────────────────────


def test_listar_pjs_is_ativa_correto(db_conn):
    _seed(db_conn)
    pj_a = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "Alfa"}, db_conn)
    pj_b = svc.criar(1, {"cnpj": _CNPJ_VALIDO_2, "nome_fantasia": "Beta"}, db_conn)
    svc.vincular(pj_a, 1, db_conn)
    pjs = svc.listar_pjs(1, db_conn)
    por_id = {p["id"]: p for p in pjs}
    assert por_id[pj_a]["is_ativa"] is True
    assert por_id[pj_b]["is_ativa"] is False


# ── salvar_logomarca_pj ───────────────────────────────────────────────────────


def test_salvar_logomarca_pj_mime_invalido_rejeitado(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    with pytest.raises(ValueError, match="Formato"):
        svc.salvar_logomarca_pj(pj_id, 1, _gif_minimo(), db_conn)


def test_salvar_logomarca_pj_arquivo_muito_grande_rejeitado(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    conteudo_grande = b"x" * (3 * 1024 * 1024)
    with pytest.raises(ValueError, match="grande"):
        svc.salvar_logomarca_pj(pj_id, 1, conteudo_grande, db_conn)


def test_salvar_logomarca_pj_arquivo_invalido_rejeitado(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    with pytest.raises(ValueError, match="inválido"):
        svc.salvar_logomarca_pj(pj_id, 1, b"nao_e_imagem", db_conn)


def test_salvar_logomarca_pj_persiste_caminho(db_conn, tmp_path, monkeypatch):
    _seed(db_conn)
    monkeypatch.setattr("app.services.pessoas_juridicas._pasta_uploads", lambda: tmp_path)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    nome_arquivo = svc.salvar_logomarca_pj(pj_id, 1, _png_minimo(), db_conn)
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert row["logomarca_foto"] == nome_arquivo
    assert (tmp_path / nome_arquivo).exists()
    assert nome_arquivo.endswith(".png")


# ── salvar_logomarca_pf ───────────────────────────────────────────────────────


def test_salvar_logomarca_pf_persiste_caminho(db_conn, tmp_path, monkeypatch):
    _seed(db_conn)
    monkeypatch.setattr("app.services.pessoas_juridicas._pasta_uploads", lambda: tmp_path)
    nome_arquivo = svc.salvar_logomarca_pf(1, _png_minimo(), db_conn)
    perfil = repo_identity.buscar_perfil_usuario(1, db_conn)
    assert perfil["logomarca_foto"] == nome_arquivo
    assert (tmp_path / nome_arquivo).exists()
    assert nome_arquivo.endswith(".png")


def test_salvar_logomarca_pf_mime_invalido_rejeitado(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="Formato"):
        svc.salvar_logomarca_pf(1, _gif_minimo(), db_conn)


# ── remover_logomarca_pj ──────────────────────────────────────────────────────


def test_remover_logomarca_pj_limpa_banco(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    repo.atualizar_logomarca(pj_id, "uploads/logomarcas/pj_1.png", db_conn)
    db_conn.commit()
    svc.remover_logomarca_pj(pj_id, 1, db_conn)
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert row["logomarca_foto"] is None


# ── cnpj duplicado (UNIQUE global, sem escopo por usuario_id) ────────────────


def test_criar_cnpj_duplicado_de_outro_usuario_lanca_erro_e_reverte(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Clinico2', '11111111111', 'c2@c.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (2, 'c2@c.com', 'h')")
    db_conn.commit()
    svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "Clínica A"}, db_conn)
    total_antes = db_conn.execute("SELECT COUNT(*) FROM pessoas_juridicas").fetchone()[0]
    with pytest.raises(ValueError, match="CNPJ já cadastrado"):
        svc.criar(2, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "Clínica B"}, db_conn)
    total_depois = db_conn.execute("SELECT COUNT(*) FROM pessoas_juridicas").fetchone()[0]
    assert total_depois == total_antes


def test_atualizar_cnpj_duplicado_lanca_erro(db_conn):
    _seed(db_conn)
    svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "Clínica A"}, db_conn)
    pj_b = svc.criar(1, {"cnpj": _CNPJ_VALIDO_2, "nome_fantasia": "Clínica B"}, db_conn)
    with pytest.raises(ValueError, match="CNPJ já cadastrado"):
        svc.atualizar(pj_b, 1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "Clínica B"}, db_conn)
    row = repo.buscar_por_id(pj_b, 1, db_conn)
    assert row["cnpj"] == _CNPJ_VALIDO_2


def test_vincular_confere_a_pj_ativa_dentro_da_transacao(db_conn, monkeypatch):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    sql = "UPDATE pessoas_juridicas SET ativo = 0 WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_por_id", db_conn, sql, (pj_id,))
    with pytest.raises(ValueError, match="inativa"):
        svc.vincular(pj_id, 1, db_conn)
    assert repo_identity.buscar_pj_ativa_id(1, db_conn) is None


def test_excluir_confere_o_vinculo_dentro_da_transacao(db_conn, monkeypatch):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    sql = "UPDATE usuarios SET pj_ativa_id = ? WHERE id = 1"
    outro_pedido_na_leitura(monkeypatch, svc.repo_identity, "buscar_pj_ativa_id", db_conn, sql, (pj_id,))
    with pytest.raises(ValueError, match="Desvincule"):
        svc.excluir(pj_id, 1, db_conn)
    assert db_conn.execute("SELECT ativo FROM pessoas_juridicas WHERE id = ?", (pj_id,)).fetchone()["ativo"] == 1


# ── item 1.29: o logo a apagar é o que está no banco na hora de gravar ─────────


def test_salvar_logomarca_pj_apaga_o_logo_que_esta_no_banco(db_conn, tmp_path, monkeypatch):
    _seed(db_conn)
    monkeypatch.setattr("app.services.pessoas_juridicas._pasta_uploads", lambda: tmp_path)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    for nome in ("pj_antigo.png", "pj_outro.png"):
        (tmp_path / nome).write_bytes(_png_minimo())
    db_conn.execute("UPDATE pessoas_juridicas SET logomarca_foto = 'pj_antigo.png' WHERE id = ?", (pj_id,))
    db_conn.commit()
    sql = "UPDATE pessoas_juridicas SET logomarca_foto = 'pj_outro.png' WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_por_id", db_conn, sql, (pj_id,))

    nome_arquivo = svc.salvar_logomarca_pj(pj_id, 1, _png_minimo(), db_conn)

    assert not (tmp_path / "pj_outro.png").exists()
    assert (tmp_path / "pj_antigo.png").exists()
    assert (tmp_path / nome_arquivo).exists()


def test_salvar_logomarca_pj_duas_vezes_no_mesmo_segundo_mantem_o_arquivo(db_conn, tmp_path, monkeypatch):
    _seed(db_conn)
    monkeypatch.setattr("app.services.pessoas_juridicas._pasta_uploads", lambda: tmp_path)
    monkeypatch.setattr(svc.time, "time", lambda: 1_800_000_000)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)

    svc.salvar_logomarca_pj(pj_id, 1, _png_minimo(), db_conn)
    nome_arquivo = svc.salvar_logomarca_pj(pj_id, 1, _png_minimo(), db_conn)

    assert repo.buscar_por_id(pj_id, 1, db_conn)["logomarca_foto"] == nome_arquivo
    assert (tmp_path / nome_arquivo).exists()


# ── item 1.30: logomarca removida relida dentro da transação e arquivo apagado depois do commit ──


def test_remover_logomarca_pj_usa_o_logo_lido_dentro_da_transacao(db_conn, tmp_path, monkeypatch):
    _seed(db_conn)
    monkeypatch.setattr("app.services.pessoas_juridicas._pasta_uploads", lambda: tmp_path)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    repo.atualizar_logomarca(pj_id, "pj_1_antigo.png", db_conn)
    db_conn.commit()
    (tmp_path / "pj_1_antigo.png").write_bytes(_png_minimo())
    (tmp_path / "pj_1_novo.png").write_bytes(_png_minimo())
    sql = "UPDATE pessoas_juridicas SET logomarca_foto = 'pj_1_novo.png' WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, repo, "buscar_por_id", db_conn, sql, (pj_id,))

    svc.remover_logomarca_pj(pj_id, 1, db_conn)

    antes = db_conn.execute(
        "SELECT dados_antes FROM log_auditoria WHERE entidade = 'pessoas_juridicas' AND acao = 'UPDATE'"
    ).fetchone()["dados_antes"]
    assert "pj_1_novo.png" in antes
    assert repo.buscar_por_id(pj_id, 1, db_conn)["logomarca_foto"] is None
    assert not (tmp_path / "pj_1_novo.png").exists()
    assert (tmp_path / "pj_1_antigo.png").exists()


def test_remover_logomarca_pf_apaga_o_arquivo_depois_do_commit(db_conn, tmp_path, monkeypatch):
    _seed(db_conn)
    monkeypatch.setattr("app.services.pessoas_juridicas._pasta_uploads", lambda: tmp_path)
    nome_arquivo = svc.salvar_logomarca_pf(1, _png_minimo(), db_conn)

    svc.remover_logomarca_pf(1, db_conn)

    assert repo_identity.buscar_perfil_usuario(1, db_conn)["logomarca_foto"] is None
    assert not (tmp_path / nome_arquivo).exists()


# Item 1.105 do painel Achados de Uso: o formulário não tem o país; editar mantém o gravado.
def test_atualizar_sem_pais_mantem_o_gravado(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "Original"}, db_conn)
    db_conn.execute("UPDATE pessoas_juridicas SET pais = 'Portugal' WHERE id = ?", (pj_id,))
    db_conn.commit()

    svc.atualizar(pj_id, 1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "Atualizado", "pais": None}, db_conn)

    assert repo.buscar_por_id(pj_id, 1, db_conn)["pais"] == "Portugal"


# Item 1.117 do painel Achados de Uso: estado fora da lista dá a mensagem certa, não a do CNPJ.


def test_criar_pj_estado_fora_da_lista_mensagem_certa(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="Estado inválido: XX"):
        svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X", "estado": "XX"}, db_conn)


def test_atualizar_pj_estado_fora_da_lista_mensagem_certa(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    with pytest.raises(ValueError, match="Estado inválido: XX"):
        svc.atualizar(pj_id, 1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X", "estado": "XX"}, db_conn)


# ── item 19.118: com o banco ocupado, o arquivo gravado antes da transação não fica no disco ──


def test_salvar_logomarca_pj_com_o_banco_ocupado_nao_deixa_arquivo_no_disco(db_conn, tmp_path, monkeypatch):
    _seed(db_conn)
    monkeypatch.setattr("app.services.pessoas_juridicas._pasta_uploads", lambda: tmp_path)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)

    with pytest.raises(sqlite3.OperationalError, match="database is locked"):
        svc.salvar_logomarca_pj(pj_id, 1, _png_minimo(), banco_ocupado_na_gravacao(db_conn))

    assert repo.buscar_por_id(pj_id, 1, db_conn)["logomarca_foto"] is None
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


def test_salvar_logomarca_pf_com_o_banco_ocupado_nao_deixa_arquivo_no_disco(db_conn, tmp_path, monkeypatch):
    _seed(db_conn)
    monkeypatch.setattr("app.services.pessoas_juridicas._pasta_uploads", lambda: tmp_path)

    with pytest.raises(sqlite3.OperationalError, match="database is locked"):
        svc.salvar_logomarca_pf(1, _png_minimo(), banco_ocupado_na_gravacao(db_conn))

    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


# Item 24.18: a caixa do nome, do endereço e do e-mail é regra do serviço, valha a entrada que for.


def test_criar_normaliza_nome_endereco_e_email(db_conn):
    _seed(db_conn)
    dados = {
        "cnpj": _CNPJ_VALIDO,
        "nome_fantasia": "  Clínica Sol ",
        "logradouro": "rua das flores",
        "bairro": "centro",
        "cidade": "são paulo",
        "email": "Contato@Clinica.COM",
    }
    pj_id = svc.criar(1, dados, db_conn)
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert row["nome_fantasia"] == "CLÍNICA SOL"
    assert (row["logradouro"], row["bairro"], row["cidade"]) == ("RUA DAS FLORES", "CENTRO", "SÃO PAULO")
    assert row["email"] == "contato@clinica.com"


def test_atualizar_normaliza_nome_endereco_e_email(db_conn):
    _seed(db_conn)
    pj_id = svc.criar(1, {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "X"}, db_conn)
    dados = {"cnpj": _CNPJ_VALIDO, "nome_fantasia": "nova", "cidade": "recife", "email": "A@B.COM"}
    svc.atualizar(pj_id, 1, dados, db_conn)
    row = repo.buscar_por_id(pj_id, 1, db_conn)
    assert (row["nome_fantasia"], row["cidade"], row["email"]) == ("NOVA", "RECIFE", "a@b.com")
