import ast
from pathlib import Path

_PASTA = Path(__file__).parent.parent.parent.parent / "app" / "services" / "implantacao"
_DADO_PESSOAL = {"cpf", "bruto", "telefone", "data_nascimento", "email", "nome_completo"}


# Item 24.66: a mensagem de ocorrência da importação não leva dado pessoal (CPF, data de nascimento, telefone,
# e-mail, nome); a linha e o campo levam ao valor no CSV. Variável com esses nomes dentro de f-string é recusada.
def test_fstrings_da_importacao_nao_interpolam_dado_pessoal():
    achados = []
    for caminho in sorted(_PASTA.glob("*.py")):
        for no in ast.walk(ast.parse(caminho.read_text(encoding="utf-8"))):
            if isinstance(no, ast.FormattedValue) and isinstance(no.value, ast.Name) and no.value.id in _DADO_PESSOAL:
                achados.append(f"{caminho.name}:{no.lineno} {no.value.id}")
    assert achados == []
