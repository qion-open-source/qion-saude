import pytest

import scripts.check_backend_conformance as cbc


@pytest.fixture(autouse=True)
def _limpar_achados():
    cbc.violations.clear()
    cbc.warnings.clear()
    yield
    cbc.violations.clear()
    cbc.warnings.clear()


@pytest.fixture(autouse=True)
def _root_em_tmp_path(monkeypatch, tmp_path):
    monkeypatch.setattr(cbc, "ROOT", tmp_path)


_CABECALHO = "from app.repositories import itens as repo\n\n\n"

_FORA = (
    "def mudar(item_id, conn):\n"
    "    item = repo.buscar(item_id, conn)\n"
    "    if not item:\n"
    '        raise ValueError("Item não encontrado.")\n'
    '    conn.execute("BEGIN IMMEDIATE")\n'
    "    try:\n"
    "        repo.mudar(item_id, conn)\n"
    "        conn.commit()\n"
    "    except Exception:\n"
    "        conn.rollback()\n"
    "        raise\n"
)

_DENTRO = (
    "def mudar(item_id, conn):\n"
    "    item = repo.buscar(item_id, conn)\n"
    "    if not item:\n"
    '        raise ValueError("Item não encontrado.")\n'
    '    conn.execute("BEGIN IMMEDIATE")\n'
    "    try:\n"
    "        if not repo.buscar(item_id, conn):\n"
    '            raise ValueError("Item não encontrado.")\n'
    "        repo.mudar(item_id, conn)\n"
    "        conn.commit()\n"
    "    except Exception:\n"
    "        conn.rollback()\n"
    "        raise\n"
)


def _escrever(tmp_path, relativo, conteudo):
    p = tmp_path / relativo
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(conteudo, encoding="utf-8")


def _rodar(tmp_path, conteudo, relativo="app/services/itens.py"):
    _escrever(tmp_path, relativo, conteudo)
    cbc.check_br14()
    return [(a[0].replace("\\", "/"), a[1]) for a in cbc.violations["BR14"]]


def test_conferencia_so_de_fora_e_sinalizada(tmp_path):
    assert _rodar(tmp_path, _CABECALHO + _FORA) == [("app/services/itens.py", 6)]


def test_conferencia_repetida_dentro_passa(tmp_path):
    assert _rodar(tmp_path, _CABECALHO + _DENTRO) == []


def test_noqa_br14_na_linha_do_if_suprime(tmp_path):
    conteudo = _FORA.replace("    if not item:\n", "    if not item:  # noqa: BR14 — item nunca apagado\n")
    assert _rodar(tmp_path, _CABECALHO + conteudo) == []


def test_begin_dentro_de_if_tambem_e_visto(tmp_path):
    conteudo = _FORA.replace("def mudar(item_id, conn):", "def mudar(item_id, conn, gerencia_tx=True):").replace(
        '    conn.execute("BEGIN IMMEDIATE")\n', '    if gerencia_tx:\n        conn.execute("BEGIN IMMEDIATE")\n'
    )
    assert _rodar(tmp_path, _CABECALHO + conteudo) == [("app/services/itens.py", 6)]


def test_select_direto_conta_como_leitura(tmp_path):
    conteudo = _FORA.replace(
        "    item = repo.buscar(item_id, conn)\n",
        '    item = conn.execute("SELECT id FROM itens WHERE id = ?", (item_id,)).fetchone()\n',
    )
    assert _rodar(tmp_path, _CABECALHO + conteudo) == [("app/services/itens.py", 6)]


def test_recusa_so_no_except_nao_conta_como_de_dentro(tmp_path):
    conteudo = _FORA.replace(
        "    except Exception:\n",
        '    except sqlite3.IntegrityError:\n        conn.rollback()\n        raise ValueError("Repetido.") from None\n'
        "    except Exception:\n",
    )
    assert _rodar(tmp_path, "import sqlite3\n\n" + _CABECALHO + conteudo) == [("app/services/itens.py", 8)]


def test_conferencia_de_dentro_por_funcao_do_mesmo_arquivo_passa(tmp_path):
    ajudante = (
        "def _conferir(item_id, conn):\n"
        "    if not repo.buscar(item_id, conn):\n"
        '        raise ValueError("Item não encontrado.")\n\n\n'
    )
    conteudo = _FORA.replace(
        "        repo.mudar(item_id, conn)\n", "        _conferir(item_id, conn)\n        repo.mudar(item_id, conn)\n"
    )
    assert _rodar(tmp_path, _CABECALHO + ajudante + conteudo) == []


def test_conferencia_de_dentro_por_funcao_de_outro_servico_passa(tmp_path):
    _escrever(
        tmp_path,
        "app/services/recusas_itens.py",
        _CABECALHO + "def conferir(item_id, conn):\n"
        "    if not repo.buscar(item_id, conn):\n"
        '        raise ValueError("Item não encontrado.")\n',
    )
    conteudo = _FORA.replace(
        "        repo.mudar(item_id, conn)\n",
        "        recusas_itens.conferir(item_id, conn)\n        repo.mudar(item_id, conn)\n",
    )
    cabecalho = "from app.repositories import itens as repo\nfrom app.services import recusas_itens\n\n\n"
    assert _rodar(tmp_path, cabecalho + conteudo) == []


def test_chamada_que_so_recusa_sem_ler_nao_conta_como_de_dentro(tmp_path):
    ajudante = 'def _registrar(acao):\n    if acao not in ("A", "B"):\n        raise ValueError("Ação inválida.")\n\n\n'
    conteudo = _FORA.replace(
        "        repo.mudar(item_id, conn)\n", '        _registrar("A")\n        repo.mudar(item_id, conn)\n'
    )
    assert _rodar(tmp_path, _CABECALHO + ajudante + conteudo) == [("app/services/itens.py", 11)]


def test_conferencia_de_fora_por_chamada_solta_e_sinalizada(tmp_path):
    ajudante = (
        "def _conferir(item_id, conn):\n"
        "    if not repo.buscar(item_id, conn):\n"
        '        raise ValueError("Item não encontrado.")\n\n\n'
    )
    conteudo = (
        "def mudar(item_id, conn):\n"
        "    _conferir(item_id, conn)\n"
        '    conn.execute("BEGIN IMMEDIATE")\n'
        "    repo.mudar(item_id, conn)\n"
        "    conn.commit()\n"
    )
    assert _rodar(tmp_path, _CABECALHO + ajudante + conteudo) == [("app/services/itens.py", 10)]


def test_validacao_de_formato_antes_do_begin_nao_e_sinalizada(tmp_path):
    conteudo = (
        "def criar(nome, conn):\n"
        "    if not nome.strip():\n"
        '        raise ValueError("Nome é obrigatório.")\n'
        '    conn.execute("BEGIN IMMEDIATE")\n'
        "    repo.criar(nome, conn)\n"
        "    conn.commit()\n"
    )
    assert _rodar(tmp_path, _CABECALHO + conteudo) == []


def test_arquivo_de_app_whatsapp_tambem_e_visto(tmp_path):
    achados = _rodar(tmp_path, _CABECALHO + _FORA, relativo="app/whatsapp/itens.py")
    assert achados == [("app/whatsapp/itens.py", 6)]


def test_br14_e_vinculante_e_nao_aviso(tmp_path):
    _rodar(tmp_path, _CABECALHO + _FORA)
    assert len(cbc.violations["BR14"]) == 1
    assert cbc.warnings["BR14"] == []
