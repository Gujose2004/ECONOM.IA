import subprocess
import sys
import time
import tomllib
import unittest
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

from ui import componentes as c
from ui import tema

RAIZ = Path(__file__).resolve().parent.parent

# Sessão já autenticada (as páginas internas exigem login).
SESSAO_AUTENTICADA = {"auth_usuario": "teste", "auth_nome": "Teste"}

LOGIN_NO_SUBPROCESSO = (
    "import time\n"
    "at.session_state['auth_usuario'] = 'teste'\n"
    "at.session_state['auth_nome'] = 'Teste'\n"
    "at.session_state['auth_ultima_atividade'] = time.time()\n"
)


def app_autenticado():
    at = AppTest.from_file(str(RAIZ / "app.py"), default_timeout=120)
    for chave, valor in SESSAO_AUTENTICADA.items():
        at.session_state[chave] = valor
    at.session_state["auth_ultima_atividade"] = time.time()
    return at


class FormatacaoTests(unittest.TestCase):
    def test_numero_no_padrao_brasileiro(self):
        self.assertEqual(c.formatar_numero(1234.5), "1.234,50")
        self.assertEqual(c.formatar_numero(0.14, 2), "0,14")
        self.assertEqual(c.formatar_numero(None), "—")
        self.assertEqual(c.formatar_numero(float("nan")), "—")

    def test_moeda_percentual_e_data(self):
        self.assertEqual(c.formatar_moeda(5.6706), "R$ 5,6706")
        self.assertEqual(c.formatar_percentual(13.75), "13,75%")
        self.assertEqual(c.formatar_percentual(None), "—")
        self.assertEqual(c.formatar_data(pd.Timestamp("2026-12-07")), "07/12/2026")
        self.assertEqual(c.formatar_data(pd.NaT), "—")


class VariacaoTests(unittest.TestCase):
    def test_variacao_percentual(self):
        v = c.calcular_variacao(5.6706, 5.6934)
        self.assertEqual(v["direcao"], "baixa")
        self.assertEqual(v["texto"], "−0,40%")

    def test_variacao_em_pontos_percentuais(self):
        v = c.calcular_variacao(14.0, 13.75, modo="pontos")
        self.assertEqual(v, {"direcao": "alta", "texto": "+0,25 p.p."})

    def test_variacao_estavel_e_ausente(self):
        self.assertEqual(c.calcular_variacao(13.75, 13.75, modo="pontos")["direcao"], "estavel")
        self.assertEqual(c.calcular_variacao(None, 1.0), {"direcao": None, "texto": "—"})
        self.assertEqual(c.calcular_variacao(1.0, 0.0)["direcao"], None)


class SparklineTests(unittest.TestCase):
    def test_gera_grafico_valido(self):
        serie = pd.DataFrame({"data": pd.date_range("2026-11-01", periods=10), "dolar": range(10)})
        especificacao = c.grafico_sparkline(serie, "dolar", formatar_valor=c.formatar_moeda).to_dict()
        self.assertEqual(len(especificacao["layer"]), 3)   # linha, alvo de hover e último ponto
        self.assertEqual(especificacao["config"]["background"], "transparent")
        self.assertEqual(especificacao["config"]["view"]["strokeWidth"], 0)

    def test_evolucao_mantem_cores_do_tema_escuro(self):
        serie = pd.DataFrame({"data": pd.date_range("2026-11-01", periods=10), "valor": range(10)})
        config = c.grafico_evolucao(serie).to_dict()["config"]
        self.assertEqual(config["background"], "transparent")
        self.assertEqual(config["axis"]["labelColor"], "#8B95A9")
        self.assertEqual(config["view"]["strokeWidth"], 0)


def _app_card():
    import pandas as pd
    from ui.componentes import calcular_variacao, card_kpi, formatar_moeda
    from ui.tema import aplicar_estilo, cabecalho_pagina

    aplicar_estilo()
    cabecalho_pagina("Título de teste", "Subtítulo")
    serie = pd.DataFrame({"data": pd.date_range("2026-11-01", periods=5), "dolar": [5.5, 5.6, 5.4, 5.7, 5.67]})
    card_kpi("teste", "Dólar", formatar_moeda(5.67), calcular_variacao(5.67, 5.7),
             "07/12/2026", serie, "dolar", formatar_valor=formatar_moeda)


def _app_cores_ipca():
    from ui.componentes import card_kpi
    card_kpi("normal", "Normal", "1", {"direcao": "alta", "texto": "+0,10 p.p."})
    card_kpi("inflacao", "Inflação", "1", {"direcao": "alta", "texto": "+0,10 p.p."}, alta_e_ruim=True)
    card_kpi("inflacao_baixa", "Inflação", "1", {"direcao": "baixa", "texto": "−0,10 p.p."}, alta_e_ruim=True)


class RenderizacaoTests(unittest.TestCase):
    def test_card_e_cabecalho_renderizam_sem_erro(self):
        at = AppTest.from_function(_app_card).run()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.get("vega_lite_chart")), 1)

    def test_alta_e_ruim_inverte_so_a_cor(self):
        at = AppTest.from_function(_app_cores_ipca).run()
        normal, inflacao, inflacao_baixa = [str(e.proto) for e in at.get("html")]
        self.assertIn("eco-delta--alta", normal)            # alta comum: verde
        self.assertIn("eco-delta--baixa", inflacao)         # inflação subindo: vermelho
        self.assertIn("▲", inflacao)                        # seta continua mostrando a alta
        self.assertIn("eco-delta--alta", inflacao_baixa)    # inflação caindo: verde
        self.assertIn("▼", inflacao_baixa)


class FluxoDoChatTests(unittest.TestCase):
    """O chat continua chamando perguntar_banco() e guardando o histórico do mesmo jeito.

    O agente é substituído por um falso para não chamar o OpenRouter durante os testes.
    """

    def setUp(self):
        from unittest import mock
        from Services import sql_agent
        self.patch = mock.patch.object(sql_agent, "perguntar_banco", return_value="Resposta de teste")
        self.agente_falso = self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def _verificar_conversa(self, at, pergunta):
        self.assertFalse(at.exception)
        self.agente_falso.assert_called_once_with(pergunta)
        self.assertEqual(at.session_state["messages"], [
            {"role": "user", "content": pergunta},
            {"role": "assistant", "content": "Resposta de teste"},
        ])

    def test_pergunta_digitada(self):
        at = app_autenticado().run()
        at.chat_input[0].set_value("Qual o valor do dólar?").run()
        self._verificar_conversa(at, "Qual o valor do dólar?")

    def test_sugestao_envia_pelo_mesmo_fluxo(self):
        at = app_autenticado().run()
        at.button(key="sugestao_0").click().run()
        self._verificar_conversa(at, "Qual é a cotação mais recente do dólar?")

    def test_erro_do_agente_mostra_mensagem_amigavel(self):
        self.agente_falso.side_effect = RuntimeError("modelo indisponível")
        at = app_autenticado().run()
        at.chat_input[0].set_value("Pergunta").run()
        self.assertFalse(at.exception)
        self.assertIn("Não consegui consultar o agente agora", at.error[0].value)
        # A falha não entra no histórico, como antes.
        self.assertEqual(at.session_state["messages"], [{"role": "user", "content": "Pergunta"}])


class PowerBITests(unittest.TestCase):
    URL = ("https://app.powerbi.com/reportEmbed?reportId=78a5477e-b6e7-4a6b-8fbd-aa257841d8bc"
           "&autoAuth=true&ctid=38ae2f02-5710-4e12-80bb-83600c3fdf1e")

    def test_relatorio_preserva_endereco_e_ocupa_a_largura(self):
        at = app_autenticado()
        at.switch_page("paginas/bi.py").run()
        self.assertFalse(at.exception)
        iframe = at.get("iframe")[0].proto
        self.assertEqual(iframe.src, self.URL)        # endereço inalterado
        self.assertTrue(iframe.scrolling)
        link = at.get("link_button")[0].proto
        self.assertEqual(link.url, self.URL)          # atalho abre o mesmo relatório
        html = " ".join(str(e.proto) for e in at.get("html"))
        self.assertIn("Relatório Power BI", html)

    def test_usa_st_iframe_e_nao_o_componente_obsoleto(self):
        codigo = (RAIZ / "paginas" / "bi.py").read_text(encoding="utf-8")
        self.assertNotIn("components.v1", codigo)
        self.assertIn("st.iframe(URL_RELATORIO", codigo)

    def test_recarregar_recria_o_relatorio_com_o_mesmo_endereco(self):
        at = app_autenticado()
        at.switch_page("paginas/bi.py").run()
        self.assertEqual(at.session_state["powerbi_recargas"], 0)
        next(b for b in at.button if b.label == "Recarregar relatório").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["powerbi_recargas"], 1)
        # Continua um único relatório, com o mesmo endereço.
        iframes = at.get("iframe")
        self.assertEqual(len(iframes), 1)
        self.assertEqual(iframes[0].proto.src, self.URL)


class PipelineVisualTests(unittest.TestCase):
    """A página Pipeline mostra conexão, registros e última data de cada tabela (sem classificações)."""

    def test_cards_e_detalhes_do_banco(self):
        from Services.pipeline_status import resumo_tabelas
        resumo = resumo_tabelas()

        at = app_autenticado()
        at.switch_page("paginas/4_pipeline.py").run()
        self.assertFalse(at.exception)
        self.assertFalse(at.error)
        self.assertIn("somente leitura", at.success[0].value)

        html = " ".join(str(e.proto) for e in at.get("html"))
        self.assertIn("Monitoramento do banco de dados", html)
        # Total no padrão brasileiro e um card por tabela com a última data.
        self.assertIn(c.formatar_numero(resumo["registros"].sum(), 0), html)
        for linha in resumo.itertuples():
            self.assertIn(linha.indicador, html)
            self.assertIn(f"última data {c.formatar_data(linha.ultima_data)}", html)
        # Nenhuma classificação de "em dia"/"atrasado" (decisão 6.3).
        self.assertNotIn("atrasad", html.lower())
        self.assertNotIn("em dia", html.lower())
        self.assertEqual(len(at.dataframe), 1)


class SerieRecenteTests(unittest.TestCase):
    """Leitura do painel: somente leitura, apenas tabelas permitidas, ordem cronológica."""

    def test_le_os_ultimos_registros_em_ordem(self):
        serie = c.carregar_serie_recente("dolar", 30)
        self.assertEqual(list(serie.columns), ["data", "valor"])
        self.assertEqual(len(serie), 30)
        self.assertTrue(serie["data"].is_monotonic_increasing)

    def test_recusa_tabela_fora_da_lista(self):
        with self.assertRaises(ValueError):
            c.carregar_serie_recente("sqlite_master", 5)


class ConfiguracaoTests(unittest.TestCase):
    def test_config_define_apenas_tema(self):
        # Garante que a porta 8501 e o servidor não são alterados pelo config.toml.
        config = tomllib.loads((RAIZ / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
        self.assertEqual(set(config), {"theme"})

    def test_cards_sem_transform(self):
        # transform num card prende a tela cheia dos gráficos e faz a página oscilar.
        css = tema.CSS_PATH.read_text(encoding="utf-8")
        self.assertNotRegex(css, r"(?<!text-)transform:")

    def test_css_existe(self):
        self.assertTrue(tema.CSS_PATH.is_file())

    def test_ui_nao_carrega_o_agente(self):
        codigo = "import sys, ui.tema, ui.componentes; print([m for m in ('Services.sql_agent','langchain_openai','openai') if m in sys.modules])"
        saida = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, capture_output=True, text=True, check=True)
        self.assertEqual(saida.stdout.strip(), "[]")


def _modulos_do_agente_apos(codigo):
    """Roda `codigo` num Python novo e lista os módulos do agente que ficaram carregados."""
    verificacao = (
        f"{codigo}\n"
        "import sys\n"
        "print([m for m in ('Services.sql_agent', 'langchain_openai', 'openai') if m in sys.modules])\n"
    )
    saida = subprocess.run([sys.executable, "-c", verificacao], cwd=RAIZ,
                           capture_output=True, text=True, timeout=180, check=True)
    return saida.stdout.strip().splitlines()[-1]


class NavegacaoTests(unittest.TestCase):
    """Navegação pelo app.py (st.navigation), sem servidor e sem porta (AppTest)."""

    @classmethod
    def setUpClass(cls):
        # Página inicial: o painel do agente (carrega o agente, mas não chama o modelo).
        cls.inicial = app_autenticado().run()

    def test_pagina_inicial_e_o_agente(self):
        self.assertFalse(self.inicial.exception)
        self.assertFalse(self.inicial.warning, [w.value for w in self.inicial.warning])
        # Campo de conversa com o agente e sugestões de perguntas (chat vazio).
        self.assertEqual(len(self.inicial.chat_input), 1)
        self.assertIn("Qual é a cotação mais recente do dólar?", [b.label for b in self.inicial.button])

    def test_cards_dos_tres_indicadores_com_sparkline(self):
        self.assertEqual(len(self.inicial.get("vega_lite_chart")), 3)
        html = " ".join(str(e.proto) for e in self.inicial.get("html"))
        for rotulo in ["Dólar (venda)", "Meta SELIC (a.a.)", "IPCA mensal"]:
            self.assertIn(rotulo, html)
        self.assertIn("Ref. ", html)   # data de referência

    def test_ver_evolucao_abre_grafico_e_tabela_completa(self):
        from Services.pipeline_status import resumo_tabelas
        totais = resumo_tabelas().set_index("tabela")["registros"]
        for tabela in c.TABELAS_PAINEL:
            with self.subTest(tabela=tabela):
                at = app_autenticado().run()
                self.assertEqual(len(at.dataframe), 0)          # fechada até o clique
                at.button(key=f"evolucao_{tabela}").click().run()
                self.assertFalse(at.exception)
                self.assertFalse(at.warning, [w.value for w in at.warning])
                self.assertEqual(len(at.get("vega_lite_chart")), 4)   # 3 cards + evolução
                self.assertEqual(len(at.dataframe[0].value), totais[tabela])
                self.assertEqual(at.session_state["messages"], [])    # não interfere no chat

    def test_botao_nova_conversa_limpa_o_historico(self):
        at = app_autenticado()
        at.session_state["messages"] = [{"role": "user", "content": "teste"}]
        at.run()
        self.assertEqual(len(at.chat_message), 1)
        next(b for b in at.button if b.label == "Nova conversa").click().run()
        self.assertEqual(at.session_state["messages"], [])
        self.assertEqual(len(at.chat_message), 0)

    def test_paginas_abrem_pelo_menu(self):
        for arquivo in ["paginas/bi.py", "paginas/4_pipeline.py"]:
            with self.subTest(pagina=arquivo):
                at = app_autenticado()
                at.switch_page(arquivo).run()
                self.assertFalse(at.exception)
                self.assertFalse(at.error, [e.value for e in at.error])

    def test_pipeline_pelo_menu_nao_carrega_o_agente(self):
        carregados = _modulos_do_agente_apos(
            "from streamlit.testing.v1 import AppTest\n"
            "at = AppTest.from_file('app.py', default_timeout=120)\n" + LOGIN_NO_SUBPROCESSO +
            "at.switch_page('paginas/4_pipeline.py').run()\n"
            "assert not at.exception, at.exception\n"
            "assert at.success, 'Pipeline não exibiu o status da conexão'"
        )
        self.assertEqual(carregados, "[]")

    def test_power_bi_pelo_menu_nao_carrega_o_agente(self):
        carregados = _modulos_do_agente_apos(
            "from streamlit.testing.v1 import AppTest\n"
            "at = AppTest.from_file('app.py', default_timeout=120)\n" + LOGIN_NO_SUBPROCESSO +
            "at.switch_page('paginas/bi.py').run()\n"
            "assert not at.exception, at.exception"
        )
        self.assertEqual(carregados, "[]")


if __name__ == "__main__":
    unittest.main()
