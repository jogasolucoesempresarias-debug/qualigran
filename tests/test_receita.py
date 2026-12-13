"""Receita (Qualigran): período, comparação com o ano anterior e filtros (sem banco)."""
from datetime import date

import receita

HOJE = date(2026, 12, 11)


def test_periodo_padrao_e_ano_anterior_mais_o_atual():
    d0, d1, tok = receita.periodo(None, hoje=HOJE)
    assert (d0, d1, tok) == (date(2025, 1, 1), HOJE, '2anos')


def test_periodos_fixos():
    assert receita.periodo('mes', hoje=HOJE)[:2] == (date(2026, 12, 1), HOJE)
    assert receita.periodo('3m', hoje=HOJE)[:2] == (date(2026, 10, 1), HOJE)
    assert receita.periodo('12m', hoje=HOJE)[:2] == (date(2026, 1, 1), HOJE)
    assert receita.periodo('ano', hoje=HOJE)[:2] == (date(2026, 1, 1), HOJE)
    assert receita.periodo('ano_ant', hoje=HOJE)[:2] == (date(2025, 1, 1), date(2025, 12, 31))


def test_intervalo_invertido_e_invalido():
    assert receita.periodo('intervalo', '2026-03-31', '2026-01-01', hoje=HOJE)[:2] == (date(2026, 1, 1), date(2026, 3, 31))
    d0, d1, tok = receita.periodo('intervalo', 'lixo', None, hoje=HOJE)
    assert tok == '2anos' and d0 == date(2025, 1, 1)


def test_ano_anterior_de_29_de_fevereiro():
    assert receita._menos_um_ano(date(2028, 2, 29)) == date(2027, 2, 28)


def test_filtros_sao_parametrizados_e_ignoram_lixo():
    w, p = receita.filtros_sql({'filial': '1,3', 'material': "7; DROP TABLE x", 'mercado': 'externo',
                                'uf': 'sp', 'cobranca': "BOLETO ITAÚ"}, None)
    assert "fv.codsupervisor = ANY(%s)" in w and [1, 3] in p
    assert "fv.codprod" not in w                              # material inválido não vira filtro
    assert "fv.mercado_externo IS TRUE" in w
    assert "fv.uf_cliente = %s" in w and 'SP' in p
    assert "fv.cobranca = %s" in w and "BOLETO ITAÚ" in p
    assert "DROP" not in w


def test_filtro_respeita_o_escopo_do_vendedor():
    w, _ = receita.filtros_sql({}, {'role': 'vendedor', 'codusur': 42})
    assert w.endswith(" AND fv.codusur = 42")
