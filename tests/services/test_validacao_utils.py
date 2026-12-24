import asyncio
from typing import Literal

import pytest
from pydantic import BaseModel, ValidationError, field_validator

from app.services import (
    _validacao_utils,
    calendario,
    documentos,
    financeiro,
    identity,
    identity_usuarios,
    pessoas,
    pops,
    prontuarios,
    servicos,
)


class _Modelo(BaseModel):
    nome: str

    @field_validator("nome")
    @classmethod
    def validar_nome(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Nome é obrigatório")
        return v


def _erro_de(**dados) -> ValidationError:
    try:
        _Modelo(**dados)
    except ValidationError as e:
        return e
    raise AssertionError("esperava ValidationError")


def test_mensagem_validacao_tira_o_prefixo_do_validador():
    from app.services._validacao_utils import mensagem_validacao

    assert mensagem_validacao(_erro_de(nome="  ")) == "Nome é obrigatório"


def test_mensagem_validacao_traduz_campo_ausente():
    from app.services._validacao_utils import mensagem_validacao

    assert mensagem_validacao(_erro_de()) == "Campo obrigatório não preenchido: nome"


class _Escolha(BaseModel):
    sexo: Literal["M", "F", "X"]


@pytest.mark.parametrize(
    ("sexo", "esperado"),
    [("", "Campo obrigatório não preenchido: sexo"), ("Z", "Valor inválido no campo sexo")],
)
def test_mensagem_validacao_traduz_opcao(sexo, esperado):
    from app.services._validacao_utils import mensagem_validacao

    with pytest.raises(ValidationError) as exc:
        _Escolha(sexo=sexo)

    assert mensagem_validacao(exc.value) == esperado


def test_cadastro_de_pessoa_sem_sexo_responde_em_portugues(client_autenticado):
    dados = {"nome_completo": "Pessoa Nova Teste", "data_nascimento": "1990-01-01", "sexo": ""}

    resp = client_autenticado.post("/pessoas/novo", data=dados, follow_redirects=False)

    assert resp.status_code == 422
    assert "Campo obrigatório não preenchido: sexo" in resp.text
    assert "Input should" not in resp.text


_POP_SEM_CODIGO = {"codigo_pop": "", "titulo": "Titulo", "categoria_id": 1}

_CASOS = [
    (
        "calendario.criar_evento",
        lambda c: calendario.criar_evento(1, "", "PONTUAL", None, "2026-01-01", c),
        "Título é obrigatório",
    ),
    (
        "documentos.criar_modelo",
        lambda c: documentos.criar_modelo("", "d", "atestado", "<p>x</p>", 1, c),
        "Título é obrigatório",
    ),
    (
        "documentos.atualizar_modelo",
        lambda c: documentos.atualizar_modelo(1, "", "d", "atestado", "<p>x</p>", c),
        "Título é obrigatório",
    ),
    ("financeiro.criar_operadora", lambda c: financeiro.criar_operadora("", c), "Nome é obrigatório"),
    ("financeiro.atualizar_operadora", lambda c: financeiro.atualizar_operadora(1, "", c), "Nome é obrigatório"),
    ("financeiro.criar_categoria", lambda c: financeiro.criar_categoria("", "receita", c), "Nome é obrigatório"),
    (
        "financeiro.atualizar_categoria",
        lambda c: financeiro.atualizar_categoria(1, "", "receita", c),
        "Nome é obrigatório",
    ),
    (
        "identity.atualizar_perfil",
        lambda c: identity.atualizar_perfil(1, {"email": "x", "nome_completo": "Ana"}, c),
        "E-mail inválido",
    ),
    ("identity_usuarios.convidar", lambda c: identity_usuarios.convidar("x", "colaborador", 1, c), "E-mail inválido"),
    (
        "identity_usuarios.criar_usuario_para_pessoa",
        lambda c: asyncio.run(identity_usuarios.criar_usuario_para_pessoa(1, "x", "colaborador", 1, c)),
        "E-mail inválido",
    ),
    (
        "pessoas.criar_pessoa_standalone",
        lambda c: pessoas.criar_pessoa_standalone({"nome_completo": "A"}, c),
        "Nome deve ter ao menos 2 caracteres",
    ),
    (
        "pessoas.atualizar_pessoa_standalone",
        lambda c: pessoas.atualizar_pessoa_standalone(1, {"nome_completo": "A"}, c),
        "Nome deve ter ao menos 2 caracteres",
    ),
    ("pops.criar_categoria", lambda c: pops.criar_categoria("", None, c), "Nome é obrigatório"),
    ("pops.atualizar_categoria", lambda c: pops.atualizar_categoria(1, "", None, c), "Nome é obrigatório"),
    ("pops.criar_modelo", lambda c: pops.criar_modelo(dict(_POP_SEM_CODIGO), c), "Código do POP é obrigatório"),
    (
        "pops.atualizar_modelo",
        lambda c: pops.atualizar_modelo(1, dict(_POP_SEM_CODIGO), c),
        "Código do POP é obrigatório",
    ),
    ("prontuarios.criar_modelo", lambda c: prontuarios.criar_modelo("", "d", "<p>x</p>", c), "Título é obrigatório"),
    (
        "prontuarios.atualizar_modelo",
        lambda c: prontuarios.atualizar_modelo(1, "", "d", "<p>x</p>", c),
        "Título é obrigatório",
    ),
    ("servicos.criar", lambda c: servicos.criar("", "x", c), "Código é obrigatório"),
    ("servicos.atualizar", lambda c: servicos.atualizar(1, "", "x", c), "Código é obrigatório"),
]


@pytest.mark.parametrize(("chamada", "esperado"), [(c[1], c[2]) for c in _CASOS], ids=[c[0] for c in _CASOS])
def test_servico_devolve_mensagem_sem_prefixo(chamada, esperado, db_conn_com_dados):
    with pytest.raises(ValueError) as exc:
        chamada(db_conn_com_dados)
    assert str(exc.value) == esperado


# Item 1.122 do painel Achados de Uso: conferência comum das datas e horas que chegam de formulário.


@pytest.mark.parametrize("valor", ["2026-11-27", "2024-02-29"])
def test_conferir_data_aceita_data_real(valor):
    assert _validacao_utils.conferir_data(valor, "data de teste") == valor


@pytest.mark.parametrize(
    "valor", ["", None, "2026-13-45", "2026-02-30", "27/11/2026", "2026-11-27T10:00", " 2026-11-27", "20261127"]
)
def test_conferir_data_recusa_texto_que_nao_e_data(valor):
    with pytest.raises(ValueError, match=r"^Data inválida no campo data de teste\.$"):
        _validacao_utils.conferir_data(valor, "data de teste")


@pytest.mark.parametrize("valor", ["2026-11-27T10:30", "2026-11-27T10:30:15"])
def test_conferir_data_hora_aceita_o_formato_da_tela(valor):
    assert _validacao_utils.conferir_data_hora(valor, "início") == valor


@pytest.mark.parametrize(
    "valor",
    [
        "",
        None,
        "2026-11-27",
        "2026-11-27 10:30",
        "2026-11-27T25:00",
        "2026-02-30T10:00",
        "20261127T1030",
        "2026-11-27T10:30+03:00",
        "2026-11-27T10:30:00.5",
    ],
)
def test_conferir_data_hora_recusa_texto_fora_do_formato(valor):
    with pytest.raises(ValueError, match=r"^Data e hora inválidas no campo início\.$"):
        _validacao_utils.conferir_data_hora(valor, "início")
