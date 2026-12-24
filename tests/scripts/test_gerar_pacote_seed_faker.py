import csv
from datetime import datetime

import phonenumbers
import pytest

from scripts import gerar_pacote_seed_faker as gerador

_CABECALHOS_ESPERADOS = {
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

_STATUS_VALIDOS = frozenset(
    {
        "agendado",
        "confirmado",
        "em_espera",
        "em_atendimento",
        "concluido",
        "faltou",
        "remarcado",
        "desmarcado",
        "cancelado",
    }
)


def _ler_csv(caminho):
    texto = caminho.read_bytes().decode("utf-8-sig")
    linhas = list(csv.reader(texto.splitlines(), delimiter=";"))
    cabecalho, *dados = linhas
    return cabecalho, [dict(zip(cabecalho, linha, strict=True)) for linha in dados]


def _gerar(tmp_path, **kwargs):
    saida = tmp_path / "pacote"
    parametros = {
        "saida": saida,
        "usuario_ids_qion": [1],
        "pessoas": 30,
        "pct_agendamentos_futuros": 5.0,
        "teto_agendamentos_futuros": 5,
        "seed": 42,
    }
    parametros.update(kwargs)
    contagens = gerador.gerar_pacote(**parametros)
    return saida, contagens


def test_cabecalhos_batem_com_especificacao(tmp_path):
    saida, _ = _gerar(tmp_path)
    for nome_arquivo, cabecalho_esperado in _CABECALHOS_ESPERADOS.items():
        cabecalho, _ = _ler_csv(saida / nome_arquivo)
        assert cabecalho == cabecalho_esperado, f"{nome_arquivo}: cabeçalho divergente da especificação"


def test_volume_gerado_bate_com_parametro_pedido(tmp_path):
    saida, contagens = _gerar(tmp_path, pessoas=50)

    _, pessoas = _ler_csv(saida / "01_pessoas.csv")
    assert len(pessoas) == 50
    assert contagens["pessoas"] == 50

    _, pacientes = _ler_csv(saida / "02_pacientes.csv")
    assert len(pacientes) == contagens["pacientes"]
    assert contagens["pacientes"] > 0

    _, agendamentos = _ler_csv(saida / "04_agendamentos.csv")
    assert len(agendamentos) == contagens["agendamentos"]
    assert contagens["agendamentos"] > len(pessoas)


def test_proporcao_futuro_historico_respeita_d3(tmp_path):
    saida, contagens = _gerar(tmp_path, pessoas=200, pct_agendamentos_futuros=5.0, teto_agendamentos_futuros=8)
    _, agendamentos = _ler_csv(saida / "04_agendamentos.csv")

    agora = gerador.agora_referencia()
    futuros = [a for a in agendamentos if gerador.parse_data_hora(a["data_hora_inicio"]) > agora]

    assert len(futuros) <= 8
    assert len(futuros) <= round(len(agendamentos) * 0.05) + 1


def test_nenhum_agendamento_futuro_agendado_acima_do_teto(tmp_path):
    teto = 4
    saida, _ = _gerar(tmp_path, pessoas=200, pct_agendamentos_futuros=5.0, teto_agendamentos_futuros=teto)
    _, agendamentos = _ler_csv(saida / "04_agendamentos.csv")

    agora = gerador.agora_referencia()
    futuros_agendado = [
        a for a in agendamentos if a["status"] == "agendado" and gerador.parse_data_hora(a["data_hora_inicio"]) > agora
    ]
    assert len(futuros_agendado) <= teto


def test_status_gerados_sao_todos_do_dominio_valido(tmp_path):
    saida, _ = _gerar(tmp_path, pessoas=100, teto_agendamentos_futuros=15)
    _, agendamentos = _ler_csv(saida / "04_agendamentos.csv")
    for linha in agendamentos:
        assert linha["status"] in _STATUS_VALIDOS


def test_telefones_gerados_sao_e164_validos(tmp_path):
    saida, _ = _gerar(tmp_path, pessoas=80)
    _, pessoas = _ler_csv(saida / "01_pessoas.csv")

    telefones = [p["telefone"] for p in pessoas if p["telefone"]]
    assert telefones, "esperava ao menos um telefone gerado na amostra"
    for telefone in telefones:
        numero = phonenumbers.parse(telefone, None)
        assert phonenumbers.is_valid_number(numero), f"telefone inválido gerado: {telefone}"
        assert telefone.startswith("+55")


def test_datas_hora_no_formato_iso_esperado(tmp_path):
    saida, _ = _gerar(tmp_path, pessoas=20)
    _, agendamentos = _ler_csv(saida / "04_agendamentos.csv")
    for linha in agendamentos:
        gerador.parse_data_hora(linha["data_hora_inicio"])
        gerador.parse_data_hora(linha["data_hora_fim"])
        assert linha["data_hora_inicio"] < linha["data_hora_fim"]


def test_anexos_referenciam_arquivos_existentes_com_extensao_permitida(tmp_path):
    saida, contagens = _gerar(tmp_path, pessoas=60)
    _, anexos = _ler_csv(saida / "06_agendamento_anexos.csv")
    assert len(anexos) == contagens["agendamento_anexos"]
    assert contagens["agendamento_anexos"] > 0

    pasta_anexos = saida / "anexos"
    for linha in anexos:
        caminho_arquivo = pasta_anexos / linha["arquivo_origem"]
        assert caminho_arquivo.is_file(), f"anexo referenciado ausente: {caminho_arquivo}"
        assert caminho_arquivo.suffix.lower() == ".txt"


def test_paciente_anexos_referenciam_arquivos_existentes_sem_colidir_com_agendamento_anexos(tmp_path):
    saida, contagens = _gerar(tmp_path, pessoas=60)
    _, agendamento_anexos = _ler_csv(saida / "06_agendamento_anexos.csv")
    _, paciente_anexos = _ler_csv(saida / "10_paciente_anexos.csv")
    assert len(paciente_anexos) == contagens["paciente_anexos"]
    assert contagens["paciente_anexos"] > 0

    pasta_anexos = saida / "anexos"
    for linha in paciente_anexos:
        caminho_arquivo = pasta_anexos / linha["arquivo_origem"]
        assert caminho_arquivo.is_file(), f"anexo referenciado ausente: {caminho_arquivo}"
        assert caminho_arquivo.suffix.lower() == ".txt"

    nomes_agendamento_anexos = {linha["arquivo_origem"] for linha in agendamento_anexos}
    nomes_paciente_anexos = {linha["arquivo_origem"] for linha in paciente_anexos}
    assert not nomes_agendamento_anexos & nomes_paciente_anexos, (
        "nomes de arquivo de paciente_anexos colidem com agendamento_anexos (decisão D2)"
    )


def test_paciente_anexos_data_aquisicao_e_usuario_id_legado_validos(tmp_path):
    saida, _ = _gerar(tmp_path, pessoas=40)
    _, profissionais = _ler_csv(saida / "00_profissionais.csv")
    ids_profissionais_validos = {p["usuario_id_legado"] for p in profissionais}

    _, paciente_anexos = _ler_csv(saida / "10_paciente_anexos.csv")
    assert paciente_anexos
    for linha in paciente_anexos:
        datetime.strptime(linha["data_aquisicao"], "%Y-%m-%d")
        assert linha["usuario_id_legado"]
        assert linha["usuario_id_legado"] in ids_profissionais_validos


def test_usuario_id_qion_obrigatorio(tmp_path):
    with pytest.raises(ValueError):
        gerador.gerar_pacote(
            saida=tmp_path / "pacote_vazio",
            usuario_ids_qion=[],
            pessoas=10,
            pct_agendamentos_futuros=5.0,
            teto_agendamentos_futuros=5,
            seed=1,
        )


def test_geracao_e_deterministica_para_mesma_seed(tmp_path):
    saida1, contagens1 = _gerar(tmp_path / "a", pessoas=25, seed=7)
    saida2, contagens2 = _gerar(tmp_path / "b", pessoas=25, seed=7)

    assert contagens1 == contagens2
    _, pessoas1 = _ler_csv(saida1 / "01_pessoas.csv")
    _, pessoas2 = _ler_csv(saida2 / "01_pessoas.csv")
    assert [p["nome_completo"] for p in pessoas1] == [p["nome_completo"] for p in pessoas2]

    _, paciente_anexos1 = _ler_csv(saida1 / "10_paciente_anexos.csv")
    _, paciente_anexos2 = _ler_csv(saida2 / "10_paciente_anexos.csv")
    assert paciente_anexos1 == paciente_anexos2
