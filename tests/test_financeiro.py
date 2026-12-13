"""Financeiro (Qualigran): regras do DRE, aging e a área no controle de acesso (sem o banco analítico)."""
import pytest

from financeiro import dados


@pytest.mark.parametrize('contab, nome, linha', [
    ('2.01.06.01', 'SIMPLES', 'impostos'),
    ('2.01.02.04', 'COMPRA CHAPAS IMPORTADAS', 'compras'),
    ('2.01.03.02', 'FRETE CHAPAS', 'frete'),
    ('2.01.04.01', 'SERRADA EM TERCEIROS', 'beneficiamento'),
    ('2.01.01.01', 'COMISSÃO INTERNA', 'variaveis'),
    ('2.01.99.01', 'COMBUSTIVEL', 'variaveis'),
    ('2.02.01.01', 'SALARIO', 'fixas'),
    ('2.02.06.03.01', 'SEGURO VEICULOS', 'fixas'),          # seguro fica no fixo, não no financeiro
    ('2.02.06.01.02', 'JUROS CONTA CORRENTE', 'fin_desp'),
    ('2.02.04.01', 'RETIRADA SOCIOS', 'socios'),             # prefixo mais longo vence o 2.02
    ('2.02.14.01', 'JUROS DINHEIRO', 'socios'),
    ('3.05', 'VEICULOS', 'investimentos'),
    ('1.03.04', 'JUROS APLICAÇÃO', 'fin_rec'),
    ('1.03.05.01', 'EMPRESTIMO SOCIO', 'fora'),              # empréstimo não é resultado
    ('4.01', 'PAGAMENTO EMPRESTIMO', 'fora'),
    ('1.01.01', 'VENDA DE CHAPAS', 'receita_venda'),
    ('', 'CONTAINER 01 - INVOICE 0001.01.25', 'importacao'),
    ('', 'PRO 0001/25 - INVOICE 0002', 'importacao'),
    ('', 'PERMUTA FORNECEDOR X', 'sem_conta'),
    ('', '', 'sem_conta'),
    ('9.99', 'CODIGO QUE NAO EXISTE', 'sem_conta'),
])
def test_classificar_conta(contab, nome, linha):
    assert dados.classificar(contab, nome) == linha


def test_cascata_do_dre():
    v = {'receita': 1000, 'impostos': 50, 'compras': 200, 'importacao': 300, 'frete': 50, 'beneficiamento': 50,
         'variaveis': 40, 'fixas': 100, 'fin_desp': 10, 'fin_rec': 5, 'socios': 30, 'investimentos': 20, 'sem_conta': 99}
    r = dados._subtotais(v)
    assert r['rl'] == 950
    assert r['lb'] == 950 - 600
    assert r['mc'] == 350 - 40
    assert r['ro'] == 310 - 100
    assert r['rliq'] == 210 - 10 + 5
    assert r['rfinal'] == 205 - 50
    assert r['sem_conta'] == -99                             # aparece, mas não entra em subtotal nenhum


def test_sinal_estorno_abate_despesa():
    assert dados._sinal('fixas', 'E') == 1 and dados._sinal('fixas', 'S') == -1
    assert dados._sinal('fin_rec', 'S') == 1 and dados._sinal('fin_rec', 'E') == -1


@pytest.mark.parametrize('dias, faixa', [(-5, 'a_vencer'), (0, 'a_vencer'), (1, '1_30'), (30, '1_30'), (31, '31_60'),
                                         (90, '61_90'), (180, '91_180'), (181, '180'), (3572, '180')])
def test_faixa_de_atraso(dias, faixa):
    assert dados._faixa(dias) == faixa


def test_area_financeiro_e_valida_e_tem_endereco():
    import server
    assert 'financeiro' in server.AREAS_VALIDAS
    assert server.normalizar_areas(['financeiro', 'xyz']) == ['financeiro']
    assert server.HOME_AREA['financeiro'] == '/financeiro/'


def test_financeiro_fora_do_MODULOS_nao_existe(client):
    """Instância sem `financeiro` no MODULOS: a rota nem é registrada (404), como o Estoque."""
    import server
    if 'financeiro' in server.MODULOS:
        pytest.skip('instância de teste com o Financeiro ligado')
    assert client.get('/financeiro/api/posicao').status_code == 404


def test_filtros_de_filial_e_pessoa():
    assert dados._filtros() == ('', [])
    sql, args = dados._filtros(3, 1234)
    assert sql == ' AND cod_estab = %s AND cod_pess = %s' and args == [3, 1234]


def test_filtros_do_receber_sempre_tiram_o_grupo():
    w, a = dados._filtros_receber(None, None, None, None)
    assert w == [dados.NAO_GRUPO] and a == []
    w, a = dados._filtros_receber(1, 22, 333, 'BOLETO')
    assert len(w) == 5 and a == [1, 22, 333, 'BOLETO']


def test_historico_vence_o_fornecedor_na_sugestao():
    mapa = {'FORNECEDOR X': (10, 0.9, 5)}
    assert dados._efetiva(mapa, 'E', 0, 'FORNECEDOR X', 77) == (77, True)       # histórico primeiro
    assert dados._efetiva(mapa, 'E', 0, 'FORNECEDOR X', None) == (10, True)     # depois o fornecedor
    assert dados._efetiva(mapa, 'E', 0, 'OUTRO', None) == (0, False)           # sem base: segue sem conta
    assert dados._efetiva(mapa, 'S', 0, 'FORNECEDOR X', 77) == (0, False)      # entrada nunca é sugerida
