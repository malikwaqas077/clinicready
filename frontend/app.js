import {begin, open, state} from './store.js';
import {h, toast} from './util.js';
import * as pages from './pages.js';
const NAV = [['overview', 'Overview'], ['releases', 'Releases'], ['monitor', 'Monitoring'], ['devices', 'Devices'], ['transfers', 'Transfers'], ['incidents', 'Incidents'], ['assurance', 'Assurance']];
const main = document.getElementById('main'), nav = document.getElementById('nav');
let shown = null;
function draw() {
  if (!state.view) return;
  const [page, id] = (location.hash.slice(1) || 'overview').split('/'), known = page === 'site' || NAV.some(n => n[0] === page) ? page : 'overview';
  const moved = shown !== location.hash, y = scrollY, label = document.activeElement?.getAttribute?.('aria-label') ?? document.activeElement?.textContent;
  nav.replaceChildren(...NAV.map(([k, t]) => h('a', {href: '#' + k, 'aria-current': k === known || (k === 'overview' && known === 'site') ? 'page' : null}, t)));
  main.replaceChildren(...[pages[known](id)].flat(9).filter(Boolean));
  if (moved) { if (shown !== null) { main.focus({preventScroll: true}); scrollTo(0, 0); } }
  else { scrollTo(0, y); [...main.querySelectorAll('button')].find(b => (b.getAttribute('aria-label') ?? b.textContent) === label)?.focus({preventScroll: true}); }
  shown = location.hash;
}
state.listeners.push(draw);
addEventListener('hashchange', draw);
const who = document.getElementById('who');
try { who.value = localStorage.getItem('clinicready-who') || 'Visitor'; } catch { who.value = 'Visitor'; }
who.addEventListener('change', () => { try { localStorage.setItem('clinicready-who', who.value); } catch { /* not saved */ } });
const restart = kind => async () => { try { await begin(kind); location.hash = 'overview'; scrollTo(0, 0); toast(kind === 'sample' ? 'Sample programme restored.' : 'Blank programme. Nothing is signed or installed.'); } catch (e) { toast(e.message); } };
document.getElementById('again').onclick = restart('sample');
document.getElementById('blank').onclick = restart('blank');
open().catch(e => main.replaceChildren(h('p', e.message)));
