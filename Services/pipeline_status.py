"""Consultas de status do pipeline de dados (somente leitura).

O Econom.IA apenas apresenta o estado do banco que recebe; nenhuma função
daqui coleta ou atualiza dados.
"""

import pandas as pd
from sqlalchemy import text

from Services.database import obter_engine

# Lista fixa de tabelas monitoradas. Como nenhum nome vem de entrada do usuário,
# é seguro usá-los diretamente no SQL abaixo.
TABELAS_MONITORADAS = {
    "dolar": "Dólar",
    "selic": "SELIC",
    "ipca": "IPCA",
    "indicadores_mensais": "Indicadores mensais",
}


def verificar_conexao(engine=None):
    """Testa a conexão com o SQLite sem lançar exceção.

    Retorna um dict com: conectado (bool), somente_leitura (bool) e erro (str | None).
    """
    try:
        if engine is None:
            engine = obter_engine()
        with engine.connect() as conexao:
            # SELECT 1 confirma que o banco responde.
            conexao.execute(text("SELECT 1")).scalar()
            # PRAGMA query_only = 1 confirma que a trava de somente leitura está ativa.
            query_only = conexao.execute(text("PRAGMA query_only")).scalar()
        return {"conectado": True, "somente_leitura": query_only == 1, "erro": None}
    except Exception as exc:
        # Guarda o tipo do erro junto com a mensagem para facilitar o diagnóstico na página.
        return {"conectado": False, "somente_leitura": False, "erro": f"{type(exc).__name__}: {exc}"}


def resumo_tabelas(engine=None):
    """Retorna um DataFrame com registros, primeira e última data de cada tabela monitorada."""
    if engine is None:
        engine = obter_engine()
    linhas = []
    with engine.connect() as conexao:
        for tabela, nome in TABELAS_MONITORADAS.items():
            # Uma consulta por tabela: total de linhas e intervalo de datas disponível.
            total, primeira, ultima = conexao.execute(
                text(f'SELECT COUNT(*), MIN(data), MAX(data) FROM "{tabela}"')
            ).one()
            linhas.append(
                {
                    "tabela": tabela,
                    "indicador": nome,
                    "registros": int(total),
                    # As datas vêm como texto do SQLite; convertemos para datetime (NaT se vazia).
                    "primeira_data": pd.to_datetime(primeira) if primeira else pd.NaT,
                    "ultima_data": pd.to_datetime(ultima) if ultima else pd.NaT,
                }
            )
    return pd.DataFrame(linhas)
