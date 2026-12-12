import streamlit as st
from pathlib import Path

from ui.componentes import (
    abrir_evolucao, calcular_variacao, card_kpi, carregar_serie_recente,
    formatar_data, formatar_moeda, formatar_percentual,
)
from ui.login import bloco_usuario, pagina_login, usuario_autenticado
from ui.tema import aplicar_estilo, cabecalho_pagina

BASE_DIR = Path(__file__).resolve().parent

# Ícones discretos das mensagens do chat.
AVATARES = {"user": ":material/person:", "assistant": ":material/smart_toy:"}


# configurando a interface do Streamlit
st.set_page_config(
    page_title="Econom.IA",
    page_icon="📊",
    layout="wide"
)


# ====================================
# Página Econom.IA (agente de IA)
# ====================================
def pagina_econom_ia():
    # O agente é carregado só aqui, dentro da página do chat.
    # Assim as páginas Power BI e Pipeline não carregam .env, LangChain nem OpenRouter.
    from dotenv import load_dotenv

    # variavel de ambiente
    load_dotenv(BASE_DIR / ".env")

    from Services.sql_agent import perguntar_banco

    # SIDEBAR: ação da conversa (mesmo comportamento do antigo "Limpar conversa")
    with st.sidebar:
        if st.button("Nova conversa", icon=":material/add_comment:", width="stretch"):
            st.session_state.messages = []
            st.rerun()

    cabecalho_pagina(
        "Inteligência econômica",
        "Acompanhe os principais indicadores brasileiros e converse com o agente de IA sobre os dados.",
        rotulo="Econom.IA · Painel",
    )

    # ====================================
    # Cards dos indicadores (valor, variação, data de referência e tendência)
    # ====================================
    # Leitura somente leitura via Services.database (ui.componentes.carregar_serie_recente).
    # (tabela, rótulo, nº de registros na sparkline, formatação, modo da variação, legenda,
    #  alta é ruim? — inflação subindo aparece em vermelho)
    indicadores = [
        ("dolar", "Dólar (venda)", 30, formatar_moeda, "percentual", "vs. cotação anterior", False),
        ("selic", "Meta SELIC (a.a.)", 365, formatar_percentual, "pontos", "vs. dia anterior", False),
        ("ipca", "IPCA mensal", 12, formatar_percentual, "pontos", "vs. mês anterior", True),
    ]
    evolucao = None   # indicador cujo botão "Ver evolução" foi clicado
    try:
        colunas = st.columns(len(indicadores))
        for coluna, (tabela, rotulo, limite, formatar, modo, legenda, alta_e_ruim) in zip(colunas, indicadores):
            serie = carregar_serie_recente(tabela, limite)
            atual = serie["valor"].iloc[-1]
            anterior = serie["valor"].iloc[-2] if len(serie) > 1 else None
            with coluna:
                clicou = card_kpi(
                    tabela, rotulo, formatar(atual),
                    variacao=calcular_variacao(atual, anterior, modo=modo),
                    referencia=f"Ref. {formatar_data(serie['data'].iloc[-1])}",
                    serie=serie, coluna_serie="valor",
                    formatar_valor=formatar, legenda_variacao=legenda, alta_e_ruim=alta_e_ruim,
                    botao_evolucao=True,
                )
            if clicou:
                evolucao = (tabela, rotulo, formatar)
        if evolucao:
            abrir_evolucao(*evolucao)
    except Exception:
        st.warning("Não foi possível carregar os indicadores.")

    st.caption("Fonte: Banco Central do Brasil (SGS). Tendência: últimos 30 pregões (dólar), "
               "12 meses (SELIC e IPCA). Clique em \"Ver evolução\" para o histórico completo.")

    st.subheader("Agente de IA", anchor=False)

    # memoria do agente — SEMPRE antes de usar st.session_state.messages
    if "messages" not in st.session_state:
        st.session_state.messages = []

    # Mensagem de boas vindas quando chat vazio, com sugestões de perguntas.
    # Clicar numa sugestão envia a pergunta pelo mesmo fluxo do campo de texto.
    sugestao = None
    if not st.session_state.messages:
        with st.container(key="card_boas_vindas"):
            st.markdown(
                "**Olá! Sou o agente de economia do Econom.IA.** Posso consultar os dados de "
                "dólar, SELIC e IPCA e explicar tendências, médias e comparações."
            )
            st.caption("Sugestões para começar:")
            sugestoes = [
                "Qual é a cotação mais recente do dólar?",
                "Como a SELIC evoluiu nos últimos 12 meses?",
                "Qual foi o IPCA acumulado em 2026?",
            ]
            for i, coluna in enumerate(st.columns(len(sugestoes))):
                if coluna.button(sugestoes[i], key=f"sugestao_{i}", width="stretch"):
                    sugestao = sugestoes[i]

    # Mostrar histórico de mensagens
    for msg in st.session_state.messages:
        with st.chat_message(msg["role"], avatar=AVATARES.get(msg["role"])):
            st.markdown(msg["content"])

    # Input do usuário (ou a sugestão clicada)
    prompt = st.chat_input("Pergunte sobre dólar, SELIC ou IPCA...") or sugestao

    if prompt:
        # Salvar a mensagem do usuário
        st.session_state.messages.append(
            {"role": "user", "content": prompt}
        )
        with st.chat_message("user", avatar=AVATARES["user"]):
            st.write(prompt)

        # Gerar resposta do agente
        try:
            with st.spinner("Analisando os dados..."):
                resposta = perguntar_banco(prompt)
        except Exception:
            resposta = None
            with st.chat_message("assistant", avatar=AVATARES["assistant"]):
                st.error(
                    "Não consegui consultar o agente agora. O modelo pode estar "
                    "indisponível ou com limite de uso. Tente novamente em instantes."
                )

        if resposta is not None:
            # Salvar e exibir a resposta
            st.session_state.messages.append(
                {"role": "assistant", "content": resposta}
            )
            with st.chat_message("assistant", avatar=AVATARES["assistant"]):
                st.markdown(resposta)


# ====================================
# Navegação
# ====================================
if not usuario_autenticado():
    # Sem login: só existe a tela de entrada. As páginas internas nem são registradas,
    # então /bi e /pipeline não abrem e o agente não é carregado.
    pagina_atual = st.navigation(
        [st.Page(pagina_login, title="Entrar", icon=":material/lock:", default=True)],
        position="hidden",
    )
    aplicar_estilo()
else:
    # Páginas registradas explicitamente: o menu mostra nomes amigáveis e ícones
    # em vez dos nomes dos arquivos. Os arquivos e as URLs (/bi e /pipeline) continuam os mesmos.
    paginas = {
        "Plataforma": [
            st.Page(pagina_econom_ia, title="Econom.IA", icon=":material/smart_toy:", default=True),
            # Pasta "paginas/" (e não "pages/"): evita que o Streamlit abra as páginas
            # direto pela URL, sem passar por este arquivo e pelo login.
            st.Page("paginas/bi.py", title="Power BI", icon=":material/bar_chart:", url_path="bi"),
            st.Page("paginas/4_pipeline.py", title="Pipeline", icon=":material/database:", url_path="pipeline"),
        ]
    }
    pagina_atual = st.navigation(paginas, position="sidebar")

    # Estilo e marca aplicados a todas as páginas.
    aplicar_estilo()
    st.logo(str(BASE_DIR / "assets" / "logo.svg"), size="large")

    # Boas-vindas logo após o login (uma vez só).
    if st.session_state.pop("auth_boas_vindas", False):
        st.toast(f"Bem-vindo, {st.session_state.get('auth_nome', '')}!", icon=":material/waving_hand:")

    # Usuário logado e botão Sair.
    bloco_usuario()

    with st.sidebar:
        # Rodapé da barra lateral, comum a todas as páginas.
        st.html(
            '<div class="eco-sidebar__footer">'
            "Fonte dos dados: Banco Central do Brasil (BCB)<br>"
            "Agente de IA para análise de indicadores econômicos brasileiros."
            "</div>"
        )

# Executa a página escolhida no menu.
pagina_atual.run()

# Comando recomendado para rodar a aplicação com o ambiente virtual do projeto:
# .\venv\Scripts\python.exe -m streamlit run app.py
#.\venv\Scripts\python.exe -m scripts.usuarios exportar-secrets - comando para exportar secrets do Stremlit para o terminal