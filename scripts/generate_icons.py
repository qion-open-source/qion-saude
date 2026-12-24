"""
Gera os arquivos de marca usados pelo sistema a partir do kit oficial da marca QiON.
Fontes: app/static/img/marca/qion-icone-ciano.png e qion-marca-principal-ciano.png (kit oficial —
        ver docs/prompt_identidade_visual_qion.md)
Saídas, em app/static/img/marca/ (nomes neutros; um fork troca a pasta por QUION_MARCA_DIR):
  icone.png    — cópia do ícone (menu lateral e barra do celular)
  logo.png     — cópia da marca principal (telas de acesso)
  favicon.png  — 32x32 para aba do navegador (<link rel="icon">)
  icon-192.png — 192x192 para /manifest.webmanifest
  icon-512.png — 512x512 para /manifest.webmanifest
"""

import shutil
from pathlib import Path

from PIL import Image

MARCA = Path(__file__).parent.parent / "app" / "static" / "img" / "marca"
MASTER = MARCA / "qion-icone-ciano.png"
MARCA_PRINCIPAL = MARCA / "qion-marca-principal-ciano.png"


def main() -> None:
    for fonte in (MASTER, MARCA_PRINCIPAL):
        if not fonte.exists():
            raise FileNotFoundError(f"Arquivo do kit da marca não encontrado: {fonte}")

    shutil.copyfile(MASTER, MARCA / "icone.png")
    print("[OK] icone.png copiado")
    shutil.copyfile(MARCA_PRINCIPAL, MARCA / "logo.png")
    print("[OK] logo.png copiado")

    img = Image.open(MASTER).convert("RGBA")

    # favicon.png — 32x32 (aba do navegador)
    img.resize((32, 32), Image.LANCZOS).save(MARCA / "favicon.png", format="PNG")
    print("[OK] favicon.png gerado (32x32)")

    # icon-192.png e icon-512.png (PWA / manifesto)
    img.resize((192, 192), Image.LANCZOS).save(MARCA / "icon-192.png", format="PNG")
    print("[OK] icon-192.png gerado (192x192)")

    img.resize((512, 512), Image.LANCZOS).save(MARCA / "icon-512.png", format="PNG")
    print("[OK] icon-512.png gerado (512x512)")


if __name__ == "__main__":
    main()
