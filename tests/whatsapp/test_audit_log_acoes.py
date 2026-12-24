import ast
import json
import re
from pathlib import Path

from app.whatsapp import audit_log, optin_manager, webhook_handler

APP = Path(__file__).resolve().parents[2] / "app"
_MODULO = "app.whatsapp.audit_log"
_FUNCOES_DE_GRAVACAO = {"registrar", "registrar_na_transacao"}
_INSERT_DIRETO = re.compile(r"INSERT\s+(?:OR\s+\w+\s+)?INTO\s+wapp_audit_log", re.IGNORECASE)


def _arquivos_do_app():
    return sorted(APP.rglob("*.py"))


def _relativo(caminho):
    return caminho.relative_to(APP.parent).as_posix()


def _acao(chamada):
    if chamada.args:
        return chamada.args[0]
    return next((k.value for k in chamada.keywords if k.arg == "acao"), None)


# Item 19.128: o nome audit_log só conta quando vem do pacote app.whatsapp, direto ou pelo próprio pacote.
def _nomes_da_auditoria(arvore):
    modulos = {_MODULO}
    funcoes = {}
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            modulos.update(a.asname for a in no.names if a.name == _MODULO and a.asname)
            modulos.update(f"{a.asname}.audit_log" for a in no.names if a.name == "app.whatsapp" and a.asname)
        elif isinstance(no, ast.ImportFrom) and no.module == "app":
            modulos.update(f"{a.asname or a.name}.audit_log" for a in no.names if a.name == "whatsapp")
        elif isinstance(no, ast.ImportFrom) and (no.module == "app.whatsapp" or (no.level == 1 and no.module is None)):
            modulos.update(a.asname or a.name for a in no.names if a.name == "audit_log")
        elif isinstance(no, ast.ImportFrom) and (no.module == _MODULO or (no.level == 1 and no.module == "audit_log")):
            for a in no.names:
                nomes = _FUNCOES_DE_GRAVACAO if a.name == "*" else {a.name} & _FUNCOES_DE_GRAVACAO
                funcoes.update({a.asname or nome: nome for nome in nomes})
    return modulos, funcoes


def _grava_auditoria(funcao, modulos, funcoes):
    if isinstance(funcao, ast.Name):
        return funcao.id in funcoes
    return (
        isinstance(funcao, ast.Attribute)
        and funcao.attr in _FUNCOES_DE_GRAVACAO
        and ast.unparse(funcao.value) in modulos
    )


# Item 19.127: fontes = pares (caminho relativo, texto); sem fontes, lê os arquivos de app/.
def _chamadas_de_auditoria(fontes=None):
    if fontes is None:
        fontes = ((_relativo(caminho), caminho.read_text(encoding="utf-8")) for caminho in _arquivos_do_app())
    for arquivo, texto in fontes:
        arvore = ast.parse(texto)
        modulos, funcoes = _nomes_da_auditoria(arvore)
        for no in ast.walk(arvore):
            if isinstance(no, ast.Call) and _grava_auditoria(no.func, modulos, funcoes):
                yield arquivo, no.lineno, _acao(no)


def test_acoes_da_lista_nao_se_repetem():
    assert len(audit_log.ACOES) == len(set(audit_log.ACOES))


def test_toda_acao_gravada_pelo_codigo_esta_na_lista_e_a_lista_nao_sobra():
    gravadas = set(webhook_handler.ACAO_POR_STATUS.values())
    sem_texto_fixo = []
    sem_acao = []
    for arquivo, linha, argumento in _chamadas_de_auditoria():
        if argumento is None:
            sem_acao.append(f"{arquivo}:{linha}")
        elif isinstance(argumento, ast.Constant) and isinstance(argumento.value, str):
            gravadas.add(argumento.value)
        else:
            sem_texto_fixo.append((arquivo, ast.unparse(argumento)))

    assert sem_acao == [], f"gravação da auditoria sem a ação: {sem_acao}"
    assert sem_texto_fixo == [("app/whatsapp/webhook_handler.py", "acao")]
    assert gravadas == set(audit_log.ACOES)


def test_so_o_audit_log_grava_direto_na_tabela():
    diretos = [
        _relativo(caminho)
        for caminho in _arquivos_do_app()
        if _INSERT_DIRETO.search(caminho.read_text(encoding="utf-8"))
    ]

    assert diretos == ["app/whatsapp/audit_log.py"]


def test_optin_da_importacao_grava_a_mesma_auditoria(db_conn):
    pessoa_id = db_conn.execute(
        "INSERT INTO pessoas (nome_completo, telefone) VALUES ('Pessoa Auditoria', '(31) 98429-4661')"
    ).lastrowid

    optin_manager.registrar_optin_sync(pessoa_id, "+5531984294661", "importacao", None, db_conn)

    linhas = db_conn.execute("SELECT acao, pessoa_id, detalhe FROM wapp_audit_log ORDER BY id").fetchall()
    assert [(r["acao"], r["pessoa_id"]) for r in linhas] == [("optin_registrado", pessoa_id)]
    assert json.loads(linhas[0]["detalhe"]) == {"numero": "+5531984294661", "origem": "importacao"}


# Item 19.127: a guarda vê a gravação por import direto da função e por outro nome do módulo.
def test_guarda_ve_import_direto_da_funcao_e_nome_trocado():
    fonte = (
        "from app.whatsapp.audit_log import registrar, registrar_na_transacao as gravar\n"
        "async def f(conn):\n"
        "    await registrar('acao_a', conn=conn)\n"
        "    gravar('acao_b', conn=conn)\n"
    )

    chamadas = _chamadas_de_auditoria(fontes=[("app/x.py", fonte)])

    assert sorted((a, linha, ast.unparse(acao)) for a, linha, acao in chamadas) == [
        ("app/x.py", 3, "'acao_a'"),
        ("app/x.py", 4, "'acao_b'"),
    ]


def test_guarda_ve_o_modulo_com_outro_nome():
    fonte = (
        "import app.whatsapp.audit_log\n"
        "import app.whatsapp.audit_log as auditoria\n"
        "from app.whatsapp import audit_log as al\n"
        "def f(conn):\n"
        "    al.registrar_na_transacao('acao_a', conn=conn)\n"
        "    auditoria.registrar_na_transacao('acao_b', conn=conn)\n"
        "    app.whatsapp.audit_log.registrar_na_transacao(acao='acao_c', conn=conn)\n"
    )

    chamadas = _chamadas_de_auditoria(fontes=[("app/x.py", fonte)])

    assert sorted((a, linha, ast.unparse(acao)) for a, linha, acao in chamadas) == [
        ("app/x.py", 5, "'acao_a'"),
        ("app/x.py", 6, "'acao_b'"),
        ("app/x.py", 7, "'acao_c'"),
    ]


def test_guarda_nao_confunde_outra_funcao_registrar():
    fonte = (
        "from app.repositories import outro_modulo\n"
        "from outro_pacote import audit_log\n"
        "def f(conn):\n"
        "    outro_modulo.registrar('nao_e_auditoria', conn)\n"
        "    registrar('tambem_nao')\n"
        "    audit_log.registrar('de_outro_pacote')\n"
    )

    assert list(_chamadas_de_auditoria(fontes=[("app/x.py", fonte)])) == []


# Item 19.128: o módulo também é visto pelo pacote whatsapp importado, com ou sem outro nome.
def test_guarda_ve_o_modulo_pelo_pacote_whatsapp():
    fonte = (
        "from app import whatsapp\n"
        "import app.whatsapp as wa\n"
        "def f(conn):\n"
        "    whatsapp.audit_log.registrar_na_transacao('acao_a', conn=conn)\n"
        "    wa.audit_log.registrar_na_transacao('acao_b', conn=conn)\n"
    )

    chamadas = _chamadas_de_auditoria(fontes=[("app/x.py", fonte)])

    assert sorted((a, linha, ast.unparse(acao)) for a, linha, acao in chamadas) == [
        ("app/x.py", 4, "'acao_a'"),
        ("app/x.py", 5, "'acao_b'"),
    ]


def test_guarda_aponta_a_chamada_sem_a_acao():
    fonte = "from app.whatsapp import audit_log\ndef f(conn):\n    audit_log.registrar_na_transacao(conn=conn)\n"

    assert list(_chamadas_de_auditoria(fontes=[("app/x.py", fonte)])) == [("app/x.py", 3, None)]
