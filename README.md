# Econom.IA

Aplicação em desenvolvimento para consultar e interpretar indicadores econômicos brasileiros por meio de um agente de inteligência artificial. A interface é feita com Streamlit; as consultas usam os dados locais em SQLite e um modelo configurado pela OpenRouter.

## Funcionalidades atuais

- Conversa com o agente para responder perguntas sobre os dados econômicos disponíveis.
- Geração de consultas SQL a partir das perguntas e interpretação dos resultados em linguagem natural.
- Exibição dos valores mais recentes de dólar, SELIC e IPCA na barra lateral.
- Histórico de mensagens durante a sessão e opção para limpar a conversa.

## Tecnologias e dados

- Python
- Streamlit
- LangChain e integração compatível com a API da OpenAI
- OpenRouter para acesso ao modelo de linguagem
- SQLite, com o banco `database/economia.db`

O banco contém as tabelas `dolar`, `selic` e `ipca`. Cada tabela inclui a data, o valor do indicador e campos de calendário (ano, mês, dia e trimestre). A interface identifica o Banco Central do Brasil como fonte dos indicadores.

## Estrutura principal

```text
.
├── app.py                 # Interface principal do Streamlit
├── Services/
│   └── sql_agent.py       # Acesso ao banco e fluxo do agente
├── database/
│   └── economia.db        # Dados econômicos em SQLite
├── paginas/
│   └── 4_pipeline.py      # Página de pipeline em desenvolvimento
├── tests/
│   └── test_model_config.py
└── requirements.txt       # Dependências Python
```

## Configuração

1. Use uma instalação de Python compatível com as dependências do projeto.
2. Crie e ative um ambiente virtual e instale as dependências:

   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

3. Crie seu arquivo local `.env` a partir do exemplo:

   ```powershell
   Copy-Item .env.example .env
   ```

   Edite `.env` e substitua `OPENROUTER_API_KEY` pela sua chave da OpenRouter. **Não envie `.env` ao GitHub.** O modelo pode ser ajustado em `OPENROUTER_MODEL`; por padrão, o projeto usa `openai/gpt-4o-mini`.

## Como executar

Com o ambiente virtual ativado, inicie a interface:

```powershell
python -m streamlit run app.py
```

Para executar o módulo do agente diretamente:

```powershell
python -m Services.sql_agent
```

Também é possível executar sem ativar o ambiente virtual, usando diretamente seu Python:

```powershell
.\venv\Scripts\python.exe -m streamlit run app.py
.\venv\Scripts\python.exe -m Services.sql_agent
```

## Testes

Execute os testes de configuração do modelo com:

```powershell
python -m unittest discover -s tests
```
