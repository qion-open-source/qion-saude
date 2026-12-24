from __future__ import annotations

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, field_validator

from app.schemas.pessoas import normalizar_telefone

_RE_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class PerfilUpdate(BaseModel):
    nome_completo: str
    data_nascimento: str | None = None
    sexo: Literal["M", "F", "X"] | None = None
    # usuarios.email é NOT NULL UNIQUE; cpf é imutável após criação (sem endpoint de alteração)
    email: str
    telefone: str | None = None
    cep: str | None = None
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = None
    bairro: str | None = None
    cidade: str | None = None
    estado: str | None = None

    @field_validator("email")
    @classmethod
    def validar_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not v:
            raise ValueError("E-mail é obrigatório")
        if not _RE_EMAIL.match(v):
            raise ValueError("E-mail inválido")
        return v

    @field_validator("nome_completo")
    @classmethod
    def validar_nome(cls, v: str) -> str:
        v = v.strip().upper()
        if len(v) < 2:
            raise ValueError("Nome deve ter ao menos 2 caracteres")
        return v

    @field_validator("data_nascimento")
    @classmethod
    def validar_data_nascimento(cls, v: str | None) -> str | None:
        if v:
            date.fromisoformat(v)
        return v

    @field_validator("telefone")
    @classmethod
    def validar_telefone(cls, v: str | None) -> str | None:
        return normalizar_telefone(v)
