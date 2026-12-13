"""Módulo Financeiro da Qualigran (Posição, Receber, DRE). Blueprint em routes.py; a guarda de acesso
(login + área `financeiro`) é atada no server.py, como no Estoque, para o pacote não importar o server."""
from .routes import bp

__all__ = ["bp"]
