import hashlib
from pathlib import Path

from app.services.implantacao.parser import ErroArquivoPacote

ARQUIVOS_OBRIGATORIOS = [
    "00_profissionais.csv",
    "01_pessoas.csv",
    "02_pacientes.csv",
    "03_servicos.csv",
    "04_agendamentos.csv",
    "05_agendamento_servicos.csv",
    "06_agendamento_anexos.csv",
    "07_prontuarios.csv",
    "08_documentos.csv",
    "09_operadoras.csv",
    "10_paciente_anexos.csv",
]


def validar_estrutura(pasta: Path) -> None:
    if not pasta.is_dir():
        raise ErroArquivoPacote(f"Pacote não encontrado: {pasta}")
    faltantes = [nome for nome in ARQUIVOS_OBRIGATORIOS if not (pasta / nome).is_file()]
    if faltantes:
        raise ErroArquivoPacote(f"Arquivo(s) obrigatório(s) ausente(s) no pacote: {', '.join(faltantes)}")


def calcular_hash(pasta: Path) -> str:
    hasher = hashlib.sha256()
    for nome in ARQUIVOS_OBRIGATORIOS:
        hasher.update(nome.encode("utf-8"))
        hasher.update((pasta / nome).read_bytes())
    # Item 24.6: anexo trocado muda o pacote; nome e tamanho bastam, sem reler gigabytes de anexos a cada conferência.
    anexos = pasta / "anexos"
    if anexos.is_dir():
        arquivos = (p for p in anexos.rglob("*") if p.is_file())
        for nome, tamanho in sorted((p.relative_to(anexos).as_posix(), p.stat().st_size) for p in arquivos):
            hasher.update(f"anexos/{nome}\0{tamanho}\0".encode())
    return hasher.hexdigest()
