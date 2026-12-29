import {toast} from './util.js';
const KEY = 'clinicready-workspace';
export const state = {id: null, view: null, listeners: []};
export const who = () => document.getElementById('who').value.trim() || 'Visitor';
const get = k => { try { return localStorage.getItem(k); } catch { return null; } };
const put = (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode: the workspace lasts for this page */ } };

async function call(path, options = {}) {
  let r;
  try { r = await fetch('api/' + path, {...options, headers: {'X-Workspace': state.id ?? '', ...options.headers}}); }
  catch { throw new Error('The server could not be reached. Check your connection and try again.'); }
  if (!r.ok) {
    let d; try { d = (await r.json()).detail; } catch { d = null; }
    const e = new Error(Array.isArray(d) ? d.map(x => `${x.loc.at(-1)}: ${x.msg}`).join('. ') : d ?? 'Something went wrong on the server.');
    e.status = r.status; throw e;
  }
  return r;
}
const changed = v => { state.view = v; state.listeners.forEach(f => f()); };
export async function begin(kind) {
  const r = await (await call('workspaces', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({kind})})).json();
  state.id = r.id; put(KEY, r.id); changed(r.view);
}
export async function open() {
  state.id = get(KEY);
  if (state.id) try { return changed(await (await call('view')).json()); } catch (e) { if (![400, 404].includes(e.status)) throw e; }
  return begin('sample');
}
// Runs an action, redraws, and says what happened. Returns undefined when refused.
export async function act(path, body = {}, said) {
  try {
    const r = await (await call(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({who: who(), ...body})})).json();
    changed(r.view); if (said) toast(typeof said === 'function' ? said(r.result) : said);
    return r.result ?? true;
  } catch (e) { toast(e.message); }
}
export async function upload(site, file) {
  const f = new FormData(); f.append('file', file);
  try {
    const r = await (await call(`sites/${site}/transfers?who=${encodeURIComponent(who())}`, {method: 'POST', body: f})).json();
    changed(r.view); return r.result;
  } catch (e) { toast(e.message); }
}
export const fetchFile = async path => (await call(path)).blob();
export async function save(path, name) {
  try {
    const url = URL.createObjectURL(await fetchFile(path)), a = document.createElement('a');
    a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 5000);
  } catch (e) { toast(e.message); }
}
