import {h} from './util.js';
import {act, state} from './store.js';
// The faulty-release drill. Each step reads the live state, so doing it by hand ticks it too.
const SITE = 's01', BAD = '1.2.0';
export function guide() {
  const v = state.view, site = v.sites.find(x => x.id === SITE), r = v.rollouts.find(x => x.version === BAD && x.pilot === SITE);
  const inc = v.incidents.find(i => i.site === SITE && i.title.includes(BAD));
  const safe = ['dcb0129', 'dcb0160'].every(c => site.readiness.checks.find(x => x.id === c).done) && site.install_test?.version === BAD;
  const installed = r && (site.running === BAD || r.state === 'withdrawn');
  const say = {who: 'Sam (site safety officer)'};
  const steps = [
    ['Open a rollout of 1.2.0 with Northmoor as the pilot', !!r, () => act('rollouts', {version: BAD, pilot: SITE, approver: 'Priya (service owner)', reason: 'Drill'})],
    ['Sign the safety checks again and test the package', installed || (r && safe), async () => {
      for (const d of v.devices.filter(d => d.site === SITE && d.faults.length)) await act(`devices/${d.asset_tag}/fix`);
      await act(`sites/${SITE}/checks/dcb0129`, {note: 'Safety case 1.2, hazards unchanged', ...say});
      await act(`sites/${SITE}/checks/dcb0160`, {note: 'Local hazard log reviewed', ...say});
      await act(`sites/${SITE}/install-test`, {}, 'The package is intact, signed and gives its reference scores.');
    }],
    ['Install it at the pilot site', installed, () => act(`sites/${SITE}/install`, {}, x => x.installed ? 'Installed at Northmoor only.' : `Not ready: ${x.missing[0]}`)],
    ['Run a clinic day and see monitoring stop the rollout', !!inc, () => act('clinic-day', {}, 'Scores collapsed. The rollout is on hold and a P1 incident is open.')],
    ['Roll the site back to 1.0.0', r?.state === 'withdrawn', () => act(`sites/${SITE}/rollback`, {}, 'Northmoor is back on 1.0.0 and re-tested.')],
    ['Record the cause and close the incident', inc?.state === 'resolved', async () => {
      await act(`incidents/${inc.id}`, {action: 'take'});
      await act(`incidents/${inc.id}`, {action: 'cause', text: 'New timing code divided times by 1000. The reference cases came from the same code, so they agreed.'});
      await act(`incidents/${inc.id}`, {action: 'resolve', text: 'Rolled back. Reference cases will come from the previous release in future.'}, 'Incident closed with its cause.');
    }],
  ];
  const next = steps.findIndex(x => !x[1]);
  return h('section.card', {id: 'drill'}, h('h2', 'Try it: a release that passes every check and is still wrong'),
    h('p.soft', 'Version 1.2.0 is signed, intact and matches its own reference cases. It also scores all 60 held-out people as healthy, including the 31 with Alzheimer\'s disease. See how the console contains it.'),
    h('ol.plain.steps', steps.map(([t, done, go], i) => h('li' + (done ? '.done' : i === next ? '.next' : ''), h('div.row.between', t, i === next && h('button.small', {onclick: async e => { e.target.disabled = true; await go(); e.target.disabled = false; }}, 'Do this step'))))),
    next < 0 && h('p', 'Drill complete. One clinic was affected for one day, and the evidence pack holds the full record.'));
}
