"""App do vendedor no celular (Qualigran): régua do material e limpeza de telefone (sem banco)."""
from datetime import date

import celular


def test_regua_do_material():
    assert celular.situacao_produto(10, None) == 'esporadico'
    assert celular.situacao_produto(10, 30) == 'no_prazo'
    assert celular.situacao_produto(45, 30) == 'no_ponto'
    assert celular.situacao_produto(75, 30) == 'atrasado'
    assert celular.situacao_produto(90, 30) == 'parou'


def test_ritmo_precisa_de_3_reposicoes_no_ano():
    hoje = date(2026, 12, 1)
    assert celular.ritmo_produto([date(2026, 1, 1), date(2026, 6, 1)], hoje) is None
    assert celular.ritmo_produto([date(2026, 9, 1), date(2026, 10, 1), date(2026, 11, 1)], hoje) == 30


def test_telefones_fixo_celular_e_nono_digito():
    assert celular.numeros_fone('(27) 3522-1100 / 27 8888-7766') == [('2735221100', 'fixo'), ('27988887766', 'movel')]
    assert celular.numeros_fone('+55 11 98765-4321') == [('11987654321', 'movel')]
    assert celular.numeros_fone('98765-4321', ddd='11') == [('11987654321', 'movel')]
    assert celular.numeros_fone('') == []
