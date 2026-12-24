import base64
import contextlib
import faulthandler
import functools
import inspect
import os
import re
import socket
import sqlite3
import tempfile
import time
import warnings
from pathlib import Path

os.environ["QUION_TESTING"] = "true"
# Item 22.7: a cobrança nasce desligada na suíte, mesmo que o .env da máquina a ligue; o teste que precisa, liga.
os.environ["QUION_COBRANCA_HABILITADA"] = "false"
# Item 25.1: sem segredo de sessão válido o sistema não assina cookie; o da suíte é sorteado, nunca o do .env.
os.environ["QUION_ADMIN_SECRET"] = os.urandom(32).hex()

import bcrypt
import pytest
from fastapi import Request
from fastapi.testclient import TestClient

# Itens 19.121 e 19.131 (T1): sem chave no ambiente, app/ gera uma e a grava no .env da raiz do repositório.
CHAVES_FERNET_TESTE = {
    nome: base64.urlsafe_b64encode(os.urandom(32)).decode()
    for nome in (
        "QUION_WAPP_FERNET_KEY",
        "QUION_EMAIL_FERNET_KEY",
        "QUION_PAGAMENTOS_FERNET_KEY",
        "QUION_ICP_FERNET_KEY",
    )
}
os.environ.update(CHAVES_FERNET_TESTE)


# Item 19.134 (T1): com um proxy em 127.0.0.1 no ambiente (ou no registro do Windows), urllib e httpx só conectam
# ao loopback e o nome de destino nunca passa pela guarda abaixo. NO_PROXY=* desliga o proxy nos dois.
def _sem_proxy_no_ambiente() -> None:
    for nome in [n for n in os.environ if n.lower().endswith("_proxy")]:
        del os.environ[nome]
    os.environ["NO_PROXY"] = "*"
    os.environ["no_proxy"] = "*"


_sem_proxy_no_ambiente()


# Item 19.155 (T1): com GIT_DIR no ambiente (como num hook do Git), o git ignora o cwd= e o -C, e o git add de um teste
# cai no índice do repositório real.
def _sem_git_de_fora_no_ambiente() -> None:
    for nome in (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_PREFIX",
    ):
        os.environ.pop(nome, None)


_sem_git_de_fora_no_ambiente()

# Itens 19.131 e 19.134 (T1): a suíte não resolve nome nem conecta fora do loopback. A tentativa vira erro e fica
# anotada para a fixture _t1_sem_rede_e_sem_env falhar o teste, mesmo quando o código testado engole o erro.
_tentativas_de_rede: list[str] = []
_getaddrinfo_original = socket.getaddrinfo
_gethostbyname_original = socket.gethostbyname
_gethostbyname_ex_original = socket.gethostbyname_ex
_connect_original = socket.socket.connect


def _host_local(host) -> bool:
    texto = host.decode() if isinstance(host, bytes) else str(host)
    return texto in ("localhost", "::1", "") or texto.startswith("127.")


def _recusar_nome_fora_do_loopback(host) -> None:
    if host is not None and not _host_local(host):
        _tentativas_de_rede.append(str(host))
        raise socket.gaierror(socket.EAI_NONAME, f"T1: rede recusada na suíte ({host})")


def _getaddrinfo_sem_rede(host, *args, **kwargs):
    _recusar_nome_fora_do_loopback(host)
    return _getaddrinfo_original(host, *args, **kwargs)


def _gethostbyname_sem_rede(host):
    _recusar_nome_fora_do_loopback(host)
    return _gethostbyname_original(host)


def _gethostbyname_ex_sem_rede(host):
    _recusar_nome_fora_do_loopback(host)
    return _gethostbyname_ex_original(host)


def _connect_sem_rede(self, endereco):
    if isinstance(endereco, tuple) and not _host_local(endereco[0]):
        _tentativas_de_rede.append(str(endereco[0]))
        raise ConnectionRefusedError(f"T1: rede recusada na suíte ({endereco[0]})")
    return _connect_original(self, endereco)


socket.getaddrinfo = _getaddrinfo_sem_rede
socket.gethostbyname = _gethostbyname_sem_rede
socket.gethostbyname_ex = _gethostbyname_ex_sem_rede
socket.socket.connect = _connect_sem_rede

_ENV_DA_RAIZ = Path(__file__).parent.parent / ".env"


def _conteudo_env_da_raiz() -> bytes | None:
    try:
        return _ENV_DA_RAIZ.read_bytes()
    except FileNotFoundError:
        return None


_ENV_DA_RAIZ_NO_INICIO = _conteudo_env_da_raiz()

MIGRATIONS_DIR = Path(__file__).parent.parent / "app" / "migrations"

# Custo de produção (bcrypt.gensalt() padrão) mede ~0,44 s/hash — inviável em
# centenas de execuções por suíte. rounds=4 é o piso aceito pelo bcrypt e não
# afeta a validade dos testes: checkpw() independe do custo do salt usado.
_SENHA_HASH_TESTE = bcrypt.hashpw(b"senha123", bcrypt.gensalt(rounds=4)).decode()


def senha_hash_teste(senha: str = "senha123") -> str:
    """Hash bcrypt de custo barato (rounds=4) para qualquer senha de teste — usar em vez de
    bcrypt.hashpw(..., bcrypt.gensalt()) (custo de produção, ~0,44s/hash) em testes (T3)."""
    return bcrypt.hashpw(senha.encode(), bcrypt.gensalt(rounds=4)).decode()


def _run_migrations_in_memory(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT NOT NULL PRIMARY KEY,
            applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.commit()
    arquivos = sorted(
        [f for f in MIGRATIONS_DIR.glob("*.sql") if re.match(r"^\d+_", f.name)],
        key=lambda f: int(re.match(r"^(\d+)_", f.name).group(1)),
    )
    for migration_file in arquivos:
        version = migration_file.stem
        sql = migration_file.read_text(encoding="utf-8")
        conn.executescript(sql)
        conn.execute("INSERT OR IGNORE INTO schema_migrations (version) VALUES (?)", (version,))
    conn.commit()


@pytest.fixture(autouse=True)
def _limpar_cache_calendario():
    """Isola o cache de módulo de datas bloqueadas
    (`app.repositories.calendario._cache_datas`, TTL 5 min, sem isolamento nativo por teste) —
    evita que um teste herde o cache "sujo" de outro que usou o mesmo intervalo de datas com
    dados diferentes, independente da ordem de coleta do pytest."""
    from app.repositories import calendario as cal_repo

    cal_repo._invalidar_cache()
    yield
    cal_repo._invalidar_cache()


# Item 19.139: a tentativa na desmontagem de uma fixture de módulo só aparece na montagem do teste seguinte do mesmo
# processo, que não é o culpado (com -n auto, muda com a distribuição); a mensagem aponta o teste anterior.
_teste_anterior: str | None = None


def _guarda_t1(teste: str):
    global _teste_anterior
    anterior, _teste_anterior = _teste_anterior, teste
    anteriores = list(_tentativas_de_rede)
    _tentativas_de_rede.clear()
    if anteriores:
        onde = f"depois de {anterior}" if anterior else "antes do 1º teste deste processo"
        pytest.fail(
            f"T1: rede de verdade antes do teste, numa fixture de módulo ou de sessão ({onde}): {', '.join(anteriores)}"
        )
    yield
    tentativas = list(_tentativas_de_rede)
    _tentativas_de_rede.clear()
    if tentativas:
        pytest.fail(f"T1: o teste tentou rede de verdade: {', '.join(tentativas)}")
    if _conteudo_env_da_raiz() != _ENV_DA_RAIZ_NO_INICIO:
        pytest.fail("T1: o .env da raiz do repositório foi criado ou mudou durante o teste")


@pytest.fixture(autouse=True)
def _t1_sem_rede_e_sem_env(request):
    """Itens 19.121, 19.131, 19.134 e 19.139: falha, na desmontagem, o teste que tentou rede de verdade ou que criou
    ou mudou o .env da raiz do repositório, mesmo quando o código testado engoliu o erro; na montagem, acusa a
    tentativa feita antes do teste por uma fixture de módulo ou de sessão, com o ID do teste anterior."""
    yield from _guarda_t1(request.node.nodeid)


@pytest.fixture(autouse=True)
def _quion_data_dir_isolado(tmp_path_factory, monkeypatch):
    pasta = tmp_path_factory.mktemp("quion_data")
    monkeypatch.setenv("QUION_DATA_DIR", str(pasta))
    return pasta


@pytest.fixture(scope="session")
def _db_template():
    """Roda as 54 migrations 1x por sessão; demais testes clonam via backup()."""
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    from app.database import _normalize_str

    conn.create_function("normalize", 1, _normalize_str)
    _run_migrations_in_memory(conn)
    yield conn
    conn.close()


@pytest.fixture
def db_conn(_db_template):
    # check_same_thread=False necessário: TestClient executa requests em thread ASGI separado
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    _db_template.backup(conn)
    conn.execute("PRAGMA foreign_keys = ON")
    from app.database import _normalize_str

    conn.create_function("normalize", 1, _normalize_str)
    yield conn
    conn.close()


@pytest.fixture
def db_conn_wal(tmp_path):
    """Fixture com WAL mode e arquivo real — para testes de locking e journal_mode."""
    db_path = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 2000")
    _run_migrations_in_memory(conn)
    yield conn
    conn.close()


@pytest.fixture
def travar_banco(db_conn_wal):
    """Devolve uma função que trava o banco de db_conn_wal por outra conexão (BEGIN IMMEDIATE) — para testes de
    banco ocupado. A espera de db_conn_wal cai para 50 ms; a leitura segue livre (WAL) e a trava dura até o fim."""
    db_conn_wal.execute("PRAGMA busy_timeout = 50")
    caminho = db_conn_wal.execute("PRAGMA database_list").fetchone()["file"]
    abertas = []

    def travar():
        outra = sqlite3.connect(caminho)
        outra.execute("BEGIN IMMEDIATE")
        abertas.append(outra)

    yield travar
    for outra in abertas:
        outra.close()


@pytest.fixture(scope="session")
def _db_arquivo_template(tmp_path_factory) -> Path:
    """Arquivo sqlite com as migrations aplicadas 1x por sessão — template para
    db_path_arquivo (evita rodar as ~54 migrations em disco a cada teste)."""
    db_path = tmp_path_factory.mktemp("db_template") / "template.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    from app.database import _normalize_str

    conn.create_function("normalize", 1, _normalize_str)
    _run_migrations_in_memory(conn)
    conn.close()
    return db_path


@pytest.fixture
def db_path_arquivo(tmp_path, _db_arquivo_template) -> Path:
    """Caminho de um banco SQLite real em arquivo (não :memory:), clonado por cópia do
    template migrado — via oficial para testes que precisam de MÚLTIPLAS conexões
    simultâneas a um mesmo arquivo (ex.: dispatcher/workers assíncronos que abrem uma
    conexão por fase via get_connection()). Não usar para testes que só precisam de uma
    única conexão isolada — nesse caso prefira db_conn (T2)."""
    import shutil

    destino = tmp_path / "teste.db"
    shutil.copy(_db_arquivo_template, destino)
    return destino


@pytest.fixture
def db_conn_com_dados(db_conn):
    senha_hash = _SENHA_HASH_TESTE
    db_conn.execute(
        """
        INSERT INTO pessoas (nome_completo, cpf, email)
        VALUES ('Profissional Teste', '00000000000', 'prof@teste.com')
        """
    )
    db_conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (1, 'prof@teste.com', ?, 'administrador')",
        (senha_hash,),
    )
    db_conn.execute("INSERT INTO profissional (usuario_id, ocupacao) VALUES (1, 'Teste')")
    db_conn.execute(
        """
        INSERT INTO pessoas (nome_completo, cpf, email)
        VALUES ('Paciente Teste', '11111111111', 'pac@teste.com')
        """
    )
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db_conn.commit()
    return db_conn


def criar_usuario_com_papel(conn: sqlite3.Connection, papel: str, email: str) -> int:
    """Cria pessoa+usuário com o papel informado — para testes de guarda de rota (403 por papel)."""
    senha_hash = _SENHA_HASH_TESTE
    cur = conn.execute("INSERT INTO pessoas (nome_completo, email) VALUES (?, ?)", (f"Usuario {papel}", email))
    pessoa_id = cur.lastrowid
    cur2 = conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash, papel) VALUES (?, ?, ?, ?)",
        (pessoa_id, email, senha_hash, papel),
    )
    conn.commit()
    return cur2.lastrowid


def consentir_whatsapp(conn: sqlite3.Connection) -> None:
    """Dá o consentimento de WhatsApp a toda pessoa com telefone: sem ele, o código de senha vai por e-mail."""
    conn.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) "
        "SELECT id, telefone, 1, 'sistema' FROM pessoas WHERE telefone IS NOT NULL"
    )
    conn.commit()


def criar_documento_de_modelo(
    modelo_id: int, pessoa_id: int | None, usuario_id: int, variaveis: dict, conn: sqlite3.Connection
) -> int:
    """Cria documento com interpolar_modelo + criar_documento, as funções que a tela usa (item 1.51)."""
    from app.services import documentos as svc_documentos

    dados = svc_documentos.interpolar_modelo(modelo_id, usuario_id, conn)
    conteudo = dados["html"]
    for chave, valor in variaveis.items():
        conteudo = conteudo.replace(f"{{{{{chave}}}}}", str(valor))
    return svc_documentos.criar_documento(
        dados["titulo"],
        conteudo,
        pessoa_id,
        dados["tipos_compativeis"],
        usuario_id,
        conn,
        fonte_cabecalho=dados["fonte_cabecalho"],
    )


# Item 3.39 do painel WhatsApp: em produção get_db fecha a conexão no fim da requisição, e o que a rota gravou sem
# commit se perde; nos testes a conexão é a do próprio teste, que leria o dado como gravado. Toda troca de get_db por
# um gerador sem parâmetros, no app de um TestClient criado no teste, passa a conferir a transação, e a desmontagem
# falha o teste se uma requisição terminou bem deixando aberta uma transação que ela mesma abriu.
_transacoes_abertas: list[str] = []


def _conferir_transacao(override):
    def override_get_db(request: Request = None):
        gerador = override()
        conn = next(gerador)
        aberta_antes = conn.in_transaction
        yield conn
        if not aberta_antes and conn.in_transaction:
            _transacoes_abertas.append(f"{request.method} {request.url.path}" if request else "requisição")
        gerador.close()

    override_get_db.conferida = True
    return override_get_db


# Item 19.159: no Windows, o co_filename pode vir do cache compilado com a letra do disco em outra caixa (c: e C:).
def _mesmo_arquivo(um: str, outro: str) -> bool:
    return os.path.normcase(um) == os.path.normcase(outro)


class _TrocasQueConferem(dict):
    def __setitem__(self, chave, valor):
        from app.dependencies import get_db

        if chave is get_db and not getattr(valor, "conferida", False):
            if inspect.isgeneratorfunction(valor) and not inspect.signature(valor).parameters:
                valor = _conferir_transacao(valor)
            else:
                # Item 3.62 do painel WhatsApp: só o gerador sem parâmetros é embrulhado; o resto passa sem conferência.
                # Item 3.67: o aviso aponta quem trocou, fora deste arquivo, também pelo update, setdefault ou |=.
                quadro, nivel = inspect.currentframe().f_back, 2
                while quadro.f_back is not None and _mesmo_arquivo(quadro.f_code.co_filename, __file__):
                    quadro, nivel = quadro.f_back, nivel + 1
                warnings.warn(
                    f"3.62: troca de get_db sem a conferência da gravação sem commit: {valor!r}", stacklevel=nivel
                )
        super().__setitem__(chave, valor)

    # Itens 3.62 e 3.67 do painel WhatsApp: dict.update, dict.setdefault e o |= não chamam o __setitem__ da subclasse.
    def update(self, *args, **kwargs):
        for chave, valor in dict(*args, **kwargs).items():
            self[chave] = valor

    def setdefault(self, chave, valor=None):
        if chave not in self:
            self[chave] = valor
        return self[chave]

    def __ior__(self, outro):
        self.update(outro)
        return self


@pytest.fixture(autouse=True)
def _transacao_fechada_nas_rotas(monkeypatch):
    criar_cliente = TestClient.__init__

    def __init__(self, app, *args, **kwargs):
        trocas = getattr(app, "dependency_overrides", None)
        if type(trocas) is dict:
            novas = _TrocasQueConferem()
            for chave, valor in trocas.items():
                novas[chave] = valor
            trocas.clear()
            monkeypatch.setattr(app, "dependency_overrides", novas)
        criar_cliente(self, app, *args, **kwargs)

    monkeypatch.setattr(TestClient, "__init__", __init__)
    _transacoes_abertas.clear()
    yield
    abertas = list(_transacoes_abertas)
    _transacoes_abertas.clear()
    if abertas:
        pytest.fail(
            f"3.39: requisição terminou com gravação sem commit (em produção ela se perde): {', '.join(abertas)}"
        )


@pytest.fixture
def client(db_conn):
    from app.dependencies import get_db
    from app.main import app

    def override_get_db():
        yield db_conn

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
    app.dependency_overrides.clear()


def pytest_collection_modifyitems(config, items):
    for item in items:
        if "integration" in item.path.parts:
            item.add_marker(pytest.mark.integration)


# Item 17.36: no Windows o Pango às vezes trava para sempre quando workers do pytest -n auto geram PDF ao mesmo
# tempo. Nos testes, todo PDF do WeasyPrint é gerado um processo por vez (trava em arquivo). Item 17.44: o limite
# conta desde o pedido da trava (espera + PDF) e fica abaixo dos 30 s da T4; quem passa dele sai com a pilha em
# $TEMP/qion_pytest_pdf_<worker>_<pid>.txt.
# Item 19.116: com QION_PYTEST_PDF_MEDIDAS=1, cada processo grava no fim, em
# $TEMP/qion_pytest_pdf_medidas_<worker>_<pid>.txt, quantos PDFs gerou e os tempos de espera pela trava e de PDF.
# No Windows o pedido da trava espera na fila do sistema (LockFileEx): msvcrt.locking(LK_LOCK) tenta de novo só a
# cada 1 s, e o processo que esperava podia ser passado para trás até estourar o limite.
_CAMINHO_TRAVA_PDF = Path(tempfile.gettempdir()) / "qion_pytest_pdf.lock"
_LIMITE_PDF_S = 25
_MEDIDAS_PDF = {"pdfs": 0, "maior_espera_s": 0.0, "soma_espera_s": 0.0, "maior_pdf_s": 0.0, "soma_pdf_s": 0.0}
_relogio = time.monotonic


def _trava_do_windows(arquivo, pedir):
    import ctypes
    import msvcrt
    from ctypes import wintypes

    class _Sobreposto(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_void_p),
            ("InternalHigh", ctypes.c_void_p),
            ("Offset", wintypes.DWORD),
            ("OffsetHigh", wintypes.DWORD),
            ("hEvent", wintypes.HANDLE),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    alca = wintypes.HANDLE(msvcrt.get_osfhandle(arquivo.fileno()))
    faixa = _Sobreposto()
    um, zero = wintypes.DWORD(1), wintypes.DWORD(0)
    if pedir:
        feito = kernel32.LockFileEx(alca, wintypes.DWORD(2), zero, um, zero, ctypes.byref(faixa))
    else:
        feito = kernel32.UnlockFileEx(alca, zero, um, zero, ctypes.byref(faixa))
    if not feito:
        raise ctypes.WinError(ctypes.get_last_error())


def _pedir_trava(arquivo):
    if os.name == "nt":
        _trava_do_windows(arquivo, True)
    else:
        import fcntl

        fcntl.flock(arquivo.fileno(), fcntl.LOCK_EX)


def _soltar_trava(arquivo):
    if os.name == "nt":
        _trava_do_windows(arquivo, False)
    else:
        import fcntl

        fcntl.flock(arquivo.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def trava_entre_processos(caminho: Path):
    with open(caminho, "a+b") as arquivo:
        _pedir_trava(arquivo)
        try:
            yield
        finally:
            _soltar_trava(arquivo)


def _fechar_pilha_pdf(pilha):
    pilha.close()
    caminho = Path(pilha.name)
    if caminho.stat().st_size == 0:
        caminho.unlink()


def _anotar_medida_pdf(espera_s, pdf_s):
    _MEDIDAS_PDF["pdfs"] += 1
    _MEDIDAS_PDF["maior_espera_s"] = max(_MEDIDAS_PDF["maior_espera_s"], espera_s)
    _MEDIDAS_PDF["soma_espera_s"] += espera_s
    _MEDIDAS_PDF["maior_pdf_s"] = max(_MEDIDAS_PDF["maior_pdf_s"], pdf_s)
    _MEDIDAS_PDF["soma_pdf_s"] += pdf_s


def _gravar_medidas_pdf(caminho: Path):
    if not _MEDIDAS_PDF["pdfs"]:
        return
    linha = (
        "pdfs={pdfs} maior_espera_s={maior_espera_s:.3f} soma_espera_s={soma_espera_s:.3f} "
        "maior_pdf_s={maior_pdf_s:.3f} soma_pdf_s={soma_pdf_s:.3f}\n"
    )
    caminho.write_text(linha.format(**_MEDIDAS_PDF), encoding="utf-8")


def pytest_collection_finish(session):
    if session.config.option.collectonly or not session.items:
        return
    try:
        import weasyprint
    except (ImportError, OSError):
        return
    worker = os.environ.get("PYTEST_XDIST_WORKER", "unico")
    pilha = open(Path(tempfile.gettempdir()) / f"qion_pytest_pdf_{worker}_{os.getpid()}.txt", "w", encoding="utf-8")
    session.config.add_cleanup(functools.partial(_fechar_pilha_pdf, pilha))
    if os.environ.get("QION_PYTEST_PDF_MEDIDAS") == "1":
        medidas = Path(tempfile.gettempdir()) / f"qion_pytest_pdf_medidas_{worker}_{os.getpid()}.txt"
        session.config.add_cleanup(functools.partial(_gravar_medidas_pdf, medidas))
    original = weasyprint.HTML.write_pdf

    @functools.wraps(original)
    def write_pdf(self, *args, **kwargs):
        faulthandler.dump_traceback_later(_LIMITE_PDF_S, exit=True, file=pilha)
        pedido = _relogio()
        try:
            with trava_entre_processos(_CAMINHO_TRAVA_PDF):
                obtida = _relogio()
                try:
                    return original(self, *args, **kwargs)
                finally:
                    _anotar_medida_pdf(obtida - pedido, _relogio() - obtida)
        finally:
            faulthandler.cancel_dump_traceback_later()

    weasyprint.HTML.write_pdf = write_pdf


@pytest.fixture
def client_autenticado(db_conn_com_dados):
    from app.dependencies import criar_cookie_sessao, get_db
    from app.main import app

    def override_get_db():
        yield db_conn_com_dados

    app.dependency_overrides[get_db] = override_get_db
    token = criar_cookie_sessao(1)
    try:
        with TestClient(app, raise_server_exceptions=False) as c:
            c.cookies.set("qion_session", token)
            yield c
    finally:
        app.dependency_overrides.clear()
