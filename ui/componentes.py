"""Componentes visuais reutilizáveis: formatação brasileira, variação, sparkline e card de KPI.

A única leitura de dados aqui é `carregar_serie_recente`, feita pelo engine somente leitura
de Services.database. Nada neste módulo altera o banco.
"""

from html import escape

import altair as alt
import pandas as pd
import streamlit as st
from sqlalchemy import text

from Services.database import obter_engine

# Cores do tema (mesmos valores de .streamlit/config.toml e assets/style.css).
COR_LINHA_SPARKLINE = "#5B6B8C"   # tom de baixa ênfase: a tendência fica em segundo plano
COR_DESTAQUE = "#C9A54C"          # dourado: marca o valor mais recente


# ====================================
# Formatação no padrão brasileiro
# ====================================

def formatar_numero(valor, casas=2):
    """1234.5 -> '1.234,50'. Valores ausentes viram '—'."""
    if valor is None or pd.isna(valor):
        return "—"
    texto = f"{float(valor):,.{casas}f}"
    # Troca os separadores do padrão americano pelo brasileiro.
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def formatar_moeda(valor, casas=4):
    """5.6706 -> 'R$ 5,6706' (o dólar PTAX usa 4 casas decimais)."""
    numero = formatar_numero(valor, casas)
    return numero if numero == "—" else f"R$ {numero}"


def formatar_percentual(valor, casas=2):
    """13.75 -> '13,75%'."""
    numero = formatar_numero(valor, casas)
    return numero if numero == "—" else f"{numero}%"


def formatar_data(valor):
    """Timestamp/data -> 'dd/mm/aaaa'."""
    if valor is None or pd.isna(valor):
        return "—"
    return pd.Timestamp(valor).strftime("%d/%m/%Y")


# ====================================
# Leitura das séries recentes (somente leitura)
# ====================================

# Tabelas que o painel pode ler. Lista fixa: nenhum nome vem de entrada do usuário,
# por isso é seguro usá-los na consulta. Em cada tabela, a coluna de valor tem o mesmo nome.
TABELAS_PAINEL = ("dolar", "selic", "ipca")


@st.cache_data(ttl=600, show_spinner=False)
def carregar_serie_recente(tabela, limite):
    """Últimos `limite` registros de um indicador, em ordem cronológica (colunas: data, valor).

    Cache de 10 minutos: o banco é atualizado uma vez por dia pelo projeto de coleta,
    então não há motivo para repetir a consulta a cada interação da página.
    """
    if tabela not in TABELAS_PAINEL:
        raise ValueError(f"Tabela não permitida no painel: {tabela}")

    consulta = text(f'SELECT data, "{tabela}" AS valor FROM "{tabela}" ORDER BY data DESC LIMIT :limite')
    with obter_engine().connect() as conexao:
        df = pd.read_sql(consulta, conexao, params={"limite": int(limite)}, parse_dates=["data"])
    return df.sort_values("data").reset_index(drop=True)


def carregar_serie_completa(tabela):
    """Todos os registros de um indicador (no SQLite, LIMIT -1 significa sem limite)."""
    return carregar_serie_recente(tabela, -1)


# ====================================
# Variação entre dois registros
# ====================================

def calcular_variacao(atual, anterior, modo="percentual", casas=2):
    """Compara o registro atual com o anterior, apenas para exibição.

    modo="percentual": variação relativa (ex.: dólar, '+0,41%').
    modo="pontos": diferença em pontos percentuais, usada para taxas (SELIC, IPCA: '+0,25 p.p.').

    Retorna dict com 'direcao' ('alta', 'baixa', 'estavel' ou None) e 'texto' com sinal.
    """
    if atual is None or anterior is None or pd.isna(atual) or pd.isna(anterior):
        return {"direcao": None, "texto": "—"}

    if modo == "percentual":
        if anterior == 0:
            return {"direcao": None, "texto": "—"}
        delta = (atual - anterior) / abs(anterior) * 100
        sufixo = "%"
    else:
        delta = atual - anterior
        sufixo = " p.p."

    # Arredonda antes de decidir a direção: variações que somem no arredondamento são "estável".
    delta = round(delta, casas)
    if delta > 0:
        direcao, sinal = "alta", "+"
    elif delta < 0:
        direcao, sinal = "baixa", "−"   # sinal de menos tipográfico
    else:
        direcao, sinal = "estavel", ""

    return {"direcao": direcao, "texto": f"{sinal}{formatar_numero(abs(delta), casas)}{sufixo}"}


# ====================================
# Sparkline (tendência recente)
# ====================================

def grafico_sparkline(df, coluna_valor, formatar_valor=formatar_numero, altura=56):
    """Mini gráfico de linha (Altair) com a série recente de um indicador.

    df precisa das colunas 'data' e `coluna_valor`. Sem eixos nem grade: a sparkline
    mostra só o comportamento; os valores exatos aparecem no tooltip ao passar o mouse.
    """
    dados = df[["data", coluna_valor]].dropna().sort_values("data").copy()
    dados = dados.rename(columns={coluna_valor: "valor"})
    # Textos já formatados para o tooltip (data e valor no padrão brasileiro).
    dados["Data"] = dados["data"].map(formatar_data)
    dados["Valor"] = dados["valor"].map(formatar_valor)

    base = alt.Chart(dados).encode(
        x=alt.X("data:T", axis=None),
        # zero=False: a escala acompanha a faixa dos dados, evitando uma linha "achatada".
        y=alt.Y("valor:Q", axis=None, scale=alt.Scale(zero=False)),
    )
    linha = base.mark_line(color=COR_LINHA_SPARKLINE, strokeWidth=2, interpolate="monotone")
    # Pontos invisíveis e largos: área de hover maior que a linha, com tooltip.
    alvo_hover = base.mark_circle(size=160, opacity=0).encode(tooltip=["Data:N", "Valor:N"])
    # Último valor destacado em dourado.
    ultimo = base.transform_window(
        ordem="rank()", sort=[alt.SortField("data", order="descending")]
    ).transform_filter("datum.ordem == 1").mark_circle(size=64, color=COR_DESTAQUE, opacity=1)

    return (
        (linha + alvo_hover + ultimo)
        .properties(height=altura)
        # Tudo em um só configure(): chamadas separadas se sobrescrevem.
        .configure(background="transparent", view=alt.ViewConfig(strokeWidth=0))
    )


# ====================================
# Evolução completa (gráfico ampliado + tabela)
# ====================================

def grafico_evolucao(df, formatar_valor=formatar_numero, altura=340):
    """Gráfico de linha com eixos e o histórico inteiro. df: colunas 'data' e 'valor'."""
    dados = df[["data", "valor"]].dropna().copy()
    dados["Data"] = dados["data"].map(formatar_data)
    dados["Valor"] = dados["valor"].map(formatar_valor)

    # Ponto mais próximo do mouse, para ler qualquer data sem mirar na linha.
    proximo = alt.selection_point(nearest=True, on="pointerover", fields=["data"],
                                  empty=False, clear="pointerout")
    base = alt.Chart(dados).encode(
        x=alt.X("data:T", title=None, axis=alt.Axis(format="%m/%Y", grid=False, labelOverlap=True)),
        y=alt.Y("valor:Q", title=None, scale=alt.Scale(zero=False),
                axis=alt.Axis(labelExpr="replace(format(datum.value, '.2f'), '.', ',')")),
    )
    linha = base.mark_line(color=COR_DESTAQUE, strokeWidth=2)
    alvo_hover = base.mark_circle(size=80, opacity=0).encode(
        tooltip=["Data:N", "Valor:N"]).add_params(proximo)
    marcador = base.mark_circle(size=70, color=COR_DESTAQUE).encode(
        opacity=alt.condition(proximo, alt.value(1), alt.value(0)))

    return (
        (linha + marcador + alvo_hover)
        .properties(height=altura)
        # Tudo em um só configure(): chamadas separadas se sobrescrevem.
        .configure(
            background="transparent",
            view=alt.ViewConfig(strokeWidth=0),
            axis=alt.AxisConfig(labelColor="#8B95A9", gridColor="#22304D",
                                domainColor="#22304D", tickColor="#22304D"),
        )
    )


def abrir_evolucao(tabela, rotulo, formatar_valor=formatar_numero):
    """Janela com o gráfico de evolução e a tabela inteira do indicador."""
    @st.dialog(f"Evolução · {rotulo}", width="large")
    def _janela():
        serie = carregar_serie_completa(tabela)
        st.caption(f"{formatar_numero(len(serie), 0)} registros, de "
                   f"{formatar_data(serie['data'].iloc[0])} a {formatar_data(serie['data'].iloc[-1])}.")
        st.altair_chart(grafico_evolucao(serie, formatar_valor), width="stretch", theme=None)
        # Mais recentes primeiro. A data continua como data, para a ordenação da tabela funcionar.
        st.dataframe(
            serie.sort_values("data", ascending=False), hide_index=True, width="stretch", height=300,
            column_config={
                "data": st.column_config.DateColumn("Data", format="DD/MM/YYYY"),
                "valor": st.column_config.NumberColumn(rotulo),
            },
        )

    _janela()


# ====================================
# Card de KPI
# ====================================

def card_kpi(chave, rotulo, valor, variacao=None, referencia="", serie=None,
             coluna_serie=None, formatar_valor=formatar_numero, legenda_variacao="vs. anterior",
             alta_e_ruim=False, botao_evolucao=False):
    """Card de indicador: rótulo, valor atual, variação (seta + sinal + cor) e data de referência.

    `chave` gera a classe CSS st-key-kpi_<chave>, usada pelo estilo do card.
    `serie` (DataFrame com 'data' e `coluna_serie`) é opcional e vira a sparkline.
    `alta_e_ruim=True` inverte só as cores (alta em vermelho, baixa em verde), como na inflação.
    A seta e o sinal continuam mostrando a direção real.
    `botao_evolucao=True` mostra "Ver evolução"; a função retorna True quando ele é clicado.
    """
    with st.container(key=f"kpi_{chave}"):
        meta = ""
        if variacao and variacao.get("direcao"):
            direcao = variacao["direcao"]
            seta = {"alta": "▲", "baixa": "▼", "estavel": "■"}[direcao]
            # A classe CSS define a cor: verde para "alta" e vermelho para "baixa".
            cor = {"alta": "baixa", "baixa": "alta"}.get(direcao, direcao) if alta_e_ruim else direcao
            meta += (
                f'<span class="eco-delta eco-delta--{cor}">'
                f'{seta} {escape(variacao["texto"])}</span>'
                f'<span class="eco-kpi__ref">{escape(legenda_variacao)}</span>'
            )
        if referencia:
            # O separador "·" só aparece quando há uma variação antes da referência.
            separador = "· " if meta else ""
            meta += f'<span class="eco-kpi__ref">{separador}{escape(referencia)}</span>'

        st.html(
            f'<div class="eco-kpi__label">{escape(rotulo)}</div>'
            f'<div class="eco-kpi__value">{escape(valor)}</div>'
            f'<div class="eco-kpi__meta">{meta}</div>'
        )

        if serie is not None and coluna_serie and not serie.empty:
            st.altair_chart(
                grafico_sparkline(serie, coluna_serie, formatar_valor=formatar_valor),
                width="stretch",
                theme=None,   # cores e fundo definidos no próprio gráfico
            )

        return botao_evolucao and st.button(
            "Ver evolução", key=f"evolucao_{chave}", icon=":material/show_chart:", width="stretch")
