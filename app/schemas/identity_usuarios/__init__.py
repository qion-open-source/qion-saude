from __future__ import annotations

import re

from pydantic import BaseModel, field_validator

from app.schemas.pessoas import normalizar_telefone

_RE_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class ConviteCreate(BaseModel):
    email: str
    telefone: str | None = None

    @field_validator("email")
    @classmethod
    def validar_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not v:
            raise ValueError("E-mail é obrigatório")
        if not _RE_EMAIL.match(v):
            raise ValueError("E-mail inválido")
        return v

    @field_validator("telefone")
    @classmethod
    def validar_telefone_campo(cls, v: str | None) -> str | None:
        return normalizar_telefone(v)


class TornarUsuarioCreate(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def validar_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not v:
            raise ValueError("E-mail é obrigatório")
        if not _RE_EMAIL.match(v):
            raise ValueError("E-mail inválido")
        return v
