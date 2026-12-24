import sqlite3
import time
from pathlib import Path

from app.repositories import profissional as repo
from app.services import auditoria
from app.services.arquivos_util import MAX_BYTES_IMAGEM, extensao_da_imagem
from app.sync.paths_frozen import pasta_quion


def _pasta_uploads() -> Path:
    return pasta_quion() / "uploads_perfil" / "assinaturas"


_MAX_BYTES = MAX_BYTES_IMAGEM


def buscar(usuario_id: int, conn: sqlite3.Connection) -> dict | None:
    row = repo.buscar_por_usuario(usuario_id, conn)
    return dict(row) if row else None


def listar_ativos(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in repo.listar_ativos(conn)]


def listar_elegiveis(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in repo.listar_elegiveis_agendamento(conn)]


def buscar_elegiveis(busca: str, conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in repo.buscar_elegiveis_agendamento(busca, conn)]


def verificar_elegibilidade(usuario_id: int, conn: sqlite3.Connection) -> dict:
    return repo.verificar_elegibilidade(usuario_id, conn)


def resolver_usuario_responsavel(
    usuario_id_sessao: int,
    papel: str,
    valor_form: str | None,
    conn: sqlite3.Connection,
    exigir_horarios: bool = False,
) -> int:
    """Resolve qual usuario_id assume a autoria do registro sendo criado.

    profissional: sempre o próprio (campo do formulário é ignorado — não é
    confiável vindo do cliente). administrador/colaborador: usam a seleção do
    formulário, restrita a quem está cadastrado em profissional e ativo; se o
    campo vier em branco, cai no próprio usuário da sessão quando ele também
    for um profissional ativo (mesmo default já pré-selecionado no formulário).
    `exigir_horarios=True` (usado apenas por routers/atendimento.py) restringe
    o conjunto válido a quem também possui ao menos um horário ativo.
    """
    if papel == "profissional":
        return usuario_id_sessao
    ativos = {p["usuario_id"] for p in (listar_elegiveis(conn) if exigir_horarios else listar_ativos(conn))}
    if not valor_form or not valor_form.strip():
        if usuario_id_sessao in ativos:
            return usuario_id_sessao
        raise ValueError("Selecione o profissional responsável.")
    try:
        alvo = int(valor_form)
    except ValueError:
        raise ValueError("Profissional responsável inválido.") from None
    if alvo not in ativos:
        raise ValueError("Profissional responsável inválido ou inativo.")
    return alvo


def resolver_usuario_agenda(
    usuario_id_sessao: int,
    papel: str,
    usuario_id_agenda_query: int,
    conn: sqlite3.Connection,
) -> int | None:
    """Resolve qual profissional está sendo visualizado na agenda (/atendimento).

    profissional: sempre o próprio (a query é ignorada — nunca confiável vinda
    do cliente, mesma justificativa de `resolver_usuario_responsavel`).
    administrador/colaborador: seleção automática se houver só 1 ativo; com
    2+, usa a query se pertencer à lista de ativos; caso contrário retorna
    None (o chamador decide o fallback: redirect na página, lista vazia nos
    endpoints JSON do FullCalendar).
    """
    if papel == "profissional":
        return usuario_id_sessao
    ativos = listar_elegiveis(conn)
    if len(ativos) == 1:
        return ativos[0]["usuario_id"]
    ativos_ids = {p["usuario_id"] for p in ativos}
    if usuario_id_agenda_query and usuario_id_agenda_query in ativos_ids:
        return usuario_id_agenda_query
    return None


_OBRIGATORIOS = (("ocupacao", "Ocupação"), ("especialidade", "Especialidade"), ("identidade", "Registro profissional"))


def salvar(usuario_id: int, dados: dict, conn: sqlite3.Connection, ator_usuario_id: int | None = None) -> None:
    campos = {
        "ocupacao": dados.get("ocupacao", "").strip() or None,
        "especialidade": dados.get("especialidade", "").strip() or None,
        "identidade": dados.get("identidade", "").strip() or None,
    }
    faltantes = [rotulo for campo, rotulo in _OBRIGATORIOS if not campos[campo]]
    if faltantes:
        raise ValueError("Preencha os campos obrigatórios: " + ", ".join(faltantes) + ".")
    existente = repo.buscar_por_usuario(usuario_id, conn)
    if "percentual_comissao" in dados:
        try:
            percentual = float(dados["percentual_comissao"])
        except (TypeError, ValueError):
            raise ValueError("Percentual de comissão inválido.") from None
        if not (0 <= percentual <= 100):
            raise ValueError("Percentual de comissão deve estar entre 0 e 100.")
    else:
        percentual = existente["percentual_comissao"] if existente else 0
    campos["percentual_comissao"] = percentual
    _ator = ator_usuario_id if ator_usuario_id is not None else usuario_id
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: outro pedido pode ter criado ou mudado o cadastro depois da leitura de cima.
        existente = repo.buscar_por_usuario(usuario_id, conn)
        if "percentual_comissao" not in dados:
            campos["percentual_comissao"] = existente["percentual_comissao"] if existente else 0
        if existente:
            antes = dict(existente)
            repo.atualizar(usuario_id, campos, conn)
            depois = dict(repo.buscar_por_usuario(usuario_id, conn))
            auditoria.registrar(conn, _ator, "UPDATE", "profissional", depois["id"], antes=antes, depois=depois)
        else:
            campos["usuario_id"] = usuario_id
            prof_id = repo.criar(campos, conn)
            depois = dict(repo.buscar_por_usuario(usuario_id, conn))
            auditoria.registrar(conn, _ator, "CREATE", "profissional", prof_id, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def salvar_assinatura_imagem(
    usuario_id: int,
    conteudo: bytes,
    conn: sqlite3.Connection,
) -> str:
    ext = extensao_da_imagem(conteudo, _MAX_BYTES)
    _pasta_uploads().mkdir(parents=True, exist_ok=True)
    nome_arquivo = f"{usuario_id}_rubrica_{int(time.time())}.{ext}"

    tmp = _pasta_uploads() / (nome_arquivo + ".tmp")
    tmp.write_bytes(conteudo)
    tmp.replace(_pasta_uploads() / nome_arquivo)

    try:
        conn.execute("BEGIN IMMEDIATE")
        # Item 1.29: a assinatura a apagar e a escolha entre criar e atualizar vêm do banco de agora.
        existente = repo.buscar_por_usuario(usuario_id, conn)
        assinatura_antiga = existente["assinatura_imagem"] if existente else None
        if existente:
            repo.atualizar_assinatura_imagem(usuario_id, nome_arquivo, conn)
            prof_id = existente["id"]
        else:
            prof_id = repo.criar({"usuario_id": usuario_id, "assinatura_imagem": nome_arquivo}, conn)
        auditoria.registrar(
            conn,
            usuario_id,
            "UPDATE",
            "profissional",
            prof_id,
            antes={"assinatura_imagem": assinatura_antiga},
            depois={"assinatura_imagem": nome_arquivo},
        )
        conn.commit()
    except Exception:
        conn.rollback()
        (_pasta_uploads() / nome_arquivo).unlink(missing_ok=True)
        raise
    if assinatura_antiga and assinatura_antiga != nome_arquivo:
        try:
            (_pasta_uploads() / assinatura_antiga).unlink(missing_ok=True)
        except Exception:
            pass
    return nome_arquivo


def remover_assinatura_imagem(usuario_id: int, conn: sqlite3.Connection) -> None:
    existente = repo.buscar_por_usuario(usuario_id, conn)
    conn.execute("BEGIN IMMEDIATE")
    try:
        repo.atualizar_assinatura_imagem(usuario_id, None, conn)
        if existente:
            auditoria.registrar(
                conn,
                usuario_id,
                "UPDATE",
                "profissional",
                existente["id"],
                antes={"assinatura_imagem": existente["assinatura_imagem"]},
                depois={"assinatura_imagem": None},
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def resolver_caminho_assinatura(usuario_id: int, nome_arquivo: str, conn: sqlite3.Connection) -> Path | None:
    existente = repo.buscar_por_usuario(usuario_id, conn)
    if not existente or existente["assinatura_imagem"] != nome_arquivo:
        return None
    caminho = _pasta_uploads() / nome_arquivo
    return caminho if caminho.exists() else None
