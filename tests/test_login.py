"""Login, logout, expiração por inatividade e proteção das páginas internas (app.py).

Usa um banco de usuários temporário com senhas geradas na hora.
"""

import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

from Services import auth
from tests.test_ui import app_autenticado

RAIZ = Path(__file__).resolve().parent.parent


def app_sem_login():
    return AppTest.from_file(str(RAIZ / "app.py"), default_timeout=120)


def _html(at):
    return " ".join(str(e.proto) for e in at.get("html"))


class BaseUsuariosTemporarios(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.patch = mock.patch.object(auth, "CAMINHO_PADRAO", self.pasta / "usuarios.db")
        self.patch.start()
        self.senha = secrets.token_urlsafe(16)
        auth.criar_usuario("pessoa@exemplo.com", "Pessoa", self.senha)

    def tearDown(self):
        self.patch.stop()
        shutil.rmtree(self.pasta, ignore_errors=True)

    def _entrar(self, at, usuario, senha):
        at.text_input[0].input(usuario)
        at.text_input[1].input(senha)
        next(b for b in at.button if b.label == "Entrar").click()
        return at.run()


class TelaDeLoginTests(BaseUsuariosTemporarios):
    def test_sem_login_mostra_apenas_a_tela_de_entrada(self):
        at = app_sem_login().run()
        self.assertFalse(at.exception)
        self.assertIn("Acesse sua conta", _html(at))
        self.assertEqual([t.label for t in at.text_input], ["Usuário ou e-mail", "Senha"])
        self.assertEqual(at.text_input[1].proto.type, at.text_input[1].proto.PASSWORD)
        # Nada das páginas internas.
        self.assertEqual(len(at.chat_input), 0)
        self.assertEqual(len(at.get("vega_lite_chart")), 0)

    def test_login_correto_abre_o_painel(self):
        at = self._entrar(app_sem_login().run(), "Pessoa@Exemplo.com", self.senha)
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["auth_usuario"], "pessoa@exemplo.com")
        self.assertEqual(len(at.chat_input), 1)
        self.assertTrue(any("Bem-vindo, Pessoa" in t.value for t in at.toast))
        self.assertIn("Sair", [b.label for b in at.button])

    def test_senha_errada_mostra_erro_discreto(self):
        at = self._entrar(app_sem_login().run(), "pessoa@exemplo.com", "senha-errada-123")
        self.assertEqual(at.error[0].value, "Usuário ou senha inválidos.")
        self.assertNotIn("auth_usuario", at.session_state)
        self.assertEqual(len(at.chat_input), 0)

    def test_campos_vazios(self):
        at = self._entrar(app_sem_login().run(), "", "")
        self.assertEqual(at.error[0].value, "Informe usuário e senha.")

    def test_bloqueio_apos_cinco_tentativas(self):
        at = app_sem_login().run()
        for _ in range(5):
            at = self._entrar(at, "pessoa@exemplo.com", "senha-errada-123")
        self.assertIn("Muitas tentativas", at.error[0].value)
        # Nem a senha certa entra durante o bloqueio.
        at = self._entrar(at, "pessoa@exemplo.com", self.senha)
        self.assertIn("Muitas tentativas", at.error[0].value)
        self.assertEqual(len(at.chat_input), 0)



class PrimeiroAcessoTests(unittest.TestCase):
    """Tela de primeiro acesso: só sem usuários e só no próprio computador."""

    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.caminho = self.pasta / "usuarios.db"
        self.patch = mock.patch.object(auth, "CAMINHO_PADRAO", self.caminho)
        self.patch.start()
        # No AppTest o endereço do cliente é simulado; aqui ele vale como acesso local
        # (no servidor real, localhost chega como None em st.context.ip_address).
        self.patch_local = mock.patch("ui.login._acesso_local", return_value=True)
        self.patch_local.start()
        self.senha = secrets.token_urlsafe(16)

    def tearDown(self):
        self.patch_local.stop()
        self.patch.stop()
        shutil.rmtree(self.pasta, ignore_errors=True)

    def _cadastrar(self, at, usuario, nome, senha, confirmacao):
        for campo, valor in zip(at.text_input, [usuario, nome, senha, confirmacao]):
            campo.input(valor)
        next(b for b in at.button if b.label == "Criar conta e entrar").click()
        return at.run()

    def test_formulario_aparece_sem_usuarios(self):
        at = app_sem_login().run()
        self.assertFalse(at.exception)
        self.assertIn("Primeiro acesso", _html(at))
        self.assertEqual([t.label for t in at.text_input],
                         ["Usuário ou e-mail", "Nome de exibição", "Senha", "Confirme a senha"])
        for campo in at.text_input[2:]:
            self.assertEqual(campo.proto.type, campo.proto.PASSWORD)

    def test_cria_conta_em_hash_e_entra_no_painel(self):
        at = self._cadastrar(app_sem_login().run(), "Pessoa@Exemplo.com", "Pessoa", self.senha, self.senha)
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["auth_usuario"], "pessoa@exemplo.com")
        self.assertEqual(len(at.chat_input), 1)
        self.assertTrue(any("Bem-vindo, Pessoa" in t.value for t in at.toast))
        # Senha gravada só como hash.
        self.assertNotIn(self.senha.encode(), self.caminho.read_bytes())
        self.assertTrue(auth.autenticar("pessoa@exemplo.com", self.senha).ok)

    def test_formulario_some_depois_da_primeira_conta(self):
        auth.criar_usuario("pessoa", "Pessoa", self.senha)
        at = app_sem_login().run()
        self.assertNotIn("Primeiro acesso", _html(at))
        self.assertIn("Acesse sua conta", _html(at))
        self.assertEqual(len(at.text_input), 2)

    def test_recusa_senha_divergente_curta_ou_campos_vazios(self):
        casos = [
            (("pessoa", "Pessoa", self.senha, self.senha + "x"), "As senhas não conferem."),
            (("pessoa", "Pessoa", "curta", "curta"), "pelo menos"),
            (("", "Pessoa", self.senha, self.senha), "Preencha todos os campos."),
        ]
        for dados, mensagem in casos:
            with self.subTest(mensagem=mensagem):
                at = self._cadastrar(app_sem_login().run(), *dados)
                self.assertIn(mensagem, at.error[0].value)
                self.assertFalse(auth.existem_usuarios())

    def test_acesso_de_outro_computador_nao_ve_o_formulario(self):
        self.patch_local.stop()
        with mock.patch("ui.login._acesso_local", return_value=False):
            at = app_sem_login().run()
        self.patch_local.start()
        self.assertEqual(len(at.text_input), 0)
        self.assertTrue(any("computador onde o Econom.IA está rodando" in i.value for i in at.info))

    def test_segunda_conta_pelo_primeiro_acesso_e_recusada(self):
        auth.criar_primeiro_usuario("pessoa", "Pessoa", self.senha)
        with self.assertRaises(auth.ErroUsuario):
            auth.criar_primeiro_usuario("outra", "Outra", secrets.token_urlsafe(16))
        self.assertEqual([u["usuario"] for u in auth.listar_usuarios()], ["pessoa"])


class LoginNaNuvemTests(unittest.TestCase):
    """Com contas nos Secrets (Streamlit Cloud): login por elas, sem primeiro acesso."""

    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.patch = mock.patch.object(auth, "CAMINHO_PADRAO", self.pasta / "usuarios.db")
        self.patch.start()
        self.senha = secrets.token_urlsafe(16)
        self.contas = {"pessoa@exemplo.com": {"nome": "Pessoa", "senha_hash": auth.gerar_hash(self.senha)}}

    def tearDown(self):
        self.patch.stop()
        shutil.rmtree(self.pasta, ignore_errors=True)

    def _app(self, contas):
        with mock.patch("ui.login.contas_da_nuvem", return_value=contas), \
             mock.patch("ui.login._acesso_local", return_value=True):
            return app_sem_login().run()

    def test_mostra_login_e_nao_o_primeiro_acesso(self):
        at = self._app(self.contas)
        self.assertNotIn("Primeiro acesso", _html(at))
        self.assertIn("Acesse sua conta", _html(at))

    def test_entra_com_a_conta_dos_secrets(self):
        with mock.patch("ui.login.contas_da_nuvem", return_value=self.contas):
            at = app_sem_login().run()
            at.text_input[0].input("pessoa@exemplo.com")
            at.text_input[1].input(self.senha)
            next(b for b in at.button if b.label == "Entrar").click()
            at.run()
        self.assertEqual(at.session_state["auth_usuario"], "pessoa@exemplo.com")
        self.assertEqual(len(at.chat_input), 1)

    def test_secrets_sem_contas_validas(self):
        at = self._app({})
        self.assertEqual(len(at.text_input), 0)
        self.assertTrue(any("Nenhuma conta configurada" in i.value for i in at.info))

    def test_sem_secrets_continua_no_modo_local(self):
        def _app():
            from ui.login import contas_da_nuvem
            import streamlit as st
            st.write(repr(contas_da_nuvem()))
        at = AppTest.from_function(_app).run()
        self.assertEqual(at.markdown[0].value, "None")


class SessaoTests(BaseUsuariosTemporarios):
    def test_sair_limpa_login_e_conversa(self):
        at = app_autenticado()
        at.session_state["messages"] = [{"role": "user", "content": "teste"}]
        at.run()
        at.button(key="botao_sair").click().run()
        self.assertFalse(at.exception)
        self.assertNotIn("auth_usuario", at.session_state)
        self.assertNotIn("messages", at.session_state)
        self.assertIn("Acesse sua conta", _html(at))
        self.assertEqual(len(at.chat_input), 0)

    def test_sessao_expira_apos_30_minutos(self):
        at = app_autenticado()
        at.session_state["auth_ultima_atividade"] = time.time() - 31 * 60
        at.run()
        self.assertNotIn("auth_usuario", at.session_state)
        self.assertTrue(any("expirou por inatividade" in i.value for i in at.info))
        self.assertEqual(len(at.chat_input), 0)

    def test_atividade_recente_mantem_a_sessao(self):
        at = app_autenticado()
        at.session_state["auth_ultima_atividade"] = time.time() - 29 * 60
        at.run()
        self.assertEqual(at.session_state["auth_usuario"], "teste")
        self.assertEqual(len(at.chat_input), 1)


class ProtecaoDasPaginasTests(BaseUsuariosTemporarios):
    def _verificar_bloqueio(self, arquivo):
        at = app_sem_login()
        at.switch_page(arquivo).run()
        self.assertEqual(len(at.get("iframe")), 0)
        self.assertEqual(len(at.dataframe), 0)
        self.assertEqual(len(at.success), 0)
        self.assertIn("Acesse sua conta", _html(at))

    def test_paginas_internas_nao_abrem_sem_login(self):
        # O AppTest simula sempre o 1º acesso após iniciar o servidor (caso mais sensível).
        for arquivo in ["paginas/bi.py", "paginas/4_pipeline.py"]:
            with self.subTest(pagina=arquivo):
                self._verificar_bloqueio(arquivo)

    def test_pasta_pages_nao_existe(self):
        # Uma pasta "pages/" faria o Streamlit abrir os arquivos direto pela URL, sem login.
        self.assertFalse((RAIZ / "pages").exists())

    def test_sem_login_o_agente_nao_e_carregado(self):
        codigo = (
            "from streamlit.testing.v1 import AppTest\n"
            "at = AppTest.from_file('app.py', default_timeout=120).run()\n"
            "assert not at.exception, at.exception\n"
            "import sys\n"
            "print([m for m in ('Services.sql_agent', 'langchain_openai', 'openai', 'dotenv') if m in sys.modules])\n"
        )
        saida = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ,
                               capture_output=True, text=True, timeout=180, check=True)
        self.assertEqual(saida.stdout.strip().splitlines()[-1], "[]")


if __name__ == "__main__":
    unittest.main()
