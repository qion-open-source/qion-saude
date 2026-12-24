import scripts.check_backend_conformance as cbc


# Item 17.35: a pasta de dados (pasta_quion, caminho_banco) é calculada na hora do uso, nunca no import do módulo:
# a fixture autouse _quion_data_dir_isolado troca QUION_DATA_DIR depois que os módulos de app/ já foram importados.
# A regra é a BR16 de scripts/check_backend_conformance.py (item 17.46); este teste a roda sobre app/.
def test_app_nao_calcula_pasta_de_dados_no_import():
    cbc.violations.clear()
    try:
        cbc.check_br16()
        assert cbc.violations["BR16"] == []
    finally:
        cbc.violations.clear()
