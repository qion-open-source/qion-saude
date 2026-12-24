from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, field_validator

_MAX_NOME_CATEGORIA = 120
_MAX_DESCRICAO_CATEGORIA = 255
_MAX_CODIGO_POP = 40
_MAX_TITULO_POP = 200
_MAX_ORGAO_REGULADOR = 60
_MAX_VERSAO = 20


class CategoriaCreate(BaseModel):
    nome: str
    descricao: str | None = None

    @field_validator("nome")
    @classmethod
    def validar_nome(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Nome é obrigatório")
        if len(v) > _MAX_NOME_CATEGORIA:
            raise ValueError(f"Nome deve ter no máximo {_MAX_NOME_CATEGORIA} caracteres")
        return v

    @field_validator("descricao")
    @classmethod
    def validar_descricao(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if not v:
            return None
        if len(v) > _MAX_DESCRICAO_CATEGORIA:
            raise ValueError(f"Descrição deve ter no máximo {_MAX_DESCRICAO_CATEGORIA} caracteres")
        return v


class CategoriaUpdate(CategoriaCreate):
    pass


class ModeloCreate(BaseModel):
    codigo_pop: str
    titulo: str
    categoria_id: int
    orgao_regulador: str | None = None
    versao: str = "1.0"
    fonte_cabecalho: Literal["auto", "pf", "pj"] = "auto"

    @field_validator("codigo_pop")
    @classmethod
    def validar_codigo_pop(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Código do POP é obrigatório")
        if len(v) > _MAX_CODIGO_POP:
            raise ValueError(f"Código do POP deve ter no máximo {_MAX_CODIGO_POP} caracteres")
        return v

    @field_validator("titulo")
    @classmethod
    def validar_titulo(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Título é obrigatório")
        if len(v) > _MAX_TITULO_POP:
            raise ValueError(f"Título deve ter no máximo {_MAX_TITULO_POP} caracteres")
        return v

    @field_validator("categoria_id")
    @classmethod
    def validar_categoria_id(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("Categoria é obrigatória")
        return v

    @field_validator("orgao_regulador")
    @classmethod
    def validar_orgao_regulador(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if not v:
            return None
        if len(v) > _MAX_ORGAO_REGULADOR:
            raise ValueError(f"Órgão regulador deve ter no máximo {_MAX_ORGAO_REGULADOR} caracteres")
        return v

    @field_validator("versao")
    @classmethod
    def validar_versao(cls, v: str) -> str:
        v = (v or "").strip() or "1.0"
        if len(v) > _MAX_VERSAO:
            raise ValueError(f"Versão deve ter no máximo {_MAX_VERSAO} caracteres")
        return v


class ModeloUpdate(ModeloCreate):
    pass
