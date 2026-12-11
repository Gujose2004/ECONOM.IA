"""Aplicação do estilo visual e cabeçalho padrão das páginas."""

from html import escape
from pathlib import Path

import streamlit as st

# CSS complementar ao tema definido em .streamlit/config.toml.
CSS_PATH = Path(__file__).resolve().parent.parent / "assets" / "style.css"


def aplicar_estilo():
    """Injeta o CSS do Econom.IA na página atual.

    Um bloco contendo apenas <style> não ocupa espaço na tela.
    Se o arquivo não existir, o app segue com o tema padrão em vez de quebrar.
    """
    try:
        css = CSS_PATH.read_text(encoding="utf-8")
    except OSError:
        return
    st.html(f"<style>{css}</style>")


def cabecalho_pagina(titulo, subtitulo="", rotulo="Econom.IA"):
    """Cabeçalho padronizado: rótulo dourado, título e subtítulo.

    O texto é escapado para nunca ser interpretado como HTML.
    """
    sub = f'<p class="eco-header__subtitle">{escape(subtitulo)}</p>' if subtitulo else ""
    st.html(
        '<div class="eco-header">'
        f'<div class="eco-header__eyebrow">{escape(rotulo)}</div>'
        f'<h1 class="eco-header__title">{escape(titulo)}</h1>'
        f"{sub}"
        "</div>"
    )
