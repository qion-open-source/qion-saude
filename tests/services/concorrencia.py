import sqlite3


def outro_pedido_na_leitura(monkeypatch, modulo, nome, conn, sql, params, na_chamada=1):
    original = getattr(modulo, nome)
    chamadas = []

    def leitura(*args, **kwargs):
        chamadas.append(args)
        resultado = original(*args, **kwargs)
        if len(chamadas) == na_chamada:
            # a escrita do outro pedido, feita entre a conferência de fora e o BEGIN IMMEDIATE
            conn.execute(sql, params)
            conn.commit()
        return resultado

    monkeypatch.setattr(modulo, nome, leitura)


class _BancoOcupado:
    # Item 19.118: as fixtures em memória não aceitam uma 2ª conexão que segure a trava; aqui o BEGIN IMMEDIATE
    # falha como falharia com o banco ocupado além da espera.
    def __init__(self, conn):
        self._conn = conn

    def __getattr__(self, nome):
        return getattr(self._conn, nome)

    def execute(self, sql, *args):
        if sql == "BEGIN IMMEDIATE":
            raise sqlite3.OperationalError("database is locked")
        return self._conn.execute(sql, *args)


def banco_ocupado_na_gravacao(conn):
    return _BancoOcupado(conn)
