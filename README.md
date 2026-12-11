# Econom.IA

Plataforma de inteligência econômica para acompanhar e interpretar indicadores brasileiros (dólar, SELIC e IPCA). Combina um painel com os indicadores mais recentes, um agente de IA que responde perguntas sobre os dados, um relatório Power BI e o monitoramento do banco de dados, tudo protegido por login.

A interface é feita com Streamlit; os dados ficam em SQLite e o agente usa um modelo de linguagem pela OpenRouter.

## Funcionalidades

- **Login seguro**: acesso protegido por usuário e senha. As senhas são guardadas apenas como hash (scrypt com sal), há bloqueio após tentativas incorretas e a sessão expira após 30 minutos sem uso.
- **Painel de indicadores**: cards de dólar, SELIC e IPCA com valor atual, variação, data de referência e gráfico de tendência.
- **Agente de IA**: responde perguntas em linguagem natural, gerando consultas SQL somente leitura sobre os dados e explicando os resultados. Inclui sugestões de perguntas e opção de nova conversa.
- **Relatório Power BI**: relatório incorporado com análises históricas, com opção de recarregar ou abrir no Power BI.
- **Pipeline**: monitora o banco SQLite (conexão, total de registros e data mais recente de cada tabela).

## Tecnologias

- Python 3.13
- Streamlit (interface, navegação e gráficos com Altair)
- LangChain com a API compatível com OpenAI, via OpenRouter
- SQLite e SQLAlchemy
- Power BI (relatório incorporado)

## Dados

O banco `database/economia.db` contém as tabelas `dolar`, `selic`, `ipca` e `indicadores_mensais`, com dados do Banco Central do Brasil (SGS). Cada tabela de indicador inclui a data, o valor e campos de calendário (ano, mês, dia e trimestre).

A coleta e a atualização dos dados são feitas por um projeto separado de coleta de indicadores, que copia o banco atualizado para esta pasta. Este aplicativo **apenas lê** o banco: o acesso é feito em modo somente leitura, e o agente só pode executar consultas `SELECT`.

## Estrutura

```text
.
├── app.py                  # Ponto de entrada: login, navegação e página do agente
├── iniciar.ps1             # Inicia o app sem abrir um segundo servidor na porta 8501
├── paginas/
│   ├── bi.py               # Relatório Power BI
│   └── 4_pipeline.py       # Monitoramento do banco de dados
├── Services/
│   ├── sql_agent.py        # Agente de IA e validação das consultas SQL
│   ├── database.py         # Conexão somente leitura com o SQLite
│   ├── pipeline_status.py  # Resumo das tabelas para a página Pipeline
│   └── auth.py             # Autenticação (hash de senha, bloqueio, contas)
├── ui/
│   ├── tema.py             # Estilo e cabeçalho das páginas
│   ├── componentes.py      # Cards, formatação e gráficos
│   └── login.py            # Tela de login e controle da sessão
├── scripts/
│   └── usuarios.py         # Gerenciamento de usuários pelo terminal
├── assets/                 # Logo e CSS
├── .streamlit/config.toml  # Tema visual
├── database/economia.db    # Dados econômicos
├── tests/                  # Testes automatizados
└── requirements.txt        # Dependências
```

> A pasta das páginas se chama `paginas/` (e não `pages/`) de propósito: com uma pasta `pages/`, o Streamlit permitiria abrir as páginas diretamente pela URL, sem passar pelo login.

## Configuração local

1. Crie o ambiente virtual e instale as dependências:

   ```powershell
   python -m venv venv
   .\venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

2. Crie o arquivo `.env` a partir do exemplo e preencha sua chave da OpenRouter:

   ```powershell
   Copy-Item .env.example .env
   ```

   O modelo pode ser ajustado em `OPENROUTER_MODEL` (padrão: `openai/gpt-4o-mini`). **Nunca envie o `.env` ao GitHub.**

## Como executar

```powershell
.\iniciar.ps1
```

O script verifica se já existe um servidor na porta 8501 antes de iniciar. Se o Windows bloquear a execução de scripts, use:

```powershell
powershell -ExecutionPolicy Bypass -File .\iniciar.ps1
```

Ou inicie diretamente com o Python do ambiente virtual:

```powershell
.\venv\Scripts\python.exe -m streamlit run app.py
```

Acesse em `http://localhost:8501`.

## Usuários

### No computador local

As contas ficam no banco `credenciais/usuarios.db`, que **não é enviado ao GitHub**.

- **Primeiro acesso**: enquanto não houver nenhum usuário, a tela de login mostra o formulário "Primeiro acesso" (somente quando o app é aberto no próprio computador, em `localhost`).
- **Demais usuários**, pelo terminal:

  ```powershell
  .\venv\Scripts\python.exe -m scripts.usuarios criar
  .\venv\Scripts\python.exe -m scripts.usuarios listar
  .\venv\Scripts\python.exe -m scripts.usuarios senha <usuario>
  .\venv\Scripts\python.exe -m scripts.usuarios remover <usuario>
  .\venv\Scripts\python.exe -m scripts.usuarios desbloquear <usuario>
  ```

Regras de acesso: senha com no mínimo 10 caracteres; 5 tentativas incorretas em 10 minutos bloqueiam o usuário por 5 minutos; a sessão expira após 30 minutos sem uso; atualizar a página pede login novamente.

### Na nuvem (Streamlit Community Cloud)

Na nuvem não há cadastro pela tela: as contas vêm dos **Secrets** do app, apenas com o nome e o hash da senha. Para gerar esse trecho a partir das contas locais:

```powershell
.\venv\Scripts\python.exe -m scripts.usuarios exportar-secrets
```

Para dar ou remover acesso na nuvem, edite as contas nos Secrets do app. Alterações feitas no computador local precisam ser exportadas novamente.

## Deploy no Streamlit Community Cloud

1. Envie o código para o GitHub (o `.env` e a pasta `credenciais/` são ignorados pelo `.gitignore`).
2. Em [share.streamlit.io](https://share.streamlit.io), crie um app apontando para este repositório, branch `main` e arquivo `app.py`.
3. Em **Advanced settings**, escolha **Python 3.13** e preencha os **Secrets**:

   ```toml
   OPENROUTER_API_KEY = "sua-chave"
   OPENROUTER_MODEL = "openai/gpt-4o-mini"

   # Cole aqui o resultado de: python -m scripts.usuarios exportar-secrets
   [usuarios."seu@email.com"]
   nome = "Seu nome"
   senha_hash = "scrypt$..."
   ```

4. Clique em **Deploy**.

Observação: na nuvem, o banco `economia.db` corresponde à versão enviada ao GitHub. Para atualizar os dados publicados, envie novamente o banco atualizado.

## Testes

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests
```

Os testes usam bancos temporários e senhas geradas na hora; não alteram o banco econômico nem o banco de usuários. O agente de IA é simulado, sem chamadas à OpenRouter.

## Segurança

- Chaves e credenciais ficam fora do código: `.env` no uso local e Secrets na nuvem.
- Senhas nunca são gravadas em texto puro.
- O banco econômico é acessado somente para leitura, e o agente só executa consultas `SELECT` validadas.
- As páginas internas só existem para usuários autenticados.
