import sqlite3
from pathlib import Path

import bcrypt
import pytest

from app.repositories import identity as repo
from tests.conftest import criar_usuario_com_papel, senha_hash_teste


def _inserir_usuario(conn, *, email="u@test.com", senha="hash", ativo=1, cpf="00000000000"):
    conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Teste', ?, ?)",
        (cpf, email),
    )
    pessoa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, ativo) VALUES (?, ?, ?, ?)",
        (pessoa_id, email, senha, ativo),
    )
    conn.commit()
    return conn.execute("SELECT last_insert_rowid()").fetchone()[0]


# ── buscar_usuario_por_email ────────────────────────────────────────────────


def test_buscar_usuario_por_email_existente(db_conn):
    _inserir_usuario(db_conn)
    row = repo.buscar_usuario_por_email("u@test.com", db_conn)
    assert row is not None
    assert row["email"] == "u@test.com"
    assert "senha_hash" in row.keys()
    assert "nome_completo" in row.keys()


def test_buscar_usuario_por_email_case_insensitive(db_conn):
    _inserir_usuario(db_conn)
    row = repo.buscar_usuario_por_email("U@TEST.COM", db_conn)
    assert row is not None


def test_buscar_usuario_por_email_inexistente_retorna_none(db_conn):
    row = repo.buscar_usuario_por_email("naoexiste@test.com", db_conn)
    assert row is None


# ── buscar_usuario_por_pessoa_id ────────────────────────────────────────────


def test_buscar_usuario_por_pessoa_id_existente(db_conn):
    usuario_id = _inserir_usuario(db_conn)
    pessoa_id = db_conn.execute("SELECT pessoa_id FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()["pessoa_id"]
    row = repo.buscar_usuario_por_pessoa_id(pessoa_id, db_conn)
    assert row is not None
    assert row["id"] == usuario_id


def test_buscar_usuario_por_pessoa_id_inexistente_retorna_none(db_conn):
    row = repo.buscar_usuario_por_pessoa_id(999, db_conn)
    assert row is None


# ── criar_usuario_para_pessoa ────────────────────────────────────────────────


def test_criar_usuario_para_pessoa_insere_com_requer_troca_senha(db_conn):
    db_conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Pessoa X', 'px@test.com')")
    db_conn.commit()
    pessoa_id = db_conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    usuario_id = repo.criar_usuario_para_pessoa(pessoa_id, "px@test.com", "hash", "profissional", db_conn)
    row = db_conn.execute(
        "SELECT pessoa_id, email, papel, requer_troca_senha FROM usuarios WHERE id = ?", (usuario_id,)
    ).fetchone()
    assert row["pessoa_id"] == pessoa_id
    assert row["email"] == "px@test.com"
    assert row["papel"] == "profissional"
    assert row["requer_troca_senha"] == 1


# ── buscar_usuario_por_id ───────────────────────────────────────────────────


def test_buscar_usuario_por_id_existente(db_conn):
    uid = _inserir_usuario(db_conn)
    row = repo.buscar_usuario_por_id(uid, db_conn)
    assert row is not None
    assert row["id"] == uid


def test_buscar_usuario_por_id_inexistente_retorna_none(db_conn):
    row = repo.buscar_usuario_por_id(99999, db_conn)
    assert row is None


# ── criar_pessoa_e_usuario (transação atômica) ──────────────────────────────


def test_criar_pessoa_e_usuario_atomico(db_conn):
    uid = repo.criar_pessoa_e_usuario(
        cpf="11122233344",
        nome_completo="Novo Admin",
        email="admin@test.com",
        telefone="11999990000",
        senha_hash="hash_x",
        conn=db_conn,
    )
    assert isinstance(uid, int) and uid > 0
    row = repo.buscar_usuario_por_email("admin@test.com", db_conn)
    assert row["nome_completo"] == "Novo Admin"


def test_criar_pessoa_e_usuario_persiste_ambas_tabelas(db_conn):
    repo.criar_pessoa_e_usuario("11122233355", "X", "x@x.com", "", "h", db_conn)
    pessoa = db_conn.execute("SELECT id FROM pessoas WHERE email = 'x@x.com'").fetchone()
    usuario = db_conn.execute("SELECT id FROM usuarios WHERE email = 'x@x.com'").fetchone()
    assert pessoa is not None
    assert usuario is not None


# ── marcar_requer_troca_senha ───────────────────────────────────────────────


def test_marcar_requer_troca_senha_persiste(db_conn):
    uid = _inserir_usuario(db_conn)
    repo.marcar_requer_troca_senha(uid, 1, db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT requer_troca_senha FROM usuarios WHERE id=?", (uid,)).fetchone()
    assert row["requer_troca_senha"] == 1


def test_marcar_requer_troca_senha_pode_desativar(db_conn):
    uid = _inserir_usuario(db_conn)
    repo.marcar_requer_troca_senha(uid, 1, db_conn)
    repo.marcar_requer_troca_senha(uid, 0, db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT requer_troca_senha FROM usuarios WHERE id=?", (uid,)).fetchone()
    assert row["requer_troca_senha"] == 0


# ── atualizar_senha ─────────────────────────────────────────────────────────


def test_atualizar_senha_armazena_hash(db_conn):
    uid = _inserir_usuario(db_conn)
    novo_hash = senha_hash_teste("nova_senha")
    repo.atualizar_senha(uid, novo_hash, db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id=?", (uid,)).fetchone()
    assert bcrypt.checkpw(b"nova_senha", row["senha_hash"].encode())


# Item 19.181: o bloqueio do login fica em tentativas_login (item 25.5); as colunas antigas só seguem no banco.
def test_codigo_nao_usa_as_colunas_antigas_do_bloqueio():
    raiz = Path(__file__).resolve().parents[2] / "app"
    achados = [
        f"{arquivo.relative_to(raiz).as_posix()}: {termo}"
        for arquivo in sorted(raiz.rglob("*.py"))
        for termo in ("tentativas_falha", "u.bloqueado_ate", "bloqueado_ate = NULL")
        if termo in arquivo.read_text(encoding="utf-8")
    ]

    assert achados == []


# ── buscar_perfil_usuario ───────────────────────────────────────────────────


def test_buscar_perfil_usuario_retorna_campos_esperados(db_conn):
    uid = _inserir_usuario(db_conn)
    perfil = repo.buscar_perfil_usuario(uid, db_conn)
    assert perfil is not None
    for campo in ("id", "email", "pessoa_id", "nome_completo"):
        assert campo in perfil.keys()


# ── atualizar_perfil_usuario ────────────────────────────────────────────────


def test_atualizar_perfil_usuario_altera_nome(db_conn):
    uid = _inserir_usuario(db_conn)
    perfil = repo.buscar_perfil_usuario(uid, db_conn)
    repo.atualizar_perfil_usuario(
        uid,
        perfil["pessoa_id"],
        {
            "nome_completo": "NOME ATUALIZADO",
            "email": "u@test.com",
            "data_nascimento": None,
            "sexo": None,
            "telefone": None,
            "cep": None,
            "logradouro": None,
            "numero": None,
            "complemento": None,
            "bairro": None,
            "cidade": None,
            "estado": None,
        },
        db_conn,
    )
    db_conn.commit()
    perfil_novo = repo.buscar_perfil_usuario(uid, db_conn)
    assert perfil_novo["nome_completo"] == "NOME ATUALIZADO"


# ── listar_horarios / salvar_horarios ───────────────────────────────────────


def test_salvar_e_listar_horarios(db_conn):
    _inserir_usuario(db_conn, email="h@test.com")
    uid = db_conn.execute("SELECT id FROM usuarios WHERE email='h@test.com'").fetchone()["id"]
    horarios = [
        {"dia_semana": 2, "hora_inicio": "08:00", "hora_fim": "17:00", "duracao_padrao_minutos": 30, "ativo": True}
    ]
    repo.salvar_horarios(uid, horarios, db_conn)
    db_conn.commit()
    resultado = repo.listar_horarios(uid, db_conn)
    assert len(resultado) == 1
    assert resultado[0]["dia_semana"] == 2


# ── criar_convite / listar_convites_pendentes ───────────────────────────────


def test_listar_convites_pendentes_inclui_token(db_conn):
    uid = _inserir_usuario(db_conn, email="admin@test.com")
    repo.criar_convite("tok123", "convidado@test.com", "profissional", None, uid, "2099-01-01T00:00:00+00:00", db_conn)
    db_conn.commit()
    convites = repo.listar_convites_pendentes(db_conn)
    assert len(convites) == 1
    assert convites[0]["token"] == "tok123"
    assert convites[0]["email"] == "convidado@test.com"
    assert convites[0]["telefone"] is None


def test_criar_convite_grava_telefone(db_conn):
    uid = _inserir_usuario(db_conn, email="admin2@test.com")
    repo.criar_convite(
        "tok456",
        "convidado2@test.com",
        "profissional",
        "+5511999999999",
        uid,
        "2099-01-01T00:00:00+00:00",
        db_conn,
    )
    db_conn.commit()
    convites = repo.listar_convites_pendentes(db_conn)
    convite = next(c for c in convites if c["token"] == "tok456")
    assert convite["telefone"] == "+5511999999999"


def test_salvar_horarios_substitui_anteriores(db_conn):
    _inserir_usuario(db_conn, email="h2@test.com")
    uid = db_conn.execute("SELECT id FROM usuarios WHERE email='h2@test.com'").fetchone()["id"]
    repo.salvar_horarios(
        uid,
        [
            {"dia_semana": 1, "hora_inicio": "08:00", "hora_fim": "12:00", "duracao_padrao_minutos": 30, "ativo": True},
            {"dia_semana": 2, "hora_inicio": "08:00", "hora_fim": "12:00", "duracao_padrao_minutos": 30, "ativo": True},
        ],
        db_conn,
    )
    db_conn.commit()
    repo.salvar_horarios(
        uid,
        [
            {"dia_semana": 5, "hora_inicio": "09:00", "hora_fim": "18:00", "duracao_padrao_minutos": 60, "ativo": True},
        ],
        db_conn,
    )
    db_conn.commit()
    resultado = repo.listar_horarios(uid, db_conn)
    assert len(resultado) == 1
    assert resultado[0]["dia_semana"] == 5


# ── contar_usuarios_ativos ──────────────────────────────────────────────────


def test_contar_usuarios_ativos_ignora_inativo(db_conn):
    _inserir_usuario(db_conn, email="ativo1@test.com", ativo=1)
    _inserir_usuario(db_conn, email="ativo2@test.com", cpf="00000000002", ativo=1)
    _inserir_usuario(db_conn, email="inativo@test.com", cpf="00000000003", ativo=0)
    assert repo.contar_usuarios_ativos(db_conn) == 2


# ── buscar_pj_ativa_id ──────────────────────────────────────────────────────


def test_buscar_pj_ativa_id_none_quando_nao_setado(db_conn):
    uid = _inserir_usuario(db_conn)
    assert repo.buscar_pj_ativa_id(uid, db_conn) is None


def test_buscar_pj_ativa_id_none_quando_usuario_inexistente(db_conn):
    assert repo.buscar_pj_ativa_id(99999, db_conn) is None


def test_buscar_pj_ativa_id_retorna_id_setado(db_conn):
    uid = _inserir_usuario(db_conn)
    db_conn.execute(
        "INSERT INTO pessoas_juridicas (usuario_id, cnpj, nome_fantasia) VALUES (?, '11222333000181', 'PJ Teste')",
        (uid,),
    )
    pj_id = db_conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    db_conn.execute("UPDATE usuarios SET pj_ativa_id = ? WHERE id = ?", (pj_id, uid))
    db_conn.commit()
    assert repo.buscar_pj_ativa_id(uid, db_conn) == pj_id


# ── listar_horarios_ativos ──────────────────────────────────────────────────


def test_listar_horarios_ativos_exclui_inativo_e_ordena(db_conn):
    uid = _inserir_usuario(db_conn)
    repo.salvar_horarios(
        uid,
        [
            {"dia_semana": 5, "hora_inicio": "08:00", "hora_fim": "12:00", "ativo": True},
            {"dia_semana": 1, "hora_inicio": "08:00", "hora_fim": "12:00", "ativo": True},
            {"dia_semana": 1, "hora_inicio": "14:00", "hora_fim": "18:00", "ativo": False},
        ],
        db_conn,
    )
    db_conn.commit()
    ativos = repo.listar_horarios_ativos(uid, db_conn)
    assert len(ativos) == 2
    assert [(a["dia_semana"], a["hora_inicio"]) for a in ativos] == [(1, "08:00"), (5, "08:00")]


# ── contar_usuarios / listar_usuarios ───────────────────────────────────────


def _inserir_usuario_nomeado(conn, *, nome, email, cpf):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES (?, ?, ?)", (nome, cpf, email))
    pessoa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (?, ?, 'hash')",
        (pessoa_id, email),
    )
    conn.commit()


def test_contar_e_listar_usuarios_sem_filtro_retorna_todos(db_conn):
    _inserir_usuario_nomeado(db_conn, nome="João Silva", email="joao@test.com", cpf="00000000001")
    _inserir_usuario_nomeado(db_conn, nome="Maria Souza", email="maria@test.com", cpf="00000000002")
    assert repo.contar_usuarios(db_conn) == 2
    assert len(repo.listar_usuarios(db_conn)) == 2


def test_listar_usuarios_filtro_por_nome_case_acento_insensivel(db_conn):
    _inserir_usuario_nomeado(db_conn, nome="João Silva", email="joao@test.com", cpf="00000000001")
    _inserir_usuario_nomeado(db_conn, nome="Maria Souza", email="maria@test.com", cpf="00000000002")
    resultado = repo.listar_usuarios(db_conn, busca="joao")
    assert len(resultado) == 1
    assert resultado[0]["nome_completo"] == "João Silva"
    assert repo.contar_usuarios(db_conn, busca="joao") == 1


def test_listar_usuarios_filtro_por_email(db_conn):
    _inserir_usuario_nomeado(db_conn, nome="João Silva", email="joao@test.com", cpf="00000000001")
    _inserir_usuario_nomeado(db_conn, nome="Maria Souza", email="maria@test.com", cpf="00000000002")
    resultado = repo.listar_usuarios(db_conn, busca="maria@test.com")
    assert len(resultado) == 1
    assert resultado[0]["nome_completo"] == "Maria Souza"


def test_listar_usuarios_paginacao_e_ordenacao(db_conn):
    _inserir_usuario_nomeado(db_conn, nome="Carlos", email="carlos@test.com", cpf="00000000001")
    _inserir_usuario_nomeado(db_conn, nome="Ana", email="ana@test.com", cpf="00000000002")
    _inserir_usuario_nomeado(db_conn, nome="Bruno", email="bruno@test.com", cpf="00000000003")
    pagina1 = repo.listar_usuarios(db_conn, offset=0, limit=2)
    pagina2 = repo.listar_usuarios(db_conn, offset=2, limit=2)
    assert [u["nome_completo"] for u in pagina1] == ["Ana", "Bruno"]
    assert [u["nome_completo"] for u in pagina2] == ["Carlos"]


# ── buscar_usuario_com_papel_por_id ─────────────────────────────────────────


def test_buscar_usuario_com_papel_por_id_encontra(db_conn):
    uid = _inserir_usuario(db_conn)
    row = repo.buscar_usuario_com_papel_por_id(uid, db_conn)
    assert row is not None
    assert row["id"] == uid
    assert row["papel"] == "profissional"


def test_buscar_usuario_com_papel_por_id_inexistente_retorna_none(db_conn):
    assert repo.buscar_usuario_com_papel_por_id(99999, db_conn) is None


# ── ativar_usuario / desativar_usuario ──────────────────────────────────────


def test_desativar_usuario_zera_ativo(db_conn):
    uid = _inserir_usuario(db_conn, ativo=1)
    repo.desativar_usuario(uid, db_conn)
    db_conn.commit()
    row = repo.buscar_usuario_por_id(uid, db_conn)
    assert row["ativo"] == 0


def test_ativar_usuario_seta_ativo(db_conn):
    uid = _inserir_usuario(db_conn, ativo=0)
    repo.ativar_usuario(uid, db_conn)
    db_conn.commit()
    row = repo.buscar_usuario_por_id(uid, db_conn)
    assert row["ativo"] == 1


# ── transferir_administrador ────────────────────────────────────────────────


def test_transferir_administrador_promove_alvo_e_rebaixa_atual_sem_violar_unicidade(db_conn):
    atual_id = criar_usuario_com_papel(db_conn, "administrador", "admin_atual@test.com")
    alvo_id = criar_usuario_com_papel(db_conn, "profissional", "alvo@test.com")

    repo.transferir_administrador(atual_id, alvo_id, db_conn)
    db_conn.commit()

    total_admins = db_conn.execute("SELECT COUNT(*) AS n FROM usuarios WHERE papel = 'administrador'").fetchone()["n"]
    assert total_admins == 1
    novo_admin = db_conn.execute("SELECT papel FROM usuarios WHERE id = ?", (alvo_id,)).fetchone()
    antigo_admin = db_conn.execute("SELECT papel FROM usuarios WHERE id = ?", (atual_id,)).fetchone()
    assert novo_admin["papel"] == "administrador"
    assert antigo_admin["papel"] == "colaborador"


def test_transferir_administrador_atualiza_atualizado_em_dos_dois_usuarios(db_conn):
    atual_id = criar_usuario_com_papel(db_conn, "administrador", "admin_data@test.com")
    alvo_id = criar_usuario_com_papel(db_conn, "profissional", "alvo_data@test.com")
    db_conn.execute("UPDATE usuarios SET atualizado_em = '2000-01-01 00:00:00' WHERE id IN (?, ?)", (atual_id, alvo_id))
    db_conn.commit()

    repo.transferir_administrador(atual_id, alvo_id, db_conn)
    db_conn.commit()

    for usuario_id in (atual_id, alvo_id):
        row = db_conn.execute("SELECT atualizado_em FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
        assert row["atualizado_em"] != "2000-01-01 00:00:00"


def test_alterar_papel_grava_o_novo_papel(db_conn):
    usuario_id = criar_usuario_com_papel(db_conn, "profissional", "troca@test.com")

    repo.alterar_papel(usuario_id, "colaborador", db_conn)
    db_conn.commit()

    row = db_conn.execute("SELECT papel FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
    assert row["papel"] == "colaborador"


# ── atualizar_logomarca_pf ──────────────────────────────────────────────────


def test_atualizar_logomarca_pf_grava_caminho(db_conn):
    uid = _inserir_usuario(db_conn)
    repo.atualizar_logomarca_pf(uid, "uploads/logo.png", db_conn)
    db_conn.commit()
    perfil = repo.buscar_perfil_usuario(uid, db_conn)
    assert perfil["logomarca_foto"] == "uploads/logo.png"


def test_atualizar_logomarca_pf_remove_com_none(db_conn):
    uid = _inserir_usuario(db_conn)
    repo.atualizar_logomarca_pf(uid, "uploads/logo.png", db_conn)
    db_conn.commit()
    repo.atualizar_logomarca_pf(uid, None, db_conn)
    db_conn.commit()
    perfil = repo.buscar_perfil_usuario(uid, db_conn)
    assert perfil["logomarca_foto"] is None


# ── criar_pessoa_e_usuario_com_papel ────────────────────────────────────────


def test_criar_pessoa_e_usuario_com_papel_grava_papel_informado(db_conn):
    uid = repo.criar_pessoa_e_usuario_com_papel(
        cpf="22233344455",
        nome_completo="Colaborador Novo",
        email="colab@test.com",
        telefone="11988887777",
        senha_hash="hash_y",
        papel="colaborador",
        conn=db_conn,
    )
    db_conn.commit()
    row = repo.buscar_usuario_com_papel_por_id(uid, db_conn)
    assert row["papel"] == "colaborador"
    assert row["nome_completo"] == "Colaborador Novo"


# ── buscar_convite_pendente_por_email ───────────────────────────────────────


def test_buscar_convite_pendente_por_email_retorna_mais_recente(db_conn):
    uid = _inserir_usuario(db_conn, email="admin@test.com")
    expira = "2099-01-01T00:00:00+00:00"
    db_conn.execute(
        "INSERT INTO convites_usuario (token, email, papel, criado_por, expira_em, criado_em) "
        "VALUES ('tok-antigo', 'convidado@test.com', 'profissional', ?, ?, '2026-01-01T10:00:00')",
        (uid, expira),
    )
    db_conn.execute(
        "INSERT INTO convites_usuario (token, email, papel, criado_por, expira_em, criado_em) "
        "VALUES ('tok-recente', 'convidado@test.com', 'profissional', ?, ?, '2026-02-01T10:00:00')",
        (uid, expira),
    )
    db_conn.commit()
    convite = repo.buscar_convite_pendente_por_email("convidado@test.com", db_conn)
    assert convite["token"] == "tok-recente"


def test_buscar_convite_pendente_por_email_none_quando_inexistente(db_conn):
    assert repo.buscar_convite_pendente_por_email("ninguem@test.com", db_conn) is None


def test_buscar_convite_pendente_por_email_none_quando_todos_usados_ou_revogados(db_conn):
    uid = _inserir_usuario(db_conn, email="admin@test.com")
    convite_usado_id = repo.criar_convite(
        "tok-usado", "convidado@test.com", "profissional", None, uid, "2099-01-01T00:00:00+00:00", db_conn
    )
    convite_revogado_id = repo.criar_convite(
        "tok-revogado", "convidado@test.com", "profissional", None, uid, "2099-01-01T00:00:00+00:00", db_conn
    )
    db_conn.commit()
    repo.marcar_convite_usado(convite_usado_id, uid, db_conn)
    repo.revogar_convite(convite_revogado_id, db_conn)
    db_conn.commit()
    assert repo.buscar_convite_pendente_por_email("convidado@test.com", db_conn) is None


# ── buscar_convite_por_token / buscar_convite_por_id ────────────────────────


def test_buscar_convite_por_token_encontra(db_conn):
    uid = _inserir_usuario(db_conn, email="admin@test.com")
    repo.criar_convite("tok-x", "convidado@test.com", "profissional", None, uid, "2099-01-01T00:00:00+00:00", db_conn)
    db_conn.commit()
    convite = repo.buscar_convite_por_token("tok-x", db_conn)
    assert convite is not None
    assert convite["email"] == "convidado@test.com"


def test_buscar_convite_por_token_inexistente_retorna_none(db_conn):
    assert repo.buscar_convite_por_token("nao-existe", db_conn) is None


def test_buscar_convite_por_id_encontra(db_conn):
    uid = _inserir_usuario(db_conn, email="admin@test.com")
    convite_id = repo.criar_convite(
        "tok-y", "convidado@test.com", "profissional", None, uid, "2099-01-01T00:00:00+00:00", db_conn
    )
    db_conn.commit()
    convite = repo.buscar_convite_por_id(convite_id, db_conn)
    assert convite is not None
    assert convite["token"] == "tok-y"


def test_buscar_convite_por_id_inexistente_retorna_none(db_conn):
    assert repo.buscar_convite_por_id(99999, db_conn) is None


# ── marcar_convite_usado ────────────────────────────────────────────────────


def test_marcar_convite_usado_seta_usado_em_e_usuario_criado_id(db_conn):
    uid = _inserir_usuario(db_conn, email="admin@test.com")
    convite_id = repo.criar_convite(
        "tok-z", "convidado@test.com", "profissional", None, uid, "2099-01-01T00:00:00+00:00", db_conn
    )
    db_conn.commit()
    novo_uid = _inserir_usuario(db_conn, email="convidado@test.com", cpf="00000000099")
    repo.marcar_convite_usado(convite_id, novo_uid, db_conn)
    db_conn.commit()
    convite = repo.buscar_convite_por_id(convite_id, db_conn)
    assert convite["usado_em"] is not None
    assert convite["usuario_criado_id"] == novo_uid


# ── revogar_convite ──────────────────────────────────────────────────────────


def test_revogar_convite_seta_revogado_em_e_para_de_aparecer_como_pendente(db_conn):
    uid = _inserir_usuario(db_conn, email="admin@test.com")
    convite_id = repo.criar_convite(
        "tok-w", "convidado@test.com", "profissional", None, uid, "2099-01-01T00:00:00+00:00", db_conn
    )
    db_conn.commit()
    repo.revogar_convite(convite_id, db_conn)
    db_conn.commit()
    convite = repo.buscar_convite_por_id(convite_id, db_conn)
    assert convite["revogado_em"] is not None
    assert repo.buscar_convite_pendente_por_email("convidado@test.com", db_conn) is None


# ── codigos_verificacao_whatsapp (migration 066) ───────────────────────────


def _seed_codigo(db_conn, *, finalidade="recuperar_senha", token="tok-cod", expira_em="2099-01-01T00:00:00+00:00"):
    uid = _inserir_usuario(db_conn, email="codusuario@test.com", cpf="00000000077")
    codigo_id = repo.criar_codigo_verificacao(uid, finalidade, token, "hash-do-codigo", expira_em, db_conn)
    db_conn.commit()
    return uid, codigo_id


def test_criar_codigo_verificacao_persiste_e_busca_por_token(db_conn):
    uid, codigo_id = _seed_codigo(db_conn, finalidade="enviar_nova_senha", token="tok-abc")
    row = repo.buscar_codigo_verificacao_por_token("tok-abc", db_conn)
    assert row is not None
    assert row["id"] == codigo_id
    assert row["usuario_id"] == uid
    assert row["finalidade"] == "enviar_nova_senha"
    assert row["codigo_hash"] == "hash-do-codigo"
    assert row["tentativas"] == 0
    assert row["usado_em"] is None
    assert row["criado_em"] is not None


def test_buscar_codigo_verificacao_por_token_inexistente_retorna_none(db_conn):
    assert repo.buscar_codigo_verificacao_por_token("nao-existe", db_conn) is None


def test_reservar_tentativa_codigo_verificacao_soma_um_ate_o_maximo(db_conn):
    _uid, codigo_id = _seed_codigo(db_conn, token="tok-tent")
    assert repo.reservar_tentativa_codigo_verificacao(codigo_id, 2, db_conn) is True
    assert repo.reservar_tentativa_codigo_verificacao(codigo_id, 2, db_conn) is True
    assert repo.reservar_tentativa_codigo_verificacao(codigo_id, 2, db_conn) is False
    db_conn.commit()
    row = repo.buscar_codigo_verificacao_por_token("tok-tent", db_conn)
    assert row["tentativas"] == 2


def test_reservar_tentativa_codigo_verificacao_usado_nao_reserva(db_conn):
    _uid, codigo_id = _seed_codigo(db_conn, token="tok-usado")
    repo.marcar_codigo_verificacao_usado(codigo_id, db_conn)
    assert repo.reservar_tentativa_codigo_verificacao(codigo_id, 5, db_conn) is False


def test_marcar_codigo_verificacao_usado_grava_usado_em(db_conn):
    _uid, codigo_id = _seed_codigo(db_conn, token="tok-uso")
    repo.marcar_codigo_verificacao_usado(codigo_id, db_conn)
    db_conn.commit()
    row = repo.buscar_codigo_verificacao_por_token("tok-uso", db_conn)
    assert row["usado_em"] is not None


def test_criar_codigo_verificacao_token_duplicado_viola_unique(db_conn):
    _seed_codigo(db_conn, token="tok-dup")
    outro_uid = _inserir_usuario(db_conn, email="outro-cod@test.com", cpf="00000000078")
    with pytest.raises(sqlite3.IntegrityError):
        repo.criar_codigo_verificacao(
            outro_uid, "recuperar_senha", "tok-dup", "outro-hash", "2099-01-01T00:00:00+00:00", db_conn
        )


# ── buscar_id_administrador_ativo ───────────────────────────────────────────


def test_buscar_id_administrador_ativo_retorna_id_quando_existe(db_conn):
    admin_id = criar_usuario_com_papel(db_conn, "administrador", "admin-ativo@test.com")
    assert repo.buscar_id_administrador_ativo(db_conn) == admin_id


def test_buscar_id_administrador_ativo_none_quando_administrador_inativo(db_conn):
    admin_id = criar_usuario_com_papel(db_conn, "administrador", "admin-inativo@test.com")
    db_conn.execute("UPDATE usuarios SET ativo = 0 WHERE id = ?", (admin_id,))
    db_conn.commit()
    assert repo.buscar_id_administrador_ativo(db_conn) is None


def test_buscar_id_administrador_ativo_none_quando_nenhum_administrador(db_conn):
    criar_usuario_com_papel(db_conn, "profissional", "sem-admin@test.com")
    assert repo.buscar_id_administrador_ativo(db_conn) is None


# Item 19.96: versão da sessão por usuário.
def test_buscar_sessao_versao_comeca_em_zero(db_conn):
    usuario_id = _inserir_usuario(db_conn)
    assert repo.buscar_sessao_versao(usuario_id, db_conn) == 0
    assert repo.buscar_sessao_versao(usuario_id + 1, db_conn) is None


def test_incrementar_sessao_versao_soma_um(db_conn):
    usuario_id = _inserir_usuario(db_conn)
    repo.incrementar_sessao_versao(usuario_id, db_conn)
    repo.incrementar_sessao_versao(usuario_id, db_conn)
    assert repo.buscar_sessao_versao(usuario_id, db_conn) == 2


def test_atualizar_senha_soma_um_na_versao_da_sessao(db_conn):
    usuario_id = _inserir_usuario(db_conn)
    repo.atualizar_senha(usuario_id, "novo-hash", db_conn)
    linha = db_conn.execute("SELECT sessao_versao FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()
    assert linha["sessao_versao"] == 1
