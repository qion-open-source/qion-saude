_ENDERECO = ("cep", "logradouro", "numero", "bairro", "cidade", "estado")
_CAMPOS_PERFIL = (
    ("Data de nascimento", ("data_nascimento",)),
    ("Sexo", ("sexo",)),
    ("Telefone", ("telefone",)),
    ("Endereço", _ENDERECO),
)
_LOGOMARCA = (("Logomarca", ("logomarca_foto",)),)
_CAMPOS_EMPRESA = (
    ("E-mail", ("email",)),
    ("Telefone", ("telefone",)),
    ("Código", ("codigo",)),
    ("Endereço", _ENDERECO),
)
_CAMPOS_PROFISSIONAL = (
    ("Ocupação", ("ocupacao",)),
    ("Especialidade", ("especialidade",)),
    ("Registro profissional", ("identidade",)),
    ("Assinatura", ("assinatura_imagem",)),
)
_CHAVE_ILEGIVEL = "Chave não pôde ser lida."


def _selo(rotulo: str, classe: str, detalhe: str = "") -> dict:
    return {"rotulo": rotulo, "classe": classe, "detalhe": detalhe}


def _cadastro(dados: dict, campos: tuple) -> dict:
    faltando = [rotulo for rotulo, chaves in campos if any(not dados.get(chave) for chave in chaves)]
    if faltando:
        return _selo("Incompleto", "badge-warning", "Falta: " + ", ".join(faltando) + ".")
    return _selo("Completo", "badge-success")


def situacao_perfil(perfil: dict, papel: str) -> dict:
    campos = _CAMPOS_PERFIL + _LOGOMARCA if papel == "administrador" else _CAMPOS_PERFIL
    return _cadastro(perfil, campos)


def situacao_empresa(pj: dict | None) -> dict:
    if not pj:
        return _selo("Não cadastrada", "badge-muted")
    return _cadastro(pj, _CAMPOS_EMPRESA)


def situacao_profissional(profissional: dict | None) -> dict:
    return _cadastro(profissional or {}, _CAMPOS_PROFISSIONAL)


def situacao_certificado(certificado: dict | None) -> dict:
    if not certificado:
        return _selo("Não instalado", "badge-muted")
    if certificado["vencido"]:
        return _selo("Vencido", "badge-danger")
    if certificado["alerta_vencimento"]:
        dias = certificado["dias_restantes"]
        return _selo(f"Vence em {dias} dia" if dias == 1 else f"Vence em {dias} dias", "badge-warning")
    return _selo("Válido", "badge-success")


def situacao_whatsapp(config: dict | None) -> dict:
    if not config or not config.get("wapp_token_cifrado"):
        return _selo("Não configurado", "badge-muted")
    if not config.get("wapp_token"):
        return _selo("Inválido", "badge-danger", _CHAVE_ILEGIVEL)
    if not config.get("wapp_phone_id"):
        return _selo("Inválido", "badge-danger", "Falta o Phone ID.")
    return _selo("Configurado", "badge-success")


def situacao_email(config: dict | None) -> dict:
    if not config or not config.get("api_key_cifrada"):
        return _selo("Não configurado", "badge-muted")
    if config.get("api_key_ilegivel"):
        return _selo("Inválido", "badge-danger", _CHAVE_ILEGIVEL)
    if not config.get("remetente_email"):
        return _selo("Inválido", "badge-danger", "Falta o e-mail do remetente.")
    return _selo("Configurado", "badge-success")


def situacao_identidade(nome: str | None, icone: str | None, logo: str | None) -> dict:
    faltando = [rotulo for rotulo, valor in (("Nome", nome), ("Ícone", icone), ("Logotipo", logo)) if not valor]
    if len(faltando) == 3:
        return _selo("Não configurado", "badge-muted")
    if faltando:
        return _selo("Incompleto", "badge-warning", "Falta: " + ", ".join(faltando) + ".")
    return _selo("Configurado", "badge-success")
