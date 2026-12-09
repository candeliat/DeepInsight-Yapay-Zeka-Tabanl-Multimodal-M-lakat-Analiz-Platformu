// Use the repository's existing Playwright installation; no backend calls or login.
const { chromium } = require('../e2e/node_modules/playwright');
const fs = require('node:fs');
const path = require('node:path');
let browser;

(async () => {
  browser = await chromium.launch({ headless: true,
    ...(process.env.PLAYWRIGHT_CHANNEL ? { channel: process.env.PLAYWRIGHT_CHANNEL } : {}) });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const login = await page.goto('http://127.0.0.1:3007/login');
  await page.locator('input[type="email"]').waitFor();
  if (login.status() !== 200 || await page.locator('input[type="password"]').count() !== 1) {
    throw new Error('Login page did not render correctly');
  }
  await page.screenshot({ path: path.join(__dirname, '../.artifacts/cloudflare-login.png'), fullPage: true });
  await page.goto('http://127.0.0.1:3007/dashboard');
  if (!new URL(page.url()).pathname.startsWith('/login')) throw new Error('Protected route did not redirect');
  const privacy = await page.goto('http://127.0.0.1:3007/gizlilik');
  if (privacy.status() !== 200 || await page.getByRole('heading', { name: 'Kişisel Verilerin Korunması Aydınlatma Metni' }).count() !== 1) {
    throw new Error('Privacy page did not render');
  }
  await browser.close();
  const result = { login: 'passed', protectedRedirect: 'passed', privacy: 'passed', pageErrors: errors };
  fs.writeFileSync(path.join(__dirname, '../.artifacts/cloudflare-preview-result.json'), JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result));
  if (errors.length) process.exitCode = 1;
})().catch(error => { console.error(error.message); process.exitCode = 1; })
  .finally(async () => { if (browser?.isConnected()) await browser.close(); });
