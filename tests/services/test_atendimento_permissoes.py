from datetime import datetime

from app.services.atendimento import calcular_permissoes

_AGORA = datetime(2026, 12, 15, 8, 0, 0)
_INICIO_FUTURO = "2026-12-16T09:00:00"  # amanhã — ainda_futuro=True, antes_do_inicio=True
_TEL_VALIDO = "(11) 91234-5678"


def _ag(telefone, status="agendado", inicio=_INICIO_FUTURO):
    return {
        "status": status,
        "tipo": "atendimento",
        "data_hora_inicio": inicio,
        "paciente_telefone": telefone,
    }


def test_sem_telefone_none():
    b = calcular_permissoes(_ag(None), _AGORA, optin_ativo=True)["botoes"]
    assert b["reenviar_lembrete"] is False
    assert b["reenviar_confirmacao"] is False
    assert b["mostrar_widget_optin"] is False


def test_telefone_vazio():
    b = calcular_permissoes(_ag(""), _AGORA, optin_ativo=True)["botoes"]
    assert b["reenviar_lembrete"] is False
    assert b["reenviar_confirmacao"] is False
    assert b["mostrar_widget_optin"] is False


def test_telefone_invalido():
    b = calcular_permissoes(_ag("123"), _AGORA, optin_ativo=True)["botoes"]
    assert b["reenviar_lembrete"] is False
    assert b["reenviar_confirmacao"] is False
    assert b["mostrar_widget_optin"] is False


def test_telefone_valido_optin_ativo():
    b = calcular_permissoes(
        _ag(_TEL_VALIDO),
        _AGORA,
        optin_ativo=True,
        tem_template_confirmacao=True,
        tem_template_lembrete=True,
    )["botoes"]
    assert b["reenviar_lembrete"] is True
    assert b["reenviar_confirmacao"] is True
    assert b["mostrar_widget_optin"] is False


def test_telefone_valido_sem_optin_agendado():
    b = calcular_permissoes(_ag(_TEL_VALIDO), _AGORA, optin_ativo=False)["botoes"]
    assert b["reenviar_lembrete"] is False
    assert b["reenviar_confirmacao"] is False
    assert b["mostrar_widget_optin"] is True


def test_telefone_valido_sem_optin_confirmado():
    b = calcular_permissoes(_ag(_TEL_VALIDO, status="confirmado"), _AGORA, optin_ativo=False)["botoes"]
    assert b["reenviar_lembrete"] is False
    assert b["reenviar_confirmacao"] is False
    assert b["mostrar_widget_optin"] is True


def test_sem_telefone_sem_optin_nao_exibe_widget():
    b = calcular_permissoes(_ag(None), _AGORA, optin_ativo=False)["botoes"]
    assert b["reenviar_lembrete"] is False
    assert b["reenviar_confirmacao"] is False
    assert b["mostrar_widget_optin"] is False


def test_telefone_valido_optin_ativo_status_concluido():
    ag = _ag(_TEL_VALIDO, status="concluido", inicio="2026-12-10T09:00:00")
    b = calcular_permissoes(ag, _AGORA, optin_ativo=True)["botoes"]
    assert b["reenviar_lembrete"] is False
    assert b["reenviar_confirmacao"] is False
    assert b["mostrar_widget_optin"] is False


# ── D5: regra unificada de reenvio — botões ocultos a partir de início - 1h ──


def test_reenvio_visivel_exatamente_1h_antes_do_inicio():
    ag = _ag(_TEL_VALIDO, inicio="2026-12-15T10:00:00")
    agora = datetime(2026, 12, 15, 9, 0, 0)  # exatamente início - 1h
    b = calcular_permissoes(
        ag,
        agora,
        optin_ativo=True,
        tem_template_confirmacao=True,
        tem_template_lembrete=True,
    )["botoes"]
    assert b["reenviar_lembrete"] is True
    assert b["reenviar_confirmacao"] is True


def test_reenvio_oculto_apos_janela_de_1h_antes_do_inicio():
    ag = _ag(_TEL_VALIDO, inicio="2026-12-15T10:00:00")
    agora = datetime(2026, 12, 15, 9, 30, 0)  # 30 min antes — dentro da janela bloqueada
    b = calcular_permissoes(ag, agora, optin_ativo=True)["botoes"]
    assert b["reenviar_lembrete"] is False
    assert b["reenviar_confirmacao"] is False


def test_reenvio_visivel_muito_alem_de_24h_antes_status_confirmado():
    # D5 unifica a regra também para o status confirmado, sem teto de 24h.
    ag = _ag(_TEL_VALIDO, status="confirmado", inicio="2026-12-20T10:00:00")
    b = calcular_permissoes(
        ag,
        _AGORA,
        optin_ativo=True,
        tem_template_confirmacao=True,
        tem_template_lembrete=True,
    )["botoes"]
    assert b["reenviar_lembrete"] is True
    assert b["reenviar_confirmacao"] is True


# ── Verificação prévia de template WhatsApp (avisos_wapp) ───────────────────


def test_sem_template_confirmacao_oculta_botao_e_exibe_aviso():
    permissoes = calcular_permissoes(
        _ag(_TEL_VALIDO),
        _AGORA,
        optin_ativo=True,
        tem_template_confirmacao=False,
        tem_template_lembrete=True,
    )
    assert permissoes["botoes"]["reenviar_confirmacao"] is False
    assert permissoes["botoes"]["reenviar_lembrete"] is True
    assert permissoes["avisos_wapp"]["template_confirmacao_ausente"] is True
    assert permissoes["avisos_wapp"]["template_lembrete_ausente"] is False


def test_sem_template_lembrete_oculta_botao_e_exibe_aviso():
    permissoes = calcular_permissoes(
        _ag(_TEL_VALIDO),
        _AGORA,
        optin_ativo=True,
        tem_template_confirmacao=True,
        tem_template_lembrete=False,
    )
    assert permissoes["botoes"]["reenviar_lembrete"] is False
    assert permissoes["botoes"]["reenviar_confirmacao"] is True
    assert permissoes["avisos_wapp"]["template_lembrete_ausente"] is True
    assert permissoes["avisos_wapp"]["template_confirmacao_ausente"] is False


def test_avisos_wapp_default_false_sem_telefone():
    # Sem telefone válido, o bloqueio já não é o template — aviso não deve ligar.
    permissoes = calcular_permissoes(_ag(None), _AGORA, optin_ativo=True)
    assert permissoes["avisos_wapp"]["template_confirmacao_ausente"] is False
    assert permissoes["avisos_wapp"]["template_lembrete_ausente"] is False


def test_avisos_wapp_nao_liga_fora_da_janela_de_1h():
    ag = _ag(_TEL_VALIDO, inicio="2026-12-15T10:00:00")
    agora = datetime(2026, 12, 15, 9, 30, 0)  # dentro da janela bloqueada (< início - 1h)
    permissoes = calcular_permissoes(ag, agora, optin_ativo=True)
    assert permissoes["avisos_wapp"]["template_confirmacao_ausente"] is False
    assert permissoes["avisos_wapp"]["template_lembrete_ausente"] is False


def test_avisos_wapp_nao_liga_status_concluido():
    ag = _ag(_TEL_VALIDO, status="concluido", inicio="2026-12-10T09:00:00")
    permissoes = calcular_permissoes(ag, _AGORA, optin_ativo=True)
    assert permissoes["avisos_wapp"]["template_confirmacao_ausente"] is False
    assert permissoes["avisos_wapp"]["template_lembrete_ausente"] is False


# ── Financeiro: registrar_recebimento / pode_editar (tem_operadora) ─────────


def _ag_concluido():
    return _ag(_TEL_VALIDO, status="concluido", inicio="2026-12-10T09:00:00")


def test_registrar_recebimento_disponivel_sem_operadora_sem_receita():
    permissoes = calcular_permissoes(_ag_concluido(), _AGORA, papel="administrador")
    assert permissoes["botoes"]["registrar_recebimento"] is True


def test_registrar_recebimento_bloqueado_com_operadora():
    permissoes = calcular_permissoes(_ag_concluido(), _AGORA, tem_operadora=True, papel="administrador")
    assert permissoes["botoes"]["registrar_recebimento"] is False


def test_registrar_recebimento_bloqueado_com_receita_ativa():
    permissoes = calcular_permissoes(_ag_concluido(), _AGORA, tem_receita_ativa=True, papel="administrador")
    assert permissoes["botoes"]["registrar_recebimento"] is False


def test_registrar_recebimento_bloqueado_para_profissional():
    permissoes = calcular_permissoes(_ag_concluido(), _AGORA, papel="profissional")
    assert permissoes["botoes"]["registrar_recebimento"] is False


# ── Prontuário: botão "prontuario" oculto quando concluído sem registro ─────


def test_prontuario_visivel_quando_concluido_com_prontuario():
    permissoes = calcular_permissoes(_ag_concluido(), _AGORA, tem_prontuario=True)
    assert permissoes["botoes"]["prontuario"] is True


def test_prontuario_oculto_quando_concluido_sem_prontuario():
    permissoes = calcular_permissoes(_ag_concluido(), _AGORA, tem_prontuario=False)
    assert permissoes["botoes"]["prontuario"] is False


def test_prontuario_default_mantem_comportamento_atual_quando_concluido():
    permissoes = calcular_permissoes(_ag_concluido(), _AGORA)
    assert permissoes["botoes"]["prontuario"] is True


def test_prontuario_sempre_visivel_em_atendimento_independente_de_tem_prontuario():
    ag = _ag(_TEL_VALIDO, status="em_atendimento", inicio="2026-12-10T09:00:00")
    assert calcular_permissoes(ag, _AGORA, tem_prontuario=False)["botoes"]["prontuario"] is True
    assert calcular_permissoes(ag, _AGORA, tem_prontuario=True)["botoes"]["prontuario"] is True


def test_pode_editar_servico_bloqueado_com_operadora():
    ag = _ag(_TEL_VALIDO, status="em_atendimento", inicio="2026-12-10T09:00:00")
    permissoes = calcular_permissoes(ag, _AGORA, tem_operadora=True)
    assert permissoes["servicos_crud"]["pode_editar"] is False


def test_pode_editar_servico_permitido_sem_operadora():
    ag = _ag(_TEL_VALIDO, status="em_atendimento", inicio="2026-12-10T09:00:00")
    permissoes = calcular_permissoes(ag, _AGORA, tem_operadora=False)
    assert permissoes["servicos_crud"]["pode_editar"] is True
