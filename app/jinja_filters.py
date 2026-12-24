"""Filtros Jinja2 compartilhados por todos os routers.

Centraliza o registro de filtros para garantir que partials (ex:
buscar_pessoa_resultados.html) funcionem independentemente de qual
router os renderiza.
"""

import time
from pathlib import Path

from fastapi.templating import Jinja2Templates

from app.marca import nome_instalacao, nome_sistema, versao_imagens
from app.recursos import cobranca_whatsapp_habilitada
from app.services.arquivos_util import limites_arquivo_unico, limites_envio_navegador
from app.services.html_seguro import limpar_html_rico
from app.utils import (
    PAGE_SIZE_OPCOES,
    fmt_brl,
    fmt_bytes,
    fmt_cnpj,
    fmt_cpf,
    fmt_data,
    fmt_dt,
    fmt_mime,
    fmt_tel,
    formatar_nome_curto,
    resolver_page_size,
    utc_local,
)
from app.whatsapp.finalidades import FINALIDADES_COM_TEMPLATE, finalidade_label

_TEMPLATES_DIR = str(Path(__file__).parent / "templates")
_BOOT_TS = str(int(time.time()))


def _sanitize_html(value: str) -> str:
    return limpar_html_rico(value)


_STATUS_LABELS: dict[str, dict[str, str]] = {
    "doc": {
        "rascunho": "Rascunho",
        "finalizado": "Finalizado",
        "assinado": "Assinado",
        "cancelado": "Cancelado",
        "importado": "Importado",
    },
    "agendamento": {
        "agendado": "Agendado",
        "confirmado": "Confirmado",
        "em_espera": "Em espera",
        "em_atendimento": "Em atendimento",
        "concluido": "Concluído",
        "faltou": "Falta",
        "remarcado": "Remarcado",
        "desmarcado": "Desmarcado",
        "cancelado": "Cancelado",
    },
    "mensageria": {
        "pendente": "Pendente",
        "processando": "Processando",
        "enviado": "Enviado",
        "falhou": "Falhou",
        "cancelado": "Cancelado",
    },
    "papel": {
        "administrador": "Administrador",
        "colaborador": "Colaborador",
        "profissional": "Profissional",
    },
    "financeiro": {
        "pendente": "Pendente",
        "pago": "Pago",
        "cancelado": "Cancelado",
    },
}


def fmt_status(value: str, domain: str = "") -> str:
    return _STATUS_LABELS.get(domain, {}).get(value or "", value or "")


_FONTE_CABECALHO_LABELS = {"auto": "Automático", "pf": "Pessoa Física", "pj": "Pessoa Jurídica"}


def fmt_fonte_cabecalho(valor: str) -> str:
    return _FONTE_CABECALHO_LABELS.get(valor or "auto", valor or "auto")


_SIDEBAR_GROUPS = [
    "atendimento",
    "gestao",
    "cadastros",
    "financeiro",
    "modelos",
    "integracoes",
    "conta",
]


# Largura do painel flutuante do WhatsApp (drawer) — manter em sincronia manual
# com --wapp-drawer-w-min/--wapp-drawer-w-max-abs em tokens.css e com os
# valores lidos via getComputedStyle em wapp-drawer.js (sem build step neste
# projeto para compartilhar constantes entre Python/CSS/JS).
WAPP_DRAWER_W_MIN = 480
WAPP_DRAWER_W_MAX_ABS = 800
WAPP_DRAWER_W_DEFAULT = 720


def _ui_state(request) -> dict:
    # Ausência de cookie → default: sidebar expandida, todos os grupos abertos
    collapsed = request.cookies.get("qion_sidebar_collapsed") == "1"
    groups: dict[str, bool] = {}
    for g in _SIDEBAR_GROUPS:
        val = request.cookies.get(f"qion_group_{g}")
        groups[g] = val != "0"
    # Painel flutuante global do WhatsApp (drawer) — ausência de cookie =
    # fechado (diferente do drawer mobile, que nunca persiste estado).
    wapp_drawer_open = request.cookies.get("qion_wapp_drawer_open") == "1"
    try:
        wapp_drawer_w = int(request.cookies.get("qion_wapp_drawer_w", ""))
        if not (WAPP_DRAWER_W_MIN <= wapp_drawer_w <= WAPP_DRAWER_W_MAX_ABS):
            wapp_drawer_w = WAPP_DRAWER_W_DEFAULT
    except ValueError:
        wapp_drawer_w = WAPP_DRAWER_W_DEFAULT
    return {
        "sidebar_collapsed": collapsed,
        "groups": groups,
        "wapp_drawer_open": wapp_drawer_open,
        "wapp_drawer_w": wapp_drawer_w,
    }


def _papel_atual(request) -> str:
    # Espelha get_current_user/get_papel_usuario (app/dependencies.py), mas
    # self-contained para uso direto em templates (mesmo padrão de ui_state) —
    # sem sessão válida ou usuário, assume o papel mais restrito.
    qion_session = request.cookies.get("qion_session")
    if not qion_session:
        return "profissional"
    from app.dependencies import _get_serializer, get_db

    try:
        payload = _get_serializer().loads(qion_session, max_age=86400 * 30)
        usuario_id = payload["uid"] if isinstance(payload, dict) else payload
    except Exception:
        return "profissional"
    # Respeita app.dependency_overrides[get_db] (usado pelos testes para
    # isolar o banco) em vez de abrir uma conexão nova e desacoplada.
    get_db_fn = request.app.dependency_overrides.get(get_db, get_db)
    gen = get_db_fn()
    conn = next(gen)
    try:
        from app.repositories import identity as repo_identity

        return repo_identity.buscar_papel_por_id(usuario_id, conn) or "profissional"
    except Exception:
        return "profissional"
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


def _identificacao_atual(request) -> dict:
    # Mesmo caminho de _papel_atual; a unidade é o endereço acessado (cada unidade tem o seu subdomínio).
    identificacao = {"nome": "", "unidade": request.url.hostname or ""}
    qion_session = request.cookies.get("qion_session")
    if not qion_session:
        return identificacao
    from app.dependencies import _get_serializer, get_db

    try:
        payload = _get_serializer().loads(qion_session, max_age=86400 * 30)
        usuario_id = payload["uid"] if isinstance(payload, dict) else payload
    except Exception:
        return identificacao
    get_db_fn = request.app.dependency_overrides.get(get_db, get_db)
    gen = get_db_fn()
    conn = next(gen)
    try:
        from app.repositories import identity as repo_identity

        usuario = repo_identity.buscar_usuario_com_papel_por_id(usuario_id, conn)
        if usuario:
            identificacao["nome"] = usuario["nome_completo"] or usuario["email"]
    except Exception:
        pass
    finally:
        try:
            next(gen)
        except StopIteration:
            pass
    return identificacao


def _marca_v() -> str:
    return f"{_BOOT_TS}.m{versao_imagens()}"


def make_templates() -> Jinja2Templates:
    t = Jinja2Templates(directory=_TEMPLATES_DIR)
    t.env.finalize = lambda v: "" if v is None else v
    t.env.filters["fmt_cpf"] = fmt_cpf
    t.env.filters["fmt_cnpj"] = fmt_cnpj
    t.env.filters["fmt_data"] = fmt_data
    t.env.filters["fmt_dt"] = fmt_dt
    t.env.filters["utc_local"] = utc_local
    t.env.filters["fmt_tel"] = fmt_tel
    t.env.filters["fmt_brl"] = fmt_brl
    t.env.filters["fmt_bytes"] = fmt_bytes
    t.env.filters["fmt_mime"] = fmt_mime
    t.env.filters["sanitize_html"] = _sanitize_html
    t.env.filters["fmt_fonte_cabecalho"] = fmt_fonte_cabecalho
    t.env.filters["fmt_status"] = fmt_status
    t.env.filters["nome_curto"] = formatar_nome_curto
    t.env.filters["finalidade_label"] = finalidade_label
    t.env.filters["resolver_page_size"] = resolver_page_size
    t.env.globals["_sv"] = _BOOT_TS
    t.env.globals["marca_v"] = _marca_v
    t.env.globals["nome_sistema"] = nome_sistema
    t.env.globals["nome_instalacao"] = nome_instalacao
    t.env.globals["ui_state"] = _ui_state
    t.env.globals["papel_atual"] = _papel_atual
    t.env.globals["identificacao_atual"] = _identificacao_atual
    t.env.globals["FINALIDADES_COM_TEMPLATE"] = FINALIDADES_COM_TEMPLATE
    t.env.globals["PAGE_SIZE_OPCOES"] = PAGE_SIZE_OPCOES
    t.env.globals["cobranca_whatsapp_habilitada"] = cobranca_whatsapp_habilitada
    t.env.globals["LIMITES_ANEXOS"] = limites_envio_navegador()
    t.env.globals["LIMITES_ARQUIVO_UNICO"] = limites_arquivo_unico()
    from app.services.pessoas_duplicidade import ROTULOS_MOTIVO

    t.env.globals["ROTULOS_MOTIVO_DUPLICIDADE"] = ROTULOS_MOTIVO
    from app.settings import settings

    t.env.globals["settings"] = settings
    return t
