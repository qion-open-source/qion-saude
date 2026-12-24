import re
import sqlite3
from collections import Counter
from pathlib import Path

from app.repositories import implantacao as repo_impl
from app.repositories import mensageria as repo_msg
from app.schemas.pessoas import validar_cpf
from app.services.implantacao import common, optin_importacao, parser
from app.services.pessoas import normalizar_endereco, normalizar_nome
from app.whatsapp.phone_validator import normalizar_e164_cadastro

_CABECALHO = [
    "id_legado",
    "cpf",
    "nome_completo",
    "data_nascimento",
    "sexo",
    "email",
    "telefone",
    "cep",
    "logradouro",
    "numero",
    "complemento",
    "bairro",
    "cidade",
    "estado",
]
_SEXOS_VALIDOS = {"M", "F", "X"}
_UFS_VALIDAS = {
    "AC",
    "AL",
    "AP",
    "AM",
    "BA",
    "CE",
    "DF",
    "ES",
    "GO",
    "MA",
    "MT",
    "MS",
    "MG",
    "PA",
    "PB",
    "PR",
    "PE",
    "PI",
    "RJ",
    "RN",
    "RS",
    "RO",
    "RR",
    "SC",
    "SP",
    "SE",
    "TO",
}
_ENTIDADE = "pessoas"
_CAMPOS_ENDERECO = ("cep", "logradouro", "numero", "complemento", "bairro", "cidade", "estado")
_TIPO_CPF_SEM_DIGITOS = "CPF sem dígitos — importado sem CPF"
_TIPO_CPF_INVALIDO = "CPF não passou na validação — importado assim mesmo; corrija no cadastro"
# Telefone em muitos cadastros é da clínica ou inválido: com ele, mensagens de vários pacientes iriam a um número.
LIMITE_PESSOAS_POR_TELEFONE = 5
_TIPO_TELEFONE_REPETIDO = (
    f"Telefone em mais de {LIMITE_PESSOAS_POR_TELEFONE} cadastros do pacote — importado sem telefone"
)


# Telefone válido entra em E.164 (+55...), como no cadastro pela tela (celular sem o 9 ganha o 9); o inválido como veio.
def _telefone_importado(valor: str) -> str | None:
    telefone = valor.strip()
    if not telefone:
        return None
    try:
        return normalizar_e164_cadastro(telefone)
    except ValueError:
        return telefone


def _telefones_repetidos(caminho_csv: Path) -> set[str]:
    contagem: Counter[str] = Counter()
    for _numero, linha in parser.ler_csv(caminho_csv, _CABECALHO):
        telefone = _telefone_importado(linha["telefone"])
        if telefone:
            contagem[telefone] += 1
    return {telefone for telefone, total in contagem.items() if total > LIMITE_PESSOAS_POR_TELEFONE}


# CPF com dígito inválido entra só com os dígitos e gera aviso (decisão de 02/11/2026).
def _cpf_importado(valor: str) -> tuple[str | None, str | None, str | None]:
    bruto = valor.strip()
    if not bruto:
        return None, None, None
    digitos = re.sub(r"\D", "", bruto)
    if not digitos:
        return None, _TIPO_CPF_SEM_DIGITOS, _TIPO_CPF_SEM_DIGITOS
    try:
        return validar_cpf(digitos), None, None
    except ValueError as exc:
        mensagem = f"CPF não passou na validação ({exc}) — importado assim mesmo; corrija no cadastro"
        return digitos, mensagem, _TIPO_CPF_INVALIDO


def carregar(caminho_csv: Path, lote_id: int, conn: sqlite3.Connection) -> tuple[dict, list[common.Ocorrencia]]:
    inseridos = 0
    mesclados = 0
    ignorados = 0
    ja_importados = 0
    optins_registrados = 0
    ocorrencias: list[common.Ocorrencia] = []
    ids_legados_vistos: set[str] = set()
    cpfs_vistos: dict[str, int] = {}
    telefones_repetidos = _telefones_repetidos(caminho_csv)

    for numero, linha in parser.ler_csv(caminho_csv, _CABECALHO):
        id_legado = linha["id_legado"].strip()
        nome_completo = normalizar_nome(linha["nome_completo"])
        cpf, aviso_cpf, tipo_cpf = _cpf_importado(linha["cpf"])
        sexo = linha["sexo"].strip().upper() or None
        estado = linha["estado"].strip().upper() or None
        data_nascimento = linha["data_nascimento"].strip() or None

        if not id_legado:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "id_legado", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if id_legado in ids_legados_vistos:
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "id_legado",
                    f"id_legado '{id_legado}' duplicado no arquivo",
                    tipo="id_legado duplicado no arquivo",
                )
            )
            ignorados += 1
            continue
        if common.pular_se_ja_importado(_ENTIDADE, numero, id_legado, lote_id, conn, ocorrencias):
            ids_legados_vistos.add(id_legado)
            ja_importados += 1
            continue
        if not nome_completo:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "nome_completo", "Campo obrigatório ausente"))
            ignorados += 1
            continue
        if sexo and sexo not in _SEXOS_VALIDOS:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "sexo", "Valor inválido — use M, F ou X"))
            ignorados += 1
            continue
        if estado and estado not in _UFS_VALIDAS:
            ocorrencias.append(common.erro(_ENTIDADE, numero, "estado", f"UF inválida: '{estado}'", tipo="UF inválida"))
            ignorados += 1
            continue
        if data_nascimento and not common.data_valida(data_nascimento):
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "data_nascimento",
                    "Data inválida — use AAAA-MM-DD",
                    tipo="Data inválida — use AAAA-MM-DD",
                )
            )
            ignorados += 1
            continue
        if cpf and cpf in cpfs_vistos:
            ocorrencias.append(
                common.erro(
                    _ENTIDADE,
                    numero,
                    "cpf",
                    f"CPF duplicado dentro do pacote (já usado na linha {cpfs_vistos[cpf]})",
                    tipo="CPF duplicado dentro do pacote",
                )
            )
            ignorados += 1
            continue
        if aviso_cpf:
            ocorrencias.append(common.aviso(_ENTIDADE, numero, aviso_cpf, campo="cpf", tipo=tipo_cpf))

        ids_legados_vistos.add(id_legado)
        if cpf:
            cpfs_vistos[cpf] = numero

        pessoa_existente = None
        if cpf:
            pessoa_existente = conn.execute("SELECT id FROM pessoas WHERE cpf = ?", (cpf,)).fetchone()

        if pessoa_existente:
            pessoa_id = pessoa_existente["id"]
            mesclados += 1
            ocorrencias.append(
                common.info(
                    _ENTIDADE,
                    numero,
                    f"CPF já cadastrado — vinculado à pessoa existente (id {pessoa_id}), dados não sobrescritos",
                    tipo="CPF já cadastrado — vinculado à pessoa existente, dados não sobrescritos",
                )
            )
        else:
            telefone = _telefone_importado(linha["telefone"])
            if telefone in telefones_repetidos:
                ocorrencias.append(
                    common.aviso(
                        _ENTIDADE, numero, _TIPO_TELEFONE_REPETIDO, campo="telefone", tipo=_TIPO_TELEFONE_REPETIDO
                    )
                )
                telefone = None
            endereco = normalizar_endereco({**{campo: linha[campo] for campo in _CAMPOS_ENDERECO}, "estado": estado})
            cur = conn.execute(
                """INSERT INTO pessoas
                    (cpf, nome_completo, data_nascimento, sexo, email, telefone,
                     cep, logradouro, numero, complemento, bairro, cidade, estado)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    cpf,
                    nome_completo,
                    data_nascimento,
                    sexo,
                    linha["email"].strip() or None,
                    telefone,
                    endereco["cep"],
                    endereco["logradouro"],
                    endereco["numero"],
                    endereco["complemento"],
                    endereco["bairro"],
                    endereco["cidade"],
                    endereco["estado"],
                ),
            )
            pessoa_id = cur.lastrowid
            if telefone:
                if optin_importacao.registrar(_ENTIDADE, pessoa_id, telefone, numero, conn, ocorrencias):
                    optins_registrados += 1
                repo_msg.vincular_conversa_sem_pessoa(pessoa_id, telefone, conn)
            inseridos += 1

        repo_impl.registrar_mapa(lote_id, _ENTIDADE, id_legado, pessoa_id, conn)

    contagens = {
        "inseridos": inseridos,
        "mesclados": mesclados,
        "ignorados": ignorados,
        "optins_registrados": optins_registrados,
    }
    if ja_importados:
        contagens["ja_importados"] = ja_importados
    return contagens, ocorrencias
