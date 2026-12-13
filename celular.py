"""App do vendedor no celular (Qualigran): o que fazer hoje com a carteira, SEM pedido.

Veio do app de vendas da Sollis (vendas/app.html), sem a parte de pedido/catálogo: a Qualigran tira pedido no ERP.
Aqui ficam só as contas da ficha do cliente; a lista de quem ligar, a carteira e o plano de ação são as rotas do
Comercial (/api/carteira/*, /api/plano/*), com o mesmo escopo (vendedor vê a carteira dele).
"""
import re
from datetime import date
from statistics import median

from rfm import juntar_reposicoes

MIN_REPOSICOES = 3        # abaixo disso o material é "esporádico" (sem ritmo confiável)
JANELA_RITMO_DIAS = 365   # o ritmo olha só o último ano (o costume muda)
SITUACOES = ('no_ponto', 'atrasado', 'no_prazo', 'esporadico', 'parou')


def situacao_produto(dias, ritmo):
    """Mesma régua da Carteira: dias sem comprar ÷ ritmo. <1 no prazo · 1–2 no ponto · 2–3 atrasado · ≥3 parou."""
    if not ritmo:
        return 'esporadico'
    razao = dias / ritmo
    if razao < 1:
        return 'no_prazo'
    if razao < 2:
        return 'no_ponto'
    if razao < 3:
        return 'atrasado'
    return 'parou'


def ritmo_produto(datas, hoje):
    """Mediana dos intervalos entre reposições do último ano (notas a até 3 dias juntas); None = esporádico."""
    rep = [d for d in juntar_reposicoes(datas) if (hoje - d).days <= JANELA_RITMO_DIAS]
    if len(rep) < MIN_REPOSICOES:
        return None
    return max(7, round(median((rep[i + 1] - rep[i]).days for i in range(len(rep) - 1))))


def sugestoes(cur, codcli, hoje):
    """Material a material: última compra (data, m², R$/m²), ritmo e situação. Ordem de uso: no ponto e atrasados
    primeiro, depois no prazo/esporádicos, e os que pararam por último (seção "recuperar")."""
    cur.execute("""SELECT f.codprod, max(f.descricao), max(f.unidade), f.dtsaida, sum(f.qt), sum(f.vlvenda)
                   FROM faturamento_vendas f
                   WHERE f.codoper = 'S' AND f.codcli = %s AND f.qt > 0
                   GROUP BY f.codprod, f.dtsaida ORDER BY f.codprod, f.dtsaida""", (codcli,))
    por = {}
    for cod, desc, un, dt, qt, venda in cur.fetchall():
        p = por.setdefault(cod, {'codprod': cod, 'descricao': desc, 'unidade': un, 'datas': [], 'venda_12m': 0.0})
        p['datas'].append(dt)
        p['ult'] = (dt, float(qt or 0), float(venda or 0))
        if (hoje - dt).days <= 365:
            p['venda_12m'] += float(venda or 0)
    out = []
    for p in por.values():
        dt, qt, venda = p['ult']
        ritmo = ritmo_produto(p['datas'], hoje)
        sit = situacao_produto(max((hoje - dt).days, 0), ritmo)
        out.append({'codprod': p['codprod'], 'descricao': p['descricao'], 'unidade': (p['unidade'] or 'm²'),
                    'ultima_compra': dt.isoformat(), 'ultima_qtd': qt, 'ultimo_preco': (venda / qt) if qt else None,
                    'compras': len(p['datas']), 'venda_12m': round(p['venda_12m'], 2), 'dias': (hoje - dt).days,
                    'ritmo_dias': ritmo, 'situacao': sit, 'parou': sit == 'parou', 'sugerir': sit in ('no_ponto', 'atrasado')})
    ordem = {s: i for i, s in enumerate(SITUACOES)}
    out.sort(key=lambda s: (ordem[s['situacao']], -s['venda_12m'], s['descricao'] or ''))
    return out


def oferecer(cur, codcli, hoje, limite=6):
    """Materiais que saem bem AGORA (90 dias), do tipo de pedra que o cliente compra, e que ele nunca comprou."""
    cur.execute("""
        WITH meus AS (SELECT DISTINCT codprod FROM faturamento_vendas WHERE codcli = %(c)s AND codoper = 'S'),
             tipos AS (SELECT codepto FROM faturamento_vendas
                       WHERE codcli = %(c)s AND codoper = 'S' AND dtsaida >= %(h)s::date - 730
                       GROUP BY 1 ORDER BY sum(vlvenda) DESC LIMIT 2)
        SELECT f.codprod, max(f.descricao), count(DISTINCT f.codcli), sum(f.qt), sum(f.vlvenda)
        FROM faturamento_vendas f
        WHERE f.codoper = 'S' AND f.dtsaida > %(h)s::date - 90 AND f.codepto IN (SELECT codepto FROM tipos)
          AND f.codprod NOT IN (SELECT codprod FROM meus) AND f.qt > 0
        GROUP BY 1 ORDER BY 3 DESC, 5 DESC LIMIT %(n)s""", {'c': codcli, 'h': hoje, 'n': limite})
    return [{'codprod': a, 'descricao': b, 'clientes': n, 'preco_medio': (float(v) / float(q)) if q else None}
            for a, b, n, q, v in cur.fetchall()]


# ── telefones (mesma limpeza do cadastro da Sollis) ──
def _digitos(v):
    return re.sub(r'\D', '', str(v or ''))


def numeros_fone(valor, ddd=None):
    """[(DDD + número, 'movel' | 'fixo')] de um campo; aceita vários números no campo."""
    out = []
    for parte in re.split(r'[/;,|]|\s+(?:e|ou)\s+', str(valor or '')):
        d = _digitos(parte).lstrip('0')
        if not d:
            continue
        if len(d) in (12, 13):
            d = d[2:]                      # 55 do país ou código de operadora
        if len(d) in (8, 9) and ddd:
            d = ddd + d
        if len(d) == 10 and d[2] in '6789':
            d = d[:2] + '9' + d[2:]        # celular antigo, sem o nono dígito
        if len(d) == 11 and d[2] == '9':
            out.append((d, 'movel'))
        elif len(d) == 10 and d[2] in '2345':
            out.append((d, 'fixo'))
    return out


_COLS_CONTATO = """celular_pess, celular2_pess, celular3_pess, fone_pess, fone2_pess, fone3_pess,
                   email_pess, mun_pess, uf_pess, nom_pais"""


def contato(cur, codcli):
    """{'ligar', 'whatsapp', 'email', 'cidade'} do cadastro do ERP. WhatsApp só de celular (fixo não vira WhatsApp)."""
    cur.execute(f"SELECT {_COLS_CONTATO} FROM redsis_pessoas WHERE cod_pess = %s", (codcli,))
    r = cur.fetchone()
    if not r:
        return {'ligar': None, 'whatsapp': None, 'email': None, 'cidade': None, 'exterior': False}  # noqa
    return _contato_linha(r)


def whatsapps(cur, codclis):
    """{codcli: número internacional do WhatsApp} de vários clientes numa consulta (botão na lista do desktop)."""
    ids = [int(c) for c in codclis if c is not None]
    if not ids:
        return {}
    cur.execute(f"SELECT cod_pess, {_COLS_CONTATO} FROM redsis_pessoas WHERE cod_pess = ANY(%s)", (ids,))
    out = {}
    for cod, *r in cur.fetchall():
        z = _contato_linha(r)['whatsapp']
        if z:
            out[cod] = z
    return out


def _contato_linha(r):
    *fones, email, mun, uf, pais = r
    exterior = (uf or '').strip().upper() == 'EX'
    if exterior:
        # cliente do exterior: o número já vem com o código do país (+595 …); regra do Brasil estragaria
        nums = [_digitos(f) for f in fones if len(_digitos(f)) >= 10]
        ligar = zap = (nums[0] if nums else None)
    else:
        soltos = [n for f in fones for n in numeros_fone(f)]
        ddd = soltos[0][0][:2] if soltos else None
        todos = [n for f in fones for n in numeros_fone(f, ddd)]
        movel = next((n for n, t in todos if t == 'movel'), None)
        zap = '55' + movel if movel else None
        ligar = '55' + todos[0][0] if todos else None
    cidade = ' / '.join(x for x in ((mun or '').strip(), (pais or '').strip() if exterior else (uf or '').strip()) if x) or None
    # números sempre INTERNACIONAIS (com o país): a tela usa direto em tel:+… e wa.me/…
    return {'ligar': ligar, 'whatsapp': zap, 'email': (email or '').strip() or None, 'cidade': cidade, 'exterior': exterior}


def vencido(cur, codcli, hoje):
    """Títulos a receber vencidos do cliente (aviso na ficha: vender para quem já deve)."""
    cur.execute("""SELECT count(*), coalesce(sum(saldo_fat), 0), min(vencto_fat)::date FROM redsis_faturas
                   WHERE mov_fat = 'S' AND cod_pess = %s AND saldo_fat > 0 AND vencto_fat::date < %s""", (codcli, hoje))
    n, v, mais_antigo = cur.fetchone()
    return {'titulos': n, 'valor': float(v or 0), 'dias': (hoje - mais_antigo).days if mais_antigo else 0} if n else None


def ficha(aconn, codcli, hoje=None):
    hoje = hoje or date.today()
    with aconn.cursor() as cur:
        prods = sugestoes(cur, codcli, hoje)
        try:
            ofe = oferecer(cur, codcli, hoje)
        except Exception as e:                                   # noqa: BLE001 — sugestão extra é ajuda
            print(f"[celular] oferecer: {e}")
            ofe = []
        cont = contato(cur, codcli)
        try:
            venc = vencido(cur, codcli, date.today())
        except Exception:                                        # noqa: BLE001 — sem o módulo financeiro carregado
            aconn.rollback()
            venc = None
    return {'produtos': prods, 'oferecer': ofe, 'contato': cont, 'vencido': venc}
