"""Rotas do Financeiro (/financeiro). Só leitura do banco analítico; nada aqui grava."""
import os
import re

import csv
import io

from flask import Blueprint, Response, jsonify, request, send_from_directory

from . import dados

bp = Blueprint("financeiro", __name__, url_prefix="/financeiro")
_PKG_DIR = os.path.dirname(os.path.abspath(__file__))


def _erro(e, status=500):
    print(f"[financeiro] {type(e).__name__}: {e}")
    return jsonify({'ok': False, 'error': 'Falha ao consultar os dados financeiros'}), status


def _meses():
    """?meses=2025-01,2025-02 → [(2025, 1), (2025, 2)] (no máximo 36)."""
    bruto = request.args.get('meses', '')
    pares = []
    for p in bruto.split(','):
        m = re.fullmatch(r'\s*(\d{4})-(\d{1,2})\s*', p)
        if m and 1 <= int(m.group(2)) <= 12:
            pares.append((int(m.group(1)), int(m.group(2))))
    pares = sorted(set(pares))
    if not pares or len(pares) > 36:
        raise ValueError('Informe de 1 a 36 meses (meses=AAAA-MM,...)')
    return pares


def _regime():
    return 'caixa' if request.args.get('regime') == 'caixa' else 'competencia'


def _sug():
    """Classificação sugerida pelo histórico do fornecedor: ligada por padrão; ?sug=0 mostra só o ERP."""
    return request.args.get('sug', '1') != '0'


# ── páginas ──
@bp.route('/')
def pagina_posicao():
    return send_from_directory(_PKG_DIR, 'posicao.html')


@bp.route('/receber')
def pagina_receber():
    return send_from_directory(_PKG_DIR, 'receber.html')


@bp.route('/dre')
def pagina_dre():
    return send_from_directory(_PKG_DIR, 'dre.html')


# ── APIs ──
@bp.route('/api/posicao')
def api_posicao():
    try:
        r = dados.posicao()
        r['vencidos_receber'] = dados.vencidos('S', 15)
        r['vencidos_pagar'] = dados.vencidos('E', 15)
        r['atualizado'] = dados.ultima_carga()
        return jsonify(r)
    except Exception as e:                                   # noqa: BLE001
        return _erro(e)


@bp.route('/api/receber')
def api_receber():
    try:
        r = dados.receber(request.args.get('filial') or None, request.args.get('vendedor') or None)
        r['atualizado'] = dados.ultima_carga()
        return jsonify(r)
    except (TypeError, ValueError) as e:
        return _erro(e, 400)
    except Exception as e:                                   # noqa: BLE001
        return _erro(e)


@bp.route('/api/receber/opcoes')
def api_receber_opcoes():
    try:
        return jsonify(dados.opcoes_receber())
    except Exception as e:                                   # noqa: BLE001
        return _erro(e)


@bp.route('/api/dre')
def api_dre():
    try:
        meses = _meses()
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    try:
        r = dados.montar_dre(meses, _regime(), _sug())
        r['atualizado'] = dados.ultima_carga()
        return jsonify(r)
    except Exception as e:                                   # noqa: BLE001
        return _erro(e)


@bp.route('/api/dre/detalhamento')
def api_dre_detalhamento():
    try:
        meses = _meses()
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    try:
        return jsonify(dados.dre_detalhe(meses, _regime(), request.args.get('linha') or None, _sug()))
    except Exception as e:                                   # noqa: BLE001
        return _erro(e)


@bp.route('/api/dre/lancamentos')
def api_dre_lancamentos():
    try:
        meses = _meses()
        linha = request.args.get('linha', '')
        cta = int(request.args.get('cta') or 0)
    except (TypeError, ValueError) as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    try:
        return jsonify(dados.dre_lancamentos(meses, _regime(), linha, cta, sug=_sug(),
                                              sugerido=request.args.get('sugerido') == '1'))
    except Exception as e:                                   # noqa: BLE001
        return _erro(e)


@bp.route('/api/dre/anos')
def api_dre_anos():
    try:
        return jsonify({'ok': True, 'anos': dados.anos_disponiveis(), 'hoje': dados.hoje().isoformat()})
    except Exception as e:                                   # noqa: BLE001
        return _erro(e)


@bp.route('/api/dre/sugestoes.csv')
def api_dre_sugestoes_csv():
    """Planilha (Excel, ;) dos pagamentos sem conta do período com a conta sugerida: para corrigir no ERP."""
    try:
        meses = _meses()
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    try:
        linhas = dados.sugestoes_planilha(meses, _regime())
    except Exception as e:                                   # noqa: BLE001
        return _erro(e)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=';')
    w.writerow(['Data', 'Origem', 'Fornecedor / pessoa', 'Histórico', 'Valor', 'Código sugerido', 'Conta sugerida',
                'Linha do DRE', 'Participação da linha no fornecedor', 'Lançamentos que embasam'])
    w.writerows(linhas)
    return Response('\ufeff' + buf.getvalue(), mimetype='text/csv',
                    headers={'Content-Disposition': 'attachment; filename=pagamentos_sem_conta.csv'})
