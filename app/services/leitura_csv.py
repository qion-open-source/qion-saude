import csv
import io

LIMITE_CAMPO_CSV = 16 * 1024 * 1024

# O limite do módulo csv vale para o processo inteiro; os dois fluxos de importação leem por aqui.
csv.field_size_limit(LIMITE_CAMPO_CSV)


class ErroLeituraCsv(ValueError):
    def __init__(self, numero: int, motivo: str) -> None:
        super().__init__(motivo)
        self.numero = numero
        self.motivo = motivo


def ler_registros(texto: str) -> list[list[str]]:
    leitor = csv.reader(io.StringIO(texto), delimiter=";")
    registros: list[list[str]] = []
    try:
        for registro in leitor:
            registros.append(registro)
    except csv.Error as exc:
        numero = len(registros) + 1
        if "field larger than field limit" in str(exc):
            motivo = "campo maior que o limite de 16 MB"
        else:
            motivo = f"CSV malformado ({exc})"
        raise ErroLeituraCsv(numero, motivo) from exc
    return registros
