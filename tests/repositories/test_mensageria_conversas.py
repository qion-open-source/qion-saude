from datetime import timedelta

from app.repositories import mensageria as repo
from app.utils import agora


def _pessoa(conn, nome, telefone):
    cur = conn.execute("INSERT INTO pessoas (nome_completo, telefone) VALUES (?, ?)", (nome, telefone))
    conn.commit()
    return cur.lastrowid


def _recebida(conn, wamid, de_numero, pessoa_id=None, bsuid=None, perfil_nome=None):
    conn.execute(
        "INSERT INTO wapp_mensagens_recebidas (wamid, de_numero, pessoa_id, tipo_mensagem, conteudo, payload_raw, "
        "timestamp_wapp, bsuid, perfil_nome) VALUES (?, ?, ?, 'text', ?, '{}', '0', ?, ?)",
        (wamid, de_numero, pessoa_id, f"Oi de {wamid}", bsuid, perfil_nome),
    )
    conn.commit()


def _chaves(busca, conn):
    return [c["chave"] for c in repo.listar_conversas(busca, 0, 10, conn)]


def _historico(pessoa_id, numero, conn):
    return sorted(h["corpo"] for h in repo.buscar_historico_conversa(pessoa_id, numero, conn))


def test_busca_acha_o_nome_do_perfil_de_numero_nao_cadastrado(db_conn):
    _recebida(db_conn, "w1", "+5511977776666", perfil_nome="Maria José")
    _recebida(db_conn, "w2", "+5511955554444", perfil_nome="Bruno")
    assert _chaves("maria jose", db_conn) == ["n:+5511977776666"]
    assert repo.contar_conversas("maria jose", db_conn) == 1


def test_busca_acha_o_nome_do_perfil_de_quem_chega_sem_numero(db_conn):
    _recebida(db_conn, "w1", "", bsuid="US.111", perfil_nome="Ana")
    assert _chaves("ana", db_conn) == ["u:US.111"]
    assert repo.contar_conversas("ana", db_conn) == 1


def test_busca_pelo_perfil_ignora_conversa_de_pessoa_cadastrada(db_conn):
    pid = _pessoa(db_conn, "Carlos Souza", "+5511988887777")
    _recebida(db_conn, "w1", "+5511988887777", pessoa_id=pid, perfil_nome="Maria")
    assert _chaves("maria", db_conn) == []
    assert _chaves("carlos", db_conn) == [f"p:{pid}"]


def test_historico_da_pessoa_traz_recebida_do_numero_antigo(db_conn):
    pid = _pessoa(db_conn, "Ana Lima", "+5511988887777")
    _recebida(db_conn, "w1", "+5511900001111", pessoa_id=pid)
    _recebida(db_conn, "w2", "+5511988887777", pessoa_id=pid)
    assert _historico(pid, "+5511988887777", db_conn) == ["Oi de w1", "Oi de w2"]


def test_historico_da_pessoa_nao_traz_recebida_de_outra_pessoa(db_conn):
    pid = _pessoa(db_conn, "Ana Lima", "+5511988887777")
    outra = _pessoa(db_conn, "Bruno Dias", "+5511900001111")
    _recebida(db_conn, "w1", "+5511900001111", pessoa_id=outra)
    _recebida(db_conn, "w2", "+5511988887777", pessoa_id=pid)
    assert _historico(pid, "+5511988887777", db_conn) == ["Oi de w2"]


def test_historico_sem_pessoa_continua_pelo_numero(db_conn):
    pid = _pessoa(db_conn, "Ana Lima", "+5511988887777")
    _recebida(db_conn, "w1", "+5511988887777", pessoa_id=pid)
    _recebida(db_conn, "w2", "+5511977776666")
    assert _historico(None, "+5511977776666", db_conn) == ["Oi de w2"]


# ── Item 3.41: o chat só mostra a enviada que já saiu para envio ─────────────


def _usuario(conn):
    pessoa = conn.execute("INSERT INTO pessoas (nome_completo) VALUES ('CLINICO')").lastrowid
    cur = conn.execute("INSERT INTO usuarios (pessoa_id, email, senha_hash) VALUES (?, 'c@c.com', 'h')", (pessoa,))
    conn.commit()
    return cur.lastrowid


def _hora_local(horas):
    return (agora() + timedelta(hours=horas)).strftime("%Y-%m-%dT%H:%M:%S")


def _enviada(conn, pessoa_id, corpo, **campos):
    dados = {"status": "enviado", "agendado_para": _hora_local(0), "tentativas": 0, **campos}
    usuario_id = conn.execute("SELECT MIN(id) FROM usuarios").fetchone()[0] or _usuario(conn)
    colunas = ", ".join(dados)
    marcadores = ", ".join("?" for _ in dados)
    conn.execute(
        f"INSERT INTO mensagem_fila (usuario_id, pessoa_id, corpo, numero_destino, {colunas}) "
        f"VALUES (?, ?, ?, '+5511988887777', {marcadores})",
        (usuario_id, pessoa_id, corpo, *dados.values()),
    )
    conn.commit()


def test_chat_esconde_enviada_agendada_para_o_futuro(db_conn):
    pid = _pessoa(db_conn, "Ana Lima", "+5511988887777")
    _enviada(db_conn, pid, "já saiu")
    _enviada(db_conn, pid, "lembrete", status="pendente", agendado_para=_hora_local(48))
    _enviada(db_conn, pid, "daqui a 1 hora", status="pendente", agendado_para=_hora_local(1))
    assert _historico(pid, "+5511988887777", db_conn) == ["já saiu"]


def test_chat_mostra_pendente_cuja_hora_ja_chegou_e_a_que_esta_em_nova_tentativa(db_conn):
    pid = _pessoa(db_conn, "Ana Lima", "+5511988887777")
    _enviada(db_conn, pid, "resposta na fila", status="pendente")
    _enviada(db_conn, pid, "atrasada", status="pendente", agendado_para=_hora_local(-1))
    _enviada(db_conn, pid, "processando", status="processando")
    _enviada(db_conn, pid, "nova tentativa", status="pendente", agendado_para=_hora_local(1), tentativas=1)
    esperado = ["atrasada", "nova tentativa", "processando", "resposta na fila"]
    assert _historico(pid, "+5511988887777", db_conn) == esperado


def test_chat_esconde_cancelada_antes_de_sair_e_mostra_a_cancelada_pelo_despachante(db_conn):
    pid = _pessoa(db_conn, "Ana Lima", "+5511988887777")
    _enviada(db_conn, pid, "desmarcada", status="cancelado", cancelado_em="2026-11-20 10:00:00")
    _enviada(db_conn, pid, "sem consentimento", status="cancelado")
    _enviada(db_conn, pid, "fora do WhatsApp", status="cancelado", tentativas=1)
    assert _historico(pid, "+5511988887777", db_conn) == ["fora do WhatsApp", "sem consentimento"]


def test_lista_e_contagem_ignoram_conversa_so_com_mensagem_futura(db_conn):
    so_futura = _pessoa(db_conn, "Ana Lima", "+5511988887777")
    com_enviada = _pessoa(db_conn, "Bruno Dias", "+5511900001111")
    _enviada(db_conn, so_futura, "lembrete", status="pendente", agendado_para=_hora_local(48))
    _enviada(db_conn, com_enviada, "já saiu")
    assert _chaves(None, db_conn) == [f"p:{com_enviada}"]
    assert repo.contar_conversas(None, db_conn) == 1


def test_previa_da_conversa_e_a_ultima_mensagem_que_ja_saiu(db_conn):
    pid = _pessoa(db_conn, "Ana Lima", "+5511988887777")
    _enviada(db_conn, pid, "já saiu", criado_em="2026-01-01 10:00:00")
    _enviada(db_conn, pid, "lembrete", status="pendente", agendado_para=_hora_local(48))
    assert [c["previa"] for c in repo.listar_conversas(None, 0, 10, db_conn)] == ["já saiu"]


def test_historico_segue_a_hora_de_envio(db_conn):
    pid = _pessoa(db_conn, "Ana Lima", "+5511988887777")
    _enviada(db_conn, pid, "lembrete", criado_em="2026-01-01 10:00:00", enviado_em="2026-01-03 10:00:00")
    _enviada(db_conn, pid, "resposta", criado_em="2026-01-02 10:00:00", enviado_em="2026-01-02 10:00:00")
    historico = repo.buscar_historico_conversa(pid, "+5511988887777", db_conn)
    assert [h["corpo"] for h in historico] == ["lembrete", "resposta"]


def test_historico_filtra_antes_do_limite(db_conn):
    pid = _pessoa(db_conn, "Ana Lima", "+5511988887777")
    _enviada(db_conn, pid, "já saiu", criado_em="2026-01-01 10:00:00")
    for i in range(3):
        _enviada(db_conn, pid, f"lembrete {i}", status="pendente", agendado_para=_hora_local(24 + i))
    historico = repo.buscar_historico_conversa(pid, "+5511988887777", db_conn, limite=2)
    assert [h["corpo"] for h in historico] == ["já saiu"]
