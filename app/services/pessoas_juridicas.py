import sqlite3
import time
from pathlib import Path

from app.repositories import identity as repo_identity
from app.repositories import pessoas_juridicas as repo
from app.schemas.pessoas import UFS_VALIDAS
from app.services import auditoria
from app.services.arquivos_util import MAX_BYTES_IMAGEM, extensao_da_imagem
from app.sync.paths_frozen import pasta_quion


def _pasta_uploads() -> Path:
    return pasta_quion() / "uploads_perfil" / "logomarcas"


_MAX_BYTES = MAX_BYTES_IMAGEM


def _validar_cnpj(cnpj: str) -> str:
    d = "".join(c for c in cnpj if c.isdigit())
    if len(d) != 14:
        raise ValueError("CNPJ inválido.")
    if len(set(d)) == 1:
        raise ValueError("CNPJ inválido.")

    def _digito(nums, pesos):
        s = sum(n * p for n, p in zip(nums, pesos, strict=True))
        r = s % 11
        return 0 if r < 2 else 11 - r

    nums = [int(c) for c in d]
    p1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    p2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    if nums[12] != _digito(nums[:12], p1) or nums[13] != _digito(nums[:13], p2):
        raise ValueError("CNPJ inválido.")
    return d


def contar_pjs(usuario_id: int, conn: sqlite3.Connection, busca: str | None = None) -> int:
    return repo.contar_todas_por_usuario(usuario_id, conn, busca=busca)


def listar_pjs(
    usuario_id: int,
    conn: sqlite3.Connection,
    busca: str | None = None,
    offset: int = 0,
    limit: int = 10,
) -> list[dict]:
    pjs = repo.listar_todas_por_usuario(usuario_id, conn, busca=busca, offset=offset, limit=limit)
    pj_ativa_id = repo_identity.buscar_pj_ativa_id(usuario_id, conn)
    result = []
    for pj in pjs:
        d = dict(pj)
        d["is_ativa"] = d["id"] == pj_ativa_id
        result.append(d)
    return result


def buscar_pj_por_id(pj_id: int, usuario_id: int, conn: sqlite3.Connection) -> dict:
    row = repo.buscar_por_id(pj_id, usuario_id, conn)
    if not row:
        raise ValueError("Pessoa jurídica não encontrada.")
    return dict(row)


def buscar_pj(usuario_id: int, conn: sqlite3.Connection) -> dict | None:
    row = repo.buscar_ativa_por_usuario(usuario_id, conn)
    return dict(row) if row else None


# Item 24.18: a caixa do nome, do endereço e do e-mail mora aqui, para qualquer entrada (tela, importação, API).
def _normalizar(dados: dict) -> dict:
    dados = dict(dados)
    dados["cnpj"] = _validar_cnpj(dados.get("cnpj", ""))
    if not dados.get("nome_fantasia", "").strip():
        raise ValueError("Nome fantasia é obrigatório.")
    dados["nome_fantasia"] = dados["nome_fantasia"].strip().upper()
    for campo in ("logradouro", "bairro", "cidade"):
        if campo in dados:
            dados[campo] = (dados[campo] or "").strip().upper() or None
    if "email" in dados:
        dados["email"] = (dados["email"] or "").strip().lower() or None
    # Item 1.117: UF fora da lista virava a mensagem do CNPJ (CHECK de pessoas_juridicas.estado).
    if dados.get("estado") and dados["estado"] not in UFS_VALIDAS:
        raise ValueError(f"Estado inválido: {dados['estado']}")
    return dados


def criar(usuario_id: int, dados: dict, conn: sqlite3.Connection) -> int:
    dados = _normalizar(dados)
    dados["usuario_id"] = usuario_id
    conn.execute("BEGIN IMMEDIATE")
    try:
        pj_id = repo.criar(dados, conn)
        depois = dict(repo.buscar_por_id(pj_id, usuario_id, conn))
        auditoria.registrar(conn, usuario_id, "CREATE", "pessoas_juridicas", pj_id, depois=depois)
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        raise ValueError("CNPJ já cadastrado no sistema") from e
    except Exception:
        conn.rollback()
        raise
    return pj_id


def atualizar(pj_id: int, usuario_id: int, dados: dict, conn: sqlite3.Connection) -> None:
    pj = repo.buscar_por_id(pj_id, usuario_id, conn)
    if not pj:  # noqa: BR14 — pessoa jurídica nunca apagada, só inativada
        raise ValueError("Pessoa jurídica não encontrada.")
    dados = _normalizar(dados)
    # Item 1.105: o formulário não tem o país; sem país nos dados, fica o gravado.
    dados["pais"] = dados.get("pais") or pj["pais"]
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = dict(pj)
        repo.atualizar(pj_id, dados, conn)
        depois = dict(repo.buscar_por_id(pj_id, usuario_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "pessoas_juridicas", pj_id, antes=antes, depois=depois)
        conn.commit()
    except sqlite3.IntegrityError as e:
        conn.rollback()
        raise ValueError("CNPJ já cadastrado no sistema") from e
    except Exception:
        conn.rollback()
        raise


def vincular(pj_id: int, usuario_id: int, conn: sqlite3.Connection) -> None:
    pj = repo.buscar_por_id(pj_id, usuario_id, conn)
    if not pj:
        raise ValueError("Pessoa jurídica não encontrada.")
    if not pj["ativo"]:
        raise ValueError("Não é possível vincular uma pessoa jurídica inativa.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter inativado a pessoa jurídica depois da conferência de cima.
        atual = repo.buscar_por_id(pj_id, usuario_id, conn)
        if not atual or not atual["ativo"]:
            raise ValueError("Não é possível vincular uma pessoa jurídica inativa.")
        antes = {"pj_ativa_id": repo_identity.buscar_pj_ativa_id(usuario_id, conn)}
        repo.vincular(pj_id, usuario_id, conn)
        auditoria.registrar(
            conn, usuario_id, "UPDATE", "usuarios", usuario_id, antes=antes, depois={"pj_ativa_id": pj_id}
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def desvincular(usuario_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = {"pj_ativa_id": repo_identity.buscar_pj_ativa_id(usuario_id, conn)}
        repo.desvincular(usuario_id, conn)
        auditoria.registrar(
            conn, usuario_id, "UPDATE", "usuarios", usuario_id, antes=antes, depois={"pj_ativa_id": None}
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def excluir(pj_id: int, usuario_id: int, conn: sqlite3.Connection) -> None:
    pj = repo.buscar_por_id(pj_id, usuario_id, conn)
    if not pj:
        raise ValueError("Pessoa jurídica não encontrada.")
    if repo_identity.buscar_pj_ativa_id(usuario_id, conn) == pj_id:
        raise ValueError("Não é possível excluir a pessoa jurídica vinculada. Desvincule-a antes.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter vinculado a pessoa jurídica depois da conferência de cima.
        if repo_identity.buscar_pj_ativa_id(usuario_id, conn) == pj_id:
            raise ValueError("Não é possível excluir a pessoa jurídica vinculada. Desvincule-a antes.")
        repo.desativar(pj_id, conn)
        auditoria.registrar(conn, usuario_id, "SOFT_DELETE", "pessoas_juridicas", pj_id, antes=dict(pj))
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _salvar_arquivo_logomarca(conteudo: bytes, nome_arquivo: str) -> str:
    _pasta_uploads().mkdir(parents=True, exist_ok=True)
    tmp = _pasta_uploads() / (nome_arquivo + ".tmp")
    tmp.write_bytes(conteudo)
    tmp.replace(_pasta_uploads() / nome_arquivo)
    return nome_arquivo


def _remover_arquivo_logomarca(nome_arquivo: str) -> None:
    try:
        (_pasta_uploads() / nome_arquivo).unlink(missing_ok=True)
    except Exception:
        pass


def salvar_logomarca_pj(
    pj_id: int,
    usuario_id: int,
    conteudo: bytes,
    conn: sqlite3.Connection,
) -> str:
    pj = repo.buscar_por_id(pj_id, usuario_id, conn)
    if not pj:
        raise ValueError("Pessoa jurídica não encontrada.")
    ext = extensao_da_imagem(conteudo, _MAX_BYTES)
    nome_arquivo = f"pj_{pj_id}_{int(time.time())}.{ext}"
    caminho = _salvar_arquivo_logomarca(conteudo, nome_arquivo)
    try:
        conn.execute("BEGIN IMMEDIATE")
        # Item 1.29: o logo a apagar é o que está no banco agora, não o lido antes de gravar o arquivo.
        atual = repo.buscar_por_id(pj_id, usuario_id, conn)
        if not atual:
            raise ValueError("Pessoa jurídica não encontrada.")
        logo_antigo = atual["logomarca_foto"]
        antes = {"logomarca_foto": logo_antigo}
        repo.atualizar_logomarca(pj_id, caminho, conn)
        auditoria.registrar(
            conn, usuario_id, "UPDATE", "pessoas_juridicas", pj_id, antes=antes, depois={"logomarca_foto": caminho}
        )
        conn.commit()
    except Exception:
        conn.rollback()
        (_pasta_uploads() / nome_arquivo).unlink(missing_ok=True)
        raise
    if logo_antigo and logo_antigo != caminho:
        _remover_arquivo_logomarca(logo_antigo)
    return caminho


def salvar_logomarca_pf(
    usuario_id: int,
    conteudo: bytes,
    conn: sqlite3.Connection,
) -> str:
    ext = extensao_da_imagem(conteudo, _MAX_BYTES)
    nome_arquivo = f"{usuario_id}_pf_{int(time.time())}.{ext}"
    caminho = _salvar_arquivo_logomarca(conteudo, nome_arquivo)
    try:
        conn.execute("BEGIN IMMEDIATE")
        perfil_atual = repo_identity.buscar_perfil_usuario(usuario_id, conn)
        logo_antigo = dict(perfil_atual).get("logomarca_foto") if perfil_atual else None
        repo_identity.atualizar_logomarca_pf(usuario_id, caminho, conn)
        auditoria.registrar(
            conn,
            usuario_id,
            "UPDATE",
            "pessoas",
            perfil_atual["pessoa_id"],
            antes={"logomarca_foto": logo_antigo},
            depois={"logomarca_foto": caminho},
        )
        conn.commit()
    except Exception:
        conn.rollback()
        (_pasta_uploads() / nome_arquivo).unlink(missing_ok=True)
        raise
    if logo_antigo:
        _remover_arquivo_logomarca(logo_antigo)
    return caminho


def reativar(pj_id: int, usuario_id: int, conn: sqlite3.Connection) -> None:
    pj = repo.buscar_por_id(pj_id, usuario_id, conn)
    if not pj:  # noqa: BR14 — pessoa jurídica nunca apagada, só inativada
        raise ValueError("Pessoa jurídica não encontrada.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = dict(pj)
        repo.reativar(pj_id, conn)
        depois = dict(repo.buscar_por_id(pj_id, usuario_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "pessoas_juridicas", pj_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def remover_logomarca_pj(pj_id: int, usuario_id: int, conn: sqlite3.Connection) -> None:
    pj = repo.buscar_por_id(pj_id, usuario_id, conn)
    if not pj:
        raise ValueError("Pessoa jurídica não encontrada.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.30: o logo removido é o que está no banco agora, não o lido antes do BEGIN.
        atual = repo.buscar_por_id(pj_id, usuario_id, conn)
        if not atual:
            raise ValueError("Pessoa jurídica não encontrada.")
        logo_antigo = atual["logomarca_foto"]
        repo.atualizar_logomarca(pj_id, None, conn)
        auditoria.registrar(
            conn,
            usuario_id,
            "UPDATE",
            "pessoas_juridicas",
            pj_id,
            antes={"logomarca_foto": logo_antigo},
            depois={"logomarca_foto": None},
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    if logo_antigo:
        _remover_arquivo_logomarca(logo_antigo)


def remover_logomarca_pf(usuario_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        perfil_atual = repo_identity.buscar_perfil_usuario(usuario_id, conn)
        logo_antigo = dict(perfil_atual).get("logomarca_foto") if perfil_atual else None
        repo_identity.atualizar_logomarca_pf(usuario_id, None, conn)
        if perfil_atual:
            auditoria.registrar(
                conn,
                usuario_id,
                "UPDATE",
                "pessoas",
                perfil_atual["pessoa_id"],
                antes={"logomarca_foto": logo_antigo},
                depois={"logomarca_foto": None},
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    if logo_antigo:
        _remover_arquivo_logomarca(logo_antigo)


def resolver_caminho_logomarca_pf(usuario_id: int, nome_arquivo: str, conn: sqlite3.Connection) -> Path | None:
    perfil = repo_identity.buscar_perfil_usuario(usuario_id, conn)
    if not perfil or perfil["logomarca_foto"] != nome_arquivo:
        return None
    caminho = _pasta_uploads() / nome_arquivo
    return caminho if caminho.exists() else None


def resolver_caminho_logomarca_pj(
    pj_id: int, usuario_id: int, nome_arquivo: str, conn: sqlite3.Connection
) -> Path | None:
    pj = repo.buscar_por_id(pj_id, usuario_id, conn)
    if not pj or pj["logomarca_foto"] != nome_arquivo:
        return None
    caminho = _pasta_uploads() / nome_arquivo
    return caminho if caminho.exists() else None
