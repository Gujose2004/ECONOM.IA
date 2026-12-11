import sqlite3
import tempfile
import unittest
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine

from Services import database
from Services.pipeline_status import TABELAS_MONITORADAS, resumo_tabelas, verificar_conexao


class VerificarConexaoTests(unittest.TestCase):
    def test_conexao_padrao_esta_ativa_e_somente_leitura(self):
        # Sem argumento, usa o engine compartilhado de Services.database.
        status = verificar_conexao()
        self.assertEqual(status, {"conectado": True, "somente_leitura": True, "erro": None})

    def test_falha_de_conexao_e_reportada_sem_excecao(self):
        with tempfile.TemporaryDirectory() as pasta:
            caminho_invalido = Path(pasta) / "pasta_inexistente" / "x.db"
            uri = f"{caminho_invalido.as_uri()}?mode=ro"
            engine = create_engine(
                "sqlite://", creator=lambda: sqlite3.connect(uri, uri=True)
            )
            status = verificar_conexao(engine)
            engine.dispose()
        self.assertFalse(status["conectado"])
        # A mensagem inclui o tipo do erro para facilitar o diagnóstico.
        self.assertIn("OperationalError", status["erro"])


class ResumoTabelasTests(unittest.TestCase):
    """Apenas leitura do banco real, pelo engine somente leitura de Services.database."""

    @classmethod
    def setUpClass(cls):
        cls.resumo = resumo_tabelas()

    def test_inclui_todas_as_tabelas_monitoradas(self):
        self.assertEqual(list(self.resumo["tabela"]), list(TABELAS_MONITORADAS))

    def test_contagens_conferem_com_consulta_direta(self):
        original = sqlite3.connect(f"{database.DB_PATH.as_uri()}?mode=ro", uri=True)
        try:
            for linha in self.resumo.itertuples():
                with self.subTest(tabela=linha.tabela):
                    total = original.execute(f'SELECT COUNT(*) FROM "{linha.tabela}"').fetchone()[0]
                    self.assertEqual(linha.registros, total)
                    self.assertGreater(linha.registros, 0)
        finally:
            original.close()

    def test_datas_sao_validas_e_ordenadas(self):
        for linha in self.resumo.itertuples():
            with self.subTest(tabela=linha.tabela):
                self.assertTrue(pd.notna(linha.ultima_data))
                self.assertLessEqual(linha.primeira_data, linha.ultima_data)


if __name__ == "__main__":
    unittest.main()
