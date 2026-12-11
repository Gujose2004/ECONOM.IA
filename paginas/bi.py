import streamlit as st

from ui.tema import cabecalho_pagina

# Endereço do relatório incorporado (inalterado).
URL_RELATORIO = "https://app.powerbi.com/reportEmbed?reportId=78a5477e-b6e7-4a6b-8fbd-aa257841d8bc&autoAuth=true&ctid=38ae2f02-5710-4e12-80bb-83600c3fdf1e"

cabecalho_pagina(
    "Relatório Power BI",
    "Análises completas dos indicadores econômicos: séries históricas, comparativos e juro real.",
    rotulo="Econom.IA · Análises",
)

# Contador de recargas: cada clique em "Recarregar" cria o relatório de novo.
if "powerbi_recargas" not in st.session_state:
    st.session_state.powerbi_recargas = 0

# Barra de contexto: aviso de acesso à esquerda, ações à direita.
info, recarregar, abrir = st.columns([3, 1, 1], vertical_alignment="center")
info.caption(
    ":material/lock: O relatório usa login Microsoft. Se não aparecer, entre com a sua conta "
    "ou abra o relatório em uma nova aba."
)
if recarregar.button("Recarregar relatório", icon=":material/refresh:", width="stretch",
                     help="Carrega o relatório de novo, com os dados mais recentes publicados."):
    st.session_state.powerbi_recargas += 1
abrir.link_button("Abrir no Power BI", URL_RELATORIO, icon=":material/open_in_new:", width="stretch")

# Relatório dentro de um card, ocupando toda a largura.
# A chave interna muda a cada recarga: o navegador descarta o iframe antigo e abre um novo
# com o mesmo endereço (o link não é alterado).
with st.container(key="card_powerbi"):
    with st.container(key=f"relatorio_powerbi_{st.session_state.powerbi_recargas}"):
        st.iframe(URL_RELATORIO, height=720)
