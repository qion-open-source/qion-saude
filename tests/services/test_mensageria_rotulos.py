from app.services import mensageria as svc


def test_rotulo_de_mensagem_recebida_sem_texto():
    assert svc.rotulo_recebida("audio") == "[Áudio]"
    assert svc.rotulo_recebida("unknown") == "[Mensagem de tipo não suportado]"
    assert svc.rotulo_recebida("text") == ""
    assert svc.rotulo_recebida(None) == ""


def test_conversa_mostra_rotulo_na_bolha_de_recebida_sem_texto(db_conn):
    db_conn.execute(
        "INSERT INTO wapp_mensagens_recebidas (wamid, de_numero, tipo_mensagem, payload_raw, timestamp_wapp)"
        " VALUES ('w-audio', '+5511977776666', 'audio', '{}', '0')"
    )
    db_conn.commit()
    conversa = svc.obter_conversa(None, "+5511977776666", 1, db_conn)
    assert [m["preview"] for m in conversa["mensagens"]] == ["[Áudio]"]
