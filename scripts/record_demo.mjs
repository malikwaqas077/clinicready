// Captioned walkthrough: Playwright stills joined with ffmpeg.
// From e2e/: PW_CHROME=/usr/bin/google-chrome node ../scripts/record_demo.mjs <base-url> <out.mp4> <docs-folder>
import {execFileSync} from 'node:child_process';
import {mkdtempSync, rmSync, writeFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {tmpdir} from 'node:os';
import {join, resolve} from 'node:path';
const {chromium} = createRequire(process.cwd() + '/')('@playwright/test');
const base = process.argv[2], out = resolve(process.argv[3]), docs = resolve(process.argv[4]);
const tmp = mkdtempSync(join(tmpdir(), 'clinicready-')), frames = [];
const b = await chromium.launch({executablePath: process.env.PW_CHROME});
const p = await b.newPage({viewport: {width: 1280, height: 720}, deviceScaleFactor: 1.5, colorScheme: 'light'});
async function shot(seconds, text, card) {
  await p.evaluate(([t, c]) => {
    document.getElementById('toast').classList.remove('on');
    const d = document.createElement('div'); d.id = 'cap'; d.textContent = t;
    d.style.cssText = c ? 'position:fixed;inset:0;z-index:99;background:#0b5563;color:#fff;display:flex;align-items:center;justify-content:center;text-align:center;padding:120px;font-size:38px;line-height:1.4;font-weight:600;white-space:pre-line'
      : 'position:fixed;left:0;right:0;bottom:0;z-index:99;background:#0a2a32;color:#fff;padding:18px 60px 22px;font-size:23px;line-height:1.4;text-align:center';
    document.body.append(d);
  }, [text, card]);
  await p.waitForTimeout(260);
  const f = join(tmp, `${frames.length}.png`); await p.screenshot({path: f}); frames.push([f, seconds]);
  await p.evaluate(() => document.getElementById('cap').remove());
}
const go = async (page, top) => { await p.goto(base + '#' + page); await p.locator('h1').waitFor(); await p.waitForTimeout(250); await see(top); };
const see = async (text, gap = 16) => { await p.evaluate(([t, g]) => { const e = t && [...document.querySelectorAll('h1,h2')].find(x => x.textContent.includes(t)); scrollTo(0, e ? e.getBoundingClientRect().top + scrollY - g : 0); }, [text, gap]); await p.waitForTimeout(150); };
const step = async n => { await p.getByRole('button', {name: 'Do this step'}).click(); await p.waitForFunction(k => document.querySelectorAll('#drill li.done').length === k, n); };
await p.goto(base); await p.locator('#drill').waitFor(); await p.screenshot({path: join(docs, 'overview.png')});
await shot(5, 'ClinicReady\n\nGetting clinical AI into ten clinics, and keeping it working', true);
await shot(8, 'Ten invented clinics across four nations. What is live, what is ready, and what needs a person today.');
await go('site/s05'); await shot(8, 'Each clinic has 13 checks with named owners. Device, transfer and install checks are worked out by the system, so nobody can just tick them.');
await go('overview', 'Try it'); await shot(7, 'Now a release that is signed, intact and matches its own reference cases. It is still wrong.');
await step(1); await step(2); await go('site/s01'); await shot(8, 'A new release reopens the DCB0129 and DCB0160 checks. They are signed again before anything is installed.');
await go('overview', 'Try it'); await step(3); await step(4); await go('releases'); await shot(8, 'One pilot clinic, one clinic day. Monitoring puts the rollout on hold by itself.');
await go('monitor'); await p.screenshot({path: join(docs, 'monitoring.png')}); await shot(9, 'Every score has collapsed into the lowest band. On held-out people this release misses all 31 with Alzheimer\'s disease.');
await go('incidents'); await shot(7, 'A P1 incident is already open, telling the clinic to use the paper procedure.');
await go('overview', 'Try it'); await step(5); await step(6); await see('Try it'); await shot(7, 'Roll back, record the cause, close. One clinic affected, for one day.');
await go('transfers'); await p.getByRole('button', {name: 'Send one with identifiers'}).click(); await p.getByText('Valid NHS, CHI or H&C number').waitFor(); await shot(8, 'Transfers are scanned before they leave. A valid NHS number and a phone number in free text block the file.');
await p.getByRole('button', {name: 'Send the clean sample'}).click(); await p.getByText('Decrypts and is unaltered').waitFor(); await shot(8, 'A clean file gets pseudonymous IDs, is encrypted, then recounted and rechecked on arrival.');
await go('devices'); await shot(8, 'Read-only PowerShell and Bash scripts report encryption, screen lock, version and enrolment for one policy.');
await go('assurance'); await p.screenshot({path: join(docs, 'assurance.png')}); await shot(8, 'Each hazard sits beside live evidence that its control is working. The full pack downloads with a playbook for every site.');
await shot(6, 'Clinics and incidents are invented.\nModel and test people: DARWIN, public research data.\nNot for clinical use.\n\nWaqas Ahmad', true);
await b.close();
const list = join(tmp, 'list.txt'); writeFileSync(list, frames.map(([f, s]) => `file '${f}'\nduration ${s}`).join('\n') + `\nfile '${frames.at(-1)[0]}'\n`);
execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', list, '-vf', 'fps=25,scale=1920:1080,format=yuv420p', '-c:v', 'libx264', '-crf', '20', '-movflags', '+faststart', '-t', String(frames.reduce((a, f) => a + f[1], 0)), out]);
rmSync(tmp, {recursive: true}); console.log(out, frames.reduce((a, f) => a + f[1], 0), 'seconds');
