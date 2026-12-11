"""Autenticação local do Econom.IA.

- Usuários ficam em um SQLite próprio (credenciais/usuarios.db), separado do banco econômico
  e fora do Git. Nenhum usuário é criado automaticamente.
- Senhas nunca são gravadas: apenas um hash scrypt com sal aleatório por senha.
- Tentativas incorretas são registradas para bloquear ataques de força bruta.

Este módulo não usa Streamlit, para poder ser testado e usado pelo script de terminal.
"""

import base64
import hashlib
import hmac
import secrets
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

# Banco de usuários (separado de database/economia.db).
CAMINHO_PADRAO = Path(__file__).resolve().parent.parent / "credenciais" / "usuarios.db"

# Parâmetros do scrypt: ~16 MB de memória por verificação, caro para quem tenta adivinhar.
SCRYPT_N = 2 ** 14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
TAMANHO_SAL = 16

SENHA_TAMANHO_MINIMO = 10

# Bloqueio: 5 falhas dentro de 10 minutos bloqueiam por 5 minutos.
MAX_TENTATIVAS = 5
JANELA_TENTATIVAS = 10 * 60
TEMPO_BLOQUEIO = 5 * 60

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
    usuario       TEXT PRIMARY KEY COLLATE NOCASE,
    nome          TEXT NOT NULL,
    senha_hash    TEXT NOT NULL,
    ativo         INTEGER NOT NULL DEFAULT 1,
    criado_em     TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tentativas_login (
    usuario TEXT NOT NULL COLLATE NOCASE,
    momento REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tentativas_usuario ON tentativas_login (usuario, momento);
"""


class ErroUsuario(ValueError):
    """Dado de usuário inválido (nome vazio, senha curta, usuário repetido...)."""


@dataclass
class ResultadoLogin:
    ok: bool
    nome: str = ""
    motivo: str = ""            # "", "invalido", "bloqueado" ou "sem_usuarios"
    segundos_bloqueio: int = 0


# ====================================
# Hash de senha (scrypt + sal)
# ====================================

def _b64(dados):
    return base64.b64encode(dados).decode("ascii")


def gerar_hash(senha):
    """Gera 'scrypt$n$r$p$sal$hash'. O formato guarda os parâmetros usados,
    o que permite aumentar o custo no futuro sem invalidar senhas antigas."""
    sal = secrets.token_bytes(TAMANHO_SAL)
    derivado = hashlib.scrypt(senha.encode("utf-8"), salt=sal, n=SCRYPT_N, r=SCRYPT_R,
                              p=SCRYPT_P, dklen=SCRYPT_DKLEN)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(sal)}${_b64(derivado)}"


def verificar_hash(senha, hash_armazenado):
    """Confere a senha com o hash gravado. Comparação em tempo constante."""
    try:
        algoritmo, n, r, p, sal_b64, hash_b64 = hash_armazenado.split("$")
        if algoritmo != "scrypt":
            return False
        esperado = base64.b64decode(hash_b64)
        calculado = hashlib.scrypt(senha.encode("utf-8"), salt=base64.b64decode(sal_b64),
                                   n=int(n), r=int(r), p=int(p), dklen=len(esperado))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(calculado, esperado)


# Hash de uma senha aleatória descartável: usado quando o usuário não existe,
# para que o tempo de resposta seja o mesmo e não revele quais usuários existem.
_HASH_FICTICIO = gerar_hash(secrets.token_urlsafe(24))


# ====================================
# Acesso ao banco de usuários
# ====================================

def normalizar_usuario(usuario):
    return (usuario or "").strip().lower()


def _agora_texto():
    return datetime.now().isoformat(timespec="seconds")


def _conectar(caminho=None, criar=False):
    """Abre o banco de usuários. Com criar=False, retorna None se ele ainda não existir
    (o app nunca cria o banco: isso é feito pelo script de gerenciamento)."""
    caminho = Path(caminho or CAMINHO_PADRAO)
    if not criar and not caminho.is_file():
        return None
    caminho.parent.mkdir(parents=True, exist_ok=True)
    conexao = sqlite3.connect(caminho, timeout=5)
    conexao.executescript(_ESQUEMA)
    return conexao


def existem_usuarios(caminho=None):
    conexao = _conectar(caminho)
    if conexao is None:
        return False
    with conexao:
        total = conexao.execute("SELECT COUNT(*) FROM usuarios WHERE ativo = 1").fetchone()[0]
    conexao.close()
    return total > 0


def _validar_senha(senha):
    if len(senha or "") < SENHA_TAMANHO_MINIMO:
        raise ErroUsuario(f"A senha precisa ter pelo menos {SENHA_TAMANHO_MINIMO} caracteres.")


def criar_usuario(usuario, nome, senha, caminho=None):
    usuario = normalizar_usuario(usuario)
    if not usuario:
        raise ErroUsuario("Informe o usuário ou e-mail.")
    _validar_senha(senha)
    agora = _agora_texto()
    conexao = _conectar(caminho, criar=True)
    try:
        with conexao:
            conexao.execute(
                "INSERT INTO usuarios (usuario, nome, senha_hash, ativo, criado_em, atualizado_em) "
                "VALUES (?, ?, ?, 1, ?, ?)",
                (usuario, (nome or "").strip() or usuario, gerar_hash(senha), agora, agora),
            )
    except sqlite3.IntegrityError:
        raise ErroUsuario(f"O usuário '{usuario}' já existe.") from None
    finally:
        conexao.close()


def criar_primeiro_usuario(usuario, nome, senha, caminho=None):
    """Cria o 1º usuário (tela de primeiro acesso) só se ainda não houver nenhum.

    A verificação e a gravação ficam na mesma transação: dois envios ao mesmo
    tempo não conseguem criar duas contas.
    """
    usuario = normalizar_usuario(usuario)
    if not usuario:
        raise ErroUsuario("Informe o usuário ou e-mail.")
    _validar_senha(senha)
    senha_hash = gerar_hash(senha)
    agora = _agora_texto()
    conexao = _conectar(caminho, criar=True)
    conexao.isolation_level = None          # controle manual da transação
    try:
        conexao.execute("BEGIN IMMEDIATE")   # trava a escrita até o COMMIT
        if conexao.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]:
            conexao.execute("ROLLBACK")
            raise ErroUsuario("Já existe um usuário cadastrado. Faça login.")
        conexao.execute(
            "INSERT INTO usuarios (usuario, nome, senha_hash, ativo, criado_em, atualizado_em) "
            "VALUES (?, ?, ?, 1, ?, ?)",
            (usuario, (nome or "").strip() or usuario, senha_hash, agora, agora),
        )
        conexao.execute("COMMIT")
    finally:
        conexao.close()


def alterar_senha(usuario, nova_senha, caminho=None):
    _validar_senha(nova_senha)
    conexao = _conectar(caminho)
    if conexao is None:
        return False
    with conexao:
        alterados = conexao.execute(
            "UPDATE usuarios SET senha_hash = ?, atualizado_em = ? WHERE usuario = ?",
            (gerar_hash(nova_senha), _agora_texto(), normalizar_usuario(usuario)),
        ).rowcount
    conexao.close()
    return alterados > 0


def remover_usuario(usuario, caminho=None):
    conexao = _conectar(caminho)
    if conexao is None:
        return False
    with conexao:
        removidos = conexao.execute(
            "DELETE FROM usuarios WHERE usuario = ?", (normalizar_usuario(usuario),)
        ).rowcount
    conexao.close()
    return removidos > 0


def exportar_para_secrets(caminho=None):
    """Texto TOML com as contas locais (nome e hash, nunca a senha) para colar nos Secrets da nuvem."""
    conexao = _conectar(caminho)
    if conexao is None:
        return ""
    with conexao:
        linhas = conexao.execute(
            "SELECT usuario, nome, senha_hash FROM usuarios WHERE ativo = 1 ORDER BY usuario"
        ).fetchall()
    conexao.close()
    def _toml(texto):   # escapa barras e aspas para uma string TOML
        return texto.replace("\\", "\\\\").replace('"', '\\"')

    blocos = []
    for usuario, nome, senha_hash in linhas:
        blocos.append(f'[usuarios."{_toml(usuario)}"]\nnome = "{_toml(nome)}"\nsenha_hash = "{senha_hash}"\n')
    return "\n".join(blocos)


def listar_usuarios(caminho=None):
    """Lista usuários sem o hash da senha."""
    conexao = _conectar(caminho)
    if conexao is None:
        return []
    with conexao:
        linhas = conexao.execute(
            "SELECT usuario, nome, ativo, criado_em FROM usuarios ORDER BY usuario"
        ).fetchall()
    conexao.close()
    return [{"usuario": u, "nome": n, "ativo": bool(a), "criado_em": c} for u, n, a, c in linhas]


# ====================================
# Bloqueio por tentativas
# ====================================

def _segundos_bloqueio(conexao, usuario, agora):
    """Segundos restantes de bloqueio (0 se liberado).

    Bloqueia quando há MAX_TENTATIVAS falhas dentro da janela; o bloqueio dura
    TEMPO_BLOQUEIO a partir da falha mais recente.
    """
    falhas = [m for (m,) in conexao.execute(
        "SELECT momento FROM tentativas_login WHERE usuario = ? AND momento > ? ORDER BY momento",
        (usuario, agora - JANELA_TENTATIVAS),
    )]
    if len(falhas) < MAX_TENTATIVAS:
        return 0
    restante = falhas[-1] + TEMPO_BLOQUEIO - agora
    return max(0, int(restante + 0.999))


def desbloquear(usuario, caminho=None):
    conexao = _conectar(caminho)
    if conexao is None:
        return
    with conexao:
        conexao.execute("DELETE FROM tentativas_login WHERE usuario = ?", (normalizar_usuario(usuario),))
    conexao.close()


# ====================================
# Login
# ====================================

def normalizar_contas(contas):
    """Converte as contas dos Secrets em {usuario: (nome, senha_hash)}, ignorando contas incompletas."""
    resultado = {}
    for usuario, dados in (contas or {}).items():
        senha_hash = str(dados.get("senha_hash", "")).strip()
        if normalizar_usuario(usuario) and senha_hash.startswith("scrypt$"):
            resultado[normalizar_usuario(usuario)] = (str(dados.get("nome", "")).strip() or usuario, senha_hash)
    return resultado


def autenticar(usuario, senha, caminho=None, agora=None, contas=None):
    """Confere usuário e senha, aplicando o bloqueio por tentativas.

    A resposta para usuário inexistente e senha errada é a mesma ("invalido"),
    para não revelar quais usuários existem.

    `contas` (opcional, usado na nuvem): {usuario: {"nome", "senha_hash"}} vindas dos Secrets.
    Nesse caso os usuários vêm daí e o banco local guarda só as tentativas de login.
    """
    agora = time.time() if agora is None else agora
    usuario = normalizar_usuario(usuario)

    if contas is not None:
        contas = normalizar_contas(contas)
        if not contas:
            return ResultadoLogin(False, motivo="sem_usuarios")

    conexao = _conectar(caminho, criar=contas is not None)
    if conexao is None:
        return ResultadoLogin(False, motivo="sem_usuarios")

    try:
        with conexao:
            # Bloqueado: nem verifica a senha.
            restante = _segundos_bloqueio(conexao, usuario, agora)
            if restante:
                return ResultadoLogin(False, motivo="bloqueado", segundos_bloqueio=restante)

            if contas is not None:
                linha = contas.get(usuario)
            else:
                linha = conexao.execute(
                    "SELECT nome, senha_hash FROM usuarios WHERE usuario = ? AND ativo = 1", (usuario,)
                ).fetchone()
            # Sempre calcula um hash, mesmo sem usuário, para manter o tempo de resposta igual.
            hash_alvo = linha[1] if linha else _HASH_FICTICIO
            senha_ok = verificar_hash(senha or "", hash_alvo) and linha is not None

            if senha_ok:
                conexao.execute("DELETE FROM tentativas_login WHERE usuario = ?", (usuario,))
                return ResultadoLogin(True, nome=linha[0])

            # Falha: registra a tentativa e limpa registros antigos fora da janela.
            conexao.execute("INSERT INTO tentativas_login (usuario, momento) VALUES (?, ?)", (usuario, agora))
            conexao.execute("DELETE FROM tentativas_login WHERE momento <= ?", (agora - JANELA_TENTATIVAS,))
            restante = _segundos_bloqueio(conexao, usuario, agora)
            if restante:
                return ResultadoLogin(False, motivo="bloqueado", segundos_bloqueio=restante)
            return ResultadoLogin(False, motivo="invalido")
    finally:
        conexao.close()
