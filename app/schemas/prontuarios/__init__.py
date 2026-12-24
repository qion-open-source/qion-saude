from __future__ import annotations

from pydantic import BaseModel, field_validator


class ModeloCreate(BaseModel):
    titulo: str
    descricao: str
    conteudo: str = ""

    @field_validator("titulo")
    @classmethod
    def validar_titulo(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Título é obrigatório")
        return v

    @field_validator("descricao")
    @classmethod
    def validar_descricao(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("A descrição é obrigatória.")
        return v


class ModeloUpdate(ModeloCreate):
    pass
