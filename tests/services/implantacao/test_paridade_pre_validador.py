import importlib

import pytest

from app.services.implantacao import orquestrador
from tests.scripts.test_pre_validar_pacote_implantacao import _pacote_valido, _pasta, _zip

# Item 24.145: o pré-validador copia regras do servidor; o mesmo pacote nos dois tem de dar os mesmos erros.
_ARQUIVO_DA_ENTIDADE = {
    "pessoas": "01_pessoas.csv",
    "pacientes": "02_pacientes.csv",
    "agendamentos": "04_agendamentos.csv",
    "agendamento_anexos": "06_agendamento_anexos.csv",
    "prontuarios": "07_prontuarios.csv",
    "documentos": "08_documentos.csv",
    "operadoras": "09_operadoras.csv",
    "paciente_anexos": "10_paciente_anexos.csv",
}
_FIM_04 = b";concluido;7\n"
_CASOS = [
    pytest.param(
        "01_pessoas.csv", b";52998224725;B;1990-01-01;M;;;;;;;;;\n1;52998224725;C;;F;;;;;;;;;\n", {}, id="01-ids"
    ),
    pytest.param("01_pessoas.csv", b"2;52998224725;B;1990-02-30;M;;;;;;;;;\n", {}, id="01-data"),
    pytest.param("02_pacientes.csv", b"11;1;;\n12;1;;\n", {}, id="02-pessoa-repetida"),
    pytest.param("02_pacientes.csv", b";1;;\n", {}, id="02-id-vazio"),
    pytest.param(
        "04_agendamentos.csv", b";P1;10;2020-01-02 10:00:00;2020-01-02 11:00:00;" + _FIM_04, {}, id="04-id-vazio"
    ),
    pytest.param(
        "04_agendamentos.csv", b"100;P1;10;2020-01-02 10:00:00;2020-01-02 11:00:00;" + _FIM_04, {}, id="04-id-repetido"
    ),
    pytest.param(
        "04_agendamentos.csv", b"101;P1;10;2020-01-02 10:00:00;2020-01-02 09:59:59;" + _FIM_04, {}, id="04-fim"
    ),
    pytest.param(
        "04_agendamentos.csv", b"101;P1;10;02/01/2020 10:00;2020-01-02 11:00:00;" + _FIM_04, {}, id="04-inicio"
    ),
    pytest.param("04_agendamentos.csv", b"101;P1;10;2020-01-02 10:00:00;2020-01-02;" + _FIM_04, {}, id="04-data-fim"),
    pytest.param(
        "06_agendamento_anexos.csv",
        b"100;100/laudo.pdf;laudo.exe\n",
        {"anexos/100/laudo.pdf": b"%PDF-1.4 ficticio"},
        id="06-extensao",
    ),
    pytest.param(
        "07_prontuarios.csv",
        b";100;10;<p>a</p>;2020-01-01;10:00;11:00\n500;100;10;<p>b</p>;2020-01-01;;\n",
        {},
        id="07-ids",
    ),
    pytest.param("07_prontuarios.csv", b"501;100;10;<p>x</p>;01/03/2024;10:00;11:00\n", {}, id="07-data"),
    pytest.param("07_prontuarios.csv", b"501;100;10;<p>x</p>;;10:00;11:00\n", {}, id="07-data-vazia"),
    pytest.param(
        "08_documentos.csv",
        b";P1;1;A;atestado;<p>a</p>;2020-01-01 10:00:00\n900;P1;1;A;atestado;<p>b</p>;2020-01-01 10:00:00\n",
        {},
        id="08-ids",
    ),
    pytest.param("08_documentos.csv", b"901;P1;1;T;atestado;<p>c</p>;2020-01-01\n", {}, id="08-data"),
    pytest.param("08_documentos.csv", b"901;P1;1;T;atestado;<p>c</p>;\n", {}, id="08-data-vazia"),
    pytest.param("09_operadoras.csv", b";Outra\n7;Outra\n", {}, id="09-ids"),
    pytest.param("10_paciente_anexos.csv", b"10;;2024-02-30;foto.jpg;\n", {}, id="10-data"),
    pytest.param("10_paciente_anexos.csv", b"10;;;foto.jpg;\n", {}, id="10-data-vazia"),
    pytest.param(
        "10_paciente_anexos.csv",
        b"10;;2020-01-01;laudo.pdf;laudo.exe\n",
        {"anexos/laudo.pdf": b"%PDF-1.4 ficticio"},
        id="10-extensao",
    ),
]


def _modulo():
    return importlib.import_module("scripts.pre_validar_pacote_implantacao")


def _tipos_copiados(mod) -> set[str]:
    return {
        mod._TIPO_OBRIGATORIO,
        mod._TIPO_ID_DUPLICADO,
        mod._TIPO_DATA,
        mod._TIPO_DATA_HORA,
        mod._TIPO_DATA_AQUISICAO,
        mod._TIPO_DATA_INVALIDA,
        mod._TIPO_PESSOA_REPETIDA,
        mod._TIPO_FIM_ANTES_DO_INICIO,
        mod._TIPO_EXTENSAO,
    }


@pytest.mark.parametrize(("arquivo", "linhas", "extras"), _CASOS)
def test_pre_validador_e_servidor_dao_os_mesmos_erros(tmp_path, conexao_arquivo, arquivo, linhas, extras):
    mod = _modulo()
    tipos = _tipos_copiados(mod)
    arquivos = _pacote_valido()
    arquivos[arquivo] += linhas
    arquivos.update(extras)
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    do_pre_validador = sorted(
        (p.arquivo, p.registro, p.campo, p.tipo) for p in problemas if p.severidade == "erro" and p.tipo in tipos
    )

    arquivos["00_profissionais.csv"] = b"usuario_id_legado;usuario_id_qion\nP1;1\n"
    assert orquestrador.executar_pipeline(_pasta(tmp_path, arquivos), executar=False) == 1
    sql = "SELECT entidade, linha, campo, tipo FROM implantacao_ocorrencias WHERE severidade = 'erro'"
    do_servidor = sorted(
        (_ARQUIVO_DA_ENTIDADE[r["entidade"]], r["linha"], r["campo"], r["tipo"])
        for r in conexao_arquivo.execute(sql).fetchall()
        if r["tipo"] in tipos
    )

    assert do_pre_validador
    assert do_pre_validador == do_servidor
