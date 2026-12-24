import base64
import hashlib
import io
import logging
import secrets
import sqlite3
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from app.marca import nome_sistema
from app.repositories import documentos as repo
from app.repositories import documentos_arquivos as repo_arq
from app.repositories import identity as repo_identity
from app.services import auditoria
from app.services.documentos import pode_ler_documento, resolver_variaveis_pdf
from app.services.html_seguro import limpar_html_rico as _sanitize
from app.services.pdf_utils import resolver_imagens_editor_pdf, resolver_imagens_perfil_pdf
from app.settings import settings
from app.sync.paths_frozen import pasta_quion

_log = logging.getLogger(__name__)

_MSG_PDF_DESATUALIZADO = "O documento mudou enquanto o PDF era gerado. Abra o documento de novo e tente outra vez."
_CAMPOS_DO_PDF = ("status", "atualizado_em", "titulo", "conteudo", "numero_documento", "codigo_verificacao_qr")
_APP_DIR = Path(__file__).parent.parent
_TEMPLATES_DIR = _APP_DIR / "templates"
_JINJA_ENV = Environment(loader=FileSystemLoader(str(_TEMPLATES_DIR)), autoescape=True)
_JINJA_ENV.globals["nome_sistema"] = nome_sistema


def _resolver_imagens_pdf(variaveis: dict) -> dict:
    """Resolve <img> de logomarca/assinatura para URI de arquivo local (WeasyPrint
    não resolve as rotas autenticadas que servem essas imagens)."""
    result = dict(variaveis)
    for key in ("cabecalho_logomarca", "assinatura_imagem"):
        val = result.get(key, "")
        if val:
            result[key] = resolver_imagens_perfil_pdf(val)
    return result


def _renderizar_html(variaveis: dict) -> str:
    return _JINJA_ENV.get_template("documentos/pdf.html").render(**variaveis)


def _gerar_qrcode_data_uri(url: str) -> str:
    import qrcode  # lazy: lib pura Python, sem dependências nativas
    import qrcode.constants

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=4,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _gerar_bytes_pdf(html: str) -> bytes:
    from app.services.pdf_utils import gerar_bytes_pdf

    return gerar_bytes_pdf(html)


def _caminho_pdf(pessoa_id: int, doc_id: int, numero_documento: str) -> Path:
    numero_safe = numero_documento.replace("/", "-")
    return pasta_quion() / "documentos" / str(pessoa_id) / f"doc_{doc_id}_{numero_safe}.pdf"


def _validar_documento_para_pdf(documento_id: int, usuario_id: int, conn: sqlite3.Connection, papel: str) -> dict:
    doc = repo.buscar_por_id(documento_id, conn)
    if not doc:
        raise ValueError("Documento não encontrado")
    if not pode_ler_documento(doc, usuario_id, papel, conn):
        raise ValueError("Acesso negado")
    if doc["status"] not in ("finalizado", "assinado"):
        raise ValueError("Apenas documentos finalizados ou assinados podem ser impressos")
    return dict(doc)


def _montar_variaveis_autenticacao(doc: dict, incluir_autenticacao_digital: bool) -> dict:
    if not incluir_autenticacao_digital:
        return {
            "qrcode_url": "",
            "qrcode_data_uri": "",
            "url_baixar_direto": "",
            "codigo_verificacao_qr": "",
            "qrcode_iti_data_uri": "",
        }

    base_url = settings.public_base_url.rstrip("/") or f"http://{settings.host}:{settings.port}"
    origem = "QUION_PUBLIC_BASE_URL" if settings.public_base_url else "bind interno (fallback)"
    _log.info("QR/link de verificação: base_url=%s origem=%s doc_id=%s", base_url, origem, doc["id"])
    hash_assinatura = doc.get("hash_assinatura") or ""
    qr_url = f"{base_url}/documentos/{doc['id']}/verificar?hash={hash_assinatura}" if hash_assinatura else ""
    codigo_verificacao_qr = doc.get("codigo_verificacao_qr") or ""
    url_baixar_direto = (
        f"{base_url}/documentos/{doc['id']}/baixar-icp?hash={hash_assinatura}" if hash_assinatura else ""
    )
    qr_iti_url = (
        f"{base_url}/documentos/{doc['id']}/validar-qr/{hash_assinatura}"
        if hash_assinatura and codigo_verificacao_qr
        else ""
    )
    return {
        "qrcode_url": qr_url,
        "qrcode_data_uri": _gerar_qrcode_data_uri(qr_url) if qr_url else "",
        "url_baixar_direto": url_baixar_direto,
        "codigo_verificacao_qr": codigo_verificacao_qr,
        "qrcode_iti_data_uri": _gerar_qrcode_data_uri(qr_iti_url) if qr_iti_url else "",
    }


def _montar_html_pdf(
    doc: dict, usuario_id: int, conn: sqlite3.Connection, *, incluir_autenticacao_digital: bool
) -> str:
    admin_id = repo_identity.buscar_id_administrador_ativo(conn)
    variaveis = resolver_variaveis_pdf(
        admin_id or usuario_id, doc["fonte_cabecalho"], doc, conn, usuario_id_profissional=doc["usuario_id"]
    )
    variaveis["conteudo_documento"] = resolver_imagens_editor_pdf(_sanitize(variaveis.get("conteudo_documento") or ""))
    variaveis = _resolver_imagens_pdf(variaveis)
    variaveis.update(_montar_variaveis_autenticacao(doc, incluir_autenticacao_digital))
    return _renderizar_html(variaveis)


def gerar_pdf_para_assinatura_icp(
    documento_id: int,
    usuario_id: int,
    conn: sqlite3.Connection,
    papel: str = "profissional",
) -> bytes:
    """Gera o PDF-base (com QR/validação ITI) para a assinatura ICP. Não toca
    documentos_arquivos nem disco — persistência é responsabilidade de assinar_icp."""
    doc = _validar_documento_para_pdf(documento_id, usuario_id, conn, papel)
    html = _montar_html_pdf(doc, usuario_id, conn, incluir_autenticacao_digital=True)
    return _gerar_bytes_pdf(html)


def gerar_pdf(
    documento_id: int,
    usuario_id: int,
    conn: sqlite3.Connection,
    papel: str = "profissional",
) -> Path:
    doc = _validar_documento_para_pdf(documento_id, usuario_id, conn, papel)

    # Idempotência: retorna PDF existente se arquivo ainda presente em disco
    vigente = repo_arq.buscar_vigente_impressao(documento_id, conn)
    if vigente:
        caminho = pasta_quion() / vigente["caminho"]
        if caminho.exists():
            return caminho

    html = _montar_html_pdf(doc, usuario_id, conn, incluir_autenticacao_digital=False)
    pdf_bytes = _gerar_bytes_pdf(html)
    pdf_hash = hashlib.sha256(pdf_bytes).hexdigest()

    numero = doc.get("numero_documento") or str(documento_id)
    caminho = _caminho_pdf(doc["pessoa_id"], documento_id, numero)
    caminho.parent.mkdir(parents=True, exist_ok=True)

    tmp = caminho.with_name(f"{caminho.name}.{secrets.token_hex(8)}.tmp")
    tmp.write_bytes(pdf_bytes)

    caminho_relativo = str(caminho.relative_to(pasta_quion())).replace("\\", "/")

    try:
        conn.execute("BEGIN IMMEDIATE")
        # Item 1.29: outro pedido pode ter reaberto, cancelado ou mudado o documento enquanto o PDF era gerado.
        atual = repo.buscar_por_id(documento_id, conn)
        if not atual or any(atual[campo] != doc[campo] for campo in _CAMPOS_DO_PDF):
            raise ValueError(_MSG_PDF_DESATUALIZADO)
        antes = repo_arq.buscar_vigente_impressao(documento_id, conn)
        repo_arq.remover_impressao(documento_id, conn)
        arquivo_id = repo_arq.criar(
            {
                "documento_id": documento_id,
                "tipo": "impressao",
                "caminho": caminho_relativo,
                "hash": pdf_hash,
            },
            conn,
        )
        auditoria.registrar(
            conn,
            usuario_id,
            "UPDATE",
            "documentos_arquivos",
            documento_id,
            antes=dict(antes) if antes else None,
            depois=dict(repo_arq.buscar_por_id(arquivo_id, conn)),
        )
        tmp.replace(caminho)
        conn.commit()
    except Exception:
        conn.rollback()
        tmp.unlink(missing_ok=True)
        raise

    return caminho
