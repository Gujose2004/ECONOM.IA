import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sqlalchemy import text

from Services import sql_agent
from Services.sql_agent import ConsultaBloqueadaError, validar_sql


class ValidarSqlTests(unittest.TestCase):
    def test_aceita_select_simples(self):
        self.assertEqual(
            validar_sql("SELECT data, dolar FROM dolar ORDER BY data DESC LIMIT 1"),
            "SELECT data, dolar FROM dolar ORDER BY data DESC LIMIT 1",
        )

    def test_aceita_with_select(self):
        sql = "WITH m AS (SELECT ano, AVG(dolar) AS media FROM dolar GROUP BY ano) SELECT * FROM m"
        self.assertEqual(validar_sql(sql), sql)

    def test_aceita_minusculas_e_ponto_e_virgula_final(self):
        self.assertEqual(validar_sql("select * from selic limit 1;"), "select * from selic limit 1")

    def test_remove_bloco_markdown(self):
        self.assertEqual(validar_sql("```sql\nSELECT * FROM ipca\n```"), "SELECT * FROM ipca")

    def test_aceita_palavras_proibidas_dentro_de_texto(self):
        sql = "SELECT 'delete; drop table' AS texto, replace(data, '-', '/') FROM dolar"
        self.assertEqual(validar_sql(sql), sql)

    def test_bloqueia_comandos_de_escrita(self):
        bloqueados = [
            "DELETE FROM dolar",
            "UPDATE dolar SET dolar = 0",
            "INSERT INTO dolar (dolar) VALUES (1)",
            "DROP TABLE dolar",
            "ALTER TABLE dolar ADD COLUMN x",
            "CREATE TABLE x (a)",
            "REPLACE INTO dolar (dolar) VALUES (1)",
            "PRAGMA writable_schema = 1",
            "ATTACH DATABASE 'x.db' AS x",
            "VACUUM",
        ]
        for sql in bloqueados:
            with self.subTest(sql=sql):
                with self.assertRaises(ConsultaBloqueadaError):
                    validar_sql(sql)

    def test_bloqueia_with_seguido_de_escrita(self):
        with self.assertRaises(ConsultaBloqueadaError):
            validar_sql("WITH x AS (SELECT 1) DELETE FROM dolar")

    def test_bloqueia_multiplas_instrucoes(self):
        with self.assertRaises(ConsultaBloqueadaError):
            validar_sql("SELECT * FROM dolar; DROP TABLE dolar")

    def test_bloqueia_escrita_escondida_apos_comentario(self):
        with self.assertRaises(ConsultaBloqueadaError):
            validar_sql("SELECT 1 /* comentario */ ; DELETE FROM dolar")

    def test_bloqueia_consulta_vazia(self):
        for sql in ["", "   ", ";", "``````", None]:
            with self.subTest(sql=sql):
                with self.assertRaises(ConsultaBloqueadaError):
                    validar_sql(sql)


class ExecutarSqlTests(unittest.TestCase):
    def test_consulta_bloqueada_nao_chega_ao_banco(self):
        with mock.patch.object(sql_agent, "db") as db_falso:
            resultado = sql_agent.executar_sql("DELETE FROM dolar")
        db_falso.run.assert_not_called()
        self.assertIn("Consulta bloqueada", resultado)

    def test_consulta_valida_e_executada(self):
        with mock.patch.object(sql_agent, "db") as db_falso:
            db_falso.run.return_value = "[(1,)]"
            resultado = sql_agent.executar_sql("```sql\nSELECT 1\n```")
        db_falso.run.assert_called_once_with("SELECT 1")
        self.assertEqual(resultado, "[(1,)]")


class EngineSomenteLeituraTests(unittest.TestCase):
    """Os testes de escrita usam uma CÓPIA temporária do banco, nunca o original."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.copia = Path(self._tmp.name) / "copia economia.db"
        shutil.copyfile(sql_agent.DB_PATH, self.copia)
        self.engine = sql_agent.criar_engine_somente_leitura(self.copia)

    def tearDown(self):
        self.engine.dispose()
        self._tmp.cleanup()

    def test_leitura_funciona(self):
        with self.engine.connect() as conexao:
            total = conexao.execute(text("SELECT COUNT(*) FROM dolar")).scalar()
        self.assertGreater(total, 0)

    def test_escrita_e_recusada_pelo_sqlite(self):
        comandos = [
            "DELETE FROM dolar",
            "UPDATE dolar SET dolar = 0",
            "CREATE TABLE invasora (a)",
            "DROP TABLE dolar",
        ]
        for comando in comandos:
            with self.subTest(comando=comando):
                with self.engine.connect() as conexao:
                    with self.assertRaises(Exception) as ctx:
                        conexao.execute(text(comando))
                        conexao.commit()
                self.assertIn("readonly", str(ctx.exception).replace(" ", "").lower())

    def test_copia_permanece_intacta(self):
        with self.engine.connect() as conexao:
            with self.assertRaises(Exception):
                conexao.execute(text("DELETE FROM dolar"))
        original = sqlite3.connect(f"{Path(sql_agent.DB_PATH).as_uri()}?mode=ro", uri=True)
        copia = sqlite3.connect(f"{self.copia.as_uri()}?mode=ro", uri=True)
        try:
            for tabela in ["dolar", "selic", "ipca", "indicadores_mensais"]:
                with self.subTest(tabela=tabela):
                    consulta = f"SELECT COUNT(*) FROM {tabela}"
                    self.assertEqual(
                        original.execute(consulta).fetchone(),
                        copia.execute(consulta).fetchone(),
                    )
        finally:
            original.close()
            copia.close()

    def test_banco_inexistente_gera_erro_claro(self):
        with self.assertRaises(FileNotFoundError):
            sql_agent.criar_engine_somente_leitura(Path(self._tmp.name) / "nao_existe.db")

    def test_engine_do_agente_e_somente_leitura(self):
        with sql_agent.engine.connect() as conexao:
            query_only = conexao.execute(text("PRAGMA query_only")).scalar()
        self.assertEqual(query_only, 1)


if __name__ == "__main__":
    unittest.main()
