import hashlib
import io
import logging
import secrets
import sqlite3
from pathlib import Path

import anyio.to_thread

from app.marca import nome_sistema
from app.repositories import documentos as repo_doc
from app.repositories import documentos_arquivos as repo_arq
from app.services import auditoria
from app.services import certificados_icp as svc_cert
from app.services import documentos_pdf as svc_pdf
from app.settings import settings
from app.sync.paths_frozen import pasta_quion

_log = logging.getLogger(__name__)

_MSG_ASSINATURA_DESATUALIZADA = (
    "O documento ou o certificado mudou enquanto a assinatura era feita. Abra o documento de novo e tente outra vez."
)
MSG_CERTIFICADO_VENCIDO = "Certificado digital vencido. Importe um novo em Certificado digital."
_CAMPOS_ASSINADOS = ("titulo", "conteudo", "atualizado_em", "numero_documento", "codigo_verificacao_qr")


def _caminho_icp(pessoa_id: int, doc_id: int, numero_documento: str) -> Path:
    numero_safe = numero_documento.replace("/", "-")
    return pasta_quion() / "documentos" / str(pessoa_id) / f"doc_{doc_id}_{numero_safe}_icp.pdf"


def _carregar_trust_bundle() -> list[bytes] | None:
    """Carrega certificados raiz ICP-Brasil de um PEM configurado. Retorna lista de DER ou None."""
    from app.services.icp_trust import carregar_certificados_pem

    path = settings.icp_trust_bundle_path
    if not path:
        return None
    return carregar_certificados_pem(path)


def _emitido_por(cert, emissor) -> bool:
    try:
        cert.verify_directly_issued_by(emissor)
    except Exception:
        return False
    return True


def _encadeia_nas_raizes(signer, trust_roots: list[bytes]) -> bool:
    """O LTV busca na rede os endereços escritos nos certificados (emissor e revogação). Só vale buscar quando a
    cadeia do certificado de quem assina, com as ACs que vieram no PFX, termina numa raiz do pacote ICP-Brasil:
    num certificado feito pelo próprio usuário, o endereço é dele (item 25.5)."""
    from cryptography import x509

    try:
        atual = x509.load_der_x509_certificate(signer.signing_cert.dump())
        outros = [x509.load_der_x509_certificate(c.dump()) for c in signer.cert_registry]
        raizes = [x509.load_der_x509_certificate(r) for r in trust_roots]
    except Exception:
        return False
    for _ in range(8):
        if any(_emitido_por(atual, raiz) for raiz in raizes):
            return True
        emissor = next((c for c in outros if c != atual and _emitido_por(atual, c)), None)
        if emissor is None:
            return False
        atual = emissor
    return False


async def _adicionar_ltv(pdf_bytes: bytes, trust_roots: list[bytes]) -> bytes:
    """Adiciona dados LTV ao PDF assinado usando raízes ICP-Brasil fornecidas."""
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.validation import ValidationContext, async_add_validation_info

    reader = PdfFileReader(io.BytesIO(pdf_bytes))
    sigs = list(reader.embedded_regular_signatures)
    if not sigs:
        return pdf_bytes

    val_ctx = ValidationContext(
        trust_roots=trust_roots,
        allow_fetching=True,
        revocation_mode="soft-fail",
    )
    output = io.BytesIO()
    await async_add_validation_info(sigs[0], val_ctx, output=output)
    output.seek(0)
    return output.read()


async def _assinar_pades(pdf_bytes: bytes, signer, tsa_url: str) -> tuple[bytes, str]:
    """Assina PDF com pyHanko. Tenta PAdES B-T/B-LT (TSA); fallback para B-B."""
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import timestamps
    from pyhanko.sign.signers import PdfSignatureMetadata, PdfSigner
    from pyhanko.sign.timestamps import TimestampRequestError

    async def _sign_base(with_tsa: bool) -> bytes:
        timestamper = timestamps.HTTPTimeStamper(url=tsa_url) if with_tsa else None
        meta = PdfSignatureMetadata(
            field_name="Signature",
            reason=f"Documento clínico — {nome_sistema()}",
            location="Brasil",
            embed_validation_info=False,
        )
        pdf_signer = PdfSigner(signature_meta=meta, signer=signer, timestamper=timestamper)
        writer = IncrementalPdfFileWriter(io.BytesIO(pdf_bytes))
        output = await pdf_signer.async_sign_pdf(writer)
        output.seek(0)
        return output.read()

    # Item 19.189: sem carimbo de tempo o nível é B-B, como o aviso de início do sistema já diz.
    if not tsa_url:
        return await _sign_base(with_tsa=False), "PAdES B-B"
    try:
        signed = await _sign_base(with_tsa=True)
        nivel = "PAdES B-T"
        # Upgrade para B-LT usando trust bundle ICP-Brasil, se configurado
        trust_roots = _carregar_trust_bundle()
        if trust_roots and not _encadeia_nas_raizes(signer, trust_roots):
            _log.warning("Certificado fora das raízes ICP-Brasil do pacote: LTV não buscado (mantendo B-T)")
        elif trust_roots:
            try:
                signed = await _adicionar_ltv(signed, trust_roots)
                nivel = "PAdES B-LT"
            except Exception as exc:
                _log.warning("Falha ao adicionar LTV (mantendo B-T): %s", type(exc).__name__)
        return signed, nivel
    except TimestampRequestError as exc:
        _log.warning("TSA indisponível — fallback B-B: %s", type(exc).__name__)
        signed = await _sign_base(with_tsa=False)
        return signed, "PAdES B-B"


def obter_caminho_icp(documento_id: int, conn: sqlite3.Connection) -> Path | None:
    """Retorna o Path absoluto do PDF assinado ICP, ou None se não existir."""
    vigente = repo_arq.buscar_vigente_icp(documento_id, conn)
    if not vigente:
        return None
    caminho = pasta_quion() / vigente["caminho"]
    return caminho if caminho.exists() else None


def ler_info_assinatura_icp(pdf_path: Path) -> dict | None:
    """Extrai metadados da assinatura digital do PDF. Sem validação criptográfica."""
    try:
        from pyhanko.pdf_utils.reader import PdfFileReader

        with open(pdf_path, "rb") as f:
            reader = PdfFileReader(f)
            sigs = list(reader.embedded_regular_signatures)
            if not sigs:
                return None
            sig = sigs[0]
            cert = sig.signer_cert
            try:
                titular = cert.subject.native.get("common_name") or cert.subject.human_friendly
            except Exception:
                titular = "Desconhecido"
            ts = sig.self_reported_timestamp
            campo = sig.field_name

        return {
            "titular": titular,
            "assinado_em": ts.isoformat() if ts else None,
            "campo": campo,
        }
    except Exception as exc:
        _log.warning("Não foi possível ler info da assinatura ICP: %s", type(exc).__name__)
        return None


async def assinar_icp(
    documento_id: int,
    usuario_id: int,
    conn: sqlite3.Connection,
) -> Path:
    doc = repo_doc.buscar_por_id(documento_id, conn)
    if not doc:
        raise ValueError("Documento não encontrado")
    if doc["usuario_id"] != usuario_id:
        raise ValueError("Acesso negado")

    # Idempotência: retorna existente se arquivo já presente (antes de checar status)
    vigente = repo_arq.buscar_vigente_icp(documento_id, conn)
    if vigente:
        caminho = pasta_quion() / vigente["caminho"]
        if caminho.exists():
            return caminho

    if doc["status"] != "finalizado":
        raise ValueError("Apenas documentos finalizados podem receber assinatura digital ICP-Brasil")

    # Signer: certificado A1 (PFX cifrado); A3 descontinuado (item 19.23)
    from app.repositories import certificados_icp as _repo_cert

    cert_row = _repo_cert.buscar_ativo(usuario_id, conn)
    if cert_row is None:
        raise ValueError("Nenhum certificado ICP-Brasil ativo para este usuário")
    # Item 25.7: o pyHanko assina com certificado vencido, e o validador do ITI recusa o PDF entregue ao paciente.
    if svc_cert.esta_vencido(cert_row["validade_ate"]):
        raise ValueError(MSG_CERTIFICADO_VENCIDO)

    # PDF de origem (gera via WeasyPrint se necessário) — CPU-bound, fora do event loop
    pdf_bytes = await anyio.to_thread.run_sync(svc_pdf.gerar_pdf_para_assinatura_icp, documento_id, usuario_id, conn)
    signer = svc_cert.carregar_signer_a1(usuario_id, conn)

    # Assinar
    signed_bytes, nivel = await _assinar_pades(pdf_bytes, signer, settings.tsa_url)

    pdf_hash = hashlib.sha256(signed_bytes).hexdigest()
    doc = dict(doc)
    numero = doc.get("numero_documento") or str(documento_id)
    caminho = _caminho_icp(doc["pessoa_id"], documento_id, numero)
    caminho.parent.mkdir(parents=True, exist_ok=True)

    # Item 1.29: o arquivo deste pedido só substitui o caminho final depois da conferência dentro da transação.
    tmp = caminho.with_name(f"{caminho.name}.{secrets.token_hex(8)}.tmp")
    tmp.write_bytes(signed_bytes)
    movido = False

    caminho_relativo = str(caminho.relative_to(pasta_quion())).replace("\\", "/")

    try:
        conn.execute("BEGIN IMMEDIATE")
        # Item 1.6: outro pedido pode ter mudado o documento depois da conferência de cima.
        atual = repo_doc.buscar_por_id(documento_id, conn)
        if not atual:
            raise ValueError("Documento não encontrado")
        if atual["status"] != "finalizado":
            raise ValueError("Apenas documentos finalizados podem receber assinatura digital ICP-Brasil")
        # Item 1.31: o PDF foi assinado com o conteúdo e o certificado lidos antes; confere que nada mudou.
        if any(atual[campo] != doc[campo] for campo in _CAMPOS_ASSINADOS):
            raise ValueError(_MSG_ASSINATURA_DESATUALIZADA)
        cert_atual = _repo_cert.buscar_ativo(usuario_id, conn)
        if cert_atual is None or cert_atual["id"] != cert_row["id"]:
            raise ValueError(_MSG_ASSINATURA_DESATUALIZADA)
        tmp.replace(caminho)
        movido = True
        antes_doc = dict(doc)
        arquivo_id = repo_arq.criar(
            {
                "documento_id": documento_id,
                "tipo": "assinado_icp",
                "caminho": caminho_relativo,
                "hash": pdf_hash,
            },
            conn,
        )
        repo_doc.marcar_assinado_icp(documento_id, conn)
        auditoria.registrar(
            conn,
            usuario_id,
            "CREATE",
            "documentos_arquivos",
            arquivo_id,
            depois=dict(repo_arq.buscar_por_id(arquivo_id, conn)),
        )
        auditoria.registrar(
            conn,
            usuario_id,
            "UPDATE",
            "documentos",
            documento_id,
            antes=antes_doc,
            depois=dict(repo_doc.buscar_por_id(documento_id, conn)),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        tmp.unlink(missing_ok=True)
        if movido:
            caminho.unlink(missing_ok=True)
        raise

    _log.info(
        "Assinatura ICP concluída: doc_id=%s usuario=%s nivel=%s arquivo=%s",
        documento_id,
        usuario_id,
        nivel,
        caminho.name,
    )
    return caminho
