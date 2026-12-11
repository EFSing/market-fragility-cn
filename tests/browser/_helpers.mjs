import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const REPO_ROOT = path.resolve(__dirname, '..', '..');
export const PYTHON_BIN = path.join(REPO_ROOT, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');

export function withTempDir(prefix, fn) {
  const dir = mkdtempSync(path.join(os.tmpdir(), prefix));
  const cleanup = () => rmSync(dir, { recursive: true, force: true });
  return Promise.resolve()
    .then(() => fn(dir))
    .finally(cleanup);
}

export function runPython(code, envExtra = {}) {
  const env = { ...process.env, PYTHONPATH: path.join(REPO_ROOT, 'src'), ...envExtra };
  return execFileSync(PYTHON_BIN, ['-c', code], {
    cwd: REPO_ROOT,
    env,
    encoding: 'utf-8',
    stdio: ['ignore', 'pipe', 'pipe'],
  });
}

export async function launchBrowser() {
  for (const opts of [{ channel: 'chrome' }, {}, { channel: 'msedge' }]) {
    try {
      return await chromium.launch({ headless: true, ...opts });
    } catch {
      // 尝试下一个可用 Chromium 通道
    }
  }
  throw new Error('未能启动任何可用的 Chromium/Chrome 浏览器实例');
}

export function startHtmlServer(htmlPath) {
  const html = readFileSync(htmlPath);
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      if (req.url === '/' || req.url === '/index.html') {
        res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
        res.end(html);
        return;
      }
      res.writeHead(404);
      res.end('Not found');
    });
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      resolve({
        url: `http://127.0.0.1:${addr.port}/`,
        close: () => new Promise((done) => server.close(() => done())),
      });
    });
  });
}

export async function openDashboard(browser, url, viewport) {
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1 });
  const page = await context.newPage();
  await page.route('https://cdn.plot.ly/plotly-2.35.2.min.js', (route) => route.fulfill({
    path: path.join(REPO_ROOT, 'node_modules', 'plotly.js-dist-min', 'plotly.min.js'),
    contentType: 'application/javascript',
  }));
  const pageErrors = [];
  const consoleErrors = [];
  page.on('pageerror', (err) => pageErrors.push(String(err)));
  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text());
  });
  await page.goto(url, { waitUntil: 'networkidle', timeout: 45000 });
  await page.waitForFunction(() => document.documentElement.dataset.dashboardReady === 'true', null, {
    timeout: 30000,
  });
  return { context, page, pageErrors, consoleErrors };
}

export async function assertNoHorizontalOverflow(page, label) {
  const metrics = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  assert.ok(
    metrics.scrollWidth <= metrics.innerWidth,
    `${label} 出现水平溢出: scrollWidth=${metrics.scrollWidth} > innerWidth=${metrics.innerWidth}`
  );
}
