import io
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pillow_heif
import pytest
from fastapi import UploadFile
from PIL import Image
from starlette.datastructures import Headers

from app.services import atendimento as svc
from app.services import financeiro as svc_financeiro
from tests.services.concorrencia import banco_ocupado_na_gravacao, outro_pedido_na_leitura

_DADOS_BASE = {"tipo": "atendimento", "paciente_id": 1}


def _setup(db):
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '00000000000', 'p@p.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'p@p.com', 'x')")
    db.execute("INSERT INTO profissional (usuario_id) VALUES (1)")
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Pac', '11111111111', 'q@q.com')")
    db.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db.execute(
        """
        INSERT INTO usuario_horarios (usuario_id, dia_semana, hora_inicio, hora_fim, duracao_padrao_minutos)
        VALUES (1,1,'07:00','22:00',30),(1,2,'07:00','22:00',30),(1,3,'07:00','22:00',30),
               (1,4,'07:00','22:00',30),(1,5,'07:00','22:00',30),(1,6,'07:00','22:00',30),(1,7,'07:00','22:00',30)
        """
    )
    db.commit()


def test_agendar_slot_livre(db_conn):
    _setup(db_conn)
    ag_id = svc.agendar(
        usuario_id=1,
        dados={**_DADOS_BASE, "data_hora_inicio": "2026-11-10T09:00", "data_hora_fim": "2026-11-10T09:30"},
        servicos=[],
        conn=db_conn,
    )
    assert isinstance(ag_id, int)


def test_agendar_conflito(db_conn):
    _setup(db_conn)
    dados = {**_DADOS_BASE, "data_hora_inicio": "2026-11-11T10:00", "data_hora_fim": "2026-11-11T10:30"}
    svc.agendar(1, dados, [], db_conn)
    with pytest.raises(ValueError, match="Conflito"):
        svc.agendar(1, dados, [], db_conn)


def test_agendar_data_bloqueada(db_conn):
    _setup(db_conn)
    db_conn.execute(
        "INSERT INTO calendario (criado_por, titulo, data_programada, ativo) VALUES (1, 'Feriado', '2026-11-15', 1)"
    )
    db_conn.commit()
    with pytest.raises(ValueError, match="bloqueada"):
        svc.agendar(
            1,
            {**_DADOS_BASE, "data_hora_inicio": "2026-11-15T09:00", "data_hora_fim": "2026-11-15T09:30"},
            [],
            db_conn,
        )


def test_calcular_agendado_para_lembrete_dia_util_mesmo_horario(db_conn):
    # 2026-09-15 e terca; D-1 = 2026-09-14, segunda (dia util, sem bloqueio).
    resultado = svc._calcular_agendado_para_lembrete("2026-09-15T09:00:00", db_conn)
    assert resultado == "2026-09-14T09:00:00"


def test_calcular_agendado_para_lembrete_fim_de_semana_nao_recua(db_conn):
    # 2026-09-21 e segunda; D-1 = 2026-09-20, domingo. Nao deve recuar para sexta.
    resultado = svc._calcular_agendado_para_lembrete("2026-09-21T09:00:00", db_conn)
    assert resultado == "2026-09-20T12:01:00"


def test_calcular_agendado_para_lembrete_feriado_nao_recua(db_conn):
    # 2026-09-17 e quinta; D-1 = 2026-09-16, quarta util — mas cadastrada como feriado.
    db_conn.execute(
        "INSERT INTO calendario (titulo, data_programada, ativo, tipo) VALUES (?, ?, 1, 'PONTUAL')",
        ("Feriado de teste", "2026-09-16"),
    )
    db_conn.commit()
    resultado = svc._calcular_agendado_para_lembrete("2026-09-17T09:00:00", db_conn)
    assert resultado == "2026-09-16T12:01:00"


def test_transicionar_status_invalido(db_conn):
    _setup(db_conn)
    ag_id = svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2026-11-12T09:00", "data_hora_fim": "2026-11-12T09:30"},
        [],
        db_conn,
    )
    with pytest.raises(ValueError, match="Transição inválida"):
        svc.transicionar_status(ag_id, "concluido", db_conn)


def test_agendar_compromisso(db_conn):
    _setup(db_conn)
    ag_id = svc.agendar(
        1,
        {
            "tipo": "compromisso",
            "observacoes": "Reunião interna",
            "data_hora_inicio": "2026-11-13T14:00",
            "data_hora_fim": "2026-11-13T15:00",
        },
        [],
        db_conn,
    )
    assert isinstance(ag_id, int)
    row = db_conn.execute("SELECT tipo, paciente_id FROM agendamentos WHERE id=?", (ag_id,)).fetchone()
    assert row["tipo"] == "compromisso"
    assert row["paciente_id"] is None


def test_agendar_compromisso_sem_observacoes(db_conn):
    _setup(db_conn)
    with pytest.raises(ValueError, match="Observações"):
        svc.agendar(
            1,
            {"tipo": "compromisso", "data_hora_inicio": "2026-11-14T10:00", "data_hora_fim": "2026-11-14T11:00"},
            [],
            db_conn,
        )


def test_agendar_falha_no_meio_reverte_tudo(db_conn):
    _setup(db_conn)
    with patch("app.services.atendimento.repo.adicionar_servico", side_effect=RuntimeError("boom")):
        with pytest.raises(RuntimeError):
            svc.agendar(
                1,
                {**_DADOS_BASE, "data_hora_inicio": "2026-11-18T09:00", "data_hora_fim": "2026-11-18T09:30"},
                [{"servico_id": 1, "quantidade": 1, "valor": 10.0}],
                db_conn,
            )
    total = db_conn.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0]
    assert total == 0


def test_agendar_rejeita_sem_dados_profissionais(db_conn):
    _setup(db_conn)
    db_conn.execute("DELETE FROM profissional WHERE usuario_id = 1")
    db_conn.commit()
    with pytest.raises(ValueError, match="dados profissionais"):
        svc.agendar(
            1,
            {**_DADOS_BASE, "data_hora_inicio": "2026-11-16T09:00", "data_hora_fim": "2026-11-16T09:30"},
            [],
            db_conn,
        )


def test_agendar_rejeita_sem_horarios(db_conn):
    _setup(db_conn)
    db_conn.execute("DELETE FROM usuario_horarios WHERE usuario_id = 1")
    db_conn.commit()
    with pytest.raises(ValueError, match="horários de atendimento"):
        svc.agendar(
            1,
            {**_DADOS_BASE, "data_hora_inicio": "2026-11-16T09:00", "data_hora_fim": "2026-11-16T09:30"},
            [],
            db_conn,
        )


def test_em_atendimento_exige_servico(db_conn):
    _setup(db_conn)
    ag_id = svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2026-11-17T09:00", "data_hora_fim": "2026-11-17T09:30"},
        [],
        db_conn,
    )
    svc.transicionar_status(ag_id, "confirmado", db_conn)
    svc.transicionar_status(ag_id, "em_espera", db_conn)
    with pytest.raises(ValueError, match="serviço"):
        svc.transicionar_status(ag_id, "em_atendimento", db_conn)


# ── TC-033-07: funções não cobertas ───────────────────────────────────────────


def test_mover_agendamento_para_novo_slot(db_conn):
    _setup(db_conn)
    ag_id = svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2030-01-06T09:00", "data_hora_fim": "2030-01-06T09:30"},
        [],
        db_conn,
    )
    resultado = svc.mover(ag_id, "2030-01-06T11:00", "2030-01-06T11:30", db_conn)
    assert resultado["movido"] is True
    row = db_conn.execute("SELECT data_hora_inicio FROM agendamentos WHERE id=?", (ag_id,)).fetchone()
    assert "11:00" in row["data_hora_inicio"]


def test_mover_agendamento_com_conflito_lanca_erro(db_conn):
    _setup(db_conn)
    svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2030-01-07T10:00", "data_hora_fim": "2030-01-07T10:30"},
        [],
        db_conn,
    )
    ag2 = svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2030-01-07T11:00", "data_hora_fim": "2030-01-07T11:30"},
        [],
        db_conn,
    )
    with pytest.raises(ValueError):
        svc.mover(ag2, "2030-01-07T10:00", "2030-01-07T10:30", db_conn)


def test_remarcar_cria_novo_agendamento(db_conn):
    _setup(db_conn)
    ag_id = svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2030-01-08T09:00", "data_hora_fim": "2030-01-08T09:30"},
        [],
        db_conn,
    )
    novo_id = svc.remarcar(ag_id, "2030-01-08T11:00", "2030-01-08T11:30", db_conn)
    assert isinstance(novo_id, int) and novo_id != ag_id
    row = db_conn.execute("SELECT status FROM agendamentos WHERE id=?", (ag_id,)).fetchone()
    assert row["status"] == "remarcado"


def test_converter_tipo_atendimento_para_compromisso(db_conn):
    _setup(db_conn)
    ag_id = svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2030-01-09T09:00", "data_hora_fim": "2030-01-09T09:30"},
        [],
        db_conn,
    )
    svc.converter_tipo(ag_id, "compromisso", None, "Reunião", db_conn)
    row = db_conn.execute("SELECT tipo FROM agendamentos WHERE id=?", (ag_id,)).fetchone()
    assert row["tipo"] == "compromisso"


def test_reenviar_mensagem_sem_telefone_lanca_erro(db_conn):
    _setup(db_conn)
    ag_id = svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2030-01-10T09:00", "data_hora_fim": "2030-01-10T09:30"},
        [],
        db_conn,
    )
    with pytest.raises(ValueError, match="[Tt]elefone|[Cc]ontato"):
        svc.reenviar_mensagem(ag_id, "confirmacao", db_conn)


# ── D5: regra unificada de reenvio (confirmação e lembrete) ──────────────────


def _seed_reenvio(db):
    db.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Prof', '00000000000', 'reenvio-p@p.com')")
    db.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'reenvio-p@p.com', 'x')")
    db.execute("INSERT INTO profissional (usuario_id) VALUES (1)")
    db.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email, telefone) "
        "VALUES ('Pac', '11111111111', 'reenvio-q@q.com', '+5511999998888')"
    )
    db.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    db.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl-conf', 'tpl_confirmacao', 'pt_BR', 'UTILITY', 'APPROVED',
                '[{"type": "BODY", "text": "Ola {{1}}, {{2}} com {{3}} em {{4}}."}]',
                'confirmacao_agendamento')
        """
    )
    db.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl-lemb', 'tpl_lembrete', 'pt_BR', 'UTILITY', 'APPROVED',
                '[{"type": "BODY", "text": "Ola {{1}}, {{2}} com {{3}} em {{4}}."}]',
                'lembrete_consulta')
        """
    )
    db.commit()


def _criar_agendamento_reenvio(db, inicio_iso: str, status: str = "agendado") -> int:
    from datetime import datetime as _dt
    from datetime import timedelta as _td

    fim_iso = (_dt.fromisoformat(inicio_iso) + _td(minutes=30)).isoformat()
    cur = db.execute(
        "INSERT INTO agendamentos (usuario_id, paciente_id, data_hora_inicio, data_hora_fim, status) "
        "VALUES (1, 1, ?, ?, ?)",
        (inicio_iso, fim_iso, status),
    )
    db.commit()
    return cur.lastrowid


class TestReenvioRegraUnificadaD5:
    _INICIO = datetime(2026, 12, 15, 10, 0, 0)

    def test_confirmacao_permitida_exatamente_1h_antes(self, db_conn, monkeypatch):
        _seed_reenvio(db_conn)
        ag_id = _criar_agendamento_reenvio(db_conn, self._INICIO.isoformat())
        monkeypatch.setattr(svc, "_agora", lambda: self._INICIO - timedelta(hours=1))
        svc.reenviar_mensagem(ag_id, "agendamento", db_conn)  # não levanta

    def test_confirmacao_bloqueada_apos_1h_antes(self, db_conn, monkeypatch):
        _seed_reenvio(db_conn)
        ag_id = _criar_agendamento_reenvio(db_conn, self._INICIO.isoformat())
        monkeypatch.setattr(svc, "_agora", lambda: self._INICIO - timedelta(minutes=30))
        with pytest.raises(ValueError, match="1 hora antes"):
            svc.reenviar_mensagem(ag_id, "agendamento", db_conn)

    def test_lembrete_permitido_exatamente_1h_antes(self, db_conn, monkeypatch):
        _seed_reenvio(db_conn)
        ag_id = _criar_agendamento_reenvio(db_conn, self._INICIO.isoformat())
        monkeypatch.setattr(svc, "_agora", lambda: self._INICIO - timedelta(hours=1))
        svc.reenviar_mensagem(ag_id, "lembrete", db_conn)  # não levanta

    def test_lembrete_bloqueado_apos_1h_antes(self, db_conn, monkeypatch):
        _seed_reenvio(db_conn)
        ag_id = _criar_agendamento_reenvio(db_conn, self._INICIO.isoformat())
        monkeypatch.setattr(svc, "_agora", lambda: self._INICIO - timedelta(minutes=30))
        with pytest.raises(ValueError, match="1 hora antes"):
            svc.reenviar_mensagem(ag_id, "lembrete", db_conn)

    def test_lembrete_permitido_alem_de_24h_antes(self, db_conn, monkeypatch):
        # D5 remove o teto de 24h que existia antes só para o lembrete.
        _seed_reenvio(db_conn)
        ag_id = _criar_agendamento_reenvio(db_conn, self._INICIO.isoformat())
        monkeypatch.setattr(svc, "_agora", lambda: self._INICIO - timedelta(hours=48))
        svc.reenviar_mensagem(ag_id, "lembrete", db_conn)  # não levanta

    def test_reenvio_registra_auditoria(self, db_conn, monkeypatch):
        # BR5: reenvio manual de mensagem é mutação de negócio — deve auditar.
        _seed_reenvio(db_conn)
        ag_id = _criar_agendamento_reenvio(db_conn, self._INICIO.isoformat())
        monkeypatch.setattr(svc, "_agora", lambda: self._INICIO - timedelta(hours=1))
        svc.reenviar_mensagem(ag_id, "agendamento", db_conn, ator_usuario_id=1)
        log = db_conn.execute(
            "SELECT * FROM log_auditoria WHERE entidade = 'agendamentos' AND entidade_id = ?", (ag_id,)
        ).fetchone()
        assert log is not None
        assert log["acao"] == "UPDATE" and log["usuario_id"] == 1
        assert "reenvio_mensagem" in log["dados_depois"]


def test_excluir_anexo_remove_registro(db_conn):
    _setup(db_conn)
    ag_id = svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2030-01-11T09:00", "data_hora_fim": "2030-01-11T09:30"},
        [],
        db_conn,
    )
    cur = db_conn.execute(
        """
        INSERT INTO agendamento_anexos
            (agendamento_id, criado_por, nome_arquivo_original, nome_arquivo_armazenado,
             caminho_arquivo, mime_type, tamanho_bytes)
        VALUES (?, 1, 'doc.pdf', 'doc_stored.pdf', '/tmp/nao_existe.pdf', 'application/pdf', 1024)
        """,
        (ag_id,),
    )
    db_conn.commit()
    anexo_id = cur.lastrowid
    svc.excluir_anexo(ag_id, anexo_id, db_conn)
    row = db_conn.execute("SELECT id FROM agendamento_anexos WHERE id=?", (anexo_id,)).fetchone()
    assert row is None


def test_excluir_anexo_remove_tambem_arquivo_de_preview(db_conn, tmp_path):
    _setup(db_conn)
    ag_id = svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2030-01-11T09:00", "data_hora_fim": "2030-01-11T09:30"},
        [],
        db_conn,
    )
    arquivo = tmp_path / "foto.heic"
    arquivo.write_bytes(b"conteudo")
    preview = tmp_path / "foto-preview.webp"
    preview.write_bytes(b"webp")
    cur = db_conn.execute(
        """
        INSERT INTO agendamento_anexos
            (agendamento_id, criado_por, nome_arquivo_original, nome_arquivo_armazenado,
             caminho_arquivo, mime_type, tamanho_bytes, caminho_preview)
        VALUES (?, 1, 'foto.heic', 'foto_stored.heic', ?, 'image/heic', 1024, ?)
        """,
        (ag_id, str(arquivo), str(preview)),
    )
    db_conn.commit()
    anexo_id = cur.lastrowid
    svc.excluir_anexo(ag_id, anexo_id, db_conn)
    row = db_conn.execute("SELECT id FROM agendamento_anexos WHERE id=?", (anexo_id,)).fetchone()
    assert row is None
    assert not arquivo.exists()
    assert not preview.exists()


# ── salvar_anexos ──────────────────────────────────────────────────────────


def _upload(filename: str, content: bytes, mime: str) -> UploadFile:
    return UploadFile(file=io.BytesIO(content), filename=filename, headers=Headers({"content-type": mime}))


def _criar_agendamento_com_anexos(db):
    _setup(db)
    return svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2026-11-20T09:00", "data_hora_fim": "2026-11-20T09:30"},
        [],
        db,
    )


async def test_salvar_anexos_tipo_sem_preview_grava_caminho_preview_none(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_com_anexos(db_conn)
    arquivo = _upload("laudo.pdf", b"%PDF-1.4 conteudo de teste", "application/pdf")
    inseridos = await svc.salvar_anexos(ag_id, 1, 1, [arquivo], db_conn)
    assert inseridos[0]["caminho_preview"] is None


async def test_salvar_anexos_heic_gera_preview_valida_em_disco(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_com_anexos(db_conn)
    heif_file = pillow_heif.from_pillow(Image.new("RGB", (10, 10), "blue"))
    buf = io.BytesIO()
    heif_file.save(buf, quality=80)
    arquivo = _upload("foto.heic", buf.getvalue(), "image/heic")
    inseridos = await svc.salvar_anexos(ag_id, 1, 1, [arquivo], db_conn)
    caminho_preview = inseridos[0]["caminho_preview"]
    assert caminho_preview is not None
    assert Path(caminho_preview).exists()
    Image.open(caminho_preview).load()


async def test_salvar_anexos_tiff_gera_preview_webp_em_disco(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_com_anexos(db_conn)
    buf = io.BytesIO()
    Image.new("RGB", (10, 10), "green").save(buf, "TIFF")
    arquivo = _upload("scan.tiff", buf.getvalue(), "image/tiff")
    inseridos = await svc.salvar_anexos(ag_id, 1, 1, [arquivo], db_conn)
    caminho_preview = inseridos[0]["caminho_preview"]
    assert caminho_preview is not None
    assert Path(caminho_preview).suffix == ".webp"
    assert Path(caminho_preview).exists()


async def test_salvar_anexos_mime_nao_permitido_rejeita(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_com_anexos(db_conn)
    arquivo = _upload("virus.exe", b"MZ\x90\x00conteudo", "application/x-msdownload")
    with pytest.raises(ValueError, match="não permitido"):
        await svc.salvar_anexos(ag_id, 1, 1, [arquivo], db_conn)


async def test_salvar_anexos_content_type_forjado_e_rejeitado(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_com_anexos(db_conn)
    # binário de executável disfarçado de PDF via Content-Type declarado
    arquivo = _upload("fake.pdf", b"MZ\x90\x00conteudo-de-executavel", "application/pdf")
    with pytest.raises(ValueError):
        await svc.salvar_anexos(ag_id, 1, 1, [arquivo], db_conn)


async def test_salvar_anexos_dcm_com_content_type_vazio_e_aceito(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_com_anexos(db_conn)
    conteudo = b"0" * 128 + b"DICM" + b"conteudo dicom de teste"
    arquivo = _upload("exame.dcm", conteudo, "")
    inseridos = await svc.salvar_anexos(ag_id, 1, 1, [arquivo], db_conn)
    assert inseridos[0]["mime_type"] == "application/dicom"


async def test_salvar_anexos_zip_com_content_type_alias_windows_e_aceito(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_com_anexos(db_conn)
    conteudo = b"PK\x03\x04" + b"conteudo zip de teste"
    arquivo = _upload("pacote.zip", conteudo, "application/x-zip-compressed")
    inseridos = await svc.salvar_anexos(ag_id, 1, 1, [arquivo], db_conn)
    assert inseridos[0]["mime_type"] == "application/zip"


async def test_salvar_anexos_dcm_conteudo_forjado_e_rejeitado_mesmo_com_extensao_correta(
    db_conn, tmp_path, monkeypatch
):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_com_anexos(db_conn)
    arquivo = _upload("exame.dcm", b"nao e um dicom de verdade", "")
    with pytest.raises(ValueError, match="DICOM inválido"):
        await svc.salvar_anexos(ag_id, 1, 1, [arquivo], db_conn)


async def test_salvar_anexos_imagem_corrompida_e_rejeitada(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_com_anexos(db_conn)
    arquivo = _upload("foto.png", b"nao-e-um-png-de-verdade", "image/png")
    with pytest.raises(ValueError):
        await svc.salvar_anexos(ag_id, 1, 1, [arquivo], db_conn)


async def test_salvar_anexos_limite_20mb_respeitado(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_com_anexos(db_conn)
    conteudo_grande = b"%PDF-1.4" + b"0" * (20 * 1024 * 1024 + 1)
    arquivo = _upload("grande.pdf", conteudo_grande, "application/pdf")
    with pytest.raises(ValueError, match="20 MB"):
        await svc.salvar_anexos(ag_id, 1, 1, [arquivo], db_conn)


def test_agendar_paciente_mesclado_e_recusado(db_conn):
    _setup(db_conn)
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (1)")
    db_conn.execute("UPDATE pacientes SET mesclado_em_id = 2 WHERE id = 1")
    db_conn.commit()

    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.agendar(
            usuario_id=1,
            dados={**_DADOS_BASE, "data_hora_inicio": "2026-11-10T09:00", "data_hora_fim": "2026-11-10T09:30"},
            servicos=[],
            conn=db_conn,
        )


def test_converter_para_atendimento_recusa_mesclado(db_conn):
    _setup(db_conn)
    ag_id = svc.agendar(
        1,
        {
            "tipo": "compromisso",
            "observacoes": "Reunião",
            "data_hora_inicio": "2030-01-11T09:00",
            "data_hora_fim": "2030-01-11T09:30",
        },
        [],
        db_conn,
    )
    fica = db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (1)").lastrowid
    db_conn.execute("UPDATE pacientes SET mesclado_em_id = ? WHERE id = 1", (fica,))
    db_conn.commit()

    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.converter_tipo(ag_id, "atendimento", 1, None, db_conn)

    assert db_conn.execute("SELECT tipo FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()["tipo"] == "compromisso"


def test_mover_confere_de_novo_dentro_da_transacao(db_conn, monkeypatch):
    _setup(db_conn)
    ag_id = svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2030-01-06T09:00", "data_hora_fim": "2030-01-06T09:30"},
        [],
        db_conn,
    )
    sql = "UPDATE agendamentos SET status = 'cancelado' WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_agendamento_por_id", db_conn, sql, (ag_id,))
    with pytest.raises(ValueError, match="Somente agendamentos com status 'agendado' ou 'confirmado'"):
        svc.mover(ag_id, "2030-01-06T11:00", "2030-01-06T11:30", db_conn)
    row = db_conn.execute("SELECT data_hora_inicio FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()
    assert "09:00" in row["data_hora_inicio"]


def _paciente_destino(db) -> int:
    pessoa = db.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('Pac Fica', '22222222222')").lastrowid
    return db.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa,)).lastrowid


def test_agendar_confere_a_mesclagem_dentro_da_transacao(db_conn, monkeypatch):
    _setup(db_conn)
    fica = _paciente_destino(db_conn)
    db_conn.commit()
    sql = "UPDATE pacientes SET mesclado_em_id = ? WHERE id = 1"
    outro_pedido_na_leitura(monkeypatch, svc.svc_mesclagem.repo, "buscar_destino_do_paciente", db_conn, sql, (fica,))
    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.agendar(
            1,
            {**_DADOS_BASE, "data_hora_inicio": "2030-01-07T09:00", "data_hora_fim": "2030-01-07T09:30"},
            [],
            db_conn,
        )
    assert db_conn.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 0


def _compromisso(db) -> int:
    return svc.agendar(
        1,
        {
            "tipo": "compromisso",
            "observacoes": "Reunião",
            "data_hora_inicio": "2030-01-08T09:00",
            "data_hora_fim": "2030-01-08T09:30",
        },
        [],
        db,
    )


def test_converter_tipo_confere_o_status_dentro_da_transacao(db_conn, monkeypatch):
    _setup(db_conn)
    ag_id = _compromisso(db_conn)
    sql = "UPDATE agendamentos SET status = 'cancelado' WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_agendamento_por_id", db_conn, sql, (ag_id,))
    with pytest.raises(ValueError, match="apenas em status 'agendado'"):
        svc.converter_tipo(ag_id, "atendimento", 1, None, db_conn)
    assert db_conn.execute("SELECT tipo FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()["tipo"] == "compromisso"


def test_converter_tipo_confere_a_mesclagem_dentro_da_transacao(db_conn, monkeypatch):
    _setup(db_conn)
    ag_id = _compromisso(db_conn)
    fica = _paciente_destino(db_conn)
    db_conn.commit()
    sql = "UPDATE pacientes SET mesclado_em_id = ? WHERE id = 1"
    outro_pedido_na_leitura(monkeypatch, svc.svc_mesclagem.repo, "buscar_destino_do_paciente", db_conn, sql, (fica,))
    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.converter_tipo(ag_id, "atendimento", 1, None, db_conn)
    assert db_conn.execute("SELECT tipo FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()["tipo"] == "compromisso"


def _agendamento_para_editar(db) -> int:
    _setup(db)
    return svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2030-01-14T09:00", "data_hora_fim": "2030-01-14T09:30"},
        [],
        db,
    )


def _observacoes(db, ag_id: int):
    return db.execute("SELECT observacoes FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()[0]


def test_atualizar_confere_o_status_dentro_da_transacao(db_conn, monkeypatch):
    ag_id = _agendamento_para_editar(db_conn)
    sql = "UPDATE agendamentos SET status = 'cancelado' WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_agendamento_por_id", db_conn, sql, (ag_id,))
    with pytest.raises(ValueError, match="foi alterado enquanto você editava"):
        svc.atualizar(ag_id, {"observacoes": "Nova"}, [], db_conn)
    assert _observacoes(db_conn, ag_id) is None


def test_atualizar_confere_o_horario_dentro_da_transacao(db_conn, monkeypatch):
    ag_id = _agendamento_para_editar(db_conn)
    sql = (
        "UPDATE agendamentos SET data_hora_inicio = '2030-01-14T10:00', data_hora_fim = '2030-01-14T10:30' WHERE id = ?"
    )
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_agendamento_por_id", db_conn, sql, (ag_id,))
    with pytest.raises(ValueError, match="foi alterado enquanto você editava"):
        svc.atualizar(ag_id, {"observacoes": "Nova"}, [], db_conn)
    inicio = db_conn.execute("SELECT data_hora_inicio FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()[0]
    assert inicio == "2030-01-14T10:00"


def test_reenviar_confere_o_status_dentro_da_transacao(db_conn, monkeypatch):
    _seed_reenvio(db_conn)
    inicio = TestReenvioRegraUnificadaD5._INICIO
    ag_id = _criar_agendamento_reenvio(db_conn, inicio.isoformat())
    monkeypatch.setattr(svc, "_agora", lambda: inicio - timedelta(hours=2))
    sql = "UPDATE agendamentos SET status = 'cancelado' WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_agendamento_por_id", db_conn, sql, (ag_id,))
    with pytest.raises(ValueError, match="permitido apenas nos status"):
        svc.reenviar_mensagem(ag_id, "agendamento", db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


def test_excluir_anexo_confere_o_anexo_dentro_da_transacao(db_conn, monkeypatch):
    ag_id = _agendamento_para_editar(db_conn)
    anexo_id = db_conn.execute(
        """
        INSERT INTO agendamento_anexos
            (agendamento_id, criado_por, nome_arquivo_original, nome_arquivo_armazenado,
             caminho_arquivo, mime_type, tamanho_bytes)
        VALUES (?, 1, 'doc.pdf', 'doc_stored.pdf', 'nao_existe.pdf', 'application/pdf', 1024)
        """,
        (ag_id,),
    ).lastrowid
    db_conn.commit()
    sql = "DELETE FROM agendamento_anexos WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_anexo_por_id", db_conn, sql, (anexo_id,))
    with pytest.raises(ValueError, match="Anexo não encontrado"):
        svc.excluir_anexo(ag_id, anexo_id, db_conn)
    total = db_conn.execute("SELECT COUNT(*) FROM log_auditoria WHERE entidade = 'agendamento_anexos'").fetchone()[0]
    assert total == 0


# ── item 1.30: anexo conferido dentro da transação e miniatura apagada no rollback ──


def _heic() -> bytes:
    heif_file = pillow_heif.from_pillow(Image.new("RGB", (10, 10), "blue"))
    buf = io.BytesIO()
    heif_file.save(buf, quality=80)
    return buf.getvalue()


async def test_salvar_anexos_recusa_agendamento_cancelado_durante_a_gravacao(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_com_anexos(db_conn)
    sql = "UPDATE agendamentos SET status = 'cancelado' WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.arquivos_util, "salvar_bytes", db_conn, sql, (ag_id,))

    with pytest.raises(ValueError, match="O agendamento foi alterado enquanto você editava."):
        await svc.salvar_anexos(ag_id, 1, 1, [_upload("foto.heic", _heic(), "image/heic")], db_conn)

    assert db_conn.execute("SELECT COUNT(*) FROM agendamento_anexos").fetchone()[0] == 0
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


async def test_salvar_anexos_rollback_apaga_tambem_a_miniatura(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_com_anexos(db_conn)

    def inserir_com_falha(dados, conn):
        raise RuntimeError("falha simulada")

    monkeypatch.setattr(svc.repo, "inserir_anexo", inserir_com_falha)

    with pytest.raises(RuntimeError):
        await svc.salvar_anexos(ag_id, 1, 1, [_upload("foto.heic", _heic(), "image/heic")], db_conn)

    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


# ── Item 1.105 do painel Achados de Uso: o dado gravado que a tela não envia fica como está ──


def _operadora(db) -> int:
    op_id = db.execute("INSERT INTO operadoras (nome) VALUES ('Amil')").lastrowid
    db.commit()
    return op_id


def _servico(db) -> int:
    sid = db.execute(
        "INSERT INTO servicos (codigo, descricao, valor_unitario) VALUES ('C01', 'Consulta', 100)"
    ).lastrowid
    db.commit()
    return sid


def _operadora_do(db, ag_id: int):
    return db.execute("SELECT operadora_id FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()[0]


def _quantidade_e_valor(db, ag_id: int) -> tuple:
    linha = db.execute(
        "SELECT quantidade, valor_unitario FROM agendamento_servicos WHERE agendamento_id = ?", (ag_id,)
    ).fetchone()
    return linha["quantidade"], linha["valor_unitario"]


def _editar_como_a_tela(db, ag_id: int, sid: int, operadora_id, valor_da_tela: float) -> None:
    ag = db.execute("SELECT data_hora_inicio, data_hora_fim FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()
    dados = {"data_hora_inicio": ag[0], "data_hora_fim": ag[1], "observacoes": None, "operadora_id": operadora_id}
    svc.atualizar(ag_id, dados, [{"servico_id": sid, "quantidade": 1, "valor": valor_da_tela}], db)


def test_mover_mantem_a_operadora(db_conn):
    _setup(db_conn)
    op_id = _operadora(db_conn)
    dados = {**_DADOS_BASE, "operadora_id": op_id}
    ag_id = svc.agendar(
        1, {**dados, "data_hora_inicio": "2030-01-15T09:00", "data_hora_fim": "2030-01-15T09:30"}, [], db_conn
    )

    svc.mover(ag_id, "2030-01-15T11:00", "2030-01-15T11:30", db_conn)

    assert _operadora_do(db_conn, ag_id) == op_id


def test_remarcar_mantem_a_operadora(db_conn):
    _setup(db_conn)
    op_id = _operadora(db_conn)
    dados = {**_DADOS_BASE, "operadora_id": op_id}
    ag_id = svc.agendar(
        1, {**dados, "data_hora_inicio": "2030-01-16T09:00", "data_hora_fim": "2030-01-16T09:30"}, [], db_conn
    )

    novo_id = svc.remarcar(ag_id, "2030-01-16T11:00", "2030-01-16T11:30", db_conn)

    assert _operadora_do(db_conn, novo_id) == op_id


def test_atualizar_mantem_quantidade_e_valor_do_servico_ja_lancado(db_conn):
    _setup(db_conn)
    sid = _servico(db_conn)
    ag_id = svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2030-01-17T09:00", "data_hora_fim": "2030-01-17T09:30"},
        [{"servico_id": sid, "quantidade": 3, "valor": 80.0}],
        db_conn,
    )

    _editar_como_a_tela(db_conn, ag_id, sid, None, 100.0)

    assert _quantidade_e_valor(db_conn, ag_id) == (3, 80.0)


def test_atualizar_troca_de_operadora_mantem_a_quantidade_e_usa_o_valor_da_tela(db_conn):
    _setup(db_conn)
    sid = _servico(db_conn)
    op_id = _operadora(db_conn)
    ag_id = svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2030-01-18T09:00", "data_hora_fim": "2030-01-18T09:30"},
        [{"servico_id": sid, "quantidade": 3, "valor": 80.0}],
        db_conn,
    )

    _editar_como_a_tela(db_conn, ag_id, sid, op_id, 0.0)

    assert _quantidade_e_valor(db_conn, ag_id) == (3, 0.0)


def test_converter_compromisso_em_atendimento_mantem_as_observacoes(db_conn):
    _setup(db_conn)
    ag_id = _compromisso(db_conn)

    svc.converter_tipo(ag_id, "atendimento", 1, None, db_conn)

    assert _observacoes(db_conn, ag_id) == "Reunião"


# ── item 1.112: remarcar leva os anexos para o agendamento novo ─────────────


def _anexo_no_agendamento(db, ag_id):
    anexo_id = svc.repo.inserir_anexo(
        {
            "agendamento_id": ag_id,
            "criado_por": 1,
            "nome_arquivo_original": "exame.pdf",
            "nome_arquivo_armazenado": "exame-1112.pdf",
            "caminho_arquivo": "/nao/existe/exame-1112.pdf",
            "mime_type": "application/pdf",
            "tamanho_bytes": 10,
        },
        db,
    )
    db.commit()
    return anexo_id


def test_remarcar_leva_os_anexos_para_o_novo_agendamento(db_conn):
    import json

    _setup(db_conn)
    ag_id = svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2030-01-21T09:00", "data_hora_fim": "2030-01-21T09:30"},
        [],
        db_conn,
    )
    anexo_id = _anexo_no_agendamento(db_conn, ag_id)

    novo_id = svc.remarcar(ag_id, "2030-01-21T11:00", "2030-01-21T11:30", db_conn, ator_usuario_id=1)

    assert [a["id"] for a in svc.repo.listar_anexos(novo_id, db_conn)] == [anexo_id]
    assert svc.repo.listar_anexos(ag_id, db_conn) == []
    log = db_conn.execute(
        "SELECT acao, usuario_id, dados_antes, dados_depois FROM log_auditoria "
        "WHERE entidade = 'agendamento_anexos' AND entidade_id = ?",
        (anexo_id,),
    ).fetchall()
    assert [(r["acao"], r["usuario_id"]) for r in log] == [("UPDATE", 1)]
    assert json.loads(log[0]["dados_antes"]) == {"agendamento_id": ag_id}
    assert json.loads(log[0]["dados_depois"]) == {"agendamento_id": novo_id}


def test_remarcacao_que_falha_deixa_o_anexo_no_agendamento_original(db_conn):
    _setup(db_conn)
    ag_id = svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2030-01-22T09:00", "data_hora_fim": "2030-01-22T09:30"},
        [],
        db_conn,
    )
    anexo_id = _anexo_no_agendamento(db_conn, ag_id)

    with patch.object(svc, "enfileirar_mensagens_agendamento", side_effect=RuntimeError("falha simulada")):
        with pytest.raises(RuntimeError):
            svc.remarcar(ag_id, "2030-01-22T11:00", "2030-01-22T11:30", db_conn, ator_usuario_id=1)

    assert [a["id"] for a in svc.repo.listar_anexos(ag_id, db_conn)] == [anexo_id]
    row = db_conn.execute("SELECT status FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()
    assert row["status"] == "agendado"
    assert db_conn.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 1


# ── item 1.108 (S2): converter em compromisso acrescenta o motivo às observações ─


def test_converter_em_compromisso_acrescenta_o_motivo_as_observacoes(db_conn):
    _setup(db_conn)
    dados = {**_DADOS_BASE, "observacoes": "Trazer exames", "data_hora_inicio": "2030-01-23T09:00"}
    ag_id = svc.agendar(1, {**dados, "data_hora_fim": "2030-01-23T09:30"}, [], db_conn)

    svc.converter_tipo(ag_id, "compromisso", None, "Reunião com fornecedor", db_conn)

    row = db_conn.execute("SELECT tipo, observacoes FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()
    assert (row["tipo"], row["observacoes"]) == ("compromisso", "Trazer exames\nReunião com fornecedor")


def test_converter_em_compromisso_sem_observacoes_grava_so_o_motivo(db_conn):
    _setup(db_conn)
    ag_id = svc.agendar(
        1,
        {**_DADOS_BASE, "data_hora_inicio": "2030-01-24T09:00", "data_hora_fim": "2030-01-24T09:30"},
        [],
        db_conn,
    )

    svc.converter_tipo(ag_id, "compromisso", None, "Reunião", db_conn)

    row = db_conn.execute("SELECT observacoes FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()
    assert row["observacoes"] == "Reunião"


# Item 1.117 do painel Achados de Uso: tipo fora da lista é recusado pelo serviço, sem erro do banco.


def test_agendar_tipo_fora_da_lista_recusado_pelo_servico(db_conn):
    _setup(db_conn)
    dados = {
        "tipo": "consulta",
        "observacoes": "Teste",
        "data_hora_inicio": "2026-11-10T09:00",
        "data_hora_fim": "2026-11-10T09:30",
    }
    with pytest.raises((ValueError, db_conn.IntegrityError)) as exc:
        svc.agendar(usuario_id=1, dados=dados, servicos=[], conn=db_conn)
    assert exc.type is ValueError
    assert "Tipo de agendamento inválido" in str(exc.value)
    assert db_conn.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 0


# Item 1.122 do painel Achados de Uso: início e fim do agendamento são conferidos antes de gravar.


@pytest.mark.parametrize(
    ("inicio", "fim"),
    [("2030-01-10 09:00", "2030-01-10T09:30"), ("2030-01-10T09:00", "2030-02-30T09:30")],
    ids=["inicio-com-espaco", "fim-inexistente"],
)
def test_agendar_recusa_inicio_ou_fim_fora_do_formato(db_conn, inicio, fim):
    _setup(db_conn)
    with pytest.raises(ValueError, match="Data e hora inválidas no campo"):
        svc.agendar(1, {**_DADOS_BASE, "data_hora_inicio": inicio, "data_hora_fim": fim}, [], db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 0


def test_mover_recusa_horario_com_fuso(db_conn):
    _setup(db_conn)
    dados = {**_DADOS_BASE, "data_hora_inicio": "2030-01-11T09:00", "data_hora_fim": "2030-01-11T09:30"}
    ag_id = svc.agendar(1, dados, [], db_conn)
    with pytest.raises(ValueError, match="Data e hora inválidas no campo novo início"):
        svc.mover(ag_id, "2030-01-11T10:00+03:00", "2030-01-11T10:30+03:00", db_conn)
    row = db_conn.execute("SELECT data_hora_inicio FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()
    assert row["data_hora_inicio"] == "2030-01-11T09:00"


def test_remarcar_recusa_fim_inexistente(db_conn):
    _setup(db_conn)
    dados = {**_DADOS_BASE, "data_hora_inicio": "2030-01-12T09:00", "data_hora_fim": "2030-01-12T09:30"}
    ag_id = svc.agendar(1, dados, [], db_conn)
    with pytest.raises(ValueError, match="Data e hora inválidas no campo novo fim"):
        svc.remarcar(ag_id, "2030-01-12T11:00", "2030-01-12T11:30:99", db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM agendamentos").fetchone()[0] == 1
    row = db_conn.execute("SELECT status FROM agendamentos WHERE id = ?", (ag_id,)).fetchone()
    assert row["status"] == "agendado"


# ── item 19.118: com o banco ocupado, o arquivo gravado antes da transação não fica no disco ──


async def test_salvar_anexos_com_o_banco_ocupado_nao_deixa_arquivo_no_disco(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    ag_id = _criar_agendamento_com_anexos(db_conn)
    arquivos = [_upload("foto.heic", _heic(), "image/heic")]

    with pytest.raises(sqlite3.OperationalError, match="database is locked"):
        await svc.salvar_anexos(ag_id, 1, 1, arquivos, banco_ocupado_na_gravacao(db_conn))

    assert db_conn.execute("SELECT COUNT(*) FROM agendamento_anexos").fetchone()[0] == 0
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


# ── item 25.24: com receita ativa, a operadora do atendimento reaberto não muda ──


def _reaberto_com_receita(db, operadora_id) -> tuple[int, int]:
    _setup(db)
    dados = {**_DADOS_BASE, "operadora_id": operadora_id}
    ag_id = svc.agendar(
        1, {**dados, "data_hora_inicio": "2030-01-17T09:00", "data_hora_fim": "2030-01-17T09:30"}, [], db
    )
    db.execute("UPDATE agendamentos SET status = 'concluido' WHERE id = ?", (ag_id,))
    db.commit()
    if operadora_id:
        receita_id = svc_financeiro.montar_lote(operadora_id, [ag_id], 100.0, "2030-02-10", None, db, usuario_id=1)
    else:
        args = (ag_id, 100.0, "2030-02-10", "pix", 1, 2, db, 1)
        receita_id = svc_financeiro.registrar_recebimento_particular(*args)[0]
    db.execute("UPDATE agendamentos SET status = 'em_atendimento' WHERE id = ?", (ag_id,))
    db.commit()
    return ag_id, receita_id


@pytest.mark.parametrize("caso", ["retirar", "trocar", "particular-vira-convenio"])
def test_atualizar_recusa_mudar_a_operadora_com_receita_ativa(db_conn, caso):
    amil = _operadora(db_conn)
    outra = db_conn.execute("INSERT INTO operadoras (nome) VALUES ('Outra')").lastrowid
    antes = None if caso == "particular-vira-convenio" else amil
    ag_id, _ = _reaberto_com_receita(db_conn, antes)

    with pytest.raises(ValueError, match="receita ativa"):
        svc.atualizar(ag_id, {"observacoes": "Nova", "operadora_id": None if caso == "retirar" else outra}, [], db_conn)

    assert _operadora_do(db_conn, ag_id) == antes
    assert _observacoes(db_conn, ag_id) is None


def test_atualizar_com_receita_ativa_ainda_muda_a_observacao(db_conn):
    amil = _operadora(db_conn)
    ag_id, _ = _reaberto_com_receita(db_conn, amil)
    svc.atualizar(ag_id, {"observacoes": "Nova", "operadora_id": amil}, [], db_conn)
    assert _observacoes(db_conn, ag_id) == "Nova"


def test_atualizar_muda_a_operadora_depois_de_cancelar_o_lote(db_conn):
    amil = _operadora(db_conn)
    ag_id, lote_id = _reaberto_com_receita(db_conn, amil)
    svc_financeiro.cancelar(lote_id, db_conn, 1)
    svc.atualizar(ag_id, {"observacoes": None, "operadora_id": None}, [], db_conn)
    assert _operadora_do(db_conn, ag_id) is None


def test_atualizar_ve_o_lote_gravado_enquanto_a_tela_estava_aberta(db_conn, monkeypatch):
    amil = _operadora(db_conn)
    ag_id, lote_id = _reaberto_com_receita(db_conn, amil)
    svc_financeiro.cancelar(lote_id, db_conn, 1)
    sql = "UPDATE transacoes_financeiras SET status = 'pendente' WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_agendamento_por_id", db_conn, sql, (lote_id,))
    with pytest.raises(ValueError, match="receita ativa"):
        svc.atualizar(ag_id, {"observacoes": None, "operadora_id": None}, [], db_conn)
    assert _operadora_do(db_conn, ag_id) == amil
