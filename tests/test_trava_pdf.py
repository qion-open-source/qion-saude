import contextlib
import subprocess
import sys
import threading

import pytest

import tests.conftest as conftest_raiz

# Item 17.36: nos testes, todo PDF do WeasyPrint é gerado um processo por vez (trava em arquivo do conftest).
_TENTAR_TRAVA = """
import os
import sys

with open(sys.argv[1], "a+b") as arquivo:
    arquivo.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(arquivo.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(arquivo.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("ocupada")
    else:
        print("livre")
"""
_SEGURAR_TRAVA = """
import os
import sys

with open(sys.argv[1], "a+b") as arquivo:
    arquivo.seek(0)
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(arquivo.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(arquivo.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    print("travada", flush=True)
    sys.stdin.readline()
"""


class _Parar(Exception):
    pass


def _outro_processo_tenta(caminho):
    resultado = subprocess.run(
        [sys.executable, "-c", _TENTAR_TRAVA, str(caminho)], capture_output=True, text=True, timeout=20, check=True
    )
    return resultado.stdout.strip()


def test_trava_bloqueia_outro_processo(tmp_path):
    caminho = tmp_path / "trava.lock"
    with conftest_raiz.trava_entre_processos(caminho):
        assert _outro_processo_tenta(caminho) == "ocupada"
    assert _outro_processo_tenta(caminho) == "livre"


def test_write_pdf_roda_dentro_da_trava(tmp_path, monkeypatch):
    import weasyprint

    caminho = tmp_path / "trava_pdf.lock"
    monkeypatch.setattr(conftest_raiz, "_CAMINHO_TRAVA_PDF", caminho)
    vistos = []

    def _render(self, *args, **kwargs):
        vistos.append(_outro_processo_tenta(caminho))
        raise _Parar

    monkeypatch.setattr(weasyprint.HTML, "render", _render)
    with pytest.raises(_Parar):
        weasyprint.HTML(string="<p>trava</p>").write_pdf()
    assert vistos == ["ocupada"]
    assert _outro_processo_tenta(caminho) == "livre"


def test_limite_com_pilha_armado_antes_de_pedir_a_trava(monkeypatch):
    import weasyprint

    ordem = []

    @contextlib.contextmanager
    def _trava(caminho):
        ordem.append("trava")
        yield

    def _render(self, *args, **kwargs):
        ordem.append("pdf")
        raise _Parar

    monkeypatch.setattr(conftest_raiz, "trava_entre_processos", _trava)
    monkeypatch.setattr(conftest_raiz.faulthandler, "dump_traceback_later", lambda *a, **k: ordem.append("limite"))
    monkeypatch.setattr(conftest_raiz.faulthandler, "cancel_dump_traceback_later", lambda: ordem.append("fim"))
    monkeypatch.setattr(weasyprint.HTML, "render", _render)
    with pytest.raises(_Parar):
        weasyprint.HTML(string="<p>ordem</p>").write_pdf()
    assert ordem == ["limite", "trava", "pdf", "fim"]
    assert conftest_raiz._LIMITE_PDF_S < 30


def test_write_pdf_anota_espera_e_tempo_do_pdf(tmp_path, monkeypatch):
    import weasyprint

    medidas = {"pdfs": 0, "maior_espera_s": 0.0, "soma_espera_s": 0.0, "maior_pdf_s": 0.0, "soma_pdf_s": 0.0}
    relogio = iter([10.0, 12.5, 13.0])

    def _render(self, *args, **kwargs):
        raise _Parar

    monkeypatch.setattr(conftest_raiz, "_MEDIDAS_PDF", medidas)
    monkeypatch.setattr(conftest_raiz, "_relogio", lambda: next(relogio))
    monkeypatch.setattr(conftest_raiz, "_CAMINHO_TRAVA_PDF", tmp_path / "trava_pdf.lock")
    monkeypatch.setattr(weasyprint.HTML, "render", _render)
    with pytest.raises(_Parar):
        weasyprint.HTML(string="<p>medidas</p>").write_pdf()
    assert medidas == {"pdfs": 1, "maior_espera_s": 2.5, "soma_espera_s": 2.5, "maior_pdf_s": 0.5, "soma_pdf_s": 0.5}


def test_medidas_gravadas_so_quando_houve_pdf(tmp_path, monkeypatch):
    gravar = conftest_raiz._gravar_medidas_pdf
    caminho = tmp_path / "medidas.txt"
    sem_pdf = {"pdfs": 0, "maior_espera_s": 0.0, "soma_espera_s": 0.0, "maior_pdf_s": 0.0, "soma_pdf_s": 0.0}
    com_pdf = {"pdfs": 3, "maior_espera_s": 2.5, "soma_espera_s": 4.0, "maior_pdf_s": 0.5, "soma_pdf_s": 1.25}
    monkeypatch.setattr(conftest_raiz, "_MEDIDAS_PDF", sem_pdf)
    gravar(caminho)
    assert not caminho.exists()
    monkeypatch.setattr(conftest_raiz, "_MEDIDAS_PDF", com_pdf)
    gravar(caminho)
    esperado = "pdfs=3 maior_espera_s=2.500 soma_espera_s=4.000 maior_pdf_s=0.500 soma_pdf_s=1.250\n"
    assert caminho.read_text(encoding="utf-8") == esperado


def test_pedido_da_trava_entra_depois_que_o_outro_processo_solta(tmp_path):
    pedir, soltar = conftest_raiz._pedir_trava, conftest_raiz._soltar_trava
    caminho = tmp_path / "trava.lock"
    entrou = threading.Event()

    def _entrar():
        with open(caminho, "a+b") as arquivo:
            pedir(arquivo)
            entrou.set()
            soltar(arquivo)

    comando = [sys.executable, "-c", _SEGURAR_TRAVA, str(caminho)]
    with subprocess.Popen(comando, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as outro:
        assert outro.stdout.readline().strip() == "travada"
        assert _outro_processo_tenta(caminho) == "ocupada"
        fio = threading.Thread(target=_entrar, daemon=True)
        fio.start()
        outro.stdin.write("solte\n")
        outro.stdin.flush()
        assert entrou.wait(timeout=20)
        fio.join(timeout=20)
    assert outro.returncode == 0
    assert _outro_processo_tenta(caminho) == "livre"
