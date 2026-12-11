"""Tela de login e controle da sessão do Econom.IA.

A sessão fica apenas em st.session_state: atualizar a página (F5) pede login de novo.
"""

import math
import time
from html import escape

import streamlit as st

from Services import auth

# Logout automático após 30 minutos sem interação.
TEMPO_INATIVIDADE = 30 * 60

CHAVES_SESSAO = ("auth_usuario", "auth_nome", "auth_ultima_atividade")


# ====================================
# Sessão
# ====================================

def encerrar_sessao(aviso=None):
    """Remove os dados de login e a conversa do chat."""
    for chave in (*CHAVES_SESSAO, "auth_boas_vindas", "messages"):
        st.session_state.pop(chave, None)
    if aviso:
        st.session_state["auth_aviso"] = aviso


def usuario_autenticado():
    """True se há login válido. Expira a sessão por inatividade e renova o horário a cada uso."""
    if not st.session_state.get("auth_usuario"):
        return False
    agora = time.time()
    ultima = st.session_state.get("auth_ultima_atividade", 0)
    if agora - ultima > TEMPO_INATIVIDADE:
        encerrar_sessao("Sua sessão expirou por inatividade. Entre novamente.")
        return False
    st.session_state["auth_ultima_atividade"] = agora
    return True


def _iniciar_sessao(usuario, nome):
    st.session_state["auth_usuario"] = auth.normalizar_usuario(usuario)
    st.session_state["auth_nome"] = nome
    st.session_state["auth_ultima_atividade"] = time.time()
    st.session_state["auth_boas_vindas"] = True
    st.session_state.pop("auth_aviso", None)


# ====================================
# Tela de login
# ====================================

def _mensagem_falha(resultado):
    if resultado.motivo == "bloqueado":
        minutos = max(1, math.ceil(resultado.segundos_bloqueio / 60))
        return f"Muitas tentativas. Tente novamente em {minutos} minuto{'s' if minutos > 1 else ''}."
    if resultado.motivo == "sem_usuarios":
        return "Nenhum usuário cadastrado."
    return "Usuário ou senha inválidos."


def contas_da_nuvem():
    """Contas definidas nos Secrets (seção [usuarios]), usadas no Streamlit Cloud.

    Retorna None quando não há secrets.toml ou não há a seção [usuarios]: modo local,
    com o banco credenciais/usuarios.db.
    """
    try:
        if not st.secrets.load_if_toml_exists():
            return None
        usuarios = st.secrets.get("usuarios")
    except Exception:
        # Secrets com erro de digitação: não cai no modo local (que permitiria o primeiro acesso).
        st.error("A configuração de contas nos Secrets é inválida. Revise o campo Secrets do app.",
                 icon=":material/error:")
        return {}
    if usuarios is None:
        return None
    return {str(u): dict(d) for u, d in usuarios.items()}


def _acesso_local():
    """True quando o painel é aberto no próprio computador (localhost).

    O Streamlit informa None como endereço para acessos locais.
    """
    return st.context.ip_address is None


def _formulario_primeiro_acesso():
    """Cria a conta de administrador. Só é chamado enquanto não há usuários."""
    st.html('<div class="eco-login__card-titulo">Primeiro acesso</div>'
            '<div class="eco-login__card-sub">Crie a conta de administrador. Esta opção só aparece '
            "enquanto não houver usuários cadastrados.</div>")

    with st.form("form_primeiro_acesso", border=False):
        usuario = st.text_input("Usuário ou e-mail", autocomplete="username",
                                placeholder="seu.usuario ou email@exemplo.com")
        nome = st.text_input("Nome de exibição", placeholder="Como você quer ser chamado")
        senha = st.text_input("Senha", type="password", autocomplete="new-password",
                              placeholder=f"Mínimo de {auth.SENHA_TAMANHO_MINIMO} caracteres")
        confirmacao = st.text_input("Confirme a senha", type="password", autocomplete="new-password",
                                    placeholder="Digite a senha novamente")
        enviar = st.form_submit_button("Criar conta e entrar", type="primary", width="stretch",
                                       icon=":material/person_add:")

    if not enviar:
        return
    if not usuario.strip() or not nome.strip() or not senha:
        st.error("Preencha todos os campos.", icon=":material/error:")
        return
    if senha != confirmacao:
        st.error("As senhas não conferem.", icon=":material/error:")
        return
    try:
        auth.criar_primeiro_usuario(usuario, nome, senha)
    except auth.ErroUsuario as erro:
        st.error(str(erro), icon=":material/error:")
        return
    # Conta criada: já entra no painel.
    _iniciar_sessao(usuario, nome.strip())
    st.rerun()


def pagina_login():
    # Marca no topo: título espaçado, linha dourada e frase de apoio.
    st.html(
        '<div class="eco-login__marca">'
        '<div class="eco-login__titulo">ECONOM.<span>IA</span></div>'
        '<div class="eco-login__linha"></div>'
        '<p class="eco-login__tagline">Inteligência econômica com IA para indicadores brasileiros</p>'
        "</div>"
    )

    with st.container(key="login_card"):
        # Na nuvem as contas vêm dos Secrets; localmente, do banco credenciais/usuarios.db.
        contas = contas_da_nuvem()
        if contas is not None and not auth.normalizar_contas(contas):
            st.info("Nenhuma conta configurada nos Secrets do app.", icon=":material/info:")
            return

        # Sem usuários (modo local): primeiro acesso, permitido só no próprio computador.
        if contas is None and not auth.existem_usuarios():
            if _acesso_local():
                _formulario_primeiro_acesso()
            else:
                st.info("Nenhum usuário cadastrado. O primeiro acesso deve ser criado no computador "
                        "onde o Econom.IA está rodando.", icon=":material/info:")
            return

        st.html('<div class="eco-login__card-titulo">Acesse sua conta</div>'
                '<div class="eco-login__card-sub">Entre para acessar o painel, o Power BI e o Pipeline.</div>')

        aviso = st.session_state.pop("auth_aviso", None)
        if aviso:
            st.info(aviso, icon=":material/schedule:")

        # Formulário: Enter envia; o campo de senha tem o botão nativo de mostrar/ocultar.
        with st.form("form_login", border=False):
            usuario = st.text_input("Usuário ou e-mail", autocomplete="username",
                                    placeholder="seu.usuario ou email@exemplo.com")
            senha = st.text_input("Senha", type="password", autocomplete="current-password",
                                  placeholder="Sua senha")
            enviar = st.form_submit_button("Entrar", type="primary", width="stretch",
                                           icon=":material/login:")

        if enviar:
            if not usuario.strip() or not senha:
                st.error("Informe usuário e senha.", icon=":material/error:")
                return
            resultado = auth.autenticar(usuario, senha, contas=contas)
            if resultado.ok:
                _iniciar_sessao(usuario, resultado.nome)
                st.rerun()
            st.error(_mensagem_falha(resultado), icon=":material/error:")

    st.html('<p class="eco-login__rodape">Fonte dos dados: Banco Central do Brasil (BCB)</p>')


# ====================================
# Bloco do usuário na barra lateral
# ====================================

def bloco_usuario():
    """Nome do usuário logado e botão Sair (na barra lateral)."""
    nome = st.session_state.get("auth_nome", "")
    usuario = st.session_state.get("auth_usuario", "")
    inicial = escape((nome or usuario or "?")[0].upper())
    with st.sidebar.container(key="bloco_usuario"):
        st.html(
            '<div class="eco-usuario">'
            f'<div class="eco-usuario__avatar">{inicial}</div>'
            f'<div><div class="eco-usuario__nome">{escape(nome)}</div>'
            f'<div class="eco-usuario__login">{escape(usuario)}</div></div>'
            "</div>"
        )
        if st.button("Sair", icon=":material/logout:", key="botao_sair", width="stretch"):
            encerrar_sessao()
            st.rerun()
