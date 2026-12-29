from __future__ import annotations

from pydantic import BaseModel, field_validator

from app.utils import em_centavos

_MAX_CODIGO = 20
_MAX_DESCRICAO = 255


class ServicoCreate(BaseModel):
    codigo: str
    descricao: str
    valor_unitario: float = 0

    @field_validator("codigo")
    @classmethod
    def validar_codigo(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Código é obrigatório")
        if len(v) > _MAX_CODIGO:
            raise ValueError(f"Código deve ter no máximo {_MAX_CODIGO} caracteres")
        return v

    @field_validator("descricao")
    @classmethod
    def validar_descricao(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Descrição é obrigatória")
        if len(v) > _MAX_DESCRICAO:
            raise ValueError(f"Descrição deve ter no máximo {_MAX_DESCRICAO} caracteres")
        return v

    @field_validator("valor_unitario")
    @classmethod
    def validar_valor_unitario(cls, v: float) -> float:
        # Item 25.25: o sinal vem antes do arredondamento; -0,001 viraria zero.
        if v < 0:
            raise ValueError("Valor deve ser maior ou igual a zero")
        return em_centavos(v)


class ServicoUpdate(ServicoCreate):
    pass
