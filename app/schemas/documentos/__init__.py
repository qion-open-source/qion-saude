from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, field_validator


class ModeloCreate(BaseModel):
    titulo: str
    descricao: str
    tipos_compativeis: str
    conteudo: str = ""
    fonte_cabecalho: Literal["auto", "pf", "pj"] = "auto"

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

    @field_validator("tipos_compativeis")
    @classmethod
    def validar_tipos_compativeis(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Os tipos são obrigatórios.")
        return v


class ModeloUpdate(ModeloCreate):
    pass
