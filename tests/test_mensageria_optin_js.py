# Item 1.116 do painel Achados de Uso: o motivo da revogação fica no modal até o resultado do envio.
from pathlib import Path

_JS = Path(__file__).resolve().parent.parent / "app" / "static" / "js" / "pages" / "mensageria-optin.js"


def _ler() -> str:
    return _JS.read_text(encoding="utf-8")


def test_revogar_fecha_o_modal_so_depois_do_sucesso():
    texto = _ler()
    envio = texto.index("await fetch('/mensageria/optin/revogar'")
    assert texto.count("fecharModal('modal-revogar-optin')") == 1
    assert texto.index("fecharModal('modal-revogar-optin')") > texto.index("if (resp.ok) {", envio)


def test_revogar_avisa_a_falha_de_conexao():
    texto = _ler()
    assert "QiON.UI.showToast(QiON.constants.MSG_ERRO_CONEXAO, 'error');" in texto
    assert "btn.disabled = true;" in texto
    assert "btn.disabled = false;" in texto


def test_reabrir_o_modal_da_mesma_pessoa_mantem_o_motivo():
    texto = _ler()
    assert "if (btn.dataset.pessoaId !== pessoaId || btn.dataset.numero !== numero) {" in texto
