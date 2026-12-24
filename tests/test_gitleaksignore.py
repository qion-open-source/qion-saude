from pathlib import Path

_RAIZ = Path(__file__).parent.parent
_IGNORE = _RAIZ / ".gitleaksignore"

# Entrada do snapshot (gitleaks dir) -> trecho curto que só a linha marcada tem (nunca o valor inteiro).
# Linha movida: corrija o número no .gitleaksignore. Entrada nova: acrescente aqui o trecho conferido.
_TRECHOS = {
    "tests/deploy/test_deploy_key_github.py:private-key:30": "privada.startswith(",
    "tests/deploy/test_provisionamento_comum.py:private-key:16": "_PRIVADA_FALSA = ",
    "tests/routers/test_email_config.py:generic-api-key:89": '"outro_segredo_em_claro_456", "remetente_email"',
    "tests/routers/test_whatsapp_config.py:generic-api-key:82": '"outro_segredo_em_claro_456", "wapp_phone_id"',
}


def _entradas_do_snapshot() -> list[str]:
    entradas = []
    for linha in _IGNORE.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        prefixo = linha.split(":", 1)[0]
        if len(prefixo) == 40 and all(c in "0123456789abcdef" for c in prefixo):
            continue
        entradas.append(linha)
    return entradas


def _linhas(arquivo: str) -> list[str]:
    return (_RAIZ / arquivo).read_text(encoding="utf-8").splitlines()


def test_gitleaksignore_snapshot_tem_so_as_entradas_conferidas_quando_arquivo_lido():
    assert sorted(_entradas_do_snapshot()) == sorted(_TRECHOS)


def test_gitleaksignore_entrada_aponta_a_linha_com_o_trecho_conferido_quando_arquivo_lido():
    for entrada, trecho in _TRECHOS.items():
        arquivo, _regra, numero = entrada.rsplit(":", 2)
        linhas = _linhas(arquivo)
        assert int(numero) <= len(linhas), entrada
        assert trecho in linhas[int(numero) - 1], entrada


def test_gitleaksignore_trecho_conferido_aparece_numa_unica_linha_quando_arquivo_lido():
    for entrada, trecho in _TRECHOS.items():
        arquivo = entrada.split(":", 1)[0]
        assert sum(trecho in linha for linha in _linhas(arquivo)) == 1, entrada
