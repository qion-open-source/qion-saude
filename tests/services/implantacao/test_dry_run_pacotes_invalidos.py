"""Critério de aceite 4/5 da spec: pacotes com erro de esquema, CPF duplicado
intra-pacote ou FK cruzada quebrada devem produzir dry-run sujo e impedir
--executar, sem escrever nada no banco nem no storage."""

from app.services.implantacao import orquestrador
from tests.services.implantacao.conftest import escrever_pacote_valido


def test_erro_de_esquema_cabecalho_invalido_impede_executar(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    (pasta / "01_pessoas.csv").write_bytes(
        b"id_legado;cpf;nome_completo_ERRADO;data_nascimento;sexo;email;telefone;"
        b"cep;logradouro;numero;complemento;bairro;cidade;estado\n"
        b"1;11122233344;Fulano;1990-01-01;M;fulano@x.com;;;;;;;;\n"
    )

    assert orquestrador.executar_pipeline(pasta, executar=False) == 1
    assert orquestrador.executar_pipeline(pasta, executar=True) == 1
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 0


def test_cpf_duplicado_intra_pacote_impede_executar(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    (pasta / "01_pessoas.csv").write_bytes(
        b"id_legado;cpf;nome_completo;data_nascimento;sexo;email;telefone;"
        b"cep;logradouro;numero;complemento;bairro;cidade;estado\n"
        b"1;11122233344;Fulano;1990-01-01;M;fulano@x.com;;;;;;;;\n"
        b"2;11122233344;Outro Fulano;1990-01-01;M;outro@x.com;;;;;;;;\n"
    )

    assert orquestrador.executar_pipeline(pasta, executar=False) == 1
    lote = conexao_arquivo.execute("SELECT id FROM implantacao_lotes ORDER BY id DESC LIMIT 1").fetchone()
    erro = conexao_arquivo.execute(
        "SELECT campo FROM implantacao_ocorrencias WHERE lote_id=? AND severidade='erro'", (lote["id"],)
    ).fetchone()
    assert erro["campo"] == "cpf"

    assert orquestrador.executar_pipeline(pasta, executar=True) == 1
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM pessoas").fetchone()[0] == 1  # só o da fixture


def test_fk_cruzada_quebrada_impede_executar(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    (pasta / "04_agendamentos.csv").write_bytes(
        b"id_legado;usuario_id_legado;paciente_id_legado;data_hora_inicio;data_hora_fim;"
        b"observacoes;status;operadora_id_legado\n"
        b"1;1;PACIENTE-INEXISTENTE;2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido;\n"
    )

    assert orquestrador.executar_pipeline(pasta, executar=False) == 1
    assert orquestrador.executar_pipeline(pasta, executar=True) == 1
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 0
