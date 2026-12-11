import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from sqlalchemy import text

from Services import database

RAIZ = Path(__file__).resolve().parent.parent

# Módulos que o Pipeline NÃO pode carregar: o agente de IA e suas dependências.
MODULOS_PROIBIDOS = ["Services.sql_agent", "langchain", "langchain_openai", "langchain_community", "openai"]


def _modulos_carregados(codigo):
    """Executa `codigo` num Python novo e devolve os módulos proibidos que ficaram carregados.

    Um processo separado garante que nada importado por outros testes interfira no resultado.
    """
    verificacao = (
        f"{codigo}\n"
        "import sys, json\n"
        f"proibidos = {MODULOS_PROIBIDOS!r}\n"
        "print(json.dumps([m for m in proibidos if m in sys.modules]))\n"
    )
    saida = subprocess.run(
        [sys.executable, "-c", verificacao],
        cwd=RAIZ, capture_output=True, text=True, timeout=180, check=True,
    )
    return json.loads(saida.stdout.strip().splitlines()[-1])


class DatabaseTests(unittest.TestCase):
    def test_caminho_aponta_para_o_banco_do_projeto(self):
        self.assertEqual(database.DB_PATH, RAIZ / "database" / "economia.db")
        self.assertTrue(database.DB_PATH.is_file())

    def test_obter_engine_reutiliza_a_mesma_instancia(self):
        self.assertIs(database.obter_engine(), database.obter_engine())

    def test_engine_padrao_e_somente_leitura(self):
        with database.obter_engine().connect() as conexao:
            self.assertEqual(conexao.execute(text("PRAGMA query_only")).scalar(), 1)

    def test_banco_inexistente_gera_erro_claro(self):
        with tempfile.TemporaryDirectory() as pasta:
            with self.assertRaises(FileNotFoundError):
                database.criar_engine_somente_leitura(Path(pasta) / "nao_existe.db")

    def test_escrita_e_recusada_em_copia_do_banco(self):
        # O teste de escrita usa uma CÓPIA temporária, nunca o banco original.
        with tempfile.TemporaryDirectory() as pasta:
            copia = Path(pasta) / "copia economia.db"
            shutil.copyfile(database.DB_PATH, copia)
            engine = database.criar_engine_somente_leitura(copia)
            try:
                for comando in ["DELETE FROM dolar", "UPDATE selic SET selic = 0", "DROP TABLE ipca"]:
                    with self.subTest(comando=comando):
                        with engine.connect() as conexao:
                            with self.assertRaises(Exception) as ctx:
                                conexao.execute(text(comando))
                                conexao.commit()
                        self.assertIn("readonly", str(ctx.exception).replace(" ", "").lower())
            finally:
                engine.dispose()


class IsolamentoDoPipelineTests(unittest.TestCase):
    """Garante que o Pipeline funciona sem carregar o agente, LangChain ou OpenAI."""

    def test_modulos_de_banco_nao_carregam_o_agente(self):
        carregados = _modulos_carregados(
            "import Services.database, Services.pipeline_status\n"
            "Services.pipeline_status.resumo_tabelas()"
        )
        self.assertEqual(carregados, [])

    def test_modulo_de_banco_nao_carrega_dotenv(self):
        saida = subprocess.run(
            [sys.executable, "-c", "import sys, Services.database; print('dotenv' in sys.modules)"],
            cwd=RAIZ, capture_output=True, text=True, timeout=60, check=True,
        )
        self.assertEqual(saida.stdout.strip(), "False")

    def test_pagina_pipeline_executa_sem_carregar_o_agente(self):
        # Roda a página real com o AppTest do Streamlit e confere os módulos carregados depois.
        carregados = _modulos_carregados(
            "from streamlit.testing.v1 import AppTest\n"
            "at = AppTest.from_file('paginas/4_pipeline.py', default_timeout=60).run()\n"
            "assert not at.exception, at.exception\n"
            "assert not at.error, [e.value for e in at.error]\n"
            "assert at.success, 'mensagem de conexão não exibida'"
        )
        self.assertEqual(carregados, [])


if __name__ == "__main__":
    unittest.main()
