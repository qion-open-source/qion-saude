from pathlib import Path

from app.services.implantacao import parser

_ARQUIVOS_COM_USUARIO_LEGADO = {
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
    "08_documentos.csv": [
        "id_legado",
        "usuario_id_legado",
        "pessoa_id_legado",
        "titulo",
        "tipos_compativeis",
        "conteudo",
        "data_hora_emissao",
    ],
    "10_paciente_anexos.csv": [
        "paciente_id_legado",
        "usuario_id_legado",
        "data_aquisicao",
        "arquivo_origem",
        "nome_original",
    ],
}


def resumir_usuarios_legados(pasta_pacote: Path) -> list[dict]:
    resumo: dict[str, dict] = {}
    for nome_arquivo, cabecalho in _ARQUIVOS_COM_USUARIO_LEGADO.items():
        for _numero, linha in parser.ler_csv(pasta_pacote / nome_arquivo, cabecalho):
            valor = linha["usuario_id_legado"].strip()
            if not valor:
                continue
            item = resumo.setdefault(valor, {"chave": valor, "total": 0, "arquivos": {}})
            item["total"] += 1
            item["arquivos"][nome_arquivo] = item["arquivos"].get(nome_arquivo, 0) + 1
    return [resumo[chave] for chave in sorted(resumo)]


def gerar_csv_profissionais(pasta_pacote: Path, pares: list[tuple[str, str]]) -> None:
    linhas = ["usuario_id_legado;usuario_id_qion"]
    linhas.extend(f"{legado};{usuario_id_qion}" for legado, usuario_id_qion in pares)
    (pasta_pacote / "00_profissionais.csv").write_text("\n".join(linhas) + "\n", encoding="utf-8")
