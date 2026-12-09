// Real Chrome audit: saved test account, no stored cookies, headers or form values.
const { chromium } = require('../e2e/node_modules/playwright');
const fs = require('node:fs');
const path = require('node:path');
const root = path.join(__dirname, '..');
const origin = 'https://deepinsight-demo.acdeliat.workers.dev';
const values = Object.fromEntries(fs.readFileSync(path.join(root, 'backend/.env.testaccount.local'), 'utf8')
  .split(/\r?\n/).filter(line => line && !line.startsWith('#')).map(line => {
    const index = line.indexOf('=');
    return [line.slice(0, index).trim(), line.slice(index + 1).trim().replace(/^(['"])(.*)\1$/, '$2')];
  }));
const clean = value => String(value).replaceAll(values.TEST_EMAIL, '[EMAIL]').replaceAll(values.TEST_PASSWORD, '[REDACTED]')
  .replace(/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}/gi, '[ID]');
let browser;
(async () => {
  browser = await chromium.launch({ channel: 'chrome', headless: true });
  const page = await browser.newPage();
  const errors = [], responses = [], pages = [];
  page.on('pageerror', error => errors.push(clean(error.message)));
  page.on('response', response => {
    const url = new URL(response.url());
    if (url.pathname.startsWith('/api/v1')) responses.push({ path: clean(url.pathname), status: response.status() });
  });
  await page.goto(origin + '/login');
  const registry = await page.evaluate(() => !!globalThis.__PLUNO_WEBMCP_TOOLS__);
  await page.locator('input[type="email"]').fill(values.TEST_EMAIL);
  await page.locator('input[type="password"]').fill(values.TEST_PASSWORD);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL('**/dashboard', { timeout: 45000 });
  for (const route of ['/dashboard', '/cv', '/profile', '/interviews', '/chat/text', '/jobs', '/progress', '/organizations', '/assignments', '/feedback']) {
    const response = await page.goto(origin + route);
    await page.waitForLoadState('networkidle', { timeout: 20000 }).catch(() => {});
    pages.push({ path: route, status: response.status(), finalPath: new URL(page.url()).pathname,
                 alerts: await page.getByRole('alert').count() });
  }
  const report = { login: 'passed', chrome: 'ready', webmcpRegistry: registry, pages, errors,
    failedApiResponses: responses.filter(item => item.status >= 400) };
  fs.writeFileSync(path.join(root, '.artifacts/live-browser-audit.json'), JSON.stringify(report, null, 2));
  console.log(JSON.stringify(report, null, 2));
})().catch(error => { console.error(clean(error.message)); process.exitCode = 1; })
  .finally(async () => { if (browser) await browser.close(); });
