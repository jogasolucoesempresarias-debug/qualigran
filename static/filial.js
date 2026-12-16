'use strict';
/* Botões de filial — os MESMOS em todas as telas (16/12/2026, pedido da Qualigran: "botão de filial em todas as abas").
 *
 *   const ini = await Filial.montar({
 *     aoMudar: cods => {…},        // ['5'] · [] = todas
 *     multi: true,                 // deixa ligar mais de uma (padrão: uma por vez)
 *     esconder: ['#f_filial'],     // o filtro antigo da tela, que os botões substituem (some o campo com o rótulo)
 *     nota: Filial.DA_NOTA,        // o que "filial" quer dizer naquela tela
 *     inicial: ['5'],              // veio da URL: vale mais que a filial lembrada
 *     antes: '.filtros',           // onde entrar (padrão: logo abaixo do cabeçalho)
 *     lista: [{cod, nome}],        // padrão: filiais com venda (só admin/leitura; supervisor segue com o filtro dele)
 *   });                            // devolve a seleção inicial: a tela já carrega filtrada
 *   aoMudar devolvendo a promessa da carga trava os botões até a tela terminar: clicar rápido em duas filiais não
 *   deixa na tela a resposta atrasada da primeira.
 *   Filial.marcar(cods)            // a tela mudou o filtro por outro caminho (Limpar, clique na linha…)
 *
 * A filial escolhida fica lembrada ao trocar de aba do painel (sessionStorage; some ao sair do login).
 */
window.Filial = (() => {
  const CHAVE = 'joga:filial';
  let cfg = null, mapa = {}, sel = [], caixa = null;
  let varias = false;      // havia 2+ filiais lembradas e esta tela só aceita uma: não apaga a lembrança das outras telas
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const ler = () => { try { return (sessionStorage.getItem(CHAVE) || '').split(',').filter(Boolean); } catch (e) { return []; } };
  const guardar = a => { try { if (a.length) sessionStorage.setItem(CHAVE, a.join(',')); else sessionStorage.removeItem(CHAVE); } catch (e) { /* modo privado */ } };
  const json = async u => { const r = await fetch(u, { credentials: 'same-origin' }); if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); };

  const st = document.createElement('style');
  st.textContent = `.filial-barra{display:flex;align-items:center;gap:8px 12px;flex-wrap:wrap;background:var(--surface);border:1px solid var(--border);border-radius:11px;padding:10px 16px;margin-bottom:14px}
  .filial-barra .fb-rot{font-size:.68rem;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--text-dim)}
  .filial-barra .fb-bts{display:flex;gap:6px;flex-wrap:wrap}
  .filial-barra button{padding:7px 14px;background:var(--surface2);border:1px solid var(--border);color:var(--text);font:inherit;font-size:.8rem;font-weight:600;border-radius:999px;cursor:pointer;transition:all .15s}
  .filial-barra button:hover{border-color:var(--accent);color:var(--accent)}
  .filial-barra button.on{background:rgba(var(--accent-rgb),.15);border-color:var(--accent);color:var(--accent)}
  .filial-barra .fb-nota{font-size:.72rem;color:var(--text-dim);margin-left:auto}
  .filial-barra.fb-espera button{pointer-events:none;opacity:.55}
  .filial-oculto{display:none!important}`;
  document.head.appendChild(st);

  function desenhar() {
    if (!caixa) return;
    const cods = Object.keys(mapa).sort((a, b) => mapa[a].localeCompare(mapa[b], 'pt-BR'));
    const fora = sel.some(c => !mapa[c]);          // ex.: "(Sem time)" do Gerencial: nenhum botão aceso
    caixa.querySelector('.fb-bts').innerHTML =
      `<button type="button" data-c="" class="${sel.length || fora ? '' : 'on'}">Todas</button>` +
      cods.map(c => `<button type="button" data-c="${esc(c)}" class="${sel.includes(c) ? 'on' : ''}">${esc(mapa[c])}</button>`).join('');
  }

  function marcar(cods) {
    if (!caixa) return;
    sel = (cods || []).map(String).filter(Boolean);
    if (sel.length) varias = false;
    if (!varias && sel.every(c => mapa[c])) guardar(sel);
    desenhar();
  }

  async function montar(c) {
    cfg = c;
    try {
      if (c.lista) c.lista.forEach(f => { mapa[String(f.cod)] = f.nome; });
      else {
        const me = await json('/api/me');
        if (me.role !== 'admin' && me.role !== 'viewer') return (c.inicial || []);
        const m = (await json('/api/_internal/supervisores-map')).supervisores || {};
        Object.entries(m).forEach(([k, v]) => { mapa[k] = v.nome || ('Filial ' + k); });
      }
    } catch (e) { return (c.inicial || []); }       // sem a lista: a tela segue com o filtro antigo
    if (Object.keys(mapa).length < 2) return (c.inicial || []);

    (c.esconder || []).forEach(s => document.querySelectorAll(s).forEach(el => {
      // some o campo inteiro (rótulo junto) quando ele mora sozinho numa caixinha de filtro
      const cx = el.closest('.ff') || (el.parentElement && el.parentElement.querySelector(':scope > label') && el.parentElement.children.length <= 3 ? el.parentElement : el);
      cx.classList.add('filial-oculto');
    }));
    caixa = document.createElement('div');
    caixa.className = 'filial-barra';
    caixa.innerHTML = `<span class="fb-rot">Filial</span><div class="fb-bts"></div>${c.nota ? `<span class="fb-nota">${esc(c.nota)}</span>` : ''}`;
    const ref = c.antes && document.querySelector(c.antes), topo = document.querySelector('.top-bar');
    if (ref) ref.before(caixa); else if (topo) topo.after(caixa);
    caixa.addEventListener('click', e => {
      const b = e.target.closest('button[data-c]');
      if (!b) return;
      const cod = b.dataset.c, tem = sel.includes(cod);
      const novo = !cod ? [] : cfg.multi ? (tem ? sel.filter(x => x !== cod) : [...sel, cod]) : (tem ? [] : [cod]);
      if (novo.join() === sel.join()) return;
      varias = false;
      marcar(novo);
      caixa.classList.add('fb-espera');
      const solta = () => caixa.classList.remove('fb-espera');
      setTimeout(solta, 30000);                     // rede caiu no meio: não deixa travado
      Promise.resolve(cfg.aoMudar(sel.slice())).then(solta, solta);
    });

    // 1º o que veio da URL; tela aberta por um link com outro filtro (ex.: um vendedor) não herda a filial lembrada
    let ini = c.inicial && c.inicial.length ? c.inicial.map(String) : (location.search ? [] : ler().filter(x => mapa[x]));
    if (!cfg.multi && ini.length > 1) { ini = []; varias = true; }
    sel = ini;
    if (c.inicial && c.inicial.length) marcar(ini); else desenhar();
    return ini.slice();
  }

  return {
    montar, marcar,
    atual: () => sel.slice(),
    ativo: () => !!caixa,
    nome: c => mapa[String(c)] || String(c),
    DA_NOTA: 'Filial que emitiu a nota',
    DO_DONO: 'Filial do vendedor dono do cliente',
    DO_VENDEDOR: 'Filial principal do vendedor',
  };
})();
