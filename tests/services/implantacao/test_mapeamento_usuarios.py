import pytest

from app.services.implantacao import mapeamento_usuarios, parser
from app.services.implantacao.mapeamento_usuarios import gerar_csv_profissionais
from tests.services.implantacao.conftest import escrever_csv

_CABECALHO_AGENDAMENTOS = (
    "id_legado;usuario_id_legado;paciente_id_legado;data_hora_inicio;data_hora_fim;observacoes;status;"
    "operadora_id_legado"
)
_CABECALHO_DOCUMENTOS = (
    "id_legado;usuario_id_legado;pessoa_id_legado;titulo;tipos_compativeis;conteudo;data_hora_emissao"
)
_CABECALHO_PACIENTE_ANEXOS = "paciente_id_legado;usuario_id_legado;data_aquisicao;arquivo_origem;nome_original"


def _escrever_os_3_arquivos(tmp_path, linhas_agendamentos=(), linhas_documentos=(), linhas_paciente_anexos=()):
    escrever_csv(tmp_path, "04_agendamentos.csv", _CABECALHO_AGENDAMENTOS, list(linhas_agendamentos))
    escrever_csv(tmp_path, "08_documentos.csv", _CABECALHO_DOCUMENTOS, list(linhas_documentos))
    escrever_csv(tmp_path, "10_paciente_anexos.csv", _CABECALHO_PACIENTE_ANEXOS, list(linhas_paciente_anexos))


def _chaves(pasta):
    return [item["chave"] for item in mapeamento_usuarios.resumir_usuarios_legados(pasta)]


def test_extrai_usuarios_legados_de_agendamentos_documentos_e_paciente_anexos(tmp_path):
    _escrever_os_3_arquivos(
        tmp_path,
        linhas_agendamentos=["1;LEG-A;1;2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido;"],
        linhas_documentos=["1;LEG-B;1;Titulo;atestado;<p>x</p>;2020-01-01 10:00:00"],
        linhas_paciente_anexos=["1;LEG-C;2020-01-01;a.txt;a.txt"],
    )
    assert _chaves(tmp_path) == ["LEG-A", "LEG-B", "LEG-C"]


def test_extrai_usuarios_legados_deduplica_entre_arquivos(tmp_path):
    _escrever_os_3_arquivos(
        tmp_path,
        linhas_agendamentos=["1;LEG-A;1;2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido;"],
        linhas_documentos=["1;LEG-A;1;Titulo;atestado;<p>x</p>;2020-01-01 10:00:00"],
    )
    assert _chaves(tmp_path) == ["LEG-A"]


def test_extrai_usuarios_legados_ignora_celulas_vazias(tmp_path):
    _escrever_os_3_arquivos(
        tmp_path,
        linhas_paciente_anexos=["1;;2020-01-01;a.txt;a.txt"],
    )
    assert _chaves(tmp_path) == []


def test_extrai_usuarios_legados_pacote_sem_nenhum_arquivo_relevante(tmp_path):
    escrever_csv(tmp_path, "01_pessoas.csv", "id_legado;cpf", ["1;11122233344"])
    escrever_csv(tmp_path, "03_servicos.csv", "codigo;descricao", ["CONS01;Consulta"])
    with pytest.raises(parser.ErroArquivoPacote):
        mapeamento_usuarios.resumir_usuarios_legados(tmp_path)


def test_extrai_usuarios_legados_arquivo_cabecalho_invalido_propaga_erro(tmp_path):
    escrever_csv(tmp_path, "04_agendamentos.csv", "cabecalho;invalido", ["1;2"])
    escrever_csv(tmp_path, "08_documentos.csv", _CABECALHO_DOCUMENTOS, [])
    escrever_csv(tmp_path, "10_paciente_anexos.csv", _CABECALHO_PACIENTE_ANEXOS, [])
    with pytest.raises(parser.ErroArquivoPacote):
        mapeamento_usuarios.resumir_usuarios_legados(tmp_path)


def test_resumir_usuarios_legados_conta_registros_por_arquivo(tmp_path):
    _escrever_os_3_arquivos(
        tmp_path,
        linhas_agendamentos=[
            "1;LEG-A;1;2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido;",
            "2;LEG-A;1;2020-01-02 10:00:00;2020-01-02 11:00:00;;concluido;",
        ],
        linhas_documentos=["1;LEG-A;1;Titulo;atestado;<p>x</p>;2020-01-01 10:00:00"],
        linhas_paciente_anexos=["1;LEG-B;2020-01-01;a.txt;a.txt"],
    )
    assert mapeamento_usuarios.resumir_usuarios_legados(tmp_path) == [
        {"chave": "LEG-A", "total": 3, "arquivos": {"04_agendamentos.csv": 2, "08_documentos.csv": 1}},
        {"chave": "LEG-B", "total": 1, "arquivos": {"10_paciente_anexos.csv": 1}},
    ]


def test_resumir_usuarios_legados_ignora_celula_vazia_e_ordena_pela_chave(tmp_path):
    _escrever_os_3_arquivos(
        tmp_path,
        linhas_agendamentos=[
            "1;LEG-Z;1;2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido;",
            "2;;1;2020-01-02 10:00:00;2020-01-02 11:00:00;;concluido;",
            "3;LEG-M;1;2020-01-03 10:00:00;2020-01-03 11:00:00;;concluido;",
        ],
    )
    resumo = mapeamento_usuarios.resumir_usuarios_legados(tmp_path)
    assert [item["chave"] for item in resumo] == ["LEG-M", "LEG-Z"]


def test_gerar_csv_profissionais_escreve_layout_correto(tmp_path):
    gerar_csv_profissionais(tmp_path, [("LEG-1", "3"), ("LEG-2", "7")])
    caminho = tmp_path / "00_profissionais.csv"
    assert caminho.is_file()
    linhas = list(parser.ler_csv(caminho, ["usuario_id_legado", "usuario_id_qion"]))
    assert [linha for _numero, linha in linhas] == [
        {"usuario_id_legado": "LEG-1", "usuario_id_qion": "3"},
        {"usuario_id_legado": "LEG-2", "usuario_id_qion": "7"},
    ]


def test_gerar_csv_profissionais_sobrescreve_arquivo_existente(tmp_path):
    gerar_csv_profissionais(tmp_path, [("LEG-1", "3")])
    gerar_csv_profissionais(tmp_path, [("LEG-2", "7")])
    caminho = tmp_path / "00_profissionais.csv"
    linhas = list(parser.ler_csv(caminho, ["usuario_id_legado", "usuario_id_qion"]))
    assert [linha for _numero, linha in linhas] == [{"usuario_id_legado": "LEG-2", "usuario_id_qion": "7"}]
