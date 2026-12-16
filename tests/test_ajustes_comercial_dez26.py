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


# ── Metas × Dashboard (15/12/2026: "valor de receita divergente da tela principal") ──
def test_metas_recorta_pela_filial_da_nota_e_vendedor_pelo_codigo():
    p = server.provider_sql
    assert p._metas_recorte({10, 11}, [1]) == ' AND codsupervisor IN (1)'
    assert p._metas_recorte({10}, None) == ' AND codusur IN (10)'
    assert p._metas_recorte(None, None) == ''
    with server.app.test_request_context('/'):
        server.session['role'] = 'admin'
        assert server._metas_filiais([5, 1]) == [1, 5] and server._metas_filiais(None) is None
        server.session['codusur'] = 10           # vendedor: só o que é dele, nunca a filial inteira
        assert server._metas_filiais([1]) is None


def test_hoje_e_carga_releem_depois_de_um_minuto(monkeypatch):
    from datetime import date
    p = server.provider_sql
    monkeypatch.delenv('ANALYTICS_HOJE', raising=False)
    banco = {'dia': date(2026, 12, 14), 'id': 1}

    class Cur:
        def execute(self, q, a=None): self.q = q
        def fetchone(self):
            return (banco['dia'],) if 'dtsaida' in self.q else (True,) if 'to_regclass' in self.q else (banco['id'],)

    class Conn:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def cursor(self): return Cur()

    relogio = [1000.0]
    monkeypatch.setattr(p, '_REF', {'hoje': None, 'tag': '', 'lido': 0.0})
    monkeypatch.setattr(p, 'analytics_conn', lambda: Conn())
    monkeypatch.setattr(p.time, 'monotonic', lambda: relogio[0])
    assert (p.hoje_analitico(), p.carga_tag()) == (date(2026, 12, 14), '1')
    banco.update(dia=date(2026, 12, 15), id=2)
    assert p.hoje_analitico() == date(2026, 12, 14)      # ainda dentro do minuto
    relogio[0] += 61
    assert (p.hoje_analitico(), p.carga_tag()) == (date(2026, 12, 15), '2')


# ── Botão de filial em todas as abas (16/12/2026) ──
TELAS_FILIAL = ['index', 'receita', 'metas', 'carteira', 'vendedores', 'performance', 'categorias', 'abc', 'mix', 'radar',
                'tendencias', 'gerencial', 'recuperacao', 'tratativas', 'evolucao', 'financeiro/fluxo', 'financeiro/receber',
                'financeiro/inadimplencia', 'financeiro/pagar']


def test_toda_aba_usa_o_mesmo_botao_de_filial():
    from pathlib import Path
    raiz = Path(server.__file__).parent
    for t in TELAS_FILIAL:
        html = (raiz / f'{t}.html').read_text(encoding='utf-8')
        assert '/static/filial.js' in html and 'Filial.montar(' in html, t


def test_mix_filtra_filial_e_vendedor_na_lista_inteira():
    linhas = [{'codcli': i, 'codusur': 10 + i % 2, 'codsupervisor': 1 if i % 2 else 5, 'cliente': 'x'} for i in range(500)]
    assert len(server._mix_aplicar_filtros_locais(linhas, None, '5', None)) == 250     # antes: só as 200 da tela
    assert len(server._mix_aplicar_filtros_locais(linhas, '11', '1', None)) == 250
    assert len(server._mix_aplicar_filtros_locais(linhas, None, None, None)) == 500


def test_sem_vendedor_fica_fora_da_media_da_equipe():
    base = {'taxa_positivacao': .5, 'positivacao_amostra_pequena': False}
    assert server._taxa_comparavel({**base, 'codusur': 10})
    assert not server._taxa_comparavel({**base, 'codusur': 0})
