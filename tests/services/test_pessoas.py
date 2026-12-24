import io
import sqlite3
from pathlib import Path

import pillow_heif
import pytest
from fastapi import UploadFile
from PIL import Image
from starlette.datastructures import Headers

from app.services import pessoas as svc
from tests.services.concorrencia import banco_ocupado_na_gravacao, outro_pedido_na_leitura


def _seed_base(conn):
    """Insere profissional (id=1/usuario_id=1) e uma pessoa responsável (id=2)."""
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Clinico', '00000000000', 'c@c.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'c@c.com', 'h')")
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Responsavel', '33344455566', 'r@r.com')")
    conn.commit()


# ── _validar_cpf (via criar_paciente_completo) ──────────────────────────────

_DADOS_MINIMOS = {
    "nome_completo": "Ana Beatriz",
    "data_nascimento": "1990-05-10",
    "sexo": "F",
}


def test_cpf_invalido_digito_verificador_rejeitado(db_conn):
    _seed_base(db_conn)
    dados = {**_DADOS_MINIMOS, "cpf": "12345678901"}  # dígito verificador errado
    with pytest.raises(ValueError, match="CPF"):
        svc.criar_paciente_completo(dados, None, db_conn)


def test_cpf_todos_digitos_iguais_rejeitado(db_conn):
    _seed_base(db_conn)
    for digito in "0123456789":
        cpf = digito * 11
        with pytest.raises(ValueError, match="CPF"):
            svc.criar_paciente_completo({**_DADOS_MINIMOS, "cpf": cpf}, None, db_conn)


def test_cpf_valido_aceito(db_conn):
    _seed_base(db_conn)
    # CPF válido: 529.982.247-25
    dados = {**_DADOS_MINIMOS, "cpf": "52998224725"}
    paciente_id = svc.criar_paciente_completo(dados, None, db_conn)
    assert isinstance(paciente_id, int) and paciente_id > 0


def test_cpf_formatado_com_pontuacao_aceito(db_conn):
    _seed_base(db_conn)
    dados = {**_DADOS_MINIMOS, "cpf": "529.982.247-25"}
    paciente_id = svc.criar_paciente_completo(dados, None, db_conn)
    cpf_no_banco = db_conn.execute(
        "SELECT p.cpf FROM pacientes pa JOIN pessoas p ON p.id = pa.pessoa_id WHERE pa.id = ?",
        (paciente_id,),
    ).fetchone()["cpf"]
    assert cpf_no_banco == "52998224725"  # armazenado sem formatação


def test_cpf_ausente_permite_cadastro(db_conn):
    _seed_base(db_conn)
    dados = {**_DADOS_MINIMOS}  # sem CPF
    paciente_id = svc.criar_paciente_completo(dados, None, db_conn)
    assert isinstance(paciente_id, int)


# ── campos obrigatórios ─────────────────────────────────────────────────────


def test_nome_vazio_rejeitado(db_conn):
    _seed_base(db_conn)
    with pytest.raises(ValueError, match="Nome"):
        svc.criar_paciente_completo(
            {"nome_completo": "   ", "data_nascimento": "1990-01-01", "sexo": "M"},
            None,
            db_conn,
        )


def test_data_nascimento_ausente_rejeitada(db_conn):
    _seed_base(db_conn)
    with pytest.raises(ValueError, match="nascimento"):
        svc.criar_paciente_completo({"nome_completo": "Pedro", "sexo": "M"}, None, db_conn)


def test_sexo_ausente_rejeitado(db_conn):
    _seed_base(db_conn)
    with pytest.raises(ValueError, match="Sexo"):
        svc.criar_paciente_completo({"nome_completo": "Pedro", "data_nascimento": "1990-01-01"}, None, db_conn)


# ── normalização de nome ────────────────────────────────────────────────────


def test_normalizar_nome_caixa_alta_e_sem_espacos_extras(db_conn):
    _seed_base(db_conn)
    dados = {**_DADOS_MINIMOS, "nome_completo": "  ana beatriz  "}
    paciente_id = svc.criar_paciente_completo(dados, None, db_conn)
    nome = db_conn.execute(
        "SELECT p.nome_completo FROM pacientes pa JOIN pessoas p ON p.id = pa.pessoa_id WHERE pa.id=?",
        (paciente_id,),
    ).fetchone()["nome_completo"]
    assert nome == "ANA BEATRIZ"


# ── integridade transacional ────────────────────────────────────────────────


def test_criar_paciente_nao_afeta_outros_registros(db_conn):
    _seed_base(db_conn)
    svc.criar_paciente_completo({**_DADOS_MINIMOS, "cpf": "52998224725"}, "obs1", db_conn)
    svc.criar_paciente_completo(
        {"nome_completo": "Carlos", "data_nascimento": "1985-03-20", "sexo": "M"},
        "obs2",
        db_conn,
    )
    total = db_conn.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0]
    assert total == 2


# ── atualizar_dados_paciente ────────────────────────────────────────────────


def test_atualizar_paciente_inexistente_lanca_erro(db_conn):
    _seed_base(db_conn)
    with pytest.raises(ValueError, match="não encontrado"):
        svc.atualizar_dados_paciente(9999, _DADOS_MINIMOS, None, db_conn)


def test_atualizar_paciente_persiste_novos_dados(db_conn):
    _seed_base(db_conn)
    pid = svc.criar_paciente_completo({**_DADOS_MINIMOS, "cpf": "52998224725"}, None, db_conn)
    svc.atualizar_dados_paciente(
        pid,
        {"nome_completo": "Ana Atualizada", "data_nascimento": "1990-05-10", "sexo": "F"},
        "nova obs",
        db_conn,
    )
    nome = db_conn.execute(
        "SELECT p.nome_completo FROM pacientes pa JOIN pessoas p ON p.id = pa.pessoa_id WHERE pa.id=?",
        (pid,),
    ).fetchone()["nome_completo"]
    assert nome == "ANA ATUALIZADA"


# ── desativar / reativar ────────────────────────────────────────────────────


def test_desativar_paciente_inexistente_lanca_erro(db_conn):
    _seed_base(db_conn)
    with pytest.raises(ValueError, match="não encontrado"):
        svc.desativar_paciente(9999, db_conn)


def test_reativar_paciente_inexistente_lanca_erro(db_conn):
    _seed_base(db_conn)
    with pytest.raises(ValueError, match="não encontrado"):
        svc.reativar_paciente(9999, db_conn)


# ── vincular_responsavel ────────────────────────────────────────────────────


def test_vincular_responsavel_proprio_paciente_rejeitado(db_conn):
    _seed_base(db_conn)
    pid = svc.criar_paciente_completo({**_DADOS_MINIMOS, "cpf": "52998224725"}, None, db_conn)
    paciente = db_conn.execute("SELECT pessoa_id FROM pacientes WHERE id=?", (pid,)).fetchone()
    with pytest.raises(ValueError, match="próprio responsável"):
        svc.vincular_responsavel(pid, paciente["pessoa_id"], "pai", db_conn)


def test_vincular_responsavel_grau_invalido_rejeitado(db_conn):
    _seed_base(db_conn)
    pid = svc.criar_paciente_completo({**_DADOS_MINIMOS, "cpf": "52998224725"}, None, db_conn)
    with pytest.raises(ValueError, match="Grau inválido"):
        svc.vincular_responsavel(pid, 2, "primo", db_conn)


def test_primeiro_responsavel_torna_se_principal(db_conn):
    _seed_base(db_conn)
    pid = svc.criar_paciente_completo({**_DADOS_MINIMOS, "cpf": "52998224725"}, None, db_conn)
    rel_id = svc.vincular_responsavel(pid, 2, "mae", db_conn)
    row = db_conn.execute("SELECT principal FROM paciente_responsaveis WHERE id=?", (rel_id,)).fetchone()
    assert row["principal"] == 1


# ── Perfil Clínico — service functions ────────────────────────────────────────


def _seed_clinico(conn):
    """Seed completo: profissional + paciente + agendamento + prontuário."""
    conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, data_nascimento, sexo, email) "
        "VALUES ('Clinico', '00000000000', '1980-01-01', 'M', 'c@c.com')"
    )
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'c@c.com', 'h')")
    conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, data_nascimento, sexo) "
        "VALUES ('Paciente Teste', '11111111111', '1990-06-15', 'F')"
    )
    conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    conn.execute(
        """
        INSERT INTO agendamentos
            (usuario_id, paciente_id, tipo, data_hora_inicio, data_hora_fim, status)
        VALUES (1, 1, 'atendimento', '2026-12-10T09:00', '2026-12-10T09:30', 'concluido')
        """
    )
    conn.commit()
    ag_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO prontuarios (agendamento_id, paciente_id, usuario_id, conteudo, data_atendimento) "
        "VALUES (?, 1, 1, 'Evolução clínica', '2026-12-10')",
        (ag_id,),
    )
    conn.commit()
    return 1  # paciente_id


def test_cabecalho_perfil_clinico_retorna_dados_e_idade(db_conn):
    _seed_clinico(db_conn)
    dados = svc.cabecalho_perfil_clinico(1, db_conn)
    assert dados is not None
    assert dados["nome_completo"] == "Paciente Teste"
    assert dados["idade"] is not None and dados["idade"] >= 0


def test_cabecalho_perfil_clinico_retorna_none_paciente_inexistente(db_conn):
    assert svc.cabecalho_perfil_clinico(9999, db_conn) is None


def test_contar_e_listar_evolucao(db_conn):
    _seed_clinico(db_conn)
    assert svc.contar_evolucao(1, None, None, None, db_conn) == 1
    itens = svc.listar_evolucao(1, None, None, None, 0, 10, db_conn)
    assert len(itens) == 1
    assert "prontuarios" in itens[0]
    assert "servicos" in itens[0]


def test_listar_evolucao_zero_para_outro_paciente(db_conn):
    _seed_clinico(db_conn)
    assert svc.contar_evolucao(9999, None, None, None, db_conn) == 0
    assert svc.listar_evolucao(9999, None, None, None, 0, 10, db_conn) == []


def test_listar_galeria_paciente_anexa_servicos_por_imagem(db_conn):
    from app.repositories import atendimento as repo_atendimento

    paciente_id = _seed_clinico(db_conn)
    ag_id = db_conn.execute("SELECT id FROM agendamentos WHERE paciente_id = ?", (paciente_id,)).fetchone()[0]
    db_conn.execute("INSERT INTO servicos (codigo, descricao) VALUES ('CONS', 'Consulta')")
    db_conn.commit()
    repo_atendimento.adicionar_servico(ag_id, 1, 1, 100.0, db_conn)
    for nome in ("foto1.jpg", "foto2.jpg"):
        repo_atendimento.inserir_anexo(
            {
                "agendamento_id": ag_id,
                "criado_por": 1,
                "nome_arquivo_original": nome,
                "nome_arquivo_armazenado": f"stored-{nome}",
                "caminho_arquivo": f"/tmp/{nome}",
                "mime_type": "image/jpeg",
                "tamanho_bytes": 10,
            },
            db_conn,
        )
    db_conn.commit()
    assert svc.contar_galeria_paciente(paciente_id, None, None, None, db_conn) == 2
    itens = svc.listar_galeria_paciente(paciente_id, None, None, None, 0, 10, db_conn)
    assert len(itens) == 2
    assert all(item["servicos"] and item["servicos"][0]["descricao"] == "Consulta" for item in itens)


def test_contar_e_listar_agendamentos_paciente(db_conn):
    _seed_clinico(db_conn)
    assert svc.contar_agendamentos_paciente(1, db_conn) == 1
    rows = svc.listar_agendamentos_paciente(1, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["status"] == "concluido"


# ── pacientes.codigo ───────────────────────────────────────────────────────────


def test_criar_paciente_completo_com_codigo(db_conn):
    _seed_base(db_conn)
    pid = svc.criar_paciente_completo({**_DADOS_MINIMOS, "codigo": "COD-1"}, None, db_conn)
    row = db_conn.execute("SELECT codigo FROM pacientes WHERE id=?", (pid,)).fetchone()
    assert row["codigo"] == "COD-1"


def test_criar_paciente_completo_sem_codigo(db_conn):
    _seed_base(db_conn)
    pid = svc.criar_paciente_completo(_DADOS_MINIMOS, None, db_conn)
    row = db_conn.execute("SELECT codigo FROM pacientes WHERE id=?", (pid,)).fetchone()
    assert row["codigo"] is None


def test_criar_paciente_para_pessoa_com_codigo(db_conn):
    _seed_base(db_conn)
    pid = svc.criar_paciente_para_pessoa(2, None, db_conn, codigo="COD-2")
    row = db_conn.execute("SELECT codigo FROM pacientes WHERE id=?", (pid,)).fetchone()
    assert row["codigo"] == "COD-2"


def test_criar_paciente_para_pessoa_sem_codigo(db_conn):
    _seed_base(db_conn)
    pid = svc.criar_paciente_para_pessoa(2, None, db_conn)
    row = db_conn.execute("SELECT codigo FROM pacientes WHERE id=?", (pid,)).fetchone()
    assert row["codigo"] is None


def test_atualizar_dados_paciente_define_codigo(db_conn):
    _seed_base(db_conn)
    pid = svc.criar_paciente_completo(_DADOS_MINIMOS, None, db_conn)
    svc.atualizar_dados_paciente(pid, {**_DADOS_MINIMOS, "codigo": "NOVO"}, None, db_conn)
    row = db_conn.execute("SELECT codigo FROM pacientes WHERE id=?", (pid,)).fetchone()
    assert row["codigo"] == "NOVO"


def test_atualizar_dados_paciente_altera_codigo(db_conn):
    _seed_base(db_conn)
    pid = svc.criar_paciente_completo({**_DADOS_MINIMOS, "codigo": "ANTIGO"}, None, db_conn)
    svc.atualizar_dados_paciente(pid, {**_DADOS_MINIMOS, "codigo": "NOVO"}, None, db_conn)
    row = db_conn.execute("SELECT codigo FROM pacientes WHERE id=?", (pid,)).fetchone()
    assert row["codigo"] == "NOVO"


def test_atualizar_dados_paciente_limpa_codigo(db_conn):
    _seed_base(db_conn)
    pid = svc.criar_paciente_completo({**_DADOS_MINIMOS, "codigo": "ANTIGO"}, None, db_conn)
    svc.atualizar_dados_paciente(pid, {**_DADOS_MINIMOS, "codigo": ""}, None, db_conn)
    row = db_conn.execute("SELECT codigo FROM pacientes WHERE id=?", (pid,)).fetchone()
    assert row["codigo"] is None


# ── CPF duplicado (UNIQUE constraint) ───────────────────────────────────────

_CPF_EXISTENTE = "52998224725"


def test_criar_paciente_completo_cpf_duplicado_lanca_erro_e_reverte(db_conn):
    _seed_base(db_conn)
    svc.criar_paciente_completo({**_DADOS_MINIMOS, "cpf": _CPF_EXISTENTE}, None, db_conn)
    total_antes = db_conn.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0]
    with pytest.raises(ValueError, match="CPF já cadastrado"):
        svc.criar_paciente_completo(
            {"nome_completo": "Outra Pessoa", "data_nascimento": "1985-03-20", "sexo": "M", "cpf": _CPF_EXISTENTE},
            None,
            db_conn,
        )
    total_depois = db_conn.execute("SELECT COUNT(*) FROM pacientes").fetchone()[0]
    assert total_depois == total_antes


def test_atualizar_dados_paciente_cpf_duplicado_lanca_erro(db_conn):
    _seed_base(db_conn)
    pid1 = svc.criar_paciente_completo({**_DADOS_MINIMOS, "cpf": _CPF_EXISTENTE}, None, db_conn)
    pid2 = svc.criar_paciente_completo(
        {"nome_completo": "Carlos", "data_nascimento": "1985-03-20", "sexo": "M"}, None, db_conn
    )
    with pytest.raises(ValueError, match="CPF já cadastrado"):
        svc.atualizar_dados_paciente(
            pid2,
            {"nome_completo": "Carlos", "data_nascimento": "1985-03-20", "sexo": "M", "cpf": _CPF_EXISTENTE},
            None,
            db_conn,
        )
    assert pid1 != pid2


def test_criar_pessoa_standalone_cpf_duplicado_lanca_erro(db_conn):
    _seed_base(db_conn)
    svc.criar_pessoa_standalone({**_DADOS_MINIMOS, "cpf": _CPF_EXISTENTE}, db_conn)
    total_antes = db_conn.execute("SELECT COUNT(*) FROM pessoas").fetchone()[0]
    with pytest.raises(ValueError, match="CPF já cadastrado"):
        svc.criar_pessoa_standalone(
            {"nome_completo": "Outra Pessoa", "data_nascimento": "1985-03-20", "sexo": "M", "cpf": _CPF_EXISTENTE},
            db_conn,
        )
    total_depois = db_conn.execute("SELECT COUNT(*) FROM pessoas").fetchone()[0]
    assert total_depois == total_antes


def test_atualizar_pessoa_standalone_cpf_duplicado_lanca_erro(db_conn):
    _seed_base(db_conn)
    svc.criar_pessoa_standalone({**_DADOS_MINIMOS, "cpf": _CPF_EXISTENTE}, db_conn)
    outra_id = svc.criar_pessoa_standalone(
        {"nome_completo": "Carlos", "data_nascimento": "1985-03-20", "sexo": "M"}, db_conn
    )
    with pytest.raises(ValueError, match="CPF já cadastrado"):
        svc.atualizar_pessoa_standalone(
            outra_id,
            {"nome_completo": "Carlos", "data_nascimento": "1985-03-20", "sexo": "M", "cpf": _CPF_EXISTENTE},
            db_conn,
        )


# ── paciente_anexos (anexos diretos, sem agendamento) ─────────────────────────


def _upload(filename: str, content: bytes, mime: str) -> UploadFile:
    return UploadFile(file=io.BytesIO(content), filename=filename, headers=Headers({"content-type": mime}))


def _criar_paciente(db_conn) -> int:
    _seed_base(db_conn)
    return svc.criar_paciente_completo(_DADOS_MINIMOS, None, db_conn)


async def test_salvar_anexos_paciente_grava_arquivo_com_data_aquisicao_comum(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    pac_id = _criar_paciente(db_conn)
    arquivo = _upload("exame.pdf", b"%PDF-1.4 conteudo de teste", "application/pdf")
    inseridos = await svc.salvar_anexos_paciente(pac_id, 1, "2026-03-10", [arquivo], db_conn)
    assert len(inseridos) == 1
    assert inseridos[0]["data_aquisicao"] == "2026-03-10"
    assert inseridos[0]["caminho_preview"] is None
    assert Path(inseridos[0]["caminho_arquivo"]).exists()


async def test_salvar_anexos_paciente_multiplos_arquivos_mesma_data(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    pac_id = _criar_paciente(db_conn)
    arquivos = [
        _upload("exame1.pdf", b"%PDF-1.4 um", "application/pdf"),
        _upload("exame2.pdf", b"%PDF-1.4 dois", "application/pdf"),
    ]
    inseridos = await svc.salvar_anexos_paciente(pac_id, 1, "2026-03-10", arquivos, db_conn)
    assert len(inseridos) == 2
    assert all(a["data_aquisicao"] == "2026-03-10" for a in inseridos)


async def test_salvar_anexos_paciente_heic_gera_preview_valida_em_disco(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    pac_id = _criar_paciente(db_conn)
    heif_file = pillow_heif.from_pillow(Image.new("RGB", (10, 10), "blue"))
    buf = io.BytesIO()
    heif_file.save(buf, quality=80)
    arquivo = _upload("foto.heic", buf.getvalue(), "image/heic")
    inseridos = await svc.salvar_anexos_paciente(pac_id, 1, "2026-03-10", [arquivo], db_conn)
    caminho_preview = inseridos[0]["caminho_preview"]
    assert caminho_preview is not None
    assert Path(caminho_preview).exists()
    Image.open(caminho_preview).load()


async def test_salvar_anexos_paciente_mime_nao_permitido_rejeita(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    pac_id = _criar_paciente(db_conn)
    arquivo = _upload("virus.exe", b"MZ\x90\x00conteudo", "application/x-msdownload")
    with pytest.raises(ValueError, match="não permitido"):
        await svc.salvar_anexos_paciente(pac_id, 1, "2026-03-10", [arquivo], db_conn)


async def test_salvar_anexos_paciente_dcm_com_content_type_vazio_e_aceito(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    pac_id = _criar_paciente(db_conn)
    conteudo = b"0" * 128 + b"DICM" + b"conteudo dicom de teste"
    arquivo = _upload("exame.dcm", conteudo, "")
    inseridos = await svc.salvar_anexos_paciente(pac_id, 1, "2026-03-10", [arquivo], db_conn)
    assert inseridos[0]["mime_type"] == "application/dicom"


async def test_salvar_anexos_paciente_zip_com_content_type_alias_windows_e_aceito(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    pac_id = _criar_paciente(db_conn)
    conteudo = b"PK\x03\x04" + b"conteudo zip de teste"
    arquivo = _upload("pacote.zip", conteudo, "application/x-zip-compressed")
    inseridos = await svc.salvar_anexos_paciente(pac_id, 1, "2026-03-10", [arquivo], db_conn)
    assert inseridos[0]["mime_type"] == "application/zip"


async def test_salvar_anexos_paciente_zip_conteudo_forjado_e_rejeitado_mesmo_com_extensao_correta(
    db_conn, tmp_path, monkeypatch
):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    pac_id = _criar_paciente(db_conn)
    arquivo = _upload("pacote.zip", b"nao e um zip de verdade", "application/x-zip-compressed")
    with pytest.raises(ValueError, match="não corresponde ao tipo"):
        await svc.salvar_anexos_paciente(pac_id, 1, "2026-03-10", [arquivo], db_conn)


async def test_salvar_anexos_paciente_limite_20mb_respeitado(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    pac_id = _criar_paciente(db_conn)
    conteudo_grande = b"%PDF-1.4" + b"0" * (20 * 1024 * 1024 + 1)
    arquivo = _upload("grande.pdf", conteudo_grande, "application/pdf")
    with pytest.raises(ValueError, match="20 MB"):
        await svc.salvar_anexos_paciente(pac_id, 1, "2026-03-10", [arquivo], db_conn)


async def test_salvar_anexos_paciente_rollback_remove_arquivo_fisico(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    pac_id = _criar_paciente(db_conn)
    arquivo = _upload("exame.pdf", b"%PDF-1.4 conteudo", "application/pdf")

    def _inserir_quebrado(dados, conn):
        raise sqlite3.IntegrityError("forcado para teste")

    monkeypatch.setattr(svc.repo, "inserir_anexo_paciente", _inserir_quebrado)
    with pytest.raises(sqlite3.IntegrityError):
        await svc.salvar_anexos_paciente(pac_id, 1, "2026-03-10", [arquivo], db_conn)
    arquivos_gravados = list((tmp_path / str(pac_id)).glob("*")) if (tmp_path / str(pac_id)).exists() else []
    assert arquivos_gravados == []


def test_excluir_anexo_paciente_remove_registro_e_arquivos_fisicos(db_conn, tmp_path):
    pac_id = _criar_paciente(db_conn)
    arquivo = tmp_path / "doc.pdf"
    arquivo.write_bytes(b"conteudo")
    preview = tmp_path / "preview.webp"
    preview.write_bytes(b"webp")
    anexo_id = svc.repo.inserir_anexo_paciente(
        {
            "paciente_id": pac_id,
            "data_aquisicao": "2026-03-10",
            "criado_por": 1,
            "nome_arquivo_original": "doc.pdf",
            "nome_arquivo_armazenado": "stored-doc.pdf",
            "caminho_arquivo": str(arquivo),
            "mime_type": "image/tiff",
            "tamanho_bytes": 8,
            "caminho_preview": str(preview),
        },
        db_conn,
    )
    db_conn.commit()
    svc.excluir_anexo_paciente(pac_id, anexo_id, db_conn, ator_usuario_id=1)
    assert svc.repo.buscar_anexo_paciente_por_id(anexo_id, db_conn) is None
    assert not arquivo.exists()
    assert not preview.exists()


def test_excluir_anexo_paciente_inexistente_lanca_erro(db_conn):
    pac_id = _criar_paciente(db_conn)
    with pytest.raises(ValueError):
        svc.excluir_anexo_paciente(pac_id, 999999, db_conn)


def test_excluir_anexo_paciente_de_outro_paciente_lanca_erro(db_conn, tmp_path):
    pac_id = _criar_paciente(db_conn)
    outro_pac_id = svc.criar_paciente_completo({**_DADOS_MINIMOS, "nome_completo": "Outro"}, None, db_conn)
    arquivo = tmp_path / "doc.pdf"
    arquivo.write_bytes(b"conteudo")
    anexo_id = svc.repo.inserir_anexo_paciente(
        {
            "paciente_id": outro_pac_id,
            "data_aquisicao": "2026-03-10",
            "criado_por": 1,
            "nome_arquivo_original": "doc.pdf",
            "nome_arquivo_armazenado": "stored-doc.pdf",
            "caminho_arquivo": str(arquivo),
            "mime_type": "application/pdf",
            "tamanho_bytes": 8,
            "caminho_preview": None,
        },
        db_conn,
    )
    db_conn.commit()
    with pytest.raises(ValueError):
        svc.excluir_anexo_paciente(pac_id, anexo_id, db_conn)


def test_editar_data_aquisicao_paciente_atualiza_data(db_conn, tmp_path):
    pac_id = _criar_paciente(db_conn)
    arquivo = tmp_path / "doc.pdf"
    arquivo.write_bytes(b"conteudo")
    anexo_id = svc.repo.inserir_anexo_paciente(
        {
            "paciente_id": pac_id,
            "data_aquisicao": "2026-03-10",
            "criado_por": 1,
            "nome_arquivo_original": "doc.pdf",
            "nome_arquivo_armazenado": "stored-doc.pdf",
            "caminho_arquivo": str(arquivo),
            "mime_type": "application/pdf",
            "tamanho_bytes": 8,
            "caminho_preview": None,
        },
        db_conn,
    )
    db_conn.commit()
    svc.editar_data_aquisicao_paciente(pac_id, anexo_id, "2026-04-01", db_conn, ator_usuario_id=1)
    anexo = svc.repo.buscar_anexo_paciente_por_id(anexo_id, db_conn)
    assert anexo["data_aquisicao"] == "2026-04-01"


def test_editar_data_aquisicao_paciente_inexistente_lanca_erro(db_conn):
    pac_id = _criar_paciente(db_conn)
    with pytest.raises(ValueError):
        svc.editar_data_aquisicao_paciente(pac_id, 999999, "2026-04-01", db_conn)


def test_vincular_responsavel_confere_a_mesclagem_dentro_da_transacao(db_conn, monkeypatch):
    _seed_base(db_conn)
    pid = svc.criar_paciente_completo({**_DADOS_MINIMOS, "cpf": "52998224725"}, None, db_conn)
    fica = db_conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    db_conn.commit()
    sql = "UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = 2"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_paciente_por_id", db_conn, sql, (fica,))
    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.vincular_responsavel(pid, 2, "mae", db_conn)
    total = db_conn.execute("SELECT COUNT(*) FROM paciente_responsaveis WHERE paciente_id = ?", (pid,)).fetchone()[0]
    assert total == 0


def _paciente_com_destino(db) -> tuple[int, int]:
    pid = _criar_paciente(db)
    pessoa = db.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    fica = db.execute("INSERT INTO pacientes (pessoa_id) VALUES (?)", (pessoa,)).lastrowid
    db.commit()
    return pid, fica


def _anexo_do_paciente(db, pac_id: int) -> int:
    anexo_id = svc.repo.inserir_anexo_paciente(
        {
            "paciente_id": pac_id,
            "data_aquisicao": "2026-03-10",
            "criado_por": 1,
            "nome_arquivo_original": "doc.pdf",
            "nome_arquivo_armazenado": "stored-doc.pdf",
            "caminho_arquivo": "nao_existe.pdf",
            "mime_type": "application/pdf",
            "tamanho_bytes": 8,
            "caminho_preview": None,
        },
        db,
    )
    db.commit()
    return anexo_id


def test_atualizar_dados_paciente_confere_a_mesclagem_dentro_da_transacao(db_conn, monkeypatch):
    pid, fica = _paciente_com_destino(db_conn)
    nome_antes = svc.repo.buscar_paciente_por_id(pid, db_conn)["nome_completo"]
    sql = "UPDATE pacientes SET mesclado_em_id = ? WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_paciente_por_id", db_conn, sql, (fica, pid))
    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.atualizar_dados_paciente(pid, {**_DADOS_MINIMOS, "nome_completo": "Outro Nome"}, None, db_conn)
    assert svc.repo.buscar_paciente_por_id(pid, db_conn)["nome_completo"] == nome_antes


def test_reativar_paciente_confere_o_status_dentro_da_transacao(db_conn, monkeypatch):
    pid = _criar_paciente(db_conn)
    svc.desativar_paciente(pid, db_conn)
    sql = "UPDATE pacientes SET ativo = 1 WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_paciente_por_id", db_conn, sql, (pid,))
    with pytest.raises(ValueError, match="já está ativo"):
        svc.reativar_paciente(pid, db_conn)


def test_remover_responsavel_confere_o_vinculo_dentro_da_transacao(db_conn, monkeypatch):
    pid = _criar_paciente(db_conn)
    svc.vincular_responsavel(pid, 2, "mae", db_conn)
    rel_id = svc.repo.listar_responsaveis(pid, db_conn)[0]["id"]
    sql = "UPDATE paciente_responsaveis SET ativo = 0 WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "listar_responsaveis", db_conn, sql, (rel_id,))
    with pytest.raises(ValueError, match="Responsável não encontrado"):
        svc.remover_responsavel(pid, rel_id, db_conn)


def test_excluir_anexo_paciente_confere_o_anexo_dentro_da_transacao(db_conn, monkeypatch):
    pac_id = _criar_paciente(db_conn)
    anexo_id = _anexo_do_paciente(db_conn, pac_id)
    sql = "DELETE FROM paciente_anexos WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_anexo_paciente_por_id", db_conn, sql, (anexo_id,))
    with pytest.raises(ValueError, match="Anexo não encontrado"):
        svc.excluir_anexo_paciente(pac_id, anexo_id, db_conn)


def test_editar_data_aquisicao_confere_o_anexo_dentro_da_transacao(db_conn, monkeypatch):
    pac_id = _criar_paciente(db_conn)
    anexo_id = _anexo_do_paciente(db_conn, pac_id)
    sql = "DELETE FROM paciente_anexos WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_anexo_paciente_por_id", db_conn, sql, (anexo_id,))
    with pytest.raises(ValueError, match="Anexo não encontrado"):
        svc.editar_data_aquisicao_paciente(pac_id, anexo_id, "2026-04-01", db_conn)


def test_criar_paciente_para_pessoa_confere_a_mesclagem_dentro_da_transacao(db_conn, monkeypatch):
    _seed_base(db_conn)
    fica = db_conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    db_conn.commit()
    sql = "UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = 2"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_pessoa_por_id", db_conn, sql, (fica,))
    with pytest.raises(ValueError, match="foi mesclado com outro"):
        svc.criar_paciente_para_pessoa(2, None, db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM pacientes WHERE pessoa_id = 2").fetchone()[0] == 0


def test_criar_paciente_para_pessoa_confere_o_paciente_dentro_da_transacao(db_conn, monkeypatch):
    _seed_base(db_conn)
    sql = "INSERT INTO pacientes (pessoa_id) VALUES (?)"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_paciente_por_pessoa_id", db_conn, sql, (2,))
    with pytest.raises(ValueError, match="já possui cadastro de paciente"):
        svc.criar_paciente_para_pessoa(2, None, db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM pacientes WHERE pessoa_id = 2").fetchone()[0] == 1


# ── item 1.30: anexo conferido dentro da transação e miniatura apagada no rollback ──


def _heic() -> bytes:
    heif_file = pillow_heif.from_pillow(Image.new("RGB", (10, 10), "blue"))
    buf = io.BytesIO()
    heif_file.save(buf, quality=80)
    return buf.getvalue()


async def test_salvar_anexos_paciente_recusa_paciente_mesclado_durante_a_gravacao(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    pac_id = _criar_paciente(db_conn)
    destino = svc.criar_paciente_completo({**_DADOS_MINIMOS, "nome_completo": "Outra Pessoa"}, None, db_conn)
    sql = "UPDATE pacientes SET mesclado_em_id = ? WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.arquivos_util, "salvar_bytes", db_conn, sql, (destino, pac_id))
    arquivos = [_upload("foto.heic", _heic(), "image/heic")]

    with pytest.raises(ValueError, match="O cadastro escolhido foi mesclado com outro."):
        await svc.salvar_anexos_paciente(pac_id, 1, "2026-03-10", arquivos, db_conn)

    assert db_conn.execute("SELECT COUNT(*) FROM paciente_anexos").fetchone()[0] == 0
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


async def test_salvar_anexos_paciente_rollback_apaga_tambem_a_miniatura(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    pac_id = _criar_paciente(db_conn)

    def inserir_com_falha(dados, conn):
        raise RuntimeError("falha simulada")

    monkeypatch.setattr(svc.repo, "inserir_anexo_paciente", inserir_com_falha)
    arquivos = [_upload("foto.heic", _heic(), "image/heic")]

    with pytest.raises(RuntimeError):
        await svc.salvar_anexos_paciente(pac_id, 1, "2026-03-10", arquivos, db_conn)

    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


# Item 1.117 do painel Achados de Uso: sexo e estado fora da lista dão a mensagem certa, não a do CPF.


def test_criar_paciente_sexo_fora_da_lista_mensagem_certa(db_conn):
    _seed_base(db_conn)
    with pytest.raises(ValueError, match="Sexo inválido"):
        svc.criar_paciente_completo({**_DADOS_MINIMOS, "sexo": "Z"}, None, db_conn)


def test_criar_paciente_estado_fora_da_lista_mensagem_certa(db_conn):
    _seed_base(db_conn)
    with pytest.raises(ValueError, match="Estado inválido: XX"):
        svc.criar_paciente_completo({**_DADOS_MINIMOS, "estado": "XX"}, None, db_conn)


def test_atualizar_paciente_sexo_fora_da_lista_mensagem_certa(db_conn):
    _seed_base(db_conn)
    pac_id = svc.criar_paciente_completo(dict(_DADOS_MINIMOS), None, db_conn)
    with pytest.raises(ValueError, match="Sexo inválido"):
        svc.atualizar_dados_paciente(pac_id, {**_DADOS_MINIMOS, "sexo": "Z"}, None, db_conn)


def test_atualizar_paciente_estado_fora_da_lista_mensagem_certa(db_conn):
    _seed_base(db_conn)
    pac_id = svc.criar_paciente_completo(dict(_DADOS_MINIMOS), None, db_conn)
    with pytest.raises(ValueError, match="Estado inválido: XX"):
        svc.atualizar_dados_paciente(pac_id, {**_DADOS_MINIMOS, "estado": "XX"}, None, db_conn)


def test_criar_pessoa_avulsa_estado_fora_da_lista_mensagem_certa(db_conn):
    _seed_base(db_conn)
    with pytest.raises(ValueError, match="Estado inválido: XX"):
        svc.criar_pessoa_standalone({**_DADOS_MINIMOS, "estado": "XX"}, db_conn)


def test_atualizar_pessoa_avulsa_estado_fora_da_lista_mensagem_certa(db_conn):
    _seed_base(db_conn)
    pessoa_id = svc.criar_pessoa_standalone(dict(_DADOS_MINIMOS), db_conn)
    with pytest.raises(ValueError, match="Estado inválido: XX"):
        svc.atualizar_pessoa_standalone(pessoa_id, {**_DADOS_MINIMOS, "estado": "XX"}, db_conn)


def test_estado_da_lista_segue_aceito(db_conn):
    _seed_base(db_conn)
    pac_id = svc.criar_paciente_completo({**_DADOS_MINIMOS, "estado": "SP"}, None, db_conn)
    pessoa_id = db_conn.execute("SELECT pessoa_id FROM pacientes WHERE id = ?", (pac_id,)).fetchone()[0]
    assert db_conn.execute("SELECT estado FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone()[0] == "SP"


# Item 1.121 do painel Achados de Uso: o responsável principal só muda para um responsável ativo do paciente.


def _paciente_com_dois_responsaveis(conn):
    _seed_base(conn)
    cur = conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Outro Responsavel', '44455566677', 'o@o.com')"
    )
    conn.commit()
    pid = svc.criar_paciente_completo({**_DADOS_MINIMOS, "cpf": "52998224725"}, None, conn)
    rel_principal = svc.vincular_responsavel(pid, 2, "mae", conn)
    rel_outro = svc.vincular_responsavel(pid, cur.lastrowid, "pai", conn)
    return pid, rel_principal, rel_outro


def _responsaveis_gravados(conn):
    return [tuple(r) for r in conn.execute("SELECT id, principal, ativo FROM paciente_responsaveis ORDER BY id")]


def _auditoria_de_troca(conn):
    return conn.execute(
        "SELECT entidade_id, dados_antes, dados_depois FROM log_auditoria"
        " WHERE entidade = 'paciente_responsaveis' AND acao = 'UPDATE' ORDER BY id"
    ).fetchall()


def test_definir_principal_com_responsavel_de_outro_paciente_recusa_sem_gravar(db_conn):
    pid, _rel_principal, _rel_outro = _paciente_com_dois_responsaveis(db_conn)
    outro_pid = svc.criar_paciente_completo(
        {"nome_completo": "Bruno Costa", "data_nascimento": "1979-08-20", "sexo": "M"}, None, db_conn
    )
    rel_alheio = svc.vincular_responsavel(outro_pid, 2, "pai", db_conn)
    antes = _responsaveis_gravados(db_conn)
    mudancas = db_conn.total_changes
    with pytest.raises(ValueError, match="Responsável não encontrado neste paciente"):
        svc.definir_responsavel_principal(pid, rel_alheio, db_conn)
    assert db_conn.total_changes == mudancas
    assert _responsaveis_gravados(db_conn) == antes


def test_definir_principal_com_responsavel_removido_mantem_o_principal(db_conn):
    pid, rel_principal, rel_outro = _paciente_com_dois_responsaveis(db_conn)
    svc.remover_responsavel(pid, rel_outro, db_conn)
    with pytest.raises(ValueError, match="Responsável não encontrado neste paciente"):
        svc.definir_responsavel_principal(pid, rel_outro, db_conn)
    assert _responsaveis_gravados(db_conn) == [(rel_principal, 1, 1), (rel_outro, 0, 0)]
    assert _auditoria_de_troca(db_conn) == []


def test_definir_principal_troca_o_principal_e_registra_a_auditoria(db_conn):
    pid, rel_principal, rel_outro = _paciente_com_dois_responsaveis(db_conn)
    svc.definir_responsavel_principal(pid, rel_outro, db_conn)
    assert _responsaveis_gravados(db_conn) == [(rel_principal, 0, 1), (rel_outro, 1, 1)]
    assert [tuple(r) for r in _auditoria_de_troca(db_conn)] == [(rel_outro, '{"principal": 0}', '{"principal": 1}')]


# Item 1.122 do painel Achados de Uso: a data de aquisição é conferida antes de gravar.


async def test_salvar_anexos_paciente_recusa_data_de_aquisicao_invalida(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    pac_id = _criar_paciente(db_conn)
    arquivo = _upload("exame.pdf", b"%PDF-1.4 conteudo de teste", "application/pdf")
    with pytest.raises(ValueError, match="Data inválida no campo data de aquisição"):
        await svc.salvar_anexos_paciente(pac_id, 1, "2026-02-30", [arquivo], db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM paciente_anexos").fetchone()[0] == 0
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]


def test_editar_data_aquisicao_paciente_recusa_data_invalida(db_conn):
    pac_id = _criar_paciente(db_conn)
    anexo_id = _anexo_do_paciente(db_conn, pac_id)
    with pytest.raises(ValueError, match="Data inválida no campo data de aquisição"):
        svc.editar_data_aquisicao_paciente(pac_id, anexo_id, "2026-13-45", db_conn, ator_usuario_id=1)
    assert svc.repo.buscar_anexo_paciente_por_id(anexo_id, db_conn)["data_aquisicao"] == "2026-03-10"


# ── item 19.118: com o banco ocupado, o arquivo gravado antes da transação não fica no disco ──


async def test_salvar_anexos_paciente_com_o_banco_ocupado_nao_deixa_arquivo_no_disco(db_conn, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "_pasta_anexos", lambda: tmp_path)
    pac_id = _criar_paciente(db_conn)
    arquivos = [_upload("foto.heic", _heic(), "image/heic")]

    with pytest.raises(sqlite3.OperationalError, match="database is locked"):
        await svc.salvar_anexos_paciente(pac_id, 1, "2026-03-10", arquivos, banco_ocupado_na_gravacao(db_conn))

    assert db_conn.execute("SELECT COUNT(*) FROM paciente_anexos").fetchone()[0] == 0
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []
