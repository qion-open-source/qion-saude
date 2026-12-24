import re
from pathlib import Path

_TEMPLATES = Path(__file__).resolve().parent.parent / "app" / "templates"
_COLUNAS_UTC = (
    "criado_em",
    "atualizado_em",
    "enviado_em",
    "entregue_em",
    "lido_em",
    "cancelado_em",
    "assinado_em",
    "sincronizado_em",
    "data_consentimento",
    "data_revogacao",
    "expira_em",
    "usado_em",
    "revogado_em",
    "lida_em",
    "data_hora_emissao",
    "iniciado_em",
    "limpa_em",
    "pago_em",
    "processado_em",
    "finalizado_em",
    "midia_proxima_em",
)
_FORA_DA_LISTA = {"agendado_para", "applied_at"}
_SEM_UTC_LOCAL = re.compile(r"\b(" + "|".join(_COLUNAS_UTC) + r")\b\s*\)?\s*\|\s*fmt_(dt|data)\b")
_ATRIBUICAO_UTC = re.compile(r"\b([a-z_]+)\s*=\s*(?:CURRENT_TIMESTAMP\b|datetime\('now')")


def test_coluna_utc_passa_por_utc_local_antes_de_fmt_dt_ou_fmt_data():
    achados = [
        f"{arquivo.relative_to(_TEMPLATES).as_posix()}:{numero}"
        for arquivo in sorted(_TEMPLATES.rglob("*.html"))
        for numero, linha in enumerate(arquivo.read_text(encoding="utf-8").splitlines(), 1)
        if _SEM_UTC_LOCAL.search(linha)
    ]
    assert achados == []


# Item 19.80: agendado_para é gravada em hora local; applied_at (schema_migrations) nunca aparece na tela.
def test_toda_coluna_com_padrao_current_timestamp_esta_em_colunas_utc(db_conn):
    tabelas = [linha["name"] for linha in db_conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    padrao_utc = {
        coluna["name"]
        for tabela in tabelas
        for coluna in db_conn.execute(f'PRAGMA table_info("{tabela}")')
        if "CURRENT_TIMESTAMP" in (coluna["dflt_value"] or "").upper()
    }
    assert sorted(padrao_utc - set(_COLUNAS_UTC) - _FORA_DA_LISTA) == []


# Item 19.108: coluna gravada em UTC por "= CURRENT_TIMESTAMP" ou "= datetime('now', ...)" no SQL de app/.
def test_toda_coluna_atribuida_em_utc_no_sql_de_app_esta_em_colunas_utc():
    atribuidas = {
        coluna
        for arquivo in sorted(_TEMPLATES.parent.rglob("*"))
        if arquivo.suffix in (".py", ".sql")
        for coluna in _ATRIBUICAO_UTC.findall(arquivo.read_text(encoding="utf-8"))
    }
    assert "atualizado_em" in atribuidas
    assert sorted(atribuidas - set(_COLUNAS_UTC)) == []
