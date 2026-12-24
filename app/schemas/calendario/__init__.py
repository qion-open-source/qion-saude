from __future__ import annotations

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, field_validator, model_validator

# FIXO: MM-DD (mês-dia recorrente); MOVEL: PASCOA±N (relativo à Páscoa)
_RE_FIXO = re.compile(r"^(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")
_RE_MOVEL = re.compile(r"^PASCOA([+-]\d+)?$", re.IGNORECASE)
_RE_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MSG_FIXO = "FIXO requer padrao no formato MM-DD, com um dia que existe no mês (ex: 12-25)"


# Item 24.15: 02-30 passava pelo desenho MM-DD e nunca aparecia no calendário; 02-29 vale (ano bissexto).
def padrao_fixo_valido(padrao: str | None) -> bool:
    if not padrao or not _RE_FIXO.match(padrao):
        return False
    mes, dia = (int(parte) for parte in padrao.split("-"))
    try:
        date(2000, mes, dia)
    except ValueError:
        return False
    return True


class EventoBase(BaseModel):
    titulo: str
    tipo: Literal["PONTUAL", "FIXO", "MOVEL"] = "PONTUAL"
    padrao: str | None = None
    data_programada: str | None = None

    @field_validator("titulo")
    @classmethod
    def validar_titulo(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Título é obrigatório")
        if len(v) > 100:
            raise ValueError("Título muito longo (máx 100 caracteres)")
        return v

    @model_validator(mode="after")
    def validar_campos_por_tipo(self) -> EventoBase:
        if self.tipo == "FIXO":
            if not padrao_fixo_valido(self.padrao):
                raise ValueError(_MSG_FIXO)
        elif self.tipo == "MOVEL":
            if not self.padrao or not _RE_MOVEL.match(self.padrao):
                raise ValueError("MOVEL requer padrao no formato PASCOA ou PASCOA±N (ex: PASCOA-2)")
        elif self.tipo == "PONTUAL":
            if not self.data_programada or not _RE_DATA.match(self.data_programada):
                raise ValueError("PONTUAL requer data_programada no formato YYYY-MM-DD")
        return self
