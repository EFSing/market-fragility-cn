import assert from 'node:assert/strict';
import path from 'node:path';
import {
  assertNoHorizontalOverflow,
  launchBrowser,
  openDashboard,
  runPython,
  startHtmlServer,
  withTempDir,
} from './_helpers.mjs';

await withTempDir('mfcn-browser-fred-cache-', async (tmpDir) => {
  const htmlPath = path.join(tmpDir, 'index.html');
  const dataDir = path.join(tmpDir, 'data');

  runPython(
    `
from datetime import UTC, datetime, timedelta
from pathlib import Path
from mfc.pipeline import run_build
from mfc.sources._series_cache import merge_cache

stamp = datetime(2026, 12, 7, 2, tzinfo=UTC)
data = Path(${JSON.stringify(dataDir)})
merge_cache(data / "fred-cache" / "DGS10.csv", {"DGS10": {stamp.date() - timedelta(days=3): 4.21}}, stamp)
run_build(Path(${JSON.stringify(htmlPath)}), data, fixture=True, save_state=False, as_of=stamp.date())
`,
    { MFCN_FORCE_FRED_CACHE: '1' }
  );

  const server = await startHtmlServer(htmlPath);
  const browser = await launchBrowser();
  try {
    const { context, page, pageErrors, consoleErrors } = await openDashboard(browser, server.url, {
      width: 1440,
      height: 900,
    });
    assert.deepEqual(pageErrors, [], `FRED 缓存回退页面存在 pageerror: ${pageErrors.join('; ')}`);
    assert.deepEqual(consoleErrors, [], `FRED 缓存回退页面存在 console.error: ${consoleErrors.join('; ')}`);
    await assertNoHorizontalOverflow(page, 'FRED 缓存页面 1440x900');

    const cacheAudit = await page.evaluate(() => {
      const card = document.querySelector('[data-card-id="DGS10"]');
      const badge = card?.querySelector('.badge')?.textContent?.trim() || '';
      const valEl = card?.querySelector('.card-value');
      const valText = valEl?.textContent?.trim() || '';
      const valColor = valEl ? getComputedStyle(valEl).color : '';
      const hasGray = Boolean(card?.classList.contains('tone-gray'));
      const sourceAttr = card?.dataset.source || '';
      const explainerWhat = card?.querySelector('[data-line="what"] .exp-text')?.textContent?.trim() || '';
      const explainerCurr = card?.querySelector('[data-line="current"] .exp-text')?.textContent?.trim() || '';
      return { badge, valText, valColor, hasGray, sourceAttr, explainerWhat, explainerCurr };
    });

    assert.equal(cacheAudit.badge, '缓存', `DGS10 未标明缓存: ${cacheAudit.badge}`);
    assert.equal(cacheAudit.sourceAttr, 'cached', `DGS10 data-source 异常: ${cacheAudit.sourceAttr}`);
    assert.ok(cacheAudit.hasGray, 'DGS10 缓存卡片未应用 tone-gray 灰态');
    assert.equal(cacheAudit.valText, '4.21%', `DGS10 缓存读数不符: ${cacheAudit.valText}`);
    assert.equal(cacheAudit.valColor, 'rgb(100, 116, 139)', `DGS10 缓存核心数值未降饱和灰显: ${cacheAudit.valColor}`);
    assert.ok(cacheAudit.explainerWhat && cacheAudit.explainerCurr.includes('缓存读数'), 'DGS10 缓存白话异常');

    // 数据健康表筛选异常与缓存应能找到 fred:DGS10 标「缓存」
    await page.click('[data-health-filter="nonlive"]');
    const healthRowOk = await page.evaluate(() => {
      const rows = Array.from(document.querySelectorAll('#health-table tbody tr[data-health-status]'));
      const dgsRow = rows.find((r) => r.textContent.includes('fred:DGS10'));
      return Boolean(dgsRow && !dgsRow.hidden && dgsRow.dataset.healthStatus === 'cached' && dgsRow.textContent.includes('缓存'));
    });
    assert.ok(healthRowOk, '数据健康表未正确显示 fred:DGS10 缓存回退行');

    await context.close();
    console.log('PASS test_dashboard_fred_cache.mjs (DGS10 cached gray state verified, page intact)');
  } finally {
    await browser.close();
    await server.close();
  }
});
