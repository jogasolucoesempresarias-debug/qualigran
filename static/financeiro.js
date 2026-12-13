'use strict';
/* Financeiro (Qualigran): utilitários comuns das telas. */
const FIN = (() => {
  const z = v => (Math.abs(v) < 0.005 ? 0 : v);           // sem "-R$ 0" nem "-0,0%"
  const brl = v => (v == null || isNaN(v)) ? '—'
    : z(Math.round(Number(v))).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL', minimumFractionDigits: 0, maximumFractionDigits: 0 });
  const brl2 = v => (v == null || isNaN(v)) ? '—'
    : Number(v).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL', minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const curto = v => {
    if (v == null || isNaN(v)) return '—';
    const a = Math.abs(v), s = v < 0 ? '−' : '';
    if (a >= 1e6) return s + 'R$ ' + (a / 1e6).toLocaleString('pt-BR', { maximumFractionDigits: 2 }) + ' mi';
    if (a >= 1e3) return s + 'R$ ' + (a / 1e3).toLocaleString('pt-BR', { maximumFractionDigits: 0 }) + ' mil';
    return s + 'R$ ' + a.toLocaleString('pt-BR', { maximumFractionDigits: 0 });
  };
  const pct = (v, casas = 1) => (v == null || isNaN(v)) ? '—'
    : z(Number((v * 100).toFixed(casas))).toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas }) + '%';
  const num = v => (v == null || isNaN(v)) ? '—' : Number(v).toLocaleString('pt-BR', { maximumFractionDigits: 0 });
  const data = iso => {
    if (!iso) return '—';
    const [a, m, d] = iso.slice(0, 10).split('-');
    return `${d}/${m}/${a}`;
  };
  const dataCurta = iso => { if (!iso) return '—'; const [, m, d] = iso.slice(0, 10).split('-'); return `${d}/${m}`; };
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const cor = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();

  async function api(url) {
    const r = await fetch(url, { credentials: 'same-origin' });
    if (r.status === 401) { location.href = '/login'; throw new Error('Sessão expirada'); }
    const j = await r.json().catch(() => ({ ok: false, error: `HTTP ${r.status}` }));
    if (!j.ok) throw new Error(j.error || 'Falha ao carregar');
    return j;
  }

  function atualizado(iso) {
    const el = document.getElementById('userInfo');
    if (!el || !iso) return;
    const d = new Date(iso);
    el.textContent = 'Dados do ERP atualizados em ' + d.toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
  }

  // WhatsApp/ligar a partir do telefone do cadastro (só dígitos; DDI 55 quando falta)
  function zap(fone) {
    const d = String(fone || '').replace(/\D/g, '');
    if (d.length < 10) return '';
    return 'https://wa.me/' + (d.length <= 11 ? '55' + d : d);
  }

  const graficos = {};
  function grafico(id, cfg) {
    if (graficos[id]) graficos[id].destroy();
    const el = document.getElementById(id);
    if (!el || typeof Chart === 'undefined') return null;
    graficos[id] = new Chart(el, cfg);
    return graficos[id];
  }

  return { brl, brl2, curto, pct, num, data, dataCurta, esc, cor, api, atualizado, zap, grafico };
})();
