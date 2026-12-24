import re
import sqlite3
from collections import defaultdict
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from app.repositories import identity as repo_identity
from app.services.documentos import resolver_cabecalho_impressao
from app.services.html_seguro import limpar_html_rico as _sanitize
from app.services.pdf_utils import gerar_bytes_pdf, resolver_imagens_editor_pdf, resolver_imagens_perfil_pdf
from app.utils import agora

_APP_DIR = Path(__file__).parent.parent
_TEMPLATES_DIR = _APP_DIR / "templates"
_JINJA_ENV = Environment(loader=FileSystemLoader(str(_TEMPLATES_DIR)), autoescape=True)


def _resolver_imagens_pdf(variaveis: dict) -> dict:
    """Resolve <img> de logomarca para URI de arquivo local (WeasyPrint não resolve
    a rota autenticada que serve essa imagem)."""
    result = dict(variaveis)
    val = result.get("cabecalho_logomarca", "")
    if val:
        result["cabecalho_logomarca"] = resolver_imagens_perfil_pdf(val)
    return result


def _interpolar(conteudo: str, variaveis: dict) -> str:
    for chave, valor in variaveis.items():
        conteudo = conteudo.replace(f"{{{{{chave}}}}}", str(valor))
    return conteudo


def _variaveis_pop(modelo: dict) -> dict:
    return {
        "data_emissao": agora().strftime("%d/%m/%Y"),
        "versao_pop": modelo.get("versao") or "",
        "codigo_pop": modelo.get("codigo_pop") or "",
        "titulo_pop": modelo.get("titulo") or "",
        "categoria_pop": modelo.get("categoria_nome") or "",
        "orgao_regulador": modelo.get("orgao_regulador") or "",
        "id_secao": _id_secao(modelo.get("codigo_pop") or ""),
    }


def _id_secao(codigo_pop: str) -> str:
    return "pop-secao-" + re.sub(r"[^A-Za-z0-9._-]", "_", codigo_pop or "")


def _resolver_usuario_cabecalho(usuario_id: int, papel: str, conn: sqlite3.Connection) -> int:
    if papel == "administrador":
        return usuario_id
    # POP é documento institucional (pertence à clínica) — cabeçalho/rodapé sempre do
    # administrador quando quem imprime é colaborador. Fallback para usuario_id se não houver
    # administrador ativo (não deveria ocorrer em produção: uq_usuarios_administrador_unico).
    admin_id = repo_identity.buscar_id_administrador_ativo(conn)
    return admin_id if admin_id is not None else usuario_id


def _montar_secao(
    modelo: dict,
    usuario_id: int,
    papel: str,
    conn: sqlite3.Connection,
    conteudo_ajustado: str | None = None,
) -> dict:
    usuario_cabecalho_id = _resolver_usuario_cabecalho(usuario_id, papel, conn)
    cabecalho = resolver_cabecalho_impressao(usuario_cabecalho_id, modelo["fonte_cabecalho"], conn)
    variaveis = {**cabecalho, **_variaveis_pop(modelo)}
    conteudo_base = conteudo_ajustado if conteudo_ajustado is not None else modelo["conteudo"]
    conteudo_interpolado = _interpolar(conteudo_base, variaveis)
    variaveis["conteudo_pop"] = _sanitize(conteudo_interpolado)
    return _resolver_imagens_pdf(variaveis)


def _renderizar_html(secoes: list[dict], sumario: dict | None, titulo_documento: str) -> str:
    # Reescrita de src para file:// só se aplica na geração do PDF (WeasyPrint) — o
    # HTML devolvido por interpolar_conteudo (pré-impressão) mantém a URL autenticada.
    secoes = [{**s, "conteudo_pop": resolver_imagens_editor_pdf(s.get("conteudo_pop") or "")} for s in secoes]
    contexto = dict(secoes[0])
    contexto["secoes"] = secoes
    contexto["sumario"] = sumario
    contexto["titulo_documento"] = titulo_documento
    return _JINJA_ENV.get_template("pops/pdf.html").render(**contexto)


def interpolar_conteudo(modelo: dict, usuario_id: int, conn: sqlite3.Connection, papel: str = "administrador") -> str:
    """Conteúdo do modelo já interpolado/sanitizado, para carregar no editor de pré-impressão."""
    return _montar_secao(modelo, usuario_id, papel, conn)["conteudo_pop"]


def gerar_pdf_individual(
    modelo: dict,
    usuario_id: int,
    conn: sqlite3.Connection,
    conteudo_ajustado: str | None = None,
    papel: str = "administrador",
) -> bytes:
    secao = _montar_secao(modelo, usuario_id, papel, conn, conteudo_ajustado)
    html = _renderizar_html([secao], None, modelo["titulo"])
    return gerar_bytes_pdf(html)


def gerar_pdf_caderno(
    modelos: list[dict], usuario_id: int, conn: sqlite3.Connection, papel: str = "administrador"
) -> bytes:
    secoes = [_montar_secao(m, usuario_id, papel, conn) for m in modelos]
    sumario: dict[str, list[dict]] = defaultdict(list)
    for modelo in modelos:
        sumario[modelo["categoria_nome"]].append(
            {
                "codigo_pop": modelo["codigo_pop"],
                "titulo": modelo["titulo"],
                "versao": modelo["versao"],
                "id_secao": _id_secao(modelo["codigo_pop"]),
            }
        )
    html = _renderizar_html(secoes, dict(sumario), "Caderno de POPs")
    return gerar_bytes_pdf(html)
