import asyncio
import io
import logging
import sqlite3
import threading
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import _normalize_str
from app.dependencies import criar_cookie_sessao, get_db
from app.main import app
from app.routers import implantacao as rota_implantacao
from app.services.implantacao import autoatendimento as svc_autoatendimento
from app.services.implantacao import loader_agendamento_anexos, loader_paciente_anexos, loader_pacientes, orquestrador
from app.services.implantacao import upload as svc_upload
from tests.conftest import _run_migrations_in_memory, criar_usuario_com_papel


def _conectar(client: TestClient) -> sqlite3.Connection:
    conn = sqlite3.connect(str(client.db_path))
    conn.row_factory = sqlite3.Row
    return conn


def _zip_bytes(arquivos: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for nome, conteudo in arquivos.items():
            zf.writestr(nome, conteudo)
    return buffer.getvalue()


@pytest.fixture(autouse=True)
def _pasta_quion_isolada(tmp_path, monkeypatch):
    monkeypatch.setattr(svc_upload, "pasta_quion", lambda: tmp_path)
    return tmp_path


@pytest.fixture(autouse=True)
def _feature_habilitada(monkeypatch):
    monkeypatch.setattr(svc_autoatendimento, "habilitado", lambda conn: True)


def test_iniciar_pacote_profissional_403(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "profimpl@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.post("/implantacao/pacotes")
    assert resp.status_code == 403


def test_buscar_usuarios_colaborador_403(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "colaborador", "colabimpl@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    resp = client_autenticado.get("/implantacao/usuarios/buscar", params={"q": "ab"})
    assert resp.status_code == 403


def test_iniciar_pacote_feature_desabilitada_404(client_autenticado, monkeypatch):
    monkeypatch.setattr(svc_autoatendimento, "habilitado", lambda conn: False)
    resp = client_autenticado.post("/implantacao/pacotes")
    assert resp.status_code == 404


def test_buscar_usuarios_feature_desabilitada_404(client_autenticado, monkeypatch):
    monkeypatch.setattr(svc_autoatendimento, "habilitado", lambda conn: False)
    resp = client_autenticado.get("/implantacao/usuarios/buscar", params={"q": "ab"})
    assert resp.status_code == 404


@pytest.fixture
def client_autenticado_arquivo(tmp_path, monkeypatch):
    """Como client_autenticado, mas com um banco real em arquivo (não :memory:) — necessário
    sempre que o teste exercita uma rota que chama orquestrador.executar_pipeline_async
    (que faz backup físico via shutil.copy2 e abre sua própria conexão, fora de get_db)."""
    db_path = tmp_path / "qion_teste.db"
    pasta_dados = tmp_path / "qion_data"
    pasta_dados.mkdir()

    conn_setup = sqlite3.connect(str(db_path), check_same_thread=False)
    conn_setup.row_factory = sqlite3.Row
    conn_setup.execute("PRAGMA foreign_keys = ON")
    conn_setup.create_function("normalize", 1, _normalize_str)
    _run_migrations_in_memory(conn_setup)
    conn_setup.commit()
    usuario_id = criar_usuario_com_papel(conn_setup, "administrador", "wizard-exec@teste.com")
    conn_setup.commit()
    conn_setup.close()

    conexoes_abertas: list[sqlite3.Connection] = []

    def _get_connection():
        c = sqlite3.connect(str(db_path), check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        c.execute("PRAGMA busy_timeout = 2000")
        c.create_function("normalize", 1, _normalize_str)
        conexoes_abertas.append(c)
        return c

    def _override_get_db():
        # Sem try/finally em volta do yield: app/main.py::_conexao_para_gate() chama
        # next(override()) diretamente (fora do ciclo normal de resolução de dependências do
        # FastAPI) para checar o gate de manutenção a cada request mutante. Um finally ligado ao
        # yield fecharia a conexão prematuramente — o gerador temporário criado por essa chamada
        # fica sem referência assim que next() retorna, e o GC do CPython dispara GeneratorExit
        # nesse instante, antes do handler real usar a conexão. Todas as conexões abertas são
        # fechadas no teardown desta fixture, abaixo.
        yield _get_connection()

    monkeypatch.setattr(orquestrador, "get_connection", _get_connection)
    monkeypatch.setattr(orquestrador, "caminho_banco", lambda: db_path)
    monkeypatch.setattr(orquestrador, "pasta_quion", lambda: pasta_dados)
    monkeypatch.setattr(loader_agendamento_anexos, "pasta_quion", lambda: pasta_dados)
    monkeypatch.setattr(loader_paciente_anexos, "pasta_quion", lambda: pasta_dados)
    monkeypatch.setattr(svc_upload, "pasta_quion", lambda: pasta_dados)

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
        c.cookies.set("qion_session", criar_cookie_sessao(usuario_id))
        c.db_path = db_path
        c.usuario_id = usuario_id
        yield c
    app.dependency_overrides.clear()
    for conn in conexoes_abertas:
        try:
            conn.close()
        except sqlite3.ProgrammingError:
            pass


def test_client_autenticado_arquivo_inicializa_e_autentica(client_autenticado_arquivo):
    resp = client_autenticado_arquivo.post("/implantacao/pacotes")
    assert resp.status_code == 201


@pytest.fixture
def client_anonimo_impl(db_conn):
    def override_get_db():
        yield db_conn

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, raise_server_exceptions=False, follow_redirects=False) as c:
        yield c
    app.dependency_overrides.clear()


def test_iniciar_pacote_retorna_uuid(client_autenticado):
    resp = client_autenticado.post("/implantacao/pacotes")
    assert resp.status_code == 201
    assert len(resp.json()["uuid"]) == 32


def test_enviar_chunk_sequencial_retorna_200(client_autenticado):
    uuid = client_autenticado.post("/implantacao/pacotes").json()["uuid"]
    resp = client_autenticado.post(
        f"/implantacao/pacotes/{uuid}/chunks/0",
        files={"arquivo": ("chunk", b"conteudo", "application/octet-stream")},
    )
    assert resp.status_code == 200
    assert resp.json() == {"numero": 0, "recebido": True}


def test_enviar_chunk_fora_de_ordem_retorna_409(client_autenticado):
    uuid = client_autenticado.post("/implantacao/pacotes").json()["uuid"]
    resp = client_autenticado.post(
        f"/implantacao/pacotes/{uuid}/chunks/3",
        files={"arquivo": ("chunk", b"conteudo", "application/octet-stream")},
    )
    assert resp.status_code == 409


def test_enviar_chunk_muito_grande_retorna_413(client_autenticado):
    uuid = client_autenticado.post("/implantacao/pacotes").json()["uuid"]
    conteudo = b"x" * (svc_upload.TAMANHO_MAXIMO_CHUNK + 1)
    resp = client_autenticado.post(
        f"/implantacao/pacotes/{uuid}/chunks/0",
        files={"arquivo": ("chunk", conteudo, "application/octet-stream")},
    )
    assert resp.status_code == 413


def test_enviar_chunk_pacote_desconhecido_retorna_404(client_autenticado):
    resp = client_autenticado.post(
        "/implantacao/pacotes/uuid-inventado/chunks/0",
        files={"arquivo": ("chunk", b"conteudo", "application/octet-stream")},
    )
    assert resp.status_code == 404


def test_status_pacote_retorna_proximo_numero_esperado(client_autenticado):
    uuid = client_autenticado.post("/implantacao/pacotes").json()["uuid"]
    client_autenticado.post(
        f"/implantacao/pacotes/{uuid}/chunks/0",
        files={"arquivo": ("chunk", b"conteudo", "application/octet-stream")},
    )
    resp = client_autenticado.get(f"/implantacao/pacotes/{uuid}/status")
    assert resp.status_code == 200
    assert resp.json() == {"uuid": uuid, "proximo_numero_esperado": 1}


def test_iniciar_pacote_sem_sessao_bloqueado(client_anonimo_impl):
    resp = client_anonimo_impl.post("/implantacao/pacotes")
    assert resp.status_code in (302, 307)


def test_tela_envio_mostra_formulario_com_tamanho_da_parte(client_autenticado):
    resp = client_autenticado.get("/implantacao/pacotes")
    assert resp.status_code == 200
    assert 'id="envio-pacote"' in resp.text
    assert f'data-tamanho-parte="{svc_upload.TAMANHO_MAXIMO_CHUNK}"' in resp.text
    assert "/static/js/pages/implantacao-envio.js?v=" in resp.text


def test_tela_envio_profissional_403(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-envio@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    assert client_autenticado.get("/implantacao/pacotes").status_code == 403


def test_tela_envio_sem_sessao_bloqueado(client_anonimo_impl):
    resp = client_anonimo_impl.get("/implantacao/pacotes")
    assert resp.status_code in (302, 307)


def test_finalizar_arquivo_que_nao_e_zip_retorna_400(client_autenticado):
    uuid = client_autenticado.post("/implantacao/pacotes").json()["uuid"]
    client_autenticado.post(
        f"/implantacao/pacotes/{uuid}/chunks/0",
        files={"arquivo": ("chunk", b"isto nao e um zip", "application/octet-stream")},
    )
    resp = client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")
    assert resp.status_code == 400
    assert ".zip" in resp.json()["detail"]


def test_finalizar_pacote_extrai_e_retorna_200(client_autenticado):
    uuid = client_autenticado.post("/implantacao/pacotes").json()["uuid"]
    zip_bytes = _zip_bytes({"ok.txt": b"conteudo"})
    client_autenticado.post(
        f"/implantacao/pacotes/{uuid}/chunks/0",
        files={"arquivo": ("chunk", zip_bytes, "application/octet-stream")},
    )
    resp = client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")
    assert resp.status_code == 200
    data = resp.json()
    assert data == {"uuid": uuid, "status": "extraido", "pasta": data["pasta"]}
    assert data["pasta"]


def test_finalizar_pacote_vazio_retorna_400(client_autenticado):
    uuid = client_autenticado.post("/implantacao/pacotes").json()["uuid"]
    resp = client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")
    assert resp.status_code == 400


def test_finalizar_pacote_zip_slip_retorna_400(client_autenticado):
    uuid = client_autenticado.post("/implantacao/pacotes").json()["uuid"]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("../evil.txt", b"malicioso")
    client_autenticado.post(
        f"/implantacao/pacotes/{uuid}/chunks/0",
        files={"arquivo": ("chunk", buffer.getvalue(), "application/octet-stream")},
    )
    resp = client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")
    assert resp.status_code == 400


def test_finalizar_pacote_desconhecido_retorna_404(client_autenticado):
    resp = client_autenticado.post("/implantacao/pacotes/uuid-inventado/finalizar")
    assert resp.status_code == 404


def test_buscar_usuarios_retorna_resultados_html(client_autenticado, db_conn_com_dados):
    from tests.conftest import criar_usuario_com_papel

    criar_usuario_com_papel(db_conn_com_dados, "profissional", "helena@teste.com")
    resp = client_autenticado.get("/implantacao/usuarios/buscar", params={"q": "helena"})
    assert resp.status_code == 200
    assert "Usuario profissional" in resp.text


def test_buscar_usuarios_termo_curto_retorna_vazio(client_autenticado):
    resp = client_autenticado.get("/implantacao/usuarios/buscar", params={"q": "a"})
    assert resp.status_code == 200
    assert "dropdown-item" not in resp.text


def test_buscar_usuarios_sem_sessao_bloqueado(client_anonimo_impl):
    resp = client_anonimo_impl.get("/implantacao/usuarios/buscar", params={"q": "ab"})
    assert resp.status_code in (302, 307)


def _enviar_zip_em_chunks(client, uuid: str, conteudo_zip: bytes, tamanho_chunk: int = 4096) -> None:
    for numero, inicio in enumerate(range(0, len(conteudo_zip), tamanho_chunk)):
        client.post(
            f"/implantacao/pacotes/{uuid}/chunks/{numero}",
            files={"arquivo": ("chunk", conteudo_zip[inicio : inicio + tamanho_chunk], "application/octet-stream")},
        )


def _pacote_10_arquivos(usuario_id_legado: str = "") -> dict[str, bytes]:
    return {
        "01_pessoas.csv": (
            b"id_legado;cpf;nome_completo;data_nascimento;sexo;email;telefone;"
            b"cep;logradouro;numero;complemento;bairro;cidade;estado\n"
            b"1;74682489070;Fulano de Tal;1990-01-01;M;fulano@x.com;;;;;;;;\n"
        ),
        "02_pacientes.csv": b"id_legado;pessoa_id_legado;codigo_legado;observacoes\n1;1;COD-1;\n",
        "03_servicos.csv": b"codigo;descricao\nCONS01;Consulta\n",
        "04_agendamentos.csv": (
            b"id_legado;usuario_id_legado;paciente_id_legado;data_hora_inicio;data_hora_fim;"
            b"observacoes;status;operadora_id_legado\n"
            + (
                f"1;{usuario_id_legado};1;2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido;\n".encode()
                if usuario_id_legado
                else b""
            )
        ),
        "05_agendamento_servicos.csv": (b"agendamento_id_legado;servico_codigo;quantidade;valor_unitario\n"),
        "06_agendamento_anexos.csv": b"agendamento_id_legado;arquivo_origem;nome_original\n",
        "07_prontuarios.csv": (
            b"id_legado;agendamento_id_legado;paciente_id_legado;conteudo;data_atendimento;hora_inicio;hora_fim\n"
        ),
        "08_documentos.csv": (
            b"id_legado;usuario_id_legado;pessoa_id_legado;titulo;tipos_compativeis;conteudo;data_hora_emissao\n"
        ),
        "09_operadoras.csv": b"id_legado;nome\n",
        "10_paciente_anexos.csv": (
            b"paciente_id_legado;usuario_id_legado;data_aquisicao;arquivo_origem;nome_original\n"
        ),
    }


def test_tela_mapeamento_lista_usuarios_legados_extraidos(client_autenticado):
    uuid = client_autenticado.post("/implantacao/pacotes").json()["uuid"]
    zip_bytes = _zip_bytes(_pacote_10_arquivos(usuario_id_legado="LEG-1"))
    _enviar_zip_em_chunks(client_autenticado, uuid, zip_bytes)
    client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")

    resp = client_autenticado.get(f"/implantacao/pacotes/{uuid}/mapeamento")
    assert resp.status_code == 200
    assert "LEG-1" in resp.text
    assert "1 registro(s)" in resp.text
    assert "04_agendamentos.csv (1)" in resp.text


def test_tela_mapeamento_aceita_campo_grande_em_documentos(client_autenticado):
    uuid = client_autenticado.post("/implantacao/pacotes").json()["uuid"]
    arquivos = _pacote_10_arquivos(usuario_id_legado="LEG-1")
    arquivos["08_documentos.csv"] += f"1;LEG-1;1;Atestado;atestado;{'x' * 200_000};2020-01-01 10:00:00\n".encode()
    _enviar_zip_em_chunks(client_autenticado, uuid, _zip_bytes(arquivos))
    client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")

    resp = client_autenticado.get(f"/implantacao/pacotes/{uuid}/mapeamento")
    assert resp.status_code == 200
    assert "LEG-1" in resp.text


def test_tela_mapeamento_pacote_sem_usuarios_legados(client_autenticado):
    uuid = client_autenticado.post("/implantacao/pacotes").json()["uuid"]
    zip_bytes = _zip_bytes(_pacote_10_arquivos())
    _enviar_zip_em_chunks(client_autenticado, uuid, zip_bytes)
    client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")

    resp = client_autenticado.get(f"/implantacao/pacotes/{uuid}/mapeamento")
    assert resp.status_code == 200
    assert "Nenhum usuário legado encontrado" in resp.text


def test_tela_mapeamento_pacote_desconhecido_retorna_404(client_autenticado):
    resp = client_autenticado.get("/implantacao/pacotes/uuid-inventado/mapeamento")
    assert resp.status_code == 404


def test_tela_mapeamento_sem_sessao_bloqueado(client_anonimo_impl):
    resp = client_anonimo_impl.get("/implantacao/pacotes/uuid-inventado/mapeamento")
    assert resp.status_code in (302, 307)


def test_confirmar_mapeamento_gera_csv_e_completa_pacote(client_autenticado_arquivo):
    conn = _conectar(client_autenticado_arquivo)
    usuario_qion_id = criar_usuario_com_papel(conn, "profissional", "wizard@teste.com")
    conn.close()

    uuid = client_autenticado_arquivo.post("/implantacao/pacotes").json()["uuid"]
    zip_bytes = _zip_bytes(_pacote_10_arquivos(usuario_id_legado="LEG-1"))
    _enviar_zip_em_chunks(client_autenticado_arquivo, uuid, zip_bytes)
    resp_finalizar = client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/finalizar")
    pasta_extraida = resp_finalizar.json()["pasta"]

    resp = client_autenticado_arquivo.post(
        f"/implantacao/pacotes/{uuid}/mapeamento",
        data={"origem": "Base de teste", "legado": ["LEG-1"], "usuario_id_qion": [str(usuario_qion_id)]},
    )
    assert resp.status_code == 303

    caminho_csv = f"{pasta_extraida}/00_profissionais.csv"
    with open(caminho_csv, encoding="utf-8") as f:
        conteudo = f.read()
    assert conteudo == f"usuario_id_legado;usuario_id_qion\nLEG-1;{usuario_qion_id}\n"

    from app.services.implantacao import pacote

    pacote.validar_estrutura(Path(pasta_extraida))


def _pacote_com_dois_legados(client: TestClient) -> tuple[str, Path]:
    uuid = client.post("/implantacao/pacotes").json()["uuid"]
    arquivos = _pacote_10_arquivos(usuario_id_legado="LEG-1")
    arquivos["08_documentos.csv"] += b"1;LEG-2;1;Atestado;atestado;Texto;2020-01-01 10:00:00\n"
    _enviar_zip_em_chunks(client, uuid, _zip_bytes(arquivos))
    pasta_extraida = Path(client.post(f"/implantacao/pacotes/{uuid}/finalizar").json()["pasta"])
    return uuid, pasta_extraida


# Item 1.114: usuário faltando volta à tela com as escolhas e os nomes digitados, não à página de erro.
def test_confirmar_mapeamento_usuario_nao_selecionado_volta_a_tela_com_as_escolhas(client_autenticado):
    uuid, pasta_extraida = _pacote_com_dois_legados(client_autenticado)

    resp = client_autenticado.post(
        f"/implantacao/pacotes/{uuid}/mapeamento",
        data={
            "origem": "Base de teste",
            "legado": ["LEG-1", "LEG-2"],
            "usuario_id_qion": ["7", ""],
            "q": ["Maria Escolhida", "Jo"],
        },
    )
    assert resp.status_code == 422
    assert "Selecione um usuário" in resp.text
    assert "LEG-2" in resp.text
    assert 'name="usuario_id_qion" id="mapeamento-usuario-id-0" value="7"' in resp.text
    assert 'name="usuario_id_qion" id="mapeamento-usuario-id-1" value=""' in resp.text
    assert 'value="Maria Escolhida"' in resp.text
    assert 'value="Jo"' in resp.text
    assert not (pasta_extraida / "00_profissionais.csv").exists()


def test_confirmar_mapeamento_valor_nao_numerico_volta_a_tela_sem_o_valor(client_autenticado):
    uuid, pasta_extraida = _pacote_com_dois_legados(client_autenticado)

    resp = client_autenticado.post(
        f"/implantacao/pacotes/{uuid}/mapeamento",
        data={
            "origem": "Base de teste",
            "legado": ["LEG-1", "LEG-2"],
            "usuario_id_qion": ["abc", "8"],
            "q": ["Texto solto", "Outro nome"],
        },
    )
    assert resp.status_code == 422
    assert 'name="usuario_id_qion" id="mapeamento-usuario-id-0" value=""' in resp.text
    assert 'name="usuario_id_qion" id="mapeamento-usuario-id-1" value="8"' in resp.text
    assert 'value="Texto solto"' in resp.text
    assert not (pasta_extraida / "00_profissionais.csv").exists()


def test_confirmar_mapeamento_pacote_desconhecido_retorna_404(client_autenticado):
    resp = client_autenticado.post(
        "/implantacao/pacotes/uuid-inventado/mapeamento",
        data={"origem": "Base de teste", "legado": ["LEG-1"], "usuario_id_qion": ["1"]},
    )
    assert resp.status_code == 404


def test_confirmar_mapeamento_sem_sessao_bloqueado(client_anonimo_impl):
    resp = client_anonimo_impl.post(
        "/implantacao/pacotes/uuid-inventado/mapeamento",
        data={"origem": "Base de teste", "legado": ["LEG-1"], "usuario_id_qion": ["1"]},
    )
    assert resp.status_code in (302, 307)


def _completar_mapeamento(client: TestClient, usuario_id_legado: str = "LEG-1"):
    conn = _conectar(client)
    usuario_qion_id = criar_usuario_com_papel(conn, "profissional", f"prof-{usuario_id_legado}@teste.com")
    conn.close()

    uuid = client.post("/implantacao/pacotes").json()["uuid"]
    zip_bytes = _zip_bytes(_pacote_10_arquivos(usuario_id_legado=usuario_id_legado))
    _enviar_zip_em_chunks(client, uuid, zip_bytes)
    client.post(f"/implantacao/pacotes/{uuid}/finalizar")
    resp = client.post(
        f"/implantacao/pacotes/{uuid}/mapeamento",
        data={"origem": "Base de teste", "legado": [usuario_id_legado], "usuario_id_qion": [str(usuario_qion_id)]},
    )
    return uuid, resp


def test_confirmar_mapeamento_redireciona_para_diagnostico_apos_dry_run(client_autenticado_arquivo):
    conn = _conectar(client_autenticado_arquivo)
    pessoas_antes = conn.execute("SELECT COUNT(*) FROM pessoas").fetchone()[0]
    conn.close()

    uuid, resp = _completar_mapeamento(client_autenticado_arquivo)
    assert resp.status_code == 303
    location = resp.headers["location"]
    assert location.startswith(f"/implantacao/pacotes/{uuid}/diagnostico/")
    lote_id = int(location.rsplit("/", 1)[-1])

    conn = _conectar(client_autenticado_arquivo)
    lote = conn.execute("SELECT modo, status FROM implantacao_lotes WHERE id = ?", (lote_id,)).fetchone()
    assert lote["modo"] == "dry_run"
    assert lote["status"] == "concluido"
    assert conn.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 0
    # +1: só o profissional criado por _completar_mapeamento (dry-run nunca grava o
    # "Fulano de Tal" de 01_pessoas.csv — sempre roda dentro de uma transação revertida).
    assert conn.execute("SELECT COUNT(*) FROM pessoas").fetchone()[0] == pessoas_antes + 1
    conn.close()


def test_tela_diagnostico_mostra_zero_erros_para_pacote_valido(client_autenticado_arquivo):
    uuid, resp = _completar_mapeamento(client_autenticado_arquivo)
    location = resp.headers["location"]

    diag = client_autenticado_arquivo.get(location)
    assert diag.status_code == 200
    assert "badge-danger" not in diag.text
    assert 'Erros: <strong class="text-default">0</strong>' in diag.text
    assert 'Avisos: <strong class="text-default">1</strong>' in diag.text
    assert "Telefone ausente" in diag.text


def test_tela_diagnostico_mostra_contagens_e_totais_de_whatsapp(client_autenticado_arquivo):
    _, resp = _completar_mapeamento(client_autenticado_arquivo)

    diag = client_autenticado_arquivo.get(resp.headers["location"])

    assert diag.status_code == 200
    assert "O que a migração vai gravar" in diag.text
    assert "Pessoas (01)" in diag.text
    assert 'Novos: <strong class="text-default">1</strong>' in diag.text
    assert "0 mensagem(ns)" in diag.text
    assert "0 opt-in(s)" in diag.text


def _lote_com_erro(client):
    conn = _conectar(client)
    usuario_qion_id = criar_usuario_com_papel(conn, "profissional", "prof-diag-erro@teste.com")
    conn.close()

    uuid = client.post("/implantacao/pacotes").json()["uuid"]
    _enviar_zip_em_chunks(client, uuid, _zip_bytes(_pacote_com_erro()))
    client.post(f"/implantacao/pacotes/{uuid}/finalizar")
    resp = client.post(
        f"/implantacao/pacotes/{uuid}/mapeamento",
        data={"origem": "Base de teste", "legado": ["LEG-1"], "usuario_id_qion": [str(usuario_qion_id)]},
    )
    return uuid, int(resp.headers["location"].rsplit("/", 1)[-1])


def test_tela_diagnostico_agrupa_ocorrencias_e_oferece_csv(client_autenticado_arquivo):
    uuid, lote_id = _lote_com_erro(client_autenticado_arquivo)

    diag = client_autenticado_arquivo.get(f"/implantacao/pacotes/{uuid}/diagnostico/{lote_id}")

    assert diag.status_code == 200
    assert "Agendamentos (04)" in diag.text
    assert "badge-danger" in diag.text
    assert "<th>Ocorrência</th>" in diag.text
    assert f"/implantacao/pacotes/{uuid}/diagnostico/{lote_id}/ocorrencias.csv" in diag.text


def test_exportar_ocorrencias_csv_devolve_arquivo(client_autenticado_arquivo):
    uuid, lote_id = _lote_com_erro(client_autenticado_arquivo)

    resp = client_autenticado_arquivo.get(f"/implantacao/pacotes/{uuid}/diagnostico/{lote_id}/ocorrencias.csv")

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert f"ocorrencias_lote_{lote_id}.csv" in resp.headers["content-disposition"]
    assert resp.headers.get("cache-control") == "private, no-store"
    assert "LEG-BAD" not in resp.text
    assert resp.text.split("\r\n")[0].endswith("entidade;linha;severidade;campo;tipo")


def test_exportar_ocorrencias_csv_lote_inexistente_retorna_404(client_autenticado_arquivo):
    resp = client_autenticado_arquivo.get("/implantacao/pacotes/uuid-inventado/diagnostico/999999/ocorrencias.csv")
    assert resp.status_code == 404


def test_exportar_ocorrencias_csv_sem_sessao_bloqueado(client_anonimo_impl):
    resp = client_anonimo_impl.get("/implantacao/pacotes/uuid-inventado/diagnostico/1/ocorrencias.csv")
    assert resp.status_code in (302, 307)


def test_tela_diagnostico_lote_inexistente_retorna_404(client_autenticado_arquivo):
    resp = client_autenticado_arquivo.get("/implantacao/pacotes/uuid-inventado/diagnostico/999999")
    assert resp.status_code == 404


def test_tela_diagnostico_sem_sessao_bloqueado(client_anonimo_impl):
    resp = client_anonimo_impl.get("/implantacao/pacotes/uuid-inventado/diagnostico/1")
    assert resp.status_code in (302, 307)


def _pacote_sem_avisos(usuario_id_legado: str = "LEG-1") -> dict[str, bytes]:
    # Telefone válido no paciente único do pacote — evita o aviso natural "Telefone
    # ausente" que _pacote_10_arquivos produz (usado pelos testes que isolam D4 de D8).
    arquivos = _pacote_10_arquivos(usuario_id_legado=usuario_id_legado)
    arquivos["01_pessoas.csv"] = (
        b"id_legado;cpf;nome_completo;data_nascimento;sexo;email;telefone;"
        b"cep;logradouro;numero;complemento;bairro;cidade;estado\n"
        b"1;74682489070;Fulano de Tal;1990-01-01;M;fulano@x.com;11987654321;;;;;;;\n"
    )
    return arquivos


def _pacote_com_erro(usuario_id_legado: str = "LEG-1") -> dict[str, bytes]:
    # Segunda linha de agendamento referenciando um usuario_id_legado ("LEG-BAD") que o
    # teste deliberadamente deixa fora do mapeamento DE-PARA — dispara o erro real de
    # loader_agendamentos.py ("não encontrado em 00_profissionais.csv").
    arquivos = dict(_pacote_10_arquivos(usuario_id_legado=usuario_id_legado))
    arquivos["04_agendamentos.csv"] += b"2;LEG-BAD;1;2020-01-02 10:00:00;2020-01-02 11:00:00;;concluido;\n"
    return arquivos


def _instrumentar_fim_execucao(monkeypatch) -> threading.Event:
    """Monkeypatcha orquestrador.executar_pipeline_async para sinalizar um threading.Event
    quando a execução em segundo plano de POST /executar termina -- necessário porque, a
    partir da Fase 6, a resposta HTTP (redirect ao painel) volta antes da migração terminar;
    sem isso não haveria como checar o estado final do banco de forma determinística (T5)."""
    concluido = threading.Event()
    original = orquestrador.executar_pipeline_async

    async def _wrapper(*args, **kwargs):
        try:
            return await original(*args, **kwargs)
        finally:
            concluido.set()

    monkeypatch.setattr(orquestrador, "executar_pipeline_async", _wrapper)
    return concluido


def _inserir_pacientes(conn: sqlite3.Connection, quantidade: int) -> None:
    for i in range(quantidade):
        cur = conn.execute(
            "INSERT INTO pessoas (nome_completo, cpf, email) VALUES (?, ?, ?)",
            (f"Paciente Base {i}", f"{i:011d}", f"paciente-base-{i}@teste.com"),
        )
        conn.execute("INSERT INTO pacientes (pessoa_id, codigo) VALUES (?, ?)", (cur.lastrowid, f"BASE-{i}"))
    conn.commit()


def test_executar_com_pacote_zero_erros_grava_dados(client_autenticado_arquivo, monkeypatch):
    conn = _conectar(client_autenticado_arquivo)
    usuario_qion_id = criar_usuario_com_papel(conn, "profissional", "prof-exec1@teste.com")
    conn.close()

    uuid = client_autenticado_arquivo.post("/implantacao/pacotes").json()["uuid"]
    zip_bytes = _zip_bytes(_pacote_sem_avisos())
    _enviar_zip_em_chunks(client_autenticado_arquivo, uuid, zip_bytes)
    client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/finalizar")
    resp_mapeamento = client_autenticado_arquivo.post(
        f"/implantacao/pacotes/{uuid}/mapeamento",
        data={"origem": "Base de teste", "legado": ["LEG-1"], "usuario_id_qion": [str(usuario_qion_id)]},
    )
    assert resp_mapeamento.status_code == 303

    concluido = _instrumentar_fim_execucao(monkeypatch)
    resp = client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/executar")
    assert resp.status_code == 303
    assert resp.headers["location"].startswith(f"/implantacao/pacotes/{uuid}/painel/")
    assert concluido.wait(timeout=5), "migração em segundo plano não terminou a tempo"

    conn = _conectar(client_autenticado_arquivo)
    assert conn.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 1
    lote_executar = conn.execute(
        "SELECT modo, status FROM implantacao_lotes WHERE modo = 'executar' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert lote_executar["status"] == "concluido"
    conn.close()


def test_executar_com_avisos_sem_confirmar_e_bloqueado(client_autenticado_arquivo, monkeypatch):
    uuid, resp_mapeamento = _completar_mapeamento(client_autenticado_arquivo)
    assert resp_mapeamento.status_code == 303

    resp_sem_confirmar = client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/executar")
    assert resp_sem_confirmar.status_code == 400
    conn = _conectar(client_autenticado_arquivo)
    assert conn.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 0
    conn.close()

    concluido = _instrumentar_fim_execucao(monkeypatch)
    resp_confirmado = client_autenticado_arquivo.post(
        f"/implantacao/pacotes/{uuid}/executar", data={"confirma_avisos": "on"}
    )
    assert resp_confirmado.status_code == 303
    assert concluido.wait(timeout=5), "migração em segundo plano não terminou a tempo"
    conn = _conectar(client_autenticado_arquivo)
    assert conn.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 1
    conn.close()


def test_executar_com_mais_de_5_pacientes_exige_frase(client_autenticado_arquivo, monkeypatch):
    conn = _conectar(client_autenticado_arquivo)
    usuario_qion_id = criar_usuario_com_papel(conn, "profissional", "prof-exec3@teste.com")
    _inserir_pacientes(conn, 6)
    conn.close()

    uuid = client_autenticado_arquivo.post("/implantacao/pacotes").json()["uuid"]
    zip_bytes = _zip_bytes(_pacote_sem_avisos())
    _enviar_zip_em_chunks(client_autenticado_arquivo, uuid, zip_bytes)
    client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/finalizar")
    resp_mapeamento = client_autenticado_arquivo.post(
        f"/implantacao/pacotes/{uuid}/mapeamento",
        data={"origem": "Base de teste", "legado": ["LEG-1"], "usuario_id_qion": [str(usuario_qion_id)]},
    )
    assert resp_mapeamento.status_code == 303

    resp_sem_frase = client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/executar")
    assert resp_sem_frase.status_code == 400
    conn = _conectar(client_autenticado_arquivo)
    assert conn.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 6
    conn.close()

    concluido = _instrumentar_fim_execucao(monkeypatch)
    resp_com_frase = client_autenticado_arquivo.post(
        f"/implantacao/pacotes/{uuid}/executar", data={"frase_confirmacao": "executar migracao"}
    )
    assert resp_com_frase.status_code == 303
    assert concluido.wait(timeout=5), "migração em segundo plano não terminou a tempo"
    conn = _conectar(client_autenticado_arquivo)
    assert conn.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 7
    conn.close()


def test_executar_com_erros_e_bloqueado(client_autenticado_arquivo):
    conn = _conectar(client_autenticado_arquivo)
    usuario_qion_id = criar_usuario_com_papel(conn, "profissional", "prof-exec4@teste.com")
    conn.close()

    uuid = client_autenticado_arquivo.post("/implantacao/pacotes").json()["uuid"]
    zip_bytes = _zip_bytes(_pacote_com_erro())
    _enviar_zip_em_chunks(client_autenticado_arquivo, uuid, zip_bytes)
    client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/finalizar")
    resp_mapeamento = client_autenticado_arquivo.post(
        f"/implantacao/pacotes/{uuid}/mapeamento",
        data={"origem": "Base de teste", "legado": ["LEG-1"], "usuario_id_qion": [str(usuario_qion_id)]},
    )
    assert resp_mapeamento.status_code == 303

    resp = client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/executar")
    assert resp.status_code == 409
    conn = _conectar(client_autenticado_arquivo)
    assert conn.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 0
    conn.close()


def test_post_executar_redireciona_antes_da_migracao_terminar(client_autenticado_arquivo, monkeypatch):
    conn = _conectar(client_autenticado_arquivo)
    usuario_qion_id = criar_usuario_com_papel(conn, "profissional", "prof-exec5@teste.com")
    conn.close()

    uuid = client_autenticado_arquivo.post("/implantacao/pacotes").json()["uuid"]
    zip_bytes = _zip_bytes(_pacote_sem_avisos())
    _enviar_zip_em_chunks(client_autenticado_arquivo, uuid, zip_bytes)
    client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/finalizar")
    resp_mapeamento = client_autenticado_arquivo.post(
        f"/implantacao/pacotes/{uuid}/mapeamento",
        data={"origem": "Base de teste", "legado": ["LEG-1"], "usuario_id_qion": [str(usuario_qion_id)]},
    )
    assert resp_mapeamento.status_code == 303

    pode_continuar = threading.Event()
    original_carregar = loader_pacientes.carregar

    def _carregar_bloqueante(caminho, lote_id, conn):
        assert pode_continuar.wait(timeout=5), "sinal de liberação não chegou a tempo"
        return original_carregar(caminho, lote_id, conn)

    monkeypatch.setattr(loader_pacientes, "carregar", _carregar_bloqueante)
    concluido = _instrumentar_fim_execucao(monkeypatch)

    resp = client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/executar")
    assert resp.status_code == 303
    assert resp.headers["location"].startswith(f"/implantacao/pacotes/{uuid}/painel/")
    # A resposta já chegou, mas a etapa "pacientes" está bloqueada no meio da migração --
    # ela ainda não pode ter terminado (o sinal de liberação não foi setado).
    assert not concluido.is_set()

    pode_continuar.set()
    assert concluido.wait(timeout=5), "migração em segundo plano não terminou a tempo"

    conn = _conectar(client_autenticado_arquivo)
    assert conn.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 1
    conn.close()


def test_executar_e_recusado_se_outra_execucao_ja_em_andamento(client_autenticado_arquivo):
    uuid, resp_mapeamento = _completar_mapeamento(client_autenticado_arquivo, usuario_id_legado="LEG-9")
    assert resp_mapeamento.status_code == 303

    conn = _conectar(client_autenticado_arquivo)
    conn.execute(
        "INSERT INTO implantacao_lotes (modo, pacote_hash, status) VALUES ('executar', 'hash-outro', 'em_andamento')"
    )
    conn.commit()
    conn.close()

    # O gate de manutenção (Fase 2, app/main.py::gate_manutencao_implantacao) já bloqueia
    # esta requisição mutante antes mesmo de chegar à rota -- a checagem atômica dentro de
    # executar_pipeline (orquestrador, coberta em test_orquestrador.py) é a segunda camada
    # de defesa, para a janela de corrida entre as duas checagens.
    resp = client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/executar", data={"confirma_avisos": "on"})
    assert resp.status_code == 503


def test_executar_sem_dry_run_previo_retorna_409(client_autenticado_arquivo):
    uuid = client_autenticado_arquivo.post("/implantacao/pacotes").json()["uuid"]
    zip_bytes = _zip_bytes(_pacote_sem_avisos())
    _enviar_zip_em_chunks(client_autenticado_arquivo, uuid, zip_bytes)
    client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/finalizar")

    resp = client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/executar")
    assert resp.status_code == 409


def test_executar_sem_sessao_bloqueado(client_anonimo_impl):
    resp = client_anonimo_impl.post("/implantacao/pacotes/uuid-inventado/executar")
    assert resp.status_code in (302, 307)


def _executar_ate_o_fim(client: TestClient, monkeypatch, usuario_id_legado: str = "LEG-1") -> tuple[str, int]:
    conn = _conectar(client)
    usuario_qion_id = criar_usuario_com_papel(conn, "profissional", f"prof-painel-{usuario_id_legado}@teste.com")
    conn.close()

    uuid = client.post("/implantacao/pacotes").json()["uuid"]
    zip_bytes = _zip_bytes(_pacote_sem_avisos(usuario_id_legado=usuario_id_legado))
    _enviar_zip_em_chunks(client, uuid, zip_bytes)
    client.post(f"/implantacao/pacotes/{uuid}/finalizar")
    resp_mapeamento = client.post(
        f"/implantacao/pacotes/{uuid}/mapeamento",
        data={"origem": "Base de teste", "legado": [usuario_id_legado], "usuario_id_qion": [str(usuario_qion_id)]},
    )
    assert resp_mapeamento.status_code == 303

    concluido = _instrumentar_fim_execucao(monkeypatch)
    resp = client.post(f"/implantacao/pacotes/{uuid}/executar")
    assert resp.status_code == 303
    lote_id = int(resp.headers["location"].rsplit("/", 1)[-1])
    assert concluido.wait(timeout=5), "migração em segundo plano não terminou a tempo"
    return uuid, lote_id


def test_executar_com_outra_grafia_de_origem_existente_usa_a_mesma_origem(client_autenticado_arquivo, monkeypatch):
    conn = _conectar(client_autenticado_arquivo)
    conn.execute("INSERT INTO implantacao_origens (nome) VALUES ('Importação inicial')")
    conn.commit()
    usuario_qion_id = criar_usuario_com_papel(conn, "profissional", "prof-grafia@teste.com")
    conn.close()
    uuid = client_autenticado_arquivo.post("/implantacao/pacotes").json()["uuid"]
    _enviar_zip_em_chunks(client_autenticado_arquivo, uuid, _zip_bytes(_pacote_sem_avisos()))
    client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/finalizar")
    client_autenticado_arquivo.post(
        f"/implantacao/pacotes/{uuid}/mapeamento",
        data={"origem": "IMPORTACAO INICIAL", "legado": ["LEG-1"], "usuario_id_qion": [str(usuario_qion_id)]},
    )
    concluido = _instrumentar_fim_execucao(monkeypatch)

    resp = client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/executar")

    assert resp.status_code == 303
    assert concluido.wait(timeout=5), "migração em segundo plano não terminou a tempo"
    conn = _conectar(client_autenticado_arquivo)
    origens = [row["nome"] for row in conn.execute("SELECT nome FROM implantacao_origens")]
    conn.close()
    assert origens == ["Importação inicial"]


def test_tela_painel_lote_inexistente_retorna_404(client_autenticado_arquivo):
    resp = client_autenticado_arquivo.get("/implantacao/pacotes/uuid-inventado/painel/999999")
    assert resp.status_code == 404


def test_tela_painel_sem_sessao_bloqueado(client_anonimo_impl):
    resp = client_anonimo_impl.get("/implantacao/pacotes/uuid-inventado/painel/1")
    assert resp.status_code in (302, 307)


def test_tela_painel_exibe_pagina_com_polling(client_autenticado_arquivo, monkeypatch):
    uuid, lote_id = _executar_ate_o_fim(client_autenticado_arquivo, monkeypatch, usuario_id_legado="LEG-P2")

    resp = client_autenticado_arquivo.get(f"/implantacao/pacotes/{uuid}/painel/{lote_id}")
    assert resp.status_code == 200
    assert "Acompanhamento da migração" in resp.text
    assert f"/implantacao/pacotes/{uuid}/painel/{lote_id}/progresso" in resp.text


def test_painel_progresso_lote_inexistente_retorna_404(client_autenticado_arquivo):
    resp = client_autenticado_arquivo.get("/implantacao/pacotes/uuid-inventado/painel/999999/progresso")
    assert resp.status_code == 404


def test_painel_progresso_sem_sessao_bloqueado(client_anonimo_impl):
    resp = client_anonimo_impl.get("/implantacao/pacotes/uuid-inventado/painel/1/progresso")
    assert resp.status_code in (302, 307)


def test_painel_progresso_em_andamento_mostra_etapa_atual(client_autenticado_arquivo, monkeypatch):
    conn = _conectar(client_autenticado_arquivo)
    usuario_qion_id = criar_usuario_com_papel(conn, "profissional", "prof-painel-andamento@teste.com")
    conn.close()

    uuid = client_autenticado_arquivo.post("/implantacao/pacotes").json()["uuid"]
    zip_bytes = _zip_bytes(_pacote_sem_avisos())
    _enviar_zip_em_chunks(client_autenticado_arquivo, uuid, zip_bytes)
    client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/finalizar")
    resp_mapeamento = client_autenticado_arquivo.post(
        f"/implantacao/pacotes/{uuid}/mapeamento",
        data={"origem": "Base de teste", "legado": ["LEG-1"], "usuario_id_qion": [str(usuario_qion_id)]},
    )
    assert resp_mapeamento.status_code == 303

    pode_continuar = threading.Event()
    original_carregar = loader_pacientes.carregar

    def _carregar_bloqueante(caminho, lote_id, conn):
        assert pode_continuar.wait(timeout=5), "sinal de liberação não chegou a tempo"
        return original_carregar(caminho, lote_id, conn)

    monkeypatch.setattr(loader_pacientes, "carregar", _carregar_bloqueante)
    concluido = _instrumentar_fim_execucao(monkeypatch)

    resp_executar = client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/executar")
    assert resp_executar.status_code == 303
    lote_id = int(resp_executar.headers["location"].rsplit("/", 1)[-1])

    resp_progresso = client_autenticado_arquivo.get(f"/implantacao/pacotes/{uuid}/painel/{lote_id}/progresso")
    assert resp_progresso.status_code == 200
    assert "Em andamento" in resp_progresso.text

    pode_continuar.set()
    assert concluido.wait(timeout=5), "migração em segundo plano não terminou a tempo"


def test_painel_progresso_concluido_para_o_polling_e_mostra_resumo(client_autenticado_arquivo, monkeypatch):
    uuid, lote_id = _executar_ate_o_fim(client_autenticado_arquivo, monkeypatch, usuario_id_legado="LEG-P1")

    resp = client_autenticado_arquivo.get(f"/implantacao/pacotes/{uuid}/painel/{lote_id}/progresso")
    assert resp.status_code == 286
    assert "gravados com sucesso" in resp.text
    assert "Pessoas (01)" in resp.text
    assert "{'inseridos'" not in resp.text


def test_painel_progresso_concluido_mostra_log_de_auditoria_com_ocorrencias(client_autenticado_arquivo, monkeypatch):
    uuid, resp_mapeamento = _completar_mapeamento(client_autenticado_arquivo, usuario_id_legado="LEG-AUD")
    assert resp_mapeamento.status_code == 303

    concluido = _instrumentar_fim_execucao(monkeypatch)
    resp_executar = client_autenticado_arquivo.post(
        f"/implantacao/pacotes/{uuid}/executar", data={"confirma_avisos": "on"}
    )
    assert resp_executar.status_code == 303
    lote_id = int(resp_executar.headers["location"].rsplit("/", 1)[-1])
    assert concluido.wait(timeout=5), "migração em segundo plano não terminou a tempo"

    resp = client_autenticado_arquivo.get(f"/implantacao/pacotes/{uuid}/painel/{lote_id}/progresso")
    assert resp.status_code == 286
    assert "Telefone ausente" in resp.text
    assert "badge-warning" in resp.text
    assert "/identity/usuarios/auditoria?entidade=implantacao_lotes" in resp.text


def _instrumentar_fim_limpeza(monkeypatch):
    """Como _instrumentar_fim_execucao, mas sinaliza quando svc_upload.remover_pacote termina --
    necessário porque essa limpeza roda depois de executar_pipeline_async retornar, na mesma
    Task (ver app/routers/implantacao.py::_executar_e_limpar_pacote)."""
    limpo = threading.Event()
    original = svc_upload.remover_pacote

    def _wrapper(uuid):
        try:
            return original(uuid)
        finally:
            limpo.set()

    monkeypatch.setattr(svc_upload, "remover_pacote", _wrapper)
    return limpo


def test_executar_com_sucesso_remove_pasta_temporaria_do_pacote(client_autenticado_arquivo, monkeypatch, tmp_path):
    conn = _conectar(client_autenticado_arquivo)
    usuario_qion_id = criar_usuario_com_papel(conn, "profissional", "prof-limpeza1@teste.com")
    conn.close()

    uuid = client_autenticado_arquivo.post("/implantacao/pacotes").json()["uuid"]
    zip_bytes = _zip_bytes(_pacote_sem_avisos(usuario_id_legado="LEG-CLEAN1"))
    _enviar_zip_em_chunks(client_autenticado_arquivo, uuid, zip_bytes)
    client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/finalizar")
    resp_mapeamento = client_autenticado_arquivo.post(
        f"/implantacao/pacotes/{uuid}/mapeamento",
        data={"origem": "Base de teste", "legado": ["LEG-CLEAN1"], "usuario_id_qion": [str(usuario_qion_id)]},
    )
    assert resp_mapeamento.status_code == 303

    pasta_pacote = tmp_path / "qion_data" / "tmp" / "implantacao" / uuid
    assert pasta_pacote.exists()

    limpo = _instrumentar_fim_limpeza(monkeypatch)
    resp = client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/executar")
    assert resp.status_code == 303
    assert limpo.wait(timeout=5), "limpeza da pasta temporária não terminou a tempo"

    assert not pasta_pacote.exists()


def test_executar_com_falha_mantem_pasta_temporaria_do_pacote(client_autenticado_arquivo, monkeypatch, tmp_path):
    conn = _conectar(client_autenticado_arquivo)
    usuario_qion_id = criar_usuario_com_papel(conn, "profissional", "prof-limpeza2@teste.com")
    conn.close()

    uuid = client_autenticado_arquivo.post("/implantacao/pacotes").json()["uuid"]
    zip_bytes = _zip_bytes(_pacote_sem_avisos(usuario_id_legado="LEG-CLEAN2"))
    _enviar_zip_em_chunks(client_autenticado_arquivo, uuid, zip_bytes)
    client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/finalizar")
    resp_mapeamento = client_autenticado_arquivo.post(
        f"/implantacao/pacotes/{uuid}/mapeamento",
        data={"origem": "Base de teste", "legado": ["LEG-CLEAN2"], "usuario_id_qion": [str(usuario_qion_id)]},
    )
    assert resp_mapeamento.status_code == 303

    pasta_pacote = tmp_path / "qion_data" / "tmp" / "implantacao" / uuid

    def _pacientes_falha(caminho, lote_id, conn):
        raise RuntimeError("falha simulada na limpeza pos-execucao")

    monkeypatch.setattr(loader_pacientes, "carregar", _pacientes_falha)
    concluido = _instrumentar_fim_execucao(monkeypatch)

    resp = client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/executar")
    assert resp.status_code == 303
    assert concluido.wait(timeout=5), "migração em segundo plano não terminou a tempo"

    assert pasta_pacote.exists()


def test_painel_progresso_falhou_para_o_polling_e_mostra_erro(client_autenticado_arquivo, monkeypatch):
    conn = _conectar(client_autenticado_arquivo)
    usuario_qion_id = criar_usuario_com_papel(conn, "profissional", "prof-painel-falha@teste.com")
    conn.close()

    uuid = client_autenticado_arquivo.post("/implantacao/pacotes").json()["uuid"]
    zip_bytes = _zip_bytes(_pacote_sem_avisos(usuario_id_legado="LEG-F1"))
    _enviar_zip_em_chunks(client_autenticado_arquivo, uuid, zip_bytes)
    client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/finalizar")
    resp_mapeamento = client_autenticado_arquivo.post(
        f"/implantacao/pacotes/{uuid}/mapeamento",
        data={"origem": "Base de teste", "legado": ["LEG-F1"], "usuario_id_qion": [str(usuario_qion_id)]},
    )
    assert resp_mapeamento.status_code == 303

    def _pacientes_falha(caminho, lote_id, conn):
        raise RuntimeError("falha simulada no painel")

    monkeypatch.setattr(loader_pacientes, "carregar", _pacientes_falha)
    concluido = _instrumentar_fim_execucao(monkeypatch)

    resp_executar = client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/executar")
    assert resp_executar.status_code == 303
    lote_id = int(resp_executar.headers["location"].rsplit("/", 1)[-1])
    assert concluido.wait(timeout=5), "migração em segundo plano não terminou a tempo"

    resp = client_autenticado_arquivo.get(f"/implantacao/pacotes/{uuid}/painel/{lote_id}/progresso")
    assert resp.status_code == 286
    assert "falhou" in resp.text.lower()
    # Item 19.161: o painel mostra só o tipo do erro inesperado.
    assert "Falha inesperada (RuntimeError)" in resp.text
    assert "falha simulada no painel" not in resp.text


def test_tela_mapeamento_avisa_processamento_e_trava_o_botao(client_autenticado):
    uuid = client_autenticado.post("/implantacao/pacotes").json()["uuid"]
    _enviar_zip_em_chunks(client_autenticado, uuid, _zip_bytes(_pacote_10_arquivos(usuario_id_legado="LEG-1")))
    client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")

    resp = client_autenticado.get(f"/implantacao/pacotes/{uuid}/mapeamento")

    assert resp.status_code == 200
    assert 'data-processando="Validando o pacote.' in resp.text
    assert "data-processando-aviso" in resp.text
    assert "/static/js/pages/implantacao-processando.js?v=" in resp.text


def test_tela_diagnostico_com_erro_oferece_descarte(client_autenticado_arquivo):
    uuid, lote_id = _lote_com_erro(client_autenticado_arquivo)

    diag = client_autenticado_arquivo.get(f"/implantacao/pacotes/{uuid}/diagnostico/{lote_id}")

    assert diag.status_code == 200
    assert "Descartar as linhas com erro" in diag.text
    assert "<tr><td>Agendamentos (04)</td><td>1</td><td>0</td></tr>" in diag.text
    assert f'action="/implantacao/pacotes/{uuid}/diagnostico/{lote_id}/descartar"' in diag.text
    assert 'Digite "DESCARTAR LINHAS" para confirmar' in diag.text
    assert "/static/js/pages/implantacao-processando.js?v=" in diag.text
    assert "Linhas descartadas deste pacote" not in diag.text


def _descartar(client, uuid, lote_id, autorizado_por="Fulana de Tal", frase="descartar linhas"):
    return client.post(
        f"/implantacao/pacotes/{uuid}/diagnostico/{lote_id}/descartar",
        data={"autorizado_por": autorizado_por, "frase_confirmacao": frase},
    )


def test_descartar_tira_a_linha_registra_e_valida_de_novo(client_autenticado_arquivo):
    uuid, lote_id = _lote_com_erro(client_autenticado_arquivo)

    resp = _descartar(client_autenticado_arquivo, uuid, lote_id, autorizado_por="  Fulana   de Tal ")

    assert resp.status_code == 303
    assert resp.headers["location"].startswith(f"/implantacao/pacotes/{uuid}/diagnostico/")
    lote_novo = int(resp.headers["location"].rsplit("/", 1)[-1])
    assert lote_novo != lote_id
    conteudo = (svc_upload.concatenar_e_extrair(uuid) / "04_agendamentos.csv").read_bytes()
    assert b"LEG-BAD" not in conteudo
    assert b"1;LEG-1;1;2020-01-01 10:00:00" in conteudo

    conn = _conectar(client_autenticado_arquivo)
    novo = conn.execute("SELECT modo, status FROM implantacao_lotes WHERE id = ?", (lote_novo,)).fetchone()
    assert (novo["modo"], novo["status"]) == ("dry_run", "concluido")
    erros = conn.execute(
        "SELECT COUNT(*) FROM implantacao_ocorrencias WHERE lote_id = ? AND severidade = 'erro'", (lote_novo,)
    ).fetchone()[0]
    assert erros == 0
    registro = conn.execute("SELECT * FROM implantacao_descartes").fetchone()
    assert (registro["lote_id"], registro["autorizado_por"]) == (lote_id, "Fulana de Tal")
    assert (registro["usuario_id"], registro["linhas_erro"], registro["linhas_cascata"]) == (
        client_autenticado_arquivo.usuario_id,
        1,
        0,
    )
    log = conn.execute(
        "SELECT usuario_id, entidade_id FROM log_auditoria WHERE entidade = 'implantacao_descartes'"
    ).fetchone()
    assert (log["usuario_id"], log["entidade_id"]) == (client_autenticado_arquivo.usuario_id, registro["id"])
    conn.close()

    diag = client_autenticado_arquivo.get(resp.headers["location"])
    assert "Linhas descartadas deste pacote" in diag.text
    assert "Fulana de Tal" in diag.text
    assert f'href="/implantacao/descartes/{registro["id"]}/linhas.zip"' in diag.text
    assert "Descartar as linhas com erro" not in diag.text
    assert "Iniciar Migração" in diag.text

    baixado = client_autenticado_arquivo.get(f"/implantacao/descartes/{registro['id']}/linhas.zip")
    assert baixado.status_code == 200
    assert baixado.headers["content-type"] == "application/zip"
    assert f"linhas_descartadas_{registro['id']}.zip" in baixado.headers["content-disposition"]
    assert baixado.headers.get("cache-control") == "private, no-store"
    with zipfile.ZipFile(io.BytesIO(baixado.content)) as zf:
        assert zf.namelist() == ["04_agendamentos.csv", "motivos.csv"]
        assert b"2;LEG-BAD;1;2020-01-02 10:00:00" in zf.read("04_agendamentos.csv")

    repetido = _descartar(client_autenticado_arquivo, uuid, lote_id)
    assert repetido.status_code == 409


def test_descartar_exige_nome_e_frase(client_autenticado_arquivo):
    uuid, lote_id = _lote_com_erro(client_autenticado_arquivo)
    antes = (svc_upload.concatenar_e_extrair(uuid) / "04_agendamentos.csv").read_bytes()

    assert _descartar(client_autenticado_arquivo, uuid, lote_id, autorizado_por=" ab ").status_code == 400
    assert _descartar(client_autenticado_arquivo, uuid, lote_id, autorizado_por="x" * 121).status_code == 400
    assert _descartar(client_autenticado_arquivo, uuid, lote_id, frase="DESCARTAR").status_code == 400

    assert (svc_upload.concatenar_e_extrair(uuid) / "04_agendamentos.csv").read_bytes() == antes
    conn = _conectar(client_autenticado_arquivo)
    assert conn.execute("SELECT COUNT(*) FROM implantacao_descartes").fetchone()[0] == 0
    conn.close()


def test_descartar_lote_inexistente_retorna_404(client_autenticado_arquivo):
    resp = _descartar(client_autenticado_arquivo, "uuid-inventado", 999999)
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Lote de validação não encontrado."


def test_descartar_profissional_403(client_autenticado, db_conn_com_dados):
    uid = criar_usuario_com_papel(db_conn_com_dados, "profissional", "prof-descarte@teste.com")
    client_autenticado.cookies.set("qion_session", criar_cookie_sessao(uid))
    assert _descartar(client_autenticado, "uuid-inventado", 1).status_code == 403
    assert client_autenticado.get("/implantacao/descartes/1/linhas.zip").status_code == 403


def test_baixar_linhas_descarte_inexistente_retorna_404(client_autenticado):
    resp = client_autenticado.get("/implantacao/descartes/999999/linhas.zip")
    assert resp.status_code == 404
    assert resp.json()["detail"] == "Descarte não encontrado."


def test_painel_concluido_mostra_as_linhas_descartadas(client_autenticado_arquivo, monkeypatch):
    uuid, lote_id = _lote_com_erro(client_autenticado_arquivo)
    assert _descartar(client_autenticado_arquivo, uuid, lote_id).status_code == 303

    concluido = _instrumentar_fim_execucao(monkeypatch)
    resp = client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/executar", data={"confirma_avisos": "on"})
    assert resp.status_code == 303
    assert concluido.wait(timeout=5), "migração em segundo plano não terminou a tempo"

    painel = client_autenticado_arquivo.get(resp.headers["location"])
    assert "Os dados do pacote foram gravados com sucesso" in painel.text
    assert "Linhas descartadas deste pacote" in painel.text
    assert "Fulana de Tal" in painel.text


# ── item 1.30: descarte confere o pacote de novo com a transação aberta, antes de reescrever ──


def test_descartar_recusa_pacote_mudado_por_outro_pedido_no_meio(client_autenticado_arquivo, monkeypatch):
    from app.services.implantacao import descarte as svc_descarte

    uuid, lote_id = _lote_com_erro(client_autenticado_arquivo)
    planejar = svc_descarte.planejar

    def planejar_e_outro_pedido_muda_o_pacote(pasta, ocorrencias):
        plano = planejar(pasta, ocorrencias)
        servicos = pasta / "03_servicos.csv"
        servicos.write_bytes(servicos.read_bytes() + b"CONS02;Retorno\n")
        return plano

    monkeypatch.setattr(svc_descarte, "planejar", planejar_e_outro_pedido_muda_o_pacote)

    resp = _descartar(client_autenticado_arquivo, uuid, lote_id)

    assert resp.status_code == 409
    assert resp.json()["detail"] == "O pacote mudou desde esta validação. Abra o diagnóstico mais recente."
    assert b"LEG-BAD" in (svc_upload.concatenar_e_extrair(uuid) / "04_agendamentos.csv").read_bytes()
    conn = _conectar(client_autenticado_arquivo)
    assert conn.execute("SELECT COUNT(*) FROM implantacao_descartes").fetchone()[0] == 0
    conn.close()


# ── item 24.45: origem dos dados no DE-PARA ──


def test_confirmar_mapeamento_sem_origem_volta_a_tela(client_autenticado_arquivo):
    uuid, resp = _completar_mapeamento(client_autenticado_arquivo)
    novo = client_autenticado_arquivo.post("/implantacao/pacotes").json()["uuid"]
    _enviar_zip_em_chunks(client_autenticado_arquivo, novo, _zip_bytes(_pacote_10_arquivos(usuario_id_legado="LEG-1")))
    client_autenticado_arquivo.post(f"/implantacao/pacotes/{novo}/finalizar")

    resp = client_autenticado_arquivo.post(
        f"/implantacao/pacotes/{novo}/mapeamento",
        data={"origem": "   ", "legado": ["LEG-1"], "usuario_id_qion": ["1"]},
    )

    assert resp.status_code == 422
    assert "Informe a origem dos dados, com até 80 caracteres." in resp.text
    assert '<option value="Base de teste"></option>' in resp.text


def test_diagnostico_mostra_a_origem_dos_dados(client_autenticado_arquivo):
    uuid, resp = _completar_mapeamento(client_autenticado_arquivo)

    diagnostico = client_autenticado_arquivo.get(resp.headers["location"])

    assert 'Origem dos dados: <strong class="text-default">Base de teste</strong>' in diagnostico.text


def test_executar_sem_origem_gravada_e_recusado(client_autenticado_arquivo):
    uuid, resp = _completar_mapeamento(client_autenticado_arquivo)
    pasta = Path(client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/finalizar").json()["pasta"])
    (pasta.parent / "origem.txt").unlink(missing_ok=True)

    resp = client_autenticado_arquivo.post(
        f"/implantacao/pacotes/{uuid}/executar",
        data={"confirma_avisos": "on", "frase_confirmacao": "EXECUTAR MIGRAÇÃO"},
    )

    assert resp.status_code == 409
    assert resp.json()["detail"] == "Informe a origem dos dados no mapeamento e valide o pacote de novo."


def _segurar_validacao(monkeypatch) -> tuple[threading.Event, threading.Event]:
    # Item 24.48: o dry-run fica parado na etapa de pacientes até o teste soltar, passando do tempo de espera da rota.
    monkeypatch.setattr(rota_implantacao, "_ESPERA_VALIDACAO_S", 0.2)
    pode_continuar = threading.Event()
    original_carregar = loader_pacientes.carregar

    def _carregar_bloqueante(caminho, lote_id, conn):
        assert pode_continuar.wait(timeout=5), "sinal de liberação não chegou a tempo"
        return original_carregar(caminho, lote_id, conn)

    monkeypatch.setattr(loader_pacientes, "carregar", _carregar_bloqueante)
    return pode_continuar, _instrumentar_fim_execucao(monkeypatch)


def test_confirmar_mapeamento_com_validacao_demorada_abre_o_acompanhamento(client_autenticado_arquivo, monkeypatch):
    conn = _conectar(client_autenticado_arquivo)
    usuario_qion_id = criar_usuario_com_papel(conn, "profissional", "prof-validacao-demorada@teste.com")
    conn.close()
    uuid = client_autenticado_arquivo.post("/implantacao/pacotes").json()["uuid"]
    _enviar_zip_em_chunks(client_autenticado_arquivo, uuid, _zip_bytes(_pacote_sem_avisos()))
    client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/finalizar")
    pode_continuar, concluido = _segurar_validacao(monkeypatch)

    resp = client_autenticado_arquivo.post(
        f"/implantacao/pacotes/{uuid}/mapeamento",
        data={"origem": "Base de teste", "legado": ["LEG-1"], "usuario_id_qion": [str(usuario_qion_id)]},
    )

    assert resp.status_code == 303
    assert resp.headers["location"].startswith(f"/implantacao/pacotes/{uuid}/painel/")
    lote_id = int(resp.headers["location"].rsplit("/", 1)[-1])
    painel = client_autenticado_arquivo.get(resp.headers["location"])
    assert painel.status_code == 200
    assert "Acompanhamento da validação" in painel.text
    progresso = client_autenticado_arquivo.get(f"/implantacao/pacotes/{uuid}/painel/{lote_id}/progresso")
    assert progresso.status_code == 200
    assert "A validação do pacote está em execução" in progresso.text

    pode_continuar.set()
    assert concluido.wait(timeout=5), "validação em segundo plano não terminou a tempo"

    diagnostico = f"/implantacao/pacotes/{uuid}/diagnostico/{lote_id}"
    fim = client_autenticado_arquivo.get(f"/implantacao/pacotes/{uuid}/painel/{lote_id}/progresso")
    assert fim.status_code == 286
    assert fim.headers["hx-redirect"] == diagnostico
    painel_no_fim = client_autenticado_arquivo.get(resp.headers["location"])
    assert painel_no_fim.status_code == 303
    assert painel_no_fim.headers["location"] == diagnostico
    conn = _conectar(client_autenticado_arquivo)
    lote = conn.execute("SELECT modo, status FROM implantacao_lotes WHERE id = ?", (lote_id,)).fetchone()
    conn.close()
    assert (lote["modo"], lote["status"]) == ("dry_run", "concluido")


def test_descartar_com_validacao_demorada_abre_o_acompanhamento(client_autenticado_arquivo, monkeypatch):
    uuid, lote_id = _lote_com_erro(client_autenticado_arquivo)
    pode_continuar, concluido = _segurar_validacao(monkeypatch)

    resp = _descartar(client_autenticado_arquivo, uuid, lote_id)

    assert resp.status_code == 303
    assert resp.headers["location"].startswith(f"/implantacao/pacotes/{uuid}/painel/")
    lote_novo = int(resp.headers["location"].rsplit("/", 1)[-1])
    assert lote_novo != lote_id

    pode_continuar.set()
    assert concluido.wait(timeout=5), "validação em segundo plano não terminou a tempo"

    painel = client_autenticado_arquivo.get(resp.headers["location"])
    assert painel.status_code == 303
    assert painel.headers["location"] == f"/implantacao/pacotes/{uuid}/diagnostico/{lote_novo}"
    conn = _conectar(client_autenticado_arquivo)
    novo = conn.execute("SELECT modo, status FROM implantacao_lotes WHERE id = ?", (lote_novo,)).fetchone()
    conn.close()
    assert (novo["modo"], novo["status"]) == ("dry_run", "concluido")


def test_confirmar_mapeamento_com_falha_depois_de_criar_o_lote_responde_500(
    client_autenticado_arquivo, monkeypatch, caplog
):
    conn = _conectar(client_autenticado_arquivo)
    usuario_qion_id = criar_usuario_com_papel(conn, "profissional", "prof-validacao-falha@teste.com")
    conn.close()
    uuid = client_autenticado_arquivo.post("/implantacao/pacotes").json()["uuid"]
    _enviar_zip_em_chunks(client_autenticado_arquivo, uuid, _zip_bytes(_pacote_sem_avisos()))
    client_autenticado_arquivo.post(f"/implantacao/pacotes/{uuid}/finalizar")

    def _falha_ao_gravar_o_relatorio(*args, **kwargs):
        raise RuntimeError("falha simulada ao gravar o relatório")

    monkeypatch.setattr(orquestrador, "_persistir_relatorio", _falha_ao_gravar_o_relatorio)

    with caplog.at_level(logging.ERROR, logger="app.routers.implantacao"):
        resp = client_autenticado_arquivo.post(
            f"/implantacao/pacotes/{uuid}/mapeamento",
            data={"origem": "Base de teste", "legado": ["LEG-1"], "usuario_id_qion": [str(usuario_qion_id)]},
        )

    assert resp.status_code == 500
    assert "Falha inesperada ao validar o pacote montado" in resp.text
    assert "falha simulada ao gravar o relatório" in caplog.text


def test_erro_da_tarefa_em_segundo_plano_vai_ao_log(caplog):
    async def _falha():
        raise RuntimeError("falha simulada da tarefa")

    async def _sem_erro():
        return 0

    async def _tarefas() -> tuple[asyncio.Task, asyncio.Task, asyncio.Task]:
        falhou = asyncio.create_task(_falha())
        terminou = asyncio.create_task(_sem_erro())
        cancelada = asyncio.create_task(_sem_erro())
        cancelada.cancel()
        await asyncio.wait({falhou, terminou, cancelada})
        return falhou, terminou, cancelada

    falhou, terminou, cancelada = asyncio.run(_tarefas())

    with caplog.at_level(logging.ERROR, logger="app.routers.implantacao"):
        rota_implantacao._registrar_erro_da_tarefa(terminou)
        rota_implantacao._registrar_erro_da_tarefa(cancelada)
        assert caplog.records == []
        rota_implantacao._registrar_erro_da_tarefa(falhou)

    assert [r.getMessage() for r in caplog.records] == ["Falha na importação em segundo plano"]
    assert "falha simulada da tarefa" in caplog.text


# ── item 24.143: a extração do pacote segue em segundo plano, sem prender a requisição ──


def _segurar_extracao(monkeypatch, erro: Exception | None = None) -> tuple[threading.Event, list[str]]:
    # A extração fica parada até o teste soltar, passando do tempo de espera da rota.
    monkeypatch.setattr(rota_implantacao, "_ESPERA_EXTRACAO_S", 0.2, raising=False)
    pode_continuar = threading.Event()
    chamadas = []
    original = svc_upload.concatenar_e_extrair

    def _extrair_bloqueante(uuid):
        chamadas.append(uuid)
        pode_continuar.wait(timeout=2)
        if erro is not None:
            raise erro
        return original(uuid)

    monkeypatch.setattr(svc_upload, "concatenar_e_extrair", _extrair_bloqueante)
    return pode_continuar, chamadas


def test_finalizar_com_extracao_demorada_responde_extraindo_e_depois_extraido(client_autenticado, monkeypatch):
    uuid = client_autenticado.post("/implantacao/pacotes").json()["uuid"]
    client_autenticado.post(
        f"/implantacao/pacotes/{uuid}/chunks/0",
        files={"arquivo": ("chunk", _zip_bytes({"ok.txt": b"conteudo"}), "application/octet-stream")},
    )
    pode_continuar, chamadas = _segurar_extracao(monkeypatch)

    primeira = client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")
    segunda = client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")

    assert (primeira.status_code, primeira.json()) == (202, {"uuid": uuid, "status": "extraindo"})
    assert (segunda.status_code, segunda.json()) == (202, {"uuid": uuid, "status": "extraindo"})
    assert chamadas == [uuid]
    pode_continuar.set()
    monkeypatch.setattr(rota_implantacao, "_ESPERA_EXTRACAO_S", 5)
    fim = client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")
    assert fim.status_code == 200
    assert fim.json()["status"] == "extraido"
    assert (Path(fim.json()["pasta"]) / "ok.txt").read_bytes() == b"conteudo"


def test_finalizar_com_extracao_demorada_que_falha_devolve_o_erro_do_pacote(client_autenticado, monkeypatch):
    uuid = client_autenticado.post("/implantacao/pacotes").json()["uuid"]
    erro = svc_upload.PacoteInvalido("O arquivo enviado não é um .zip válido.")
    pode_continuar, _ = _segurar_extracao(monkeypatch, erro=erro)

    primeira = client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")

    assert primeira.status_code == 202
    pode_continuar.set()
    monkeypatch.setattr(rota_implantacao, "_ESPERA_EXTRACAO_S", 5)
    fim = client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")
    assert fim.status_code == 400
    assert fim.json()["detail"] == "O arquivo enviado não é um .zip válido."


@pytest.mark.parametrize(
    ("erro", "status"),
    [
        pytest.param(svc_upload.PacoteInvalido("O arquivo enviado não é um .zip válido."), 400, id="erro-do-pacote"),
        pytest.param(OSError("disco cheio"), 500, id="erro-inesperado"),
    ],
)
def test_finalizar_devolve_o_erro_da_extracao_que_terminou_entre_duas_chamadas(
    client_autenticado, monkeypatch, erro, status
):
    # Item 24.143 (achado 1 da revisão da PR #404): o erro que chega sem ninguém esperando fica até a rota o ler.
    uuid = client_autenticado.post("/implantacao/pacotes").json()["uuid"]
    pode_continuar, chamadas = _segurar_extracao(monkeypatch, erro=erro)
    encerrou = threading.Event()
    original = rota_implantacao._encerrar_extracao

    def _encerrar_e_avisar(uuid_da_tarefa, tarefa):
        original(uuid_da_tarefa, tarefa)
        encerrou.set()

    monkeypatch.setattr(rota_implantacao, "_encerrar_extracao", _encerrar_e_avisar)

    primeira = client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")
    pode_continuar.set()
    assert encerrou.wait(timeout=5), "a extração em segundo plano não terminou a tempo"
    segunda = client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")

    assert primeira.status_code == 202
    assert segunda.status_code == status
    assert chamadas == [uuid]
    monkeypatch.setattr(rota_implantacao, "_ESPERA_EXTRACAO_S", 5)
    terceira = client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")
    assert terceira.status_code == status
    assert chamadas == [uuid, uuid]


def test_finalizar_com_falha_inesperada_na_extracao_responde_500_e_registra_so_o_tipo(
    client_autenticado, monkeypatch, caplog
):
    uuid = client_autenticado.post("/implantacao/pacotes").json()["uuid"]
    pode_continuar, _ = _segurar_extracao(monkeypatch, erro=OSError("detalhe do disco que não vai ao log"))

    primeira = client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")

    assert primeira.status_code == 202
    monkeypatch.setattr(rota_implantacao, "_ESPERA_EXTRACAO_S", 5)
    with caplog.at_level(logging.ERROR, logger="app.routers.implantacao"):
        pode_continuar.set()
        fim = client_autenticado.post(f"/implantacao/pacotes/{uuid}/finalizar")
    assert fim.status_code == 500
    assert "Falha inesperada ao descompactar o pacote" in fim.json()["detail"]
    assert "Falha ao descompactar o pacote em segundo plano: OSError" in caplog.text
    assert "detalhe do disco" not in caplog.text
