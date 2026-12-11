from pathlib import Path
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_community.utilities.sql_database import SQLDatabase
from sqlalchemy import create_engine
import os
import re
import sqlite3


load_dotenv(Path(__file__).resolve().parent.parent / ".env")

# ====================================
# Configuração do Banco de dados


BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DB_PATH = os.path.abspath(
    os.path.join(
        BASE_DIR,
        "..",
        "database",
        "economia.db"
    )
)

def criar_engine_somente_leitura(caminho_db):
    """Cria um engine SQLAlchemy que abre o SQLite apenas para leitura.

    Duas camadas de proteção:
    - mode=ro: o próprio SQLite recusa qualquer escrita no arquivo;
    - PRAGMA query_only: a conexão rejeita comandos que alterem dados.
    """
    caminho = Path(caminho_db).resolve()
    if not caminho.is_file():
        raise FileNotFoundError(f"Banco de dados não encontrado: {caminho}")

    uri = f"{caminho.as_uri()}?mode=ro"

    def _conectar():
        conexao = sqlite3.connect(uri, uri=True, check_same_thread=False)
        conexao.execute("PRAGMA query_only = ON")
        return conexao

    return create_engine("sqlite://", creator=_conectar)


engine = criar_engine_somente_leitura(DB_PATH)

db = SQLDatabase(engine)


# LLM para gerar SQL e analisar resultados.
# O modelo gratuito da OpenRouter pode ser rate-limited ou ficar indisponível.
# Por isso, sempre preferimos um modelo configurado no ambiente e deixamos fallback seguro.
DEFAULT_MODEL_OPTIONS = [
    "openai/gpt-4o-mini",
    "google/gemma-3-27b-it",
    "google/gemma-4-31b-it:free",
]


def resolve_model_name():
    configured_model = os.getenv("OPENROUTER_MODEL", "").strip()
    if configured_model:
        return configured_model
    return DEFAULT_MODEL_OPTIONS[0]


llm = ChatOpenAI(
    model=resolve_model_name(),
    api_key=os.getenv("OPENROUTER_API_KEY"),
    base_url="https://openrouter.ai/api/v1"
)

# Evitar erros de conexão com o modelo, caso a chave de API esteja incorreta ou o modelo não esteja disponível.
def _invoke_llm(prompt: str):
    try:
        return llm.invoke(prompt)
    except Exception as exc:
        raise RuntimeError(
            f"Erro ao consultar o modelo IA '{llm.model_name}'. "
            "O modelo pode estar indisponível, rate-limited ou a chave OPENROUTER_API_KEY pode estar inválida. "
            f"Defina OPENROUTER_MODEL em .env para um modelo estável e confirme a chave. Detalhe: {exc}"
        ) from exc

# PEGAR SCHEMA


schema = db.get_table_info()

# ====================================
# GERAR SQL
# ====================================

def gerar_sql(pergunta):

#Engeharia de prompt para treinar o modelo
    prompt_sql = f"""
Você é um agente de inteligência artificial econômica conectado com  um baco de dados SQLite.

Seu trabalho é:
- Entender a Intenção e pergunta do usuário
- Consultar dados reais
- Gerar SQL válido
- Buscar informações mais relevantes
-Lidar com ausência de dados
-Nunca inventar informações

REGRAS:
-Gere apenas SQL SQLite válido
-Nunca Explique o SQL
-Nunca use markdown 
-Nuca use ```sql   
-Utilize apenas SELECT
-nunca utlize:
DEKETE, UPDATE,INSERT,ALTER
-Nunca invente tabelas ou colunas, use apenas as disponíveis 
-Sempre utilize as tabelas disponíveis e reais do banco 
-Quando o usuário pedir hoje,atual,ontem,mais recente,ùltimo valor e não existir exatamente a essa data atual, busque o valor mais próximo da data atual
- Sempre priorize retorna: 
data + valor
-Caso o usuário peça comparação, média e afins, busque utilizar funções como AVG,MAX,MIN,COUNT e busqye utilizar GROUP By e JOIN quando necessário


TABELAS DISPONÍVEIS:
{schema}

PERGUNTA:
{pergunta}
"""

    resposta_sql = _invoke_llm(prompt_sql)

    sql = resposta_sql.content.strip()

    return sql

# ====================================
# VALIDAR SQL
# ====================================

class ConsultaBloqueadaError(ValueError):
    """Consulta SQL recusada pela validação de segurança."""


# Palavras que indicam escrita, alteração de estrutura ou administração do banco.
_PALAVRAS_PROIBIDAS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|ATTACH|DETACH|"
    r"PRAGMA|VACUUM|REINDEX|ANALYZE|UPSERT|GRANT|REVOKE|LOAD_EXTENSION)\b"
    r"|\bREPLACE\s+INTO\b",
    re.IGNORECASE,
)

# Literais de texto ('...'), identificadores entre aspas ("...", `...`, [...]) e comentários.
_LITERAIS_E_COMENTARIOS = re.compile(
    r"'(?:[^']|'')*'"
    r'|"(?:[^"]|"")*"'
    r"|`[^`]*`"
    r"|\[[^\]]*\]"
    r"|--[^\n]*"
    r"|/\*.*?\*/",
    re.DOTALL,
)


def _remover_bloco_markdown(sql):
    """Extrai o SQL caso o modelo o devolva dentro de ```sql ... ```."""
    bloco = re.search(r"```(?:sql|sqlite)?\s*(.*?)```", sql, re.DOTALL | re.IGNORECASE)
    if bloco:
        return bloco.group(1)
    return sql.replace("```", "")


def validar_sql(sql):
    """Retorna o SQL limpo se for uma única consulta de leitura (SELECT ou WITH ... SELECT).

    Lança ConsultaBloqueadaError em qualquer outro caso.
    """
    if not isinstance(sql, str) or not sql.strip():
        raise ConsultaBloqueadaError("Consulta vazia.")

    limpo = _remover_bloco_markdown(sql).strip()
    limpo = limpo.rstrip(";").strip()
    if not limpo:
        raise ConsultaBloqueadaError("Consulta vazia.")

    # Analisa apenas o código, ignorando textos entre aspas e comentários.
    codigo = _LITERAIS_E_COMENTARIOS.sub(" ", limpo)

    if ";" in codigo:
        raise ConsultaBloqueadaError("Apenas uma instrução SQL é permitida por consulta.")

    primeira_palavra = codigo.strip().split(None, 1)[0].upper() if codigo.strip() else ""
    if primeira_palavra not in {"SELECT", "WITH"}:
        raise ConsultaBloqueadaError("Apenas consultas SELECT ou WITH ... SELECT são permitidas.")

    proibida = _PALAVRAS_PROIBIDAS.search(codigo)
    if proibida:
        raise ConsultaBloqueadaError(
            f"Operação não permitida na consulta: {proibida.group(0).upper()}."
        )

    if not re.search(r"\bSELECT\b", codigo, re.IGNORECASE):
        raise ConsultaBloqueadaError("A consulta precisa conter um SELECT.")

    return limpo


# ====================================
# EXECUTAR SQL
# ====================================

def executar_sql(sql):

    try:
        sql_seguro = validar_sql(sql)
    except ConsultaBloqueadaError as e:
        return f"Consulta bloqueada por segurança: {e}"

    try:

        resultado = db.run(sql_seguro)

        return resultado

    except Exception as e:

        return f"Erro ao executar SQL: {e}"

# ====================================
# ANALISAR RESULTADO
# ====================================

def analisar_resposta(pergunta, resultado):

    prompt_analise = f"""
Você é um analista econômico profissional e especialista em dados.

Seu trabalho é:
- interpretar os dados retornados do SQL
- responder naturalmente
- explicar de forma clara e explicar tendências, médias e insights
- resumir os dados mais importantes
- informar limitações dos dados quando necessário
- ser profissional e objetivo

Regras de resposta:
- Responda apenas em texto natural, sem SQL, sem markdown e sem blocos de código.
- Não apresente o comando SQL gerado.
- Se o resultado vier em formato SQL, ignore o SQL e responda com a interpretação dos dados.
- Nunca invente informações.
- Seja claro, objetivo e útil.
- Se não houver dados suficientes, explique isso naturalmente.
- quando ousuário perguntar de valor, responda o valor que ele está pedindo porém explique esse valor e
pergunte se pode ajudar com algo mais,como comparações, tendências e afins

Tom de resposta:
- Profissional, com tom descontráido apenas quando for adequado.

PERGUNTA DO USUÁRIO:
{pergunta}

RESULTADO SQL:
{resultado}
"""

    resposta_final = _invoke_llm(prompt_analise)

    return resposta_final.content


# PIPELINE COMPLETO do Agente analista 

def perguntar_banco(pergunta, debug=False):

    sql = gerar_sql(pergunta)

    if debug:
        print("\nSQL GERADO:")
        print(sql)

    resultado = executar_sql(sql)

    if debug:
        print("\nRESULTADO SQL:")
        print(resultado)

    resposta = analisar_resposta(
        pergunta,
        resultado
    )

    return resposta

#orquestrador


if __name__ == "__main__":
    print("\n===========================")
    print("BANCO DA IA")
    print("===========================")
    print(DB_PATH)
#Comando para rodar o agente: python -m Services.sql_agent