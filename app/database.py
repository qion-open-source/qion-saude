import re
import sqlite3
import unicodedata
from pathlib import Path

from app.sync.paths_frozen import caminho_banco

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def _normalize_str(s: str | None) -> str:
    if not s:
        return ""
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii").lower()


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(caminho_banco()), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA temp_store = MEMORY")
    conn.create_function("normalize", 1, _normalize_str)
    return conn


def otimizar_banco() -> None:
    conn = get_connection()
    try:
        conn.execute("PRAGMA optimize")
    finally:
        conn.close()


def _colunas_existentes(conn: sqlite3.Connection, tabela: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({tabela})").fetchall()
    return {row[1] for row in rows}


def _so_comentarios(stmt: str) -> bool:
    return all(not line.strip() or line.strip().startswith("--") for line in stmt.splitlines())


def _dividir_statements(sql: str) -> list[str]:
    # sql.split(";") ingênuo quebra blocos compostos (CREATE TRIGGER ... BEGIN ... END;)
    # no meio, pois o corpo do trigger contém ";" internos. sqlite3.complete_statement()
    # entende BEGIN/END de trigger e strings/comentários — usado para acumular linhas até
    # fechar um statement completo.
    statements = []
    buffer = ""
    for line in sql.splitlines(keepends=True):
        buffer += line
        if buffer.strip() and sqlite3.complete_statement(buffer):
            statements.append(buffer.strip())
            buffer = ""
    if buffer.strip():
        statements.append(buffer.strip())
    return statements


def _executar_migration(conn: sqlite3.Connection, sql: str) -> None:
    # SQLite não suporta ALTER TABLE ... ADD COLUMN IF NOT EXISTS.
    # Statements que tentam adicionar coluna já existente são ignorados
    # para garantir idempotência em caso de falha parcial anterior.
    #
    # Usamos conn.execute() (não executescript) porque executescript()
    # emite COMMIT implícito antes de cada execução, tornando cada
    # statement atômico de forma independente e impossibilitando rollback
    # em caso de falha parcial da migration.
    #
    # O finally garante que PRAGMA foreign_keys seja restaurado mesmo que
    # uma migration destrutiva (que usa PRAGMA foreign_keys = OFF) falhe
    # antes de chegar ao PRAGMA foreign_keys = ON final.
    statements = _dividir_statements(sql)
    try:
        for stmt in statements:
            if _so_comentarios(stmt):
                continue
            upper = stmt.upper()
            if "ALTER TABLE" in upper and "ADD COLUMN" in upper:
                m = re.search(
                    r"ALTER\s+TABLE\s+(\w+)\s+ADD\s+COLUMN\s+(\w+)",
                    stmt,
                    re.IGNORECASE,
                )
                if m:
                    tabela, coluna = m.group(1), m.group(2)
                    if coluna.lower() in _colunas_existentes(conn, tabela):
                        continue
            try:
                cur = conn.execute(stmt)
                if upper.startswith("PRAGMA FOREIGN_KEY_CHECK"):
                    violacoes = cur.fetchall()
                    if violacoes:
                        raise sqlite3.IntegrityError(f"foreign_key_check falhou: {violacoes}")
            except sqlite3.OperationalError as exc:
                if "duplicate column name" in str(exc).lower():
                    continue
                raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def run_migrations() -> None:
    conn = get_connection()
    # WAL mode ativado uma única vez no bootstrap, não em cada conexão
    conn.execute("PRAGMA journal_mode = WAL")
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version    TEXT NOT NULL PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()

        applied = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}

        migration_files = sorted(
            [f for f in MIGRATIONS_DIR.glob("*.sql") if re.match(r"^\d+_", f.name)],
            key=lambda f: int(re.match(r"^(\d+)_", f.name).group(1)),
        )

        for migration_file in migration_files:
            version = migration_file.stem
            if version in applied:
                continue
            sql = migration_file.read_text(encoding="utf-8")
            _executar_migration(conn, sql)
            conn.execute("INSERT INTO schema_migrations (version) VALUES (?)", (version,))
            conn.commit()
            print(f"[DB] Migration aplicada: {version}")
    finally:
        conn.close()
