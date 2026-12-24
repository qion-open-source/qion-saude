#!/usr/bin/env python3
"""Gera um pacote de dados fictícios (Faker, locale pt_BR) no layout do Fluxo 2 de
Migração Técnica (`app/services/implantacao/`), para semear ambientes de teste do
QiON (ex.: app.qion.site) com volume realista de paginação/busca/performance.

Não acessa banco nem depende de app.main — só escreve CSVs + anexos em --saida.
A validação/carga real fica a cargo de scripts/implantacao.py (--dry-run/--executar).

Uso:
  python scripts/gerar_pacote_seed_faker.py --saida <dir> --usuario-id-qion 1
"""

import argparse
import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

import phonenumbers
from faker import Faker
from phonenumbers import PhoneNumberFormat

_CABECALHOS: dict[str, list[str]] = {
    "00_profissionais.csv": ["usuario_id_legado", "usuario_id_qion"],
    "01_pessoas.csv": [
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
    ],
    "02_pacientes.csv": ["id_legado", "pessoa_id_legado", "codigo_legado", "observacoes"],
    "03_servicos.csv": ["codigo", "descricao"],
    "04_agendamentos.csv": [
        "id_legado",
        "usuario_id_legado",
        "paciente_id_legado",
        "data_hora_inicio",
        "data_hora_fim",
        "observacoes",
        "status",
        "operadora_id_legado",
    ],
    "05_agendamento_servicos.csv": ["agendamento_id_legado", "servico_codigo", "quantidade", "valor_unitario"],
    "06_agendamento_anexos.csv": ["agendamento_id_legado", "arquivo_origem", "nome_original"],
    "07_prontuarios.csv": [
        "id_legado",
        "agendamento_id_legado",
        "paciente_id_legado",
        "conteudo",
        "data_atendimento",
        "hora_inicio",
        "hora_fim",
    ],
    "08_documentos.csv": [
        "id_legado",
        "usuario_id_legado",
        "pessoa_id_legado",
        "titulo",
        "tipos_compativeis",
        "conteudo",
        "data_hora_emissao",
    ],
    "09_operadoras.csv": ["id_legado", "nome"],
    "10_paciente_anexos.csv": [
        "paciente_id_legado",
        "usuario_id_legado",
        "data_aquisicao",
        "arquivo_origem",
        "nome_original",
    ],
}

# CHECK de app/migrations/016_agendamentos_tipo.sql:15-19 (ver loader_agendamentos.py).
_STATUS_VALIDOS = [
    "agendado",
    "confirmado",
    "em_espera",
    "em_atendimento",
    "concluido",
    "faltou",
    "remarcado",
    "desmarcado",
    "cancelado",
]
# Distribuição aproximada da agenda histórica real (docs/relatorio_validacao_implantacao.md
# §6.2) — usada só para o subconjunto histórico; o subconjunto futuro (D3) é uniforme
# entre os 9 status para cobrir a UI de pendências, não só 'agendado'.
_PESOS_STATUS_HISTORICO = {
    "concluido": 55,
    "remarcado": 12,
    "faltou": 10,
    "desmarcado": 8,
    "cancelado": 8,
    "confirmado": 3,
    "em_espera": 2,
    "em_atendimento": 1,
    "agendado": 1,
}

_DDDS_VALIDOS = [
    11,
    12,
    13,
    14,
    15,
    16,
    17,
    18,
    19,
    21,
    22,
    24,
    27,
    28,
    31,
    32,
    33,
    34,
    35,
    37,
    38,
    41,
    42,
    43,
    44,
    45,
    46,
    47,
    48,
    49,
    51,
    53,
    54,
    55,
    61,
    62,
    63,
    64,
    65,
    66,
    67,
    68,
    69,
    71,
    73,
    74,
    75,
    77,
    79,
    81,
    82,
    83,
    84,
    85,
    86,
    87,
    88,
    89,
    91,
    92,
    93,
    94,
    95,
    96,
    97,
    98,
    99,
]

_TIPOS_DOCUMENTO = ["atestado", "declaracao", "laudo", "receita", "relatorio", "contrato", "outro"]

# .txt -> text/plain: presente em app/services/arquivos_util.EXTENSAO_PARA_MIME e sem
# checagem de assinatura de bytes (_ASSINATURAS_BYTES) — anexo fictício mínimo válido
# sem depender de Pillow/pillow-heif para forjar uma imagem real.
_EXT_ANEXO = ".txt"

_ESCALA_REAL_POR_PESSOA = {
    # Razões observadas no pacote real validado (~917 pessoas —
    # docs/relatorio_validacao_implantacao.md §2/§6.1), usadas para escalar o volume
    # a partir de --pessoas (decisão D2).
    "servicos": 365 / 917,
    "operadoras": 8 / 917,
    "agendamentos": 9650 / 917,
    "agendamento_servicos": 9387 / 917,
    "agendamento_anexos": 611 / 917,
    "prontuarios": 6908 / 917,
    "documentos": 1255 / 917,
    "paciente_anexos": 611 / 917,  # proxy de agendamento_anexos — sem pacote real com anexos diretos
    # de paciente ainda (feature de 2026-08-18, posterior ao pacote de validação); estimativa, não medição.
}


def agora_referencia() -> datetime:
    return datetime.now()


def parse_data_hora(valor: str) -> datetime:
    return datetime.strptime(valor, "%Y-%m-%d %H:%M:%S")


def _fmt_dt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _fmt_data(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d")


def _gerar_telefone_e164(rng: random.Random) -> str:
    for _ in range(50):
        ddd = rng.choice(_DDDS_VALIDOS)
        local = "9" + rng.choice("6789") + "".join(rng.choice("0123456789") for _ in range(7))
        candidato = f"+55{ddd}{local}"
        try:
            numero = phonenumbers.parse(candidato, None)
        except phonenumbers.NumberParseException:
            continue
        if phonenumbers.is_valid_number(numero):
            return phonenumbers.format_number(numero, PhoneNumberFormat.E164)
    raise RuntimeError("não foi possível gerar um telefone E.164 válido após 50 tentativas")


def _gerar_cpf_unico(fake: Faker, usados: set[str]) -> str:
    for _ in range(20):
        cpf = "".join(c for c in fake.cpf() if c.isdigit())
        if cpf not in usados:
            usados.add(cpf)
            return cpf
    return ""


def gerar_profissionais(usuario_ids_qion: list[int]) -> list[dict]:
    return [
        {"usuario_id_legado": str(i), "usuario_id_qion": str(uid)} for i, uid in enumerate(usuario_ids_qion, start=1)
    ]


def gerar_pessoas(fake: Faker, rng: random.Random, n: int) -> list[dict]:
    cpfs_usados: set[str] = set()
    linhas = []
    for i in range(1, n + 1):
        tem_cpf = rng.random() < 0.7
        linhas.append(
            {
                "id_legado": str(i),
                "cpf": _gerar_cpf_unico(fake, cpfs_usados) if tem_cpf else "",
                "nome_completo": fake.name(),
                "data_nascimento": fake.date_of_birth(minimum_age=1, maximum_age=95).isoformat(),
                "sexo": rng.choice(["M", "F", "F", "M", "X"]),
                "email": fake.email(),
                "telefone": _gerar_telefone_e164(rng),
                "cep": fake.postcode(),
                "logradouro": fake.street_name(),
                "numero": str(fake.building_number()),
                "complemento": "" if rng.random() < 0.6 else f"Apto {rng.randint(1, 300)}",
                "bairro": fake.bairro(),
                "cidade": fake.city(),
                "estado": fake.estado_sigla(),
            }
        )
    return linhas


def gerar_pacientes(pessoas_linhas: list[dict]) -> list[dict]:
    return [
        {
            "id_legado": str(i),
            "pessoa_id_legado": pessoa["id_legado"],
            "codigo_legado": "",
            "observacoes": "",
        }
        for i, pessoa in enumerate(pessoas_linhas, start=1)
    ]


def gerar_servicos(fake: Faker, n: int) -> list[dict]:
    return [{"codigo": f"SRV{i:04d}", "descricao": fake.sentence(nb_words=4).rstrip(".")} for i in range(1, n + 1)]


def gerar_operadoras(fake: Faker, n: int) -> list[dict]:
    return [{"id_legado": str(i), "nome": fake.company()} for i in range(1, n + 1)]


def gerar_agendamentos(
    rng: random.Random,
    n_total: int,
    pacientes_ids: list[str],
    profissionais_ids: list[str],
    operadoras_ids: list[str],
    pct_agendamentos_futuros: float,
    teto_agendamentos_futuros: int,
    agora: datetime,
) -> list[dict]:
    n_futuro = min(round(n_total * pct_agendamentos_futuros / 100), teto_agendamentos_futuros, n_total)
    indices_futuro = set(rng.sample(range(1, n_total + 1), n_futuro)) if n_futuro else set()

    linhas = []
    for i in range(1, n_total + 1):
        if i in indices_futuro:
            inicio = agora + timedelta(
                days=rng.randint(1, 60), hours=rng.randint(7, 18), minutes=rng.choice([0, 15, 30, 45])
            )
            status = rng.choice(_STATUS_VALIDOS)
        else:
            inicio = agora - timedelta(
                days=rng.randint(1, 730), hours=rng.randint(0, 23), minutes=rng.choice([0, 15, 30, 45])
            )
            status = rng.choices(list(_PESOS_STATUS_HISTORICO), weights=list(_PESOS_STATUS_HISTORICO.values()))[0]
        fim = inicio + timedelta(minutes=rng.choice([20, 30, 45, 60, 90]))
        operadora_id_legado = rng.choice(operadoras_ids) if operadoras_ids and rng.random() < 0.5 else ""

        linhas.append(
            {
                "id_legado": str(i),
                "usuario_id_legado": rng.choice(profissionais_ids),
                "paciente_id_legado": rng.choice(pacientes_ids),
                "data_hora_inicio": _fmt_dt(inicio),
                "data_hora_fim": _fmt_dt(fim),
                "observacoes": "",
                "status": status,
                "operadora_id_legado": operadora_id_legado,
            }
        )
    return linhas


def gerar_agendamento_servicos(
    rng: random.Random, agendamentos_ids: list[str], servicos_codigos: list[str], n: int
) -> list[dict]:
    if not agendamentos_ids or not servicos_codigos:
        return []
    return [
        {
            "agendamento_id_legado": agid,
            "servico_codigo": rng.choice(servicos_codigos),
            "quantidade": str(rng.choice([1, 1, 1, 2])),
            "valor_unitario": f"{rng.uniform(50, 400):.2f}",
        }
        for agid in rng.choices(agendamentos_ids, k=n)
    ]


def gerar_agendamento_anexos(rng: random.Random, agendamentos_ids: list[str], n: int, pasta_anexos: Path) -> list[dict]:
    if not agendamentos_ids:
        return []
    pasta_anexos.mkdir(parents=True, exist_ok=True)
    linhas = []
    for i, agid in enumerate(rng.choices(agendamentos_ids, k=n), start=1):
        nome_arquivo = f"anexo_{i:05d}{_EXT_ANEXO}"
        (pasta_anexos / nome_arquivo).write_text(
            f"Anexo fictício de teste #{i} — agendamento legado {agid}.\n", encoding="utf-8"
        )
        linhas.append({"agendamento_id_legado": agid, "arquivo_origem": nome_arquivo, "nome_original": nome_arquivo})
    return linhas


def gerar_paciente_anexos(
    rng: random.Random,
    pacientes_ids: list[str],
    profissionais_ids: list[str],
    n: int,
    pasta_anexos: Path,
    agora: datetime,
) -> list[dict]:
    if not pacientes_ids:
        return []
    pasta_anexos.mkdir(parents=True, exist_ok=True)
    linhas = []
    for i, pid in enumerate(rng.choices(pacientes_ids, k=n), start=1):
        nome_arquivo = f"anexo_direto_{i:05d}{_EXT_ANEXO}"
        (pasta_anexos / nome_arquivo).write_text(
            f"Anexo fictício de teste #{i} — paciente legado {pid}.\n", encoding="utf-8"
        )
        data_aquisicao = agora - timedelta(days=rng.randint(0, 730))
        linhas.append(
            {
                "paciente_id_legado": pid,
                "usuario_id_legado": rng.choice(profissionais_ids),
                "data_aquisicao": _fmt_data(data_aquisicao),
                "arquivo_origem": nome_arquivo,
                "nome_original": nome_arquivo,
            }
        )
    return linhas


def gerar_prontuarios(
    fake: Faker, rng: random.Random, n: int, agendamentos_por_id: dict[str, dict], agendamentos_ids: list[str]
) -> list[dict]:
    if not agendamentos_ids:
        return []
    linhas = []
    for i, agid in enumerate(rng.choices(agendamentos_ids, k=n), start=1):
        ag = agendamentos_por_id[agid]
        inicio = parse_data_hora(ag["data_hora_inicio"])
        fim = parse_data_hora(ag["data_hora_fim"])
        linhas.append(
            {
                "id_legado": str(i),
                "agendamento_id_legado": agid,
                "paciente_id_legado": ag["paciente_id_legado"],
                "conteudo": fake.paragraph(nb_sentences=5),
                "data_atendimento": _fmt_data(inicio),
                "hora_inicio": inicio.strftime("%H:%M"),
                "hora_fim": fim.strftime("%H:%M"),
            }
        )
    return linhas


def gerar_documentos(
    fake: Faker, rng: random.Random, n: int, pessoas_ids: list[str], profissionais_ids: list[str], agora: datetime
) -> list[dict]:
    linhas = []
    for i in range(1, n + 1):
        emissao = agora - timedelta(days=rng.randint(0, 730), hours=rng.randint(0, 23))
        tipos = ",".join(rng.sample(_TIPOS_DOCUMENTO, k=rng.choice([1, 1, 2])))
        linhas.append(
            {
                "id_legado": str(i),
                "usuario_id_legado": rng.choice(profissionais_ids),
                "pessoa_id_legado": rng.choice(pessoas_ids),
                "titulo": fake.sentence(nb_words=4).rstrip("."),
                "tipos_compativeis": tipos,
                "conteudo": f"<p>{fake.paragraph(nb_sentences=6)}</p>",
                "data_hora_emissao": _fmt_dt(emissao),
            }
        )
    return linhas


def _escrever_csv(caminho: Path, cabecalho: list[str], linhas: list[dict]) -> None:
    with caminho.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=cabecalho, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(linhas)


def gerar_pacote(
    saida: Path,
    usuario_ids_qion: list[int],
    pessoas: int,
    pct_agendamentos_futuros: float,
    teto_agendamentos_futuros: int,
    seed: int,
) -> dict[str, int]:
    if not usuario_ids_qion:
        raise ValueError(
            "usuario_ids_qion não pode ser vazio — informe ao menos um usuário QiON ativo (--usuario-id-qion)"
        )
    if pessoas < 1:
        raise ValueError("pessoas deve ser >= 1")

    rng = random.Random(seed)
    fake = Faker("pt_BR")
    fake.seed_instance(seed)
    agora = agora_referencia()

    saida.mkdir(parents=True, exist_ok=True)
    pasta_anexos = saida / "anexos"

    escala = lambda chave: max(1, round(pessoas * _ESCALA_REAL_POR_PESSOA[chave]))  # noqa: E731

    profissionais = gerar_profissionais(usuario_ids_qion)
    profissionais_ids = [p["usuario_id_legado"] for p in profissionais]

    pessoas_linhas = gerar_pessoas(fake, rng, pessoas)
    pessoas_ids = [p["id_legado"] for p in pessoas_linhas]

    pacientes_linhas = gerar_pacientes(pessoas_linhas)
    pacientes_ids = [p["id_legado"] for p in pacientes_linhas]

    servicos_linhas = gerar_servicos(fake, escala("servicos"))
    servicos_codigos = [s["codigo"] for s in servicos_linhas]

    operadoras_linhas = gerar_operadoras(fake, escala("operadoras"))
    operadoras_ids = [o["id_legado"] for o in operadoras_linhas]

    agendamentos_linhas = gerar_agendamentos(
        rng,
        escala("agendamentos"),
        pacientes_ids,
        profissionais_ids,
        operadoras_ids,
        pct_agendamentos_futuros,
        teto_agendamentos_futuros,
        agora,
    )
    agendamentos_ids = [a["id_legado"] for a in agendamentos_linhas]
    agendamentos_por_id = {a["id_legado"]: a for a in agendamentos_linhas}

    agendamento_servicos_linhas = gerar_agendamento_servicos(
        rng, agendamentos_ids, servicos_codigos, escala("agendamento_servicos")
    )
    agendamento_anexos_linhas = gerar_agendamento_anexos(
        rng, agendamentos_ids, escala("agendamento_anexos"), pasta_anexos
    )
    prontuarios_linhas = gerar_prontuarios(fake, rng, escala("prontuarios"), agendamentos_por_id, agendamentos_ids)
    documentos_linhas = gerar_documentos(fake, rng, escala("documentos"), pessoas_ids, profissionais_ids, agora)
    paciente_anexos_linhas = gerar_paciente_anexos(
        rng, pacientes_ids, profissionais_ids, escala("paciente_anexos"), pasta_anexos, agora
    )

    _escrever_csv(saida / "00_profissionais.csv", _CABECALHOS["00_profissionais.csv"], profissionais)
    _escrever_csv(saida / "01_pessoas.csv", _CABECALHOS["01_pessoas.csv"], pessoas_linhas)
    _escrever_csv(saida / "02_pacientes.csv", _CABECALHOS["02_pacientes.csv"], pacientes_linhas)
    _escrever_csv(saida / "03_servicos.csv", _CABECALHOS["03_servicos.csv"], servicos_linhas)
    _escrever_csv(saida / "04_agendamentos.csv", _CABECALHOS["04_agendamentos.csv"], agendamentos_linhas)
    _escrever_csv(
        saida / "05_agendamento_servicos.csv", _CABECALHOS["05_agendamento_servicos.csv"], agendamento_servicos_linhas
    )
    _escrever_csv(
        saida / "06_agendamento_anexos.csv", _CABECALHOS["06_agendamento_anexos.csv"], agendamento_anexos_linhas
    )
    _escrever_csv(saida / "07_prontuarios.csv", _CABECALHOS["07_prontuarios.csv"], prontuarios_linhas)
    _escrever_csv(saida / "08_documentos.csv", _CABECALHOS["08_documentos.csv"], documentos_linhas)
    _escrever_csv(saida / "09_operadoras.csv", _CABECALHOS["09_operadoras.csv"], operadoras_linhas)
    _escrever_csv(saida / "10_paciente_anexos.csv", _CABECALHOS["10_paciente_anexos.csv"], paciente_anexos_linhas)

    return {
        "pessoas": len(pessoas_linhas),
        "pacientes": len(pacientes_linhas),
        "servicos": len(servicos_linhas),
        "operadoras": len(operadoras_linhas),
        "profissionais": len(profissionais),
        "agendamentos": len(agendamentos_linhas),
        "agendamento_servicos": len(agendamento_servicos_linhas),
        "agendamento_anexos": len(agendamento_anexos_linhas),
        "prontuarios": len(prontuarios_linhas),
        "documentos": len(documentos_linhas),
        "paciente_anexos": len(paciente_anexos_linhas),
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Gera pacote de dados fictícios (Faker pt_BR) no layout do Fluxo 2 de implantação do QiON"
    )
    parser.add_argument("--saida", required=True, type=Path, help="Diretório de saída do pacote gerado")
    parser.add_argument(
        "--usuario-id-qion",
        dest="usuario_ids_qion",
        required=True,
        type=int,
        action="append",
        help="ID de usuário QiON ativo para mapear em 00_profissionais.csv (repetível)",
    )
    parser.add_argument(
        "--pessoas",
        type=int,
        default=900,
        help="Volume-base de pessoas/pacientes — demais entidades escalam proporcionalmente (default: 900)",
    )
    parser.add_argument(
        "--pct-agendamentos-futuros",
        type=float,
        default=5.0,
        help="Percentual-alvo de agendamentos com data futura (decisão D3, default: 5.0)",
    )
    parser.add_argument(
        "--teto-agendamentos-futuros",
        type=int,
        default=20,
        help="Teto absoluto de agendamentos futuros, independente do percentual (decisão D3, default: 20)",
    )
    parser.add_argument("--seed", type=int, default=42, help="Semente do gerador aleatório, para reprodutibilidade")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    contagens = gerar_pacote(
        saida=args.saida,
        usuario_ids_qion=args.usuario_ids_qion,
        pessoas=args.pessoas,
        pct_agendamentos_futuros=args.pct_agendamentos_futuros,
        teto_agendamentos_futuros=args.teto_agendamentos_futuros,
        seed=args.seed,
    )
    print(f"Pacote gerado em: {args.saida}")
    for entidade, total in contagens.items():
        print(f"  {entidade}: {total}")


if __name__ == "__main__":
    main()
