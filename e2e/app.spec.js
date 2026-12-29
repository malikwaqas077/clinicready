import AxeBuilder from '@axe-core/playwright';
import {expect, test} from '@playwright/test';
const step = p => p.getByRole('button', {name: 'Do this step'});
test.beforeEach(async ({page}) => {
  page.on('pageerror', e => { throw e; });
  await page.goto('./'); await expect(page.getByRole('heading', {name: 'Ten clinics, one view'})).toBeVisible();
});
test('the faulty release drill runs from start to finish', async ({page}) => {
  for (let i = 0; i < 6; i++) { await expect(page.locator('#drill li.done')).toHaveCount(i); await step(page).click(); }
  await expect(page.getByText('Drill complete')).toBeVisible();
  await page.goto('./#releases'); await expect(page.getByRole('cell', {name: 'withdrawn'})).toBeVisible();
});
test('a blank programme reaches a live site by hand', async ({page}) => {
  test.setTimeout(120000);
  await page.getByRole('button', {name: 'Start blank'}).click(); await expect(page.getByText('0 of 10')).toBeVisible();
  await page.goto('./#releases'); await page.getByRole('button', {name: 'Roll out'}).first().click();
  await page.getByLabel('Pilot site').selectOption({label: 'Cwm Derw'}); await page.getByLabel('Approved by').fill('Priya'); await page.getByRole('button', {name: 'Open rollout'}).click();
  await page.getByRole('button', {name: 'Install at Cwm Derw'}).click(); await expect(page.locator('#toast')).toContainText('Not ready');
  await page.getByRole('link', {name: 'Open readiness'}).click();
  for (const tag of ['WD-1', 'WD-2']) {
    await page.getByRole('button', {name: 'Add a device'}).click();
    await page.getByLabel('Report from the device').fill(JSON.stringify({asset_tag: tag, form: 'tablet', os: 'iPadOS', os_version: '18.2', encrypted: true, screen_lock: true, managed: true}));
    await page.locator('dialog').getByRole('button', {name: 'Add device'}).click(); await expect(page.getByRole('cell', {name: tag})).toBeVisible();
  }
  for (let n = 10; n > 0; n--) {
    await expect(page.getByRole('button', {name: /^Sign:/})).toHaveCount(n); await page.getByRole('button', {name: /^Sign:/}).first().click();
    await page.locator('dialog [name=note]').fill('Seen on the visit'); await page.locator('dialog').getByRole('button', {name: 'Sign'}).click();
  }
  await page.getByRole('button', {name: 'Run test'}).click(); await expect(page.locator('#toast')).toContainText('passed');
  await page.goto('./#transfers'); await page.getByLabel('Sending site').selectOption({label: 'Cwm Derw'});
  await page.locator('#tfile').setInputFiles({name: 'mine.csv', mimeType: 'text/csv', buffer: Buffer.from('study_id,score\nA1,3\nA2,4\n')}); await expect(page.locator('#toast')).toContainText('Received');
  await page.goto('./#releases'); await page.getByRole('button', {name: 'Install at Cwm Derw'}).click(); await expect(page.getByText('Clean days in a row: 0 of 2')).toBeVisible();
  for (const n of [1, 2]) { await page.getByRole('button', {name: 'Run a clinic day'}).click(); await expect(page.getByText(`Clean days in a row: ${n} of 2`)).toBeVisible(); }
  await page.getByRole('button', {name: 'Accept pilot'}).click(); await expect(page.getByText('Expanding', {exact: true})).toBeVisible();
});
test('identifiers are caught and never shown', async ({page}) => {
  await page.goto('./#transfers'); await page.getByRole('button', {name: 'Send one with identifiers'}).click();
  await expect(page.getByText('Valid NHS, CHI or H&C number')).toBeVisible(); await expect(page.locator('main')).not.toContainText('943 476');
});
test('bad device reports are explained', async ({page}) => {
  await page.goto('./#devices'); await page.getByRole('button', {name: 'Add a device'}).click();
  await page.getByLabel('Report from the device').fill('nonsense'); await page.locator('dialog').getByRole('button', {name: 'Add device'}).click(); await expect(page.locator('#toast')).toContainText('not valid JSON');
});
test('downloads arrive', async ({page}) => {
  await page.goto('./#assurance');
  const [d] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', {name: 'Download evidence pack'}).click()]); expect(d.suggestedFilename()).toBe('clinicready-evidence.zip');
});
for (const p of ['overview', 'site/s01', 'releases', 'monitor', 'devices', 'transfers', 'incidents', 'assurance'])
  for (const scheme of ['light', 'dark'])
    test(`${p} is accessible in ${scheme} and fits a phone`, async ({page}) => {
      await page.emulateMedia({colorScheme: scheme}); await page.goto('./#' + p); await expect(page.locator('h1')).toBeVisible();
      expect((await new AxeBuilder({page}).analyze()).violations.map(v => [v.id, v.nodes[0].html, v.nodes[0].failureSummary])).toEqual([]);
      await page.setViewportSize({width: 375, height: 800}); expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
    });
