# Comercial da Qualigran

Painel comercial (carteira, vendedores, metas, categorias, curva ABC, radar, recuperação) da Qualigran,
construído pela JOGA Soluções a partir do Comercial do JOGA Analytics.

- **O que difere do produto, como implantar e como trazer melhorias:** [`QUALIGRAN.md`](QUALIGRAN.md).
- Rodar local: `cp .env.example .env` (preencher `DB_*`, `ANALYTICS_DB_NAME`, `DATA_SOURCE=postgres`,
  `MODULOS=comercial`), `python -X utf8 init_db.py` e `python -X utf8 server.py`.
- Testes: `DATA_SOURCE=powerbi python -m pytest -q tests`.
