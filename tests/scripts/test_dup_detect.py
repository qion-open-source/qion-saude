from pathlib import Path

import scripts._dup_detect as dd


def _blk(path, name, lineno, body):
    return dd.Block(path=Path(path), name=name, lineno=lineno, lines=tuple(body.splitlines()))


# ── normalize_line ───────────────────────────────────────────────────────────


def test_normalize_line_colapsa_whitespace():
    assert dd.normalize_line("   a\t  b   ") == "a b"
    assert dd.normalize_line("\n") == ""


# ── dedupe_blocks ────────────────────────────────────────────────────────────


CORPO = """
    x = 1
    y = 2
    return x + y
"""


def test_dedupe_encontra_duplicata_exata_entre_2_arquivos():
    blocks = [
        _blk("a.py", "f", 10, CORPO),
        _blk("b.py", "g", 20, CORPO.replace("    ", "        ")),  # so muda indentacao
    ]
    grupos = dd.dedupe_blocks(blocks, min_lines=1)
    assert len(grupos) == 1
    assert {m.name for m in grupos[0].members} == {"f", "g"}


def test_dedupe_nao_falso_positiva_dentro_do_mesmo_arquivo():
    blocks = [
        _blk("a.py", "f", 10, CORPO),
        _blk("a.py", "f_copia", 40, CORPO),
    ]
    assert dd.dedupe_blocks(blocks, min_lines=1) == []


def test_dedupe_respeita_min_lines():
    blocks = [
        _blk("a.py", "f", 1, CORPO),
        _blk("b.py", "g", 1, CORPO),
    ]
    assert dd.dedupe_blocks(blocks, min_lines=3)  # 3 linhas nao-vazias
    assert dd.dedupe_blocks(blocks, min_lines=4) == []


def test_dedupe_blocos_diferentes_nao_agrupam():
    blocks = [
        _blk("a.py", "f", 1, CORPO),
        _blk("b.py", "g", 1, CORPO.replace("x + y", "x - y")),
    ]
    assert dd.dedupe_blocks(blocks, min_lines=1) == []


def test_dedupe_tres_arquivos_um_com_copia_interna():
    blocks = [
        _blk("a.py", "f", 1, CORPO),
        _blk("a.py", "f2", 50, CORPO),
        _blk("b.py", "g", 1, CORPO),
    ]
    grupos = dd.dedupe_blocks(blocks, min_lines=1)
    assert len(grupos) == 1
    assert len(grupos[0].members) == 3  # 2+ arquivos distintos -> inclui a copia interna de a.py


# ── find_sliding_window_duplicates ───────────────────────────────────────────


def _bloco10(marcador="linha"):
    return "\n".join(f"{marcador} {i}" for i in range(10))


def test_sliding_encontra_duplicata_entre_2_arquivos(tmp_path):
    comum = _bloco10()
    fa = tmp_path / "a.html"
    fb = tmp_path / "b.html"
    fa.write_text("cabecalho A\n" + comum + "\nrodape A\n", encoding="utf-8")
    fb.write_text("cabecalho B\n" + comum + "\nrodape B\n", encoding="utf-8")
    spans = dd.find_sliding_window_duplicates([fa, fb], min_lines=10)
    assert len(spans) == 1
    assert spans[0].length == 10
    assert spans[0].starts == (2, 2)


def test_sliding_mescla_janelas_adjacentes_num_span_unico(tmp_path):
    comum = "\n".join(f"linha {i}" for i in range(15))  # 15 linhas identicas
    fa = tmp_path / "a.html"
    fb = tmp_path / "b.html"
    fa.write_text(comum + "\nfim A\n", encoding="utf-8")
    fb.write_text("topo B\n" + comum + "\n", encoding="utf-8")
    spans = dd.find_sliding_window_duplicates([fa, fb], min_lines=10)
    assert len(spans) == 1
    assert spans[0].length == 15


def test_sliding_nao_conta_pares_dentro_do_mesmo_arquivo(tmp_path):
    comum = _bloco10()
    fa = tmp_path / "a.html"
    fa.write_text(comum + "\n---\n" + comum + "\n", encoding="utf-8")
    assert dd.find_sliding_window_duplicates([fa, fa], min_lines=10) == []


def test_sliding_ignora_janela_majoritariamente_em_branco(tmp_path):
    branco = "\n".join(["x"] + [""] * 12 + ["y"])  # 14 linhas, 12 em branco
    fa = tmp_path / "a.html"
    fb = tmp_path / "b.html"
    fa.write_text("A\n" + branco + "\n", encoding="utf-8")
    fb.write_text("B\n" + branco + "\n", encoding="utf-8")
    assert dd.find_sliding_window_duplicates([fa, fb], min_lines=10) == []


def test_sliding_abaixo_do_limiar_nao_reporta(tmp_path):
    comum = "\n".join(f"linha {i}" for i in range(9))  # so 9 linhas
    fa = tmp_path / "a.html"
    fb = tmp_path / "b.html"
    fa.write_text("cabecalho A\n" + comum + "\n", encoding="utf-8")
    fb.write_text("cabecalho B\n" + comum + "\n", encoding="utf-8")
    assert dd.find_sliding_window_duplicates([fa, fb], min_lines=10) == []
