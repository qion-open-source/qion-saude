"""TC-033-01: cobertura completa de services/mensageria."""

import json
from datetime import datetime

import pytest

from app.services import mensageria as svc
from tests.services.concorrencia import outro_pedido_na_leitura


def _seed(conn) -> int:
    conn.execute("INSERT INTO pessoas (nome_completo, cpf) VALUES ('Teste', '11111111111')")
    pessoa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        "INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (?, 'u@u.com', 'x')",
        (pessoa_id,),
    )
    conn.commit()
    return pessoa_id


def _inserir_msg(conn, pessoa_id: int, status: str = "pendente", usuario_id: int = 1) -> int:
    cur = conn.execute(
        """
        INSERT INTO mensagem_fila (usuario_id, pessoa_id, corpo, tipo, numero_destino, status, max_tentativas)
        VALUES (?, ?, 'Olá', 'texto', '+5511999999999', ?, 3)
        """,
        (usuario_id, pessoa_id, status),
    )
    conn.commit()
    return cur.lastrowid


# ── criar ─────────────────────────────────────────────────────────────────────


async def test_criar_mensagem_insere_pendente(db_conn):
    pessoa_id = _seed(db_conn)
    msg_id = await svc.criar(
        {"pessoa_id": pessoa_id, "corpo": "Olá", "tipo": "texto", "numero_destino": "+5511999999999"},
        1,
        db_conn,
    )
    assert isinstance(msg_id, int)
    row = db_conn.execute("SELECT status FROM mensagem_fila WHERE id=?", (msg_id,)).fetchone()
    assert row["status"] == "pendente"


async def test_criar_mensagem_numero_obrigatorio(db_conn):
    with pytest.raises(ValueError, match="numero_destino"):
        await svc.criar({"corpo": "X", "tipo": "texto", "numero_destino": ""}, 1, db_conn)


async def test_criar_mensagem_tipo_invalido(db_conn):
    with pytest.raises(ValueError, match="tipo"):
        await svc.criar({"corpo": "X", "tipo": "invalido", "numero_destino": "+5511999999999"}, 1, db_conn)


async def test_criar_template_sem_nome_rejeita(db_conn):
    with pytest.raises(ValueError, match="template_nome"):
        await svc.criar(
            {"pessoa_id": 1, "corpo": "X", "tipo": "template", "numero_destino": "+5511999999999"}, 1, db_conn
        )


async def test_criar_mensagem_pessoa_id_obrigatorio_rejeita(db_conn):
    # W-02: pessoa_id agora é obrigatório — sem ele não há como verificar opt-in
    # antes do envio (bypass do consentimento LGPD). A mensagem diz o campo que faltou.
    with pytest.raises(ValueError, match="Campo obrigatório não preenchido: pessoa id"):
        await svc.criar({"corpo": "X", "tipo": "texto", "numero_destino": "+5511999999999"}, 1, db_conn)


# ── criar — finalidade mensagem_livre/mensagem_resposta (E6) ──────────────────


def _seed_prof(conn) -> int:
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Dr Fulano', '00000000000', 'dr@t.com')")
    conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (1, 'dr@t.com', 'x')")
    conn.execute("INSERT INTO profissional (usuario_id) VALUES (1)")
    conn.commit()
    return 1


def _seed_paciente(conn) -> int:
    conn.execute("INSERT INTO pessoas (nome_completo, cpf, email) VALUES ('Paciente X', '11111111111', 'pac@t.com')")
    conn.commit()
    return 2


def _conceder_optin(conn, pessoa_id: int, numero: str = "+5511999999999") -> None:
    conn.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (?, ?, 1, 'manual')",
        (pessoa_id, numero),
    )
    conn.commit()


async def test_criar_mensagem_livre_sem_template_configurado_rejeita(db_conn):
    usuario_id = _seed_prof(db_conn)
    pessoa_id = _seed_paciente(db_conn)
    with pytest.raises(ValueError, match="Nenhum modelo aprovado vinculado"):
        await svc.criar(
            {
                "numero_destino": "+5511999999999",
                "corpo": "Oi",
                "pessoa_id": pessoa_id,
                "finalidade": "mensagem_livre",
            },
            usuario_id,
            db_conn,
        )


def _inserir_template_mensagem_livre(conn):
    conn.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes, finalidade)
        VALUES ('tpl-x', 'tpl_livre', 'pt_BR', 'UTILITY', 'APPROVED',
                '[{"type": "BODY", "text": "a {{1}} b {{2}} c {{3}} d {{4}}"}]', 'mensagem_livre')
        """
    )
    conn.commit()


async def test_criar_mensagem_livre_com_template_monta_transporte_template(db_conn):
    usuario_id = _seed_prof(db_conn)
    pessoa_id = _seed_paciente(db_conn)
    _inserir_template_mensagem_livre(db_conn)
    _conceder_optin(db_conn, pessoa_id)
    msg_id = await svc.criar(
        {
            "numero_destino": "+5511999999999",
            "corpo": "Conteúdo do operador",
            "pessoa_id": pessoa_id,
            "finalidade": "mensagem_livre",
        },
        usuario_id,
        db_conn,
    )
    row = db_conn.execute("SELECT tipo, template_nome, finalidade FROM mensagem_fila WHERE id=?", (msg_id,)).fetchone()
    assert row["tipo"] == "template"
    assert row["template_nome"] == "tpl_livre"
    assert row["finalidade"] == "mensagem_livre"


# ── criar — hard-block síncrono de opt-in em mensagem_livre (D4) ──────────────


async def test_criar_mensagem_livre_sem_optin_rejeita(db_conn):
    usuario_id = _seed_prof(db_conn)
    pessoa_id = _seed_paciente(db_conn)
    _inserir_template_mensagem_livre(db_conn)
    with pytest.raises(ValueError, match="consentimento"):
        await svc.criar(
            {
                "numero_destino": "+5511999999999",
                "corpo": "Oi",
                "pessoa_id": pessoa_id,
                "finalidade": "mensagem_livre",
            },
            usuario_id,
            db_conn,
        )
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


async def test_criar_mensagem_livre_com_optin_revogado_rejeita(db_conn):
    usuario_id = _seed_prof(db_conn)
    pessoa_id = _seed_paciente(db_conn)
    _inserir_template_mensagem_livre(db_conn)
    db_conn.execute(
        "INSERT INTO wapp_optin (pessoa_id, numero_telefone, optin, origem) VALUES (?, ?, 0, 'manual')",
        (pessoa_id, "+5511999999999"),
    )
    db_conn.commit()
    with pytest.raises(ValueError, match="consentimento"):
        await svc.criar(
            {
                "numero_destino": "+5511999999999",
                "corpo": "Oi",
                "pessoa_id": pessoa_id,
                "finalidade": "mensagem_livre",
            },
            usuario_id,
            db_conn,
        )


async def test_criar_mensagem_resposta_fora_da_janela_rejeita(db_conn):
    usuario_id = _seed_prof(db_conn)
    pessoa_id = _seed_paciente(db_conn)
    with pytest.raises(ValueError, match="janela de 24 horas"):
        await svc.criar(
            {
                "numero_destino": "+5511999999999",
                "corpo": "Oi",
                "pessoa_id": pessoa_id,
                "finalidade": "mensagem_resposta",
            },
            usuario_id,
            db_conn,
        )


async def test_criar_mensagem_resposta_dentro_da_janela_aceita_sem_exigir_optin(db_conn):
    # D4 restringe o hard-block síncrono a mensagem_livre — mensagem_resposta
    # não é afetada mesmo sem nenhum registro de opt-in.
    usuario_id = _seed_prof(db_conn)
    pessoa_id = _seed_paciente(db_conn)
    db_conn.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, processado) "
        "VALUES ('w1', '5511999999999', 'text', 'Oi', '{}', '0', 0)"
    )
    db_conn.commit()
    msg_id = await svc.criar(
        {
            "numero_destino": "+5511999999999",
            "corpo": "Oi",
            "pessoa_id": pessoa_id,
            "finalidade": "mensagem_resposta",
        },
        usuario_id,
        db_conn,
    )
    row = db_conn.execute("SELECT tipo, finalidade FROM mensagem_fila WHERE id=?", (msg_id,)).fetchone()
    assert row["tipo"] == "texto"
    assert row["finalidade"] == "mensagem_resposta"


# ── cancelar ──────────────────────────────────────────────────────────────────


def test_cancelar_mensagem_pendente_muda_status(db_conn):
    pessoa_id = _seed(db_conn)
    msg_id = _inserir_msg(db_conn, pessoa_id, status="pendente")
    svc.cancelar(msg_id, db_conn)
    row = db_conn.execute("SELECT status FROM mensagem_fila WHERE id=?", (msg_id,)).fetchone()
    assert row["status"] == "cancelado"


def test_cancelar_mensagem_imutavel_lanca_erro_e_faz_rollback(db_conn):
    pessoa_id = _seed(db_conn)
    msg_id = _inserir_msg(db_conn, pessoa_id, status="enviado")
    with pytest.raises(ValueError, match="não pode ser cancelada"):
        svc.cancelar(msg_id, db_conn)
    # conexão deve permanecer operacional após rollback
    db_conn.execute("BEGIN IMMEDIATE")
    db_conn.rollback()


# ── reagendar ─────────────────────────────────────────────────────────────────


def test_reagendar_atualiza_agendado_para(db_conn):
    pessoa_id = _seed(db_conn)
    msg_id = _inserir_msg(db_conn, pessoa_id, status="pendente")
    svc.reagendar(msg_id, "2030-12-31T10:00:00", db_conn)
    row = db_conn.execute("SELECT agendado_para FROM mensagem_fila WHERE id=?", (msg_id,)).fetchone()
    assert row["agendado_para"] is not None


# Item 24.124: hora vazia, igual ou anterior à da submissão vira a hora da submissão (envio imediato).
@pytest.mark.parametrize("nova", ["", "2026-12-04T10:00", "2026-12-04T10:30"])
def test_reagendar_sem_hora_futura_sai_na_hora_da_submissao(db_conn, monkeypatch, nova):
    monkeypatch.setattr(svc, "_agora", lambda: datetime(2026, 12, 4, 10, 30, 15))
    pessoa_id = _seed(db_conn)
    msg_id = _inserir_msg(db_conn, pessoa_id, status="pendente")
    svc.reagendar(msg_id, nova, db_conn)
    row = db_conn.execute("SELECT agendado_para FROM mensagem_fila WHERE id=?", (msg_id,)).fetchone()
    assert row["agendado_para"] == "2026-12-04T10:30:15"


def test_reagendar_nao_pendente_lanca_erro_e_faz_rollback(db_conn):
    pessoa_id = _seed(db_conn)
    msg_id = _inserir_msg(db_conn, pessoa_id, status="enviado")
    with pytest.raises(ValueError, match="pendentes"):
        svc.reagendar(msg_id, "2030-12-31T10:00:00", db_conn)
    # conexão deve permanecer operacional após rollback
    db_conn.execute("BEGIN IMMEDIATE")
    db_conn.rollback()


# ── BR5: cancelar/reagendar são mutação de negócio — devem auditar ────────────


def _log_fila(conn, msg_id):
    return conn.execute(
        "SELECT * FROM log_auditoria WHERE entidade = 'mensagem_fila' AND entidade_id = ? ORDER BY id", (msg_id,)
    ).fetchall()


def test_cancelar_registra_auditoria(db_conn):
    pessoa_id = _seed(db_conn)
    msg_id = _inserir_msg(db_conn, pessoa_id, status="pendente")
    svc.cancelar(msg_id, db_conn, usuario_id=1)
    logs = _log_fila(db_conn, msg_id)
    assert len(logs) == 1 and logs[0]["acao"] == "UPDATE" and logs[0]["usuario_id"] == 1
    assert "cancelado" in (logs[0]["dados_depois"] or "")


def test_reagendar_registra_auditoria(db_conn):
    pessoa_id = _seed(db_conn)
    msg_id = _inserir_msg(db_conn, pessoa_id, status="pendente")
    svc.reagendar(msg_id, "2030-12-31T10:00:00", db_conn, usuario_id=1)
    logs = _log_fila(db_conn, msg_id)
    assert len(logs) == 1 and logs[0]["acao"] == "UPDATE" and logs[0]["usuario_id"] == 1


async def test_criar_registra_auditoria(db_conn):
    pessoa_id = _seed(db_conn)
    msg_id = await svc.criar(
        {"pessoa_id": pessoa_id, "corpo": "Olá", "tipo": "texto", "numero_destino": "+5511999999999"},
        1,
        db_conn,
    )
    logs = _log_fila(db_conn, msg_id)
    assert len(logs) == 1 and logs[0]["acao"] == "CREATE" and logs[0]["usuario_id"] == 1


# ── atualizar_finalidade_template — mensagem de erro acionável (Lote 1, fix 422) ──


def _inserir_template(conn, nome, componentes, status="APPROVED"):
    conn.execute(
        """
        INSERT INTO wapp_templates
            (template_id_meta, nome, idioma, categoria, status, componentes)
        VALUES (?, ?, 'pt_BR', 'UTILITY', ?, ?)
        """,
        (nome, nome, status, componentes),
    )
    conn.commit()
    return conn.execute("SELECT id FROM wapp_templates WHERE nome = ?", (nome,)).fetchone()["id"]


def test_contrato_divergente_mensagem_cita_nome_template_contagens_e_ordem(db_conn):
    import json

    tpl_id = _inserir_template(db_conn, "hello_world", json.dumps([{"type": "BODY", "text": "Hello World"}]))
    with pytest.raises(ValueError) as exc_info:
        svc.atualizar_finalidade_template(tpl_id, "lembrete_consulta", db_conn)
    msg = str(exc_info.value)
    assert "hello_world" in msg
    assert "0 variáveis" in msg
    assert "exige 4" in msg
    assert "1. Nome do paciente" in msg
    assert "2. Data/hora do atendimento" in msg
    assert "3. Nome do profissional" in msg
    assert "4. Endereço da clínica" in msg
    assert "Meta Business Manager" in msg


def _comps_com_botao(corpo, url):
    import json

    comps = [{"type": "BODY", "text": corpo}]
    if url:
        comps.append({"type": "BUTTONS", "buttons": [{"type": "URL", "text": "Abrir", "url": url}]})
    return json.dumps(comps)


def _finalidade_do_template(conn, tpl_id):
    return conn.execute("SELECT finalidade FROM wapp_templates WHERE id = ?", (tpl_id,)).fetchone()["finalidade"]


def test_vincular_convite_recusa_botao_com_1_duplicado(db_conn):
    comps = _comps_com_botao("Olá {{1}}!", "https://q.example/identity/aceitar-convite/{{1}}{{1}}")
    tpl_id = _inserir_template(db_conn, "enviar_convite_dup", comps)
    with pytest.raises(ValueError) as exc_info:
        svc.atualizar_finalidade_template(tpl_id, "enviar_convite", db_conn)
    msg = str(exc_info.value)
    assert "enviar_convite_dup" in msg
    assert "botão de link" in msg
    assert "/{{1}}" in msg
    assert "Meta Business Manager" in msg
    assert _finalidade_do_template(db_conn, tpl_id) is None


def test_vincular_cobranca_recusa_modelo_sem_botao(db_conn):
    tpl_id = _inserir_template(db_conn, "cobranca_sem_botao", _comps_com_botao("{{1}} {{2}} {{3}}", None))
    with pytest.raises(ValueError, match="botão de link"):
        svc.atualizar_finalidade_template(tpl_id, "envio_cobranca", db_conn)


def test_vincular_cobranca_aceita_botao_certo(db_conn):
    comps = _comps_com_botao("{{1}} {{2}} {{3}}", "https://q.example/pagamentos/r/{{1}}")
    tpl_id = _inserir_template(db_conn, "cobranca_ok", comps)
    svc.atualizar_finalidade_template(tpl_id, "envio_cobranca", db_conn)
    assert _finalidade_do_template(db_conn, tpl_id) == "envio_cobranca"


def test_vincular_lembrete_nao_confere_botao(db_conn):
    comps = _comps_com_botao("{{1}} {{2}} {{3}} {{4}}", "https://q.example/x")
    tpl_id = _inserir_template(db_conn, "lembrete_com_botao", comps)
    svc.atualizar_finalidade_template(tpl_id, "lembrete_consulta", db_conn)
    assert _finalidade_do_template(db_conn, tpl_id) == "lembrete_consulta"


def _comps_com_botao_codigo(botao):
    import json

    comps = [{"type": "BODY", "text": "{{1}} é o seu código de verificação."}]
    if botao:
        comps.append({"type": "BUTTONS", "buttons": [botao]})
    return json.dumps(comps)


def test_vincular_recuperar_senha_recusa_modelo_sem_botao_de_codigo(db_conn):
    tpl_id = _inserir_template(db_conn, "codigo_sem_botao", _comps_com_botao_codigo(None))
    with pytest.raises(ValueError) as exc_info:
        svc.atualizar_finalidade_template(tpl_id, "recuperar_senha", db_conn)
    msg = str(exc_info.value)
    assert "codigo_sem_botao" in msg
    assert "Copiar código" in msg
    assert "Meta Business Manager" in msg
    assert _finalidade_do_template(db_conn, tpl_id) is None


def test_vincular_nova_senha_recusa_primeiro_botao_de_resposta(db_conn):
    botao = {"type": "QUICK_REPLY", "text": "Ok"}
    tpl_id = _inserir_template(db_conn, "codigo_resposta", _comps_com_botao_codigo(botao))
    with pytest.raises(ValueError, match="Copiar código"):
        svc.atualizar_finalidade_template(tpl_id, "enviar_nova_senha", db_conn)


def test_vincular_nova_senha_aceita_botao_otp(db_conn):
    botao = {"type": "OTP", "otp_type": "COPY_CODE", "text": "Copiar código"}
    tpl_id = _inserir_template(db_conn, "codigo_otp", _comps_com_botao_codigo(botao))
    svc.atualizar_finalidade_template(tpl_id, "enviar_nova_senha", db_conn)
    assert _finalidade_do_template(db_conn, tpl_id) == "enviar_nova_senha"


def test_vincular_recuperar_senha_aceita_botao_url_com_1(db_conn):
    botao = {"type": "URL", "text": "Copiar código", "url": "https://q.example/otp/{{1}}"}
    tpl_id = _inserir_template(db_conn, "codigo_url", _comps_com_botao_codigo(botao))
    svc.atualizar_finalidade_template(tpl_id, "recuperar_senha", db_conn)
    assert _finalidade_do_template(db_conn, tpl_id) == "recuperar_senha"


def _comps_com_cabecalho(formato):
    import json

    comps = [{"type": "BODY", "text": "{{1}} {{2}} {{3}} {{4}}"}]
    if formato:
        comps.insert(0, {"type": "HEADER", "format": formato})
    return json.dumps(comps)


def test_vincular_envio_documento_recusa_modelo_sem_cabecalho_de_documento(db_conn):
    tpl_id = _inserir_template(db_conn, "doc_sem_cabecalho", _comps_com_cabecalho(None))
    with pytest.raises(ValueError) as exc_info:
        svc.atualizar_finalidade_template(tpl_id, "envio_documento", db_conn)
    msg = str(exc_info.value)
    assert "doc_sem_cabecalho" in msg
    assert "cabeçalho de documento" in msg
    assert "Meta Business Manager" in msg
    assert _finalidade_do_template(db_conn, tpl_id) is None


def test_vincular_envio_documento_aceite_recusa_cabecalho_de_texto(db_conn):
    tpl_id = _inserir_template(db_conn, "doc_cabecalho_texto", _comps_com_cabecalho("TEXT"))
    with pytest.raises(ValueError, match="cabeçalho de documento"):
        svc.atualizar_finalidade_template(tpl_id, "envio_documento_aceite", db_conn)


def test_vincular_envio_documento_aceita_cabecalho_de_documento(db_conn):
    tpl_id = _inserir_template(db_conn, "doc_ok", _comps_com_cabecalho("DOCUMENT"))
    svc.atualizar_finalidade_template(tpl_id, "envio_documento", db_conn)
    assert _finalidade_do_template(db_conn, tpl_id) == "envio_documento"


def test_vincular_lembrete_recusa_cabecalho_de_midia(db_conn):
    tpl_id = _inserir_template(db_conn, "lembrete_com_imagem", _comps_com_cabecalho("IMAGE"))
    with pytest.raises(ValueError, match="cabeçalho de mídia"):
        svc.atualizar_finalidade_template(tpl_id, "lembrete_consulta", db_conn)


def test_vincular_lembrete_aceita_cabecalho_de_texto(db_conn):
    tpl_id = _inserir_template(db_conn, "lembrete_com_titulo", _comps_com_cabecalho("TEXT"))
    svc.atualizar_finalidade_template(tpl_id, "lembrete_consulta", db_conn)
    assert _finalidade_do_template(db_conn, tpl_id) == "lembrete_consulta"


# Item 4.18: o envio do lembrete não preenche a variável do cabeçalho de texto; a Meta recusaria (erro 132000).
def test_vincular_lembrete_recusa_cabecalho_de_texto_com_variavel(db_conn):
    cabecalho = {"type": "HEADER", "format": "TEXT", "text": "Olá, {{1}}"}
    comps = json.dumps([cabecalho, {"type": "BODY", "text": "{{1}} {{2}} {{3}} {{4}}"}])
    tpl_id = _inserir_template(db_conn, "lembrete_titulo_variavel", comps)
    with pytest.raises(ValueError, match="cabeçalho de texto com variável"):
        svc.atualizar_finalidade_template(tpl_id, "lembrete_consulta", db_conn)
    assert _finalidade_do_template(db_conn, tpl_id) is None


# ── montar_preview_mensagem / obter_conversa (E2.3/E2.4) ──────────────────────


def test_montar_preview_mensagem_texto_retorna_corpo(db_conn):
    msg = {"tipo": "texto", "corpo": "Olá mundo"}
    assert svc.montar_preview_mensagem(msg, db_conn) == "Olá mundo"


def test_montar_preview_mensagem_template_interpola_parametros(db_conn):
    db_conn.execute(
        """
        INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes)
        VALUES ('t1', 'tpl_x', 'pt_BR', 'UTILITY', 'APPROVED', '[{"type":"BODY","text":"Ola {{1}}, {{2}}"}]')
        """
    )
    db_conn.commit()
    msg = {
        "tipo": "template",
        "template_nome": "tpl_x",
        "corpo": "",
        "template_params": json.dumps(
            {
                "componentes": [
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": "Maria"},
                            {"type": "text", "text": "10h"},
                        ],
                    }
                ]
            }
        ),
    }
    assert svc.montar_preview_mensagem(msg, db_conn) == "Ola Maria, 10h"


def test_montar_preview_mensagem_usa_o_idioma_salvo_na_mensagem(db_conn):
    db_conn.execute(
        """
        INSERT INTO wapp_templates (template_id_meta, nome, idioma, categoria, status, componentes)
        VALUES ('t-en', 'tpl_bi', 'en_US', 'UTILITY', 'APPROVED', '[{"type":"BODY","text":"Hello {{1}}"}]'),
               ('t-es', 'tpl_bi', 'es_ES', 'UTILITY', 'APPROVED', '[{"type":"BODY","text":"Hola {{1}}"}]'),
               ('t-pt', 'tpl_bi', 'pt_BR', 'UTILITY', 'APPROVED', '[{"type":"BODY","text":"Ola {{1}}"}]')
        """
    )
    db_conn.commit()
    params = {"idioma": "es_ES", "componentes": [{"type": "body", "parameters": [{"type": "text", "text": "Maria"}]}]}
    msg = {"tipo": "template", "template_nome": "tpl_bi", "corpo": "", "template_params": json.dumps(params)}
    assert svc.montar_preview_mensagem(msg, db_conn) == "Hola Maria"


async def test_obter_conversa_por_pessoa_retorna_historico_cronologico(db_conn):
    pessoa_id = _seed(db_conn)
    msg_id = await svc.criar(
        {"pessoa_id": pessoa_id, "corpo": "Primeira", "tipo": "texto", "numero_destino": "+5511999999999"},
        1,
        db_conn,
    )
    # criado_em explícitos (CURRENT_TIMESTAMP tem precisão de segundo — sem isso,
    # as duas inserções no mesmo segundo empatam e a ordem fica indeterminada).
    db_conn.execute("UPDATE mensagem_fila SET criado_em = '2030-01-01 10:00:00' WHERE id = ?", (msg_id,))
    db_conn.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, pessoa_id, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, processado, criado_em) "
        "VALUES ('w1', '5511999999999', ?, 'text', 'Resposta', '{}', '0', 0, '2030-01-01 10:00:01')",
        (pessoa_id,),
    )
    db_conn.commit()
    conversa = svc.obter_conversa(pessoa_id, "+5511999999999", 1, db_conn)
    assert conversa["pessoa_nome"] == "Teste"
    assert len(conversa["mensagens"]) == 2
    assert conversa["mensagens"][0]["direcao"] == "saida"
    assert conversa["mensagens"][1]["direcao"] == "entrada"
    assert conversa["janela_aberta"] is True


def test_obter_conversa_por_numero_desconhecido(db_conn):
    db_conn.execute(
        "INSERT INTO wapp_mensagens_recebidas "
        "(wamid, de_numero, tipo_mensagem, conteudo, payload_raw, timestamp_wapp, processado) "
        "VALUES ('w2', '5511000000009', 'text', 'Oi', '{}', '0', 0)"
    )
    db_conn.commit()
    conversa = svc.obter_conversa(None, "+5511000000009", 1, db_conn)
    assert conversa["pessoa_id"] is None
    assert conversa["pessoa_nome"] is None
    assert len(conversa["mensagens"]) == 1


def test_contrato_divergente_uma_variavel_usa_singular(db_conn):
    import json

    tpl_id = _inserir_template(db_conn, "tpl_1var", json.dumps([{"type": "BODY", "text": "Olá {{1}}"}]))
    with pytest.raises(ValueError, match="1 variável no corpo"):
        svc.atualizar_finalidade_template(tpl_id, "lembrete_consulta", db_conn)


async def test_criar_confere_a_mesclagem_dentro_da_transacao(db_conn, monkeypatch):
    pessoa_id = _seed(db_conn)
    fica = db_conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('Fica')").lastrowid
    db_conn.commit()
    sql = "UPDATE pessoas SET ativo = 0, mesclada_em_id = ? WHERE id = ?"
    modulo = svc.svc_mesclagem.repo
    outro_pedido_na_leitura(monkeypatch, modulo, "buscar_destino_da_pessoa", db_conn, sql, (fica, pessoa_id))
    with pytest.raises(ValueError, match="foi mesclado com outro"):
        await svc.criar(
            {"pessoa_id": pessoa_id, "corpo": "Olá", "tipo": "texto", "numero_destino": "+5511999999999"},
            1,
            db_conn,
        )
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


def _mensagem_livre(pessoa_id: int) -> dict:
    return {"numero_destino": "+5511999999999", "corpo": "Oi", "pessoa_id": pessoa_id, "finalidade": "mensagem_livre"}


async def test_criar_mensagem_livre_confere_o_consentimento_dentro_da_transacao(db_conn, monkeypatch):
    usuario_id = _seed_prof(db_conn)
    pessoa_id = _seed_paciente(db_conn)
    _inserir_template_mensagem_livre(db_conn)
    _conceder_optin(db_conn, pessoa_id)
    sql = "UPDATE wapp_optin SET optin = 0 WHERE pessoa_id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_optin_status", db_conn, sql, (pessoa_id,))
    with pytest.raises(ValueError, match="consentimento"):
        await svc.criar(_mensagem_livre(pessoa_id), usuario_id, db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


async def test_criar_mensagem_livre_confere_o_modelo_dentro_da_transacao(db_conn, monkeypatch):
    usuario_id = _seed_prof(db_conn)
    pessoa_id = _seed_paciente(db_conn)
    _inserir_template_mensagem_livre(db_conn)
    _conceder_optin(db_conn, pessoa_id)
    sql = "UPDATE wapp_templates SET finalidade = NULL WHERE nome = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_template_por_finalidade", db_conn, sql, ("tpl_livre",))
    with pytest.raises(ValueError, match="modelo da mensagem foi alterado"):
        await svc.criar(_mensagem_livre(pessoa_id), usuario_id, db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


def test_vincular_finalidade_confere_o_status_dentro_da_transacao(db_conn, monkeypatch):
    tpl_id = _inserir_template(db_conn, "lembrete_pausado", _comps_com_botao("{{1}} {{2}} {{3}} {{4}}", None))
    sql = "UPDATE wapp_templates SET status = 'PAUSED' WHERE id = ?"
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_template_por_id", db_conn, sql, (tpl_id,))
    with pytest.raises(ValueError, match="Apenas modelos aprovados"):
        svc.atualizar_finalidade_template(tpl_id, "lembrete_consulta", db_conn)
    assert _finalidade_do_template(db_conn, tpl_id) is None


def test_vincular_finalidade_confere_o_corpo_dentro_da_transacao(db_conn, monkeypatch):
    tpl_id = _inserir_template(db_conn, "lembrete_mudou", _comps_com_botao("{{1}} {{2}} {{3}} {{4}}", None))
    sql = "UPDATE wapp_templates SET componentes = ? WHERE id = ?"
    params = (_comps_com_botao("Sem variáveis", None), tpl_id)
    outro_pedido_na_leitura(monkeypatch, svc.repo, "buscar_template_por_id", db_conn, sql, params)
    with pytest.raises(ValueError, match="possui 0 variáveis"):
        svc.atualizar_finalidade_template(tpl_id, "lembrete_consulta", db_conn)
    assert _finalidade_do_template(db_conn, tpl_id) is None


# Item 1.122 do painel Achados de Uso: o despachante compara datetime(agendado_para), que é NULL para texto inválido.


async def test_criar_recusa_data_de_envio_invalida(db_conn):
    pessoa_id = _seed(db_conn)
    dados = {
        "pessoa_id": pessoa_id,
        "corpo": "Olá",
        "tipo": "texto",
        "numero_destino": "+5511999999999",
        "agendado_para": "2030-12-31T25:00",
    }
    with pytest.raises(ValueError, match="Data e hora inválidas no campo envio"):
        await svc.criar(dados, 1, db_conn)
    assert db_conn.execute("SELECT COUNT(*) FROM mensagem_fila").fetchone()[0] == 0


def test_reagendar_recusa_data_fora_do_formato_da_tela(db_conn):
    pessoa_id = _seed(db_conn)
    msg_id = _inserir_msg(db_conn, pessoa_id, status="pendente")
    antes = db_conn.execute("SELECT agendado_para FROM mensagem_fila WHERE id = ?", (msg_id,)).fetchone()[0]
    with pytest.raises(ValueError, match="Data e hora inválidas no campo envio"):
        svc.reagendar(msg_id, "20301231T1000", db_conn)
    depois = db_conn.execute("SELECT agendado_para FROM mensagem_fila WHERE id = ?", (msg_id,)).fetchone()[0]
    assert depois == antes


# Item 24.124: na fila, hora vazia, igual ou anterior à da submissão vira a hora da submissão.


def _mensagem_com_hora(pessoa_id, agendado_para):
    return {
        "pessoa_id": pessoa_id,
        "corpo": "Olá",
        "tipo": "texto",
        "numero_destino": "+5511999999999",
        "agendado_para": agendado_para,
    }


@pytest.mark.parametrize("enviada", [None, "", "2026-12-04T10:00", "2026-12-04T10:30"])
async def test_criar_sem_hora_futura_sai_na_hora_da_submissao(db_conn, monkeypatch, enviada):
    monkeypatch.setattr(svc, "_agora", lambda: datetime(2026, 12, 4, 10, 30, 15))
    pessoa_id = _seed(db_conn)
    msg_id = await svc.criar(_mensagem_com_hora(pessoa_id, enviada), 1, db_conn)
    row = db_conn.execute("SELECT agendado_para FROM mensagem_fila WHERE id=?", (msg_id,)).fetchone()
    assert row["agendado_para"] == "2026-12-04T10:30:15"


async def test_criar_com_hora_futura_fica_programada(db_conn, monkeypatch):
    monkeypatch.setattr(svc, "_agora", lambda: datetime(2026, 12, 4, 10, 30, 15))
    pessoa_id = _seed(db_conn)
    msg_id = await svc.criar(_mensagem_com_hora(pessoa_id, "2026-12-04T10:31"), 1, db_conn)
    row = db_conn.execute("SELECT agendado_para FROM mensagem_fila WHERE id=?", (msg_id,)).fetchone()
    assert row["agendado_para"] == "2026-12-04T10:31"
