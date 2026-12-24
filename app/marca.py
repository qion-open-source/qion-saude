import unicodedata

from app.settings import settings

NOME_PADRAO = "QiON"
NOME_MIN = 2
NOME_MAX = 20
ARQUIVOS_MARCA = ("icone.png", "logo.png", "favicon.png", "icon-192.png", "icon-512.png")
_PONTUACAO_PERMITIDA = frozenset(" .&'-")
_TELA: dict[str, str | None] = {"nome": None}
_IMAGENS: dict[str, bool | int] = {"tela": False, "versao": 0}


def normalizar_nome(valor: str) -> str | None:
    if any(unicodedata.category(c).startswith("C") for c in valor or ""):
        return None
    nome = " ".join(unicodedata.normalize("NFC", valor or "").split())
    if not NOME_MIN <= len(nome) <= NOME_MAX or not nome[0].isalnum():
        return None
    if any(not (c.isalnum() or c in _PONTUACAO_PERMITIDA) for c in nome):
        return None
    return nome


def nome_instalacao() -> str:
    return normalizar_nome(settings.marca_nome) or NOME_PADRAO


def nome_sistema() -> str:
    return normalizar_nome(_TELA["nome"]) or nome_instalacao()


def definir_nome_tela(valor: str | None) -> None:
    _TELA["nome"] = valor


def definir_imagens_tela(tela: bool, versao: int) -> None:
    _IMAGENS["tela"] = tela
    _IMAGENS["versao"] = versao


def imagens_da_tela() -> bool:
    return bool(_IMAGENS["tela"])


def versao_imagens() -> int:
    return int(_IMAGENS["versao"])


def nome_suporte() -> str:
    return normalizar_nome(settings.suporte_nome) or NOME_PADRAO
