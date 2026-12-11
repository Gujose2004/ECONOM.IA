import streamlit as st

from ui.componentes import card_kpi, formatar_data, formatar_numero
from ui.tema import cabecalho_pagina

cabecalho_pagina(
    "Monitoramento do banco de dados",
    "Situação da base SQLite local usada pelo agente. Esta página apenas lê o banco.",
    rotulo="Econom.IA · Pipeline",
)


def _mostrar_detalhes(erro):
    # Mostra o erro real de forma discreta, sem esconder a causa do problema.
    with st.expander("Detalhes técnicos"):
        st.code(erro)


# ====================================
# Importação
# ====================================
# O Pipeline usa apenas o módulo de banco (Services.database, via pipeline_status).
# Ele NÃO importa Services.sql_agent: assim não carrega LangChain nem OpenRouter
# e continua funcionando mesmo que o agente de IA esteja indisponível.
try:
    from Services.pipeline_status import resumo_tabelas, verificar_conexao
except Exception as exc:
    st.error("Não foi possível carregar o módulo de status do banco de dados.")
    _mostrar_detalhes(f"{type(exc).__name__}: {exc}")
    st.stop()

# ====================================
# Conexão (faixa de status no topo)
# ====================================
status = verificar_conexao()
if not status["conectado"]:
    st.error("Falha ao conectar ao banco SQLite.", icon=":material/error:")
    _mostrar_detalhes(status["erro"])
    st.stop()

if status["somente_leitura"]:
    st.success("SQLite conectado em modo somente leitura.", icon=":material/check_circle:")
else:
    st.warning("SQLite conectado, mas o modo somente leitura não está ativo.", icon=":material/warning:")

# ====================================
# Última atualização e registros
# ====================================
try:
    resumo = resumo_tabelas()
except Exception as exc:
    st.error("Não foi possível consultar as tabelas do banco.")
    _mostrar_detalhes(f"{type(exc).__name__}: {exc}")
    st.stop()


# ====================================
# Resumo geral
# ====================================
# Valores apenas apresentados: total de registros e a data mais recente entre as tabelas.
resumo_geral = st.columns(2)
with resumo_geral[0]:
    # Separador de milhar no padrão brasileiro (6.398 em vez de 6,398).
    card_kpi("total_registros", "Total de registros", formatar_numero(resumo["registros"].sum(), 0),
             referencia=f"{len(resumo)} tabelas monitoradas")
with resumo_geral[1]:
    card_kpi("dado_recente", "Dado mais recente", formatar_data(resumo["ultima_data"].max()),
             referencia="maior data entre as tabelas")

# ====================================
# Uma tabela por card: registros e última data disponível
# ====================================
st.subheader("Tabelas do banco", anchor=False)

colunas = st.columns(len(resumo))
for coluna, linha in zip(colunas, resumo.itertuples()):
    with coluna:
        card_kpi(
            f"tabela_{linha.tabela}", linha.indicador,
            formatar_numero(linha.registros, 0),
            referencia=f"registros · última data {formatar_data(linha.ultima_data)}",
        )

# ====================================
# Detalhes (tabela completa)
# ====================================
st.subheader("Detalhes por tabela", anchor=False)

tabela_exibicao = resumo.assign(
    registros=resumo["registros"].map(lambda v: formatar_numero(v, 0)),
    primeira_data=resumo["primeira_data"].map(formatar_data),
    ultima_data=resumo["ultima_data"].map(formatar_data),
)
st.dataframe(
    tabela_exibicao,
    hide_index=True,
    width="stretch",
    column_config={
        "tabela": "Tabela",
        "indicador": "Indicador",
        "registros": st.column_config.TextColumn("Registros"),
        "primeira_data": "Primeira data",
        "ultima_data": "Última data",
    },
)

st.caption(
    "O Econom.IA apenas lê este banco. A coleta das APIs e a atualização dos dados são feitas "
    "pelo projeto de coleta de indicadores, por meio de uma tarefa agendada."
)
