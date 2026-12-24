from app.repositories import atendimento as repo


def _seed(conn):
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Clinico', '00000000000', 'c@c.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'c@c.com', 'h')")
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Paciente', '11111111111', 'p@p.com')")
    conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (2)")
    conn.execute("INSERT INTO servicos (codigo, descricao) VALUES ('CONS', 'Consulta')")
    conn.execute(
        """
        INSERT INTO usuario_horarios (usuario_id, dia_semana, hora_inicio, hora_fim, duracao_padrao_minutos)
        VALUES (1,1,'08:00','18:00',30),(1,2,'08:00','18:00',30),(1,3,'08:00','18:00',30),
               (1,4,'08:00','18:00',30),(1,5,'08:00','18:00',30),(1,6,'08:00','18:00',30),(1,7,'08:00','18:00',30)
        """
    )
    conn.commit()


def _criar_ag(conn, inicio="2026-12-01T10:00", fim="2026-12-01T10:30", paciente_id=1, status=None):
    ag_id = repo.criar_agendamento(
        {
            "usuario_id": 1,
            "paciente_id": paciente_id,
            "tipo": "atendimento",
            "data_hora_inicio": inicio,
            "data_hora_fim": fim,
            "observacoes": None,
        },
        conn,
    )
    if status:
        repo.atualizar_status(ag_id, status, conn)
    conn.commit()
    return ag_id


# ── criar_agendamento ─────────────────────────────────────────────────────────


def test_criar_agendamento_retorna_id(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn)
    assert isinstance(ag_id, int) and ag_id > 0


def test_buscar_agendamento_por_id_retorna_campos_join(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn)
    ag = repo.buscar_agendamento_por_id(ag_id, db_conn)
    assert ag is not None
    assert ag["paciente_nome"] == "Paciente"
    assert "data_hora_inicio" in ag.keys()


def test_buscar_agendamento_inexistente_retorna_none(db_conn):
    _seed(db_conn)
    assert repo.buscar_agendamento_por_id(99999, db_conn) is None


def test_buscar_agendamento_por_id_retorna_paciente_codigo(db_conn):
    _seed(db_conn)
    db_conn.execute("UPDATE pacientes SET codigo = 'PAC-42' WHERE id = 1")
    db_conn.commit()
    ag_id = _criar_ag(db_conn)
    ag = repo.buscar_agendamento_por_id(ag_id, db_conn)
    assert ag["paciente_codigo"] == "PAC-42"


def test_buscar_agendamento_por_id_retorna_profissional_sem_identidade(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn)
    ag = repo.buscar_agendamento_por_id(ag_id, db_conn)
    assert ag["profissional_nome"] == "Clinico"
    assert ag["profissional_identidade"] is None


def test_buscar_agendamento_por_id_retorna_profissional_com_identidade(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (1, 'CRM-999')")
    db_conn.commit()
    ag_id = _criar_ag(db_conn)
    ag = repo.buscar_agendamento_por_id(ag_id, db_conn)
    assert ag["profissional_identidade"] == "CRM-999"


def test_buscar_agendamento_por_id_paciente_codigo_none_sem_paciente(db_conn):
    _seed(db_conn)
    ag_id = repo.criar_agendamento(
        {
            "usuario_id": 1,
            "paciente_id": None,
            "tipo": "compromisso",
            "data_hora_inicio": "2026-12-01T10:00",
            "data_hora_fim": "2026-12-01T10:30",
            "observacoes": "compromisso sem paciente",
        },
        db_conn,
    )
    db_conn.commit()
    ag = repo.buscar_agendamento_por_id(ag_id, db_conn)
    assert ag["paciente_codigo"] is None


# ── listar_agendamentos ───────────────────────────────────────────────────────


def test_listar_agendamentos_retorna_apenas_no_intervalo(db_conn):
    _seed(db_conn)
    _criar_ag(db_conn, inicio="2026-12-01T10:00", fim="2026-12-01T10:30")
    _criar_ag(db_conn, inicio="2026-12-05T09:00", fim="2026-12-05T09:30")
    resultado = repo.listar_agendamentos(1, "2026-12-01T00:00", "2026-12-01T23:59", db_conn)
    assert len(resultado) == 1
    assert resultado[0]["data_hora_inicio"].startswith("2026-12-01")


# ── verificar_conflito_usuario ────────────────────────────────────────────────


def test_conflito_usuario_detectado(db_conn):
    _seed(db_conn)
    _criar_ag(db_conn, inicio="2026-12-01T10:00", fim="2026-12-01T10:30")
    conflito = repo.verificar_conflito_usuario(1, "2026-12-01T10:00", "2026-12-01T10:30", None, db_conn)
    assert conflito is True


def test_conflito_usuario_nao_detectado_horario_diferente(db_conn):
    _seed(db_conn)
    _criar_ag(db_conn, inicio="2026-12-01T10:00", fim="2026-12-01T10:30")
    conflito = repo.verificar_conflito_usuario(1, "2026-12-01T11:00", "2026-12-01T11:30", None, db_conn)
    assert conflito is False


def test_conflito_usuario_ignorado_para_status_cancelado(db_conn):
    _seed(db_conn)
    _criar_ag(db_conn, inicio="2026-12-01T10:00", fim="2026-12-01T10:30", status="cancelado")
    conflito = repo.verificar_conflito_usuario(1, "2026-12-01T10:00", "2026-12-01T10:30", None, db_conn)
    assert conflito is False


def test_conflito_usuario_excluir_id_proprio_agendamento(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn, inicio="2026-12-01T10:00", fim="2026-12-01T10:30")
    conflito = repo.verificar_conflito_usuario(1, "2026-12-01T10:00", "2026-12-01T10:30", ag_id, db_conn)
    assert conflito is False


# ── verificar_conflito_paciente ───────────────────────────────────────────────


def test_conflito_paciente_detectado(db_conn):
    _seed(db_conn)
    _criar_ag(db_conn, inicio="2026-12-01T10:00", fim="2026-12-01T10:30", paciente_id=1)
    conflito = repo.verificar_conflito_paciente(1, "2026-12-01T10:00", "2026-12-01T10:30", None, db_conn)
    assert conflito is True


def test_conflito_paciente_nao_detectado_tipo_compromisso(db_conn):
    """Agendamentos do tipo 'compromisso' (sem paciente) não geram conflito de paciente."""
    _seed(db_conn)
    repo.criar_agendamento(
        {
            "usuario_id": 1,
            "paciente_id": None,
            "tipo": "compromisso",
            "data_hora_inicio": "2026-12-01T10:00",
            "data_hora_fim": "2026-12-01T10:30",
            "observacoes": None,
        },
        db_conn,
    )
    db_conn.commit()
    # paciente_id=1 — o compromisso não tem paciente_id, logo não gera conflito de paciente
    conflito = repo.verificar_conflito_paciente(1, "2026-12-01T10:00", "2026-12-01T10:30", None, db_conn)
    assert conflito is False


# ── atualizar_status ──────────────────────────────────────────────────────────


def test_atualizar_status_persiste(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn)
    repo.atualizar_status(ag_id, "confirmado", db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT status FROM agendamentos WHERE id=?", (ag_id,)).fetchone()
    assert row["status"] == "confirmado"


def test_atualizar_status_nao_afeta_outros_agendamentos(db_conn):
    _seed(db_conn)
    ag1 = _criar_ag(db_conn, inicio="2026-12-01T10:00", fim="2026-12-01T10:30")
    ag2 = _criar_ag(db_conn, inicio="2026-12-01T11:00", fim="2026-12-01T11:30")
    repo.atualizar_status(ag1, "cancelado", db_conn)
    db_conn.commit()
    row2 = db_conn.execute("SELECT status FROM agendamentos WHERE id=?", (ag2,)).fetchone()
    assert row2["status"] == "agendado"


# ── slots_disponiveis ─────────────────────────────────────────────────────────
# Cálculo de slots foi movido para app.services.atendimento.calcular_slots_disponiveis


def test_slots_disponiveis_retorna_lista(db_conn):
    from app.services import atendimento as svc

    _seed(db_conn)
    # Segunda-feira: 2026-12-07
    slots = svc.calcular_slots_disponiveis(1, "2026-12-07", 30, db_conn)
    assert isinstance(slots, list)
    assert len(slots) > 0


def test_slots_disponiveis_slot_ocupado_marcado(db_conn):
    from app.services import atendimento as svc

    _seed(db_conn)
    _criar_ag(db_conn, inicio="2026-12-07T10:00", fim="2026-12-07T10:30")
    slots = svc.calcular_slots_disponiveis(1, "2026-12-07", 30, db_conn)
    slot_10h = next((s for s in slots if s["hora_inicio"] == "10:00"), None)
    assert slot_10h is not None
    assert slot_10h["livre"] is False


def test_slots_disponiveis_sem_horario_retorna_vazio(db_conn):
    from app.services import atendimento as svc

    _seed(db_conn)
    # usuario_id=2 não tem horários cadastrados
    slots = svc.calcular_slots_disponiveis(2, "2026-12-07", 30, db_conn)
    assert slots == []


# ── serviços do agendamento ───────────────────────────────────────────────────


def test_adicionar_e_listar_servico_agendamento(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn)
    repo.adicionar_servico(ag_id, 1, 1, 150.0, db_conn)
    db_conn.commit()
    servicos = repo.listar_servicos_agendamento(ag_id, db_conn)
    assert len(servicos) == 1
    assert servicos[0]["valor_unitario"] == 150.0


def test_remover_todos_servicos(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn)
    repo.adicionar_servico(ag_id, 1, 1, 150.0, db_conn)
    repo.adicionar_servico(ag_id, 1, 2, 200.0, db_conn)
    db_conn.commit()
    repo.remover_todos_servicos(ag_id, db_conn)
    db_conn.commit()


# ── contar_galeria_por_paciente / listar_galeria_por_paciente ─────────────────


def _inserir_anexo(conn, agendamento_id, nome="arquivo.pdf", mime="application/pdf"):
    return repo.inserir_anexo(
        {
            "agendamento_id": agendamento_id,
            "criado_por": 1,
            "nome_arquivo_original": nome,
            "nome_arquivo_armazenado": f"stored-{nome}",
            "caminho_arquivo": f"/tmp/{nome}",
            "mime_type": mime,
            "tamanho_bytes": 1024,
        },
        conn,
    )


def test_contar_e_listar_galeria_por_paciente_filtra_mime(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn, status="concluido")
    _inserir_anexo(db_conn, ag_id, "foto.jpg", mime="image/jpeg")
    _inserir_anexo(db_conn, ag_id, "laudo.pdf", mime="application/pdf")
    _inserir_anexo(db_conn, ag_id, "planilha.csv", mime="text/csv")
    db_conn.commit()
    assert repo.contar_galeria_por_paciente(1, None, None, None, db_conn) == 2
    rows = repo.listar_galeria_por_paciente(1, None, None, None, 0, 10, db_conn)
    assert sorted(r["nome_arquivo_original"] for r in rows) == ["foto.jpg", "laudo.pdf"]
    assert repo.contar_servicos(ag_id, db_conn) == 0


def test_listar_galeria_por_paciente_exclui_status_nao_concluido(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn, status="agendado")
    _inserir_anexo(db_conn, ag_id, "foto.jpg", mime="image/jpeg")
    _inserir_anexo(db_conn, ag_id, "laudo.pdf", mime="application/pdf")
    db_conn.commit()
    assert repo.contar_galeria_por_paciente(1, None, None, None, db_conn) == 0
    assert repo.listar_galeria_por_paciente(1, None, None, None, 0, 10, db_conn) == []


def test_listar_galeria_por_paciente_busca_por_nome_profissional(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn, status="concluido")
    _inserir_anexo(db_conn, ag_id, "foto.jpg", mime="image/jpeg")
    db_conn.commit()
    rows = repo.listar_galeria_por_paciente(1, "CLÍNICO", None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert repo.contar_galeria_por_paciente(1, "CLÍNICO", None, None, db_conn) == 1


def test_listar_galeria_por_paciente_busca_por_identidade_profissional(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (1, 'CRM-12345')")
    db_conn.commit()
    ag_id = _criar_ag(db_conn, status="concluido")
    _inserir_anexo(db_conn, ag_id, "foto.jpg", mime="image/jpeg")
    db_conn.commit()
    rows = repo.listar_galeria_por_paciente(1, "12345", None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert repo.listar_galeria_por_paciente(1, "99999", None, None, 0, 10, db_conn) == []


def test_listar_galeria_por_paciente_filtra_por_data(db_conn):
    _seed(db_conn)
    ag1 = _criar_ag(db_conn, inicio="2026-12-01T10:00", fim="2026-12-01T10:30", status="concluido")
    ag2 = _criar_ag(db_conn, inicio="2026-12-10T10:00", fim="2026-12-10T10:30", status="concluido")
    _inserir_anexo(db_conn, ag1, "foto1.jpg", mime="image/jpeg")
    _inserir_anexo(db_conn, ag2, "foto2.jpg", mime="image/jpeg")
    db_conn.commit()
    rows = repo.listar_galeria_por_paciente(1, None, "2026-12-01", "2026-12-05", 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["nome_arquivo_original"] == "foto1.jpg"
    assert repo.contar_galeria_por_paciente(1, None, "2026-12-08", None, db_conn) == 1


# ── contar_arquivos_por_paciente / listar_arquivos_por_paciente ───────────────


def test_listar_arquivos_por_paciente_exclui_status_nao_concluido(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn, status="agendado")
    _inserir_anexo(db_conn, ag_id, "doc.pdf", mime="application/pdf")
    db_conn.commit()
    assert repo.contar_arquivos_por_paciente(1, None, None, None, db_conn) == 0
    assert repo.listar_arquivos_por_paciente(1, None, None, None, 0, 10, db_conn) == []


def test_listar_arquivos_por_paciente_nao_filtra_por_mime_type(db_conn):
    """Diferença deliberada em relação à Galeria: Arquivos lista todos os tipos de anexo."""
    _seed(db_conn)
    ag_id = _criar_ag(db_conn, status="concluido")
    _inserir_anexo(db_conn, ag_id, "foto.jpg", mime="image/jpeg")
    _inserir_anexo(db_conn, ag_id, "laudo.pdf", mime="application/pdf")
    db_conn.commit()
    assert repo.contar_arquivos_por_paciente(1, None, None, None, db_conn) == 2
    rows = repo.listar_arquivos_por_paciente(1, None, None, None, 0, 10, db_conn)
    assert len(rows) == 2


def test_listar_arquivos_por_paciente_busca_por_nome_profissional(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn, status="concluido")
    _inserir_anexo(db_conn, ag_id, "doc.pdf", mime="application/pdf")
    db_conn.commit()
    rows = repo.listar_arquivos_por_paciente(1, "CLÍNICO", None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert repo.contar_arquivos_por_paciente(1, "CLÍNICO", None, None, db_conn) == 1
    assert rows[0]["profissional_nome"] == "Clinico"


def test_listar_arquivos_por_paciente_busca_por_identidade_profissional(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO profissional (usuario_id, identidade) VALUES (1, 'CRM-12345')")
    db_conn.commit()
    ag_id = _criar_ag(db_conn, status="concluido")
    _inserir_anexo(db_conn, ag_id, "doc.pdf", mime="application/pdf")
    db_conn.commit()
    rows = repo.listar_arquivos_por_paciente(1, "12345", None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert repo.listar_arquivos_por_paciente(1, "99999", None, None, 0, 10, db_conn) == []


def test_listar_arquivos_por_paciente_filtra_por_data(db_conn):
    _seed(db_conn)
    ag1 = _criar_ag(db_conn, inicio="2026-12-01T10:00", fim="2026-12-01T10:30", status="concluido")
    ag2 = _criar_ag(db_conn, inicio="2026-12-10T10:00", fim="2026-12-10T10:30", status="concluido")
    _inserir_anexo(db_conn, ag1, "doc1.pdf", mime="application/pdf")
    _inserir_anexo(db_conn, ag2, "doc2.pdf", mime="application/pdf")
    db_conn.commit()
    rows = repo.listar_arquivos_por_paciente(1, None, "2026-12-01", "2026-12-05", 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["nome_arquivo_original"] == "doc1.pdf"
    assert repo.contar_arquivos_por_paciente(1, None, "2026-12-08", None, db_conn) == 1


# ── UNION ALL com paciente_anexos (D2/D3) ─────────────────────────────────────


def _inserir_anexo_paciente(
    conn, paciente_id, data_aquisicao="2026-12-01", nome="direto.pdf", mime="application/pdf", criado_por=None
):
    from app.repositories import pessoas as repo_pessoas

    return repo_pessoas.inserir_anexo_paciente(
        {
            "paciente_id": paciente_id,
            "data_aquisicao": data_aquisicao,
            "criado_por": criado_por,
            "nome_arquivo_original": nome,
            "nome_arquivo_armazenado": f"stored-{nome}",
            "caminho_arquivo": f"/tmp/{nome}",
            "mime_type": mime,
            "tamanho_bytes": 1024,
        },
        conn,
    )


def test_listar_arquivos_por_paciente_inclui_anexo_direto_sem_agendamento(db_conn):
    _seed(db_conn)
    _inserir_anexo_paciente(db_conn, 1)
    db_conn.commit()
    assert repo.contar_arquivos_por_paciente(1, None, None, None, db_conn) == 1
    rows = repo.listar_arquivos_por_paciente(1, None, None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["origem"] == "paciente"
    assert rows[0]["nome_arquivo_original"] == "direto.pdf"


def test_listar_arquivos_por_paciente_ignora_status_no_ramo_direto(db_conn):
    """Anexo direto sempre aparece, mesmo sem nenhum agendamento concluído do paciente (D3)."""
    _seed(db_conn)
    _criar_ag(db_conn, status="agendado")
    _inserir_anexo_paciente(db_conn, 1)
    db_conn.commit()
    assert repo.contar_arquivos_por_paciente(1, None, None, None, db_conn) == 1
    rows = repo.listar_arquivos_por_paciente(1, None, None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["origem"] == "paciente"


def test_listar_arquivos_por_paciente_une_as_duas_origens_ordenado_por_data(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn, inicio="2026-12-01T10:00", fim="2026-12-01T10:30", status="concluido")
    _inserir_anexo(db_conn, ag_id, "agendamento.pdf")
    _inserir_anexo_paciente(db_conn, 1, data_aquisicao="2026-12-15")
    db_conn.commit()
    rows = repo.listar_arquivos_por_paciente(1, None, None, None, 0, 10, db_conn)
    assert len(rows) == 2
    assert rows[0]["origem"] == "paciente"
    assert rows[0]["nome_arquivo_original"] == "direto.pdf"
    assert rows[1]["origem"] == "agendamento"
    assert rows[1]["nome_arquivo_original"] == "agendamento.pdf"
    assert repo.contar_arquivos_por_paciente(1, None, None, None, db_conn) == 2


def test_listar_arquivos_por_paciente_paginacao_sobre_total_unido(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn, status="concluido")
    _inserir_anexo(db_conn, ag_id, "agendamento.pdf")
    _inserir_anexo_paciente(db_conn, 1, data_aquisicao="2026-12-15")
    db_conn.commit()
    primeira = repo.listar_arquivos_por_paciente(1, None, None, None, 0, 1, db_conn)
    segunda = repo.listar_arquivos_por_paciente(1, None, None, None, 1, 1, db_conn)
    assert len(primeira) == 1
    assert len(segunda) == 1
    assert primeira[0]["id"] != segunda[0]["id"] or primeira[0]["origem"] != segunda[0]["origem"]


def test_listar_arquivos_por_paciente_busca_por_nome_de_quem_fez_upload(db_conn):
    _seed(db_conn)
    db_conn.execute(
        "INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Recepcao Uploader', '99988877766', 'r@r.com')"
    )
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (3, 'r@r.com', 'h')")
    db_conn.commit()
    uploader_id = db_conn.execute("SELECT id FROM usuarios WHERE pessoa_id = 3").fetchone()[0]
    _inserir_anexo_paciente(db_conn, 1, criado_por=uploader_id)
    db_conn.commit()
    rows = repo.listar_arquivos_por_paciente(1, "Recepcao", None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["profissional_nome"] == "Recepcao Uploader"
    assert repo.listar_arquivos_por_paciente(1, "Ninguem", None, None, 0, 10, db_conn) == []


def test_listar_arquivos_por_paciente_filtra_por_data_no_ramo_direto(db_conn):
    _seed(db_conn)
    _inserir_anexo_paciente(db_conn, 1, data_aquisicao="2026-12-01")
    _inserir_anexo_paciente(db_conn, 1, data_aquisicao="2026-12-10", nome="direto2.pdf")
    db_conn.commit()
    rows = repo.listar_arquivos_por_paciente(1, None, "2026-12-01", "2026-12-05", 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["nome_arquivo_original"] == "direto.pdf"


def test_listar_galeria_por_paciente_inclui_anexo_direto_com_mime_imagem_ou_pdf(db_conn):
    _seed(db_conn)
    _inserir_anexo_paciente(db_conn, 1, nome="foto.jpg", mime="image/jpeg")
    _inserir_anexo_paciente(db_conn, 1, nome="laudo.pdf", mime="application/pdf")
    _inserir_anexo_paciente(db_conn, 1, nome="planilha.csv", mime="text/csv")
    db_conn.commit()
    assert repo.contar_galeria_por_paciente(1, None, None, None, db_conn) == 2
    rows = repo.listar_galeria_por_paciente(1, None, None, None, 0, 10, db_conn)
    assert sorted(r["nome_arquivo_original"] for r in rows) == ["foto.jpg", "laudo.pdf"]
    assert {r["origem"] for r in rows} == {"paciente"}


def test_listar_galeria_por_paciente_inclui_video_mp4_nos_dois_ramos(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn, status="concluido")
    _inserir_anexo(db_conn, ag_id, "consulta.mp4", mime="video/mp4")
    _inserir_anexo_paciente(db_conn, 1, nome="audio-whatsapp.mp4", mime="video/mp4")
    _inserir_anexo_paciente(db_conn, 1, nome="modelo.stl", mime="model/stl")
    db_conn.commit()
    assert repo.contar_galeria_por_paciente(1, None, None, None, db_conn) == 2
    rows = repo.listar_galeria_por_paciente(1, None, None, None, 0, 10, db_conn)
    assert sorted(r["nome_arquivo_original"] for r in rows) == ["audio-whatsapp.mp4", "consulta.mp4"]
    assert {r["origem"] for r in rows} == {"agendamento", "paciente"}


# ── caminho_preview ────────────────────────────────────────────────────────


def test_inserir_anexo_caminho_preview_none_por_padrao(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn)
    anexo_id = _inserir_anexo(db_conn, ag_id, "doc.pdf")
    db_conn.commit()
    anexo = repo.buscar_anexo_por_id(anexo_id, db_conn)
    assert anexo["caminho_preview"] is None


def test_inserir_anexo_grava_caminho_preview(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn)
    anexo_id = repo.inserir_anexo(
        {
            "agendamento_id": ag_id,
            "criado_por": 1,
            "nome_arquivo_original": "foto.heic",
            "nome_arquivo_armazenado": "stored-foto.heic",
            "caminho_arquivo": "/tmp/foto.heic",
            "mime_type": "image/heic",
            "tamanho_bytes": 2048,
            "caminho_preview": "/tmp/foto-preview.webp",
        },
        db_conn,
    )
    db_conn.commit()
    anexo = repo.buscar_anexo_por_id(anexo_id, db_conn)
    assert anexo["caminho_preview"] == "/tmp/foto-preview.webp"


def test_buscar_anexo_por_id_inexistente_retorna_none(db_conn):
    _seed(db_conn)
    assert repo.buscar_anexo_por_id(99999, db_conn) is None


def test_listar_anexos_inclui_caminho_preview(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn)
    _inserir_anexo(db_conn, ag_id, "doc.pdf")
    db_conn.commit()
    anexos = repo.listar_anexos(ag_id, db_conn)
    assert anexos[0]["caminho_preview"] is None


def test_listar_galeria_por_paciente_inclui_caminho_preview(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn, status="concluido")
    repo.inserir_anexo(
        {
            "agendamento_id": ag_id,
            "criado_por": 1,
            "nome_arquivo_original": "foto.heic",
            "nome_arquivo_armazenado": "stored-foto.heic",
            "caminho_arquivo": "/tmp/foto.heic",
            "mime_type": "image/heic",
            "tamanho_bytes": 2048,
            "caminho_preview": "/tmp/foto-preview.webp",
        },
        db_conn,
    )
    db_conn.commit()
    rows = repo.listar_galeria_por_paciente(1, None, None, None, 0, 10, db_conn)
    assert rows[0]["caminho_preview"] == "/tmp/foto-preview.webp"


# ── relatório de atendimentos (contar_relatorio / listar_relatorio_paginado) ──


def test_contar_e_listar_relatorio_sem_filtro(db_conn):
    _seed(db_conn)
    _criar_ag(db_conn, status="concluido")
    _criar_ag(db_conn, inicio="2026-12-02T10:00", fim="2026-12-02T10:30", status="concluido")
    assert repo.contar_relatorio(None, None, None, None, db_conn) == 2
    assert len(repo.listar_relatorio_paginado(None, None, None, None, 0, 10, db_conn)) == 2


def test_contar_e_listar_relatorio_exclui_status_nao_concluido(db_conn):
    _seed(db_conn)
    _criar_ag(db_conn, status="concluido")
    _criar_ag(db_conn, inicio="2026-12-02T10:00", fim="2026-12-02T10:30", status="agendado")
    assert repo.contar_relatorio(None, None, None, None, db_conn) == 1


def test_contar_e_listar_relatorio_exclui_tipo_nao_atendimento(db_conn):
    _seed(db_conn)
    _criar_ag(db_conn, status="concluido")
    ag_compromisso = repo.criar_agendamento(
        {
            "usuario_id": 1,
            "paciente_id": None,
            "tipo": "compromisso",
            "data_hora_inicio": "2026-12-02T10:00",
            "data_hora_fim": "2026-12-02T10:30",
            "observacoes": None,
        },
        db_conn,
    )
    repo.atualizar_status(ag_compromisso, "concluido", db_conn)
    db_conn.commit()
    assert repo.contar_relatorio(None, None, None, None, db_conn) == 1


def test_contar_e_listar_relatorio_filtro_usuario_id(db_conn):
    _seed(db_conn)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Outro Prof', '33333333333', 'op@op.com')")
    db_conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (3, 'op@op.com', 'x')")
    db_conn.commit()
    outro_usuario_id = db_conn.execute("SELECT id FROM usuarios WHERE email='op@op.com'").fetchone()["id"]
    ag1 = _criar_ag(db_conn, status="concluido")
    ag2 = repo.criar_agendamento(
        {
            "usuario_id": outro_usuario_id,
            "paciente_id": 1,
            "tipo": "atendimento",
            "data_hora_inicio": "2026-12-02T10:00",
            "data_hora_fim": "2026-12-02T10:30",
            "observacoes": None,
        },
        db_conn,
    )
    repo.atualizar_status(ag2, "concluido", db_conn)
    db_conn.commit()
    assert repo.contar_relatorio(1, None, None, None, db_conn) == 1
    rows = repo.listar_relatorio_paginado(1, None, None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["id"] == ag1


def test_contar_e_listar_relatorio_filtro_busca(db_conn):
    _seed(db_conn)
    ag1 = _criar_ag(db_conn, status="concluido", paciente_id=1)
    db_conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Zebra Pessoa', '44444444444', 'z@z.com')")
    db_conn.execute("INSERT INTO pacientes (pessoa_id) VALUES (3)")
    db_conn.commit()
    _criar_ag(db_conn, inicio="2026-12-03T10:00", fim="2026-12-03T10:30", paciente_id=2, status="concluido")
    assert repo.contar_relatorio(None, "paciente", None, None, db_conn) == 1
    rows = repo.listar_relatorio_paginado(None, "paciente", None, None, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["id"] == ag1


def test_contar_e_listar_relatorio_filtro_data_inicio(db_conn):
    _seed(db_conn)
    _criar_ag(db_conn, inicio="2026-01-01T10:00", fim="2026-01-01T10:30", status="concluido")
    ag_novo = _criar_ag(db_conn, inicio="2026-08-01T10:00", fim="2026-08-01T10:30", status="concluido")
    assert repo.contar_relatorio(None, None, "2026-07-01", None, db_conn) == 1
    rows = repo.listar_relatorio_paginado(None, None, "2026-07-01", None, 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["id"] == ag_novo


def test_contar_e_listar_relatorio_filtro_data_fim(db_conn):
    _seed(db_conn)
    ag_antigo = _criar_ag(db_conn, inicio="2026-01-01T10:00", fim="2026-01-01T10:30", status="concluido")
    _criar_ag(db_conn, inicio="2026-08-01T10:00", fim="2026-08-01T10:30", status="concluido")
    assert repo.contar_relatorio(None, None, None, "2026-02-01", db_conn) == 1
    rows = repo.listar_relatorio_paginado(None, None, None, "2026-02-01", 0, 10, db_conn)
    assert len(rows) == 1
    assert rows[0]["id"] == ag_antigo


# ── atualizar_agendamento / atualizar_tipo_e_paciente ─────────────────────────


def test_atualizar_agendamento_persiste_campos(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn)
    repo.atualizar_agendamento(
        ag_id,
        {
            "data_hora_inicio": "2026-12-02T09:00",
            "data_hora_fim": "2026-12-02T09:30",
            "observacoes": "Nova obs",
            "operadora_id": None,
        },
        db_conn,
    )
    db_conn.commit()
    ag = repo.buscar_agendamento_por_id(ag_id, db_conn)
    assert ag["data_hora_inicio"] == "2026-12-02T09:00"
    assert ag["data_hora_fim"] == "2026-12-02T09:30"
    assert ag["observacoes"] == "Nova obs"


def test_atualizar_tipo_e_paciente_compromisso_para_atendimento(db_conn):
    _seed(db_conn)
    ag_id = repo.criar_agendamento(
        {
            "usuario_id": 1,
            "paciente_id": None,
            "tipo": "compromisso",
            "data_hora_inicio": "2026-12-01T10:00",
            "data_hora_fim": "2026-12-01T10:30",
            "observacoes": None,
        },
        db_conn,
    )
    db_conn.commit()
    repo.atualizar_tipo_e_paciente(ag_id, "atendimento", 1, "virou atendimento", db_conn)
    db_conn.commit()
    ag = repo.buscar_agendamento_por_id(ag_id, db_conn)
    assert ag["tipo"] == "atendimento"
    assert ag["pessoa_id"] == 2
    assert ag["observacoes"] == "virou atendimento"


def test_atualizar_tipo_e_paciente_atendimento_para_compromisso(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn)
    repo.atualizar_tipo_e_paciente(ag_id, "compromisso", None, "virou compromisso", db_conn)
    db_conn.commit()
    ag = repo.buscar_agendamento_por_id(ag_id, db_conn)
    assert ag["tipo"] == "compromisso"
    assert ag["pessoa_id"] is None


# ── serviços do agendamento — upsert/atualizar/remover/zerar/propagar ────────


def test_upsert_servico_agendamento_insere_e_depois_soma_quantidade(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn)
    repo.upsert_servico_agendamento(ag_id, 1, 2, 100.0, db_conn)
    db_conn.commit()
    servicos = repo.listar_servicos_agendamento(ag_id, db_conn)
    assert len(servicos) == 1
    assert servicos[0]["quantidade"] == 2

    repo.upsert_servico_agendamento(ag_id, 1, 3, 100.0, db_conn)
    db_conn.commit()
    servicos = repo.listar_servicos_agendamento(ag_id, db_conn)
    assert len(servicos) == 1
    assert servicos[0]["quantidade"] == 5


def test_atualizar_servico_agendamento_escopado_por_agendamento(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn)
    rel_id = repo.adicionar_servico(ag_id, 1, 1, 100.0, db_conn)
    db_conn.commit()
    repo.atualizar_servico_agendamento(rel_id, ag_id, 5, 250.0, db_conn)
    db_conn.commit()
    servicos = repo.listar_servicos_agendamento(ag_id, db_conn)
    assert servicos[0]["quantidade"] == 5
    assert servicos[0]["valor_unitario"] == 250.0


def test_remover_servico_isolado_por_agendamento(db_conn):
    _seed(db_conn)
    ag1 = _criar_ag(db_conn, inicio="2026-12-01T10:00", fim="2026-12-01T10:30")
    ag2 = _criar_ag(db_conn, inicio="2026-12-02T10:00", fim="2026-12-02T10:30")
    rel1 = repo.adicionar_servico(ag1, 1, 1, 100.0, db_conn)
    repo.adicionar_servico(ag2, 1, 1, 100.0, db_conn)
    db_conn.commit()
    repo.remover_servico(rel1, ag1, db_conn)
    db_conn.commit()
    assert repo.listar_servicos_agendamento(ag1, db_conn) == []
    assert len(repo.listar_servicos_agendamento(ag2, db_conn)) == 1


def test_zerar_valores_servicos_so_afeta_agendamento_alvo(db_conn):
    _seed(db_conn)
    ag1 = _criar_ag(db_conn, inicio="2026-12-01T10:00", fim="2026-12-01T10:30")
    ag2 = _criar_ag(db_conn, inicio="2026-12-02T10:00", fim="2026-12-02T10:30")
    repo.adicionar_servico(ag1, 1, 1, 150.0, db_conn)
    repo.adicionar_servico(ag2, 1, 1, 200.0, db_conn)
    db_conn.commit()
    repo.zerar_valores_servicos(ag1, db_conn)
    db_conn.commit()
    assert repo.listar_servicos_agendamento(ag1, db_conn)[0]["valor_unitario"] == 0
    assert repo.listar_servicos_agendamento(ag2, db_conn)[0]["valor_unitario"] == 200.0


def test_propagar_valores_catalogo_pendentes_preenche_linha_zerada(db_conn):
    _seed(db_conn)
    db_conn.execute("UPDATE servicos SET valor_unitario = 120.0 WHERE codigo = 'CONS'")
    db_conn.commit()
    ag_id = _criar_ag(db_conn)
    repo.adicionar_servico(ag_id, 1, 1, 0, db_conn)
    db_conn.commit()
    repo.propagar_valores_catalogo_pendentes(ag_id, db_conn)
    db_conn.commit()
    assert repo.listar_servicos_agendamento(ag_id, db_conn)[0]["valor_unitario"] == 120.0


def test_propagar_valores_catalogo_pendentes_nao_sobrescreve_valor_existente(db_conn):
    _seed(db_conn)
    db_conn.execute("UPDATE servicos SET valor_unitario = 120.0 WHERE codigo = 'CONS'")
    db_conn.commit()
    ag_id = _criar_ag(db_conn)
    repo.adicionar_servico(ag_id, 1, 1, 50.0, db_conn)
    db_conn.commit()
    repo.propagar_valores_catalogo_pendentes(ag_id, db_conn)
    db_conn.commit()
    assert repo.listar_servicos_agendamento(ag_id, db_conn)[0]["valor_unitario"] == 50.0


def test_propagar_valores_catalogo_pendentes_guard_clause_catalogo_zerado(db_conn):
    _seed(db_conn)
    # servicos.valor_unitario tem default 0 — 'CONS' não foi atualizado
    ag_id = _criar_ag(db_conn)
    repo.adicionar_servico(ag_id, 1, 1, 0, db_conn)
    db_conn.commit()
    repo.propagar_valores_catalogo_pendentes(ag_id, db_conn)
    db_conn.commit()
    assert repo.listar_servicos_agendamento(ag_id, db_conn)[0]["valor_unitario"] == 0


def test_contar_servicos_maior_que_zero(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn)
    repo.adicionar_servico(ag_id, 1, 1, 100.0, db_conn)
    repo.adicionar_servico(ag_id, 1, 1, 100.0, db_conn)
    db_conn.commit()
    assert repo.contar_servicos(ag_id, db_conn) == 2


# ── conflito de paciente — excluir_id / horário de trabalho ──────────────────


def test_conflito_paciente_excluir_id_proprio_agendamento(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn, inicio="2026-12-01T10:00", fim="2026-12-01T10:30", paciente_id=1)
    conflito = repo.verificar_conflito_paciente(1, "2026-12-01T10:00", "2026-12-01T10:30", ag_id, db_conn)
    assert conflito is False


def test_verificar_horario_trabalho_dentro(db_conn):
    _seed(db_conn)
    # Segunda-feira: 2026-12-07 — dentro do horário 08:00-18:00 cadastrado em _seed
    assert repo.verificar_horario_trabalho(1, "2026-12-07T09:00", "2026-12-07T09:30", db_conn) is True


def test_verificar_horario_trabalho_fora(db_conn):
    _seed(db_conn)
    assert repo.verificar_horario_trabalho(1, "2026-12-07T19:00", "2026-12-07T19:30", db_conn) is False


def test_buscar_horarios_dia_retorna_horario_cadastrado(db_conn):
    _seed(db_conn)
    horarios = repo.buscar_horarios_dia(1, "2026-12-07", db_conn)
    assert len(horarios) == 1
    assert horarios[0]["hora_inicio"] == "08:00"
    assert horarios[0]["hora_fim"] == "18:00"


def test_buscar_agendamentos_por_data_exclui_cancelado(db_conn):
    _seed(db_conn)
    _criar_ag(db_conn, inicio="2026-12-07T09:00", fim="2026-12-07T09:30")
    _criar_ag(db_conn, inicio="2026-12-07T11:00", fim="2026-12-07T11:30", status="cancelado")
    resultado = repo.buscar_agendamentos_por_data(1, "2026-12-07", db_conn)
    assert len(resultado) == 1
    assert resultado[0]["data_hora_inicio"] == "2026-12-07T09:00"


# ── enfileirar_mensagem / listar_agenda_dia / cancelar_mensagens_agendamento ──


def _inserir_template_finalidade(conn, finalidade, nome):
    conn.execute(
        """
        INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES (?, ?, 'pt_BR', 'UTILITY', 'APPROVED', '[{"type": "BODY", "text": "Ola {{1}}"}]', ?)
        """,
        (nome, nome, finalidade),
    )
    conn.commit()


def test_enfileirar_mensagem_sem_template_retorna_false_e_nao_insere(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn)
    resultado = repo.enfileirar_mensagem(1, 2, "+5511999999999", "agendamento", ag_id, None, db_conn, ["Paciente"])
    db_conn.commit()
    assert resultado is False
    total = db_conn.execute("SELECT COUNT(*) AS n FROM mensagem_fila").fetchone()["n"]
    assert total == 0


def test_enfileirar_mensagem_com_template_insere_pendente(db_conn):
    _seed(db_conn)
    _inserir_template_finalidade(db_conn, "confirmacao_agendamento", "tpl_confirmacao")
    ag_id = _criar_ag(db_conn)
    resultado = repo.enfileirar_mensagem(
        1, 2, "+5511999999999", "agendamento", ag_id, "2026-12-01T09:00:00", db_conn, ["Paciente"]
    )
    db_conn.commit()
    assert resultado is True
    row = db_conn.execute("SELECT * FROM mensagem_fila").fetchone()
    assert row["status"] == "pendente"
    assert row["tipo"] == "template"
    assert row["template_nome"] == "tpl_confirmacao"
    assert row["finalidade"] == "confirmacao_agendamento"
    assert row["agendado_para"] == "2026-12-01T09:00:00"


def test_enfileirar_mensagem_agendado_para_default_preenchido(db_conn):
    _seed(db_conn)
    _inserir_template_finalidade(db_conn, "lembrete_consulta", "tpl_lembrete")
    ag_id = _criar_ag(db_conn)
    resultado = repo.enfileirar_mensagem(1, 2, "+5511999999999", "lembrete", ag_id, None, db_conn, ["Paciente"])
    db_conn.commit()
    assert resultado is True
    row = db_conn.execute("SELECT agendado_para FROM mensagem_fila").fetchone()
    assert row["agendado_para"]


def test_listar_agenda_dia_exclui_status_indesejados(db_conn):
    _seed(db_conn)
    ag_ativo = _criar_ag(db_conn, inicio="2026-12-07T09:00", fim="2026-12-07T09:30")
    _criar_ag(db_conn, inicio="2026-12-07T11:00", fim="2026-12-07T11:30", status="cancelado")
    _criar_ag(db_conn, inicio="2026-12-07T13:00", fim="2026-12-07T13:30", status="faltou")
    _criar_ag(db_conn, inicio="2026-12-07T15:00", fim="2026-12-07T15:30", status="remarcado")
    resultado = repo.listar_agenda_dia(1, "2026-12-07", db_conn)
    assert len(resultado) == 1
    assert resultado[0]["id"] == ag_ativo


def test_cancelar_mensagens_agendamento_atualiza_pendentes(db_conn):
    _seed(db_conn)
    _inserir_template_finalidade(db_conn, "confirmacao_agendamento", "tpl_confirmacao")
    ag_id = _criar_ag(db_conn)
    repo.enfileirar_mensagem(1, 2, "+5511999999999", "agendamento", ag_id, None, db_conn, ["Paciente"])
    db_conn.commit()
    repo.cancelar_mensagens_agendamento(ag_id, db_conn)
    db_conn.commit()
    row = db_conn.execute("SELECT status FROM mensagem_fila").fetchone()
    assert row["status"] == "cancelado"


# ── remover_anexo ────────────────────────────────────────────────────────────


def test_remover_anexo_apaga_fisicamente(db_conn):
    _seed(db_conn)
    ag_id = _criar_ag(db_conn)
    anexo_id = _inserir_anexo(db_conn, ag_id, "doc.pdf")
    db_conn.commit()
    repo.remover_anexo(anexo_id, db_conn)
    db_conn.commit()
    assert repo.buscar_anexo_por_id(anexo_id, db_conn) is None
