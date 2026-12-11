"""Acesso centralizado ao banco SQLite do Econom.IA, sempre em modo somente leitura.

Este módulo é propositalmente leve: não carrega .env, LangChain nem OpenRouter.
Assim, páginas como o Pipeline consultam o banco sem depender do agente de IA.
A coleta e a atualização do economia.db são feitas por outro projeto.
"""

import sqlite3
from functools import lru_cache
from pathlib import Path

from sqlalchemy import create_engine

# Caminho absoluto calculado a partir deste arquivo: funciona em qualquer diretório de execução.
DB_PATH = Path(__file__).resolve().parent.parent / "database" / "economia.db"


def criar_engine_somente_leitura(caminho_db=DB_PATH):
    """Cria um engine SQLAlchemy que só consegue ler o arquivo SQLite.

    Duas travas independentes:
    - mode=ro: o próprio SQLite abre o arquivo sem permissão de escrita;
    - PRAGMA query_only: a conexão recusa qualquer comando que altere dados.
    """
    caminho = Path(caminho_db).resolve()

    # Falha cedo e com mensagem clara se o banco não existir
    # (sem isso, o SQLite só reclamaria na primeira consulta).
    if not caminho.is_file():
        raise FileNotFoundError(f"Banco de dados não encontrado: {caminho}")

    # as_uri() gera um URI válido mesmo com espaços ou letra de unidade (D:/...).
    uri = f"{caminho.as_uri()}?mode=ro"

    def _conectar():
        # check_same_thread=False: o Streamlit executa as páginas em threads diferentes.
        conexao = sqlite3.connect(uri, uri=True, check_same_thread=False)
        conexao.execute("PRAGMA query_only = ON")
        return conexao

    # "sqlite://" + creator: o SQLAlchemy usa nossa função para abrir cada conexão.
    return create_engine("sqlite://", creator=_conectar)


@lru_cache(maxsize=1)
def obter_engine():
    """Retorna um único engine somente leitura, criado na primeira chamada e reutilizado depois."""
    return criar_engine_somente_leitura(DB_PATH)
