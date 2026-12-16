"""Financeiro da Qualigran: consultas no banco analítico (tabelas redsis_* que o extrator grava).

Fonte (ERP, ver PLANO_FINANCEIRO.md):
  redsis_faturas   títulos em ABERTO (saldo).          mov_fat S = a receber, E = a pagar
  redsis_faturbx   BAIXAS (uma linha por pagamento)     vrpago_fat na dtpagto_fat
  redsis_caixa     livro caixa SÓ do que não tem título (importação por contêiner, despesa lançada direto,
                   transferência). D = conta que recebe o dinheiro, C = conta de onde ele sai.
  redsis_conta     plano de contas GERENCIAL (contab_cta 1.x receitas, 2.01 variável, 2.02 fixo, 3 investimento…)

Conta "de caixa" = conta sem código gerencial com nome de banco/caixa (BANCO …, CAIXA …, conta de sócio no banco).
Não dá para usar "toda conta de pagamento das baixas": até 2020 o ERP baixava título pela conta do contêiner e da
permuta, e elas virariam "banco" (o pagamento da importação sumiria como transferência).
"""
from collections import defaultdict
from datetime import date, timedelta

import provider_sql

# ─────────────────────────── DRE: linhas e regras de conta ───────────────────────────
# (rótulo, tipo, chave). tipo: Receita | Grupo (clicável, tem detalhe) | Subtotal | Info (fora do resultado)
DRE_LINHAS = [
    ('Receita bruta de vendas', 'Receita', 'receita'),
    ('(−) Impostos sobre vendas', 'Grupo', 'impostos'),
    ('(−) Descontos e tarifas de cartão', 'Grupo', 'descontos'),
    ('= Receita líquida', 'Subtotal', 'rl'),
    ('(−) Compras nacionais de material', 'Grupo', 'compras'),
    ('(−) Importação (contêineres)', 'Grupo', 'importacao'),
    ('(−) Frete', 'Grupo', 'frete'),
    ('(−) Beneficiamento e insumos', 'Grupo', 'beneficiamento'),
    ('= Lucro bruto', 'Subtotal', 'lb'),
    ('(−) Despesas variáveis de venda', 'Grupo', 'variaveis'),
    ('= Margem de contribuição', 'Subtotal', 'mc'),
    ('(−) Despesas fixas', 'Grupo', 'fixas'),
    ('= Resultado operacional', 'Subtotal', 'ro'),
    ('(−) Despesas financeiras', 'Grupo', 'fin_desp'),
    ('(+) Receitas financeiras e outras', 'Grupo', 'fin_rec'),
    ('= Resultado líquido', 'Subtotal', 'rliq'),
    ('(−) Retiradas e juros de sócios', 'Grupo', 'socios'),
    ('(−) Investimentos', 'Grupo', 'investimentos'),
    ('= Resultado após sócios e investimentos', 'Subtotal', 'rfinal'),
    ('Pagamentos sem conta (a classificar)', 'Info', 'sem_conta'),
]
ROTULO = {k: l for l, _, k in DRE_LINHAS}

# Prefixo do código gerencial → linha. Vence o prefixo MAIS LONGO (2.02.04 retirada ganha de 2.02 fixas).
REGRAS = {
    '2.01.06': 'impostos',
    '1.01.20': 'descontos', '1.01.21': 'descontos',
    '2.01.02': 'compras',
    '2.01.03': 'frete',
    '2.01.04': 'beneficiamento', '2.01.05': 'beneficiamento', '2.01.07': 'beneficiamento', '2.01.08': 'beneficiamento',
    '2.01': 'variaveis',                      # 2.01.01 comissão, 2.01.99 outros, 2.01.10 honorários
    '2.02': 'fixas',
    '2.02.04': 'socios', '2.02.14': 'socios',
    '2.02.06.01': 'fin_desp', '2.02.06.02': 'fin_desp',   # juros e tarifas (2.02.06.03 seguros fica no fixo)
    '1.03.03': 'fin_rec', '1.03.04': 'fin_rec', '1.04': 'fin_rec', '1.02': 'fin_rec',
    '3': 'investimentos', '6': 'investimentos',
    # recebimento de venda: no regime de competência a receita vem da NOTA (mesmo número do Comercial)
    '1.01': 'receita_venda',
    # fora do resultado: empréstimos tomados/concedidos, transitórias, devolução/empréstimo de chapa
    '1.03': 'fora', '1.05': 'fora', '1.06': 'fora', '4': 'fora', '5': 'fora',
}
DESPESA = {'impostos', 'descontos', 'compras', 'importacao', 'frete', 'beneficiamento', 'variaveis', 'fixas',
           'fin_desp', 'socios', 'investimentos', 'sem_conta'}
RECEITA = {'fin_rec', 'receita_venda'}


def classificar(contab, nome):
    """Linha do DRE de uma conta. Conta sem código gerencial: contêiner/invoice = importação; o resto = sem conta."""
    contab = (contab or '').strip()
    if contab:
        partes = contab.split('.')
        for n in range(len(partes), 0, -1):
            chave = '.'.join(partes[:n])
            if chave in REGRAS:
                return REGRAS[chave]
        return 'sem_conta'
    nm = (nome or '').upper()
    if 'CONTAINER' in nm or 'INVOICE' in nm:
        return 'importacao'
    return 'sem_conta'


def _conn():
    return provider_sql.analytics_conn()


def hoje():
    return date.today()


def _contas(cur):
    """{cod_cta: (contab, nome, linha)} e o conjunto das contas de caixa (bancos)."""
    cur.execute("SELECT cod_cta, coalesce(trim(contab_cta), ''), coalesce(trim(nom_cta), '') FROM redsis_conta")
    contas = {c: (k, n, classificar(k, n)) for c, k, n in cur.fetchall()}
    contas[CTA_IMPORTACAO_HIST] = ('', 'DESPACHANTE / COMPLEMENTO DE INVOICE', 'importacao')
    cur.execute(_SQL_BANCOS)
    bancos = {r[0] for r in cur.fetchall()}
    return contas, bancos


# Lançamentos unificados (título baixado, título em aberto, caixa sem título) com mov S/E, conta e as duas datas.
# O caixa vira lançamento quando EXATAMENTE um lado é conta de caixa: o outro lado diz o que foi.
_SQL_BANCOS = """SELECT cod_cta AS c FROM redsis_conta
                WHERE coalesce(trim(contab_cta), '') = ''
                  AND nom_cta ~* '(CAIXA|BANCO|^BB |SICOOB|BRADESCO|ITAU|SANTANDER|SICREDI)'"""
# Empresas do próprio grupo (raiz do CNPJ de um ESTAB, ex.: a Q3): título entre elas é interno e sai de tudo,
# como a venda do grupo sai do Comercial (consolidação).
_SQL_GRUPO = """SELECT p.cod_pess FROM redsis_pessoas p
                WHERE length(regexp_replace(coalesce(p.cnpjcpf_pess, ''), '[^0-9]', '', 'g')) = 14
                  AND left(regexp_replace(p.cnpjcpf_pess, '[^0-9]', '', 'g'), 8) IN (
                      SELECT left(regexp_replace(coalesce(e.cnpjcpf_estb, ''), '[^0-9]', '', 'g'), 8) FROM redsis_estab e
                      WHERE coalesce(e.cnpjcpf_estb, '') <> '')"""
NAO_GRUPO = f"coalesce(cod_pess, 0) NOT IN ({_SQL_GRUPO})"

# "dinheiro": a baixa passou por conta de banco/caixa. Baixa sem banco é compensação (crédito do cliente, permuta,
# acerto): quita o título, mas não é dinheiro entrando/saindo (conferido na base real em 12/2026).
_SQL_LANC = f"""
WITH bancos AS ({_SQL_BANCOS}), grupo AS ({_SQL_GRUPO})
SELECT 'bx' AS origem, mov_fat AS mov, coalesce(cod_cta, 0) AS cta, vrpago_fat AS valor,
       dtemiss_fat::date AS d_comp, dtpagto_fat::date AS d_caixa, nom_pess AS pessoa,
       coalesce(nullif(trim(hist_fat), ''), nom_cta, '') AS hist, cod_estab, cod_pess,
       (coalesce(codcx_cta, 0) IN (SELECT c FROM bancos)) AS dinheiro
FROM redsis_faturbx WHERE coalesce(vrpago_fat, 0) <> 0 AND mov_fat IN ('S', 'E')
  AND coalesce(cod_pess, 0) NOT IN (SELECT cod_pess FROM grupo)
UNION ALL
SELECT 'ab', mov_fat, coalesce(cod_cta, 0), saldo_fat, dtemiss_fat::date, NULL, nom_pess,
       coalesce(nullif(trim(hist_fat), ''), nom_cta, ''), cod_estab, cod_pess, false
FROM redsis_faturas WHERE coalesce(saldo_fat, 0) <> 0 AND mov_fat IN ('S', 'E')
  AND coalesce(cod_pess, 0) NOT IN (SELECT cod_pess FROM grupo)
UNION ALL
SELECT 'cx', CASE WHEN c.c_cod_cta IN (SELECT c FROM bancos) THEN 'E' ELSE 'S' END,
       CASE WHEN c.c_cod_cta IN (SELECT c FROM bancos) THEN coalesce(c.d_cod_cta, 0) ELSE coalesce(c.c_cod_cta, 0) END,
       c.total_cx, c.data_cx::date, c.data_cx::date, c.nom_pess, coalesce(c.hist_cx, ''), c.cod_estab, c.cod_pess, true
FROM redsis_caixa c
WHERE coalesce(c.total_cx, 0) <> 0
  AND coalesce(c.cod_pess, 0) NOT IN (SELECT cod_pess FROM grupo)
  AND ((c.c_cod_cta IN (SELECT c FROM bancos)) <> (coalesce(c.d_cod_cta, 0) IN (SELECT c FROM bancos)))
  -- sem contrapartida e com cara de movimento entre contas (saque p/ transferência, ajuste de saldo): não é resultado
  AND NOT ((coalesce(c.d_cod_cta, 0) = 0 OR coalesce(c.c_cod_cta, 0) = 0)
           AND coalesce(c.hist_cx, '') ~* '(TRANSF|AJUSTE|ACERTO DE (CAIXA|SALDO)|SALDO INICIAL|ESTORNO|SAQUE CAIXA)')
  -- LOTE de baixa: "PG. - <fornecedor> DOCs : ..." / "REC. - <cliente> DOCs : ..." é o lado do banco de títulos que já
  -- estão nas baixas (conferido na base real em 12/2026: quase todo lote tem baixa da mesma pessoa no mesmo dia, a maioria
  -- centavo a centavo). Somar o lote = contar o pagamento duas vezes.
  AND NOT ((coalesce(c.d_cod_cta, 0) = 0 OR coalesce(c.c_cod_cta, 0) = 0)
           AND coalesce(c.hist_cx, '') ~* '^ *(PG|REC|RECEB)[.] ')
"""


def _filtro_regime(regime):
    """(coluna de data, filtro extra) do regime: competência usa emissão e inclui o aberto; caixa só o realizado."""
    if regime == 'caixa':
        return 'd_caixa', "origem <> 'ab' AND dinheiro"
    return 'd_comp', 'true'


def _receita_vendas(cur, d0, d1):
    """{(ano, mês): receita} pela régua do Comercial (venda faturada, data de emissão)."""
    cur.execute("""SELECT extract(year FROM dtsaida)::int, extract(month FROM dtsaida)::int, sum(vlvenda)
                   FROM faturamento_vendas WHERE codoper = 'S' AND dtsaida BETWEEN %s AND %s GROUP BY 1, 2""",
                (d0, d1))
    return {(a, m): float(v or 0) for a, m, v in cur.fetchall()}


def _sinal(linha, mov):
    """Despesa: pagamento soma, entrada na mesma conta (estorno/reembolso) abate. Receita: o contrário."""
    if linha in RECEITA:
        return 1 if mov == 'S' else -1
    return 1 if mov == 'E' else -1


# ─────────────────────────── classificação sugerida ───────────────────────────
# Pagamento sem conta gerencial ganha a linha do DRE em que o MESMO fornecedor é classificado nas outras vezes, desde
# que ela seja dominante (>= 80% do valor já classificado dele) e venha de pelo menos 3 lançamentos (a conta exibida é
# a mais usada dentro dessa linha). Fica marcado como
# "sugerida" na tela e exportável para o financeiro corrigir no ERP: a correção definitiva é na origem.
SUG_MIN_PARTICIPACAO = 0.8
SUG_MIN_LANCAMENTOS = 3
_SUG_CACHE = {'chave': None, 'mapa': {}}
_PCH = "upper(trim(coalesce(pessoa, '')))"


# Histórico que diz o que o pagamento é, mesmo sem conta e sem fornecedor (a "pessoa" é o próprio banco).
# Ordem importa: a primeira que casar vence. Código = conta gerencial de destino (CONTAB); None = conta virtual.
CTA_IMPORTACAO_HIST = -900
HIST_REGRAS = [
    (r'COMISS', '2.01.01.01'),                                                   # comissão (antes de "importação")
    (r'CH(EQUE|Q)[^A-Z]*DEVOLVID|DEVOLU[CÇ][AÃ]O (DE )?PIX', '5.01'),           # transitório: fora do DRE
    (r'DESPACHANTE|ADUANEIR|NACIONALIZ|DESEMBARA|IN[VC]OICE|CONTAINER|CONT[EÊ]INER', None),   # importação
    (r'^ *TARIFA|PACOTE DE SERVI|\mIOF\M|CESTA DE SERV|MANUT.{0,6}CONTA', '2.02.06.02.99'),  # tarifa bancária
    (r'RETIRADA', '2.02.04.01'),                                                 # retirada de sócio
    (r'PASSAGE', '2.02.11.01'),                                                  # viagem
]


def _hist_case(contas):
    """CASE SQL: conta sugerida pelo histórico (só para quem está sem conta), ou NULL."""
    por_cod = {}
    for cta, (k, _n, _l) in contas.items():
        if k and k not in por_cod:
            por_cod[k] = cta
    partes, args = [], []
    for rx, cod in HIST_REGRAS:
        cta = CTA_IMPORTACAO_HIST if cod is None else por_cod.get(cod)
        if cta is None:
            continue
        partes.append('WHEN coalesce(hist, %s) ~* %s THEN %s')
        args += ['', rx, cta]
    return ('CASE ' + ' '.join(partes) + ' END') if partes else 'NULL', args


def _linha(contas, cta):
    return contas.get(cta, ('', '', 'sem_conta'))[2] if cta else 'sem_conta'


def _sem_conta_ctas(contas):
    return [k for k, v in contas.items() if v[2] == 'sem_conta'] + [0, -1]


def sugestoes(cur, contas=None):
    """{FORNECEDOR: (cta, participação, nº de lançamentos)}, recalculado a cada carga nova do ERP."""
    contas = contas or _contas(cur)[0]
    cur.execute("SELECT max(id) FROM redsis_carga WHERE ok")
    chave = cur.fetchone()[0]
    if chave is not None and _SUG_CACHE['chave'] == chave:
        return _SUG_CACHE['mapa']
    sem = _sem_conta_ctas(contas)
    nomes_conta = {v[1].upper() for v in contas.values() if not v[0]}   # "pessoa" que é banco/caixa não é fornecedor
    cur.execute(f"""SELECT {_PCH}, cta, sum(valor), count(*) FROM ({_SQL_LANC}) l
                    WHERE mov = 'E' AND coalesce(trim(pessoa), '') <> '' AND NOT (cta = ANY(%s)) GROUP BY 1, 2""", (sem,))
    # Dominância pela LINHA do DRE, não pela conta: o mesmo fornecedor de beneficiamento cai ora em "polimento", ora
    # em "serrada" (mesma linha). Movimento que não é natureza de despesa (cheque devolvido, empréstimo) fica fora da base.
    por = defaultdict(lambda: defaultdict(lambda: {'v': 0.0, 'n': 0, 'ctas': defaultdict(float)}))
    for pessoa, cta, v, n in cur.fetchall():
        ln = _linha(contas, cta)
        if float(v or 0) <= 0 or ln in ('fora', 'sem_conta', 'receita_venda'):
            continue
        d = por[pessoa][ln]
        d['v'] += float(v); d['n'] += n; d['ctas'][cta] += float(v)
    mapa = {}
    for pessoa, linhas in por.items():
        if pessoa in nomes_conta:
            continue
        tot = sum(d['v'] for d in linhas.values())
        ln, d = max(linhas.items(), key=lambda x: x[1]['v'])
        if tot > 0 and d['v'] / tot >= SUG_MIN_PARTICIPACAO and d['n'] >= SUG_MIN_LANCAMENTOS:
            cta = max(d['ctas'].items(), key=lambda x: x[1])[0]      # a conta mais usada dentro da linha
            mapa[pessoa] = (cta, d['v'] / tot, d['n'])
    _SUG_CACHE.update(chave=chave, mapa=mapa)
    return mapa


def _efetiva(mapa, mov, cta, pch, hcta):
    """(conta efetiva, sugerida?): o histórico vence (é específico do lançamento); depois o fornecedor."""
    if mov == 'E' and hcta is not None:
        return hcta, True
    sg = mapa.get(pch) if (mov == 'E' and pch) else None
    return (sg[0], True) if sg else (cta, False)


def _lancs(cur, contas, d0, d1, regime, sug, por_mes=False):
    """Lançamentos agregados -> (mês|(), mov, conta efetiva, sugerida?, valor, nº). Pessoa e regra do histórico só
    entram no GROUP BY para o que está sem conta (é o que a sugestão precisa), para a agregação continuar pequena."""
    col, extra = _filtro_regime(regime)
    sem = _sem_conta_ctas(contas)
    mapa = sugestoes(cur, contas) if sug else {}
    hcase, hargs = _hist_case(contas) if sug else ('NULL', [])
    g = f"extract(year FROM {col})::int AS a, extract(month FROM {col})::int AS m, " if por_mes else ''
    gb = 'a, m, ' if por_mes else ''
    cur.execute(f"""SELECT {g} mov, cta, CASE WHEN cta = ANY(%s) THEN {_PCH} END AS pch,
                           CASE WHEN cta = ANY(%s) THEN {hcase} END AS hcta, sum(valor), count(*)
                    FROM ({_SQL_LANC}) l WHERE {col} BETWEEN %s AND %s AND {extra}
                    GROUP BY {gb} mov, cta, pch, hcta""", [sem, sem] + hargs + [d0, d1])
    for r in cur.fetchall():
        *mes, mov, cta, pch, hcta, v, n = r
        ef, sg = _efetiva(mapa, mov, cta, pch, hcta)
        yield tuple(mes), mov, ef, sg, float(v or 0), n


def dre_valores(cur, meses, regime='competencia', sug=True):
    """{(ano, mês): {chave_linha: valor}}: despesas positivas aqui; o sinal de exibição é aplicado em montar_dre."""
    contas, _ = _contas(cur)
    meses = sorted(set(meses))
    d0, d1 = _intervalo(meses)
    out = defaultdict(lambda: defaultdict(float))
    alvo = set(meses)
    for mes, mov, cta, _sg, v, _n in _lancs(cur, contas, d0, d1, regime, sug, por_mes=True):
        if mes not in alvo:
            continue
        linha = _linha(contas, cta)
        if linha == 'sem_conta' and mov == 'S':
            linha = 'receita_venda'                          # entrada sem conta: recebimento de cliente
        out[mes][linha] += _sinal(linha, mov) * v
    if regime == 'caixa':
        for k in alvo:
            out[k]['receita'] = out[k].pop('receita_venda', 0.0)
    else:
        rv = _receita_vendas(cur, d0, d1)
        for k in alvo:
            out[k].pop('receita_venda', None)
            out[k]['receita'] = rv.get(k, 0.0)
    return {k: dict(out[k]) for k in meses}


def _subtotais(v):
    """Aplica a cascata. Entrada: despesas positivas. Saída: despesas negativas e subtotais."""
    g = lambda k: float(v.get(k, 0.0))
    r = {'receita': g('receita')}
    for k in DESPESA:
        r[k] = -g(k)
    r['fin_rec'] = g('fin_rec')
    r['rl'] = r['receita'] + r['impostos'] + r['descontos']
    r['lb'] = r['rl'] + r['compras'] + r['importacao'] + r['frete'] + r['beneficiamento']
    r['mc'] = r['lb'] + r['variaveis']
    r['ro'] = r['mc'] + r['fixas']
    r['rliq'] = r['ro'] + r['fin_desp'] + r['fin_rec']
    r['rfinal'] = r['rliq'] + r['socios'] + r['investimentos']
    return r


def _pct(v, base):
    return (v / base) if base else None


def montar_dre(meses, regime='competencia', sug=True):
    """Mesmo formato da DRE da Tabela Auditoria: {modo, estrutura:[{linha,tipo,key,valor,pct|meses,total}], meses}.
    Acumulado (1 mês ou ?acumulado=1) traz também o mesmo período do ano anterior (análise horizontal)."""
    with _conn() as c:
        cur = c.cursor()
        vals = dre_valores(cur, meses, regime, sug)
        ant = dre_valores(cur, [(a - 1, m) for a, m in meses], regime, sug)
        classificado = _classificacao(cur, meses, regime, sug)
    por_mes = {k: _subtotais(v) for k, v in vals.items()}
    total = _subtotais(_somar(vals.values()))
    total_ant = _subtotais(_somar(ant.values()))
    rb, rb_ant = total['receita'], total_ant['receita']
    estrutura = []
    for linha, tipo, key in DRE_LINHAS:
        item = {'linha': linha, 'tipo': tipo, 'key': key,
                'valor': total[key], 'pct': _pct(total[key], rb),
                'ant': total_ant[key], 'pct_ant': _pct(total_ant[key], rb_ant),
                'var': ((total[key] - total_ant[key]) / abs(total_ant[key])) if total_ant[key] else None}
        if len(meses) > 1:
            item['meses'] = [{'valor': por_mes[k][key], 'pct': _pct(por_mes[k][key], por_mes[k]['receita'])}
                             for k in sorted(por_mes)]
            item['total'], item['total_pct'] = total[key], _pct(total[key], rb)
        estrutura.append(item)
    nomes = [f"{MESES_ABREV[m - 1]}/{str(a)[2:]}" for a, m in sorted(por_mes)]
    return {'ok': True, 'modo': 'mensal' if len(meses) > 1 else 'acumulado', 'regime': regime, 'sug': sug,
            'meses': nomes, 'chaves': [f'{a}-{m:02d}' for a, m in sorted(por_mes)],
            'estrutura': estrutura, 'classificado': classificado}


MESES_ABREV = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']


def _somar(dicts):
    s = defaultdict(float)
    for d in dicts:
        for k, v in d.items():
            s[k] += v
    return s


def _intervalo(meses):
    meses = sorted(meses)
    d0 = date(meses[0][0], meses[0][1], 1)
    a, m = meses[-1]
    return d0, date(a + (m == 12), m % 12 + 1, 1) - timedelta(days=1)


def _classificacao(cur, meses, regime, sug=True):
    """Quanto do que saiu tem conta: no ERP, pela sugestão, e o que sobra a classificar."""
    contas, _ = _contas(cur)
    d0, d1 = _intervalo(meses)
    tot = sem_erp = sugerido = 0.0
    for _, mov, cta, sg, v, _n in _lancs(cur, contas, d0, d1, regime, sug):
        if mov != 'E':
            continue
        tot += v
        if sg:
            sugerido += v
            sem_erp += v
        elif _linha(contas, cta) == 'sem_conta':
            sem_erp += v
    resto = sem_erp - sugerido
    return {'pago': tot, 'sem_conta': resto, 'sem_conta_erp': sem_erp, 'sugerido': sugerido,
            'pct_classificado': (1 - resto / tot) if tot else None,
            'pct_classificado_erp': (1 - sem_erp / tot) if tot else None}


def dre_detalhe(meses, regime='competencia', linha=None, sug=True):
    """Despesas/receitas do período por linha do DRE -> conta gerencial (a parte sugerida vem em item próprio)."""
    with _conn() as c:
        cur = c.cursor()
        contas, _ = _contas(cur)
        d0, d1 = _intervalo(meses)
        grupos = defaultdict(lambda: {'total': 0.0, 'contas': defaultdict(lambda: {'total': 0.0, 'n': 0})})
        for _, mov, cta, sg, v, n in _lancs(cur, contas, d0, d1, regime, sug):
            ln = _linha(contas, cta)
            if ln == 'sem_conta' and mov == 'S':
                continue                                     # entrada sem conta = recebimento (já está na receita)
            if ln in ('receita_venda', 'fora') or (linha and ln != linha):
                continue
            k, nome, _ = contas.get(cta, ('', 'Sem conta', ''))
            val = _sinal(ln, mov) * v
            g = grupos[ln]
            g['total'] += val
            chave = (0, '', 'Sem conta', False) if ln == 'sem_conta' else (cta, k, nome, sg)
            g['contas'][chave]['total'] += val
            g['contas'][chave]['n'] += n
    lista = []
    for ln, g in grupos.items():
        cts = [{'cta': cta, 'codigo': k, 'nome': nome, 'sugerido': sg, 'total': d['total'], 'n': d['n']}
               for (cta, k, nome, sg), d in g['contas'].items() if abs(d['total']) > 0.005]
        cts.sort(key=lambda x: -abs(x['total']))
        lista.append({'key': ln, 'linha': ROTULO.get(ln, ln), 'total': g['total'], 'contas': cts})
    ordem = {k: i for i, (_, _, k) in enumerate(DRE_LINHAS)}
    lista.sort(key=lambda x: ordem.get(x['key'], 99))
    return {'ok': True, 'grupos': lista}


def _sem_conta_linhas(cur, contas, d0, d1, regime, sug):
    """Pagamentos sem conta do período, um por linha, com a sugestão aplicada: (data, origem, pessoa, hist, valor,
    conta efetiva, sugerida?, base) — base = 'histórico' ou (participação, nº) do fornecedor."""
    col, extra = _filtro_regime(regime)
    sem = _sem_conta_ctas(contas)
    mapa = sugestoes(cur, contas) if sug else {}
    hcase, hargs = _hist_case(contas) if sug else ('NULL', [])
    cur.execute(f"""SELECT {col}, origem, pessoa, hist, valor, {_PCH}, {hcase}
                    FROM ({_SQL_LANC}) l WHERE {col} BETWEEN %s AND %s AND {extra} AND mov = 'E' AND cta = ANY(%s)
                    ORDER BY valor DESC""", hargs + [d0, d1, sem])
    out = []
    for d, o, pessoa, hist, v, pch, hcta in cur.fetchall():
        ef, sg = _efetiva(mapa, 'E', 0, pch, hcta)
        base = 'histórico' if hcta is not None else (mapa[pch][1:] if sg else None)
        out.append((d, o, pessoa, hist, float(v or 0), ef, sg, base))
    return out


ORIGEM = {'bx': 'Título pago', 'ab': 'Título em aberto', 'cx': 'Caixa'}


def dre_lancamentos(meses, regime, linha, cta, limite=200, sug=True, sugerido=False):
    """Lançamentos de uma conta, da parte sugerida dela, ou do que segue sem conta: o fundo do drill."""
    with _conn() as c:
        cur = c.cursor()
        contas, _ = _contas(cur)
        d0, d1 = _intervalo(meses)
        col, extra = _filtro_regime(regime)
        if linha == 'sem_conta' or sugerido:
            alvo = [r for r in _sem_conta_linhas(cur, contas, d0, d1, regime, sug)
                    if (not r[6] if linha == 'sem_conta' else (r[6] and r[5] == cta))]
            itens = [(r[1], 'E', r[0], r[2], r[3], r[4]) for r in alvo[:limite]]
        else:
            cur.execute(f"""SELECT origem, mov, {col}, pessoa, hist, valor FROM ({_SQL_LANC}) l
                            WHERE {col} BETWEEN %s AND %s AND {extra} AND cta = %s
                            ORDER BY valor DESC LIMIT %s""", [d0, d1, cta, limite])
            itens = cur.fetchall()
        return {'ok': True, 'itens': [{'origem': ORIGEM.get(o, o), 'mov': mv, 'data': d.isoformat() if d else None,
                                       'pessoa': p or '', 'hist': (h or '').strip(), 'valor': float(v or 0)}
                                      for o, mv, d, p, h, v in itens]}


def sugestoes_planilha(meses, regime='competencia'):
    """Todos os pagamentos sem conta do período, com a conta sugerida (quando há), para corrigir no ERP."""
    with _conn() as c:
        cur = c.cursor()
        contas, _ = _contas(cur)
        d0, d1 = _intervalo(meses)
        linhas = []
        for d, o, pessoa, hist, v, ef, sg, base in _sem_conta_linhas(cur, contas, d0, d1, regime, True):
            k, nome, ln = contas[ef] if sg else ('', '', '')
            if base == 'histórico':
                motivo = 'pelo histórico do lançamento'
            elif base:
                motivo = f'{base[0]:.0%} do fornecedor nesta linha ({base[1]} lançamentos)'
            else:
                motivo = ''
            linhas.append([d.isoformat() if d else '', ORIGEM.get(o, o), (pessoa or '').strip(), (hist or '').strip(),
                           f'{v:.2f}'.replace('.', ','), k, nome, ROTULO.get(ln, 'Fora do DRE' if ln == 'fora' else ''),
                           motivo])
        return linhas


def anos_disponiveis():
    with _conn() as c:
        cur = c.cursor()
        cur.execute("SELECT DISTINCT extract(year FROM dtsaida)::int FROM faturamento_vendas ORDER BY 1")
        return [r[0] for r in cur.fetchall()]


# ─────────────────────────── Dias úteis (o banco não abre no fim de semana nem no feriado) ───────────────────────────
def _pascoa(ano):
    """Domingo de Páscoa (algoritmo de Meeus/Jones/Butcher)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    return date(ano, mes, (h + l - 7 * m + 114) % 31 + 1)


_FERIADOS = {}


def feriados(ano):
    """{data: nome} dos feriados bancários NACIONAIS do ano (os municipais ficam de fora: cada filial tem os seus)."""
    if ano not in _FERIADOS:
        p = _pascoa(ano)
        f = {date(ano, 1, 1): 'Confraternização', date(ano, 4, 21): 'Tiradentes', date(ano, 5, 1): 'Dia do Trabalho',
             date(ano, 9, 7): 'Independência', date(ano, 10, 12): 'N. Sra. Aparecida', date(ano, 11, 2): 'Finados',
             date(ano, 11, 15): 'Proclamação da República', date(ano, 12, 25): 'Natal',
             p - timedelta(days=48): 'Carnaval', p - timedelta(days=47): 'Carnaval', p - timedelta(days=2): 'Sexta-feira Santa',
             p + timedelta(days=60): 'Corpus Christi'}
        if ano >= 2024:
            f[date(ano, 11, 20)] = 'Consciência Negra'
        _FERIADOS[ano] = f
    return _FERIADOS[ano]


def dia_util(d):
    """O dia em que o dinheiro de fato se move: vencimento em sábado, domingo ou feriado cai no dia útil seguinte."""
    while d.weekday() >= 5 or d in feriados(d.year):
        d += timedelta(days=1)
    return d


def _prazo_medio(cur, mov, fw, fa, h):
    """(prazo médio emissão→pagamento, atraso médio, % pago em até 3 dias do vencimento, total pago) nos últimos
    12 meses, ponderado por valor. mov 'S' = recebimento (PMR), 'E' = pagamento (PMP)."""
    w = ['mov_fat = %s', 'dtpagto_fat::date BETWEEN %s AND %s', 'coalesce(vrpago_fat, 0) > 0',
         "dtemiss_fat >= '2010-01-01'", "vencto_fat >= '2010-01-01'"] + list(fw)
    cur.execute(f"""SELECT sum(vrpago_fat * least(greatest(dtpagto_fat::date - dtemiss_fat::date, 0), 720)),
                           sum(vrpago_fat * least(greatest(dtpagto_fat::date - vencto_fat::date, 0), 720)),
                           sum(vrpago_fat) FILTER (WHERE dtpagto_fat::date <= vencto_fat::date + 3),
                           sum(vrpago_fat)
                    FROM redsis_faturbx WHERE {' AND '.join(w)}""", [mov, h - timedelta(days=365), h] + list(fa))
    s_prazo, s_atraso, em_dia, pago = (float(x or 0) for x in cur.fetchone())
    if not pago:
        return None, None, None, 0.0
    return s_prazo / pago, s_atraso / pago, em_dia / pago, pago


def _semanas_util(h, n=13):
    """Início (segunda) das n semanas a partir da semana de hoje."""
    s0 = _semana(h)
    return [s0 + timedelta(weeks=i) for i in range(n)]


# ─────────────────────────── Fluxo de caixa ───────────────────────────
DIAS_FLUXO = 91        # 13 semanas, dia a dia


def _semana(d):
    return d - timedelta(days=d.weekday())


def _filtros(filial=None, pessoa=None):
    """(sql, args) de filial e pessoa para tabelas de título e para o _SQL_LANC (mesmos nomes de coluna)."""
    w, a = [], []
    if filial:
        w.append('cod_estab = %s'); a.append(int(filial))
    if pessoa:
        w.append('cod_pess = %s'); a.append(int(pessoa))
    return (' AND ' + ' AND '.join(w)) if w else '', a


def posicao(filial=None, pessoa=None):
    h = hoje()
    fw, fa = _filtros(filial, pessoa)
    with _conn() as c:
        cur = c.cursor()
        cur.execute(f"""SELECT mov_fat, vencto_fat::date, saldo_fat, nom_pess, coalesce(nullif(trim(hist_fat), ''), nom_cta, ''),
                               num_fat, cod_estab
                        FROM redsis_faturas WHERE coalesce(saldo_fat, 0) > 0 AND mov_fat IN ('S', 'E') AND {NAO_GRUPO}{fw}""", fa)
        titulos = cur.fetchall()
        # realizado 12 meses: o que passou pelo banco (títulos baixados por banco + caixa sem título), sem transferência
        d0 = date(h.year - 1, h.month, 1)
        cur.execute(f"""SELECT date_trunc('month', d_caixa)::date, mov, sum(valor) FROM ({_SQL_LANC}) l
                        WHERE origem <> 'ab' AND dinheiro AND d_caixa BETWEEN %s AND %s{fw} GROUP BY 1, 2""", [d0, h] + fa)
        real = defaultdict(lambda: {'recebido': 0.0, 'pago': 0.0})
        for mes, mov, v in cur.fetchall():
            real[mes]['recebido' if mov == 'S' else 'pago'] += float(v or 0)
        # importação paga nos últimos 3 meses fechados: não tem título, então não entra na projeção
        contas, _ = _contas(cur)
        imp = [k for k, v in contas.items() if v[2] == 'importacao']
        ini3 = date(h.year, h.month, 1) - timedelta(days=1)
        ini3 = date(ini3.year, ini3.month, 1)
        for _ in range(2):
            ini3 = date(ini3.year - (ini3.month == 1), (ini3.month - 2) % 12 + 1, 1)
        fwi, fai = _filtros(filial)
        cur.execute(f"""SELECT coalesce(sum(valor), 0) FROM ({_SQL_LANC}) l
                        WHERE origem = 'cx' AND mov = 'E' AND cta = ANY(%s) AND d_caixa >= %s AND d_caixa < %s{fwi}""",
                    [imp, ini3, date(h.year, h.month, 1)] + fai)
        imp_media = 0.0 if pessoa else float(cur.fetchone()[0] or 0) / 3
        # ciclo financeiro: quantos dias o cliente leva para pagar × quantos dias a Qualigran leva para pagar
        fwp = [x.strip().removeprefix('AND ').strip() for x in fw.split(' AND ') if x.strip()]
        pmr = _prazo_medio(cur, 'S', [NAO_GRUPO] + fwp, fa, h)[0]
        pmp = _prazo_medio(cur, 'E', [NAO_GRUPO] + fwp, fa, h)[0]

    # dia a dia: cada título no dia útil em que o dinheiro se move
    d0 = dia_util(h)
    fim = h + timedelta(days=DIAS_FLUXO)
    dias, d = {}, d0
    while d <= fim:
        dias[d] = {'data': d.isoformat(), 'entrada': 0.0, 'saida': 0.0, 'n_entrada': 0, 'n_saida': 0, 'movidos': 0}
        d = dia_util(d + timedelta(days=1))
    sem0 = _semana(h)
    semanas = [{'ini': (sem0 + timedelta(weeks=i)).isoformat(), 'entrada': 0.0, 'saida': 0.0} for i in range(13)]
    atrasado = {'entrada': 0.0, 'saida': 0.0}
    tot = {'receber': 0.0, 'receber_vencido': 0.0, 'receber_30': 0.0, 'pagar': 0.0, 'pagar_vencido': 0.0,
           'entra_30': 0.0, 'sai_30': 0.0, 'receber_vencido_30': 0.0}
    agenda = []
    for mov, venc, saldo, pessoa, hist, num, estab in titulos:
        v = float(saldo or 0)
        lado = 'entrada' if mov == 'S' else 'saida'
        if mov == 'S':
            tot['receber'] += v
        else:
            tot['pagar'] += v
        if venc is None or venc < h:
            atrasado[lado] += v
            if mov == 'S':
                tot['receber_vencido'] += v
                if venc is None or (h - venc).days > 30:
                    tot['receber_vencido_30'] += v
            else:
                tot['pagar_vencido'] += v
            continue
        if (venc - h).days <= 30:
            tot['entra_30' if mov == 'S' else 'sai_30'] += v
        du = dia_util(venc)
        if du in dias:
            dd = dias[du]
            dd[lado] += v
            dd['n_' + lado] += 1
            if du != venc:
                dd['movidos'] += 1
        i = (venc - sem0).days // 7
        if 0 <= i < 13:
            semanas[i][lado] += v
        if (venc - h).days <= 7:
            agenda.append({'data': venc.isoformat(), 'tipo': 'receber' if mov == 'S' else 'pagar', 'pessoa': pessoa or '',
                           'hist': (hist or '').strip(), 'num': num, 'valor': v})
    agenda.sort(key=lambda x: (x['data'], x['tipo'], -x['valor']))
    meses_real = []
    for i in range(12, -1, -1):
        a, m = h.year, h.month - i
        while m <= 0:
            m += 12; a -= 1
        r = real.get(date(a, m, 1), {'recebido': 0.0, 'pago': 0.0})
        meses_real.append({'mes': f'{MESES_ABREV[m - 1]}/{str(a)[2:]}', 'parcial': i == 0, **r})
    fer = {**feriados(h.year), **feriados(fim.year)}
    return {'ok': True, 'hoje': h.isoformat(), 'totais': tot, 'semanas': semanas, 'atrasado': atrasado,
            'agenda': agenda, 'realizado': meses_real, 'importacao_media_mes': imp_media,
            'dias': list(dias.values()), 'pmr': pmr, 'pmp': pmp,
            'feriados': [{'data': k.isoformat(), 'nome': v} for k, v in sorted(fer.items()) if h <= k <= fim]}


def titulos_dia(dia, filial=None, pessoa=None):
    """Títulos que se movem num dia útil do fluxo (inclui os que vencem no fim de semana/feriado anterior)."""
    h = hoje()
    fw, fa = _filtros(filial, pessoa)
    with _conn() as c:
        cur = c.cursor()
        cur.execute(f"""SELECT mov_fat, vencto_fat::date, saldo_fat, nom_pess, coalesce(nullif(trim(hist_fat), ''), nom_cta, ''),
                               num_fat, coalesce(nullif(trim(nomvend_pess), ''), '')
                        FROM redsis_faturas WHERE coalesce(saldo_fat, 0) > 0 AND mov_fat IN ('S', 'E') AND {NAO_GRUPO}
                          AND vencto_fat::date BETWEEN %s AND %s{fw}""", [max(h, dia - timedelta(days=7)), dia] + fa)
        out = [{'tipo': 'receber' if m == 'S' else 'pagar', 'venc': v.isoformat(), 'valor': float(s or 0),
                'pessoa': (p or '').strip(), 'hist': (hi or '').strip(), 'num': n, 'vendedor': vd.strip()}
               for m, v, s, p, hi, n, vd in cur.fetchall() if dia_util(v) == dia]
    out.sort(key=lambda x: (x['tipo'] != 'receber', -x['valor']))
    return out


def vencidos(mov, limite=30, filial=None, pessoa=None):
    """Maiores títulos vencidos (a receber ou a pagar)."""
    h = hoje()
    fw, fa = _filtros(filial, pessoa)
    with _conn() as c:
        cur = c.cursor()
        cur.execute(f"""SELECT nom_pess, num_fat, vencto_fat::date, saldo_fat, coalesce(nomvend_pess, ''),
                               coalesce(nullif(trim(hist_fat), ''), nom_cta, '')
                        FROM redsis_faturas WHERE mov_fat = %s AND coalesce(saldo_fat, 0) > 0 AND vencto_fat::date < %s
                          AND {NAO_GRUPO}{fw}
                        ORDER BY saldo_fat DESC LIMIT %s""", [mov, h] + fa + [limite])
        return [{'pessoa': p or '', 'num': n, 'venc': v.isoformat() if v else None,
                 'dias': (h - v).days if v else None, 'valor': float(s or 0), 'vendedor': vd, 'hist': (hi or '').strip()}
                for p, n, v, s, vd, hi in cur.fetchall()]


# ─────────────────────────── Receber e inadimplência ───────────────────────────
FAIXAS = [('a_vencer', 'A vencer', None, 0), ('1_30', '1–30 dias', 1, 30), ('31_60', '31–60', 31, 60),
          ('61_90', '61–90', 61, 90), ('91_180', '91–180', 91, 180), ('180', '180+ dias', 181, None)]


def _faixa(dias):
    if dias <= 0:
        return 'a_vencer'
    for k, _, lo, hi in FAIXAS[1:]:
        if dias >= lo and (hi is None or dias <= hi):
            return k
    return '180'


def _filtros_receber(filial, vendedor, cliente, cobranca):
    w, a = [NAO_GRUPO], []
    if filial:
        w.append('cod_estab = %s'); a.append(int(filial))
    if vendedor:
        w.append('coalesce(codvend_pess, 0) = %s'); a.append(int(vendedor))
    if cliente:
        w.append('cod_pess = %s'); a.append(int(cliente))
    if cobranca:
        w.append("coalesce(nullif(trim(cobr_fat), ''), '—') = %s"); a.append(cobranca)
    return w, a


FAIXAS_VENCER = [('7', 'Até 7 dias', 0, 7), ('30', '8–30 dias', 8, 30), ('60', '31–60', 31, 60), ('90', '61–90', 61, 90),
                 ('90+', 'Mais de 90', 91, None)]


def _faixa_vencer(dias):
    for k, _, lo, hi in FAIXAS_VENCER:
        if dias >= lo and (hi is None or dias <= hi):
            return k
    return '90+'


def receber(filial=None, vendedor=None, cliente=None, cobranca=None):
    """Contas a receber (a vencer) e inadimplência (vencido): as duas telas leem daqui — o mesmo título, o mesmo total."""
    h = hoje()
    fw, fa = _filtros_receber(filial, vendedor, cliente, cobranca)
    w, args = ["mov_fat = 'S'", "coalesce(saldo_fat, 0) > 0"] + fw, list(fa)
    with _conn() as c:
        cur = c.cursor()
        cur.execute(f"""SELECT cod_pess, nom_pess, vencto_fat::date, saldo_fat, coalesce(codvend_pess, 0),
                               coalesce(nullif(trim(nomvend_pess), ''), 'SEM VENDEDOR'), cod_estab,
                               coalesce(nullif(trim(cobr_fat), ''), '—')
                        FROM redsis_faturas WHERE {' AND '.join(w)}""", args)
        tit = cur.fetchall()
        # desempenho de recebimento nos últimos 12 meses (o que de fato foi pago)
        pmr, atraso_medio, pct_em_dia, pago = _prazo_medio(cur, 'S', fw, fa, h)
        # venda 12 meses por vendedor (Comercial): base do "% do que vendeu está vencido"
        wv, av = ["codoper = 'S'", 'dtsaida > %s'], [h - timedelta(days=365)]
        if filial:
            wv.append('filial = %s'); av.append(int(filial))
        if vendedor:
            wv.append('codusur = %s'); av.append(int(vendedor))
        if cliente:
            wv.append('codcli = %s'); av.append(int(cliente))
        cur.execute(f"""SELECT codusur, sum(vlvenda - icmsretido - vlfecp) FROM faturamento_vendas
                        WHERE {' AND '.join(wv)} GROUP BY 1""", av)
        venda_vend = {a: float(b or 0) for a, b in cur.fetchall()}
        # última compra (Comercial) e telefone de cada devedor
        cods = sorted({t[0] for t in tit if t[0]})
        ult, fone = {}, {}
        if cods:
            cur.execute("SELECT codcli, max(dtsaida) FROM faturamento_vendas WHERE codoper = 'S' AND codcli = ANY(%s) GROUP BY 1",
                        (cods,))
            ult = {a: b for a, b in cur.fetchall()}
            cur.execute("""SELECT cod_pess, coalesce(nullif(trim(celular_pess), ''), nullif(trim(fone_pess), ''),
                                  nullif(trim(celular2_pess), ''), nullif(trim(fone2_pess), ''))
                           FROM redsis_pessoas WHERE cod_pess = ANY(%s)""", (cods,))
            fone = {a: b for a, b in cur.fetchall() if b}
        cur.execute("""SELECT e.cod_estab, coalesce(s.nome, nullif(trim(e.fant_estb), ''), e.nom_estb)
                       FROM redsis_estab e LEFT JOIN pcsuperv s ON s.codsupervisor = e.cod_estab""")
        filiais = {a: (b or '').strip() for a, b in cur.fetchall()}
        # crédito do cliente em aberto (devolução/adiantamento: título a receber com saldo negativo) abate a dívida
        cur.execute(f"""SELECT cod_pess, -sum(saldo_fat) FROM redsis_faturas
                        WHERE mov_fat = 'S' AND saldo_fat < 0 AND {' AND '.join(fw)} GROUP BY 1""", fa)
        credito = {a: float(b or 0) for a, b in cur.fetchall()}

    faixas = {k: {'key': k, 'rotulo': r, 'valor': 0.0, 'n': 0} for k, r, _, _ in FAIXAS}
    fx_vencer = {k: {'key': k, 'rotulo': r, 'valor': 0.0, 'n': 0} for k, r, _, _ in FAIXAS_VENCER}
    semanas = _semanas_util(h)
    sem_vencer = [{'ini': s.isoformat(), 'valor': 0.0} for s in semanas]
    dev, cli_vencer = {}, {}
    rank = {}
    por = {'vendedor': defaultdict(lambda: [0.0, 0.0]), 'filial': defaultdict(lambda: [0.0, 0.0]),
           'cobranca': defaultdict(lambda: [0.0, 0.0])}
    total = venc = venc30 = a_vencer = a_vencer_7 = a_vencer_30 = 0.0
    for cod, nome, vct, saldo, cv, nv, est, cob in tit:
        v = float(saldo or 0)
        dias = (h - vct).days if vct else 9999
        fx = _faixa(dias)
        faixas[fx]['valor'] += v; faixas[fx]['n'] += 1
        total += v
        venceu = dias > 0
        for dim, chave in (('vendedor', nv), ('filial', filiais.get(est, f'Filial {est}')), ('cobranca', cob)):
            por[dim][chave][0] += v
            if venceu:
                por[dim][chave][1] += v
        r = rank.setdefault(cv, {'cod': cv, 'nome': nv, 'aberto': 0.0, 'a_vencer': 0.0, 'vencido': 0.0, 'v31_180': 0.0,
                                 'perda': 0.0, 'devedores': set()})
        r['aberto'] += v
        if not venceu:
            a_vencer += v
            r['a_vencer'] += v
            ate = -dias
            if ate <= 7:
                a_vencer_7 += v
            if ate <= 30:
                a_vencer_30 += v
            fv = fx_vencer[_faixa_vencer(ate)]
            fv['valor'] += v; fv['n'] += 1
            i = (dia_util(vct) - semanas[0]).days // 7
            if 0 <= i < len(sem_vencer):
                sem_vencer[i]['valor'] += v
            cv_ = cli_vencer.setdefault(cod, {'cod': cod, 'cliente': nome or '', 'vendedor': nv, 'a_vencer': 0.0, 'n': 0,
                                              'prox_venc': None, 'prox_valor': 0.0, 'cobrancas': set()})
            cv_['a_vencer'] += v; cv_['n'] += 1; cv_['cobrancas'].add(cob)
            if cv_['prox_venc'] is None or vct < cv_['prox_venc']:
                cv_['prox_venc'], cv_['prox_valor'] = vct, v
            elif vct == cv_['prox_venc']:
                cv_['prox_valor'] += v
            continue
        r['vencido'] += v
        r['devedores'].add(cod)
        if 31 <= dias <= 180:
            r['v31_180'] += v
        elif dias > 180:
            r['perda'] += v
        venc += v
        if dias > 30:
            venc30 += v
        d = dev.setdefault(cod, {'cod': cod, 'cliente': nome or '', 'vendedor': nv, 'vencido': 0.0, 'n': 0,
                                 'maior_atraso': 0, 'a_vencer': 0.0})
        d['vencido'] += v; d['n'] += 1; d['maior_atraso'] = max(d['maior_atraso'], dias)
    for cod, nome, vct, saldo, *_ in tit:
        if cod in dev and vct and vct >= h:
            dev[cod]['a_vencer'] += float(saldo or 0)
    perda = faixas['180']['valor']
    v31_180 = sum(faixas[k]['valor'] for k in ('31_60', '61_90', '91_180'))
    devedores = sorted(dev.values(), key=lambda x: -x['vencido'])
    for d in devedores:
        u = ult.get(d['cod'])
        d['ultima_compra'] = u.isoformat() if u else None
        d['comprando'] = bool(u and (h - u).days <= 90)
        d['fone'] = fone.get(d['cod'])
        d['credito'] = credito.get(d['cod'], 0.0)
    quebras = {dim: sorted([{'nome': k, 'aberto': a, 'vencido': b, 'a_vencer': a - b, 'pct': (b / a) if a else 0}
                            for k, (a, b) in m.items()], key=lambda x: -x['vencido'])
               for dim, m in por.items()}
    # ranking de inadimplência por vendedor: quanto do que ele VENDEU em 12 meses está vencido (base para limite
    # de crédito e para comissão sobre o recebido). Vendedor só com título a vencer fica fora.
    vendedores = []
    for r in rank.values():
        vd = venda_vend.get(r['cod'], 0.0)
        r.update({'devedores': len(r['devedores']), 'venda_12m': vd,
                  'pct_venda': (r['vencido'] / vd) if vd > 0 else None})
        if r['vencido'] > 0:
            vendedores.append(r)
    vendedores.sort(key=lambda x: -x['vencido'])
    for cv_ in cli_vencer.values():
        cv_['prox_venc'] = cv_['prox_venc'].isoformat() if cv_['prox_venc'] else None
        cv_['cobrancas'] = ', '.join(sorted(cv_['cobrancas']))
        cv_['vencido'] = dev[cv_['cod']]['vencido'] if cv_['cod'] in dev else 0.0
        cv_['fone'] = fone.get(cv_['cod'])
    clientes_vencer = sorted(cli_vencer.values(), key=lambda x: -x['a_vencer'])
    top5 = sum(x['a_vencer'] for x in clientes_vencer[:5])
    extrato = titulos_cliente(cliente, h) if cliente else None
    return {'ok': True, 'hoje': h.isoformat(), 'extrato': extrato,
            'a_vencer': {'faixas': list(fx_vencer.values()), 'semanas': sem_vencer, 'clientes': clientes_vencer[:300]},
            'vendedores': vendedores,
            'kpis': {'carteira': total, 'vencido': venc, 'vencido_30': venc30,
                     'a_vencer': a_vencer, 'a_vencer_7': a_vencer_7, 'a_vencer_30': a_vencer_30,
                     'clientes_a_vencer': len(clientes_vencer), 'concentracao_top5': (top5 / a_vencer) if a_vencer else None,
                     # inadimplência "viva" (31–180 dias); o que passou de 180 é provável perda e vai à parte,
                     # senão título de 10 anos atrás infla o índice e esconde a piora recente
                     'inadimplencia': (v31_180 / total) if total else None, 'vencido_31_180': v31_180, 'perda': perda,
                     'pmr': pmr, 'atraso_medio': atraso_medio, 'pct_em_dia': pct_em_dia, 'recebido_12m': pago,
                     'devedores': len(devedores),
                     'comprando_devendo': sum(1 for d in devedores if d['comprando']),
                     'comprando_devendo_valor': sum(d['vencido'] for d in devedores if d['comprando']),
                     'credito_clientes': sum(credito.values()),
                     'credito_abate': sum(min(d['credito'], d['vencido']) for d in devedores)},
            'faixas': list(faixas.values()), 'devedores': devedores[:300], 'quebras': quebras}


def titulos_cliente(cliente, h=None, mov='S'):
    """Extrato de uma pessoa: títulos em aberto (inclui crédito) e os últimos pagamentos. mov 'S' = cliente
    (a receber), 'E' = fornecedor (a pagar)."""
    h = h or hoje()
    with _conn() as c:
        cur = c.cursor()
        cur.execute("""SELECT num_fat, dtemiss_fat::date, vencto_fat::date, total_fat, saldo_fat,
                              coalesce(nullif(trim(cobr_fat), ''), '—'),
                              CASE WHEN %s = 'S' THEN coalesce(nullif(trim(nomvend_pess), ''), '')
                                   ELSE coalesce(nullif(trim(hist_fat), ''), nom_cta, '') END
                       FROM redsis_faturas WHERE mov_fat = %s AND cod_pess = %s AND coalesce(saldo_fat, 0) <> 0
                       ORDER BY vencto_fat""", (mov, mov, int(cliente)))
        abertos = [{'num': n, 'emissao': e.isoformat() if e else None, 'venc': v.isoformat() if v else None,
                    'total': float(t or 0), 'saldo': float(sd or 0), 'cobranca': cb, 'vendedor': (vd or '').strip(),
                    'dias': (h - v).days if v else None} for n, e, v, t, sd, cb, vd in cur.fetchall()]
        cur.execute("""SELECT num_fat, vencto_fat::date, dtpagto_fat::date, vrpago_fat, coalesce(nomcx_cta, '')
                       FROM redsis_faturbx WHERE mov_fat = %s AND cod_pess = %s AND dtpagto_fat <= now() + interval '1 day'
                       ORDER BY dtpagto_fat DESC LIMIT 15""", (mov, int(cliente)))
        pagos = [{'num': n, 'venc': v.isoformat() if v else None, 'pagto': pg.isoformat() if pg else None,
                  'valor': float(vl or 0), 'conta': ct.strip(), 'atraso': (pg - v).days if (pg and v) else None}
                 for n, v, pg, vl, ct in cur.fetchall()]
    return {'abertos': abertos, 'pagos': pagos}


# ─────────────────────────── Contas a pagar ───────────────────────────
def pagar(filial=None, fornecedor=None):
    """Contas a pagar: o que vence e quando, para quem, em que despesa; vencidos; prazo médio de pagamento."""
    h = hoje()
    fw, fa = _filtros(filial, fornecedor)
    with _conn() as c:
        cur = c.cursor()
        cur.execute(f"""SELECT cod_pess, coalesce(trim(nom_pess), ''), vencto_fat::date, saldo_fat, coalesce(cod_cta, 0),
                               coalesce(nullif(trim(hist_fat), ''), nom_cta, ''), num_fat
                        FROM redsis_faturas WHERE mov_fat = 'E' AND coalesce(saldo_fat, 0) > 0 AND {NAO_GRUPO}{fw}""", fa)
        tit = cur.fetchall()
        fwp = [x.strip() for x in fw.split(' AND ') if x.strip()]
        pmp, atraso_medio, pct_em_dia, pago = _prazo_medio(cur, 'E', [NAO_GRUPO] + fwp, fa, h)
        contas, _ = _contas(cur)
    faixas = {k: {'key': k, 'rotulo': r, 'valor': 0.0, 'n': 0} for k, r, _, _ in FAIXAS}
    semanas = _semanas_util(h)
    sem = [{'ini': s.isoformat(), 'valor': 0.0} for s in semanas]
    forn, linhas, cats = {}, defaultdict(lambda: [0.0, 0.0]), defaultdict(lambda: [0.0, 0.0, ''])
    total = venc = a7 = a30 = 0.0
    vencidos_l = []
    for cod, nome, vct, saldo, cta, hist, num in tit:
        v = float(saldo or 0)
        dias = (h - vct).days if vct else 9999
        faixas[_faixa(dias)]['valor'] += v; faixas[_faixa(dias)]['n'] += 1
        total += v
        k, ncta, ln = contas.get(cta, ('', '', 'sem_conta')) if cta else ('', '', 'sem_conta')
        rot = {'fora': 'Fora do DRE (empréstimo, transferência)', 'receita_venda': 'Devolução / acerto de venda',
               'sem_conta': 'Sem conta no ERP'}.get(ln) or ROTULO.get(ln) or 'Sem conta no ERP'
        rot = rot.replace('(−) ', '')
        venceu = dias > 0
        linhas[rot][1 if venceu else 0] += v
        cn = f'{k} {ncta}'.strip() or 'Sem conta no ERP'
        cats[cn][1 if venceu else 0] += v
        cats[cn][2] = rot
        f = forn.setdefault(cod, {'cod': cod, 'fornecedor': nome, 'a_vencer': 0.0, 'vencido': 0.0, 'n': 0,
                                  'prox_venc': None, 'maior_atraso': 0, '_desp': defaultdict(float)})
        f['n'] += 1
        f['_desp'][rot] += v
        if venceu:
            venc += v
            f['vencido'] += v; f['maior_atraso'] = max(f['maior_atraso'], dias)
            vencidos_l.append({'pessoa': nome, 'num': num, 'venc': vct.isoformat() if vct else None, 'dias': dias,
                               'valor': v, 'hist': (hist or '').strip()})
            continue
        f['a_vencer'] += v
        if f['prox_venc'] is None or vct < f['prox_venc']:
            f['prox_venc'] = vct
        if -dias <= 7:
            a7 += v
        if -dias <= 30:
            a30 += v
        i = (dia_util(vct) - semanas[0]).days // 7
        if 0 <= i < len(sem):
            sem[i]['valor'] += v
    for f in forn.values():
        f['prox_venc'] = f['prox_venc'].isoformat() if f['prox_venc'] else None
        desp = f.pop('_desp')                       # a despesa principal do fornecedor (maior valor em aberto)
        f['despesa'] = max(desp, key=desp.get) if desp else ''
    fornecedores = sorted(forn.values(), key=lambda x: -(x['a_vencer'] + x['vencido']))
    vencidos_l.sort(key=lambda x: -x['valor'])
    extrato = titulos_cliente(fornecedor, h, mov='E') if fornecedor else None
    return {'ok': True, 'hoje': h.isoformat(), 'extrato': extrato,
            'kpis': {'total': total, 'vencido': venc, 'a_vencer': total - venc, 'a_vencer_7': a7, 'a_vencer_30': a30,
                     'pmp': pmp, 'atraso_medio': atraso_medio, 'pct_em_dia': pct_em_dia, 'pago_12m': pago,
                     'fornecedores': len(fornecedores),
                     'fornecedores_vencido': sum(1 for f in fornecedores if f['vencido'] > 0)},
            'faixas': list(faixas.values()), 'semanas': sem, 'fornecedores': fornecedores[:300],
            'linhas': sorted([{'nome': k, 'a_vencer': a, 'vencido': b} for k, (a, b) in linhas.items()],
                             key=lambda x: -(x['a_vencer'] + x['vencido'])),
            'contas': sorted([{'nome': k, 'a_vencer': a, 'vencido': b, 'linha': ln} for k, (a, b, ln) in cats.items()],
                             key=lambda x: -(x['a_vencer'] + x['vencido']))[:60],
            'vencidos': vencidos_l[:50]}


def opcoes():
    """Listas dos filtros do Financeiro: filiais, vendedores, formas de cobrança e pessoas (clientes e fornecedores com
    título em aberto ou movimento nos últimos 2 anos)."""
    with _conn() as c:
        cur = c.cursor()
        cur.execute(f"""SELECT DISTINCT f.cod_estab, coalesce(s.nome, nullif(trim(e.fant_estb), ''), e.nom_estb)
                        FROM redsis_faturas f LEFT JOIN redsis_estab e USING (cod_estab)
                        LEFT JOIN pcsuperv s ON s.codsupervisor = f.cod_estab   -- o nome curto do Comercial
                        WHERE coalesce(f.cod_pess, 0) NOT IN ({_SQL_GRUPO})
                        ORDER BY 1""")
        filiais = [{'cod': a, 'nome': (b or f'Filial {a}').strip()} for a, b in cur.fetchall()]
        cur.execute("""SELECT codvend_pess, max(trim(nomvend_pess)) FROM redsis_faturas
                       WHERE mov_fat = 'S' AND coalesce(codvend_pess, 0) > 0 GROUP BY 1 ORDER BY 2""")
        vend = [{'cod': a, 'nome': b or f'Vendedor {a}'} for a, b in cur.fetchall()]
        cur.execute("""SELECT DISTINCT coalesce(nullif(trim(cobr_fat), ''), '—') FROM redsis_faturas WHERE mov_fat = 'S' ORDER BY 1""")
        cobr = [r[0] for r in cur.fetchall()]
        cur.execute(f"""SELECT cod_pess, max(trim(nom_pess)), bool_or(mov_fat = 'S'), bool_or(mov_fat = 'E') FROM (
                          SELECT cod_pess, nom_pess, mov_fat FROM redsis_faturas
                          UNION ALL SELECT cod_pess, nom_pess, mov_fat FROM redsis_faturbx WHERE dtpagto_fat >= now() - interval '2 years'
                        ) x WHERE coalesce(cod_pess, 0) > 0 AND {NAO_GRUPO} GROUP BY 1 ORDER BY 2""")
        pessoas = [{'cod': a, 'nome': b or f'Pessoa {a}', 'cliente': cl, 'fornecedor': fo} for a, b, cl, fo in cur.fetchall()]
    return {'ok': True, 'filiais': filiais, 'vendedores': vend, 'cobrancas': cobr, 'pessoas': pessoas}


opcoes_receber = opcoes


def ultima_carga():
    with _conn() as c:
        cur = c.cursor()
        cur.execute("SELECT max(fim) FROM redsis_carga WHERE ok")
        r = cur.fetchone()[0]
        return r.isoformat() if r else None
