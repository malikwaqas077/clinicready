import {defineConfig} from '@playwright/test';
const base = process.env.BASE_URL;
export default defineConfig({
  testDir: '.', timeout: 60000, workers: 2, expect: {timeout: 15000},
  use: {baseURL: base ?? 'http://127.0.0.1:8599/', launchOptions: {executablePath: process.env.PW_CHROME || undefined}},
  webServer: base ? undefined : {command: 'cd ../backend && CLINICREADY_DATA=/tmp/clinicready-e2e .venv/bin/uvicorn clinicready.api:app --port 8599', url: 'http://127.0.0.1:8599/api/health'},
});
