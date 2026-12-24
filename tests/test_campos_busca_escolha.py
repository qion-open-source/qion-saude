import re
from pathlib import Path

import pytest

TEMPLATES = Path(__file__).resolve().parents[1] / "app" / "templates"

CAMPOS = [
    ("partials/pacientes/responsaveis.html", "resp-busca", "resp-pessoa-id"),
    ("documentos/editor.html", "pessoa-busca", "pessoa-doc-id"),
    ("partials/profissional/busca_responsavel_campo.html", "profissional-busca", "usuario_id_responsavel"),
    ("atendimento/agendamentos/form.html", "profissional-busca", "usuario_id_responsavel"),
    ("atendimento/agendamentos/form.html", "operadora-busca", "operadora_id"),
    ("atendimento/agendamentos/form.html", "paciente-busca", "paciente_id"),
    ("atendimento/agendamentos/detalhes.html", "conv-paciente-busca", "conv-paciente-id"),
    ("financeiro/lote.html", "operadora-busca", "operadora_id"),
    ("financeiro/transacoes/form.html", "categoria_id-busca", "categoria_id"),
    ("implantacao/mapeamento.html", "mapeamento-busca-{{ loop.index0 }}", "mapeamento-usuario-id-{{ loop.index0 }}"),
]


def _tag_do_input(html: str, id_campo: str) -> str:
    # [^<] atravessa os blocos Jinja do atributo e para no fim da própria tag.
    achado = re.search(rf'<input\b[^<]*?\bid="{re.escape(id_campo)}"[^<]*>', html)
    assert achado, f"input {id_campo} não encontrado"
    return achado.group(0)


@pytest.mark.parametrize(("template", "id_texto", "id_escolha"), CAMPOS)
def test_editar_o_texto_apaga_a_escolha(template, id_texto, id_escolha):
    html = (TEMPLATES / template).read_text(encoding="utf-8")

    _tag_do_input(html, id_escolha)
    assert f'data-escolha-id="#{id_escolha}"' in _tag_do_input(html, id_texto)
