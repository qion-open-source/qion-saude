import re

import phonenumbers
from phonenumbers import NumberParseException


def normalizar_e164(telefone: str) -> str:
    try:
        numero = phonenumbers.parse(telefone.strip(), "BR")
    except NumberParseException as e:
        raise ValueError(f"Número inválido: {telefone!r}") from e
    if not phonenumbers.is_valid_number(numero):
        raise ValueError(f"Número inválido: {telefone!r}")
    return phonenumbers.format_number(numero, phonenumbers.PhoneNumberFormat.E164)


def is_valido(telefone: str) -> bool:
    try:
        normalizar_e164(telefone)
        return True
    except ValueError:
        return False


# Cadastro: celular brasileiro digitado sem o nono dígito (DDD + 8 dígitos de 6 a 9) é gravado com o 9.
def normalizar_e164_cadastro(telefone: str) -> str:
    try:
        return normalizar_e164(telefone)
    except ValueError:
        digitos = re.sub(r"\D", "", telefone or "")
        if len(digitos) == 12 and digitos.startswith("55"):
            digitos = digitos[2:]
        if len(digitos) == 10 and digitos[2] in "6789":
            return normalizar_e164(f"{digitos[:2]}9{digitos[2:]}")
        raise


# A Meta manda o celular brasileiro antigo sem o nono dígito (ex.: 553184294661); a resposta vai para ele como veio.
def normalizar_numero_whatsapp(telefone: str) -> str:
    try:
        return normalizar_e164(telefone)
    except ValueError:
        digitos = re.sub(r"\D", "", telefone or "")
        if len(digitos) == 12 and digitos.startswith("55") and digitos[4] in "6789":
            if is_valido(f"+{digitos[:4]}9{digitos[4:]}"):
                return f"+{digitos}"
        raise


# Forma única para comparar números: E.164 e, no celular brasileiro, sempre com o nono dígito.
def chave_telefone(telefone: str) -> str:
    try:
        numero = normalizar_numero_whatsapp(telefone)
    except ValueError:
        return (telefone or "").strip()
    digitos = numero[1:]
    if len(digitos) == 12 and digitos.startswith("55") and digitos[4] in "6789":
        return f"+{digitos[:4]}9{digitos[4:]}"
    return numero


def numero_recebido_e164(numero: str) -> str:
    digitos = re.sub(r"\D", "", numero or "")
    return f"+{digitos}" if digitos else ""


# Celular brasileiro pode chegar da Meta sem o nono dígito (cadastro antigo no WhatsApp).
def variantes_numero(numero: str) -> list[str]:
    digitos = re.sub(r"\D", "", numero or "")
    if not digitos:
        return []
    formas = [digitos]
    if digitos.startswith("55") and len(digitos) == 12 and digitos[4] in "6789":
        formas.append(f"{digitos[:4]}9{digitos[4:]}")
    elif digitos.startswith("55") and len(digitos) == 13 and digitos[4] == "9":
        formas.append(f"{digitos[:4]}{digitos[5:]}")
    return [variante for forma in formas for variante in (f"+{forma}", forma)]
