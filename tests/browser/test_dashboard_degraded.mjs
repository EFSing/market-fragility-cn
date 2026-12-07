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

await withTempDir('mfcn-browser-degraded-', async (tmpDir) => {
  const htmlPath = path.join(tmpDir, 'index.html');
  const dataDir = path.join(tmpDir, 'data');

  runPython(`
from dataclasses import replace
from datetime import date
from pathlib import Path
from mfc.pipeline import build_fixture_inputs, run_build

as_of = date(2026, 12, 7)
inputs = build_fixture_inputs(as_of)
reduced = replace(
    inputs,
    fred={k: v for k, v in inputs.fred.items() if k != "WRESBAL"},
    h41={k: v for k, v in inputs.h41.items() if k != "WRESBAL"},
)
run_build(Path(${JSON.stringify(htmlPath)}), Path(${JSON.stringify(dataDir)}), fixture=True, save_state=False, as_of=as_of, inputs=reduced)
`);

  const server = await startHtmlServer(htmlPath);
  const browser = await launchBrowser();
  try {
    const { context, page, pageErrors, consoleErrors } = await openDashboard(browser, server.url, {
      width: 1440,
      height: 900,
    });
    assert.deepEqual(pageErrors, [], `降级页面存在 pageerror: ${pageErrors.join('; ')}`);
    assert.deepEqual(consoleErrors, [], `降级页面存在 console.error: ${consoleErrors.join('; ')}`);
    await assertNoHorizontalOverflow(page, '降级页面 1440x900');

    const status = await page.evaluate(() => {
      const reservesCard = document.querySelector('[data-card-id="reserves_pressure"]');
      const reservesBadge = reservesCard?.querySelector('.badge')?.textContent?.trim() || '';
      const reservesPlot = document.getElementById('funding-reserves-chart');
      const pricePlot = document.getElementById('funding-price-chart');
      const tgaPlot = document.getElementById('funding-tga-chart');
      const countFinite = (el) =>
        (el?.data || []).reduce(
          (acc, tr) => acc + (Array.isArray(tr.y) ? tr.y.filter((v) => Number.isFinite(v)).length : 0),
          0
        );
      const vm = JSON.parse(document.getElementById('mfc-view-model').textContent);
      const expectedCards = vm.modules.reduce((n, m) => n + m.cards.length, 0);
      return {
        reservesBadge,
        reservesEmpty: reservesPlot?.classList.contains('plot-empty') && reservesPlot.textContent.includes('暂无可绘制观测'),
        priceFinite: countFinite(pricePlot),
        tgaFinite: countFinite(tgaPlot),
        cardCount: document.querySelectorAll('.metric-card').length,
        expectedCards,
      };
    });

    assert.equal(status.reservesBadge, '不可用', `缺失准备金腿未标不可用: ${status.reservesBadge}`);
    assert.ok(status.reservesEmpty, '缺失准备金图表未优雅展示空态提示');
    assert.ok(status.priceFinite > 0, '价格腿图表在降级场景下丢失序列');
    assert.ok(status.tgaFinite > 0, 'TGA 腿图表在降级场景下丢失序列');
    assert.equal(status.cardCount, status.expectedCards, `降级页面卡片数量不匹配: ${status.cardCount} !== ${status.expectedCards}`);
    assert.ok(status.cardCount >= 105, `降级页面卡片数量异常过少: ${status.cardCount}`);

    // 切换 1Y 按钮，存活两条腿依然同步且不报错
    await page.click('#funding-pressure [data-range="1Y"]');
    await page.waitForFunction(() => document.getElementById('funding-pressure')?.dataset.fundingRange === '1Y');
    const ranges = await page.evaluate(() => {
      return ['funding-price-chart', 'funding-tga-chart'].map((id) =>
        (document.getElementById(id)?.layout?.xaxis?.range || []).map((v) => String(v).slice(0, 10))
      );
    });
    assert.deepEqual(ranges[0], ranges[1], `降级场景下存活两腿 X 轴未同步: ${JSON.stringify(ranges)}`);
    assert.deepEqual(pageErrors, [], `降级交互后存在 pageerror: ${pageErrors.join('; ')}`);

    await context.close();

    // 无 Plotly CDN 离线降级：图表提示未载入，但顶部读数条与 ◀/▶/最新 按钮仍完全可用
    const offlineCtx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
    const offlinePage = await offlineCtx.newPage();
    const offlineErrors = [];
    offlinePage.on('pageerror', (err) => offlineErrors.push(String(err)));
    await offlinePage.route('**/*plotly*', (route) => route.abort());
    await offlinePage.goto(server.url, { waitUntil: 'domcontentloaded', timeout: 30000 });
    await offlinePage.waitForFunction(() => document.documentElement.dataset.dashboardReady === 'true', null, {
      timeout: 15000,
    });
    const offlineBefore = await offlinePage.evaluate(() => ({
      emptyMsg: document.getElementById('fsi-history')?.textContent?.trim() || '',
      x: document.querySelector('[data-inspector-for="fsi-history"]')?.dataset.pinnedX || '',
    }));
    assert.ok(offlineBefore.emptyMsg.includes('图表组件未载入'), `离线降级文案异常: ${offlineBefore.emptyMsg}`);
    assert.ok(offlineBefore.x.length >= 10, `离线降级读数条未初始化: ${offlineBefore.x}`);
    await offlinePage.click('[data-inspector-for="fsi-history"] [data-step="-1"]');
    const offlineAfter = await offlinePage.evaluate(() =>
      document.querySelector('[data-inspector-for="fsi-history"]')?.dataset.pinnedX || ''
    );
    assert.ok(offlineAfter < offlineBefore.x, `离线降级下 ◀ 步进失效: ${offlineAfter} vs ${offlineBefore.x}`);
    assert.deepEqual(offlineErrors, [], `离线降级交互存在 pageerror: ${offlineErrors.join('; ')}`);
    await offlineCtx.close();

    console.log('PASS test_dashboard_degraded.mjs (missing reserves leg + offline Plotly fallback inspector verified)');
  } finally {
    await browser.close();
    await server.close();
  }
});
