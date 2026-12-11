"""Testes da autenticação (Services/auth.py) e do script scripts/usuarios.py.

Usa sempre um banco temporário e senhas geradas na hora: nunca toca em credenciais/usuarios.db.
"""

import io
import secrets
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from Services import auth
from scripts import usuarios as cli


def senha_aleatoria():
    return secrets.token_urlsafe(16)


class BaseTemporaria(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.caminho = self.pasta / "usuarios.db"
        # Todas as funções passam a usar o banco temporário.
        self.patch = mock.patch.object(auth, "CAMINHO_PADRAO", self.caminho)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        shutil.rmtree(self.pasta, ignore_errors=True)


class HashTests(unittest.TestCase):
    def test_hash_nao_contem_senha_e_confere(self):
        senha = senha_aleatoria()
        h = auth.gerar_hash(senha)
        self.assertNotIn(senha, h)
        self.assertTrue(h.startswith("scrypt$16384$8$1$"))
        self.assertTrue(auth.verificar_hash(senha, h))
        self.assertFalse(auth.verificar_hash(senha + "x", h))

    def test_sal_diferente_a_cada_hash(self):
        senha = senha_aleatoria()
        self.assertNotEqual(auth.gerar_hash(senha), auth.gerar_hash(senha))

    def test_hash_malformado_nao_quebra(self):
        self.assertFalse(auth.verificar_hash("qualquer", "lixo"))
        self.assertFalse(auth.verificar_hash("qualquer", "md5$a$b$c$d$e"))


class UsuariosTests(BaseTemporaria):
    def test_sem_banco_nao_cria_arquivo(self):
        self.assertFalse(auth.existem_usuarios())
        self.assertEqual(auth.autenticar("alguem", "x").motivo, "sem_usuarios")
        self.assertFalse(self.caminho.exists())

    def test_criar_e_autenticar(self):
        senha = senha_aleatoria()
        auth.criar_usuario("  Pessoa@Exemplo.com ", "Pessoa", senha)
        self.assertTrue(auth.existem_usuarios())
        r = auth.autenticar("pessoa@exemplo.com", senha)
        self.assertTrue(r.ok)
        self.assertEqual(r.nome, "Pessoa")
        # Usuário não diferencia maiúsculas.
        self.assertTrue(auth.autenticar("PESSOA@exemplo.com", senha).ok)

    def test_senha_nao_fica_em_texto_puro_no_banco(self):
        senha = senha_aleatoria()
        auth.criar_usuario("u1", "U", senha)
        self.assertNotIn(senha.encode(), self.caminho.read_bytes())
        with sqlite3.connect(self.caminho) as c:
            h = c.execute("SELECT senha_hash FROM usuarios").fetchone()[0]
        self.assertTrue(h.startswith("scrypt$"))

    def test_senha_errada_e_usuario_inexistente_mesma_resposta(self):
        auth.criar_usuario("u1", "U", senha_aleatoria())
        self.assertEqual(auth.autenticar("u1", "errada-123456").motivo, "invalido")
        self.assertEqual(auth.autenticar("naoexiste", "errada-123456").motivo, "invalido")

    def test_validacoes(self):
        with self.assertRaises(auth.ErroUsuario):
            auth.criar_usuario("u1", "U", "curta")
        with self.assertRaises(auth.ErroUsuario):
            auth.criar_usuario("   ", "U", senha_aleatoria())
        auth.criar_usuario("u1", "U", senha_aleatoria())
        with self.assertRaises(auth.ErroUsuario):
            auth.criar_usuario("U1", "Outro", senha_aleatoria())

    def test_alterar_senha_e_remover(self):
        antiga, nova = senha_aleatoria(), senha_aleatoria()
        auth.criar_usuario("u1", "U", antiga)
        self.assertTrue(auth.alterar_senha("u1", nova))
        self.assertFalse(auth.autenticar("u1", antiga).ok)
        self.assertTrue(auth.autenticar("u1", nova).ok)
        self.assertFalse(auth.alterar_senha("outro", nova))
        self.assertTrue(auth.remover_usuario("u1"))
        self.assertFalse(auth.existem_usuarios())

    def test_listar_sem_hash(self):
        auth.criar_usuario("u1", "U", senha_aleatoria())
        lista = auth.listar_usuarios()
        self.assertEqual(lista[0]["usuario"], "u1")
        self.assertNotIn("senha_hash", lista[0])


class BloqueioTests(BaseTemporaria):
    def setUp(self):
        super().setUp()
        self.senha = senha_aleatoria()
        auth.criar_usuario("u1", "U", self.senha)

    def _errar(self, vezes, usuario="u1", inicio=1000.0):
        r = None
        for i in range(vezes):
            r = auth.autenticar(usuario, "errada-123456", agora=inicio + i)
        return r

    def test_bloqueia_na_quinta_falha(self):
        self.assertEqual(self._errar(4).motivo, "invalido")
        r = auth.autenticar("u1", "errada-123456", agora=1004.0)
        self.assertEqual(r.motivo, "bloqueado")
        self.assertEqual(r.segundos_bloqueio, auth.TEMPO_BLOQUEIO)
        # Mesmo com a senha certa continua bloqueado.
        self.assertEqual(auth.autenticar("u1", self.senha, agora=1010.0).motivo, "bloqueado")

    def test_bloqueio_expira_apos_5_minutos(self):
        self._errar(5)
        self.assertTrue(auth.autenticar("u1", self.senha, agora=1004.0 + auth.TEMPO_BLOQUEIO + 1).ok)

    def test_falhas_fora_da_janela_nao_contam(self):
        self._errar(4, inicio=1000.0)
        depois = 1000.0 + auth.JANELA_TENTATIVAS + 10
        self.assertEqual(auth.autenticar("u1", "errada-123456", agora=depois).motivo, "invalido")

    def test_login_correto_zera_falhas(self):
        self._errar(4)
        self.assertTrue(auth.autenticar("u1", self.senha, agora=1010.0).ok)
        self.assertEqual(self._errar(4, inicio=1020.0).motivo, "invalido")

    def test_usuario_inexistente_tambem_bloqueia(self):
        self.assertEqual(self._errar(5, usuario="fantasma").motivo, "bloqueado")

    def test_desbloquear(self):
        self._errar(5)
        auth.desbloquear("u1")
        self.assertTrue(auth.autenticar("u1", self.senha, agora=1006.0).ok)


class ContasDaNuvemTests(BaseTemporaria):
    """Modo nuvem: contas vindas dos Secrets (nome + hash), tentativas no banco local."""

    def setUp(self):
        super().setUp()
        self.senha = senha_aleatoria()
        self.contas = {"Pessoa@Exemplo.com": {"nome": "Pessoa", "senha_hash": auth.gerar_hash(self.senha)}}

    def test_login_com_contas_dos_secrets(self):
        r = auth.autenticar("pessoa@exemplo.com", self.senha, contas=self.contas)
        self.assertTrue(r.ok)
        self.assertEqual(r.nome, "Pessoa")
        self.assertEqual(auth.autenticar("pessoa@exemplo.com", "errada-123456", contas=self.contas).motivo, "invalido")
        self.assertEqual(auth.autenticar("outra", "errada-123456", contas=self.contas).motivo, "invalido")

    def test_banco_local_nao_e_usado_para_usuarios(self):
        # Um usuário só do banco local não entra no modo nuvem.
        outra_senha = senha_aleatoria()
        auth.criar_usuario("local", "Local", outra_senha)
        self.assertFalse(auth.autenticar("local", outra_senha, contas=self.contas).ok)

    def test_bloqueio_tambem_vale_na_nuvem(self):
        for i in range(5):
            r = auth.autenticar("pessoa@exemplo.com", "errada-123456", agora=1000.0 + i, contas=self.contas)
        self.assertEqual(r.motivo, "bloqueado")

    def test_contas_vazias_ou_invalidas(self):
        self.assertEqual(auth.autenticar("x", "y", contas={}).motivo, "sem_usuarios")
        invalidas = {"a": {"nome": "A", "senha_hash": "texto-puro"}, "b": {"nome": "B"}}
        self.assertEqual(auth.normalizar_contas(invalidas), {})

    def test_exportar_para_secrets_gera_toml_valido_sem_senha(self):
        import tomllib
        auth.criar_usuario("pessoa@exemplo.com", 'Nome "com" aspas', self.senha)
        texto = auth.exportar_para_secrets()
        self.assertNotIn(self.senha, texto)
        secrets_toml = tomllib.loads(texto)
        conta = secrets_toml["usuarios"]["pessoa@exemplo.com"]
        self.assertEqual(conta["nome"], 'Nome "com" aspas')
        # O que for colado nos Secrets funciona no login da nuvem.
        self.assertTrue(auth.autenticar("pessoa@exemplo.com", self.senha, contas=secrets_toml["usuarios"]).ok)


class CliTests(BaseTemporaria):
    def _rodar(self, argv, senhas=(), entradas=()):
        saida = io.StringIO()
        with mock.patch("getpass.getpass", side_effect=list(senhas)), \
             mock.patch("builtins.input", side_effect=list(entradas)), redirect_stdout(saida):
            codigo = cli.main(argv)
        return codigo, saida.getvalue()

    def test_criar_listar_remover(self):
        senha = senha_aleatoria()
        codigo, _ = self._rodar(["criar", "pessoa", "--nome", "Pessoa"], senhas=[senha, senha])
        self.assertEqual(codigo, 0)
        self.assertTrue(auth.autenticar("pessoa", senha).ok)

        codigo, saida = self._rodar(["listar"])
        self.assertIn("pessoa", saida)
        self.assertNotIn("scrypt", saida)
        self.assertNotIn(senha, saida)

        codigo, _ = self._rodar(["remover", "pessoa"], entradas=["sim"])
        self.assertEqual(codigo, 0)
        self.assertFalse(auth.existem_usuarios())

    def test_criar_rejeita_senha_curta_ou_divergente(self):
        codigo, _ = self._rodar(["criar", "p", "--nome", "P"], senhas=["curta"])
        self.assertEqual(codigo, 1)
        codigo, _ = self._rodar(["criar", "p", "--nome", "P"], senhas=[senha_aleatoria(), senha_aleatoria()])
        self.assertEqual(codigo, 1)
        self.assertFalse(auth.existem_usuarios())

    def test_senha_e_desbloquear(self):
        antiga, nova = senha_aleatoria(), senha_aleatoria()
        auth.criar_usuario("p", "P", antiga)
        self.assertEqual(self._rodar(["senha", "p"], senhas=[nova, nova])[0], 0)
        self.assertTrue(auth.autenticar("p", nova).ok)

        for i in range(5):
            auth.autenticar("p", "errada-123456", agora=1000.0 + i)
        self.assertEqual(self._rodar(["desbloquear", "p"])[0], 0)
        self.assertTrue(auth.autenticar("p", nova, agora=1006.0).ok)

    def test_exportar_secrets(self):
        senha = senha_aleatoria()
        auth.criar_usuario("p", "P", senha)
        codigo, saida = self._rodar(["exportar-secrets"])
        self.assertEqual(codigo, 0)
        self.assertIn('[usuarios."p"]', saida)
        self.assertNotIn(senha, saida)

    def test_remover_exige_confirmacao(self):
        auth.criar_usuario("p", "P", senha_aleatoria())
        self.assertEqual(self._rodar(["remover", "p"], entradas=["nao"])[0], 1)
        self.assertTrue(auth.existem_usuarios())


if __name__ == "__main__":
    unittest.main()
