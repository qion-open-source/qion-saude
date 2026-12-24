import io
import sqlite3

import pytest

from app.repositories import profissional as repo
from app.services import profissional as svc
from tests.services.concorrencia import banco_ocupado_na_gravacao, outro_pedido_na_leitura


def _seed(conn):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Dr. Teste', '00000000000', 't@t.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 't@t.com', 'h')")
    conn.commit()


# ── buscar ────────────────────────────────────────────────────────────────────


def test_buscar_retorna_none_se_nao_cadastrado(db_conn):
    _seed(db_conn)
    assert svc.buscar(1, db_conn) is None


def test_buscar_retorna_dict_apos_salvar(db_conn):
    _seed(db_conn)
    svc.salvar(1, {"ocupacao": "Médico", "especialidade": "Clínica Geral", "identidade": "CRM/SP 1"}, db_conn)
    resultado = svc.buscar(1, db_conn)
    assert isinstance(resultado, dict)
    assert resultado["ocupacao"] == "Médico"


# ── salvar (criar) ────────────────────────────────────────────────────────────


def test_salvar_cria_registro_novo(db_conn):
    _seed(db_conn)
    svc.salvar(1, {"ocupacao": "Médico", "especialidade": "Clínica Geral", "identidade": "CRM/SP 1"}, db_conn)
    row = repo.buscar_por_usuario(1, db_conn)
    assert row is not None
    assert row["ocupacao"] == "Médico"
    assert row["especialidade"] == "Clínica Geral"
    assert row["identidade"] == "CRM/SP 1"


# ── salvar (obrigatoriedade dos campos) ─────────────────────────────────────────


def test_salvar_rejeita_ocupacao_ausente(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="Ocupação"):
        svc.salvar(1, {"ocupacao": "", "especialidade": "Ortopedia", "identidade": "CRM/SP 1"}, db_conn)


def test_salvar_rejeita_especialidade_apenas_espacos(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="Especialidade"):
        svc.salvar(1, {"ocupacao": "Médico", "especialidade": "   ", "identidade": "CRM/SP 1"}, db_conn)


def test_salvar_rejeita_identidade_ausente(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="Registro profissional"):
        svc.salvar(1, {"ocupacao": "Médico", "especialidade": "Ortopedia", "identidade": ""}, db_conn)


def test_salvar_rejeita_todos_ausentes(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="Ocupação, Especialidade, Registro profissional"):
        svc.salvar(1, {"ocupacao": "", "especialidade": "", "identidade": ""}, db_conn)


def test_salvar_aceita_os_tres_preenchidos(db_conn):
    _seed(db_conn)
    svc.salvar(1, {"ocupacao": "Médico", "especialidade": "Ortopedia", "identidade": "CRM/SP 1"}, db_conn)
    row = repo.buscar_por_usuario(1, db_conn)
    assert row["ocupacao"] == "Médico"
    assert row["especialidade"] == "Ortopedia"
    assert row["identidade"] == "CRM/SP 1"


def test_salvar_rejeicao_nao_persiste_nada(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError):
        svc.salvar(1, {"ocupacao": "", "especialidade": "", "identidade": ""}, db_conn)
    assert repo.buscar_por_usuario(1, db_conn) is None


# ── salvar (atualizar) ────────────────────────────────────────────────────────


def test_salvar_atualiza_registro_existente(db_conn):
    _seed(db_conn)
    svc.salvar(1, {"ocupacao": "Médico", "especialidade": "Ortopedia", "identidade": "CRM/SP 1"}, db_conn)
    svc.salvar(1, {"ocupacao": "Médico", "especialidade": "Cardiologia", "identidade": "CRM/SP 2"}, db_conn)
    row = repo.buscar_por_usuario(1, db_conn)
    assert row["especialidade"] == "Cardiologia"
    assert row["identidade"] == "CRM/SP 2"


def test_salvar_duas_vezes_nao_duplica(db_conn):
    _seed(db_conn)
    svc.salvar(1, {"ocupacao": "Médico", "especialidade": "Ortopedia", "identidade": "CRM/SP 1"}, db_conn)
    svc.salvar(1, {"ocupacao": "Fisioterapeuta", "especialidade": "Ortopedia", "identidade": "CRM/SP 1"}, db_conn)
    count = db_conn.execute("SELECT COUNT(*) FROM profissional WHERE usuario_id=1").fetchone()[0]
    assert count == 1


# ── salvar_assinatura_imagem ──────────────────────────────────────────────────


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


def test_salvar_assinatura_mime_invalido(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="Formato não suportado"):
        svc.salvar_assinatura_imagem(1, _gif_minimo(), db_conn)


def test_salvar_assinatura_imagem_invalida(db_conn):
    _seed(db_conn)
    with pytest.raises(ValueError, match="inválido"):
        svc.salvar_assinatura_imagem(1, b"nao sou imagem", db_conn)


def test_salvar_assinatura_persiste_caminho(db_conn, tmp_path, monkeypatch):
    _seed(db_conn)
    monkeypatch.setattr("app.services.profissional._pasta_uploads", lambda: tmp_path)
    nome_arquivo = svc.salvar_assinatura_imagem(1, _png_minimo(), db_conn)
    row = repo.buscar_por_usuario(1, db_conn)
    assert row["assinatura_imagem"] == nome_arquivo
    assert (tmp_path / nome_arquivo).exists()
    assert nome_arquivo.endswith(".png")


# ── remover_assinatura_imagem ─────────────────────────────────────────────────


def test_remover_assinatura_seta_null(db_conn, tmp_path, monkeypatch):
    _seed(db_conn)
    monkeypatch.setattr("app.services.profissional._pasta_uploads", lambda: tmp_path)
    svc.salvar_assinatura_imagem(1, _png_minimo(), db_conn)
    svc.remover_assinatura_imagem(1, db_conn)
    row = repo.buscar_por_usuario(1, db_conn)
    assert row["assinatura_imagem"] is None


# ── listar_elegiveis / buscar_elegiveis / verificar_elegibilidade ──────────────


def _tornar_elegivel(conn, usuario_id: int = 1):
    conn.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (?, 'CRM/SP 1')", (usuario_id,))
    conn.execute(
        "INSERT INTO usuario_horarios (usuario_id, dia_semana, hora_inicio, hora_fim) VALUES (?, 2, '08:00', '18:00')",
        (usuario_id,),
    )
    conn.commit()


def test_listar_elegiveis_omite_profissional_sem_horario(db_conn):
    _seed(db_conn)
    conn = db_conn
    conn.execute("INSERT INTO profissional (usuario_id) VALUES (1)")
    conn.commit()
    assert svc.listar_elegiveis(conn) == []


def test_listar_elegiveis_inclui_profissional_completo(db_conn):
    _seed(db_conn)
    _tornar_elegivel(db_conn)
    resultado = svc.listar_elegiveis(db_conn)
    assert len(resultado) == 1
    assert resultado[0]["usuario_id"] == 1


def test_buscar_elegiveis_respeita_criterio(db_conn):
    _seed(db_conn)
    _tornar_elegivel(db_conn)
    assert len(svc.buscar_elegiveis("Teste", db_conn)) == 1
    assert svc.buscar_elegiveis("Inexistente", db_conn) == []


def test_verificar_elegibilidade_delega_ao_repository(db_conn):
    _seed(db_conn)
    _tornar_elegivel(db_conn)
    assert svc.verificar_elegibilidade(1, db_conn) == {"tem_dados_profissionais": True, "tem_horarios": True}


# ── resolver_usuario_responsavel ────────────────────────────────────────────────


def test_resolver_usuario_responsavel_profissional_ignora_form(db_conn):
    _seed(db_conn)
    resultado = svc.resolver_usuario_responsavel(1, "profissional", "999", db_conn)
    assert resultado == 1


def test_resolver_usuario_responsavel_exigir_horarios_false_aceita_ativo_sem_horario(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO profissional (usuario_id) VALUES (1)")
    db_conn.commit()
    resultado = svc.resolver_usuario_responsavel(99, "administrador", "1", db_conn, exigir_horarios=False)
    assert resultado == 1


def test_resolver_usuario_responsavel_exigir_horarios_true_rejeita_sem_horario(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO profissional (usuario_id) VALUES (1)")
    db_conn.commit()
    with pytest.raises(ValueError, match="inválido ou inativo"):
        svc.resolver_usuario_responsavel(99, "administrador", "1", db_conn, exigir_horarios=True)


def test_resolver_usuario_responsavel_exigir_horarios_true_aceita_elegivel(db_conn):
    _seed(db_conn)
    _tornar_elegivel(db_conn)
    resultado = svc.resolver_usuario_responsavel(99, "administrador", "1", db_conn, exigir_horarios=True)
    assert resultado == 1


# ── resolver_usuario_agenda ──────────────────────────────────────────────────────


def test_resolver_usuario_agenda_nao_seleciona_inelegivel_automaticamente(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO profissional (usuario_id) VALUES (1)")
    db_conn.commit()
    resultado = svc.resolver_usuario_agenda(99, "administrador", 0, db_conn)
    assert resultado is None


def test_resolver_usuario_agenda_seleciona_unico_elegivel(db_conn):
    _seed(db_conn)
    _tornar_elegivel(db_conn)
    resultado = svc.resolver_usuario_agenda(99, "administrador", 0, db_conn)
    assert resultado == 1


def test_salvar_confere_o_cadastro_dentro_da_transacao(db_conn, monkeypatch):
    _seed(db_conn)
    sql = "INSERT INTO profissional (usuario_id, ocupacao, percentual_comissao) VALUES (?, 'Antiga', 15)"
    outro_pedido_na_leitura(monkeypatch, repo, "buscar_por_usuario", db_conn, sql, (1,))
    svc.salvar(1, {"ocupacao": "Médico", "especialidade": "Clínica Geral", "identidade": "CRM/SP 1"}, db_conn)
    linhas = db_conn.execute("SELECT ocupacao, percentual_comissao FROM profissional WHERE usuario_id = 1").fetchall()
    assert [tuple(r) for r in linhas] == [("Médico", 15)]


# ── item 1.29: a assinatura a apagar é a que está no banco na hora de gravar ───


def test_salvar_assinatura_le_a_assinatura_antiga_dentro_da_transacao(db_conn, tmp_path, monkeypatch):
    _seed(db_conn)
    monkeypatch.setattr("app.services.profissional._pasta_uploads", lambda: tmp_path)
    (tmp_path / "1_rubrica_antiga.png").write_bytes(_png_minimo())
    repo.criar({"usuario_id": 1, "assinatura_imagem": "1_rubrica_antiga.png"}, db_conn)
    db_conn.commit()
    original = svc.repo.buscar_por_usuario
    lida_fora_da_transacao = []

    def leitura(*args, **kwargs):
        lida_fora_da_transacao.append(not db_conn.in_transaction)
        return original(*args, **kwargs)

    monkeypatch.setattr(svc.repo, "buscar_por_usuario", leitura)

    nome_arquivo = svc.salvar_assinatura_imagem(1, _png_minimo(), db_conn)

    assert lida_fora_da_transacao == [False]
    assert not (tmp_path / "1_rubrica_antiga.png").exists()
    assert (tmp_path / nome_arquivo).exists()


def test_salvar_assinatura_duas_vezes_no_mesmo_segundo_mantem_o_arquivo(db_conn, tmp_path, monkeypatch):
    _seed(db_conn)
    monkeypatch.setattr("app.services.profissional._pasta_uploads", lambda: tmp_path)
    monkeypatch.setattr(svc.time, "time", lambda: 1_800_000_000)

    svc.salvar_assinatura_imagem(1, _png_minimo(), db_conn)
    nome_arquivo = svc.salvar_assinatura_imagem(1, _png_minimo(), db_conn)

    assert repo.buscar_por_usuario(1, db_conn)["assinatura_imagem"] == nome_arquivo
    assert (tmp_path / nome_arquivo).exists()


# ── item 19.118: com o banco ocupado, o arquivo gravado antes da transação não fica no disco ──


def test_salvar_assinatura_com_o_banco_ocupado_nao_deixa_arquivo_no_disco(db_conn, tmp_path, monkeypatch):
    _seed(db_conn)
    monkeypatch.setattr("app.services.profissional._pasta_uploads", lambda: tmp_path)

    with pytest.raises(sqlite3.OperationalError, match="database is locked"):
        svc.salvar_assinatura_imagem(1, _png_minimo(), banco_ocupado_na_gravacao(db_conn))

    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []
