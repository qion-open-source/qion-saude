from unittest.mock import patch

import pytest

from app.services import prontuarios as svc
from app.services import recusas
from tests.services.concorrencia import outro_pedido_na_leitura


def _setup(db) -> tuple[int, int]:
    """Insere profissional, paciente e agendamento em_atendimento. Retorna (ag_id, usuario_id=1)."""
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '00000000000', 'p@p.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@p.com', 'x')")
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '11111111111', 'q@q.com')")
    db.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db.execute(
        """
        INSERT INTO agendamentos
            (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status)
        VALUES (1, 1, '2026-12-10T09:00', '2026-12-10T09:30', 'em_atendimento')
        """
    )
    db.commit()
    ag_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    return ag_id, 1


# ── criar ─────────────────────────────────────────────────────────────────────


def test_criar_valido(db_conn):
    ag_id, uid = _setup(db_conn)
    pr_id = svc.criar(ag_id, uid, "<p>Conteúdo</p>", db_conn)
    assert isinstance(pr_id, int)
    row = db_conn.execute("SELECT agendamento_id, usuario_id FROM prontuarios WHERE id=?", (pr_id,)).fetchone()
    assert row["agendamento_id"] == ag_id
    assert row["usuario_id"] == uid


def test_criar_agendamento_nao_encontrado(db_conn):
    _setup(db_conn)
    with pytest.raises(ValueError, match="não encontrado"):
        svc.criar(9999, 1, "conteúdo", db_conn)


def test_criar_agendamento_outro_usuario(db_conn):
    ag_id, _ = _setup(db_conn)
    with pytest.raises(ValueError, match="outro profissional"):
        svc.criar(ag_id, 999, "conteúdo", db_conn)


def test_criar_status_invalido(db_conn):
    ag_id, uid = _setup(db_conn)
    db_conn.execute("UPDATE agendamentos SET status='agendado' WHERE id=?", (ag_id,))
    db_conn.commit()
    with pytest.raises(ValueError, match="durante o atendimento"):
        svc.criar(ag_id, uid, "conteúdo", db_conn)


def test_criar_conteudo_vazio_lanca_erro(db_conn):
    ag_id, uid = _setup(db_conn)
    with pytest.raises(ValueError, match="[Oo]brigatório"):
        svc.criar(ag_id, uid, "", db_conn)


def test_criar_conteudo_quill_vazio_lanca_erro(db_conn):
    ag_id, uid = _setup(db_conn)
    with pytest.raises(ValueError, match="[Oo]brigatório"):
        svc.criar(ag_id, uid, "<p><br></p>", db_conn)


def test_criar_rollback_conexao_continua(db_conn):
    """Falha no repo após BEGIN IMMEDIATE — conexão deve permanecer operacional."""
    ag_id, uid = _setup(db_conn)
    with patch("app.repositories.prontuarios.criar_prontuario", side_effect=RuntimeError("simulado")):
        with pytest.raises(RuntimeError):
            svc.criar(ag_id, uid, "conteúdo", db_conn)
    # Conexão deve poder iniciar nova transação sem "cannot start a transaction within a transaction"
    db_conn.execute("BEGIN IMMEDIATE")
    db_conn.rollback()


# ── remover ───────────────────────────────────────────────────────────────────


def _criar_prontuario(db, ag_id, uid) -> int:
    cur = db.execute(
        "INSERT INTO prontuarios (agendamento_id, paciente_id, usuario_id, conteudo, data_atendimento)"
        " VALUES (?, 1, ?, 'x', '2026-12-10')",
        (ag_id, uid),
    )
    db.commit()
    return cur.lastrowid


def test_remover_nao_encontrado(db_conn):
    _setup(db_conn)
    with pytest.raises(ValueError, match="não encontrado"):
        svc.remover(9999, 1, db_conn)


def test_remover_ja_assinado(db_conn):
    ag_id, uid = _setup(db_conn)
    pr_id = _criar_prontuario(db_conn, ag_id, uid)
    db_conn.execute("UPDATE prontuarios SET assinado=1 WHERE id=?", (pr_id,))
    db_conn.commit()
    with pytest.raises(ValueError, match="assinado"):
        svc.remover(pr_id, uid, db_conn)


def test_remover_fora_de_atendimento(db_conn):
    ag_id, uid = _setup(db_conn)
    pr_id = _criar_prontuario(db_conn, ag_id, uid)
    db_conn.execute("UPDATE agendamentos SET status='concluido' WHERE id=?", (ag_id,))
    db_conn.commit()
    with pytest.raises(ValueError, match="durante o atendimento"):
        svc.remover(pr_id, uid, db_conn)


def test_remover_rollback_conexao_continua(db_conn):
    """Falha no repo após BEGIN IMMEDIATE — conexão deve permanecer operacional."""
    ag_id, uid = _setup(db_conn)
    pr_id = _criar_prontuario(db_conn, ag_id, uid)
    with patch("app.repositories.prontuarios.remover_prontuario", side_effect=RuntimeError("simulado")):
        with pytest.raises(RuntimeError):
            svc.remover(pr_id, uid, db_conn)
    db_conn.execute("BEGIN IMMEDIATE")
    db_conn.rollback()


# ── assinar ───────────────────────────────────────────────────────────────────


def test_assinar_outro_usuario_rejeita(db_conn):
    ag_id, uid = _setup(db_conn)
    pr_id = _criar_prontuario(db_conn, ag_id, uid)
    with pytest.raises(ValueError, match="outro profissional"):
        svc.assinar(pr_id, 999, db_conn)


# ── criar_modelo / atualizar_modelo / definir_ativo_modelo ───────────────────


def test_criar_modelo_persiste(db_conn):
    svc.criar_modelo("Anamnese", "Modelo padrão", "<p>Conteúdo</p>", db_conn)
    row = db_conn.execute("SELECT titulo FROM prontuario_modelos WHERE titulo='Anamnese'").fetchone()
    assert row is not None


def test_atualizar_modelo_nao_encontrado(db_conn):
    with pytest.raises(ValueError, match="não encontrado"):
        svc.atualizar_modelo(9999, "X", "X", "X", db_conn)


def test_definir_ativo_modelo_desativa(db_conn):
    svc.criar_modelo("Título", "Desc", "HTML", db_conn)
    mod = db_conn.execute("SELECT id, ativo FROM prontuario_modelos").fetchone()
    assert mod["ativo"] == 1
    svc.definir_ativo_modelo(mod["id"], False, db_conn)
    mod2 = db_conn.execute("SELECT ativo FROM prontuario_modelos WHERE id=?", (mod["id"],)).fetchone()
    assert mod2["ativo"] == 0


# ── TC-033-05: pré-condições e integridade da conexão ────────────────────────


def test_reabrir_prontuario_inexistente_lanca_erro_e_conexao_continua(db_conn):
    _setup(db_conn)
    with pytest.raises(ValueError, match="não encontrado"):
        svc.reabrir_prontuario(9999, 1, db_conn)
    db_conn.execute("BEGIN IMMEDIATE")
    db_conn.rollback()


def test_reabrir_agendamento_nao_concluido_lanca_erro_e_conexao_continua(db_conn):
    ag_id, uid = _setup(db_conn)
    with pytest.raises(ValueError, match="conclu"):
        svc.reabrir_agendamento(ag_id, uid, "profissional", db_conn)
    db_conn.execute("BEGIN IMMEDIATE")
    db_conn.rollback()


def test_criar_modelo_titulo_vazio_lanca_erro_e_conexao_continua(db_conn):
    with pytest.raises(ValueError, match="[Tt]ítulo|[Oo]brigatório"):
        svc.criar_modelo("", "Desc", "HTML", db_conn)
    db_conn.execute("BEGIN IMMEDIATE")
    db_conn.rollback()


def test_criar_modelo_descricao_vazia_lanca_erro(db_conn):
    with pytest.raises(ValueError, match="[Dd]escrição"):
        svc.criar_modelo("Título", "", "<p>Conteúdo</p>", db_conn)


def test_criar_modelo_conteudo_vazio_lanca_erro(db_conn):
    with pytest.raises(ValueError, match="[Cc]onteúdo"):
        svc.criar_modelo("Título", "Desc", "", db_conn)


def test_criar_modelo_conteudo_quill_vazio_lanca_erro(db_conn):
    with pytest.raises(ValueError, match="[Cc]onteúdo"):
        svc.criar_modelo("Título", "Desc", "<p><br></p>", db_conn)


def test_criar_modelo_valido_persiste_com_todos_campos(db_conn):
    svc.criar_modelo("Título", "Descrição", "<p>Texto real.</p>", db_conn)
    row = db_conn.execute("SELECT titulo FROM prontuario_modelos WHERE titulo='Título'").fetchone()
    assert row is not None


def test_atualizar_modelo_descricao_vazia_lanca_erro(db_conn):
    svc.criar_modelo("Título", "Desc", "<p>Conteúdo</p>", db_conn)
    mid = db_conn.execute("SELECT id FROM prontuario_modelos").fetchone()["id"]
    with pytest.raises(ValueError, match="[Dd]escrição"):
        svc.atualizar_modelo(mid, "Título", "", "<p>Conteúdo</p>", db_conn)


def test_atualizar_modelo_conteudo_vazio_lanca_erro(db_conn):
    svc.criar_modelo("Título", "Desc", "<p>Conteúdo</p>", db_conn)
    mid = db_conn.execute("SELECT id FROM prontuario_modelos").fetchone()["id"]
    with pytest.raises(ValueError, match="[Cc]onteúdo"):
        svc.atualizar_modelo(mid, "Título", "Desc", "", db_conn)


def test_atualizar_modelo_conteudo_quill_vazio_lanca_erro(db_conn):
    svc.criar_modelo("Título", "Desc", "<p>Conteúdo</p>", db_conn)
    mid = db_conn.execute("SELECT id FROM prontuario_modelos").fetchone()["id"]
    with pytest.raises(ValueError, match="[Cc]onteúdo"):
        svc.atualizar_modelo(mid, "Título", "Desc", "<p><br></p>", db_conn)


# ── atualizar_conteudo ────────────────────────────────────────────────────────


def test_atualizar_conteudo_valido_persiste(db_conn):
    ag_id, uid = _setup(db_conn)
    pr_id = _criar_prontuario(db_conn, ag_id, uid)
    svc.atualizar_conteudo(pr_id, uid, "<p>Novo conteúdo.</p>", db_conn)
    row = db_conn.execute("SELECT conteudo FROM prontuarios WHERE id=?", (pr_id,)).fetchone()
    assert "Novo conteúdo" in row["conteudo"]


def test_atualizar_conteudo_vazio_lanca_erro(db_conn):
    ag_id, uid = _setup(db_conn)
    pr_id = _criar_prontuario(db_conn, ag_id, uid)
    with pytest.raises(ValueError, match="[Oo]brigatório"):
        svc.atualizar_conteudo(pr_id, uid, "", db_conn)


def test_atualizar_conteudo_quill_vazio_lanca_erro(db_conn):
    ag_id, uid = _setup(db_conn)
    pr_id = _criar_prontuario(db_conn, ag_id, uid)
    with pytest.raises(ValueError, match="[Oo]brigatório"):
        svc.atualizar_conteudo(pr_id, uid, "<p><br></p>", db_conn)


# ── limpeza de HTML ao gravar ─────────────────────────────────────────────────

_HTML_PERIGOSO = '<p>Texto</p><img src="x" onerror="alert(1)">'


def _conteudo_gravado(db, sql, params):
    conteudo = db.execute(sql, params).fetchone()["conteudo"]
    assert "onerror" not in conteudo
    assert "<p>Texto</p>" in conteudo


def test_criar_limpa_html_perigoso(db_conn):
    ag_id, uid = _setup(db_conn)
    pr_id = svc.criar(ag_id, uid, _HTML_PERIGOSO, db_conn)
    _conteudo_gravado(db_conn, "SELECT conteudo FROM prontuarios WHERE id=?", (pr_id,))


def test_atualizar_conteudo_limpa_html_perigoso(db_conn):
    ag_id, uid = _setup(db_conn)
    pr_id = _criar_prontuario(db_conn, ag_id, uid)
    svc.atualizar_conteudo(pr_id, uid, _HTML_PERIGOSO, db_conn)
    _conteudo_gravado(db_conn, "SELECT conteudo FROM prontuarios WHERE id=?", (pr_id,))


def test_criar_modelo_limpa_html_perigoso(db_conn):
    svc.criar_modelo("Anamnese", "Modelo padrão", _HTML_PERIGOSO, db_conn)
    _conteudo_gravado(db_conn, "SELECT conteudo FROM prontuario_modelos WHERE titulo='Anamnese'", ())


def test_atualizar_modelo_limpa_html_perigoso(db_conn):
    svc.criar_modelo("Anamnese", "Modelo padrão", "<p>Original</p>", db_conn)
    modelo_id = db_conn.execute("SELECT id FROM prontuario_modelos WHERE titulo='Anamnese'").fetchone()["id"]
    svc.atualizar_modelo(modelo_id, "Anamnese", "Modelo padrão", _HTML_PERIGOSO, db_conn)
    _conteudo_gravado(db_conn, "SELECT conteudo FROM prontuario_modelos WHERE id=?", (modelo_id,))


def test_criar_modelo_devolve_id(db_conn):
    mid = svc.criar_modelo("Anamnese X", "Desc", "<p>Texto</p>", db_conn)

    assert isinstance(mid, int)
    row = db_conn.execute("SELECT titulo FROM prontuario_modelos WHERE id = ?", (mid,)).fetchone()
    assert row["titulo"] == "Anamnese X"


def _auditorias(db_conn, entidade, entidade_id):
    return db_conn.execute(
        "SELECT COUNT(*) FROM log_auditoria WHERE entidade = ? AND entidade_id = ?", (entidade, entidade_id)
    ).fetchone()[0]


def test_criar_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    ag_id, uid = _setup(db_conn)
    outro_pedido_na_leitura(
        monkeypatch,
        svc.ag_repo,
        "buscar_agendamento_por_id",
        db_conn,
        "UPDATE agendamentos SET status = 'concluido' WHERE id = ?",
        (ag_id,),
    )
    with pytest.raises(ValueError, match="Prontuário só pode ser criado durante o atendimento"):
        svc.criar(ag_id, uid, "<p>Conteúdo</p>", db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM prontuarios").fetchone()[0] == 0


def test_atualizar_conteudo_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    ag_id, uid = _setup(db_conn)
    pr_id = svc.criar(ag_id, uid, "<p>Original</p>", db_conn)
    outro_pedido_na_leitura(
        monkeypatch, svc.repo, "buscar_por_id", db_conn, "UPDATE prontuarios SET assinado = 1 WHERE id = ?", (pr_id,)
    )
    with pytest.raises(ValueError, match="Prontuário assinado não pode ser editado"):
        svc.atualizar_conteudo(pr_id, uid, "<p>Novo</p>", db_conn)
    assert "Original" in db_conn.execute("SELECT conteudo FROM prontuarios WHERE id = ?", (pr_id,)).fetchone()[0]


def test_remover_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    ag_id, uid = _setup(db_conn)
    pr_id = svc.criar(ag_id, uid, "<p>Original</p>", db_conn)
    outro_pedido_na_leitura(
        monkeypatch, svc.repo, "buscar_por_id", db_conn, "UPDATE prontuarios SET assinado = 1 WHERE id = ?", (pr_id,)
    )
    with pytest.raises(ValueError, match="Prontuário assinado não pode ser removido"):
        svc.remover(pr_id, uid, db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM prontuarios WHERE id = ?", (pr_id,)).fetchone()[0] == 1


def test_reabrir_prontuario_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    ag_id, uid = _setup(db_conn)
    pr_id = svc.criar(ag_id, uid, "<p>Original</p>", db_conn)
    svc.assinar(pr_id, uid, db_conn)
    auditorias = _auditorias(db_conn, "prontuarios", pr_id)
    outro_pedido_na_leitura(
        monkeypatch, svc.repo, "buscar_por_id", db_conn, "UPDATE prontuarios SET assinado = 0 WHERE id = ?", (pr_id,)
    )
    with pytest.raises(ValueError, match="Prontuário não está assinado"):
        svc.reabrir_prontuario(pr_id, uid, db_conn)
    assert _auditorias(db_conn, "prontuarios", pr_id) == auditorias


def test_reabrir_agendamento_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    ag_id, uid = _setup(db_conn)
    db_conn.execute("UPDATE agendamentos SET status = 'concluido' WHERE id = ?", (ag_id,))
    db_conn.commit()
    outro_pedido_na_leitura(
        monkeypatch,
        svc.ag_repo,
        "buscar_agendamento_por_id",
        db_conn,
        "UPDATE agendamentos SET status = 'em_atendimento' WHERE id = ?",
        (ag_id,),
    )
    with pytest.raises(ValueError, match="Só é possível reabrir agendamentos com status 'concluído'"):
        svc.reabrir_agendamento(ag_id, uid, "profissional", db_conn)
    assert _auditorias(db_conn, "agendamentos", ag_id) == 0


# Item 1.127: o serviço diz o tipo da recusa (404, 403, 409); conteúdo vazio segue regra de formulário (422).
@pytest.mark.parametrize(
    ("caso", "classe"),
    [
        ("inexistente", recusas.RegistroNaoEncontradoError),
        ("outro_profissional", recusas.AcessoNegadoError),
        ("assinado", recusas.AcaoNaoPermitidaError),
        ("atendimento_encerrado", recusas.AcaoNaoPermitidaError),
    ],
)
def test_atualizar_conteudo_recusa_pelo_tipo(db_conn, caso, classe):
    ag_id, uid = _setup(db_conn)
    pr_id = svc.criar(ag_id, uid, "<p>Original</p>", db_conn)
    if caso == "assinado":
        db_conn.execute("UPDATE prontuarios SET assinado = 1 WHERE id = ?", (pr_id,))
    if caso == "atendimento_encerrado":
        db_conn.execute("UPDATE agendamentos SET status = 'concluido' WHERE id = ?", (ag_id,))
    db_conn.commit()
    alvo = 999999 if caso == "inexistente" else pr_id
    autor = 2 if caso == "outro_profissional" else uid
    with pytest.raises(ValueError) as erro:
        svc.atualizar_conteudo(alvo, autor, "<p>Novo</p>", db_conn)
    assert type(erro.value) is classe
    assert "Original" in db_conn.execute("SELECT conteudo FROM prontuarios WHERE id = ?", (pr_id,)).fetchone()[0]


def test_atualizar_conteudo_vazio_segue_valueerror_comum(db_conn):
    ag_id, uid = _setup(db_conn)
    pr_id = svc.criar(ag_id, uid, "<p>Original</p>", db_conn)
    with pytest.raises(ValueError) as erro:
        svc.atualizar_conteudo(pr_id, uid, "", db_conn)
    assert type(erro.value) is ValueError
