from __future__ import annotations

from pydantic import BaseModel, field_validator

_MAX_NOME = 120


class OperadoraCreate(BaseModel):
    nome: str

    @field_validator("nome")
    @classmethod
    def validar_nome(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Nome é obrigatório")
        if len(v) > _MAX_NOME:
            raise ValueError(f"Nome deve ter no máximo {_MAX_NOME} caracteres")
        return v


class OperadoraUpdate(OperadoraCreate):
    pass


class CategoriaCreate(BaseModel):
    nome: str
    tipo: str

    @field_validator("nome")
    @classmethod
    def validar_nome(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Nome é obrigatório")
        if len(v) > _MAX_NOME:
            raise ValueError(f"Nome deve ter no máximo {_MAX_NOME} caracteres")
        return v

    @field_validator("tipo")
    @classmethod
    def validar_tipo(cls, v: str) -> str:
        if v not in ("receita", "despesa", "ambos"):
            raise ValueError("Tipo de categoria inválido")
        return v


class CategoriaUpdate(CategoriaCreate):
    pass
