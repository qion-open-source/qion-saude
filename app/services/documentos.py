import hashlib
import logging
import secrets
import sqlite3
import string
from datetime import UTC, datetime

from pydantic import ValidationError

from app.repositories import agendamentos as repo_ag
from app.repositories import documentos as repo
from app.repositories import documentos_arquivos as repo_arq
from app.repositories import identity as repo_identity
from app.repositories import pessoas as repo_pessoas
from app.repositories import pessoas_juridicas as repo_pj
from app.repositories import profissional as repo_profissional
from app.schemas.documentos import ModeloCreate, ModeloUpdate
from app.services import auditoria
from app.services import pessoas_mesclagem as svc_mesclagem
from app.services._texto_utils import conteudo_tem_texto, normalizar_conteudo
from app.services._validacao_utils import mensagem_validacao
from app.services.html_seguro import limpar_html_rico
from app.services.recusas import AcaoNaoPermitidaError, AcessoNegadoError, RegistroNaoEncontradoError
from app.sync.paths_frozen import pasta_quion
from app.utils import (
    TZ_BRASIL,
    agora,
    calcular_idade,
    eh_dono_ou_administrador,
    eh_dono_ou_gestor,
    fmt_cnpj,
    fmt_cpf,
    fmt_data,
    fmt_tel,
    nome_proprio,
)

_log = logging.getLogger(__name__)

_MESES_PT = {
    1: "janeiro",
    2: "fevereiro",
    3: "março",
    4: "abril",
    5: "maio",
    6: "junho",
    7: "julho",
    8: "agosto",
    9: "setembro",
    10: "outubro",
    11: "novembro",
    12: "dezembro",
}

_SEXO_LABELS = {"M": "Masculino", "F": "Feminino", "X": "Outro"}


def _fmt_endereco(dados: dict) -> str:
    partes = []
    if dados.get("logradouro"):
        linha = dados["logradouro"]
        if dados.get("numero"):
            linha += f", {dados['numero']}"
        if dados.get("complemento"):
            linha += f" - {dados['complemento']}"
        partes.append(linha)
    if dados.get("bairro"):
        partes.append(dados["bairro"])
    cidade_estado = " - ".join(filter(None, [dados.get("cidade"), dados.get("estado")]))
    if cidade_estado:
        partes.append(cidade_estado)
    if dados.get("cep"):
        partes.append(f"CEP: {dados['cep']}")
    return " | ".join(partes)


def _fmt_endereco_pdf(dados: dict) -> str:
    linha1 = ""
    if dados.get("logradouro"):
        linha1 = dados["logradouro"]
        if dados.get("numero"):
            linha1 += f", {dados['numero']}"
        if dados.get("complemento"):
            linha1 += f" - {dados['complemento']}"

    partes2 = []
    if dados.get("bairro"):
        partes2.append(dados["bairro"])
    cidade_estado = " - ".join(filter(None, [dados.get("cidade"), dados.get("estado")]))
    if cidade_estado:
        partes2.append(cidade_estado)
    if dados.get("cep"):
        partes2.append(f"CEP: {dados['cep']}")
    linha2 = " | ".join(partes2)

    return "\n".join(filter(None, [linha1, linha2]))


def _fmt_endereco_pessoa(dados: dict) -> str:
    logradouro = nome_proprio(dados["logradouro"]) if dados.get("logradouro") else ""
    complemento = nome_proprio(dados["complemento"]) if dados.get("complemento") else ""
    bairro = nome_proprio(dados["bairro"]) if dados.get("bairro") else ""
    cidade = nome_proprio(dados["cidade"]) if dados.get("cidade") else ""

    linha1 = ""
    if logradouro:
        linha1 = logradouro
        if dados.get("numero"):
            linha1 += f", {dados['numero']}"
        if complemento:
            linha1 += f" - {complemento}"

    partes2 = []
    if bairro:
        partes2.append(bairro)
    cidade_estado = " - ".join(filter(None, [cidade, dados.get("estado")]))
    if cidade_estado:
        partes2.append(cidade_estado)
    if dados.get("cep"):
        partes2.append(f"CEP: {dados['cep']}")
    linha2 = ", ".join(partes2)

    return "\n".join(filter(None, [linha1, linha2]))


def _fmt_logomarca(url: str | None) -> str:
    if not url:
        return ""
    return f'<img src="{url}" alt="Logomarca" style="max-height:80px;">'


def _fmt_assinatura_imagem(url: str | None) -> str:
    if not url:
        return ""
    return f'<img src="{url}" alt="Assinatura" style="max-height:60px;">'


# Item 1.29: chamada dentro da transação de quem muda o status; o arquivo só sai do disco depois do commit.
def _remover_impressao(documento_id: int, conn: sqlite3.Connection, usuario_id: int | None) -> str | None:
    vigente = repo_arq.buscar_vigente_impressao(documento_id, conn)
    if not vigente:
        return None
    repo_arq.remover_impressao(documento_id, conn)
    auditoria.registrar(conn, usuario_id, "DELETE", "documentos_arquivos", documento_id, antes=dict(vigente))
    return vigente["caminho"]


def _apagar_arquivo_impressao(caminho_relativo: str | None) -> None:
    if not caminho_relativo:
        return
    try:
        (pasta_quion() / caminho_relativo).unlink(missing_ok=True)
    except OSError as exc:
        _log.warning("Arquivo de impressão %s não foi apagado: %s", caminho_relativo, type(exc).__name__)


def _converter_data_assinatura(ts_utc: str | None) -> dict:
    if not ts_utc:
        return {"dia": "", "mes": "", "ano": ""}
    try:
        dt = datetime.fromisoformat(ts_utc)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        dt_local = dt.astimezone(TZ_BRASIL)
        return {
            "dia": str(dt_local.day),
            "mes": _MESES_PT[dt_local.month],
            "ano": str(dt_local.year),
        }
    except Exception:
        return {"dia": "", "mes": "", "ano": ""}


def _resolver_cabecalho(
    usuario_id: int,
    fonte: str,
    conn: sqlite3.Connection,
    pdf: bool = False,
    usuario_id_profissional: int | None = None,
) -> dict:
    pj = None
    if fonte in ("auto", "pj"):
        pj = repo_pj.buscar_ativa_por_usuario(usuario_id, conn)

    # PF sempre buscado: necessário para nome_usuario independente da fonte.
    pf = repo_identity.buscar_perfil_usuario(usuario_id, conn)
    pf_dados = dict(pf) if pf else {}

    fmt_end = _fmt_endereco_pdf if pdf else _fmt_endereco

    if pj and (fonte == "pj" or fonte == "auto"):
        r = dict(pj)
        logomarca_url = (
            f"/pessoas-juridicas/{r['id']}/logomarca/{r['logomarca_foto']}" if r.get("logomarca_foto") else None
        )
        dados = {
            "cabecalho_nome": r.get("nome_fantasia") or "",
            "cabecalho_cnpj_cpf": fmt_cnpj(r.get("cnpj") or ""),
            "cabecalho_email": r.get("email") or "",
            "cabecalho_telefone": fmt_tel(r.get("telefone") or ""),
            "cabecalho_endereco": fmt_end(r),
            "cabecalho_logomarca": _fmt_logomarca(logomarca_url),
            "nome_cidade": r.get("cidade") or "",
            "fonte_efetiva": "pj",
            "codigo_pessoa_juridica": r.get("codigo") or "",
        }
    else:
        logomarca_url = (
            f"/identity/configuracoes/perfil/logomarca/{pf_dados['logomarca_foto']}"
            if pf_dados.get("logomarca_foto")
            else None
        )
        dados = {
            "cabecalho_nome": pf_dados.get("nome_completo") or "",
            "cabecalho_cnpj_cpf": fmt_cpf(pf_dados.get("cpf") or ""),
            "cabecalho_email": pf_dados.get("email") or "",
            "cabecalho_telefone": fmt_tel(pf_dados.get("telefone") or ""),
            "cabecalho_endereco": fmt_end(pf_dados),
            "cabecalho_logomarca": _fmt_logomarca(logomarca_url),
            "nome_cidade": pf_dados.get("cidade") or "",
            "fonte_efetiva": "pf",
            "codigo_pessoa_juridica": "",
        }

    usuario_id_pessoal = usuario_id_profissional if usuario_id_profissional is not None else usuario_id
    if usuario_id_pessoal == usuario_id:
        pf_pessoal_dados = pf_dados
    else:
        pf_pessoal = repo_identity.buscar_perfil_usuario(usuario_id_pessoal, conn)
        pf_pessoal_dados = dict(pf_pessoal) if pf_pessoal else {}
    dados["nome_usuario"] = nome_proprio(pf_pessoal_dados.get("nome_completo") or "")

    prof = repo_profissional.buscar_por_usuario(usuario_id_pessoal, conn)
    r_prof = dict(prof) if prof else {}
    assinatura_url = (
        f"/profissional/assinatura/{r_prof['assinatura_imagem']}" if r_prof.get("assinatura_imagem") else None
    )
    dados.update(
        {
            "ocupacao_profissional": r_prof.get("ocupacao") or "",
            "especialidade_profissional": r_prof.get("especialidade") or "",
            "identidade_profissional": r_prof.get("identidade") or "",
            "assinatura_imagem": _fmt_assinatura_imagem(assinatura_url),
        }
    )

    return dados


def resolver_cabecalho_impressao(
    usuario_id: int,
    fonte: str,
    conn: sqlite3.Connection,
    usuario_id_profissional: int | None = None,
) -> dict:
    """Wrapper público para reuso do cabeçalho PJ/PF em outros módulos de impressão."""
    return _resolver_cabecalho(usuario_id, fonte, conn, pdf=True, usuario_id_profissional=usuario_id_profissional)


# {{4}} das mensagens WhatsApp: sempre do administrador ativo e com o endereço em uma linha.
def resolver_clinica_mensagem(usuario_id_reserva: int, conn: sqlite3.Connection, fonte: str = "auto") -> dict:
    admin_id = repo_identity.buscar_id_administrador_ativo(conn)
    cabecalho = _resolver_cabecalho(admin_id or usuario_id_reserva, fonte, conn, pdf=False)
    return {"nome": cabecalho["cabecalho_nome"], "endereco": cabecalho["cabecalho_endereco"]}


def resolver_variaveis_pdf(
    usuario_id: int,
    fonte: str,
    documento: dict,
    conn: sqlite3.Connection,
    usuario_id_profissional: int | None = None,
) -> dict:
    """Compõe todas as variáveis para renderização do PDF (cabecalho + profissional + documento)."""
    variaveis = _resolver_cabecalho(usuario_id, fonte, conn, pdf=True, usuario_id_profissional=usuario_id_profissional)
    datas = _converter_data_assinatura(documento.get("assinado_em"))
    nome_pessoa_raw = documento.get("pessoa_nome") or ""
    cpf_raw = documento.get("pessoa_cpf") or ""

    idade = calcular_idade(documento.get("pessoa_data_nascimento"))

    nome_responsavel = ""
    cpf_responsavel = ""
    pessoa_id = documento.get("pessoa_id")
    if pessoa_id:
        paciente = repo_pessoas.buscar_paciente_por_pessoa_id(pessoa_id, conn)
        if paciente:
            responsavel = repo_pessoas.buscar_responsavel_principal(paciente["id"], conn)
            if responsavel:
                nome_responsavel = nome_proprio(responsavel["nome_completo"] or "")
                cpf_responsavel = fmt_cpf(responsavel["cpf"] or "") if responsavel["cpf"] else ""

    variaveis.update(
        {
            "dia_assinatura": datas["dia"],
            "mes_assinatura": datas["mes"],
            "ano_assinatura": datas["ano"],
            "hash_assinatura": documento.get("hash_assinatura") or "",
            "numero_documento": documento.get("numero_documento") or "",
            "titulo_documento": documento.get("titulo") or "",
            "conteudo_documento": documento.get("conteudo") or "",
            "nome_pessoa": nome_proprio(nome_pessoa_raw) if nome_pessoa_raw else "",
            "cpf_pessoa": fmt_cpf(cpf_raw) if cpf_raw else "",
            "endereco_pessoa": _fmt_endereco_pessoa(
                {
                    "logradouro": documento.get("pessoa_logradouro"),
                    "numero": documento.get("pessoa_numero"),
                    "complemento": documento.get("pessoa_complemento"),
                    "bairro": documento.get("pessoa_bairro"),
                    "cidade": documento.get("pessoa_cidade"),
                    "estado": documento.get("pessoa_estado"),
                    "cep": documento.get("pessoa_cep"),
                }
            ),
            "sexo_pessoa": _SEXO_LABELS.get(documento.get("pessoa_sexo"), ""),
            "data_nascimento_pessoa": fmt_data(documento.get("pessoa_data_nascimento")),
            "idade_pessoa_calculada": str(idade) if idade is not None else "",
            "telefone_pessoa": fmt_tel(documento.get("pessoa_telefone") or ""),
            "email_pessoa": documento.get("pessoa_email") or "",
            "nome_responsavel_paciente": nome_responsavel,
            "cpf_responsavel_paciente": cpf_responsavel,
        }
    )
    return variaveis


def interpolar_modelo(
    modelo_id: int,
    usuario_id: int,
    conn: sqlite3.Connection,
) -> dict:
    modelo = repo.buscar_modelo_por_id(modelo_id, conn)
    if not modelo or not modelo["ativo"]:
        raise ValueError("Modelo não encontrado")
    conteudo = modelo["conteudo"]
    admin_id = repo_identity.buscar_id_administrador_ativo(conn)
    cabecalho = _resolver_cabecalho(
        admin_id or usuario_id, modelo["fonte_cabecalho"], conn, usuario_id_profissional=usuario_id
    )
    for chave, valor in cabecalho.items():
        conteudo = conteudo.replace(f"{{{{{chave}}}}}", str(valor))
    return {
        "html": conteudo,
        "titulo": modelo["titulo"],
        "tipos_compativeis": modelo["tipos_compativeis"],
        "fonte_cabecalho": modelo["fonte_cabecalho"],
    }


def criar_documento(
    titulo: str,
    conteudo: str,
    pessoa_id: int | None,
    tipos_compativeis: str,
    usuario_id: int,
    conn: sqlite3.Connection,
    fonte_cabecalho: str = "auto",
) -> int:
    titulo = titulo.strip()
    if not titulo:
        raise ValueError("Título é obrigatório")
    if not pessoa_id:
        raise ValueError("Vincular a uma pessoa é obrigatório")
    tipos_compativeis = tipos_compativeis.strip()
    conteudo = normalizar_conteudo(limpar_html_rico(conteudo))
    if not conteudo_tem_texto(conteudo):
        raise ValueError("O conteúdo é obrigatório.")
    if fonte_cabecalho not in _FONTES_VALIDAS:
        raise ValueError(f"Valor inválido para fonte_cabecalho: {fonte_cabecalho!r}")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.16: a pessoa pode ter sido mesclada depois da escolha na tela.
        svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=pessoa_id)
        doc_id = repo.criar_documento(
            {
                "usuario_id": usuario_id,
                "pessoa_id": pessoa_id,
                "titulo": titulo,
                "tipos_compativeis": tipos_compativeis,
                "conteudo": conteudo,
                "fonte_cabecalho": fonte_cabecalho,
            },
            conn,
        )
        depois = dict(repo.buscar_por_id(doc_id, conn))
        auditoria.registrar(conn, usuario_id, "CREATE", "documentos", doc_id, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return doc_id


_MSG_IMPORTADO = "Documento importado do sistema anterior é somente leitura"
_MSG_SO_RASCUNHO_SAI = "Só documento em rascunho pode ser removido"


def finalizar(documento_id: int, usuario_id: int, conn: sqlite3.Connection) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        doc = repo.buscar_por_id(documento_id, conn)
        if not doc:
            raise RegistroNaoEncontradoError("Documento não encontrado")
        if doc["usuario_id"] != usuario_id:
            raise AcessoNegadoError("Documento pertence a outro profissional")
        if doc["importado"]:
            raise AcaoNaoPermitidaError(_MSG_IMPORTADO)
        if doc["status"] != "rascunho":
            raise AcaoNaoPermitidaError(f"Não é possível finalizar documento com status '{doc['status']}'")
        antes = dict(doc)
        ts = datetime.now(UTC).isoformat()
        payload = f"{normalizar_conteudo(doc['conteudo'])}|{usuario_id}|{ts}"
        hash_assinatura = hashlib.sha256(payload.encode()).hexdigest()
        codigo_verificacao_qr = "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(8))
        numero = repo.proximo_numero_documento(str(agora().year), conn)
        repo.assinar(documento_id, usuario_id, hash_assinatura, numero, codigo_verificacao_qr, conn)
        depois = dict(repo.buscar_por_id(documento_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "documentos", documento_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def atualizar(
    documento_id: int,
    titulo: str,
    conteudo: str,
    pessoa_id: int | None,
    tipos_compativeis: str,
    usuario_id: int,
    conn: sqlite3.Connection,
    fonte_cabecalho: str | None = None,
    papel: str = "profissional",
) -> None:
    doc = repo.buscar_por_id(documento_id, conn)
    if not doc:
        raise ValueError("Documento não encontrado")
    if not eh_dono_ou_gestor(doc["usuario_id"], usuario_id, papel):
        raise ValueError("Acesso negado")
    if doc["importado"]:
        raise ValueError(_MSG_IMPORTADO)
    if doc["status"] != "rascunho":
        raise ValueError("Apenas documentos em rascunho podem ser editados")
    if not pessoa_id:
        raise ValueError("Vincular a uma pessoa é obrigatório")
    titulo = titulo.strip()
    if not titulo:
        raise ValueError("Título é obrigatório")
    tipos_compativeis = tipos_compativeis.strip()
    conteudo = normalizar_conteudo(limpar_html_rico(conteudo))
    if not conteudo_tem_texto(conteudo):
        raise ValueError("O conteúdo é obrigatório.")
    valor_fonte_cabecalho = fonte_cabecalho if fonte_cabecalho is not None else doc["fonte_cabecalho"]
    if fonte_cabecalho is not None and fonte_cabecalho not in _FONTES_VALIDAS:
        raise ValueError(f"Valor inválido para fonte_cabecalho: {fonte_cabecalho!r}")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.6: outro pedido pode ter mudado o documento depois da conferência de cima.
        atual = repo.buscar_por_id(documento_id, conn)
        if not atual:
            raise ValueError("Documento não encontrado")
        if atual["status"] != "rascunho":
            raise ValueError("Apenas documentos em rascunho podem ser editados")
        svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=pessoa_id)
        antes = dict(doc)
        repo.atualizar_documento(
            documento_id,
            {
                "titulo": titulo,
                "conteudo": conteudo,
                "pessoa_id": pessoa_id,
                "tipos_compativeis": tipos_compativeis,
                "fonte_cabecalho": valor_fonte_cabecalho,
            },
            conn,
        )
        depois = dict(repo.buscar_por_id(documento_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "documentos", documento_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


_FONTES_VALIDAS = frozenset(("auto", "pf", "pj"))


def criar_modelo(
    titulo: str,
    descricao: str,
    tipos_compativeis: str,
    conteudo: str,
    usuario_id: int,
    conn: sqlite3.Connection,
    fonte_cabecalho: str = "auto",
) -> int:
    try:
        modelo_v = ModeloCreate(
            titulo=titulo,
            descricao=descricao,
            tipos_compativeis=tipos_compativeis,
            fonte_cabecalho=fonte_cabecalho,
        )
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    conteudo = normalizar_conteudo(limpar_html_rico(conteudo))
    if not conteudo_tem_texto(conteudo):
        raise ValueError("O conteúdo é obrigatório.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        modelo_id = repo.criar_modelo(
            {
                "criado_por": usuario_id,
                "titulo": modelo_v.titulo,
                "descricao": modelo_v.descricao,
                "tipos_compativeis": modelo_v.tipos_compativeis,
                "conteudo": conteudo,
                "fonte_cabecalho": modelo_v.fonte_cabecalho,
            },
            conn,
        )
        depois = dict(repo.buscar_modelo_por_id(modelo_id, conn))
        auditoria.registrar(conn, usuario_id, "CREATE", "documento_modelos", modelo_id, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return modelo_id


def atualizar_modelo(
    modelo_id: int,
    titulo: str,
    descricao: str,
    tipos_compativeis: str,
    conteudo: str,
    conn: sqlite3.Connection,
    fonte_cabecalho: str = "auto",
    usuario_id: int | None = None,
) -> None:
    try:
        modelo_v = ModeloUpdate(
            titulo=titulo,
            descricao=descricao,
            tipos_compativeis=tipos_compativeis,
            fonte_cabecalho=fonte_cabecalho,
        )
    except ValidationError as e:
        raise ValueError(mensagem_validacao(e)) from None
    conteudo = normalizar_conteudo(limpar_html_rico(conteudo))
    if not conteudo_tem_texto(conteudo):
        raise ValueError("O conteúdo é obrigatório.")
    modelo_atual = repo.buscar_modelo_por_id(modelo_id, conn)
    if not modelo_atual:  # noqa: BR14 — modelo nunca apagado, só inativado
        raise RegistroNaoEncontradoError("Modelo não encontrado")
    conn.execute("BEGIN IMMEDIATE")
    try:
        antes = dict(modelo_atual)
        repo.atualizar_modelo(
            modelo_id,
            {
                "titulo": modelo_v.titulo,
                "descricao": modelo_v.descricao,
                "tipos_compativeis": modelo_v.tipos_compativeis,
                "conteudo": conteudo,
                "fonte_cabecalho": modelo_v.fonte_cabecalho,
            },
            conn,
        )
        depois = dict(repo.buscar_modelo_por_id(modelo_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "documento_modelos", modelo_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def definir_ativo_modelo(modelo_id: int, ativo: bool, conn: sqlite3.Connection, usuario_id: int | None = None) -> dict:
    conn.execute("BEGIN IMMEDIATE")
    try:
        modelo_atual = repo.buscar_modelo_por_id(modelo_id, conn)
        if not modelo_atual:
            raise ValueError("Modelo não encontrado")
        if bool(modelo_atual["ativo"]) == ativo:
            conn.commit()
            return dict(modelo_atual)
        antes = dict(modelo_atual)
        repo.definir_ativo_modelo(modelo_id, ativo, conn)
        depois = dict(repo.buscar_modelo_por_id(modelo_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "documento_modelos", modelo_id, antes=antes, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return depois


def cancelar(documento_id: int, usuario_id: int, conn: sqlite3.Connection, papel: str) -> None:
    doc = repo.buscar_por_id(documento_id, conn)
    if not doc:
        raise RegistroNaoEncontradoError("Documento não encontrado")
    if not eh_dono_ou_administrador(doc["usuario_id"], usuario_id, papel):
        raise AcessoNegadoError("Documento pertence a outro profissional")
    if doc["status"] == "cancelado":
        raise AcaoNaoPermitidaError("Documento já está cancelado")
    if doc["status"] not in ("finalizado", "assinado"):
        raise AcaoNaoPermitidaError("Cancelar só é permitido para documentos finalizados ou assinados")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.6: outro pedido pode ter mudado o documento depois da conferência de cima.
        atual = repo.buscar_por_id(documento_id, conn)
        if not atual:
            raise RegistroNaoEncontradoError("Documento não encontrado")
        if atual["status"] == "cancelado":
            raise AcaoNaoPermitidaError("Documento já está cancelado")
        if atual["status"] not in ("finalizado", "assinado"):
            raise AcaoNaoPermitidaError("Cancelar só é permitido para documentos finalizados ou assinados")
        antes = dict(doc)
        repo.cancelar(documento_id, conn)
        depois = dict(repo.buscar_por_id(documento_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "documentos", documento_id, antes=antes, depois=depois)
        caminho_impressao = _remover_impressao(documento_id, conn, usuario_id)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    _apagar_arquivo_impressao(caminho_impressao)


def reabrir(documento_id: int, usuario_id: int, conn: sqlite3.Connection, papel: str = "profissional") -> None:
    doc = repo.buscar_por_id(documento_id, conn)
    if not doc:
        raise RegistroNaoEncontradoError("Documento não encontrado")
    if not eh_dono_ou_administrador(doc["usuario_id"], usuario_id, papel):
        raise AcessoNegadoError("Documento pertence a outro profissional")
    if doc["status"] != "finalizado":
        raise AcaoNaoPermitidaError("Reabrir só é permitido para documentos finalizados")
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.6: outro pedido pode ter mudado o documento depois da conferência de cima.
        atual = repo.buscar_por_id(documento_id, conn)
        if not atual:
            raise RegistroNaoEncontradoError("Documento não encontrado")
        if atual["status"] != "finalizado":
            raise AcaoNaoPermitidaError("Reabrir só é permitido para documentos finalizados")
        antes = dict(doc)
        repo.limpar_assinatura(documento_id, conn)
        depois = dict(repo.buscar_por_id(documento_id, conn))
        auditoria.registrar(conn, usuario_id, "UPDATE", "documentos", documento_id, antes=antes, depois=depois)
        caminho_impressao = _remover_impressao(documento_id, conn, usuario_id)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    _apagar_arquivo_impressao(caminho_impressao)


def remover(documento_id: int, usuario_id: int, conn: sqlite3.Connection, papel: str) -> None:
    doc = repo.buscar_por_id(documento_id, conn)
    if not doc:
        raise RegistroNaoEncontradoError("Documento não encontrado")
    if not eh_dono_ou_administrador(doc["usuario_id"], usuario_id, papel):
        raise AcessoNegadoError("Documento pertence a outro profissional")
    if doc["importado"]:
        raise AcaoNaoPermitidaError(_MSG_IMPORTADO)
    # Item 25.7: só o rascunho sai; o cancelado já foi finalizado e pode ter o PDF assinado entregue ao paciente.
    if doc["status"] != "rascunho":
        raise AcaoNaoPermitidaError(_MSG_SO_RASCUNHO_SAI)
    # Caminhos lidos antes do DELETE (cascade remove as linhas de documentos_arquivos,
    # mas não os arquivos em disco — precisam ser apagados explicitamente).
    arquivos_para_apagar = [
        v
        for v in (
            repo_arq.buscar_vigente_impressao(documento_id, conn),
            repo_arq.buscar_vigente_icp(documento_id, conn),
        )
        if v
    ]
    conn.execute("BEGIN IMMEDIATE")
    try:
        # Item 1.6: outro pedido pode ter mudado o documento depois da conferência de cima.
        atual = repo.buscar_por_id(documento_id, conn)
        if not atual:
            raise RegistroNaoEncontradoError("Documento não encontrado")
        if atual["status"] != "rascunho":
            raise AcaoNaoPermitidaError(_MSG_SO_RASCUNHO_SAI)
        repo.remover_documento(documento_id, conn)
        auditoria.registrar(conn, usuario_id, "DELETE", "documentos", documento_id, antes=dict(doc))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    for arquivo in arquivos_para_apagar:
        try:
            (pasta_quion() / arquivo["caminho"]).unlink(missing_ok=True)
        except Exception:
            pass


def arquivos_para_envio(documento_id: int, conn: sqlite3.Connection) -> dict:
    return {
        "impressao": repo_arq.buscar_vigente_impressao(documento_id, conn),
        "assinado_icp": repo_arq.buscar_vigente_icp(documento_id, conn),
    }


# Item 1.26: quem abre o Perfil Clínico do paciente lê os documentos dele (visualizar, PDF e ICP-Brasil).
def pode_ler_documento(doc, usuario_id: int, papel: str, conn: sqlite3.Connection) -> bool:
    if eh_dono_ou_gestor(doc["usuario_id"], usuario_id, papel):
        return True
    return repo_ag.pessoa_paciente_pertence_a_usuario(doc["pessoa_id"], usuario_id, conn)
