import json
import sqlite3
import types

import pytest

from app.repositories import implantacao as repo_impl
from app.services.implantacao import gate, loader_pacientes, orquestrador
from app.settings import settings
from tests.services.concorrencia import outro_pedido_na_leitura
from tests.services.implantacao.conftest import escrever_pacote_valido


def test_dry_run_nao_escreve_dados_de_negocio(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    codigo = orquestrador.executar_pipeline(pasta, executar=False)
    assert codigo == 0

    assert conexao_arquivo.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 0
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 0
    lote = conexao_arquivo.execute("SELECT modo, status FROM implantacao_lotes ORDER BY id DESC LIMIT 1").fetchone()
    assert lote["modo"] == "dry_run"
    assert lote["status"] == "concluido"


def test_executar_sem_dry_run_previo_e_recusado(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    codigo = orquestrador.executar_pipeline(pasta, executar=True)
    assert codigo == 1
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 0


def test_executar_apos_dry_run_limpo_grava_e_faz_backup(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    assert orquestrador.executar_pipeline(pasta, executar=False) == 0
    codigo = orquestrador.executar_pipeline(pasta, executar=True)
    assert codigo == 0

    assert conexao_arquivo.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 1
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 1
    backups = list(tmp_path.glob("qion_teste.db.pre-implantacao-*"))
    assert len(backups) == 1


def test_reexecucao_de_pacote_ja_implantado_com_sucesso_e_bloqueada(tmp_path, conexao_arquivo):
    """T-02: um pacote (mesmo hash) já implantado com sucesso não pode ser reexecutado —
    evita duplicar dados de negócio silenciosamente (app/services/implantacao/orquestrador.py,
    bloco `if ja_executado and ja_executado["status"] == "concluido"`)."""
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    assert orquestrador.executar_pipeline(pasta, executar=False) == 0
    assert orquestrador.executar_pipeline(pasta, executar=True) == 0
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 1
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 1

    # Reexecução do MESMO pacote (mesmo hash), já com um --executar concluído:
    # deve ser recusada sem tocar o banco, mesmo sem novo --dry-run.
    codigo = orquestrador.executar_pipeline(pasta, executar=True)
    assert codigo == 1

    assert conexao_arquivo.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 1
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 1
    lotes_executar = conexao_arquivo.execute(
        "SELECT COUNT(*) FROM implantacao_lotes WHERE modo = 'executar'"
    ).fetchone()[0]
    assert lotes_executar == 1


def test_executar_recusado_se_dry_run_teve_erro(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    (pasta / "01_pessoas.csv").write_bytes(
        b"id_legado;cpf;nome_completo;data_nascimento;sexo;email;telefone;"
        b"cep;logradouro;numero;complemento;bairro;cidade;estado\n"
        b"1;11122233344;;1990-01-01;M;fulano@x.com;;;;;;;;\n"
    )

    assert orquestrador.executar_pipeline(pasta, executar=False) == 1
    codigo = orquestrador.executar_pipeline(pasta, executar=True)
    assert codigo == 1
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 0


def test_pacote_com_arquivo_faltante_e_recusado(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    (pasta / "05_agendamento_servicos.csv").unlink()

    codigo = orquestrador.executar_pipeline(pasta, executar=False)
    assert codigo == 1
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM implantacao_lotes").fetchone()[0] == 0


def test_dry_run_com_anexo_nao_grava_arquivo_em_disco(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta, com_anexo=True)

    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    anexos_dir = tmp_path / "qion_data" / "anexos"
    arquivos = [p for p in anexos_dir.rglob("*") if p.is_file()] if anexos_dir.is_dir() else []
    assert arquivos == []
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM agendamento_anexos").fetchone()[0] == 0
    assert not list(tmp_path.glob("qion_data/implantacao_*.compensacao.json"))


def test_executar_com_anexo_grava_arquivo_em_disco(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta, com_anexo=True)

    assert orquestrador.executar_pipeline(pasta, executar=False) == 0
    assert orquestrador.executar_pipeline(pasta, executar=True) == 0

    anexos_dir = tmp_path / "qion_data" / "anexos"
    arquivos = [p for p in anexos_dir.rglob("*") if p.is_file()]
    assert len(arquivos) == 1
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM agendamento_anexos").fetchone()[0] == 1
    assert not list(tmp_path.glob("qion_data/implantacao_*.compensacao.json"))


def test_dry_run_com_paciente_anexo_nao_grava_arquivo_em_disco(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta, com_paciente_anexo=True)

    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    anexos_dir = tmp_path / "qion_data" / "anexos"
    arquivos = [p for p in anexos_dir.rglob("*") if p.is_file()] if anexos_dir.is_dir() else []
    assert arquivos == []
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM paciente_anexos").fetchone()[0] == 0
    assert not list(tmp_path.glob("qion_data/implantacao_*.compensacao.json"))


def test_executar_com_paciente_anexo_grava_arquivo_em_disco(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta, com_paciente_anexo=True)

    assert orquestrador.executar_pipeline(pasta, executar=False) == 0
    assert orquestrador.executar_pipeline(pasta, executar=True) == 0

    anexos_dir = tmp_path / "qion_data" / "anexos"
    arquivos = [p for p in anexos_dir.rglob("*") if p.is_file()]
    assert len(arquivos) == 1
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM paciente_anexos").fetchone()[0] == 1
    assert not list(tmp_path.glob("qion_data/implantacao_*.compensacao.json"))


def test_prontuario_orfao_e_erro_pre_carga(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    (pasta / "07_prontuarios.csv").write_bytes(
        (
            "id_legado;agendamento_id_legado;paciente_id_legado;conteudo;data_atendimento;hora_inicio;hora_fim\n"
            "1;AGENDAMENTO-INEXISTENTE;1;<p>Evolução</p>;2020-01-01;;\n"
        ).encode()
    )

    codigo = orquestrador.executar_pipeline(pasta, executar=False)
    assert codigo == 1
    lote = conexao_arquivo.execute("SELECT id FROM implantacao_lotes ORDER BY id DESC LIMIT 1").fetchone()
    ocorrencias = conexao_arquivo.execute(
        "SELECT campo FROM implantacao_ocorrencias WHERE lote_id = ? AND severidade='erro'", (lote["id"],)
    ).fetchall()
    assert any(o["campo"] == "agendamento_id_legado" for o in ocorrencias)


def test_campo_acima_de_16_mb_falha_o_lote_com_arquivo_e_linha(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    (pasta / "08_documentos.csv").write_bytes(
        (
            "id_legado;usuario_id_legado;pessoa_id_legado;titulo;tipos_compativeis;conteudo;data_hora_emissao\n"
            "1;1;1;Atestado;atestado;" + "x" * (16 * 1024 * 1024 + 1) + ";2020-01-01 10:00:00\n"
        ).encode()
    )

    codigo = orquestrador.executar_pipeline(pasta, executar=False)
    assert codigo == 1
    mensagem = conexao_arquivo.execute(
        "SELECT mensagem FROM implantacao_ocorrencias WHERE entidade = 'pipeline' ORDER BY id DESC LIMIT 1"
    ).fetchone()["mensagem"]
    assert "08_documentos.csv:2" in mensagem
    assert "16 MB" in mensagem


def test_prontuarios_com_varias_linhas_de_colunas_erradas_listam_todas(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    (pasta / "07_prontuarios.csv").write_bytes(
        b"id_legado;agendamento_id_legado;paciente_id_legado;conteudo;data_atendimento;hora_inicio;hora_fim\n"
        b"1;1;1;<p>a</p>;2020-01-01\n"
        b"2;1;1;<p>b</p>;2020-01-01;;;extra\n"
    )

    codigo = orquestrador.executar_pipeline(pasta, executar=False)
    assert codigo == 1
    mensagem = conexao_arquivo.execute(
        "SELECT mensagem FROM implantacao_ocorrencias WHERE entidade = 'pipeline' ORDER BY id DESC LIMIT 1"
    ).fetchone()["mensagem"]
    assert "2 linha(s)" in mensagem


def test_documento_importado_nunca_recebe_numero(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta, com_documento=True)

    assert orquestrador.executar_pipeline(pasta, executar=False) == 0
    assert orquestrador.executar_pipeline(pasta, executar=True) == 0

    doc = conexao_arquivo.execute("SELECT numero_documento, status FROM documentos").fetchone()
    assert doc["numero_documento"] is None
    assert doc["status"] == "rascunho"


def test_manifesto_orfao_e_limpo_na_retomada(tmp_path, conexao_arquivo):
    pasta_dados = tmp_path / "qion_data"
    lote_id = conexao_arquivo.execute(
        "INSERT INTO implantacao_lotes (modo, pacote_hash, status) VALUES ('dry_run', 'x', 'em_andamento')"
    ).lastrowid
    conexao_arquivo.commit()

    arquivo_pendente = pasta_dados / "anexo_pendente.txt"
    arquivo_pendente.write_bytes(b"lixo de execucao anterior")
    manifesto = pasta_dados / f"implantacao_{lote_id}.compensacao.json"
    manifesto.write_text(json.dumps([str(arquivo_pendente)]), encoding="utf-8")

    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    orquestrador.executar_pipeline(pasta, executar=False)

    assert not arquivo_pendente.exists()
    assert not manifesto.exists()
    status = conexao_arquivo.execute("SELECT status FROM implantacao_lotes WHERE id = ?", (lote_id,)).fetchone()[
        "status"
    ]
    assert status == "falhou"


def test_executar_e_recusado_se_ja_existe_outro_lote_executar_em_andamento(tmp_path, conexao_arquivo, marca_viva):
    lote_id = conexao_arquivo.execute(
        "INSERT INTO implantacao_lotes (modo, pacote_hash, status) "
        "VALUES ('executar', 'hash-em-andamento', 'em_andamento')"
    ).lastrowid
    conexao_arquivo.commit()
    marca_viva(lote_id)

    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    codigo = orquestrador.executar_pipeline(pasta, executar=True)
    assert codigo == 1

    assert conexao_arquivo.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 0
    lotes_executar = conexao_arquivo.execute(
        "SELECT COUNT(*) FROM implantacao_lotes WHERE modo = 'executar'"
    ).fetchone()[0]
    assert lotes_executar == 1


def test_executar_recusado_por_outro_em_andamento_nao_copia_o_banco(tmp_path, conexao_arquivo, marca_viva):
    lote_id = conexao_arquivo.execute(
        "INSERT INTO implantacao_lotes (modo, pacote_hash, status) "
        "VALUES ('executar', 'hash-em-andamento', 'em_andamento')"
    ).lastrowid
    conexao_arquivo.commit()
    marca_viva(lote_id)
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    assert orquestrador.executar_pipeline(pasta, executar=True) == 1

    assert list(tmp_path.glob("qion_teste.db.pre-implantacao-*")) == []


def test_dry_run_nao_e_bloqueado_por_lote_executar_em_andamento(tmp_path, conexao_arquivo, marca_viva):
    lote_id = conexao_arquivo.execute(
        "INSERT INTO implantacao_lotes (modo, pacote_hash, status) "
        "VALUES ('executar', 'hash-em-andamento', 'em_andamento')"
    ).lastrowid
    conexao_arquivo.commit()
    marca_viva(lote_id)

    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    codigo = orquestrador.executar_pipeline(pasta, executar=False)
    assert codigo == 0


def test_executar_funciona_normalmente_apos_lote_anterior_ser_finalizado(tmp_path, conexao_arquivo):
    conexao_arquivo.execute(
        "INSERT INTO implantacao_lotes (modo, pacote_hash, status) VALUES ('executar', 'hash-concluido', 'concluido')"
    )
    conexao_arquivo.commit()

    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    assert orquestrador.executar_pipeline(pasta, executar=False) == 0
    assert orquestrador.executar_pipeline(pasta, executar=True) == 0


def test_relatorio_texto_e_gravado_em_logs(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    lote = conexao_arquivo.execute("SELECT id, resumo_json FROM implantacao_lotes ORDER BY id DESC LIMIT 1").fetchone()
    resumo = json.loads(lote["resumo_json"])
    assert "duracao_s" in resumo
    assert resumo["contagens"]["pessoas"] == {"inseridos": 1, "mesclados": 0, "ignorados": 0, "optins_registrados": 0}

    caminho_log = tmp_path / "qion_data" / "logs" / f"implantacao_{lote['id']}.log"
    assert caminho_log.is_file()
    texto = caminho_log.read_text(encoding="utf-8")
    assert "pessoas" in texto
    assert "Duração" in texto


async def test_executar_pipeline_async_dry_run_funciona_identico_ao_sincrono(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    codigo = await orquestrador.executar_pipeline_async(pasta, executar=False)
    assert codigo == 0

    lote = conexao_arquivo.execute("SELECT modo, status FROM implantacao_lotes ORDER BY id DESC LIMIT 1").fetchone()
    assert lote["modo"] == "dry_run"
    assert lote["status"] == "concluido"


async def test_executar_pipeline_async_executar_funciona_apos_dry_run(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    assert await orquestrador.executar_pipeline_async(pasta, executar=False) == 0
    codigo = await orquestrador.executar_pipeline_async(pasta, executar=True)
    assert codigo == 0

    assert conexao_arquivo.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 1
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 1
    backups = list(tmp_path.glob("qion_teste.db.pre-implantacao-*"))
    assert len(backups) == 1


def test_progress_callback_e_chamado_uma_vez_por_etapa_na_ordem(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    chamadas = []
    codigo = orquestrador.executar_pipeline(
        pasta, executar=False, progress_callback=lambda nome, indice, total: chamadas.append((nome, indice, total))
    )
    assert codigo == 0

    etapas_esperadas = [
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
    ]
    assert chamadas == [(nome, i, 11) for i, nome in enumerate(etapas_esperadas, start=1)]


def test_progress_callback_e_opcional_cli_continua_funcionando_sem_ele(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    codigo = orquestrador.executar_pipeline(pasta, executar=False)
    assert codigo == 0


def test_ao_criar_lote_e_chamado_com_lote_id_assim_que_criado(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    capturado = {}

    def ao_criar_lote(lote_id):
        # Neste instante o lote ja esta committado (visivel a outras conexoes)
        # mas as etapas ainda nao rodaram -- nenhum dado de negocio foi gravado.
        capturado["lote_id"] = lote_id
        lote = conexao_arquivo.execute("SELECT status FROM implantacao_lotes WHERE id = ?", (lote_id,)).fetchone()
        capturado["status_no_callback"] = lote["status"]
        capturado["pacientes_no_callback"] = conexao_arquivo.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0]

    codigo = orquestrador.executar_pipeline(pasta, executar=True, ao_criar_lote=ao_criar_lote)
    assert codigo == 0
    assert capturado["status_no_callback"] == "em_andamento"
    assert capturado["pacientes_no_callback"] == 0

    lote = conexao_arquivo.execute(
        "SELECT id FROM implantacao_lotes WHERE modo = 'executar' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert capturado["lote_id"] == lote["id"]


def test_ao_criar_lote_que_lanca_excecao_nao_derruba_o_pipeline(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    def ao_criar_lote_com_erro(lote_id):
        raise RuntimeError("boom")

    codigo = orquestrador.executar_pipeline(pasta, executar=True, ao_criar_lote=ao_criar_lote_com_erro)
    assert codigo == 0
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 1


def test_progresso_e_persistido_em_arquivo_durante_a_execucao_e_removido_ao_final(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    lote_id_capturado = {}
    capturas = []

    def ao_criar_lote(lote_id):
        lote_id_capturado["id"] = lote_id

    def progress_callback(nome, indice, total):
        caminho = tmp_path / "qion_data" / f"implantacao_{lote_id_capturado['id']}.progresso.json"
        conteudo = json.loads(caminho.read_text(encoding="utf-8"))
        capturas.append((conteudo["etapa_nome"], conteudo["etapa_indice"], conteudo["etapa_total"]))

    codigo = orquestrador.executar_pipeline(
        pasta, executar=True, progress_callback=progress_callback, ao_criar_lote=ao_criar_lote
    )
    assert codigo == 0
    assert capturas[0] == ("profissionais", 1, 11)
    assert capturas[-1] == ("paciente_anexos", 11, 11)

    caminho_final = tmp_path / "qion_data" / f"implantacao_{lote_id_capturado['id']}.progresso.json"
    assert not caminho_final.exists()


def test_progresso_final_e_persistido_nas_colunas_do_lote_ao_concluir(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    assert orquestrador.executar_pipeline(pasta, executar=False) == 0
    assert orquestrador.executar_pipeline(pasta, executar=True) == 0

    lote = conexao_arquivo.execute(
        "SELECT etapa_nome, etapa_indice, etapa_total FROM implantacao_lotes "
        "WHERE modo = 'executar' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert lote["etapa_nome"] == "paciente_anexos"
    assert lote["etapa_indice"] == 11
    assert lote["etapa_total"] == 11


def test_progresso_final_e_persistido_nas_colunas_do_lote_ao_falhar(tmp_path, conexao_arquivo, monkeypatch):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    def pacientes_falha(caminho, lote_id, conn):
        raise RuntimeError("falha inesperada simulada na etapa pacientes")

    monkeypatch.setattr(orquestrador.loader_pacientes, "carregar", pacientes_falha)

    codigo = orquestrador.executar_pipeline(pasta, executar=True)
    assert codigo == 1

    lote = conexao_arquivo.execute(
        "SELECT status, etapa_nome, etapa_indice, etapa_total FROM implantacao_lotes "
        "WHERE modo = 'executar' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert lote["status"] == "falhou"
    # profissionais (1) e pessoas (2) completaram antes da falha em pacientes (3)
    assert lote["etapa_nome"] == "pessoas"
    assert lote["etapa_indice"] == 2
    assert lote["etapa_total"] == 11


def test_ler_progresso_arquivo_inexistente_retorna_none(tmp_path, conexao_arquivo):
    assert orquestrador.ler_progresso_arquivo(999999) is None


def test_ler_progresso_arquivo_corrompido_retorna_none(tmp_path, conexao_arquivo):
    caminho = tmp_path / "qion_data" / "implantacao_777.progresso.json"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text("{nao e json valido", encoding="utf-8")
    assert orquestrador.ler_progresso_arquivo(777) is None


def test_dry_run_nunca_dispara_notificacao_por_email(tmp_path, conexao_arquivo, monkeypatch):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    chamadas = []
    monkeypatch.setattr(orquestrador.notificacao, "notificar_inicio", lambda *a: chamadas.append("inicio"))
    monkeypatch.setattr(orquestrador.notificacao, "notificar_sucesso", lambda *a: chamadas.append("sucesso"))
    monkeypatch.setattr(orquestrador.notificacao, "notificar_falha", lambda *a: chamadas.append("falha"))

    assert orquestrador.executar_pipeline(pasta, executar=False) == 0
    assert chamadas == []


def test_executar_com_sucesso_notifica_inicio_e_sucesso(tmp_path, conexao_arquivo, monkeypatch):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    chamadas = []
    monkeypatch.setattr(orquestrador.notificacao, "notificar_inicio", lambda *a: chamadas.append(("inicio", *a)))
    monkeypatch.setattr(orquestrador.notificacao, "notificar_sucesso", lambda *a: chamadas.append(("sucesso", *a)))
    monkeypatch.setattr(orquestrador.notificacao, "notificar_falha", lambda *a: chamadas.append(("falha", *a)))

    assert orquestrador.executar_pipeline(pasta, executar=True) == 0
    assert [c[0] for c in chamadas] == ["inicio", "sucesso"]


def test_executar_com_falha_notifica_inicio_e_falha(tmp_path, conexao_arquivo, monkeypatch):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    def pacientes_falha(caminho, lote_id, conn):
        raise RuntimeError("falha simulada")

    monkeypatch.setattr(orquestrador.loader_pacientes, "carregar", pacientes_falha)

    chamadas = []
    monkeypatch.setattr(orquestrador.notificacao, "notificar_inicio", lambda *a: chamadas.append(("inicio", *a)))
    monkeypatch.setattr(orquestrador.notificacao, "notificar_sucesso", lambda *a: chamadas.append(("sucesso", *a)))
    monkeypatch.setattr(orquestrador.notificacao, "notificar_falha", lambda *a: chamadas.append(("falha", *a)))

    assert orquestrador.executar_pipeline(pasta, executar=True) == 1
    assert [c[0] for c in chamadas] == ["inicio", "falha"]


def test_callback_que_lanca_excecao_nao_derruba_o_pipeline(tmp_path, conexao_arquivo):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    def callback_com_erro(nome, indice, total):
        raise RuntimeError("boom")

    assert orquestrador.executar_pipeline(pasta, executar=False, progress_callback=callback_com_erro) == 0
    codigo = orquestrador.executar_pipeline(pasta, executar=True, progress_callback=callback_com_erro)
    assert codigo == 0

    assert conexao_arquivo.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 1


def test_falha_inesperada_grava_ocorrencia_pipeline_com_tipo_sem_o_detalhe(tmp_path, conexao_arquivo, monkeypatch):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    def pacientes_falha(caminho, lote_id, conn):
        raise RuntimeError("detalhe-interno")

    monkeypatch.setattr(orquestrador.loader_pacientes, "carregar", pacientes_falha)

    assert orquestrador.executar_pipeline(pasta, executar=True) == 1

    oc = conexao_arquivo.execute(
        "SELECT mensagem, tipo FROM implantacao_ocorrencias WHERE entidade = 'pipeline' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert oc["tipo"] == "Falha inesperada na validação — contate o suporte QiON"
    # Item 19.161: a ocorrência aparece na tela da importação; o detalhe fica no traceback do log.
    assert oc["mensagem"] == "Falha inesperada (RuntimeError)"
    lote = conexao_arquivo.execute("SELECT resumo_json FROM implantacao_lotes ORDER BY id DESC LIMIT 1").fetchone()
    assert json.loads(lote["resumo_json"])["erro"] == "Falha inesperada (RuntimeError)"
    assert "detalhe-interno" not in oc["tipo"]


def _executar_com_falha(tmp_path, monkeypatch, excecao):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    def pacientes_falha(caminho, lote_id, conn):
        raise excecao

    monkeypatch.setattr(orquestrador.loader_pacientes, "carregar", pacientes_falha)
    chamadas = []
    monkeypatch.setattr(orquestrador.notificacao, "notificar_inicio", lambda *a: None)
    monkeypatch.setattr(orquestrador.notificacao, "notificar_falha", lambda *a: chamadas.append(a[1]))
    assert orquestrador.executar_pipeline(pasta, executar=True) == 1
    return chamadas


def test_email_de_falha_inesperada_nao_leva_o_texto_da_excecao(tmp_path, conexao_arquivo, monkeypatch):
    chamadas = _executar_com_falha(tmp_path, monkeypatch, RuntimeError("CPF 39053344705 recusado"))
    assert chamadas == [orquestrador._tipo_falha_inesperada()]


def test_tipo_falha_inesperada_usa_nome_do_suporte(monkeypatch):
    monkeypatch.setattr(settings, "suporte_nome", "Fornecedor X")
    assert orquestrador._tipo_falha_inesperada().endswith("contate o suporte Fornecedor X")


def test_email_de_pacote_invalido_nao_leva_o_texto_da_excecao(tmp_path, conexao_arquivo, monkeypatch):
    chamadas = _executar_com_falha(tmp_path, monkeypatch, orquestrador.ErroPipeline("anexo exame-joao.pdf"))
    assert chamadas == [orquestrador._TIPO_PACOTE_INVALIDO]


def test_executar_confere_dentro_da_transacao_se_o_pacote_ja_foi_implantado(tmp_path, conexao_arquivo, monkeypatch):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    assert orquestrador.executar_pipeline(pasta, executar=False) == 0
    pacote_hash = orquestrador.pacote.calcular_hash(pasta)
    sql = "INSERT INTO implantacao_lotes (modo, pacote_hash, status) VALUES ('executar', ?, 'concluido')"
    nome = "buscar_ultimo_lote_por_hash"
    outro_pedido_na_leitura(monkeypatch, repo_impl, nome, conexao_arquivo, sql, (pacote_hash,))

    codigo = orquestrador.executar_pipeline(pasta, executar=True)

    assert codigo == 1
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 0


# ── item 1.30: manifesto de lote em andamento conferido com o lock e tirado antes do commit ──


def _lote_em_andamento_com_manifesto(tmp_path, conexao_arquivo):
    pasta_dados = tmp_path / "qion_data"
    lote_id = conexao_arquivo.execute(
        "INSERT INTO implantacao_lotes (modo, pacote_hash, status) VALUES ('dry_run', 'x', 'em_andamento')"
    ).lastrowid
    conexao_arquivo.commit()
    arquivo = pasta_dados / "anexo_em_uso.txt"
    arquivo.write_bytes(b"arquivo de um lote que ainda roda")
    manifesto = pasta_dados / f"implantacao_{lote_id}.compensacao.json"
    manifesto.write_text(json.dumps([str(arquivo)]), encoding="utf-8")
    return lote_id, arquivo, manifesto


def test_manifesto_de_lote_rodando_em_outro_pipeline_nao_e_limpo(tmp_path, conexao_arquivo):
    lote_id, arquivo, manifesto = _lote_em_andamento_com_manifesto(tmp_path, conexao_arquivo)
    conexao_arquivo.execute("BEGIN IMMEDIATE")
    outra = orquestrador.get_connection()
    outra.execute("PRAGMA busy_timeout = 0")
    try:
        orquestrador._fechar_lotes_interrompidos(outra)
    finally:
        outra.close()
        conexao_arquivo.rollback()

    assert arquivo.exists()
    assert manifesto.exists()
    status = conexao_arquivo.execute("SELECT status FROM implantacao_lotes WHERE id = ?", (lote_id,)).fetchone()
    assert status["status"] == "em_andamento"


def test_manifesto_de_lote_que_terminou_antes_do_lock_nao_apaga_os_arquivos(tmp_path, conexao_arquivo, monkeypatch):
    lote_id, arquivo, _manifesto = _lote_em_andamento_com_manifesto(tmp_path, conexao_arquivo)
    sql = "UPDATE implantacao_lotes SET status = 'concluido' WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, repo_impl, "buscar_lote_por_id", conexao_arquivo, sql, (lote_id,))

    orquestrador._fechar_lotes_interrompidos(conexao_arquivo)

    assert arquivo.exists()
    status = conexao_arquivo.execute("SELECT status FROM implantacao_lotes WHERE id = ?", (lote_id,)).fetchone()
    assert status["status"] == "concluido"


def test_executar_tira_o_manifesto_antes_de_soltar_a_transacao(tmp_path, conexao_arquivo, monkeypatch):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta, com_anexo=True)
    assert orquestrador.executar_pipeline(pasta, executar=False) == 0
    manifestos_em_cada_commit = []
    conectar = orquestrador.get_connection

    def rastrear(sql):
        if sql.strip().upper() == "COMMIT":
            manifestos_em_cada_commit.append(sorted((tmp_path / "qion_data").glob("implantacao_*.compensacao.json")))

    def conectar_com_rastro():
        conn = conectar()
        conn.set_trace_callback(rastrear)
        return conn

    monkeypatch.setattr(orquestrador, "get_connection", conectar_com_rastro)

    assert orquestrador.executar_pipeline(pasta, executar=True) == 0

    assert manifestos_em_cada_commit
    assert all(manifestos == [] for manifestos in manifestos_em_cada_commit)
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM agendamento_anexos").fetchone()[0] == 1


# ── item 24.141: lote em andamento sem execução viva é fechado; item 24.142 (a): validação numa cópia do banco ──


@pytest.fixture
def marca_viva(tmp_path):
    marcas = []

    def segurar(lote_id):
        marca = sqlite3.connect(str(tmp_path / "qion_data" / f"implantacao_{lote_id}.vivo"), check_same_thread=False)
        marca.execute("BEGIN EXCLUSIVE")
        marcas.append(marca)

    yield segurar
    for marca in marcas:
        marca.close()


def _lote_executar_em_andamento(conexao_arquivo) -> int:
    lote_id = conexao_arquivo.execute(
        "INSERT INTO implantacao_lotes (modo, pacote_hash, status) VALUES ('executar', 'h', 'em_andamento')"
    ).lastrowid
    conexao_arquivo.commit()
    return lote_id


def _lote(conexao_arquivo, lote_id):
    sql = "SELECT status, resumo_json FROM implantacao_lotes WHERE id = ?"
    return conexao_arquivo.execute(sql, (lote_id,)).fetchone()


def _copias_de_validacao(tmp_path):
    return sorted((tmp_path / "qion_data").glob("implantacao_*.validacao.db*"))


def test_lote_interrompido_sem_manifesto_e_fechado_na_proxima_importacao(tmp_path, conexao_arquivo):
    lote_id = _lote_executar_em_andamento(conexao_arquivo)
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    assert _lote(conexao_arquivo, lote_id)["status"] == "falhou"
    assert not gate.gate_ativo(conexao_arquivo)
    assert orquestrador.executar_pipeline(pasta, executar=True) == 0


def test_subida_do_servico_fecha_o_lote_interrompido(conexao_arquivo):
    lote_id = _lote_executar_em_andamento(conexao_arquivo)

    orquestrador.fechar_lotes_interrompidos()

    lote = _lote(conexao_arquivo, lote_id)
    assert lote["status"] == "falhou"
    assert json.loads(lote["resumo_json"]) == {"erro": "processo interrompido antes do fim (lote fechado na retomada)"}


def test_lote_com_execucao_viva_nao_e_fechado(conexao_arquivo, marca_viva):
    lote_id = _lote_executar_em_andamento(conexao_arquivo)
    marca_viva(lote_id)

    orquestrador.fechar_lotes_interrompidos()

    assert _lote(conexao_arquivo, lote_id)["status"] == "em_andamento"


def _lote_terminado(conexao_arquivo) -> int:
    lote_id = conexao_arquivo.execute(
        "INSERT INTO implantacao_lotes (modo, pacote_hash, status) VALUES ('dry_run', 'h', 'concluido')"
    ).lastrowid
    conexao_arquivo.commit()
    return lote_id


def test_trava_de_lote_terminado_e_limpa_na_subida_do_servico(tmp_path, conexao_arquivo):
    # Item 24.150: o processo que morre entre o status final e a soltura da trava deixava o .vivo para sempre.
    lote_id = _lote_terminado(conexao_arquivo)
    trava = tmp_path / "qion_data" / f"implantacao_{lote_id}.vivo"
    trava.write_bytes(b"")

    orquestrador.fechar_lotes_interrompidos()

    assert not trava.exists()


def test_trava_ainda_segurada_de_lote_terminado_fica(tmp_path, conexao_arquivo, marca_viva):
    lote_id = _lote_terminado(conexao_arquivo)
    marca_viva(lote_id)

    orquestrador.fechar_lotes_interrompidos()

    assert (tmp_path / "qion_data" / f"implantacao_{lote_id}.vivo").exists()


def test_erro_que_sobe_depois_do_lote_criado_fecha_o_lote(tmp_path, conexao_arquivo, monkeypatch):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    def _relatorio_que_falha(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(orquestrador, "_persistir_relatorio", _relatorio_que_falha)

    with pytest.raises(sqlite3.OperationalError):
        orquestrador.executar_pipeline(pasta, executar=False)

    [lote] = conexao_arquivo.execute("SELECT status FROM implantacao_lotes").fetchall()
    assert lote["status"] == "falhou"
    assert list((tmp_path / "qion_data").glob("implantacao_*.vivo")) == []


def test_erro_que_sobe_depois_do_lote_criado_grava_so_o_tipo(tmp_path, conexao_arquivo, monkeypatch):
    # Item 19.161: o resumo do lote aparece na tela da importação; o texto do erro fica de fora.
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    def _relatorio_que_falha(*args, **kwargs):
        raise sqlite3.OperationalError("segredo-do-erro")

    monkeypatch.setattr(orquestrador, "_persistir_relatorio", _relatorio_que_falha)

    with pytest.raises(sqlite3.OperationalError):
        orquestrador.executar_pipeline(pasta, executar=False)

    [lote] = conexao_arquivo.execute("SELECT resumo_json FROM implantacao_lotes").fetchall()
    assert json.loads(lote["resumo_json"])["erro"] == "Falha inesperada (OperationalError)"


def test_validacao_nao_segura_a_gravacao_do_banco_real(tmp_path, conexao_arquivo, monkeypatch):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    resultados = []
    carregar = loader_pacientes.carregar

    def _carregar_e_tentar_gravar_no_banco_real(caminho, lote_id, conn):
        outra = orquestrador.get_connection()
        outra.execute("PRAGMA busy_timeout = 0")
        try:
            outra.execute("BEGIN IMMEDIATE")
            outra.rollback()
            resultados.append("gravou")
        except sqlite3.OperationalError:
            resultados.append("travado")
        finally:
            outra.close()
        return carregar(caminho, lote_id, conn)

    monkeypatch.setattr(loader_pacientes, "carregar", _carregar_e_tentar_gravar_no_banco_real)

    assert orquestrador.executar_pipeline(pasta, executar=False) == 0

    assert resultados == ["gravou"]
    assert conexao_arquivo.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0] == 0
    assert _copias_de_validacao(tmp_path) == []


def test_validacao_sem_espaco_para_a_copia_falha_com_o_motivo(tmp_path, conexao_arquivo, monkeypatch):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)
    monkeypatch.setattr(
        orquestrador.shutil, "disk_usage", lambda _caminho: types.SimpleNamespace(total=100, used=100, free=0)
    )

    assert orquestrador.executar_pipeline(pasta, executar=False) == 1

    [lote] = conexao_arquivo.execute("SELECT status, resumo_json FROM implantacao_lotes").fetchall()
    assert lote["status"] == "falhou"
    assert json.loads(lote["resumo_json"])["erro"].startswith(
        "Espaço em disco insuficiente para a cópia de validação do banco"
    )


def test_falha_no_meio_da_validacao_nao_deixa_a_copia(tmp_path, conexao_arquivo, monkeypatch):
    pasta = tmp_path / "pacote"
    pasta.mkdir()
    escrever_pacote_valido(pasta)

    def _falha_no_meio(caminho, lote_id, conn):
        raise RuntimeError("falha no meio da validação")

    monkeypatch.setattr(loader_pacientes, "carregar", _falha_no_meio)

    assert orquestrador.executar_pipeline(pasta, executar=False) == 1

    [lote] = conexao_arquivo.execute("SELECT status FROM implantacao_lotes").fetchall()
    assert lote["status"] == "falhou"
    assert _copias_de_validacao(tmp_path) == []
