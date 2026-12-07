import streamlit as st
from dotenv import load_dotenv
from pathlib import Path
import os

# variavel de ambiente
load_dotenv(Path(__file__).resolve().parent / ".env")

from Services.sql_agent import perguntar_banco


# configurando a interface do Streamlit
st.set_page_config(
    page_title="Econom.IA",
    page_icon="📊",
    layout="wide"
)

# SIDEBAR para mostrar os ultimos dados 
with st.sidebar:
    st.title("📊 Econom.IA")
    st.caption("Agente de IA para análise de indicadores econômicos brasileiros.")
    st.divider()

    st.subheader("📈 Últimos indicadores")


    try:

        from Services.sql_agent import engine 
        import pandas as pd

        dolar = pd.read_sql("SELECT dolar FROM dolar ORDER BY data DESC LIMIT 1", engine).iloc[0, 0]
        selic = pd.read_sql("SELECT selic FROM selic ORDER BY data DESC LIMIT 1", engine).iloc[0, 0]
        ipca  = pd.read_sql("SELECT ipca FROM ipca ORDER BY data DESC LIMIT 1", engine).iloc[0, 0]

        st.metric("💵 Dólar", f"R$ {dolar:.4f}")
        st.metric("🏦 SELIC", f"{selic:.6f}%") 
        st.metric("📉 IPCA",  f"{ipca:.2f}%")


    except Exception as e:
        st.warning(f"Não foi possível carregar os indicadores.")

    st.divider()

    if st.button("🗑️ Limpar conversa"):
        st.session_state.messages = []
        st.rerun()

    st.divider()
    st.caption("Fonte: Banco Central do Brasil · BCB")


st.title("Welcome to Econom.IA 📊")
st.caption("Converse com seu agente e consulte indicadores econômicos em tempo real!")

# memoria do agente — SEMPRE antes de usar st.session_state.messages
if "messages" not in st.session_state:
    st.session_state.messages = []

# Mensagem de boas vindas quando chat vazio
if not st.session_state.messages:
    st.info("Olá! 👋 Sou seu agente de economia. Vou ajudar você a entender melhor os dados econômicos.")

# Mostrar histórico de mensagens
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# Input do usuário
prompt = st.chat_input("pergunte algo para o agente de economia")


if prompt:
    # Salvar a mensagem do usuário
    st.session_state.messages.append(
        {"role": "user", "content": prompt}
    )
    with st.chat_message("user"):
        st.write(prompt)

    # Gerar resposta do agente
    with st.spinner("o agente está pensando..."):
        resposta = perguntar_banco(prompt)

    # Salvar e exibir a resposta
    st.session_state.messages.append(
        {"role": "assistant", "content": resposta}
    )
    with st.chat_message("assistant"):
        st.markdown(resposta)

# Comando recomendado para rodar a aplicação com o ambiente virtual do projeto:
# .\venv\Scripts\python.exe -m streamlit run app.py

#python -m streamlit run app.py