from __future__ import annotations

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, field_validator

_RE_CPF = re.compile(r"^\d{11}$")
_RE_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", re.IGNORECASE)

# Item 1.117: os mesmos valores dos CHECK de sexo e estado em pessoas e pessoas_juridicas.
SEXOS_VALIDOS = frozenset({"M", "F", "X"})
UFS_VALIDAS = frozenset("AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split())


def validar_cpf(cpf: str) -> str:
    """Valida dígitos verificadores; retorna CPF só com dígitos. Ponto único de verdade
    (também usado por app/services/pessoas.py, sem duplicar o algoritmo)."""
    limpo = re.sub(r"\D", "", cpf)
    if not _RE_CPF.match(limpo):
        raise ValueError("CPF inválido — deve conter 11 dígitos numéricos")
    if len(set(limpo)) == 1:
        raise ValueError("CPF inválido")
    soma = sum(int(limpo[i]) * (10 - i) for i in range(9))
    if (soma * 10 % 11) % 10 != int(limpo[9]):
        raise ValueError("CPF inválido")
    soma = sum(int(limpo[i]) * (11 - i) for i in range(10))
    if (soma * 10 % 11) % 10 != int(limpo[10]):
        raise ValueError("CPF inválido")
    return limpo


def validar_email(email: str | None) -> str | None:
    if not email or not email.strip():
        return None
    val = email.strip().lower()
    if not _RE_EMAIL.match(val):
        raise ValueError("E-mail inválido")
    return val


def normalizar_telefone(telefone: str | None) -> str | None:
    if not telefone or not telefone.strip():
        return None
    from app.whatsapp.phone_validator import normalizar_e164_cadastro

    try:
        return normalizar_e164_cadastro(telefone)
    except ValueError:
        raise ValueError("Telefone inválido — informe DDD + número (de outro país: + e o código do país)") from None


class PessoaCreate(BaseModel):
    nome_completo: str
    data_nascimento: str
    sexo: Literal["M", "F", "X"]
    cpf: str | None = None
    email: str | None = None
    telefone: str | None = None
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = None
    bairro: str | None = None
    cidade: str | None = None
    estado: str | None = None
    cep: str | None = None

    @field_validator("nome_completo")
    @classmethod
    def validar_nome(cls, v: str) -> str:
        v = v.strip().upper()
        if len(v) < 2:
            raise ValueError("Nome deve ter ao menos 2 caracteres")
        return v

    @field_validator("data_nascimento")
    @classmethod
    def validar_data(cls, v: str) -> str:
        date.fromisoformat(v)
        return v

    @field_validator("cpf")
    @classmethod
    def validar_cpf_campo(cls, v: str | None) -> str | None:
        return validar_cpf(v) if v else None

    @field_validator("email")
    @classmethod
    def validar_email_campo(cls, v: str | None) -> str | None:
        return validar_email(v)

    @field_validator("telefone")
    @classmethod
    def validar_telefone_campo(cls, v: str | None) -> str | None:
        return normalizar_telefone(v)


class PessoaUpdate(PessoaCreate):
    pass
