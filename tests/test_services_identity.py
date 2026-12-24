import sqlite3
from unittest.mock import patch

import pytest

from app.services import identity as svc
from tests.conftest import senha_hash_teste


def _inserir_usuario(conn: sqlite3.Connection, senha: str = "senha123") -> int:
    senha_hash = senha_hash_teste(senha)
    conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES ('Teste', 'teste@ex.com')")
    pessoa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (?, 'teste@ex.com', ?)",
        (pessoa_id, senha_hash),
    )
    usuario_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.commit()
    return usuario_id


class TestRedefinirSenha:
    def test_rollback_quando_marcar_requer_troca_falha(self, db_conn):
        """A-SV-001: transação de redefinir_senha deve fazer rollback em caso de falha."""
        usuario_id = _inserir_usuario(db_conn)
        db_conn.execute("UPDATE usuarios SET requer_troca_senha = 1 WHERE id = ?", (usuario_id,))
        db_conn.commit()
        senha_antes = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()[
            "senha_hash"
        ]

        with patch(
            "app.repositories.identity.marcar_requer_troca_senha",
            side_effect=RuntimeError("falha simulada"),
        ):
            with pytest.raises(RuntimeError):
                svc.redefinir_senha(usuario_id, "NovaSenha123", db_conn)

        # Após rollback, a senha original deve permanecer intacta
        senha_depois = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()[
            "senha_hash"
        ]
        assert senha_antes == senha_depois

    def test_senha_curta_levanta_value_error(self, db_conn):
        usuario_id = _inserir_usuario(db_conn)
        with pytest.raises(ValueError, match="8 caracteres"):
            svc.redefinir_senha(usuario_id, "curta", db_conn)


class TestAlterarSenha:
    def test_rollback_quando_atualizar_senha_falha(self, db_conn):
        """A-SV-002: transação de alterar_senha deve fazer rollback em caso de falha."""
        usuario_id = _inserir_usuario(db_conn, senha="SenhaAtual123")
        senha_antes = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()[
            "senha_hash"
        ]

        with patch(
            "app.repositories.identity.atualizar_senha",
            side_effect=RuntimeError("falha simulada"),
        ):
            with pytest.raises(RuntimeError):
                svc.alterar_senha(usuario_id, "SenhaAtual123", "NovaSenha456", db_conn)

        # Após rollback, a senha original deve permanecer intacta
        senha_depois = db_conn.execute("SELECT senha_hash FROM usuarios WHERE id = ?", (usuario_id,)).fetchone()[
            "senha_hash"
        ]
        assert senha_antes == senha_depois

    def test_senha_atual_incorreta_levanta_value_error(self, db_conn):
        usuario_id = _inserir_usuario(db_conn, senha="SenhaCorreta123")
        with pytest.raises(ValueError, match="incorreta"):
            svc.alterar_senha(usuario_id, "SenhaErrada999", "NovaSenha456", db_conn)

    def test_nova_senha_curta_levanta_value_error(self, db_conn):
        usuario_id = _inserir_usuario(db_conn, senha="SenhaAtual123")
        with pytest.raises(ValueError, match="8 caracteres"):
            svc.alterar_senha(usuario_id, "SenhaAtual123", "curta", db_conn)
