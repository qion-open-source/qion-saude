import io
import json
import sqlite3
from pathlib import Path

from PIL import Image, ImageOps

from app import marca
from app.repositories import marca as repo_marca
from app.services import auditoria
from app.services.arquivos_util import MAX_BYTES_IMAGEM, ImagemGrandeDemais, abrir_imagem
from app.settings import settings
from app.sync.paths_frozen import pasta_quion

MSG_NOME_INVALIDO = (
    "O nome precisa ter de 2 a 20 caracteres, começar por letra ou número e usar só letras, números, espaço e . & ' -"
)


MAX_BYTES = MAX_BYTES_IMAGEM
LADO_ICONE_MIN = 512
ALTURA_LOGO_MIN = 80
ALTURA_LOGO_GRAVADA = 160
# JPEG de celular com 2 imagens abre no Pillow como MPO.
_FORMATOS = ("PNG", "JPEG", "MPO", "WEBP")
_PADRAO_DIR = Path(__file__).resolve().parent.parent / "static" / "img" / "marca"
MSG_SEM_IMAGEM = "Escolha o ícone, o logotipo ou os dois."
MSG_SEM_PREVIA = "Não há prévia para aplicar. Envie o ícone, o logotipo ou os dois."
MSG_SEM_IMAGENS_DA_TELA = "As imagens já são as da instalação."
MSG_ICONE = "Ícone: a imagem precisa ser quadrada, com pelo menos 512 × 512 pixels."
MSG_LOGO = "Logotipo: a imagem precisa ter pelo menos 80 pixels de altura e ser de 2 a 5 vezes mais larga que alta."
_NOMES_PREVIA = "arquivos.json"
NOME_ARQUIVO_MAX = 100


def nome_gravado(conn: sqlite3.Connection) -> str | None:
    return marca.normalizar_nome(repo_marca.buscar_nome(conn))


def carregar(conn: sqlite3.Connection) -> None:
    marca.definir_nome_tela(nome_gravado(conn))
    marca.definir_imagens_tela(*repo_marca.buscar_imagens(conn))


def alterar_nome(valor: str | None, usuario_id: int, conn: sqlite3.Connection) -> None:
    nome = None
    if valor is not None:
        nome = marca.normalizar_nome(valor)
        if nome is None:
            raise ValueError(MSG_NOME_INVALIDO)
    try:
        conn.execute("BEGIN IMMEDIATE")
        antes = repo_marca.buscar_nome(conn)
        if antes != nome:
            repo_marca.gravar_nome(nome, conn)
            auditoria.registrar(
                conn,
                usuario_id,
                "UPDATE",
                "marca_config",
                1,
                antes={"nome": antes},
                depois={"nome": nome},
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    marca.definir_nome_tela(nome)


def pasta_imagens() -> Path:
    return pasta_quion() / "uploads_perfil" / "marca_sistema"


def caminho_imagem(arquivo: str) -> Path:
    if marca.imagens_da_tela():
        da_tela = pasta_imagens() / "ativa" / arquivo
        if da_tela.is_file():
            return da_tela
    if settings.marca_dir:
        return Path(settings.marca_dir) / arquivo
    return _PADRAO_DIR / arquivo


def arquivos_aplicados(conn: sqlite3.Connection) -> dict[str, str | None]:
    icone, logo = repo_marca.buscar_arquivos(conn)
    return {"icone": icone, "logo": logo}


def arquivos_previa() -> dict[str, str | None]:
    try:
        dados = json.loads((pasta_imagens() / "pendente" / _NOMES_PREVIA).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        dados = {}
    if not isinstance(dados, dict):
        dados = {}
    return {"icone": dados.get("icone"), "logo": dados.get("logo")}


def _nome_do_arquivo(nome: str) -> str:
    return Path(nome.replace("\\", "/")).name.strip()[:NOME_ARQUIVO_MAX] or "imagem"


def tem_previa() -> bool:
    return all((pasta_imagens() / "pendente" / nome).is_file() for nome in marca.ARQUIVOS_MARCA)


def arquivo_previa(arquivo: str) -> Path | None:
    caminho = pasta_imagens() / "pendente" / arquivo
    return caminho if arquivo in marca.ARQUIVOS_MARCA and caminho.is_file() else None


def _abrir(conteudo: bytes, rotulo: str) -> Image.Image:
    if len(conteudo) > MAX_BYTES:
        raise ValueError(f"{rotulo}: o arquivo passa de 2 MB.")
    try:
        img = abrir_imagem(conteudo)
        formato = img.format
        img.load()
    except ImagemGrandeDemais as e:
        raise ValueError(f"{rotulo}: {e}") from e
    except Exception as e:
        raise ValueError(f"{rotulo}: use uma imagem PNG, JPEG ou WebP.") from e
    if formato not in _FORMATOS:
        raise ValueError(f"{rotulo}: use uma imagem PNG, JPEG ou WebP.")
    return ImageOps.exif_transpose(img).convert("RGBA")


def _png(img: Image.Image) -> bytes:
    saida = io.BytesIO()
    img.save(saida, format="PNG", optimize=True)
    return saida.getvalue()


def _arquivos_do_icone(conteudo: bytes) -> dict[str, bytes]:
    img = _abrir(conteudo, "Ícone")
    if img.width != img.height or img.width < LADO_ICONE_MIN:
        raise ValueError(MSG_ICONE)
    grande = _png(img.resize((512, 512), Image.LANCZOS))
    return {
        "icone.png": grande,
        "icon-512.png": grande,
        "icon-192.png": _png(img.resize((192, 192), Image.LANCZOS)),
        "favicon.png": _png(img.resize((32, 32), Image.LANCZOS)),
    }


def _arquivos_do_logo(conteudo: bytes) -> dict[str, bytes]:
    img = _abrir(conteudo, "Logotipo")
    if img.height < ALTURA_LOGO_MIN or not 2 <= img.width / img.height <= 5:
        raise ValueError(MSG_LOGO)
    if img.height > ALTURA_LOGO_GRAVADA:
        largura = round(img.width * ALTURA_LOGO_GRAVADA / img.height)
        img = img.resize((largura, ALTURA_LOGO_GRAVADA), Image.LANCZOS)
    return {"logo.png": _png(img)}


def _gravar(pasta: Path, arquivo: str, conteudo: bytes) -> None:
    temporario = pasta / f"{arquivo}.tmp"
    temporario.write_bytes(conteudo)
    temporario.replace(pasta / arquivo)


def preparar_previa(icone: bytes | None, logo: bytes | None, icone_nome: str = "", logo_nome: str = "") -> None:
    if not icone and not logo:
        raise ValueError(MSG_SEM_IMAGEM)
    novos = {}
    if icone:
        novos.update(_arquivos_do_icone(icone))
    if logo:
        novos.update(_arquivos_do_logo(logo))
    pendente = pasta_imagens() / "pendente"
    pendente.mkdir(parents=True, exist_ok=True)
    ja_tinha = tem_previa()
    nomes = arquivos_previa() if ja_tinha else {"icone": None, "logo": None}
    for arquivo in marca.ARQUIVOS_MARCA:
        if arquivo in novos:
            _gravar(pendente, arquivo, novos[arquivo])
        elif not ja_tinha:
            _gravar(pendente, arquivo, caminho_imagem(arquivo).read_bytes())
    if icone:
        nomes["icone"] = _nome_do_arquivo(icone_nome)
    if logo:
        nomes["logo"] = _nome_do_arquivo(logo_nome)
    _gravar(pendente, _NOMES_PREVIA, json.dumps(nomes, ensure_ascii=False).encode("utf-8"))


def descartar_previa() -> None:
    for arquivo in (*marca.ARQUIVOS_MARCA, _NOMES_PREVIA):
        (pasta_imagens() / "pendente" / arquivo).unlink(missing_ok=True)


def _gravar_imagens(tela: bool, usuario_id: int, conn: sqlite3.Connection, nomes: dict | None = None) -> None:
    try:
        conn.execute("BEGIN IMMEDIATE")
        antes_tela, antes_versao = repo_marca.buscar_imagens(conn)
        antes_icone, antes_logo = repo_marca.buscar_arquivos(conn)
        depois_versao = antes_versao + 1
        depois_icone = (nomes["icone"] or antes_icone) if nomes else None
        depois_logo = (nomes["logo"] or antes_logo) if nomes else None
        repo_marca.gravar_imagens(tela, depois_versao, conn)
        repo_marca.gravar_arquivos(depois_icone, depois_logo, conn)
        auditoria.registrar(
            conn,
            usuario_id,
            "UPDATE",
            "marca_config",
            1,
            antes={
                "imagens_tela": antes_tela,
                "imagens_versao": antes_versao,
                "icone_arquivo": antes_icone,
                "logo_arquivo": antes_logo,
            },
            depois={
                "imagens_tela": tela,
                "imagens_versao": depois_versao,
                "icone_arquivo": depois_icone,
                "logo_arquivo": depois_logo,
            },
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    marca.definir_imagens_tela(tela, depois_versao)


def aplicar_imagens(usuario_id: int, conn: sqlite3.Connection) -> None:
    if not tem_previa():
        raise ValueError(MSG_SEM_PREVIA)
    nomes = arquivos_previa()
    ativa = pasta_imagens() / "ativa"
    ativa.mkdir(parents=True, exist_ok=True)
    for arquivo in marca.ARQUIVOS_MARCA:
        _gravar(ativa, arquivo, (pasta_imagens() / "pendente" / arquivo).read_bytes())
    _gravar_imagens(True, usuario_id, conn, nomes)
    descartar_previa()


def restaurar_imagens(usuario_id: int, conn: sqlite3.Connection) -> None:
    if not marca.imagens_da_tela():
        raise ValueError(MSG_SEM_IMAGENS_DA_TELA)
    _gravar_imagens(False, usuario_id, conn)
    for arquivo in marca.ARQUIVOS_MARCA:
        (pasta_imagens() / "ativa" / arquivo).unlink(missing_ok=True)
