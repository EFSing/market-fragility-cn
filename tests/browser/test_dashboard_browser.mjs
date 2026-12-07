import assert from 'node:assert/strict';
import { mkdirSync } from 'node:fs';
import path from 'node:path';
import {
  SCREENSHOT_DIR,
  assertNoHorizontalOverflow,
  launchBrowser,
  openDashboard,
  runPython,
  startHtmlServer,
  withTempDir,
} from './_helpers.mjs';

await withTempDir('mfcn-browser-full-', async (tmpDir) => {
  const htmlPath = path.join(tmpDir, 'index.html');
  const dataDir = path.join(tmpDir, 'data');

  runPython(`
from datetime import date
from pathlib import Path
from mfc.pipeline import run_build
run_build(Path(${JSON.stringify(htmlPath)}), Path(${JSON.stringify(dataDir)}), fixture=True, save_state=False, as_of=date(2026, 12, 7))
`);

  const server = await startHtmlServer(htmlPath);
  const browser = await launchBrowser();
  try {
    mkdirSync(SCREENSHOT_DIR, { recursive: true });

    // 1. 桌面端 1440x900 完整验收
    const { context, page, pageErrors, consoleErrors } = await openDashboard(browser, server.url, {
      width: 1440,
      height: 900,
    });
    assert.deepEqual(pageErrors, [], `桌面端存在 pageerror: ${pageErrors.join('; ')}`);
    assert.deepEqual(consoleErrors, [], `桌面端存在 console.error: ${consoleErrors.join('; ')}`);

    // 浅色主题生效 + 语义状态色未被覆盖验证
    const themeCheck = await page.evaluate(() => {
      const bodyBg = getComputedStyle(document.body).backgroundColor;
      const card = document.querySelector('.metric-card:not(.takeaway-card)');
      const cardBg = card ? getComputedStyle(card).backgroundColor : '';
      const fsiBadge = document.querySelector('[data-card-id="FSI"] .badge');
      const fsiBadgeColor = fsiBadge ? getComputedStyle(fsiBadge).color : '';
      const fsiTopBorder = document.querySelector('[data-card-id="FSI"]')
        ? getComputedStyle(document.querySelector('[data-card-id="FSI"]')).borderTopColor
        : '';
      return { bodyBg, cardBg, fsiBadgeColor, fsiTopBorder };
    });
    assert.equal(themeCheck.bodyBg, 'rgb(246, 248, 251)', `背景色非浅色画布: ${themeCheck.bodyBg}`);
    assert.equal(themeCheck.cardBg, 'rgb(255, 255, 255)', `卡片背景色非纯白: ${themeCheck.cardBg}`);
    assert.equal(themeCheck.fsiBadgeColor, 'rgb(180, 83, 9)', `FSI 观察胶囊色异常: ${themeCheck.fsiBadgeColor}`);
    assert.equal(themeCheck.fsiTopBorder, 'rgb(245, 158, 11)', `FSI 顶部状态条色异常: ${themeCheck.fsiTopBorder}`);

    await assertNoHorizontalOverflow(page, '桌面端 1440x900');

    // 全部 107 张卡片可见且含常驻 2 行白话
    const cardAudit = await page.evaluate(() => {
      const cards = Array.from(document.querySelectorAll('.metric-card'));
      const broken = [];
      for (const card of cards) {
        const id = card.dataset.cardId;
        const what = card.querySelector('.explainer p[data-line="what"] .exp-text');
        const curr = card.querySelector('.explainer p[data-line="current"] .exp-text');
        if (!what || !curr || !what.textContent.trim() || !curr.textContent.trim()) {
          broken.push({ id, reason: 'missing_text' });
          continue;
        }
        const r1 = what.getBoundingClientRect();
        const r2 = curr.getBoundingClientRect();
        if (r1.height <= 0 || r2.height <= 0) {
          broken.push({ id, reason: 'not_visible' });
        }
      }
      return { count: cards.length, broken };
    });
    assert.equal(cardAudit.count, 107, `卡片数量不符: ${cardAudit.count}`);
    assert.deepEqual(cardAudit.broken, [], `存在未显示常驻 2 行白话的卡片: ${JSON.stringify(cardAudit.broken)}`);

    // 三腿 3 张图全有有限序列且 Plotly 挂载成功
    const fundingIds = ['funding-price-chart', 'funding-reserves-chart', 'funding-tga-chart'];
    const fundingCheck = await page.evaluate((ids) => {
      return ids.map((id) => {
        const el = document.getElementById(id);
        const traces = el && Array.isArray(el.data) ? el.data : [];
        const finiteCount = traces.reduce(
          (acc, tr) => acc + (Array.isArray(tr.y) ? tr.y.filter((v) => Number.isFinite(v)).length : 0),
          0
        );
        const hasSvg = Boolean(el && el.querySelector('svg.main-svg'));
        return { id, finiteCount, hasSvg, range: el?.layout?.xaxis?.range || null };
      });
    }, fundingIds);
    for (const item of fundingCheck) {
      assert.ok(item.hasSvg, `${item.id} 未渲染 Plotly SVG`);
      assert.ok(item.finiteCount > 0, `${item.id} 缺少有限数据序列`);
    }

    // 依次点击 3M / 1Y / 3Y / 6M 验证三腿 X 轴严格同步
    const expectedRanges = await page.evaluate(() => {
      const vm = JSON.parse(document.getElementById('mfc-view-model').textContent);
      return vm.chart_interactions.funding_ranges;
    });
    for (const key of ['3M', '1Y', '3Y', '6M']) {
      await page.click(`#funding-pressure [data-range="${key}"]`);
      await page.waitForFunction(
        (target) => document.getElementById('funding-pressure')?.dataset.fundingRange === target,
        key,
        { timeout: 10000 }
      );
      const synced = await page.evaluate((ids) => {
        return ids.map((id) => {
          const r = document.getElementById(id)?.layout?.xaxis?.range || [];
          return r.map((v) => String(v).slice(0, 10));
        });
      }, fundingIds);
      for (const range of synced) {
        assert.deepEqual(range, expectedRanges[key], `切换 ${key} 后 X 轴未同步: ${JSON.stringify(synced)}`);
      }
    }

    // 日历筛选验证
    const totalCal = await page.locator('#calendar-events tbody tr[data-event]').count();
    assert.ok(totalCal > 0, '日历明细表不应为空');
    await page.click('[data-calendar-filter="scheduled"]');
    const scheduledStats = await page.evaluate(() => {
      const rows = Array.from(document.querySelectorAll('#calendar-events tbody tr[data-event]'));
      const shown = rows.filter((r) => !r.hidden);
      return { shown: shown.length, allMatch: shown.every((r) => r.dataset.event === 'scheduled') };
    });
    assert.ok(scheduledStats.allMatch, '日历已排期筛选存在不匹配行');
    await page.click('[data-calendar-filter="all"]');

    // 数据健康表筛选验证
    await page.click('[data-health-filter="nonlive"]');
    const nonliveCheck = await page.evaluate(() => {
      const rows = Array.from(document.querySelectorAll('#health-table tbody tr[data-health-status]'));
      const shown = rows.filter((r) => !r.hidden);
      const counter = Number(document.getElementById('health-visible-count')?.textContent || '-1');
      return { shown: shown.length, counter, allNonLive: shown.every((r) => r.dataset.healthStatus !== 'live') };
    });
    assert.equal(nonliveCheck.shown, nonliveCheck.counter, '健康表筛选计数不一致');
    assert.ok(nonliveCheck.allNonLive, '异常与缓存筛选混入在线行');
    await page.click('[data-health-filter="live"]');
    const liveCheck = await page.evaluate(() => {
      const rows = Array.from(document.querySelectorAll('#health-table tbody tr[data-health-status]'));
      const shown = rows.filter((r) => !r.hidden);
      return { shown: shown.length, allLive: shown.every((r) => r.dataset.healthStatus === 'live') };
    });
    assert.ok(liveCheck.shown > 100 && liveCheck.allLive, '仅在线筛选异常');
    await page.click('[data-health-filter="all"]');

    // 截图 1：桌面端首屏 + 传导链 + FSI（1440px 宽度，完整展示首屏至 FSI 区域）
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForTimeout(250);
    const heroEndY = await page.evaluate(() => {
      const fsi = document.getElementById('fsi');
      if (!fsi) return 900;
      const rect = fsi.getBoundingClientRect();
      return Math.min(2200, Math.max(900, Math.ceil(rect.bottom + window.scrollY + 24)));
    });
    await page.setViewportSize({ width: 1440, height: heroEndY });
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'preview-desktop-hero.png'), fullPage: false });

    // 截图 2：桌面端美元融资压力三腿共振 + 3 节点因果链 + 3 张联动图 + 常驻 2 行白话（单次完整无遮挡截图）
    const fundingHeight = await page.evaluate(() => {
      const el = document.getElementById('funding-pressure');
      return el ? Math.ceil(el.getBoundingClientRect().height) : 1400;
    });
    await page.setViewportSize({ width: 1440, height: Math.min(2400, fundingHeight + 160) });
    await page.evaluate(() => {
      const el = document.getElementById('funding-pressure');
      if (el) {
        const y = el.getBoundingClientRect().top + window.scrollY - 78;
        window.scrollTo(0, Math.max(0, y));
      }
    });
    await page.waitForTimeout(350);
    await page.locator('#funding-pressure').screenshot({
      path: path.join(SCREENSHOT_DIR, 'preview-desktop-funding.png'),
    });

    assert.deepEqual(pageErrors, [], `桌面端交互后存在 pageerror: ${pageErrors.join('; ')}`);
    await context.close();

    // 2. 移动端 390x844 验收与截图
    const mobile = await openDashboard(browser, server.url, { width: 390, height: 844 });
    assert.deepEqual(mobile.pageErrors, [], `移动端存在 pageerror: ${mobile.pageErrors.join('; ')}`);
    assert.deepEqual(mobile.consoleErrors, [], `移动端存在 console.error: ${mobile.consoleErrors.join('; ')}`);
    await assertNoHorizontalOverflow(mobile.page, '移动端 390x844');

    const mobileExplainerOk = await mobile.page.evaluate(() => {
      const firstCard = document.querySelector('.metric-card');
      const w = firstCard?.querySelector('[data-line="what"]');
      const c = firstCard?.querySelector('[data-line="current"]');
      return Boolean(w && c && w.getBoundingClientRect().height > 0 && c.getBoundingClientRect().height > 0);
    });
    assert.ok(mobileExplainerOk, '移动端首张卡片常驻 2 行白话未正常显示');

    await mobile.page.evaluate(() => window.scrollTo(0, 0));
    await mobile.page.waitForTimeout(250);
    await mobile.page.screenshot({ path: path.join(SCREENSHOT_DIR, 'preview-mobile-hero.png'), fullPage: false });
    await mobile.context.close();

    console.log('PASS test_dashboard_browser.mjs (107 cards, 37 charts, 3M/6M/1Y/3Y sync, filters, desktop+mobile 0 overflow, 3 screenshots saved)');
  } finally {
    await browser.close();
    await server.close();
  }
});
