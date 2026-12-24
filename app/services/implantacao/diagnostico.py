import csv
import io

ORDEM_ENTIDADES = (
    "pipeline",
    "profissionais",
    "pessoas",
    "pacientes",
    "servicos",
    "operadoras",
    "agendamentos",
    "agendamento_servicos",
    "agendamento_anexos",
    "prontuarios",
    "documentos",
    "paciente_anexos",
)
ROTULOS_ENTIDADE = {
    "pipeline": "Pacote",
    "profissionais": "Profissionais (00)",
    "pessoas": "Pessoas (01)",
    "pacientes": "Pacientes (02)",
    "servicos": "Serviços (03)",
    "operadoras": "Operadoras (09)",
    "agendamentos": "Agendamentos (04)",
    "agendamento_servicos": "Serviços dos agendamentos (05)",
    "agendamento_anexos": "Anexos dos agendamentos (06)",
    "prontuarios": "Prontuários (07)",
    "documentos": "Documentos (08)",
    "paciente_anexos": "Anexos dos pacientes (10)",
}
ROTULOS_CONTAGEM = {
    "inseridos": "Novos",
    "mesclados": "Vinculados a cadastro existente",
    "atualizados": "Atualizados",
    "reaproveitados": "Reaproveitados",
    "ja_importados": "Já importados antes (pulados)",
    "mapeados": "Mapeados",
    "ignorados": "Ignorados",
    "optins_registrados": "Opt-ins de WhatsApp",
    "mensagens_enfileiradas": "Mensagens de WhatsApp",
}
_ORDEM_SEVERIDADE = ("erro", "aviso", "info")
_MAX_LINHAS_POR_GRUPO = 10
_COLUNAS_CSV = ("entidade", "linha", "severidade", "campo", "tipo")
_TIPO_NAO_REGISTRADO = "Tipo não registrado (validação anterior a esta versão; valide o pacote de novo)"
# Planilha executa célula que começa por estes caracteres como fórmula.
_PREFIXOS_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def _posicao(valor: str, ordem: tuple[str, ...]) -> int:
    return ordem.index(valor) if valor in ordem else len(ordem)


def linhas_contagens(contagens: dict) -> list[dict]:
    linhas = []
    for entidade in sorted(contagens, key=lambda nome: _posicao(nome, ORDEM_ENTIDADES)):
        itens = [
            {"rotulo": ROTULOS_CONTAGEM.get(chave, chave), "valor": valor}
            for chave, valor in contagens[entidade].items()
        ]
        linhas.append({"entidade": ROTULOS_ENTIDADE.get(entidade, entidade), "itens": itens})
    return linhas


def totais_comunicacao(contagens: dict) -> dict:
    return {
        "mensagens": sum(dados.get("mensagens_enfileiradas", 0) for dados in contagens.values()),
        "optins": sum(dados.get("optins_registrados", 0) for dados in contagens.values()),
    }


def _tipo(oc: dict) -> str:
    return oc.get("tipo") or _TIPO_NAO_REGISTRADO


def _ordem_grupo(chave: tuple[str, str, str, str]) -> tuple[int, int, str, str]:
    entidade, severidade, campo, tipo = chave
    return _posicao(entidade, ORDEM_ENTIDADES), _posicao(severidade, _ORDEM_SEVERIDADE), campo, tipo


def agrupar_ocorrencias(ocorrencias: list[dict]) -> list[dict]:
    grupos: dict[tuple[str, str, str, str], dict] = {}
    for oc in ocorrencias:
        chave = (oc["entidade"], oc["severidade"], oc["campo"] or "", _tipo(oc))
        if chave not in grupos:
            grupos[chave] = {
                "entidade": ROTULOS_ENTIDADE.get(oc["entidade"], oc["entidade"]),
                "severidade": oc["severidade"],
                "campo": oc["campo"] or "",
                "tipo": _tipo(oc),
                "total": 0,
                "linhas": [],
                "linhas_restantes": 0,
            }
        grupo = grupos[chave]
        grupo["total"] += 1
        if oc["linha"]:
            if len(grupo["linhas"]) < _MAX_LINHAS_POR_GRUPO:
                grupo["linhas"].append(oc["linha"])
            else:
                grupo["linhas_restantes"] += 1
    return [grupos[chave] for chave in sorted(grupos, key=_ordem_grupo)]


def _celula(valor) -> str:
    texto = "" if valor is None else str(valor)
    return "'" + texto if texto.startswith(_PREFIXOS_FORMULA) else texto


def ocorrencias_csv(ocorrencias: list[dict]) -> str:
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    escritor.writerow(_COLUNAS_CSV)
    for oc in ocorrencias:
        linha = {**oc, "tipo": _tipo(oc)}
        escritor.writerow([_celula(linha[coluna]) for coluna in _COLUNAS_CSV])
    return "\ufeff" + saida.getvalue()
