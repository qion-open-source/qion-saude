import os
import re
import shutil
import subprocess
import sys
from fnmatch import fnmatch
from pathlib import Path

import pytest

_RAIZ = Path(__file__).parent.parent.parent
_BACKUP = _RAIZ / "deploy" / "backup.sh"
_PASTAS = {
    "ANEXOS_DIR": "anexos",
    "UPLOADS_PERFIL_DIR": "uploads_perfil",
    "DOCUMENTOS_DIR": "documentos",
    "UPLOADS_EDITOR_DIR": "uploads_editor",
    "MIDIAS_WAPP_DIR": "uploads_wapp",
    "MARCA_DIR": "marca",
}
_EXPORT = "    export RCLONE_CONFIG=/etc/qion/rclone.conf"


def _linhas():
    return _BACKUP.read_text(encoding="utf-8").splitlines()


_COPIA_PASTA = (
    '        rsync -a --delete --link-dest="$anterior" "$origem/" "$DEST/$nome/"',
    '        rsync -a --delete "$origem/" "$DEST/$nome/"',
)


def test_copias_do_dia_nao_aninham_na_segunda_execucao():
    linhas = _linhas()
    for linha in _COPIA_PASTA:
        assert linha in linhas
    for variavel, pasta in _PASTAS.items():
        assert f'copiar_pasta "${variavel}" {pasta}' in linhas
        assert not any(f'cp -r "${variavel}/"' in linha for linha in linhas)


def test_arquivo_igual_ao_do_backup_anterior_vira_hardlink_sem_copia_completa():
    linhas = _linhas()
    assert not any(re.search(r"\bcp -a\b", linha) for linha in linhas)
    assert not any("--inplace" in linha for linha in linhas)
    assert 0 <= _indice(linhas, "backup_anterior() {") < _indice(linhas, "copiar_pasta() {")
    assert _indice(linhas, "copiar_pasta() {") < _indice(linhas, 'copiar_pasta "$ANEXOS_DIR" anexos')


def test_backup_anterior_e_o_mais_recente_pelo_nome_inclusive_guarda_com_sufixo():
    texto = _BACKUP.read_text(encoding="utf-8")
    busca = re.search(r'find "\$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d -name "([^"]+)"', texto)
    assert busca is not None
    assert busca.group(1) == "????-??-??*"
    assert '! -path "$DEST" | LC_ALL=C sort -r)' in texto
    for nome in ("2026-11-20", "2026-11-20-pos-importacao", "2026-11-20.0300-cron"):
        assert fnmatch(nome, busca.group(1)), nome
    assert not fnmatch("vacuum", busca.group(1))


def test_copia_a_pasta_das_imagens_do_editor_de_texto():
    linhas = _linhas()
    servico = (_RAIZ / "app" / "services" / "editor_imagens.py").read_text(encoding="utf-8")
    assert 'pasta_quion() / "uploads_editor"' in servico
    assert 'UPLOADS_EDITOR_DIR="$DATA_DIR/uploads_editor"' in linhas
    assert 'copiar_pasta "$UPLOADS_EDITOR_DIR" uploads_editor' in linhas


def test_copia_a_pasta_de_marca_antes_do_fim_do_backup_local():
    linhas = _linhas()
    assert 'MARCA_DIR="/var/qion/marca"' in linhas
    assert 'copiar_pasta "$MARCA_DIR" marca' in linhas
    idx_marca = _indice(linhas, 'copiar_pasta "$MARCA_DIR" marca')
    assert idx_marca < _indice(linhas, 'echo "[$(date -Is)] Backup concluído: $DEST"')


def test_rclone_usa_configuracao_fora_da_arvore_do_git():
    linhas = _linhas()
    assert _EXPORT in linhas
    idx = linhas.index(_EXPORT)
    assert linhas[idx - 1] == 'if [ -z "${RCLONE_CONFIG:-}" ] && [ -f /etc/qion/rclone.conf ]; then'
    assert idx < next(i for i, linha in enumerate(linhas) if "rclone listremotes" in linha)


_HEARTBEAT = 'HEARTBEAT_ARQUIVO="/etc/qion/backup-heartbeat.url"'
_FALHAS = (
    "ERRO: rsync ausente",
    "ERRO: $DEST tem itens sem permissão de escrita",
    "ERRO: integrity_check falhou",
    "AVISO: upload B2 falhou",
    "AVISO: rclone/remote 'b2:' não configurado",
    "AVISO: destino do B2 ausente ou inválido",
)


def _indice(linhas, trecho):
    return next((i for i, linha in enumerate(linhas) if trecho in linha), -1)


def test_heartbeat_le_url_fora_da_arvore_do_git_e_nunca_a_imprime():
    linhas = _linhas()
    assert _HEARTBEAT in linhas
    assert "avisar_heartbeat() {" in linhas
    assert '    [ -r "$HEARTBEAT_ARQUIVO" ] || return 0' in linhas
    assert _indice(linhas, "avisar_heartbeat() {") < _indice(linhas, 'mkdir -p "$DEST"')
    assert not any(re.search(r'echo "[^"]*\$url', linha) for linha in linhas)


def test_heartbeat_de_sucesso_so_depois_do_upload_b2_ok():
    linhas = _linhas()
    idx_ok = _indice(linhas, 'echo "[$(date -Is)] Upload B2 OK"')
    assert idx_ok >= 0
    assert linhas[idx_ok + 1 : idx_ok + 6] == [
        '        if [ -n "$DISCO_CHEIO" ]; then',
        '            avisar_heartbeat /fail "$DISCO_CHEIO"',
        "        else",
        "            avisar_heartbeat",
        "        fi",
    ]
    assert sum(linha.strip() == "avisar_heartbeat" for linha in linhas) == 1


def test_heartbeat_fail_na_integridade_no_upload_e_sem_remote_b2():
    linhas = _linhas()
    for trecho in _FALHAS:
        idx = _indice(linhas, trecho)
        assert idx >= 0, trecho
        assert linhas[idx + 1].strip() == "avisar_heartbeat /fail", trecho
    assert sum(linha.strip() == "avisar_heartbeat /fail" for linha in linhas) == len(_FALHAS)


_DESTINO = 'B2_DESTINO_ARQUIVO="/etc/qion/b2-destino"'
_VALIDA_DESTINO = "grep -Eq '^[A-Za-z0-9-]{6,63}(/[a-z0-9][a-z0-9-]{1,40})?$'"
_COPIA = "    elif enviar_b2; then"
_ENVIO_BANCO = '    rclone copyto "$DEST/qion.db" "b2:$B2_DESTINO/$DATE/qion.db" || return 1'
_ENVIO_ARQUIVOS = '        rclone copy "$DEST/$nome" "b2:$B2_DESTINO/arquivos/$nome/" || return 1'


def test_destino_b2_vem_de_arquivo_fora_da_arvore_do_git_sem_bucket_fixo():
    linhas = _linhas()
    assert _DESTINO in linhas
    assert not any("b2:qion-backup" in linha for linha in linhas)
    assert '    if [ -r "$B2_DESTINO_ARQUIVO" ]; then' in linhas
    assert 0 <= _indice(linhas, _VALIDA_DESTINO) < _indice(linhas, _COPIA)
    assert _indice(linhas, "rclone listremotes") < _indice(linhas, _VALIDA_DESTINO)


_AJUSTA_DONO = '        chown -R --reference="$BACKUP_ROOT" "$DEST" ||'
_SEM_ESCRITA = '[ -n "$(find "$DEST" ! -writable -print -quit 2>/dev/null)" ]'


def test_pasta_do_dia_volta_ao_dono_de_backup_root_quando_roda_como_root():
    linhas = _linhas()
    assert "ajustar_dono() {" in linhas
    assert '    if [ "$(id -u)" -eq 0 ] && [ -d "$DEST" ]; then' in linhas
    assert _AJUSTA_DONO in linhas
    assert 0 <= _indice(linhas, "trap ajustar_dono EXIT") < _indice(linhas, 'mkdir -p "$DEST"')


def test_pasta_do_dia_sem_permissao_para_antes_do_sqlite3():
    linhas = _linhas()
    idx = _indice(linhas, _SEM_ESCRITA)
    assert 0 <= idx < _indice(linhas, 'mkdir -p "$DEST"') < _indice(linhas, 'sqlite3 "$DATA_DIR/qion.db"')
    assert linhas[idx + 3] == "    exit 1"


def test_poda_de_30_dias_pega_copia_com_ponto_e_poupa_sufixo_com_hifen():
    texto = _BACKUP.read_text(encoding="utf-8")
    poda = re.search(r'find "\$BACKUP_ROOT" -maxdepth 1 -type d (.*?) -mtime \+30', texto)
    assert poda is not None
    padroes = re.findall(r'-name "([^"]+)"', poda.group(1))
    assert padroes == ["????-??-??", "????-??-??.*"]
    for nome, podada in (
        ("2026-11-14", True),
        ("2026-11-14.0300-cron", True),
        ("2026-11-14-pre-importacao", False),
        ("2026-11-14-pos-importacao", False),
        ("vacuum", False),
    ):
        assert any(fnmatch(nome, p) for p in padroes) is podada, nome


def test_sem_rsync_para_com_erro_depois_do_banco_e_antes_dos_arquivos():
    linhas = _linhas()
    idx = _indice(linhas, "ERRO: rsync ausente")
    assert _indice(linhas, 'echo "[$(date -Is)] integrity_check OK"') < idx
    assert idx < _indice(linhas, 'copiar_pasta "$ANEXOS_DIR" anexos')
    assert linhas[idx + 2] == "    exit 1"


def test_b2_recebe_o_banco_por_dia_e_os_arquivos_num_caminho_fixo():
    linhas = _linhas()
    assert _ENVIO_BANCO in linhas
    assert _ENVIO_ARQUIVOS in linhas
    assert "    for nome in anexos uploads_perfil documentos uploads_editor uploads_wapp marca; do" in linhas
    assert not any('rclone copy "$DEST" ' in linha for linha in linhas)
    assert 0 <= _indice(linhas, "enviar_b2() {") < _indice(linhas, _COPIA)
    assert not any(re.search(r"rclone (sync|move|delete|purge)", linha) for linha in linhas)


# Item 24.100 do Backlog QiON: aviso de disco quase cheio no mesmo heartbeat do backup.
_SO_LINUX = pytest.mark.skipif(
    not sys.platform.startswith("linux") or not shutil.which("bash"), reason="exige bash no Linux"
)
_CONFERE_DISCO = 'DISCO_CHEIO=$(aviso_disco "$BACKUP_ROOT")'


def _funcao(nome):
    busca = re.search(rf"^{nome}\(\) \{{\n.*?^\}}\n", _BACKUP.read_text(encoding="utf-8"), re.M | re.S)
    assert busca is not None, nome
    return busca.group(0)


def _bash(tmp_path, programa, ambiente_extra):
    ambiente = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", **ambiente_extra}
    return subprocess.run(["bash", "-c", programa], env=ambiente, capture_output=True, text=True)


def test_disco_e_conferido_depois_do_backup_local_e_antes_do_b2():
    linhas = _linhas()
    assert "LIMITE_DISCO_PCT=80" in linhas
    idx = _indice(linhas, _CONFERE_DISCO)
    assert _indice(linhas, 'echo "[$(date -Is)] Backup concluído: $DEST"') < idx < _indice(linhas, "rclone listremotes")
    assert linhas[idx + 1 : idx + 4] == [
        'if [ -n "$DISCO_CHEIO" ]; then',
        '    echo "[$(date -Is)] AVISO: $DISCO_CHEIO" >&2',
        "fi",
    ]


@_SO_LINUX
def test_aviso_de_disco_so_a_partir_do_limite_e_silencioso_se_o_df_falhar(tmp_path):
    falso = tmp_path / "df"
    falso.write_text(
        '#!/bin/sh\n[ -n "$USO_FALSO" ] || exit 1\n'
        'echo "Filesystem 1024-blocks Used Available Capacity Mounted on"\n'
        'echo "/dev/vda1 50000 40000 10000 ${USO_FALSO}% /"\n',
        encoding="utf-8",
    )
    falso.chmod(0o755)
    programa = "LIMITE_DISCO_PCT=80\n" + _funcao("aviso_disco") + "aviso_disco /var/qion/backups\n"
    for uso, esperado in (
        ("86", "disco 86% ocupado em /var/qion/backups (limite 80%)\n"),
        ("80", "disco 80% ocupado em /var/qion/backups (limite 80%)\n"),
        ("79", ""),
        ("", ""),
    ):
        resultado = _bash(tmp_path, "set -euo pipefail\n" + programa, {"USO_FALSO": uso})
        assert resultado.returncode == 0, (uso, resultado.stderr)
        assert resultado.stdout == esperado, uso


@_SO_LINUX
def test_heartbeat_manda_o_texto_junto_do_fail(tmp_path):
    registro = tmp_path / "chamadas"
    falso = tmp_path / "curl"
    falso.write_text(
        f'#!/bin/sh\nfor a in "$@"; do echo "$a"; done >> {registro}\necho "--" >> {registro}\n', encoding="utf-8"
    )
    falso.chmod(0o755)
    url = tmp_path / "heartbeat.url"
    url.write_text("https://hc.example/ping/abc\n", encoding="utf-8")
    programa = (
        f"HEARTBEAT_ARQUIVO={url}\n"
        + _funcao("avisar_heartbeat")
        + 'avisar_heartbeat /fail "disco 86% ocupado"\navisar_heartbeat\n'
    )

    resultado = _bash(tmp_path, programa, {})

    assert resultado.returncode == 0, resultado.stderr
    chamadas = registro.read_text(encoding="utf-8").split("--\n")
    assert "--data-raw\ndisco 86% ocupado\nhttps://hc.example/ping/abc/fail\n" in chamadas[0]
    assert chamadas[1].endswith("--data-raw\n\nhttps://hc.example/ping/abc\n")
