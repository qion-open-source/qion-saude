import hashlib
import importlib
import zipfile

import pytest

from app.services import arquivos_util, importacao_lote, leitura_csv
from app.services.implantacao import (
    common,
    loader_agendamento_anexos,
    loader_agendamento_servicos,
    loader_agendamentos,
    loader_documentos,
    loader_operadoras,
    loader_paciente_anexos,
    loader_pacientes,
    loader_pessoas,
    loader_prontuarios,
    loader_servicos,
    pacote,
)

_LOADERS = {
    "01_pessoas.csv": loader_pessoas,
    "02_pacientes.csv": loader_pacientes,
    "03_servicos.csv": loader_servicos,
    "04_agendamentos.csv": loader_agendamentos,
    "05_agendamento_servicos.csv": loader_agendamento_servicos,
    "06_agendamento_anexos.csv": loader_agendamento_anexos,
    "07_prontuarios.csv": loader_prontuarios,
    "08_documentos.csv": loader_documentos,
    "09_operadoras.csv": loader_operadoras,
    "10_paciente_anexos.csv": loader_paciente_anexos,
}
_CAB_06 = b"agendamento_id_legado;arquivo_origem;nome_original\n"
_CAB_07 = b"id_legado;agendamento_id_legado;paciente_id_legado;conteudo;data_atendimento;hora_inicio;hora_fim\n"
_CAB_08 = b"id_legado;usuario_id_legado;pessoa_id_legado;titulo;tipos_compativeis;conteudo;data_hora_emissao\n"


def _modulo():
    return importlib.import_module("scripts.pre_validar_pacote_implantacao")


def _pacote_valido() -> dict[str, bytes]:
    return {
        "01_pessoas.csv": (
            b"id_legado;cpf;nome_completo;data_nascimento;sexo;email;telefone;"
            b"cep;logradouro;numero;complemento;bairro;cidade;estado\n"
            b"1;52998224725;Fulano de Tal;1990-01-01;M;;;;;;;;;\n"
        ),
        "02_pacientes.csv": b"id_legado;pessoa_id_legado;codigo_legado;observacoes\n10;1;;\n",
        "03_servicos.csv": b"codigo;descricao\nCONS;Consulta\n",
        "04_agendamentos.csv": (
            b"id_legado;usuario_id_legado;paciente_id_legado;data_hora_inicio;data_hora_fim;"
            b"observacoes;status;operadora_id_legado\n"
            b"100;P1;10;2020-01-01 10:00:00;2020-01-01 11:00:00;;concluido;7\n"
        ),
        "05_agendamento_servicos.csv": (
            b"agendamento_id_legado;servico_codigo;quantidade;valor_unitario\n100;CONS;1;150.00\n"
        ),
        "06_agendamento_anexos.csv": _CAB_06 + b"100;100/exame.pdf;exame.pdf\n",
        "07_prontuarios.csv": _CAB_07 + b'500;100;10;"<p>linha 1;</p>\n<p>linha 2</p>";2020-01-01;10:00;11:00\n',
        "08_documentos.csv": _CAB_08 + b"900;P1;1;Atestado;atestado;<p>corpo</p>;2020-01-01 10:00:00\n",
        "09_operadoras.csv": b"id_legado;nome\n7;Operadora Exemplo\n",
        "10_paciente_anexos.csv": (
            b"paciente_id_legado;usuario_id_legado;data_aquisicao;arquivo_origem;nome_original\n"
            b"10;;2020-01-01;foto.jpg;\n"
        ),
        "anexos/100/exame.pdf": b"%PDF-1.4 ficticio",
        "anexos/foto.jpg": b"\xff\xd8\xff ficticio",
    }


def _zip(tmp_path, arquivos: dict[str, bytes], nome: str = "pacote.zip"):
    caminho = tmp_path / nome
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED) as zf:
        for nome_arquivo, conteudo in arquivos.items():
            zf.writestr(nome_arquivo, conteudo)
    return caminho


def _pasta(tmp_path, arquivos: dict[str, bytes]):
    pasta = tmp_path / "pacote"
    for nome_arquivo, conteudo in arquivos.items():
        destino = pasta / nome_arquivo
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(conteudo)
    return pasta


def _erros(problemas):
    return [p for p in problemas if p.severidade == "erro"]


def test_pacote_valido_em_zip_sai_zero(tmp_path, capsys):
    mod = _modulo()
    assert mod.main([str(_zip(tmp_path, _pacote_valido()))]) == 0
    saida = capsys.readouterr().out
    assert "sha256 " in saida
    assert "Chaves de profissional em 04, 08 e 10: 1 " in saida
    assert "Resultado: 0 erro(s), 0 aviso(s)." in saida


def test_pacote_valido_em_pasta_sai_zero(tmp_path, capsys):
    mod = _modulo()
    assert mod.main([str(_pasta(tmp_path, _pacote_valido()))]) == 0
    assert "Resultado: 0 erro(s), 0 aviso(s)." in capsys.readouterr().out


def test_registro_com_quebra_de_linha_informa_registro_e_linha_fisica(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["07_prontuarios.csv"] += b"501;100;10;sem coluna final;2020-01-01;10:00\n"
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    [erro] = _erros(problemas)
    assert (erro.arquivo, erro.registro, erro.linha) == ("07_prontuarios.csv", 3, 4)
    assert erro.tipo.startswith("Número de colunas diferente do cabeçalho")


def test_ponto_e_virgula_sem_aspas_da_erro_de_colunas(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["08_documentos.csv"] = _CAB_08 + b"900;P1;1;Atestado;atestado;<p>a&nbsp;b</p>;2020-01-01 10:00:00\n"
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    [erro] = _erros(problemas)
    assert (erro.arquivo, erro.registro) == ("08_documentos.csv", 2)


def test_arquivo_fora_de_utf8_da_erro(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["03_servicos.csv"] = "codigo;descricao\nCONS;Avaliação\n".encode("cp1252")
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    assert [(p.arquivo, p.tipo) for p in _erros(problemas)] == [
        ("03_servicos.csv", "Arquivo não está em UTF-8 — salve de novo como CSV UTF-8")
    ]


def test_cabecalho_diferente_da_erro(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["09_operadoras.csv"] = b"id;nome\n7;Operadora Exemplo\n"
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    assert [(p.arquivo, p.tipo) for p in _erros(problemas)] == [("09_operadoras.csv", "Cabeçalho diferente do layout")]


def test_arquivos_dentro_de_pasta_no_zip_dao_um_erro_e_seguem_validados(tmp_path):
    mod = _modulo()
    arquivos = {f"exportacao/{nome}": conteudo for nome, conteudo in _pacote_valido().items()}
    problemas, resumo = mod.validar(_zip(tmp_path, arquivos))
    [erro] = _erros(problemas)
    assert erro.arquivo == "(pacote)"
    assert "compacte o conteúdo da pasta" in erro.tipo
    assert resumo["registros"]["04_agendamentos.csv"] == 1


def test_arquivo_obrigatorio_ausente_nao_gera_erros_de_referencia(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    del arquivos["09_operadoras.csv"]
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    assert [(p.arquivo, p.tipo) for p in _erros(problemas)] == [
        ("09_operadoras.csv", "Arquivo obrigatório ausente na raiz do pacote")
    ]


def test_referencia_inexistente_da_erro(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["07_prontuarios.csv"] = _CAB_07 + b"500;100;99;<p>x</p>;2020-01-01;;\n"
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    [erro] = _erros(problemas)
    assert (erro.campo, erro.tipo) == ("paciente_id_legado", "paciente_id_legado não encontrado em 02_pacientes.csv")


def test_servico_fora_do_03_e_aviso(tmp_path, capsys):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["05_agendamento_servicos.csv"] = (
        b"agendamento_id_legado;servico_codigo;quantidade;valor_unitario\n100;OUTRO;1;10.00\n"
    )
    assert mod.main([str(_zip(tmp_path, arquivos))]) == 0
    assert "Resultado: 0 erro(s), 1 aviso(s)." in capsys.readouterr().out


@pytest.mark.parametrize(
    ("linha_06", "tipo_esperado"),
    [
        (b"100;../fora.pdf;fora.pdf\n", "_TIPO_FORA"),
        (b"100;C:/exportacao/exame.pdf;exame.pdf\n", "_TIPO_FORA"),
        (b"100;100\\exame.pdf;exame.pdf\n", "_TIPO_BARRA_INVERTIDA"),
        (b"100;100/EXAME.pdf;exame.pdf\n", "_TIPO_PARECIDO"),
        (b"100;100/exame2.pdf;exame2.pdf\n", "_TIPO_AUSENTE"),
        (b"100;100/exame.pdf;exame.exe\n", "_TIPO_EXTENSAO"),
    ],
)
def test_problemas_de_anexo(tmp_path, linha_06, tipo_esperado):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["06_agendamento_anexos.csv"] = _CAB_06 + linha_06
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    [erro] = _erros(problemas)
    assert (erro.arquivo, erro.registro, erro.tipo) == ("06_agendamento_anexos.csv", 2, getattr(mod, tipo_esperado))


def test_anexo_acima_de_20_mb_da_erro(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["anexos/100/exame.pdf"] = b"%PDF-" + b"0" * mod.MAX_BYTES_ANEXO
    problemas, _resumo = mod.validar(_pasta(tmp_path, arquivos))
    [erro] = _erros(problemas)
    assert erro.tipo == mod._TIPO_TAMANHO


@pytest.mark.parametrize("extensao", [".stl", ".rar", ".mp4"])
def test_stl_rar_e_mp4_tem_limite_de_100_mb(tmp_path, monkeypatch, extensao):
    mod = _modulo()
    monkeypatch.setattr(mod, "MAX_BYTES_ANEXO", 20)
    monkeypatch.setattr(mod, "MAX_BYTES_ANEXO_GRANDE", 50)
    arquivos = _pacote_valido()
    arquivos["06_agendamento_anexos.csv"] = _CAB_06 + f"100;100/modelo{extensao};\n".encode()
    arquivos.pop("anexos/100/exame.pdf")
    arquivos[f"anexos/100/modelo{extensao}"] = b"0" * 40
    problemas, _resumo = mod.validar(_pasta(tmp_path, arquivos))
    assert _erros(problemas) == []
    arquivos[f"anexos/100/modelo{extensao}"] = b"0" * 51
    problemas, _resumo = mod.validar(_pasta(tmp_path / "grande", arquivos))
    [erro] = _erros(problemas)
    assert erro.tipo == mod._TIPO_TAMANHO_GRANDE


def test_nome_com_acento_sem_marca_utf8_avisa_e_nao_acha_o_anexo(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["06_agendamento_anexos.csv"] = _CAB_06 + "100;100/mão.pdf;mão.pdf\n".encode()
    marcador = "100/mXo.pdf"
    arquivos[f"anexos/{marcador}"] = arquivos.pop("anexos/100/exame.pdf")
    caminho = _zip(tmp_path, arquivos)
    # Simula o compactador que grava o nome na página de código do Windows, sem a marca UTF-8.
    caminho.write_bytes(caminho.read_bytes().replace(marcador.encode(), "100/mão.pdf".encode("cp850")))
    problemas, resumo = mod.validar(caminho)
    assert resumo["sem_marca_utf8"] == 1
    assert [(p.severidade, p.tipo) for p in problemas] == [
        ("aviso", mod._TIPO_SEM_MARCA_UTF8),
        ("erro", mod._TIPO_AUSENTE),
        ("aviso", mod._TIPO_ANEXOS_NAO_CITADOS),
    ]


def test_00_no_pacote_gera_aviso(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["00_profissionais.csv"] = b"usuario_id_legado;usuario_id_qion\nP1;1\n"
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    assert [(p.severidade, p.arquivo) for p in problemas] == [("aviso", "00_profissionais.csv")]


def test_campo_maior_que_16_mb_da_erro(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    grande = b'"' + b"x" * (mod.LIMITE_CAMPO_CSV + 1) + b'"'
    arquivos["08_documentos.csv"] = _CAB_08 + b"900;P1;1;Atestado;atestado;" + grande + b";2020-01-01 10:00:00\n"
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    [erro] = _erros(problemas)
    assert (erro.arquivo, erro.registro, erro.tipo) == ("08_documentos.csv", 2, "Campo maior que o limite de 16 MB")


def test_saida_nao_imprime_valores_do_pacote(tmp_path, capsys):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["06_agendamento_anexos.csv"] = _CAB_06 + b"100;100/laudo_fulano.pdf;laudo_fulano.pdf\n"
    arquivos["07_prontuarios.csv"] = _CAB_07 + b"500;100;99;<p>x</p>;2020-01-01;;\n"
    assert mod.main([str(_zip(tmp_path, arquivos))]) == 1
    saida = capsys.readouterr().out
    for valor in ("52998224725", "Fulano", "laudo_fulano", ";99;"):
        assert valor not in saida


def test_pessoa_repetida_no_02_da_erro(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["02_pacientes.csv"] += b"11;1;;\n12;1;;\n"
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    assert [(p.arquivo, p.registro, p.campo, p.tipo) for p in _erros(problemas)] == [
        ("02_pacientes.csv", 3, "pessoa_id_legado", mod._TIPO_PESSOA_REPETIDA),
        ("02_pacientes.csv", 4, "pessoa_id_legado", mod._TIPO_PESSOA_REPETIDA),
    ]


def test_pessoa_ausente_do_01_nao_conta_como_repetida(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["02_pacientes.csv"] += b"11;99;;\n12;99;;\n"
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    tipos = [p.tipo for p in _erros(problemas)]
    assert mod._TIPO_PESSOA_REPETIDA not in tipos
    assert tipos == ["pessoa_id_legado não encontrado em 01_pessoas.csv"] * 2


@pytest.mark.parametrize("fim", [b"2020-01-02 10:00:00", b"2020-01-02 09:59:59"])
def test_fim_nao_posterior_ao_inicio_da_erro(tmp_path, fim):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["04_agendamentos.csv"] += b"101;P1;10;2020-01-02 10:00:00;" + fim + b";;concluido;7\n"
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    assert [(p.arquivo, p.registro, p.campo, p.tipo) for p in _erros(problemas)] == [
        ("04_agendamentos.csv", 3, "data_hora_fim", mod._TIPO_FIM_ANTES_DO_INICIO)
    ]


@pytest.mark.parametrize(
    "linha_04",
    [
        b"101;P1;10;2020-02-30 10:00:00;2020-01-01 09:00:00;;concluido;7\n",
        b"101;P1;10;02/01/2020 10:00;01/01/2020 09:00;;concluido;7\n",
        b"100;P1;10;2020-01-02 10:00:00;2020-01-02 09:00:00;;concluido;7\n",
        b"101;;10;2020-01-02 10:00:00;2020-01-02 09:00:00;;concluido;7\n",
    ],
)
def test_fim_so_e_comparado_quando_o_servidor_compara(tmp_path, linha_04):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["04_agendamentos.csv"] += linha_04
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    assert mod._TIPO_FIM_ANTES_DO_INICIO not in [p.tipo for p in problemas]


def test_regras_novas_saem_sem_valores(tmp_path, capsys):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["02_pacientes.csv"] += b"11;1;;\n"
    arquivos["04_agendamentos.csv"] += b"101;P1;10;2021-03-04 10:00:00;2021-03-04 09:30:00;;concluido;7\n"
    esperadas = [
        f"erro;02_pacientes.csv;3;3;pessoa_id_legado;11;{mod._TIPO_PESSOA_REPETIDA}",
        f"erro;04_agendamentos.csv;3;3;data_hora_fim;101;{mod._TIPO_FIM_ANTES_DO_INICIO}",
    ]
    assert mod.main([str(_zip(tmp_path, arquivos))]) == 1
    saida = capsys.readouterr().out
    for linha in esperadas:
        assert linha in saida
    assert "severidade;arquivo;registro;linha_fisica;campo;chave;tipo" in saida
    assert "2021-03-04" not in saida
    assert "Resultado: 2 erro(s), 0 aviso(s)." in saida


def test_id_legado_vazio_no_02_e_no_04_da_erro(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["02_pacientes.csv"] += b";1;;\n"
    arquivos["04_agendamentos.csv"] += b";P1;10;2020-01-02 10:00:00;2020-01-02 11:00:00;;concluido;7\n"
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    assert [(p.arquivo, p.registro, p.campo, p.tipo) for p in _erros(problemas)] == [
        ("02_pacientes.csv", 3, "id_legado", mod._TIPO_OBRIGATORIO),
        ("04_agendamentos.csv", 3, "id_legado", mod._TIPO_OBRIGATORIO),
    ]


def test_id_legado_repetido_no_04_da_erro_a_partir_da_segunda_vez(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    repetido = b"100;P1;10;2020-01-02 10:00:00;2020-01-02 11:00:00;;concluido;7\n"
    arquivos["04_agendamentos.csv"] += repetido + repetido
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    assert [(p.arquivo, p.registro, p.campo, p.tipo) for p in _erros(problemas)] == [
        ("04_agendamentos.csv", 3, "id_legado", mod._TIPO_ID_DUPLICADO),
        ("04_agendamentos.csv", 4, "id_legado", mod._TIPO_ID_DUPLICADO),
    ]


@pytest.mark.parametrize(
    ("inicio", "fim", "campo"),
    [
        (b"02/01/2020 10:00", b"2020-01-02 11:00:00", "data_hora_inicio"),
        (b"2020-02-30 10:00:00", b"2020-03-01 11:00:00", "data_hora_inicio"),
        (b"2020-01-02 10:00:00", b"2020-01-02", "data_hora_fim"),
        (b"", b"2020-01-02 11:00:00", "data_hora_inicio"),
        (b"2020-01-02", b"2020-01-02", "data_hora_inicio"),
    ],
)
def test_data_fora_do_formato_no_04_da_erro_como_no_servidor(tmp_path, inicio, fim, campo):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["04_agendamentos.csv"] += b"101;P1;10;" + inicio + b";" + fim + b";;concluido;7\n"
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    assert [(p.arquivo, p.registro, p.campo, p.tipo) for p in _erros(problemas)] == [
        ("04_agendamentos.csv", 3, campo, mod._TIPO_DATA_INVALIDA)
    ]


def test_data_so_e_conferida_quando_o_servidor_confere(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["04_agendamentos.csv"] += b"101;;10;ontem;hoje;;concluido;7\n"
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    assert mod._TIPO_DATA_INVALIDA not in [p.tipo for p in problemas]
    assert _erros(problemas) == []


def test_argumentos_invalidos_saem_dois(tmp_path, capsys):
    mod = _modulo()
    nao_zip = tmp_path / "nao_e_zip.zip"
    nao_zip.write_bytes(b"isto nao e um zip")
    assert mod.main([]) == 2
    assert mod.main([str(tmp_path / "nao_existe.zip")]) == 2
    assert mod.main([str(nao_zip)]) == 2
    assert "não é um .zip válido" in capsys.readouterr().out


def test_cabecalhos_e_arquivos_iguais_aos_do_servidor():
    mod = _modulo()
    assert mod.ARQUIVO_DE_PARA == pacote.ARQUIVOS_OBRIGATORIOS[0]
    assert list(mod.CABECALHOS) == pacote.ARQUIVOS_OBRIGATORIOS[1:]
    for nome, loader in _LOADERS.items():
        assert mod.CABECALHOS[nome] == loader._CABECALHO, nome


def test_extensoes_limites_e_tipos_iguais_aos_do_servidor():
    mod = _modulo()
    assert set(arquivos_util.EXTENSAO_PARA_MIME) == mod.EXTENSOES_PERMITIDAS
    assert arquivos_util.MAX_BYTES_POR_ARQUIVO == mod.MAX_BYTES_ANEXO
    assert arquivos_util.MAX_BYTES_ARQUIVO_GRANDE == mod.MAX_BYTES_ANEXO_GRANDE
    assert {arquivos_util.MIME_PERMITIDOS[mime] for mime in arquivos_util.MIMES_ARQUIVO_GRANDE} == mod.EXTENSOES_GRANDES
    assert leitura_csv.LIMITE_CAMPO_CSV == mod.LIMITE_CAMPO_CSV
    assert common._TIPO_ANEXO_FORA == mod._TIPO_FORA
    assert common._TIPO_ANEXO_AUSENTE == mod._TIPO_AUSENTE
    assert common._TIPO_ANEXO_PARECIDO == mod._TIPO_PARECIDO
    assert common.tipo_erro_arquivo("Arquivo 'x' excede o limite de 20 MB") == mod._TIPO_TAMANHO
    assert common.tipo_erro_arquivo("Arquivo 'x' excede o limite de 100 MB") == mod._TIPO_TAMANHO_GRANDE


# Item 24.145: as regras copiadas do servidor são comparadas pelo comportamento em
# tests/services/implantacao/test_paridade_pre_validador.py; aqui ficam só os padrões de data.
def test_padroes_de_data_iguais_aos_do_servidor():
    mod = _modulo()
    assert mod._RE_DATA_HORA.pattern == common._RE_DATA_HORA.pattern
    assert mod._RE_DATA.pattern == common._RE_DATA.pattern


def _sha256_arquivo(caminho) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


def _com_sobra(tmp_path, pasta: bool = False):
    arquivos = _pacote_valido()
    arquivos["anexos/sobra.pdf"] = b"0123456789"
    return arquivos, (_pasta(tmp_path, arquivos) if pasta else _zip(tmp_path, arquivos))


def test_anexos_nao_citados_funcao():
    mod = _modulo()
    assert mod.anexos_nao_citados({"a.pdf": 3, "b.pdf": 4, "C.pdf": 5}, {"a.pdf", "c.pdf"}) == {"b.pdf": 4}


def test_pacote_valido_tem_zero_anexos_nao_citados(tmp_path, capsys):
    mod = _modulo()
    _problemas, resumo = mod.validar(_zip(tmp_path, _pacote_valido()))
    assert resumo.get("anexos_nao_citados") == (0, 0)
    assert mod.main([str(_zip(tmp_path, _pacote_valido(), "outro.zip"))]) == 0
    assert "Anexos em anexos/ que nenhum CSV cita: 0 arquivo(s), 0 bytes" in capsys.readouterr().out


def test_anexo_nao_citado_vira_aviso_com_contagem(tmp_path, capsys):
    mod = _modulo()
    _arquivos, pacote_zip = _com_sobra(tmp_path)
    _problemas, resumo = mod.validar(pacote_zip)
    assert resumo.get("anexos_nao_citados") == (1, 10)
    assert mod.main([str(pacote_zip)]) == 0
    saida = capsys.readouterr().out
    assert "Resultado: 0 erro(s), 1 aviso(s)." in saida
    assert "Anexos em anexos/ que nenhum CSV cita: 1 arquivo(s), 10 bytes" in saida
    assert "sobra" not in saida


def test_tipo_do_aviso_de_anexos_nao_citados(tmp_path, capsys):
    mod = _modulo()
    _arquivos, pacote_zip = _com_sobra(tmp_path)
    assert mod.main([str(pacote_zip)]) == 0
    assert f"aviso;(pacote);;;;;{mod._TIPO_ANEXOS_NAO_CITADOS}" in capsys.readouterr().out


def test_anexo_parecido_nao_conta_como_nao_citado(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["06_agendamento_anexos.csv"] = _CAB_06 + b"100;100/Exame.pdf;exame.pdf\n"
    problemas, resumo = mod.validar(_zip(tmp_path, arquivos))
    assert [p.tipo for p in _erros(problemas)] == [mod._TIPO_PARECIDO]
    assert resumo.get("anexos_nao_citados") == (0, 0)


def test_06_ilegivel_deixa_anexos_nao_citados_sem_conferir(tmp_path, capsys):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["06_agendamento_anexos.csv"] = b"id;arquivo\n100;100/exame.pdf\n"
    _problemas, resumo = mod.validar(_zip(tmp_path, arquivos))
    assert resumo.get("anexos_nao_citados", "ausente") is None
    assert mod.main([str(_zip(tmp_path, arquivos, "outro.zip"))]) == 1
    assert "Anexos em anexos/ que nenhum CSV cita: não conferido (06 ou 10 sem leitura)" in capsys.readouterr().out


def test_anexo_ausente_mostra_chave_do_06(tmp_path, capsys):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["06_agendamento_anexos.csv"] = _CAB_06 + b"100;100/falta.pdf;falta.pdf\n"
    assert mod.main([str(_zip(tmp_path, arquivos))]) == 1
    saida = capsys.readouterr().out
    assert f"erro;06_agendamento_anexos.csv;2;2;arquivo_origem;100;{mod._TIPO_AUSENTE}" in saida
    assert "falta" not in saida


def test_chave_do_registro_com_numero_de_colunas_errado(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["07_prontuarios.csv"] += b"501;100;10;sem coluna final;2020-01-01;10:00\n"
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    [erro] = _erros(problemas)
    assert erro.chave == "501"


def test_problema_de_arquivo_e_de_cabecalho_ficam_sem_chave(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["09_operadoras.csv"] = b"id;nome\n7;Operadora Exemplo\n"
    del arquivos["03_servicos.csv"]
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    assert [p.chave for p in _erros(problemas)] == [None, None]


@pytest.mark.parametrize("em_pasta", [False, True])
def test_copia_sem_anexos_nao_citados(tmp_path, capsys, em_pasta):
    mod = _modulo()
    arquivos, origem = _com_sobra(tmp_path, pasta=em_pasta)
    esperados = [nome for nome in (sorted(arquivos) if em_pasta else arquivos) if nome != "anexos/sobra.pdf"]
    novo = tmp_path / "novo.zip"
    hash_antes = None if em_pasta else _sha256_arquivo(origem)
    assert mod.main([str(origem), "--sem-anexos-nao-citados", str(novo)]) == 0
    saida = capsys.readouterr().out
    assert "Cópia sem anexos não citados: 1 arquivo(s) e 10 bytes de anexos/ fora; " in saida
    assert f"sha256 {_sha256_arquivo(novo)}" in saida
    assert "sobra" not in saida
    assert not (tmp_path / "novo.zip.parcial").exists()
    with zipfile.ZipFile(novo) as zf:
        assert zf.namelist() == esperados
        for nome in esperados:
            assert zf.read(nome) == arquivos[nome]
    if not em_pasta:
        assert _sha256_arquivo(origem) == hash_antes
    problemas, resumo = mod.validar(novo)
    assert resumo.get("anexos_nao_citados") == (0, 0)
    assert problemas == []


def test_copia_mantem_marca_utf8_no_nome_com_acento(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["10_paciente_anexos.csv"] += "10;;2020-01-01;ação.jpg;\n".encode()
    arquivos["anexos/ação.jpg"] = b"\xff\xd8\xff ficticio"
    arquivos["anexos/sobra.pdf"] = b"0123456789"
    novo = tmp_path / "novo.zip"
    assert mod.main([str(_zip(tmp_path, arquivos)), "--sem-anexos-nao-citados", str(novo)]) == 0
    with zipfile.ZipFile(novo) as zf:
        assert zf.getinfo("anexos/ação.jpg").flag_bits & 0x800
        assert zf.read("anexos/ação.jpg") == arquivos["anexos/ação.jpg"]


@pytest.mark.parametrize(
    ("saida", "existente", "trecho"),
    [("novo.zip", True, "já existe"), ("novo.txt", False, "terminar em .zip")],
)
def test_copia_recusa_saida_existente_ou_sem_zip(tmp_path, capsys, saida, existente, trecho):
    mod = _modulo()
    _arquivos, origem = _com_sobra(tmp_path)
    destino = tmp_path / saida
    if existente:
        destino.write_bytes(b"nao mexer")
    assert mod.main([str(origem), "--sem-anexos-nao-citados", str(destino)]) == 2
    assert trecho in capsys.readouterr().out
    assert destino.exists() is existente
    if existente:
        assert destino.read_bytes() == b"nao mexer"


def test_copia_recusa_saida_dentro_da_pasta_do_pacote(tmp_path, capsys):
    mod = _modulo()
    _arquivos, origem = _com_sobra(tmp_path, pasta=True)
    assert mod.main([str(origem), "--sem-anexos-nao-citados", str(origem / "novo.zip")]) == 2
    assert "dentro da pasta do pacote" in capsys.readouterr().out
    assert not (origem / "novo.zip").exists()


@pytest.mark.parametrize("extras", [["--outra", "x.zip"], ["--sem-anexos-nao-citados"]])
def test_copia_recusa_argumentos_errados(tmp_path, capsys, extras):
    mod = _modulo()
    _arquivos, origem = _com_sobra(tmp_path)
    assert mod.main([str(origem), *extras]) == 2
    assert "--sem-anexos-nao-citados" in capsys.readouterr().out


def test_copia_nao_grava_com_pacote_dentro_de_pasta(tmp_path, capsys):
    mod = _modulo()
    arquivos = {f"exportacao/{nome}": conteudo for nome, conteudo in _pacote_valido().items()}
    arquivos["exportacao/anexos/sobra.pdf"] = b"0123456789"
    novo = tmp_path / "novo.zip"
    assert mod.main([str(_zip(tmp_path, arquivos)), "--sem-anexos-nao-citados", str(novo)]) == 1
    saida = capsys.readouterr().out
    assert "Cópia não gravada" in saida
    assert not novo.exists()
    assert not (tmp_path / "novo.zip.parcial").exists()


def _com_pessoas_no_mesmo_telefone(total: int) -> dict[str, bytes]:
    arquivos = _pacote_valido()
    formatos = ("(31) 98429-4661", "5531984294661", "3184294661")
    linhas = "".join(f"{i};;Pessoa {i};;;;{formatos[i % 3]};;;;;;;\n" for i in range(2, 2 + total))
    arquivos["01_pessoas.csv"] += linhas.encode()
    return arquivos


def test_telefone_em_mais_de_5_cadastros_e_aviso_sem_o_numero(tmp_path, capsys):
    mod = _modulo()
    caminho = _zip(tmp_path, _com_pessoas_no_mesmo_telefone(6))
    problemas, _ = mod.validar(caminho)
    assert [(p.severidade, p.arquivo, p.campo, p.chave, p.tipo) for p in problemas] == [
        (
            "aviso",
            "01_pessoas.csv",
            "telefone",
            str(i),
            "Telefone em mais de 5 cadastros do pacote — importado sem telefone",
        )
        for i in range(2, 8)
    ]
    assert mod.main([str(caminho)]) == 0
    assert "98429" not in capsys.readouterr().out


def test_telefone_em_5_cadastros_nao_gera_aviso(tmp_path):
    problemas, _ = _modulo().validar(_zip(tmp_path, _com_pessoas_no_mesmo_telefone(5)))
    assert problemas == []


def test_conteudo_html_entre_aspas_simples_e_aviso(tmp_path):
    arquivos = _pacote_valido()
    arquivos["07_prontuarios.csv"] = _CAB_07 + b"500;100;10;'<p>A</p>';2020-01-01;10:00;11:00\n"
    arquivos["08_documentos.csv"] = _CAB_08 + b"900;P1;1;Atestado;atestado;'<p>corpo</p>';2020-01-01 10:00:00\n"
    problemas, _ = _modulo().validar(_zip(tmp_path, arquivos))
    assert [(p.severidade, p.arquivo, p.campo, p.chave, p.tipo) for p in problemas] == [
        ("aviso", "07_prontuarios.csv", "conteudo", "500", "Conteúdo HTML entre aspas simples — aspas removidas"),
        ("aviso", "08_documentos.csv", "conteudo", "900", "Conteúdo HTML entre aspas simples — aspas removidas"),
    ]


def test_regras_de_telefone_e_de_aspas_iguais_as_do_servidor():
    mod = _modulo()
    assert mod.LIMITE_PESSOAS_POR_TELEFONE == loader_pessoas.LIMITE_PESSOAS_POR_TELEFONE
    assert mod._TIPO_TELEFONE_REPETIDO == loader_pessoas._TIPO_TELEFONE_REPETIDO
    assert mod._TIPO_HTML_ENTRE_ASPAS == importacao_lote.AVISO_HTML_ENTRE_ASPAS
    assert mod._RE_HTML_ENTRE_ASPAS.pattern == importacao_lote.RE_HTML_ENTRE_ASPAS.pattern


# Item 24.31: id_legado vazio ou repetido no 01, 07, 08 e 09 e as datas do 01, 07, 08 e 10, como no servidor.


def test_id_legado_vazio_e_repetido_no_01_07_08_e_09_da_erro(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["01_pessoas.csv"] += b";52998224725;Beltrano;1990-01-01;M;;;;;;;;;\n1;52998224725;Ciclano;;F;;;;;;;;;\n"
    arquivos["07_prontuarios.csv"] += b";100;10;<p>a</p>;2020-01-01;10:00;11:00\n500;100;10;<p>b</p>;2020-01-01;;\n"
    arquivos["08_documentos.csv"] += (
        b";P1;1;Atestado;atestado;<p>a</p>;2020-01-01 10:00:00\n"
        b"900;P1;1;Atestado;atestado;<p>b</p>;2020-01-01 10:00:00\n"
    )
    arquivos["09_operadoras.csv"] += b";Outra\n7;Outra\n"
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    assert [(p.arquivo, p.registro, p.campo, p.tipo) for p in _erros(problemas)] == [
        ("01_pessoas.csv", 3, "id_legado", mod._TIPO_OBRIGATORIO),
        ("01_pessoas.csv", 4, "id_legado", mod._TIPO_ID_DUPLICADO),
        ("07_prontuarios.csv", 3, "id_legado", mod._TIPO_OBRIGATORIO),
        ("07_prontuarios.csv", 4, "id_legado", mod._TIPO_ID_DUPLICADO),
        ("08_documentos.csv", 3, "id_legado", mod._TIPO_OBRIGATORIO),
        ("08_documentos.csv", 4, "id_legado", mod._TIPO_ID_DUPLICADO),
        ("09_operadoras.csv", 3, "id_legado", mod._TIPO_OBRIGATORIO),
        ("09_operadoras.csv", 4, "id_legado", mod._TIPO_ID_DUPLICADO),
    ]


@pytest.mark.parametrize(
    ("arquivo", "linha", "campo", "tipo"),
    [
        ("01_pessoas.csv", b"2;52998224725;Beltrano;1990-02-30;M;;;;;;;;;\n", "data_nascimento", "_TIPO_DATA"),
        ("07_prontuarios.csv", b"501;100;10;<p>x</p>;01/03/2024;10:00;11:00\n", "data_atendimento", "_TIPO_DATA"),
        ("07_prontuarios.csv", b"501;100;10;<p>x</p>;;10:00;11:00\n", "data_atendimento", "_TIPO_OBRIGATORIO"),
        ("08_documentos.csv", b"901;P1;1;T;atestado;<p>c</p>;2020-01-01\n", "data_hora_emissao", "_TIPO_DATA_HORA"),
        ("08_documentos.csv", b"901;P1;1;T;atestado;<p>c</p>;\n", "data_hora_emissao", "_TIPO_OBRIGATORIO"),
        ("10_paciente_anexos.csv", b"10;;2024-02-30;foto.jpg;\n", "data_aquisicao", "_TIPO_DATA_AQUISICAO"),
        ("10_paciente_anexos.csv", b"10;;;foto.jpg;\n", "data_aquisicao", "_TIPO_DATA_AQUISICAO"),
    ],
)
def test_datas_do_01_07_08_e_10_dao_erro_como_no_servidor(tmp_path, arquivo, linha, campo, tipo):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos[arquivo] += linha
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    assert [(p.arquivo, p.registro, p.campo, p.tipo) for p in _erros(problemas)] == [
        (arquivo, 3, campo, getattr(mod, tipo))
    ]


def test_data_de_nascimento_vazia_no_01_nao_da_erro(tmp_path):
    mod = _modulo()
    arquivos = _pacote_valido()
    arquivos["01_pessoas.csv"] += b"2;52998224725;Beltrano;;M;;;;;;;;;\n"
    problemas, _resumo = mod.validar(_zip(tmp_path, arquivos))
    assert _erros(problemas) == []
