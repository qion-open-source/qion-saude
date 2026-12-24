import os
from pathlib import Path

_CHARS_INVALIDOS_WINDOWS = set('<>:"|?*')


def _validar_path(path: Path) -> Path:
    tail = str(path)[len(path.drive) :]
    if any(c in _CHARS_INVALIDOS_WINDOWS for c in tail):
        raise ValueError(f"Caminho contém caracteres inválidos no Windows: {path}")
    return path


def raiz_projeto() -> Path:
    return Path(__file__).parent.parent.parent


def pasta_quion() -> Path:
    data_dir = os.getenv("QUION_DATA_DIR")
    pasta = _validar_path(Path(data_dir)) if data_dir else raiz_projeto() / "data"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def caminho_banco() -> Path:
    return pasta_quion() / "qion.db"
