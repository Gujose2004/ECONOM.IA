"""Gerenciamento de usuários do Econom.IA pelo terminal.

Uso (na pasta do projeto):
    .\\venv\\Scripts\\python.exe -m scripts.usuarios criar
    .\\venv\\Scripts\\python.exe -m scripts.usuarios listar
    .\\venv\\Scripts\\python.exe -m scripts.usuarios senha <usuario>
    .\\venv\\Scripts\\python.exe -m scripts.usuarios remover <usuario>
    .\\venv\\Scripts\\python.exe -m scripts.usuarios desbloquear <usuario>
    .\\venv\\Scripts\\python.exe -m scripts.usuarios exportar-secrets   (contas para o Streamlit Cloud)

As senhas são digitadas sem aparecer na tela e nunca são gravadas em texto puro.
"""

import argparse
import getpass
import sys

from Services import auth


def _ler_senha_nova():
    """Pede a senha duas vezes; retorna None se não conferir ou for curta."""
    senha = getpass.getpass(f"Senha (mínimo {auth.SENHA_TAMANHO_MINIMO} caracteres): ")
    if len(senha) < auth.SENHA_TAMANHO_MINIMO:
        print(f"Senha muito curta. Use pelo menos {auth.SENHA_TAMANHO_MINIMO} caracteres.")
        return None
    if getpass.getpass("Confirme a senha: ") != senha:
        print("As senhas não conferem.")
        return None
    return senha


def cmd_criar(args):
    usuario = args.usuario or input("Usuário ou e-mail: ")
    nome = args.nome or input("Nome para exibição: ")
    senha = _ler_senha_nova()
    if senha is None:
        return 1
    try:
        auth.criar_usuario(usuario, nome, senha)
    except auth.ErroUsuario as erro:
        print(erro)
        return 1
    print(f"Usuário '{auth.normalizar_usuario(usuario)}' criado.")
    return 0


def cmd_listar(args):
    usuarios = auth.listar_usuarios()
    if not usuarios:
        print("Nenhum usuário cadastrado.")
        return 0
    for u in usuarios:
        status = "ativo" if u["ativo"] else "inativo"
        print(f"{u['usuario']:<30} {u['nome']:<25} {status:<8} criado em {u['criado_em']}")
    return 0


def cmd_senha(args):
    senha = _ler_senha_nova()
    if senha is None:
        return 1
    if not auth.alterar_senha(args.usuario, senha):
        print("Usuário não encontrado.")
        return 1
    print("Senha alterada.")
    return 0


def cmd_remover(args):
    if input(f"Remover '{args.usuario}'? Digite 'sim' para confirmar: ").strip().lower() != "sim":
        print("Cancelado.")
        return 1
    if not auth.remover_usuario(args.usuario):
        print("Usuário não encontrado.")
        return 1
    print("Usuário removido.")
    return 0


def cmd_desbloquear(args):
    auth.desbloquear(args.usuario)
    print("Tentativas de login zeradas.")
    return 0


def cmd_exportar_secrets(args):
    texto = auth.exportar_para_secrets()
    if not texto:
        print("Nenhum usuário cadastrado.")
        return 1
    print("# Cole no campo Secrets do Streamlit Cloud. Não salve isto no GitHub.")
    print(texto)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="scripts.usuarios", description="Usuários do Econom.IA")
    sub = parser.add_subparsers(dest="comando", required=True)

    p = sub.add_parser("criar", help="cria um usuário")
    p.add_argument("usuario", nargs="?")
    p.add_argument("--nome")
    p.set_defaults(func=cmd_criar)

    sub.add_parser("listar", help="lista usuários (sem senhas)").set_defaults(func=cmd_listar)
    sub.add_parser("exportar-secrets", help="gera o trecho de Secrets (nome e hash) para a nuvem"
                   ).set_defaults(func=cmd_exportar_secrets)

    for nome, func, ajuda in (("senha", cmd_senha, "altera a senha"),
                              ("remover", cmd_remover, "remove um usuário"),
                              ("desbloquear", cmd_desbloquear, "zera tentativas de login")):
        p = sub.add_parser(nome, help=ajuda)
        p.add_argument("usuario")
        p.set_defaults(func=func)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
