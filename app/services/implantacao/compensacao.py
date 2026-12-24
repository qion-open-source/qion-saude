import json
from pathlib import Path


def caminho_manifesto(lote_id: int, pasta_dados: Path) -> Path:
    return pasta_dados / f"implantacao_{lote_id}.compensacao.json"


def ler(manifesto_path: Path) -> list[str]:
    if not manifesto_path.is_file():
        return []
    return json.loads(manifesto_path.read_text(encoding="utf-8"))


def registrar(manifesto_path: Path, arquivos: list[str]) -> None:
    manifesto_path.parent.mkdir(parents=True, exist_ok=True)
    manifesto_path.write_text(json.dumps(arquivos), encoding="utf-8")


def limpar_arquivos(arquivos: list[str]) -> None:
    for caminho in arquivos:
        Path(caminho).unlink(missing_ok=True)
