"""Performance Comercial (performance_comercial.py) — gates das decisões de 24/09/2026."""
import pytest

import performance_comercial as pc


def test_universo_por_tipovend():
    assert pc.universo_de('I') == pc.LOJAS
    assert pc.universo_de('E') == pc.TELEMARKETING
    assert pc.universo_de('R') == pc.CAMPO and pc.universo_de(None) == pc.CAMPO


def test_escala_linear_com_trava():
    assert pc.escala(0.70, 0.70, 1.10) == 0 and pc.escala(1.10, 0.70, 1.10) == 10
    assert pc.escala(0.90, 0.70, 1.10) == pytest.approx(5)
    assert pc.escala(2.0, 0.70, 1.10) == 10 and pc.escala(0.1, 0.70, 1.10) == 0
    assert pc.escala(None, 0.70, 1.10) is None


def test_nota_parcial_e_renormalizada_sem_meta():
    """(Qualigran) Sem meta cadastrada, receita/mix saem da conta: a nota fica na escala 0–10 sobre o peso
    medido (cobertura 25 + frequência 20 = 45%) e declara o que falta. Rentabilidade tem peso 0: não falta."""
    v = {'cobertura': 0.619, 'frequencia': 2.25}        # topo das duas escalas calibradas na Qualigran
    n = pc.nota(v, pc.CAMPO, pc.PESOS_PADRAO)
    assert n['nota'] == pytest.approx(10) and n['parcial'] is True
    assert n['peso_medido'] == pytest.approx(0.45)
    assert set(n['faltando']) == {'receita', 'mix'}


def test_nota_completa_pondera_pelos_pesos():
    """(Qualigran) Pesos Receita 35 · Cobertura 25 · Mix 20 · Frequência 20; rentabilidade 0 (sem custo)."""
    v = {'receita': 0.70, 'mix': 0.95, 'cobertura': 0.365, 'frequencia': 1.11}
    n = pc.nota(v, pc.CAMPO, pc.PESOS_PADRAO)
    # receita 70% → 0 · mix 95% → 9 · cobertura no meio da escala (11,1% → 61,9%) → 5 · frequência no piso → 0
    esperado = (0 * 35 + 9 * 20 + 5 * 25 + 0 * 20) / 100
    assert n['nota'] == pytest.approx(esperado, abs=0.02) and n['parcial'] is False


@pytest.mark.parametrize('ating, nota', [
    (0.83, 0.0),      # Marcio (print): abaixo do piso de 85%
    (0.8499, 0.0),
    (0.85, 6.0),      # piso: a rampa começa em 6
    (0.875, 6.5),     # meio da rampa
    (0.8999, 7.0),    # "morrendo no 89,99% em nota 7" (6,998 → 7,0 na tela)
    (0.90, 9.0),
    (0.97, 9.0),      # 90% e 99% valem o mesmo, de propósito
    (0.9999, 9.0),
    (1.00, 10.0),     # bateu a meta = 10 (era 7,5 na escala linear 70→110)
    (1.004, 10.0),    # Tarik (print): "100%" com nota 7,6
    (1.47, 10.0),
])
def test_faixas_de_atingimento_do_cliente(ating, nota):
    """João, 28/09/2026: piso 85%, rampa 6→7 até 89,99%, 90–99,99% = 9, 100%+ = 10.
    Vale para rentabilidade, receita e mix, nos três universos."""
    assert pc.nota_atingimento(ating) == pytest.approx(nota, abs=0.01)
    for k in pc.ATINGIMENTO:
        for u in pc.UNIVERSOS:
            assert pc.nota({k: ating}, u, {k: 100})['notas'][k] == pytest.approx(nota, abs=0.01)


def test_atingimento_exato_na_fronteira_nao_cai_por_ponto_flutuante():
    """180.000 ÷ 200.000 é 90% e tem de dar 9 — sem o round, o resíduo de float o jogaria na rampa."""
    assert pc.nota_atingimento(pc.atingimento(180_000, 200_000)) == 9.0
    assert pc.nota_atingimento(pc.atingimento(0.1 + 0.2, 0.3)) == 10.0     # 1,0000000000000002 ≈ 1
    assert pc.nota_atingimento(pc.atingimento(0.85 * 3, 3)) == 6.0


def test_sem_nenhum_indicador_nota_none():
    assert pc.nota({}, pc.CAMPO, pc.PESOS_PADRAO)['nota'] is None


def test_escala_depende_do_universo():
    """(Qualigran) Só há vendedor de campo com volume: lojas e telemarketing usam a escala do campo,
    marcadas como provisórias."""
    assert pc.nota({'frequencia': 2.25}, pc.CAMPO, pc.PESOS_PADRAO)['notas']['frequencia'] == 10
    assert pc.nota({'frequencia': 2.25}, pc.LOJAS, pc.PESOS_PADRAO)['notas']['frequencia'] == 10
    assert (pc.LOJAS, 'frequencia') in pc.ESCALAS_PROVISORIAS and (pc.CAMPO, 'frequencia') not in pc.ESCALAS_PROVISORIAS


def test_cobertura_em_escala_calibrada_na_qualigran():
    """(Qualigran, 12/12/2026) Nas faixas de meta da Multpel (abaixo de 85% → 0), 97% dos vendedores-mês da
    Qualigran tiravam zero. A cobertura (mesma régua do Gerencial) passa a escala LINEAR calibrada nos 12 meses
    dela: p10 11,1% → 0 e p90 61,9% → 10, com trava nas pontas."""
    assert 'cobertura' not in pc.ATINGIMENTO_COBERTURA
    for pct_, nota_ in ((0.05, 0.0), (0.111, 0.0), (0.365, 5.0), (0.619, 10.0), (0.90, 10.0)):
        assert pc.nota({'cobertura': pct_}, pc.CAMPO, pc.PESOS_PADRAO)['notas']['cobertura'] == pytest.approx(nota_, abs=0.01)


def test_cobertura_INFORMATIVA_aparece_mas_nao_entra_na_nota():
    """Mês de limpeza: a cobertura é calculada e mostrada, mas sai da nota — e sai também do peso total."""
    v = {'receita': 1.0, 'mix': 1.0, 'cobertura': 0.111, 'frequencia': 2.25}
    n = pc.nota(v, pc.CAMPO, pc.PESOS_PADRAO, fora_da_nota=('cobertura',))
    assert n['notas']['cobertura'] == 0.0 and n['informativos'] == ['cobertura']
    assert n['nota'] == 10.0 and n['parcial'] is False and n['peso_medido'] == pytest.approx(1.0)
    assert 'cobertura' not in n['faltando']
    com = pc.nota(v, pc.CAMPO, pc.PESOS_PADRAO)
    assert com['nota'] == pytest.approx(7.5) and com['informativos'] == []


def test_pesos_por_competencia_nao_reescrevem_o_passado():
    hist = {'202611': {'rentabilidade': 20, 'cobertura': 40, 'mix': 20, 'receita': 10, 'frequencia': 10}}
    p, comp = pc.pesos_vigentes(hist, 202609)
    assert p == pc.PESOS_PADRAO and comp is None                 # setembro segue no padrão
    p, comp = pc.pesos_vigentes(hist, 202612)
    assert p['cobertura'] == 40 and comp == 202611


def test_validar_pesos():
    assert pc.validar_pesos(pc.PESOS_PADRAO) is None
    assert pc.validar_pesos({**pc.PESOS_PADRAO, 'mix': 30}) == 'os pesos precisam somar 100'
    assert pc.validar_pesos({'lucro': 100}) == 'indicador desconhecido'


def test_nota_parcial_RANQUEIA_na_qualigran():
    """(Qualigran, 12/12/2026) Sem meta de receita/mix cadastrada, ninguém teria posição: a nota parcial
    (já com o mínimo de peso medido) entra no ranking, marcada como parcial na tela. Sem nota → sem posição."""
    linhas = [{'universo': pc.CAMPO, 'nota': 9.2, 'parcial': False},
              {'universo': pc.CAMPO, 'nota': 7.2, 'parcial': True},
              {'universo': pc.CAMPO, 'nota': 7.1, 'parcial': True},
              {'universo': pc.CAMPO, 'nota': 7.0, 'parcial': False},
              {'universo': pc.CAMPO, 'nota': None, 'parcial': True}]
    r = pc.ranquear(linhas)
    assert [(l['nota'], l['posicao']) for l in r] == [
        (9.2, 1), (7.2, 2), (7.1, 3), (7.0, 4), (None, None)]


def test_ranquear_por_universo():
    linhas = [{'universo': pc.LOJAS, 'nota': 9}, {'universo': pc.CAMPO, 'nota': 5},
              {'universo': pc.CAMPO, 'nota': 7}, {'universo': pc.CAMPO, 'nota': None}]
    r = pc.ranquear(linhas)
    assert [(l['universo'], l['posicao']) for l in r] == [
        (pc.CAMPO, 1), (pc.CAMPO, 2), (pc.CAMPO, None), (pc.LOJAS, 1)]


def test_nota_com_menos_de_35_por_cento_do_peso_nao_ranqueia():
    """Só a cobertura (25%) não basta para comparar pessoas."""
    n = pc.nota({'cobertura': 1.2}, pc.CAMPO, pc.PESOS_PADRAO)
    assert n['nota'] is None and n['peso_medido'] == pytest.approx(0.25)
