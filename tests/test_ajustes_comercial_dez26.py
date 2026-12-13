"""Ajustes do Comercial pedidos em 13/12/2026 (lista do João): filtro "sem time/sem vendedor" do Gerencial,
"Sem curva" da Carteira, filtro de filial do Dashboard no modo banco e WhatsApp da lista do dia."""
import server
import celular


def _cli(codcli, codsupervisor, codusur, classe=None):
    return {'codcli': codcli, 'cliente': f'C{codcli}', 'codsupervisor': codsupervisor, 'codusur': codusur,
            'segmento': 'loyal', 'classe_abc': classe, 'uf': 'SP', 'cidade': 'X', 'time': None, 'vendedor': None,
            'recencia_dias': 10, 'venda_12m': 100.0, 'lucro_12m': 100.0, 'receita_perdida_proj': 0,
            'status_personalizada': 'no_prazo', 'status_fixa': 'no_prazo', 'prioridade_contato': 0}


BASE = [_cli(1, 5, 10, 'A'), _cli(2, None, 11, 'B'), _cli(3, None, None), _cli(4, 7, 12, 'C')]


def _cods(args):
    return sorted(c['codcli'] for c in server._filtrar_carteira([dict(c) for c in BASE], {'limit': 100, **args})['rows'])


def test_sem_time_filtra_so_quem_nao_tem_filial():
    # antes, "(Sem time)" abria a lista sem filtro (a empresa inteira)
    assert _cods({'time': 'sem'}) == [2, 3]
    assert _cods({'time': '5'}) == [1]


def test_sem_vendedor_filtra_so_quem_nao_tem_vendedor():
    assert _cods({'vendedor': 'sem'}) == [3]


def test_sem_curva_completa_o_total():
    assert _cods({'classe': 'SEM'}) == [3]
    assert _cods({'classe': 'A,B,C,SEM'}) == [1, 2, 3, 4]


def test_filtro_de_filial_vira_escopo_no_modo_banco():
    with server.app.test_request_context('/'):
        server.session['role'] = 'admin'
        assert server._rbac_sql_sup([5, 7]) == {'role': 'supervisor', 'codusur': None, 'supervisores': [5, 7]}
        assert server._rbac_sql_sup(None)['role'] == 'admin'
        server.session['role'] = 'vendedor'      # vendedor não amplia nem troca o escopo pelo parâmetro
        server.session['codusur'] = 10
        assert server._rbac_sql_sup([5])['codusur'] == 10


def test_whatsapp_so_de_celular_e_exterior_com_pais():
    # celular_pess, celular2, celular3, fone, fone2, fone3, email, mun, uf, pais
    fixo = celular._contato_linha(['', '', '', '(11) 3333-4444', '', '', None, 'SAO PAULO', 'SP', 'BRASIL'])
    assert fixo['whatsapp'] is None and fixo['ligar'] == '551133334444'
    movel = celular._contato_linha(['11 98765-4321', '', '', '', '', '', None, 'SAO PAULO', 'SP', 'BRASIL'])
    assert movel['whatsapp'] == '5511987654321'
    fora = celular._contato_linha(['', '', '', '(595)0990000000', '', '', None, 'ASSUNCAO', 'EX', 'PARAGUAI'])
    assert fora['whatsapp'] == '5950990000000' and fora['exterior']
