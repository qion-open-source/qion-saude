import sqlite3

from fastapi import Cookie, Depends, HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app import recursos
from app.database import get_connection
from app.erros import ErroTela
from app.repositories import identity as repo_identity
from app.repositories import pessoas_mesclagem as repo_mesclagem


def get_db():
    conn = get_connection()
    try:
        yield conn
    finally:
        conn.close()


def origem_do_pedido(request: Request) -> str:
    # Item 25.5: atrás do nginx o app só vê 127.0.0.1; o nginx põe em X-Real-IP o endereço de quem pediu
    # (deploy/nginx.conf, com o da Cloudflare já trocado pelo real em deploy/nginx-http.conf).
    host = request.client.host if request.client else ""
    if host in ("127.0.0.1", "::1"):
        return request.headers.get("X-Real-IP", host)
    return host


# Item 25.1: textos que já estiveram no código e no setup-vps.sh; com eles, qualquer um fabrica a sessão.
_SEGREDOS_PUBLICOS = {"dev-secret-change-in-production", "TROQUE_POR_STRING_ALEATORIA_LONGA"}
_SEGREDO_MINIMO = 32


def exigir_segredo_de_sessao() -> str:
    from app.settings import settings

    segredo = settings.admin_secret
    if len(segredo.strip()) < _SEGREDO_MINIMO or segredo.strip() in _SEGREDOS_PUBLICOS:
        raise RuntimeError(
            "QUION_ADMIN_SECRET ausente, de exemplo ou com menos de 32 caracteres no .env: o sistema não inicia sem um "
            'segredo próprio. Gere com: python -c "import secrets; print(secrets.token_hex(32))"'
        )
    return segredo


def _get_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(exigir_segredo_de_sessao(), salt="qion-session")


def criar_cookie_sessao(
    usuario_id: int,
    lembrar: bool = True,
    requer_troca: bool = False,
    versao: int = 0,
) -> str:
    s = _get_serializer()
    return s.dumps({"uid": usuario_id, "lembrar": lembrar, "rt": 1 if requer_troca else 0, "sv": versao})


def ler_cookie_sessao(qion_session: str | None) -> dict | None:
    if not qion_session:
        return None
    try:
        payload = _get_serializer().loads(qion_session, max_age=86400 * 30)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(payload, dict):
        payload = {"uid": payload}
    return {"uid": payload.get("uid"), "lembrar": payload.get("lembrar", True), "sv": payload.get("sv", 0)}


def get_current_user(
    request: Request,
    qion_session: str | None = Cookie(default=None),
    conn: sqlite3.Connection = Depends(get_db),
) -> int:
    if not qion_session:
        _checar_setup_ou_login(conn)

    try:
        s = _get_serializer()
        payload = s.loads(qion_session, max_age=86400 * 30)

        if isinstance(payload, dict):
            usuario_id = payload["uid"]
            lembrar = payload.get("lembrar", True)
            requer_troca = payload.get("rt", 0)
            versao = payload.get("sv", 0)
        else:
            usuario_id = payload
            lembrar = True
            requer_troca = 0
            versao = 0

        if not lembrar:
            from app.settings import settings

            s.loads(qion_session, max_age=3600 * settings.session_ttl_horas)

        if requer_troca and not request.url.path.startswith("/identity/redefinir-senha"):
            raise HTTPException(
                status_code=302,
                headers={"Location": "/identity/redefinir-senha"},
            )

    except (BadSignature, SignatureExpired) as exc:
        raise HTTPException(status_code=302, headers={"Location": "/identity/login"}) from exc

    try:
        existe = conn.execute(
            "SELECT requer_troca_senha, sessao_versao FROM usuarios WHERE id = ? AND ativo = 1", (usuario_id,)
        ).fetchone()
    except sqlite3.OperationalError:
        existe = None

    if not existe:
        _checar_setup_ou_login(conn)

    # Item 19.96: Sair, Encerrar e a troca de senha somam 1 na versão; a cópia antiga do cookie volta ao login.
    if existe["sessao_versao"] != versao:
        raise HTTPException(status_code=302, headers={"Location": "/identity/login"})

    if existe["requer_troca_senha"] and not request.url.path.startswith("/identity/redefinir-senha"):
        raise HTTPException(
            status_code=302,
            headers={"Location": "/identity/redefinir-senha"},
        )

    return usuario_id


def _checar_setup_ou_login(conn: sqlite3.Connection) -> None:
    try:
        count = repo_identity.contar_usuarios_ativos(conn)
    except sqlite3.OperationalError:
        count = 0

    destino = "/identity/setup" if count == 0 else "/identity/login"
    raise HTTPException(status_code=302, headers={"Location": destino})


def _recusar_mesclado(request: Request, parametro: str, buscar_destino, mensagem: str, conn: sqlite3.Connection):
    valor = request.path_params.get(parametro, "")
    if valor.isdecimal() and buscar_destino(int(valor), conn):
        raise ErroTela(mensagem, 404)


# O get_current_user vem antes: sem sessão, a resposta segue sendo o login, sem revelar qual id foi mesclado.
def recusar_pessoa_mesclada(
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
    _usuario_id: int = Depends(get_current_user),
) -> None:
    _recusar_mesclado(request, "pessoa_id", repo_mesclagem.buscar_destino_da_pessoa, "Pessoa não encontrada", conn)


def recusar_paciente_mesclado(
    request: Request,
    conn: sqlite3.Connection = Depends(get_db),
    _usuario_id: int = Depends(get_current_user),
) -> None:
    _recusar_mesclado(
        request, "paciente_id", repo_mesclagem.buscar_destino_do_paciente, "Paciente não encontrado", conn
    )


def _papel_por_id(usuario_id: int, conn: sqlite3.Connection) -> str:
    return repo_identity.buscar_papel_por_id(usuario_id, conn) or "profissional"


def get_papel_usuario(
    usuario_id: int = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db),
) -> str:
    return _papel_por_id(usuario_id, conn)


def get_current_user_opcional(
    qion_session: str | None = Cookie(default=None),
    conn: sqlite3.Connection = Depends(get_db),
) -> int | None:
    """Como get_current_user, mas retorna None em vez de redirecionar/levantar exceção quando
    não há sessão válida. Uso restrito a rotas com mecanismo de autorização alternativo (ex.:
    token de posse via hash) — nunca usar para proteger uma ação que só deveria ser feita por
    usuário autenticado."""
    if not qion_session:
        return None
    try:
        s = _get_serializer()
        payload = s.loads(qion_session, max_age=86400 * 30)
        usuario_id = payload["uid"] if isinstance(payload, dict) else payload
        versao = payload.get("sv", 0) if isinstance(payload, dict) else 0
    except (BadSignature, SignatureExpired, KeyError, TypeError):
        return None
    existe = conn.execute("SELECT sessao_versao FROM usuarios WHERE id = ? AND ativo = 1", (usuario_id,)).fetchone()
    return usuario_id if existe and existe["sessao_versao"] == versao else None


def papel_permitido(*papeis: str):
    def _dependencia(papel: str = Depends(get_papel_usuario)) -> None:
        if papel not in papeis:
            raise HTTPException(status_code=403, detail="Acesso não permitido para este papel.")

    return _dependencia


def usuario_id_visibilidade(
    usuario_id: int = Depends(get_current_user),
    papel: str = Depends(get_papel_usuario),
) -> int | None:
    """usuario_id para filtrar listagens: o próprio para profissional, None
    (visão 'todos') para administrador/colaborador."""
    return usuario_id if papel == "profissional" else None


def exigir_cobranca_whatsapp() -> None:
    if not recursos.cobranca_whatsapp_habilitada():
        raise HTTPException(status_code=404)
