import {h, s} from './util.js';
// Share of assessments in five bands: what training saw against what this clinic sends.
export function bands(sig) {
  const pct = a => { const t = a.reduce((x, y) => x + y, 0) || 1; return a.map(v => v / t); };
  const e = pct(sig.expected), o = pct(sig.seen), W = 330, H = 130, top = Math.max(.4, ...e, ...o), y = v => H - v / top * (H - 18);
  const names = sig.key === 'score' ? ['0 to 0.2', '0.2 to 0.4', '0.4 to 0.6', '0.6 to 0.8', '0.8 to 1'] : ['Lowest', 'Low', 'Middle', 'High', 'Highest'];
  const bar = (x, v, fill, text) => { const b = s('rect', {x, y: y(v), width: 22, height: Math.max(1, H - y(v)), rx: 3, fill}); b.append(s('title')); b.lastChild.textContent = text; return b; };
  const label = (x, yy, t, a = 'middle') => { const k = s('text', {x, y: yy, 'text-anchor': a}); k.textContent = t; return k; };
  const f = v => Math.round(v * 100) + '%';
  return h('figure', {style: 'margin:0'}, s('svg', {viewBox: `0 0 ${W} ${H + 22}`, width: '100%', role: 'img', 'aria-label': `${sig.name}. ` + names.map((n, i) => `${n}: expected ${f(e[i])}, seen ${f(o[i])}`).join('; ')},
    s('line', {x1: 0, x2: W, y1: H, y2: H, stroke: 'var(--line)'}),
    names.map((n, i) => [bar(i * 66 + 9, e[i], 'var(--s2)', `${n}: expected ${f(e[i])}`), bar(i * 66 + 33, o[i], 'var(--s1)', `${n}: seen ${f(o[i])}`), o[i] === Math.max(...o) && label(i * 66 + 44, y(o[i]) - 4, f(o[i])), label(i * 66 + 32, H + 16, n)])));
}
export const key = () => h('div.key', h('span', h('i', {style: 'background:var(--s2)'}), 'Training'), h('span', h('i', {style: 'background:var(--s1)'}), 'This clinic'));
