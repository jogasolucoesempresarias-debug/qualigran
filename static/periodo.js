/* Seletor de período — o MESMO em todas as telas (Dashboard, Vendedores, Cockpit…).
 *
 *   Periodo.montar(elemento, {chave: 'dashboard', padrao: 'mes_atual', opcoes: [...], aoMudar: fn})
 *   Periodo.valor(chave)  → token aceito pela API (?periodo=): mes_atual, 12m, ytd, range:AAAA-MM-DD:AAAA-MM-DD…
 *   Periodo.rotulo(chave) → texto curto para títulos ("mês atual", "últimos 12 meses", "01/03/26 a 31/05/26")
 *
 * A escolha fica no navegador por tela (localStorage; sem ele, vale o padrão).
 */
(function () {
  const OPCOES = {
    mes_atual: 'Mês atual', mes_anterior: 'Mês anterior', '3m': 'Últimos 3 meses', '6m': 'Últimos 6 meses',
    ytd: 'Ano atual', '12m': 'Últimos 12 meses', ano_anterior: 'Ano anterior', '24m': 'Últimos 24 meses',
    mes: 'Escolher mês…', custom: 'Personalizado…',
  };
  const MES_CURTO = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];
  const pad = n => String(n).padStart(2, '0');
  const isoHoje = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
  // Mês escolhido no calendário → range do dia 1 ao último dia (o mês corrente vai só até hoje).
  function rangeDoMes(am) {
    const [y, m] = am.split('-').map(Number);
    let fim = `${y}-${pad(m)}-${pad(new Date(y, m, 0).getDate())}`;
    const hoje = isoHoje();
    if (hoje.slice(0, 7) === am && fim > hoje) fim = hoje;
    return `range:${am}-01:${fim}`;
  }
  // "range:2026-11-01:2026-11-30" (ou o mês corrente até hoje) → "2026-11"; outro range → null
  function mesDoRange(v) {
    const m = /^range:(\d{4}-\d{2})-01:(\d{4}-\d{2}-\d{2})$/.exec(v || '');
    if (!m || m[2].slice(0, 7) !== m[1]) return null;
    return rangeDoMes(m[1]) === v ? m[1] : null;
  }
  const ROT_CURTO = {
    mes_atual: 'mês atual', mes_anterior: 'mês anterior', '3m': 'últimos 3 meses', '6m': 'últimos 6 meses',
    ytd: 'ano atual', '12m': 'últimos 12 meses', ano_anterior: 'ano anterior', '24m': 'últimos 24 meses',
  };
  const estado = {};
  const ler = (k, d) => { try { return localStorage.getItem('joga:periodo:' + k) || d; } catch (e) { return d; } };
  const gravar = (k, v) => { try { localStorage.setItem('joga:periodo:' + k, v); } catch (e) { /* sem storage: só a sessão */ } };
  const br = iso => iso ? iso.slice(8, 10) + '/' + iso.slice(5, 7) + '/' + iso.slice(2, 4) : '';

  function montar(el, cfg) {
    if (!el) return;
    const chave = cfg.chave, padrao = cfg.padrao || '12m';
    let opcoes = (cfg.opcoes || Object.keys(OPCOES)).slice();
    // quem aceita "Personalizado" ganha também o calendário de mês (13/12/2026, "filtrar mês fica mais fácil")
    if (opcoes.includes('custom') && !opcoes.includes('mes')) opcoes.splice(opcoes.indexOf('custom'), 0, 'mes');
    let v = ler(chave, padrao);
    if (!v.startsWith('range:') && !opcoes.includes(v)) v = padrao;
    estado[chave] = v;
    const ini = v.startsWith('range:') ? v.split(':')[1] : '', fim = v.startsWith('range:') ? v.split(':')[2] : '';
    const mesSel = opcoes.includes('mes') ? mesDoRange(v) : null;
    const opAtual = mesSel ? 'mes' : (v.startsWith('range:') ? 'custom' : v);
    el.classList.add('periodo-sel');
    el.innerHTML = `<label>${cfg.titulo || 'Período'}</label>
      <select>${opcoes.map(o => `<option value="${o}" ${opAtual === o ? 'selected' : ''}>${OPCOES[o] || o}</option>`).join('')}</select>
      <span class="periodo-mes" ${mesSel ? '' : 'hidden'}><button type="button" data-passo="-1" title="Mês anterior">‹</button><input type="month" value="${mesSel || isoHoje().slice(0, 7)}" max="${isoHoje().slice(0, 7)}"><button type="button" data-passo="1" title="Próximo mês">›</button></span>
      <span class="periodo-datas" ${opAtual === 'custom' ? '' : 'hidden'}><input type="date" value="${ini}"> a <input type="date" value="${fim}"></span>`;
    const sel = el.querySelector('select'), datas = el.querySelector('.periodo-datas'), mesBox = el.querySelector('.periodo-mes');
    const [di, df] = datas.querySelectorAll('input');
    const im = mesBox.querySelector('input');
    const aplicar = nv => {
      if (nv === estado[chave]) return;
      estado[chave] = nv; gravar(chave, nv);
      if (cfg.aoMudar) cfg.aoMudar(nv);
    };
    sel.onchange = () => {
      datas.hidden = sel.value !== 'custom';
      mesBox.hidden = sel.value !== 'mes';
      if (sel.value === 'custom') {
        if (di.value && df.value) aplicar(`range:${di.value}:${df.value}`); else di.focus();
      } else if (sel.value === 'mes') {
        if (im.value) aplicar(rangeDoMes(im.value));
      } else aplicar(sel.value);
    };
    im.onchange = () => { if (im.value) aplicar(rangeDoMes(im.value)); };
    mesBox.querySelectorAll('button').forEach(b => b.onclick = () => {
      const [y, m] = (im.value || isoHoje().slice(0, 7)).split('-').map(Number);
      const d = new Date(y, m - 1 + Number(b.dataset.passo), 1);
      const am = `${d.getFullYear()}-${pad(d.getMonth() + 1)}`;
      if (am > isoHoje().slice(0, 7)) return;
      im.value = am; aplicar(rangeDoMes(am));
    });
    const datasOk = () => { if (di.value && df.value && di.value <= df.value) aplicar(`range:${di.value}:${df.value}`); };
    di.onchange = datasOk; df.onchange = datasOk;
  }

  window.Periodo = {
    montar,
    valor: chave => estado[chave] || ler(chave, '12m'),
    rotulo: chave => {
      const v = estado[chave] || '';
      const mes = mesDoRange(v);
      if (mes) return `${MES_CURTO[Number(mes.slice(5, 7)) - 1]}/${mes.slice(2, 4)}`;
      if (v.startsWith('range:')) { const [, a, b] = v.split(':'); return `${br(a)} a ${br(b)}`; }
      return ROT_CURTO[v] || v;
    },
  };

  // estilo mínimo, nos tokens do tema (vale em qualquer tela)
  const st = document.createElement('style');
  st.textContent = `.periodo-sel{display:inline-flex;align-items:center;gap:8px;flex-wrap:wrap}
  .periodo-sel label{font-size:.68rem;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--text-dim)}
  .periodo-sel select,.periodo-sel input{background:var(--surface2);color:var(--text);border:1px solid var(--border);border-radius:8px;padding:7px 9px;font:inherit;font-size:.84rem}
  .periodo-sel .periodo-datas{display:inline-flex;align-items:center;gap:6px;color:var(--text-dim);font-size:.8rem}
  .periodo-sel .periodo-datas[hidden],.periodo-sel .periodo-mes[hidden]{display:none}
  .periodo-sel .periodo-mes{display:inline-flex;align-items:center;gap:4px}
  .periodo-sel .periodo-mes button{background:var(--surface2);color:var(--text);border:1px solid var(--border);border-radius:8px;padding:6px 11px;font:inherit;font-size:.95rem;cursor:pointer;line-height:1}
  .periodo-sel .periodo-mes button:hover{border-color:var(--accent);color:var(--accent)}`;
  document.head.appendChild(st);
})();
