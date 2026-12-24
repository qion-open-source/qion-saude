import threading
import time
from unittest.mock import patch


# Item 24.95: com uvicorn --workers 1, uma lista lenta não pode parar as outras telas (padroes_canonicos.md §6).
def test_lista_lenta_nao_bloqueia_navegacao_concorrente(client_autenticado):
    entrou = threading.Event()
    liberar = threading.Event()

    def _contar_lento(*args, **kwargs):
        entrou.set()
        liberar.wait(timeout=5)
        return 0

    resultado = {}

    def _listar():
        with patch("app.routers.agendamentos.repo.contar_lista", side_effect=_contar_lento):
            resultado["status"] = client_autenticado.get("/agendamentos/", follow_redirects=False).status_code

    thread_lista = threading.Thread(target=_listar)
    thread_lista.start()
    assert entrou.wait(timeout=5), "contar_lista mockado não foi chamado a tempo"

    inicio = time.perf_counter()
    resp = client_autenticado.get("/identity/configuracoes", follow_redirects=False)
    duracao = time.perf_counter() - inicio
    assert resp.status_code == 200
    assert duracao < 2.0, f"navegação levou {duracao:.2f}s — a lista lenta parou as outras telas"

    liberar.set()
    thread_lista.join(timeout=5)
    assert resultado["status"] == 200
