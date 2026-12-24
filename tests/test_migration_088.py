import re
import sqlite3
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent.parent / "app" / "migrations"
_CPF_INVALIDO = "CPF não passou na validação — importado assim mesmo; corrija no cadastro"
_CPF_CADASTRADO = "CPF já cadastrado — vinculado à pessoa existente, dados não sobrescritos"
_TELEFONE = "Telefone inválido — opt-in de WhatsApp não registrado"
_DATA = "Data inválida — use AAAA-MM-DD"
_ARQUIVO = "Arquivo não encontrado na subpasta anexos/ do pacote"


def _numero(arquivo):
    return int(re.match(r"^(\d+)_", arquivo.name).group(1))


def _migrations(ate=None, so=None):
    arquivos = sorted((f for f in MIGRATIONS_DIR.glob("*.sql") if re.match(r"^\d+_", f.name)), key=_numero)
    if so is not None:
        return [f for f in arquivos if _numero(f) == so]
    return [f for f in arquivos if ate is None or _numero(f) <= ate]


def _aplicar(conn, arquivos):
    for f in arquivos:
        conn.executescript(f.read_text(encoding="utf-8"))
    conn.commit()


# Item 24.66: as ocorrências gravadas antes perdem o dado pessoal do texto; as outras ficam como estão.
def test_migration_088_tira_o_dado_pessoal_das_ocorrencias_gravadas(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m088.db"))
    _aplicar(conn, _migrations(ate=87))
    conn.execute("INSERT INTO implantacao_lotes (modo, pacote_hash) VALUES ('executar', 'h')")
    linhas = [
        ("pessoas", "cpf", "CPF 'abc' sem dígitos — importado sem CPF", "CPF sem dígitos — importado sem CPF"),
        (
            "pessoas",
            "cpf",
            "CPF '123' não passou na validação (CPF deve conter 11 dígitos) — importado assim mesmo; "
            "corrija no cadastro",
            _CPF_INVALIDO,
        ),
        (
            "pessoas",
            None,
            "CPF 39053344705 já cadastrado — vinculado à pessoa existente (id 7), dados não sobrescritos",
            _CPF_CADASTRADO,
        ),
        ("pessoas", "data_nascimento", "Data inválida: '31/12/1990' — use AAAA-MM-DD", _DATA),
        ("pessoas", None, "Telefone '123' inválido — opt-in de WhatsApp não registrado", _TELEFONE),
        ("prontuarios", "data_atendimento", "Data inválida: '2026-13-01' — use AAAA-MM-DD", _DATA),
        (
            "agendamento_anexos",
            "arquivo_origem",
            "Arquivo 'raio.jpg' não encontrado na subpasta anexos/ do pacote",
            _ARQUIVO,
        ),
    ]
    conn.executemany(
        "INSERT INTO implantacao_ocorrencias (lote_id, entidade, linha, severidade, campo, mensagem, tipo)"
        " VALUES (1, ?, 2, 'aviso', ?, ?, ?)",
        linhas,
    )
    conn.commit()
    _aplicar(conn, _migrations(so=88))

    mensagens = [r[0] for r in conn.execute("SELECT mensagem FROM implantacao_ocorrencias ORDER BY id")]
    assert mensagens == [linha[3] for linha in linhas[:5]] + [linhas[5][2], linhas[6][2]]
