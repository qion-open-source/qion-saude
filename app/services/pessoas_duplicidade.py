import re
import sqlite3
from itertools import combinations

from app.database import _normalize_str
from app.repositories import pessoas as repo
from app.repositories import pessoas_mesclagem as repo_mesclagem
from app.schemas.pessoas import normalizar_telefone
from app.services import auditoria
from app.services import pessoas_mesclagem as svc_mesclagem
from app.services.recusas import RegistroNaoEncontradoError
from app.whatsapp.phone_validator import chave_telefone, variantes_numero

_MOTIVOS_FORTES = frozenset({"cpf", "email", "nome_nascimento"})
_LIMITE = 10
# O resumo de cada cadastro na lista não leva CPF, e-mail nem telefone.
_CAMPOS_RESUMO = ("id", "nome_completo", "data_nascimento", "paciente_id", "usuario_papel")
MSG_MARCA_NAO_ENCONTRADA = "Marca não encontrada."
ROTULOS_MOTIVO = {
    "cpf": "mesmo CPF",
    "email": "mesmo e-mail",
    "nome_nascimento": "mesmo nome e data de nascimento",
    "nome": "mesmo nome",
    "telefone_nome": "mesmo telefone e primeiro nome",
    "telefone": "mesmo telefone",
}
MSG_BUSCA_NAO_CONFERE = "O texto do campo não confere com o cadastro escolhido. Escolha a pessoa de novo."
MSGS_ESCOLHA_DESCARTADA = (MSG_BUSCA_NAO_CONFERE, svc_mesclagem.MSG_CADASTRO_MESCLADO)


def _chave_nome(nome: str | None) -> str:
    return " ".join(_normalize_str(nome).split())


# Item 3.7: o texto da busca (nome, com ou sem CPF) precisa ser da pessoa cujo id veio no formulário.
def busca_confere_com_pessoa(texto_busca: str | None, nome_completo: str | None) -> bool:
    nome = _chave_nome(nome_completo)
    return bool(nome) and _chave_nome(texto_busca).startswith(nome)


# Item 3.13: sem texto no envio (None) não há o que conferir; texto vazio com id não confere.
def exigir_busca_confere(texto_busca: str | None, pessoa_id: int | None, conn: sqlite3.Connection) -> None:
    svc_mesclagem.recusar_cadastro_mesclado(conn, pessoa_id=pessoa_id)
    if texto_busca is None or not pessoa_id:
        return
    pessoa = repo.buscar_pessoa_por_id(pessoa_id, conn)
    if pessoa and not busca_confere_com_pessoa(texto_busca, pessoa["nome_completo"]):
        raise ValueError(MSG_BUSCA_NAO_CONFERE)


def _variantes_telefone(telefone: str) -> list[str]:
    try:
        numero = normalizar_telefone(telefone)
    except ValueError:
        # Número que o cadastro recusa (ex.: celular antigo como a Meta manda) ainda casa pela forma canônica.
        numero = chave_telefone(telefone)
    return variantes_numero(numero or "")


def _motivos(candidata, cpf, email, chave, nascimento, telefones) -> list[str]:
    motivos = []
    if cpf and candidata["cpf"] == cpf:
        motivos.append("cpf")
    if email and (candidata["email"] or "").lower() == email:
        motivos.append("email")
    chave_candidata = _chave_nome(candidata["nome_completo"])
    if chave and chave_candidata == chave:
        nascimento_candidata = (candidata["data_nascimento"] or "")[:10]
        if not nascimento or not nascimento_candidata:
            motivos.append("nome")
        elif nascimento == nascimento_candidata:
            motivos.append("nome_nascimento")
    if chave and candidata["telefone"] in telefones and chave_candidata.split()[:1] == chave.split()[:1]:
        motivos.append("telefone_nome")
    elif not chave and candidata["telefone"] in telefones:
        # Item 3.8: sem nome no formulário (convite), o mesmo telefone basta para um aviso médio.
        motivos.append("telefone")
    return motivos


MSG_PESSOA_NAO_ATENDIDA = "Cadastro de pessoa que você não atende"


# Item 25.21: ao profissional, quem ele não atende aparece só pelo motivo; nome e nascimento ligariam o CPF, o e-mail
# ou o telefone digitado a uma pessoa.
def _sem_identificacao(achada: dict) -> dict:
    return {
        **achada,
        "id": None,
        "nome_completo": MSG_PESSOA_NAO_ATENDIDA,
        "data_nascimento": None,
        "paciente_id": None,
        "usuario_papel": None,
        "responsavel": False,
        "oculta": True,
    }


# Item 3.2: possíveis cadastros duplicados; o resultado nunca leva CPF, e-mail ou telefone da outra pessoa.
def procurar_possiveis_duplicadas(
    dados: dict,
    conn: sqlite3.Connection,
    ignorar_pessoa_id: int | None = None,
    profissional_id: int | None = None,
) -> list[dict]:
    cpf = re.sub(r"\D", "", dados.get("cpf") or "")
    cpf = cpf if len(cpf) == 11 else None
    email = (dados.get("email") or "").strip().lower() or None
    chave = _chave_nome(dados.get("nome_completo"))
    nascimento = (dados.get("data_nascimento") or "").strip()[:10]
    telefones = _variantes_telefone(dados.get("telefone") or "")
    candidatas = repo.listar_candidatas_duplicidade(
        cpf, email, chave.split()[0] if chave else None, telefones, ignorar_pessoa_id, conn
    )
    achadas = []
    for c in candidatas:
        motivos = _motivos(c, cpf, email, chave, nascimento, telefones)
        if not motivos:
            continue
        achadas.append(
            {
                "id": c["id"],
                "nome_completo": c["nome_completo"],
                "data_nascimento": c["data_nascimento"],
                "paciente_id": c["paciente_id"],
                "usuario_papel": c["usuario_papel"],
                "responsavel": bool(c["responsavel"]),
                "motivos": motivos,
                "forte": bool(_MOTIVOS_FORTES.intersection(motivos)),
            }
        )
    # A do mesmo CPF vai à frente das demais fortes para o corte em 10 nunca escondê-la.
    achadas.sort(key=lambda a: (not a["forte"], "cpf" not in a["motivos"], a["nome_completo"], a["id"]))
    achadas = achadas[:_LIMITE]
    if profissional_id is None:
        return achadas
    return [
        a if repo.pessoa_atendida_por_usuario(a["id"], profissional_id, conn) else _sem_identificacao(a)
        for a in achadas
    ]


# Envio de cadastro novo: None = pode gravar. CPF igual nunca grava; as demais fortes, só com confirmar_nova=1.
def barreira_envio(dados: dict, conn: sqlite3.Connection, profissional_id: int | None = None) -> dict | None:
    achadas = procurar_possiveis_duplicadas(dados, conn, profissional_id=profissional_id)
    mesmo_cpf = any("cpf" in a["motivos"] for a in achadas)
    liberado = dados.get("confirmar_nova") == "1" or not any(a["forte"] for a in achadas)
    if not mesmo_cpf and liberado:
        return None
    return {
        "erro": "Este CPF já está cadastrado." if mesmo_cpf else "Possível cadastro duplicado.",
        "possiveis_duplicadas": achadas,
        "pode_confirmar": not mesmo_cpf,
    }


# Item 3.6: só quem divide e-mail, nome ou telefone é comparado, para não cruzar o banco inteiro par a par.
def _pares_candidatos(cadastros: list) -> set[tuple[int, int]]:
    grupos: dict[tuple[str, str], list[int]] = {}
    for c in cadastros:
        chaves = (
            ("email", (c["email"] or "").strip().lower()),
            ("nome", _chave_nome(c["nome_completo"])),
            ("telefone", chave_telefone(c["telefone"] or "")),
        )
        for chave in chaves:
            if chave[1]:
                grupos.setdefault(chave, []).append(c["id"])
    return {par for ids in grupos.values() for par in combinations(sorted(ids), 2)}


def _filtrar_por_nome(pares: list[dict], q: str | None) -> list[dict]:
    if not q:
        return pares
    termo = _chave_nome(q)
    return [p for p in pares if any(termo in _chave_nome(p[lado]["nome_completo"]) for lado in ("a", "b"))]


def _comparaveis(c) -> tuple:
    return (
        (c["email"] or "").strip().lower() or None,
        _chave_nome(c["nome_completo"]),
        (c["data_nascimento"] or "")[:10],
        _variantes_telefone(c["telefone"] or ""),
    )


# Item 3.36: o que está gravado fora do padrão num dos lados casa quando a comparação parte do outro.
def _motivos_do_par(x, y) -> list[str]:
    ida = _motivos(y, None, *_comparaveis(x))
    volta = _motivos(x, None, *_comparaveis(y))
    return [m for m in ROTULOS_MOTIVO if m in ida or m in volta]


# Item 3.6: os motivos saem de _motivos, a mesma regra do aviso do cadastro.
def listar_pares_suspeitos(conn: sqlite3.Connection, q: str | None = None) -> list[dict]:
    cadastros = {c["id"]: c for c in repo.listar_cadastros_para_duplicidade(conn)}
    marcados = repo.listar_pares_nao_duplicados(conn)
    pares = []
    for par in _pares_candidatos(list(cadastros.values())) - marcados:
        x, y = cadastros[par[0]], cadastros[par[1]]
        cpfs = {re.sub(r"\D", "", c["cpf"] or "") for c in (x, y)}
        if "" not in cpfs and len(cpfs) == 2:
            continue
        motivos = _motivos_do_par(x, y)
        if not motivos:
            continue
        pares.append(
            {
                "a": {campo: x[campo] for campo in _CAMPOS_RESUMO},
                "b": {campo: y[campo] for campo in _CAMPOS_RESUMO},
                "motivos": motivos,
                "forte": bool(_MOTIVOS_FORTES.intersection(motivos)),
            }
        )
    pares.sort(key=lambda p: (not p["forte"], p["a"]["nome_completo"], p["a"]["id"], p["b"]["id"]))
    return _filtrar_por_nome(pares, q)


def listar_nao_duplicidades(conn: sqlite3.Connection, q: str | None = None) -> list[dict]:
    marcas = [
        {
            "id": m["id"],
            "criado_em": m["criado_em"],
            **{lado: {campo: m[f"{lado}_{campo}"] for campo in _CAMPOS_RESUMO} for lado in ("a", "b")},
        }
        for m in repo.listar_marcas_nao_duplicidade(conn)
    ]
    return _filtrar_por_nome(marcas, q)


def marcar_nao_duplicidade(
    pessoa_id_1: int, pessoa_id_2: int, usuario_id: int | None, conn: sqlite3.Connection
) -> None:
    if pessoa_id_1 == pessoa_id_2:
        raise ValueError(svc_mesclagem.MSG_MESMO_CADASTRO)
    pessoa_a_id, pessoa_b_id = sorted((pessoa_id_1, pessoa_id_2))
    conn.execute("BEGIN IMMEDIATE")
    try:
        for pessoa_id in (pessoa_a_id, pessoa_b_id):
            pessoa = repo_mesclagem.buscar_pessoa_completa(pessoa_id, conn)
            if not pessoa:
                raise RegistroNaoEncontradoError(svc_mesclagem.MSG_NAO_ENCONTRADO)
            # Item 1.127: já mesclado segue 422, como todo id de formulário que saiu da mesclagem (item 3.26).
            if pessoa["mesclada_em_id"]:
                raise ValueError(svc_mesclagem.MSG_JA_MESCLADO)
        marca_id = repo.inserir_nao_duplicidade(pessoa_a_id, pessoa_b_id, usuario_id, conn)
        if marca_id:
            depois = {"pessoa_a_id": pessoa_a_id, "pessoa_b_id": pessoa_b_id}
            auditoria.registrar(conn, usuario_id, "CREATE", "pessoas_nao_duplicadas", marca_id, depois=depois)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def desfazer_nao_duplicidade(marca_id: int, usuario_id: int | None, conn: sqlite3.Connection) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        marca = repo.buscar_marca_nao_duplicidade(marca_id, conn)
        if not marca:
            raise ValueError(MSG_MARCA_NAO_ENCONTRADA)
        repo.apagar_nao_duplicidade(marca_id, conn)
        auditoria.registrar(conn, usuario_id, "DELETE", "pessoas_nao_duplicadas", marca_id, antes=dict(marca))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
