#!/usr/bin/env bash
# Executa o Python do venv do projeto; sem venv avisa e sai com QION_SEM_VENV_SAIDA (padrão 2), sem usar o python do PATH.
set -u
raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
for candidato in "$raiz/.venv/Scripts/python.exe" "$raiz/.venv/bin/python"; do
  if [ -f "$candidato" ]; then
    exec "$candidato" "$@"
  fi
done
echo "QiON: venv não encontrado em $raiz/.venv — crie com 'python -m venv .venv' e instale requirements.txt e requirements-dev.txt." >&2
exit "${QION_SEM_VENV_SAIDA:-2}"
