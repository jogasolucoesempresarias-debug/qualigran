"""Receita (Qualigran): a tela que substitui Receita Mensal, Raio-X Cliente e Raio-X Material do Tableau.

Só modo Postgres. Lê `faturamento_vendas` com as colunas da rocha que o extrator grava (filial, mercado_externo,
espessura_cm, cobranca, cidade, cod_ibge, uf_cliente, desconto, seguro, outras_desp, unidade).
Valor = vlvenda (= Valor Faturado do Tableau: produto + seguro + outras despesas). Pedido = numnota (o documento).
Comparação = o MESMO período deslocado um ano para trás.
"""
from datetime import date, timedelta

import provider_sql

PERIODOS = {
    'mes': 'Mês atual', '3m': 'Últimos 3 meses', '6m': 'Últimos 6 meses', '12m': 'Últimos 12 meses',
    'ano': 'Ano atual', 'ano_ant': 'Ano anterior', '2anos': 'Ano anterior + atual', 'intervalo': 'Intervalo',
}
PERIODO_PADRAO = '2anos'          # o "Last 2 years" do Tableau: ano anterior inteiro + o atual


def _menos_um_ano(d):
    try:
        return d.replace(year=d.year - 1)
    except ValueError:            # 29/02
        return d.replace(year=d.year - 1, day=28)


def _meses_atras(d, n):
    y, m = d.year, d.month - n
    while m <= 0:
        m += 12; y -= 1
    return date(y, m, 1)


def periodo(tok, de=None, ate=None, hoje=None):
    """(d0, d1, rótulo) do período escolhido. 'Hoje' = último dia com venda (como o resto do app)."""
    hoje = hoje or provider_sql.hoje_analitico()
    tok = tok if tok in PERIODOS else PERIODO_PADRAO
    if tok == 'mes':
        d0, d1 = hoje.replace(day=1), hoje
    elif tok in ('3m', '6m', '12m'):
        d0, d1 = _meses_atras(hoje, int(tok[:-1]) - 1), hoje
    elif tok == 'ano':
        d0, d1 = date(hoje.year, 1, 1), hoje
    elif tok == 'ano_ant':
        d0, d1 = date(hoje.year - 1, 1, 1), date(hoje.year - 1, 12, 31)
    elif tok == 'intervalo':
        try:
            d0, d1 = date.fromisoformat(de), date.fromisoformat(ate)
        except (TypeError, ValueError):
            d0, d1 = date(hoje.year - 1, 1, 1), hoje
            tok = PERIODO_PADRAO
        if d1 < d0:
            d0, d1 = d1, d0
    else:                         # 2anos
        d0, d1 = date(hoje.year - 1, 1, 1), hoje
    return d0, d1, tok


def _ints(v):
    out = []
    for x in (v or '').split(','):
        x = x.strip()
        if x.lstrip('-').isdigit():
            out.append(int(x))
    return out


def filtros_sql(args, rbac):
    """WHERE (sem o período) + parâmetros, a partir da querystring. Tudo parametrizado."""
    w, p = ["fv.codoper = 'S'"], []
    for chave, col in (('filial', 'fv.codsupervisor'), ('tipo', 'fv.codepto'), ('linha', 'fv.codfornecprinc'),
                       ('vendedor', 'fv.codusur'), ('material', 'fv.codprod'), ('cliente', 'fv.codcli')):
        vals = _ints(args.get(chave))
        if vals:
            w.append(f"{col} = ANY(%s)"); p.append(vals)
    merc = (args.get('mercado') or '').lower()
    if merc == 'externo':
        w.append("fv.mercado_externo IS TRUE")
    elif merc == 'interno':
        w.append("fv.mercado_externo IS NOT TRUE")
    uf = (args.get('uf') or '').strip().upper()
    if len(uf) == 2 and uf.isalpha():
        w.append("fv.uf_cliente = %s"); p.append(uf)
    cob = (args.get('cobranca') or '').strip()
    if cob:
        w.append("fv.cobranca = %s"); p.append(cob)
    return " AND ".join(w) + provider_sql.escopo_where(rbac, 'fv'), p


_KPI = """
    coalesce(sum(fv.vlvenda), 0)                                   AS valor,
    coalesce(sum(fv.desconto), 0)                                  AS desconto,
    coalesce(sum(fv.seguro), 0)                                    AS seguro,
    coalesce(sum(fv.outras_desp), 0)                               AS outras,
    coalesce(sum(fv.qt) FILTER (WHERE upper(fv.unidade) = 'M2'), 0) AS m2,
    coalesce(sum(fv.qt) FILTER (WHERE upper(fv.unidade) = 'M3'), 0) AS m3,
    coalesce(sum(fv.vlvenda) FILTER (WHERE upper(fv.unidade) = 'M2'), 0) AS valor_m2,
    count(DISTINCT fv.numnota)                                     AS pedidos,
    count(DISTINCT fv.codcli)                                      AS clientes,
    count(DISTINCT fv.codprod)                                     AS materiais
"""


def _kpis(cur, where, p, d0, d1):
    cur.execute(f"SELECT {_KPI} FROM faturamento_vendas fv WHERE {where} AND fv.dtsaida BETWEEN %s AND %s",
                p + [d0, d1])
    r = cur.fetchone()
    k = dict(zip(['valor', 'desconto', 'seguro', 'outras', 'm2', 'm3', 'valor_m2', 'pedidos', 'clientes',
                  'materiais'], [float(x) if x is not None else 0 for x in r]))
    k['ticket'] = k['valor'] / k['pedidos'] if k['pedidos'] else 0
    k['preco_m2'] = k['valor_m2'] / k['m2'] if k['m2'] else 0
    return k


def _agrupa(cur, where, p, d0, d1, expr, rotulo, limite=None, extra=""):
    lim = f" LIMIT {int(limite)}" if limite else ""
    cur.execute(f"""SELECT {expr} AS chave, {rotulo} AS nome, sum(fv.vlvenda) v, count(DISTINCT fv.codcli) c,
                           coalesce(sum(fv.qt) FILTER (WHERE upper(fv.unidade) = 'M2'), 0) m2 {extra}
                    FROM faturamento_vendas fv WHERE {where} AND fv.dtsaida BETWEEN %s AND %s
                    GROUP BY 1, 2 ORDER BY 3 DESC NULLS LAST{lim}""", p + [d0, d1])
    cols = [d[0] for d in cur.description]
    out = []
    for r in cur.fetchall():
        x = dict(zip(cols, r))
        x['v'] = float(x['v'] or 0); x['m2'] = float(x['m2'] or 0)
        x['preco_m2'] = x['v'] / x['m2'] if x['m2'] else None
        out.append(x)
    return out


def dados(args, rbac):
    d0, d1, tok = periodo(args.get('periodo'), args.get('de'), args.get('ate'))
    c0, c1 = _menos_um_ano(d0), _menos_um_ano(d1)
    where, p = filtros_sql(args, rbac)
    hoje = provider_sql.hoje_analitico()
    with provider_sql.analytics_conn() as c:
        cur = c.cursor()
        atual, anterior = _kpis(cur, where, p, d0, d1), _kpis(cur, where, p, c0, c1)

        # mês a mês: período escolhido e o mesmo mês do ano anterior
        cur.execute(f"""SELECT date_trunc('month', fv.dtsaida)::date m, sum(fv.vlvenda),
                               coalesce(sum(fv.qt) FILTER (WHERE upper(fv.unidade) = 'M2'), 0),
                               coalesce(sum(fv.vlvenda) FILTER (WHERE upper(fv.unidade) = 'M2'), 0)
                        FROM faturamento_vendas fv WHERE {where} AND fv.dtsaida BETWEEN %s AND %s
                        GROUP BY 1 ORDER BY 1""", p + [c0, d1])
        por_mes = {m.isoformat(): (float(v or 0), float(q or 0), float(vm or 0)) for m, v, q, vm in cur.fetchall()}
        mensal, mm = [], date(d0.year, d0.month, 1)
        while mm <= d1:
            ant = _menos_um_ano(mm).isoformat()
            v, q, vm = por_mes.get(mm.isoformat(), (0, 0, 0))
            va, qa, vma = por_mes.get(ant, (0, 0, 0))
            mensal.append({'mes': mm.isoformat()[:7], 'valor': v, 'anterior': va,
                           'preco_m2': vm / q if q else None, 'preco_m2_ant': vma / qa if qa else None,
                           'parcial': mm.year == hoje.year and mm.month == hoje.month})
            mm = date(mm.year + (mm.month == 12), mm.month % 12 + 1, 1)

        # acumulado do ano de d1 contra o mesmo período do ano anterior (o "% atingido" do Tableau)
        a0, a1 = date(d1.year, 1, 1), d1
        ytd, ytd_ant = _kpis(cur, where, p, a0, a1)['valor'], _kpis(cur, where, p, _menos_um_ano(a0), _menos_um_ano(a1))['valor']

        g = lambda *a, **k: _agrupa(cur, where, p, d0, d1, *a, **k)
        resp = {
            'ok': True,
            'periodo': {'tok': tok, 'rotulo': PERIODOS[tok], 'de': d0.isoformat(), 'ate': d1.isoformat(),
                        'comp_de': c0.isoformat(), 'comp_ate': c1.isoformat(), 'hoje': hoje.isoformat()},
            'kpis': atual, 'kpis_ant': anterior,
            'mensal': mensal,
            'acumulado': {'ano': d1.year, 'ate': d1.isoformat(), 'valor': ytd, 'anterior': ytd_ant,
                          'pct': ytd / ytd_ant if ytd_ant else None},
            'por_uf': g("fv.uf_cliente", "fv.uf_cliente"),
            'por_cidade': _agrupa(cur, where + " AND fv.cod_ibge IS NOT NULL", p, d0, d1, "fv.cod_ibge",
                                  "fv.cidade || '/' || fv.uf_cliente", 800),
            'por_filial': g("fv.codsupervisor", "(SELECT nome FROM pcsuperv s WHERE s.codsupervisor = fv.codsupervisor)"),
            'por_cobranca': g("fv.cobranca", "fv.cobranca"),
            'por_linha': g("fv.codfornecprinc", "fv.fornecprinc"),
            'por_tipo': g("fv.codepto", "(SELECT descricao FROM pcdepto d WHERE d.codepto = fv.codepto)"),
            # espessura só de CHAPA: no bloco o mesmo campo guarda a altura (1,83 m virava "183 cm")
            'por_espessura': _agrupa(cur, where + " AND upper(fv.grupo) = 'CHAPA' AND fv.espessura_cm > 0 AND fv.espessura_cm < 10",
                                     p, d0, d1, "round(fv.espessura_cm, 1)", "round(fv.espessura_cm, 1)::text", 12),
            'por_mercado': g("fv.mercado_externo IS TRUE", "CASE WHEN fv.mercado_externo THEN 'Externo' ELSE 'Interno' END"),
            'top_clientes': _agrupa(cur, where, p, d0, d1, "fv.codcli", "fv.cliente", 15,
                                    extra=", max(fv.dtsaida) ult"),
            'top_cidades': _agrupa(cur, where, p, d0, d1, "fv.cidade || '/' || fv.uf_cliente", "fv.cidade || '/' || fv.uf_cliente", 15),
            'top_materiais': _agrupa(cur, where, p, d0, d1, "fv.codprod", "fv.descricao", 15,
                                     extra=", max(fv.dtsaida) ult, count(DISTINCT fv.numnota) ped"),
            'top_vendedores': _agrupa(cur, where, p, d0, d1, "fv.codusur",
                                      "coalesce((SELECT nome FROM pcusuari u WHERE u.codusur = fv.codusur), 'Vendedor ' || fv.codusur)", 15),
        }
        # um material escolhido: "Who never" do Tableau — clientes que compraram NO PERÍODO (com os demais
        # filtros) e NUNCA levaram este material, em todo o histórico. É a lista de para quem oferecer.
        mats = _ints(args.get('material'))
        if len(mats) == 1:
            args_sem = {k: v for k, v in args.items() if k != 'material'}
            w2, p2 = filtros_sql(args_sem, rbac)
            cur.execute(f"""SELECT fv.codcli, max(fv.cliente), max(fv.cidade) || '/' || max(fv.uf_cliente),
                                   sum(fv.vlvenda), max(fv.dtsaida), max(fv.codusur)
                            FROM faturamento_vendas fv
                            WHERE {w2} AND fv.dtsaida BETWEEN %s AND %s
                              AND NOT EXISTS (SELECT 1 FROM faturamento_vendas x WHERE x.codcli = fv.codcli
                                              AND x.codprod = %s AND x.codoper = 'S')
                            GROUP BY fv.codcli ORDER BY 4 DESC LIMIT 30""", p2 + [d0, d1, mats[0]])
            linhas = cur.fetchall()                       # antes da próxima consulta no mesmo cursor
            cur.execute("SELECT codusur, nome FROM pcusuari")
            vend = dict(cur.fetchall())
            resp['nunca_compraram'] = [{'codcli': a, 'nome': b, 'cidade': c, 'v': float(v or 0),
                                        'ult': u.isoformat() if u else None, 'vendedor': vend.get(cu)}
                                       for a, b, c, v, u, cu in linhas]
        # um cliente escolhido: primeira e última compra (todo o histórico, não só o período)
        clis = _ints(args.get('cliente'))
        if len(clis) == 1:
            cur.execute("SELECT min(dtsaida), max(dtsaida), max(cliente), max(cidade), max(uf_cliente) "
                        "FROM faturamento_vendas fv WHERE fv.codoper = 'S' AND fv.codcli = %s"
                        + provider_sql.escopo_where(rbac, 'fv'), (clis[0],))
            pc, uc, nome, cid, uf = cur.fetchone()
            resp['cliente'] = {'codcli': clis[0], 'nome': nome, 'cidade': cid, 'uf': uf,
                               'primeira': pc.isoformat() if pc else None, 'ultima': uc.isoformat() if uc else None}
    for lst in ('top_clientes', 'top_materiais'):
        for x in resp[lst]:
            if x.get('ult'):
                x['ult'] = x['ult'].isoformat()
    for x in resp['por_espessura']:
        x['chave'] = float(x['chave']) if x['chave'] is not None else None
    for x in resp['por_mercado']:
        x['chave'] = bool(x['chave'])
    return resp


def opcoes():
    """Listas dos filtros (filial, tipo de pedra, linha, vendedor, material, forma de pagamento)."""
    with provider_sql.analytics_conn() as c:
        cur = c.cursor()
        def q(sql):
            cur.execute(sql); return [{'cod': a, 'nome': b} for a, b in cur.fetchall()]
        return {
            'periodos': [{'cod': k, 'nome': v} for k, v in PERIODOS.items()],
            'filiais': q("SELECT codsupervisor, nome FROM pcsuperv ORDER BY nome"),
            'tipos': q("SELECT codepto, descricao FROM pcdepto ORDER BY descricao"),
            'linhas': q("SELECT codfornec, fornecedor FROM pcfornec ORDER BY fornecedor"),
            'vendedores': q("SELECT codusur, nome FROM pcusuari WHERE bloqueio = 'N' ORDER BY nome"),
            'materiais': q("""SELECT p.codprod, p.descricao FROM pcprodut p
                              WHERE EXISTS (SELECT 1 FROM faturamento_vendas f WHERE f.codprod = p.codprod
                                            AND f.dtsaida >= now() - interval '3 years') ORDER BY p.descricao"""),
            'cobrancas': [r['cod'] for r in q("""SELECT DISTINCT cobranca, cobranca FROM faturamento_vendas
                                                  WHERE cobranca IS NOT NULL AND dtsaida >= now() - interval '3 years'
                                                  ORDER BY 1""")],
        }
