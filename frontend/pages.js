import {ask, h, table, tag, toast, when} from './util.js';
import {act, fetchFile, save, state, upload, who} from './store.js';
import {bands, key} from './charts.js';
import {guide} from './guide.js';
const V = () => state.view, siteName = id => V().sites.find(s => s.id === id)?.name ?? 'All sites';
const link = s => h('a', {href: `#site/${s.id}`}, s.name);
const stateTag = s => s.watch && !s.watch.ok ? tag('Outside range', 'bad') : s.condition === 'offline' ? tag('Offline', 'warn') : s.running ? tag('Live', 'good') : tag('Preparing');
const day = () => h('button', {onclick: () => act('clinic-day', {}, () => `Clinic day ${V().day} done. 20 assessments at each live site.`)}, 'Run a clinic day');
const pTag = i => tag(i.priority, i.priority === 'P1' ? 'bad' : i.priority === 'P2' ? 'warn' : '');
const title = (t, lead, ...x) => [h('div.row.between', h('h1', t), h('div.row', x)), h('p.lead', lead)];

export function overview() {
  const v = V(), live = v.sites.filter(s => s.running), bad = v.devices.filter(d => d.faults.length), inc = v.incidents.filter(i => i.state !== 'resolved');
  const groups = [...new Set(v.sites[0].readiness.checks.map(c => c.group))];
  const todo = [
    v.rollout?.state === 'held' && [tag('On hold', 'bad'), h('a', {href: '#releases'}, `Rollout of ${v.rollout.version}: ${v.rollout.hold}`)],
    ...inc.map(i => [pTag(i), h('a', {href: '#incidents'}, `${i.title} (${siteName(i.site)})`)]),
    ...bad.map(d => [tag('Device', 'warn'), h('a', {href: '#devices'}, `${d.asset_tag}, ${siteName(d.site)}: ${d.faults[0]}`)]),
  ].filter(Boolean);
  return [
    ...title('Ten clinics, one view', 'What is live, what is ready, and what needs a person today.', day()),
    h('dl.stats', [['Sites live', `${live.length} of ${v.sites.length}`], ['Ready to install', v.sites.filter(s => s.readiness.ready && !s.running).length], ['Open incidents', inc.length], ['Devices in policy', `${v.devices.length - bad.length} of ${v.devices.length}`], ['Clinic days run', v.day]].map(([a, b]) => h('div', h('dt', a), h('dd', b)))),
    h('div.two', h('section.card', h('h2', 'Sites'), table('Sites', ['Site', 'Status', 'Running', ...groups], v.sites.map(s => [
      [link(s), h('div.small.soft', s.nation)], stateTag(s), s.running ?? 'None',
      ...groups.map(g => { const c = s.readiness.checks.filter(c => c.group === g), n = c.filter(c => c.done).length; return h('div', {title: c.map(c => `${c.done ? 'Done' : 'To do'}: ${c.title}`).join('\n')}, h('div.dots', {'aria-hidden': 'true'}, c.map(c => h('i' + (c.done ? '.on' : '')))), h('span.small.soft', `${n} of ${c.length}`)); }),
    ]))), h('div', guide(), h('section.card', h('h2', 'Needs attention'), todo.length ? h('ul.plain', todo.slice(0, 7).map(t => h('li.row', t))) : h('p.soft', 'Nothing is waiting.'), todo.length > 7 && h('p.small.soft', `And ${todo.length - 7} more.`)))),
  ];
}

export async function addDevice(site) {
  const f = await ask('Add a device', [
    {name: 'site', label: 'Site', options: V().sites.map(s => [s.id, s.name]), value: site},
    {name: 'json', label: 'Report from the device', type: 'area', help: 'Paste the line printed by the check script, or edit this example.',
      value: '{"asset_tag":"CR-900","form":"laptop","os":"Windows","os_version":"10.0.26100","encrypted":true,"screen_lock":true,"managed":false}'}], 'Add device',
  'The scripts only read settings. They change and send nothing.');
  if (!f) return;
  let d; try { d = JSON.parse(f.json); if (!d || typeof d !== 'object' || Array.isArray(d)) throw 0; } catch { return toast('That is not valid JSON. Copy the whole line, including both curly brackets.'); }
  delete d.who;
  if (await act(`sites/${f.site}/devices`, d)) { const x = V().devices.find(x => x.asset_tag === String(d.asset_tag).trim().toUpperCase()); toast(x?.faults.length ? `Added with faults: ${x.faults.join('; ')}` : 'Added. The device is in policy.'); }
}
const deviceRows = list => table('Devices', ['Asset tag', 'Site', 'Type', 'System', 'Last seen', 'Policy'], list.map(d => [d.asset_tag, siteName(d.site), d.form, `${d.os} ${d.os_version}`, when(d.seen),
  d.faults.length ? [d.faults.map(f => h('div', tag(f, 'warn'))), h('button.quiet.small', {style: 'margin-top:6px', 'aria-label': `Fix ${d.asset_tag}`, onclick: () => act(`devices/${d.asset_tag}/fix`, {}, `${d.asset_tag} is back in policy (simulated).`)}, 'Fix')] : tag('In policy', 'good')]));

async function install(id) {
  await act(`sites/${id}/install`, {}, r => r.installed ? `Installed at ${siteName(id)}.` : `Not ready. Still to do: ${r.missing.slice(0, 3).join('; ')}${r.missing.length > 3 ? ` and ${r.missing.length - 3} more` : ''}`);
}
export function site(id) {
  const s = V().sites.find(x => x.id === id); if (!s) return [h('h1', 'That site does not exist')];
  const r = V().rollout, t = s.install_test;
  const sign = async c => { const f = await ask(c.title, [{name: 'note', label: 'Evidence', help: c.evidence, min: 5}, {name: 'who', label: `Signed by (${c.owner})`, value: who(), min: 2, max: 60}], 'Sign'); if (f) act(`sites/${id}/checks/${c.id}`, f, 'Signed and added to the history.'); };
  const drill = (c, text) => h('button.quiet.small', {onclick: () => act(`sites/${id}/condition`, {condition: c}, c === 'normal' ? 'Fixed. Monitoring starts a fresh window.' : 'Drill set. Now run a clinic day.')}, text);
  return [
    ...title(s.name, `${s.nation}. ${s.note}`, stateTag(s), h('button.quiet', {onclick: async () => {
      try { const url = URL.createObjectURL(new Blob([await fetchFile(`sites/${id}/playbook`)], {type: 'text/html'})), a = document.createElement('a'); a.href = url; a.download = `${s.name.toLowerCase().replaceAll(' ', '-')}-playbook.html`; a.click(); setTimeout(() => URL.revokeObjectURL(url), 5000); } catch (e) { toast(e.message); }
    }}, 'Download playbook')),
    h('div.two', h('section.card', h('div.row.between', h('h2', `Readiness for ${s.planned}`), h('span', `${s.readiness.done} of ${s.readiness.total}`)), h('div.bar', h('i', {style: `width:${s.readiness.done / s.readiness.total * 100}%`})),
      h('ul.plain', s.readiness.checks.map(c => h('li', h('div.row.between', h('div', {style: 'flex:1 1 260px'}, h('b', c.title), h('div.small.soft', `${c.group}. ${c.owner}.`), h('div.small', c.auto || c.done ? c.note : `Evidence needed: ${c.evidence.toLowerCase()}`), c.by && h('div.small.soft', `Signed by ${c.by}, ${when(c.at)}`)),
        h('div.row', c.done ? tag('Done', 'good') : tag('To do'),
          c.id === 'install' ? h('button.quiet.small', {onclick: () => act(`sites/${id}/install-test`, {}, () => V().sites.find(x => x.id === id).install_test.ok ? 'Package checks passed.' : 'Package refused. Do not install it.')}, 'Run test')
            : c.auto ? h('a.small', {href: `#${c.id === 'devices' ? 'devices' : 'transfers'}`}, 'Open') : c.done ? h('button.quiet.small', {'aria-label': `Reopen: ${c.title}`, onclick: () => act(`sites/${id}/checks/${c.id}/reopen`)}, 'Reopen') : h('button.quiet.small', {'aria-label': `Sign: ${c.title}`, onclick: () => sign(c)}, 'Sign'))))))),
    h('div', h('section.card', h('h2', 'Release'), h('p', `Running ${s.running ?? 'nothing yet'}. Return point: ${s.previous ?? 'paper procedure'}.`),
      t && h('ul.plain', t.rows.map(c => h('li.row', tag(c.ok ? 'Pass' : 'Fail', c.ok ? 'good' : 'bad'), h('span', c.name, h('div.small.soft', c.detail))))),
      h('div.row', r && h('button', {onclick: () => install(id)}, `Install ${r.version}`), s.running && h('button.quiet', {onclick: () => act(`sites/${id}/rollback`, {}, 'Rolled back.')}, 'Roll back'), !r && h('a', {href: '#releases'}, 'Open a rollout to install'))),
    h('section.card', h('h2', 'Drills'), h('p.soft.small', 'Break something on purpose, run a clinic day, then fix it.'), h('div.row', s.condition === 'normal' ? [drill('sensor', 'Tablet update changes pen pressure'), drill('offline', 'Lose the network')] : [tag(s.condition === 'sensor' ? 'Pen pressure changed' : 'Network down', 'warn'), drill('normal', 'Fix it')])),
    h('section.card', h('h2', 'Clinic days'), table('Clinic days', ['Day', 'Release', 'People', 'Mean score', ''], s.days.slice(-6).reverse().map(d => [d.day, d.version, d.people || `${d.waiting ? `${d.waiting} held` : 'Sent later'}`, d.mean?.toFixed(2) ?? '', d.ok ? tag('In range', 'good') : tag(d.people ? 'Outside' : 'Offline', d.people ? 'bad' : 'warn')]))))),
    h('section.card', h('div.row.between', h('h2', 'Devices here'), h('button.quiet.small', {onclick: () => addDevice(id)}, 'Add a device')), deviceRows(V().devices.filter(d => d.site === id))),
  ];
}

export function releases() {
  const v = V(), r = v.rollout;
  const start = async version => { const f = await ask(`Roll out ${version}`, [{name: 'pilot', label: 'Pilot site', options: v.sites.filter(s => s.running !== version).map(s => [s.id, s.name])}, {name: 'reason', label: 'Reason', optional: true}, {name: 'approver', label: 'Approved by', help: 'Must be someone other than you.', min: 2, max: 60}], 'Open rollout'); if (f) act('rollouts', {version, ...f}, 'Rollout opened. Only the pilot can install for now.'); };
  const stages = ['Prepare pilot', 'Pilot running', 'Expand', 'Complete'], at = !r ? -1 : r.state === 'expanding' ? 2 : r.sites.length ? 1 : 0;
  return [
    ...title('Releases', 'One change at a time. A pilot site first, then the rest once it has run two clean clinic days.', day()),
    r && h('section.card', h('div.row.between', h('h2', `${r.id}: rolling out ${r.version}`), r.state === 'held' ? tag('On hold', 'bad') : tag(r.state === 'pilot' ? 'Pilot' : 'Expanding', 'good')),
      h('ol.stage', stages.map((x, i) => h('li' + (i <= at ? '.on' : ''), {'aria-current': i === at ? 'step' : null}, x))),
      h('p', r.state === 'held' ? `Stopped automatically: ${r.hold}. Roll back the affected site.` : r.state === 'pilot' ? `Pilot: ${siteName(r.pilot)}. Clean days in a row: ${r.clean_days} of ${v.pilot_days_needed}.` : `Installed at ${r.sites.map(siteName).join(', ')}.`),
      h('p.soft.small', `Requested by ${r.by}, approved by ${r.approver}, ${when(r.at)}.`),
      h('div.row', r.sites.length === 0 && [h('button', {onclick: () => install(r.pilot)}, `Install at ${siteName(r.pilot)}`), h('a', {href: `#site/${r.pilot}`}, 'Open readiness')],
        r.state === 'pilot' && r.sites.length > 0 && h('button', {onclick: () => act('rollouts/expand', {}, 'Pilot accepted. Other sites can install.')}, 'Accept pilot'),
        r.state === 'expanding' && h('button', {onclick: () => act('rollouts/close', {}, 'Rollout closed.')}, 'Close rollout'),
        r.sites.map(s => h('button.quiet', {onclick: () => act(`sites/${s}/rollback`, {}, `${siteName(s)} rolled back.`)}, `Roll back ${siteName(s)}`))),
      r.state === 'expanding' && table('Sites to install', ['Site', 'Readiness', ''], v.sites.filter(s => s.running !== r.version).map(s => [link(s), s.planned === r.version ? `${s.readiness.done} of ${s.readiness.total}` : `On ${s.running ?? 'no release'}`, h('button.quiet.small', {'aria-label': `Install at ${s.name}`, onclick: () => install(s.id)}, 'Install')]))),
    h('div.grid', v.releases.map(x => h('section.card', h('div.row.between', h('h2', x.version), v.tampered === x.version ? tag('Altered (drill)', 'bad') : tag('Signed', 'good')), h('p', x.note),
      h('dl.stats', [['AUC, held-out', x.metrics.auc.toFixed(2)], ['Sensitivity', Math.round(x.metrics.sensitivity * 100) + '%'], ['Specificity', Math.round(x.metrics.specificity * 100) + '%']].map(([a, b]) => h('div', h('dt', a), h('dd', b)))),
      h('p.small.soft', `As published by the model team on ${x.metrics.people} held-out people. AUC 95% interval ${x.metrics.auc_interval.map(n => n.toFixed(2)).join(' to ')}. ${x.inputs} inputs. SHA-256 ${x.sha256.slice(0, 12)}.`),
      h('div.row', h('button.quiet.small', {disabled: !!r, onclick: () => start(x.version)}, 'Roll out'), h('button.quiet.small', {onclick: () => act('tamper', {version: x.version, on: v.tampered !== x.version}, v.tampered === x.version ? 'Package restored.' : 'Package altered in transit. Run an install test at a site that plans it.')}, v.tampered === x.version ? 'Restore package' : 'Drill: alter package'))))),
    h('section.card', h('h2', 'Past rollouts'), table('Past rollouts', ['Change', 'Release', 'Pilot', 'State', 'Approved by'], v.rollouts.map(x => [x.id, x.version, siteName(x.pilot), x.state, x.approver]))),
  ];
}

export function monitor() {
  const live = V().sites.filter(s => s.running);
  return [
    ...title('Monitoring', 'Each chart compares the last 40 people at a clinic with the people the model was trained on.', day()), key(), h('p'),
    live.length ? live.map(s => h('section.card', h('div.row.between', h('h2', link(s)), h('div.row', tag(s.running), stateTag(s))),
      s.watch.signals.length ? h('div.grid.four', s.watch.signals.map(x => h('div', h('div.row.between', h('h3', x.name), h('span.small', x.ok ? '' : tag('Outside range', 'bad'), ` Shift ${x.psi.toFixed(2)}`)), bands(x)))) : h('p.soft', `${s.watch.n} people so far. Monitoring needs 20.`))) : h('p', 'No site is live yet. Install a release, then run a clinic day.'),
    h('p.small.soft', `Shift is the population stability index. The limit is ${V().stop}. It sits above 99% of windows from sound releases when held-out people were resampled, and below the faulty release. It is set for this demo and would need setting again for a real tool.`),
  ];
}

export function devices() {
  const v = V(), p = v.policy;
  return [
    ...title('Devices', 'Every tablet, laptop and wearable hub, checked against one policy.', h('button', {onclick: () => addDevice()}, 'Add a device'), h('button.quiet', {onclick: () => save('assets.csv', 'asset-register.csv')}, 'Download register')),
    h('section.card', deviceRows([...v.devices].sort((a, b) => b.faults.length - a.faults.length))),
    h('div.grid', h('section.card', h('h2', 'Check a real device'), h('p', 'Run the script for your system. It prints one line of JSON. Paste it into "Add a device".'),
      h('div.row', h('button.quiet', {onclick: () => save('agents/endpoint-check.ps1', 'endpoint-check.ps1')}, 'Windows (PowerShell)'), h('button.quiet', {onclick: () => save('agents/endpoint-check.sh', 'endpoint-check.sh')}, 'macOS and Linux (Bash)')), h('pre', {tabindex: 0}, './endpoint-check.sh CR-901\n.\\endpoint-check.ps1 -AssetTag CR-901')),
    h('section.card', h('h2', 'Policy'), h('p', `Encrypted storage, a screen lock, enrolment in device management, and contact within ${p.max_days_silent} days.`), table('Minimum versions', ['System', 'Minimum version'], Object.entries(p.min_os)), h('p.small.soft', 'Example limits. A site would set its own.'))),
  ];
}

let last = null;
export function transfers() {
  const pick = h('select', {id: 'tsite', 'aria-label': 'Sending site'}, V().sites.map(s => h('option', {value: s.id, selected: s.id === last?.site}, s.name)));
  const file = h('input', {type: 'file', accept: '.csv,text/csv', id: 'tfile', 'aria-label': 'CSV file', onchange: () => file.files[0] && go(file.files[0])});
  const go = async f => { last = {site: pick.value}; const r = await upload(pick.value, f); if (r) toast(r.state === 'received' ? 'Received and verified.' : `Blocked: ${r.found} possible identifiers. Nothing left the clinic.`); };
  const sample = n => async () => go(new File([await fetchFile(`samples/${n}.csv`)], `${n}.csv`, {type: 'text/csv'}));
  const t = V().transfers[0];
  return [
    ...title('Transfers', 'A file is scanned at the clinic, given pseudonymous IDs, encrypted, then checked again on arrival.'),
    h('div.two', h('section.card', h('h2', 'Send a file'), h('form', {onsubmit: e => e.preventDefault()}, h('label', 'From', pick), h('label', 'CSV with a study_id column', h('small', 'Use made-up data only. This is a public demonstration.'), file)),
      h('div.row', h('button.quiet', {onclick: sample('clean')}, 'Send the clean sample'), h('button.quiet', {onclick: sample('with-identifiers')}, 'Send one with identifiers'))),
    h('section.card', h('h2', 'Latest result'), t ? [h('p.row', tag(t.state === 'received' ? 'Received' : 'Blocked', t.state === 'received' ? 'good' : 'bad'), `${t.id}, ${t.name}, ${siteName(t.site)}, ${t.records} records`),
      t.findings.length ? [h('ul.plain', t.findings.slice(0, 8).map(f => h('li', h('b', f.where), `: ${f.why}`))), h('p.small.soft', 'The values are not shown or stored.')] : [h('ul.plain', t.checks.map(c => h('li.row', tag(c.ok ? 'Pass' : 'Fail', c.ok ? 'good' : 'bad'), c.name))), h('pre', {tabindex: 0, 'aria-label': 'First rows as received'}, t.preview.join('\n'))]] : h('p.soft', 'Nothing sent yet.'))),
    h('section.card', h('h2', 'Log'), table('Transfer log', ['Number', 'Site', 'File', 'Records', 'State', 'When'], V().transfers.map(t => [t.id, siteName(t.site), t.name, t.records, tag(t.state, t.state === 'received' ? 'good' : 'bad'), when(t.at)]))),
  ];
}

export function incidents() {
  const v = V();
  const raise = async () => { const f = await ask('Report a problem', [{name: 'site', label: 'Site', options: v.sites.map(s => [s.id, s.name])}, {name: 'title', label: 'What is wrong?', min: 5, max: 120}, {name: 'detail', label: 'Anything else', optional: true}, {name: 'impact', label: 'Impact', options: v.options.impact}, {name: 'urgency', label: 'How soon does it matter?', options: v.options.urgency}], 'Report'); if (f) act('incidents', f, () => `${V().incidents[0].id} raised as ${V().incidents[0].priority}.`); };
  const step = async (i, action, label, help) => { const f = await ask(label, [{name: 'text', label, help, min: 5, max: 500}], 'Save'); if (f) act(`incidents/${i.id}`, {action, ...f}); };
  return [
    ...title('Incidents', 'Priority comes from impact and urgency. An incident needs an owner and a cause before it can be closed.', h('button', {onclick: raise}, 'Report a problem')),
    v.incidents.length ? v.incidents.map(i => h('section.card', h('div.row.between', h('h2', `${i.id}: ${i.title}`), h('div.row', pTag(i), tag(i.state, i.state === 'resolved' ? 'good' : ''))),
      h('p', i.detail), h('p.small.soft', `${siteName(i.site)}. ${i.impact}, ${i.urgency}. Raised ${when(i.at)}. `, i.state === 'resolved' ? `Resolved ${when(i.resolved)}.` : `Target ${when(i.due)}.`, i.owner ? ` Owner: ${i.owner}.` : ' No owner.'),
      i.notes.length > 0 && h('ul.plain', i.notes.map(n => h('li', h('span.small.soft', `${when(n.at)}, ${n.by}. `), {cause: 'Cause: ', resolve: 'Fix: '}[n.kind] ?? '', n.text))),
      i.state !== 'resolved' && h('div.row', !i.owner && h('button.small', {onclick: () => act(`incidents/${i.id}`, {action: 'take'})}, 'Take it'), h('button.quiet.small', {onclick: () => step(i, 'note', 'Add a note')}, 'Add note'), h('button.quiet.small', {onclick: () => step(i, 'cause', 'What caused it?')}, 'Record cause'), h('button.quiet.small', {onclick: () => step(i, 'resolve', 'What fixed it?', 'Include how you checked.')}, 'Resolve')))) : h('p.soft', 'No incidents.'),
  ];
}

export function assurance() {
  const v = V(), risk = n => tag(n, n >= 12 ? 'bad' : n >= 8 ? 'warn' : 'good');
  return [
    ...title('Assurance', 'Hazards beside the live evidence that their controls are working.', h('button', {onclick: () => save('evidence.zip', 'clinicready-evidence.zip')}, 'Download evidence pack')),
    h('section.card', h('h2', 'Hazard log'), table('Hazard log', ['Hazard', 'Risk before', 'Control', 'Risk after', 'Evidence now'], v.hazards.map(x => [[h('b', x.hazard), h('div.small.soft', x.harm)], risk(x.before), x.control, risk(x.after), [tag(x.ok ? 'Holding' : 'Look at this', x.ok ? 'good' : 'warn'), h('div.small', x.evidence)]])),
      h('p.small.soft', 'Risk is severity times likelihood, each out of 5. Example scores by the author. Clinical safety officers must own the real ones.')),
    h('section.card', h('h2', 'Where each standard shows up'), table('Standards', ['Standard', 'In this console'], [
      ['DCB0129 (maker of the tool)', 'Safety case signed again for each release'], ['DCB0160 (clinic using it)', 'Local hazard review signed again for each release, at each site'], ['DTAC', 'Evidence shared with the site before install'], ['DSPT', 'The organisation\'s status and date recorded before go-live'], ['Local information governance', 'DPIA and data flow map approved, test transfer verified']]),
      h('p.small.soft', 'The console collects and dates evidence. It does not make anything compliant.')),
    h('section.card', h('div.row.between', h('h2', 'History'), tag(v.history_intact ? 'Chain intact' : 'Chain broken', v.history_intact ? 'good' : 'bad')), h('p.small.soft', 'Each entry is hashed with the one before it, so a later edit would show.'), table('History', ['', 'When', 'Who', 'What', 'Site'], v.history.slice(0, 40).map(e => [e.n, when(e.at), e.who, e.what, e.site ? siteName(e.site) : '']))),
  ];
}
