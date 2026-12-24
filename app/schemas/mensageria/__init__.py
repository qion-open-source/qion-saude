from pydantic import BaseModel, Field, field_validator, model_validator

from app.whatsapp.finalidades import FINALIDADE_LABELS

TIPO_VALIDOS = {"texto", "template", "midia"}


class MensagemFilaCreate(BaseModel):
    numero_destino: str
    tipo: str
    corpo: str = ""
    template_nome: str | None = None
    template_params: dict = Field(default_factory=dict)
    agendado_para: str | None = None
    # W-02: o campo tem de vir; None só na resposta dentro da janela de 24 h, aberta pela própria pessoa.
    pessoa_id: int | None
    finalidade: str | None = None

    @field_validator("finalidade")
    @classmethod
    def finalidade_valida(cls, v):
        if v is not None and v not in FINALIDADE_LABELS:
            raise ValueError(f"finalidade inválida: {v!r}")
        return v

    @field_validator("numero_destino")
    @classmethod
    def numero_nao_vazio(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("numero_destino é obrigatório")
        from app.whatsapp.phone_validator import normalizar_numero_whatsapp

        return normalizar_numero_whatsapp(v)

    @field_validator("tipo")
    @classmethod
    def tipo_valido(cls, v):
        if v not in TIPO_VALIDOS:
            raise ValueError(f"tipo deve ser um de {TIPO_VALIDOS}")
        return v

    @model_validator(mode="after")
    def validar_corpo(self) -> "MensagemFilaCreate":
        if self.tipo == "texto" and not self.corpo.strip():
            raise ValueError("corpo é obrigatório para tipo 'texto'")
        if self.tipo == "template" and not self.template_nome:
            raise ValueError("template_nome é obrigatório para tipo 'template'")
        if self.pessoa_id is None and self.finalidade != "mensagem_resposta":
            raise ValueError("Selecione a pessoa: o consentimento do WhatsApp é conferido por pessoa.")
        return self
