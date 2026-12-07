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

    // 全部 107 张卡片可见、含常驻 2 行白话及专业英文术语副标
    const cardAudit = await page.evaluate(() => {
      const cards = Array.from(document.querySelectorAll('.metric-card'));
      const broken = [];
      for (const card of cards) {
        const id = card.dataset.cardId;
        const what = card.querySelector('.explainer p[data-line="what"] .exp-text');
        const curr = card.querySelector('.explainer p[data-line="current"] .exp-text');
        const en = card.querySelector('.card-en');
        if (!what || !curr || !what.textContent.trim() || !curr.textContent.trim()) {
          broken.push({ id, reason: 'missing_text' });
          continue;
        }
        if (!en || !en.textContent.trim()) {
          broken.push({ id, reason: 'missing_en' });
          continue;
        }
        const r1 = what.getBoundingClientRect();
        const r2 = curr.getBoundingClientRect();
        const rEn = en.getBoundingClientRect();
        if (r1.height <= 0 || r2.height <= 0 || rEn.height <= 0) {
          broken.push({ id, reason: 'not_visible' });
        }
      }
      const modEnCount = Array.from(document.querySelectorAll('section.module .module-en'))
        .filter((el) => el.textContent.trim() && el.getBoundingClientRect().height > 0).length;
      const zoneEnCount = Array.from(document.querySelectorAll('section.zone .zone-en'))
        .filter((el) => el.textContent.trim() && el.getBoundingClientRect().height > 0).length;
      const stageEnCount = Array.from(document.querySelectorAll('.chain-steps .stage-en'))
        .filter((el) => el.textContent.trim() && el.getBoundingClientRect().height > 0).length;
      return { count: cards.length, broken, modEnCount, zoneEnCount, stageEnCount };
    });
    assert.equal(cardAudit.count, 107, `卡片数量不符: ${cardAudit.count}`);
    assert.deepEqual(cardAudit.broken, [], `存在卡片白话或英文副标异常: ${JSON.stringify(cardAudit.broken)}`);
    assert.ok(cardAudit.modEnCount >= 20, `模块英文副标数量不足: ${cardAudit.modEnCount}`);
    assert.equal(cardAudit.zoneEnCount, 7, `章节英文副标数量不足: ${cardAudit.zoneEnCount}`);
    assert.equal(cardAudit.stageEnCount, 5, `五阶段传导链英文副标数量不足: ${cardAudit.stageEnCount}`);

    // 全站 37 张非空图表初始即显示最新观测读数条（无 NaN/undefined）且含垂直定位标线
    const inspectorInitAudit = await page.evaluate(() => {
      const inspectors = Array.from(document.querySelectorAll('.chart-inspector'));
      const bad = [];
      for (const insp of inspectors) {
        const cid = insp.dataset.inspectorFor;
        const xText = insp.querySelector('.inspector-x')?.textContent?.trim() || '';
        const itemsText = insp.querySelector('.inspector-items')?.textContent?.trim() || '';
        const combined = `${xText} ${itemsText}`;
        const nextBtn = insp.querySelector('[data-step="1"]');
        const latestBtn = insp.querySelector('[data-step="latest"]');
        const plot = document.getElementById(cid);
        const shapes = plot?.layout?.shapes || [];
        const hasCrosshair = shapes.some((s) => s && s.name === 'mfc-pin-crosshair');
        if (!xText || !itemsText || /\b(?:NaN|undefined|null)\b/.test(combined)) {
          bad.push({ cid, reason: 'invalid_readout', combined });
        } else if (!nextBtn?.disabled || !latestBtn?.disabled) {
          bad.push({ cid, reason: 'latest_controls_not_disabled' });
        } else if (!hasCrosshair) {
          bad.push({ cid, reason: 'missing_initial_crosshair' });
        }
      }
      return { count: inspectors.length, bad };
    });
    assert.equal(inspectorInitAudit.count, 37, `图表读数条数量不符: ${inspectorInitAudit.count}`);
    assert.deepEqual(inspectorInitAudit.bad, [], `图表初始读数条或定位线异常: ${JSON.stringify(inspectorInitAudit.bad)}`);

    // FSI 历史图：验证 ◀ / ▶ / 最新 按钮、键盘方向键与原有警戒带/参考线 100% 完好保留
    const fsiInitial = await page.evaluate(() => {
      const insp = document.querySelector('[data-inspector-for="fsi-history"]');
      const plot = document.getElementById('fsi-history');
      const shapes = plot?.layout?.shapes || [];
      return {
        pinnedX: insp?.dataset.pinnedX || '',
        pinnedIdx: Number(insp?.dataset.pinnedIndex || '-1'),
        readout: insp?.querySelector('.inspector-readout')?.textContent?.trim() || '',
        shapeCount: shapes.length,
        rectBands: shapes.filter((s) => s.type === 'rect').length,
        guideLines: shapes.filter((s) => s.type === 'line' && s.name !== 'mfc-pin-crosshair').length,
      };
    });
    assert.equal(fsiInitial.rectBands, 3, `FSI 警戒带缺失: ${JSON.stringify(fsiInitial)}`);
    assert.equal(fsiInitial.guideLines, 3, `FSI 60/80/95 阈值线缺失: ${JSON.stringify(fsiInitial)}`);

    // 真实点击 ◀ 步进回退 1 格
    await page.click('[data-inspector-for="fsi-history"] [data-step="-1"]');
    const fsiPrev = await page.evaluate(() => {
      const insp = document.querySelector('[data-inspector-for="fsi-history"]');
      const plot = document.getElementById('fsi-history');
      const shapes = plot?.layout?.shapes || [];
      const crosshair = shapes.find((s) => s && s.name === 'mfc-pin-crosshair');
      return {
        pinnedX: insp?.dataset.pinnedX || '',
        pinnedIdx: Number(insp?.dataset.pinnedIndex || '-1'),
        nextDisabled: Boolean(insp?.querySelector('[data-step="1"]')?.disabled),
        latestDisabled: Boolean(insp?.querySelector('[data-step="latest"]')?.disabled),
        crosshairX: crosshair ? String(crosshair.x0).slice(0, 10) : '',
        rectBands: shapes.filter((s) => s.type === 'rect').length,
        guideLines: shapes.filter((s) => s.type === 'line' && s.name !== 'mfc-pin-crosshair').length,
      };
    });
    assert.equal(fsiPrev.pinnedIdx, fsiInitial.pinnedIdx - 1, 'FSI 点击 ◀ 未严格回退 1 个观测点');
    assert.ok(fsiPrev.pinnedX < fsiInitial.pinnedX, `FSI 日期未向前切换: ${fsiPrev.pinnedX} vs ${fsiInitial.pinnedX}`);
    assert.equal(fsiPrev.crosshairX, fsiPrev.pinnedX, `FSI 定位标线与读数日期不一致: ${fsiPrev.crosshairX} vs ${fsiPrev.pinnedX}`);
    assert.equal(fsiPrev.nextDisabled, false, 'FSI 回退后 ▶ 应可点击');
    assert.equal(fsiPrev.latestDisabled, false, 'FSI 回退后「最新」应可点击');
    assert.equal(fsiPrev.rectBands, 3, 'FSI 步进后 60/80/95 警戒带丢失');
    assert.equal(fsiPrev.guideLines, 3, 'FSI 步进后 60/80/95 参考线丢失');

    // 键盘 ← 再退 1 格，再点 ▶ 前进 1 格，最后点「最新」回到最新日
    await page.locator('[data-chart-panel="fsi-history"]').focus();
    await page.keyboard.press('ArrowLeft');
    const fsiKeyLeftIdx = await page.evaluate(() =>
      Number(document.querySelector('[data-inspector-for="fsi-history"]')?.dataset.pinnedIndex || '-1')
    );
    assert.equal(fsiKeyLeftIdx, fsiInitial.pinnedIdx - 2, '键盘 ArrowLeft 未向前步进');

    await page.click('[data-inspector-for="fsi-history"] [data-step="1"]');
    const fsiNextIdx = await page.evaluate(() =>
      Number(document.querySelector('[data-inspector-for="fsi-history"]')?.dataset.pinnedIndex || '-1')
    );
    assert.equal(fsiNextIdx, fsiInitial.pinnedIdx - 1, '点击 ▶ 未前进 1 格');

    await page.click('[data-inspector-for="fsi-history"] [data-step="latest"]');
    const fsiLatest = await page.evaluate(() => {
      const insp = document.querySelector('[data-inspector-for="fsi-history"]');
      return {
        pinnedX: insp?.dataset.pinnedX || '',
        pinnedIdx: Number(insp?.dataset.pinnedIndex || '-1'),
        latestDisabled: Boolean(insp?.querySelector('[data-step="latest"]')?.disabled),
      };
    });
    assert.equal(fsiLatest.pinnedIdx, fsiInitial.pinnedIdx, '点击「最新」未回到最新观测点');
    assert.equal(fsiLatest.pinnedX, fsiInitial.pinnedX, '点击「最新」日期未恢复最新');
    assert.equal(fsiLatest.latestDisabled, true, '回到最新后「最新」按钮应禁用');

    // 真实点击图表画布区域锁定对应日期（FSI 历史图左侧约 40% 位置）
    const fsiBox = await page.locator('#fsi-history .nsewdrag').boundingBox();
    assert.ok(fsiBox && fsiBox.width > 80, '未能定位 FSI 图表绘图区域');
    await page.mouse.click(fsiBox.x + fsiBox.width * 0.42, fsiBox.y + fsiBox.height * 0.35);
    const fsiClicked = await page.evaluate(() => {
      const insp = document.querySelector('[data-inspector-for="fsi-history"]');
      const plot = document.getElementById('fsi-history');
      const crosshair = (plot?.layout?.shapes || []).find((s) => s && s.name === 'mfc-pin-crosshair');
      return {
        pinnedX: insp?.dataset.pinnedX || '',
        pinnedIdx: Number(insp?.dataset.pinnedIndex || '-1'),
        crosshairX: crosshair ? String(crosshair.x0).slice(0, 10) : '',
      };
    });
    assert.ok(fsiClicked.pinnedIdx < fsiInitial.pinnedIdx - 5, `点击图表区未锁定历史日期: ${JSON.stringify(fsiClicked)}`);
    assert.equal(fsiClicked.crosshairX, fsiClicked.pinnedX, '点击图表后垂直标线未对齐锁定日期');
    await page.click('[data-inspector-for="fsi-history"] [data-step="latest"]');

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

    // 三腿共振同步锁定验证：在准备金周频图点击 ◀，三张图同步回退到同一目标日，保留各自阈值线与定位线
    const fundingBefore = await page.evaluate((ids) =>
      Object.fromEntries(ids.map((id) => {
        const insp = document.querySelector(`[data-inspector-for="${id}"]`);
        return [id, { x: insp?.dataset.pinnedX || '', readout: insp?.querySelector('.inspector-readout')?.textContent?.trim() || '' }];
      })), fundingIds);

    await page.click('[data-inspector-for="funding-reserves-chart"] [data-step="-1"]');
    const fundingAfterStep = await page.evaluate((ids) =>
      Object.fromEntries(ids.map((id) => {
        const insp = document.querySelector(`[data-inspector-for="${id}"]`);
        const plot = document.getElementById(id);
        const shapes = plot?.layout?.shapes || [];
        const crosshair = shapes.find((s) => s && s.name === 'mfc-pin-crosshair');
        const thresholds = shapes.filter((s) => s && s.type === 'line' && s.name !== 'mfc-pin-crosshair').length;
        return [id, {
          x: insp?.dataset.pinnedX || '',
          readout: insp?.querySelector('.inspector-readout')?.textContent?.trim() || '',
          crosshairX: crosshair ? String(crosshair.x0).slice(0, 10) : '',
          thresholds,
        }];
      })), fundingIds);

    for (const id of fundingIds) {
      assert.ok(fundingAfterStep[id].x < fundingBefore[id].x, `${id} 未随三腿步进同步前移: ${JSON.stringify(fundingAfterStep)}`);
      assert.equal(fundingAfterStep[id].crosshairX, fundingAfterStep[id].x, `${id} 定位标线未对齐锁定日期`);
      assert.equal(fundingAfterStep[id].thresholds, 2, `${id} 原有阈值参考线丢失`);
    }
    assert.equal(fundingAfterStep['funding-price-chart'].x, fundingAfterStep['funding-reserves-chart'].x, '三腿价格图与准备金图锁定日未同步');
    assert.equal(fundingAfterStep['funding-tga-chart'].x, fundingAfterStep['funding-reserves-chart'].x, '三腿 TGA 图与准备金图锁定日未同步');

    // 再切到 3Y，点击较早历史位置后再切回 3M，验证锁定日期自动回落至 3M 可视窗口内
    await page.click('#funding-pressure [data-range="3Y"]');
    await page.waitForFunction(() => document.getElementById('funding-pressure')?.dataset.fundingRange === '3Y');
    const priceBox = await page.locator('#funding-price-chart .nsewdrag').boundingBox();
    assert.ok(priceBox && priceBox.width > 80, '未能定位三腿价格图绘图区域');
    await page.mouse.click(priceBox.x + priceBox.width * 0.15, priceBox.y + priceBox.height * 0.45);
    const pinnedOld = await page.evaluate(() =>
      document.querySelector('[data-inspector-for="funding-price-chart"]')?.dataset.pinnedX || ''
    );
    assert.ok(pinnedOld < expectedRanges['3M'][0], `3Y 点击未落到 3M 窗口之外: ${pinnedOld}`);
    await page.click('#funding-pressure [data-range="3M"]');
    await page.waitForFunction(() => document.getElementById('funding-pressure')?.dataset.fundingRange === '3M');
    const pinnedInside3M = await page.evaluate((ids) =>
      ids.map((id) => document.querySelector(`[data-inspector-for="${id}"]`)?.dataset.pinnedX || ''), fundingIds);
    for (const d of pinnedInside3M) {
      assert.ok(d >= expectedRanges['3M'][0] && d <= expectedRanges['3M'][1], `切换 3M 后锁定日越出可视窗口: ${d} vs ${JSON.stringify(expectedRanges['3M'])}`);
    }

    // 恢复 6M（此时三腿已在最新观测点），再在价格图上步进到日历扰动日验证混频周频吸附与 customdata 提示
    await page.click('#funding-pressure [data-range="6M"]');
    await page.waitForFunction(() => document.getElementById('funding-pressure')?.dataset.fundingRange === '6M');
    // 2026-12-04 -> 12-03 -> 12-02 -> 12-01（日历扰动日，且周频准备金/TGA 应吸附至不晚于 12-01 的 2026-11-25）
    for (let i = 0; i < 3; i += 1) {
      await page.click('[data-inspector-for="funding-price-chart"] [data-step="-1"]');
    }
    const mixedSnap = await page.evaluate(() => ({
      priceX: document.querySelector('[data-inspector-for="funding-price-chart"]')?.dataset.pinnedX || '',
      priceNote: document.querySelector('[data-inspector-for="funding-price-chart"] .inspector-note')?.textContent?.trim() || '',
      reservesX: document.querySelector('[data-inspector-for="funding-reserves-chart"]')?.dataset.pinnedX || '',
      tgaX: document.querySelector('[data-inspector-for="funding-tga-chart"]')?.dataset.pinnedX || '',
    }));
    assert.equal(mixedSnap.priceX, '2026-12-01', `价格图步进 3 次未到达日历扰动日: ${JSON.stringify(mixedSnap)}`);
    assert.ok(mixedSnap.priceNote.length > 0, `日历扰动日未在读数条显示 customdata 标注: ${JSON.stringify(mixedSnap)}`);
    assert.equal(mixedSnap.reservesX, '2026-11-25', `周频准备金未吸附到不晚于 2026-12-01 的真实观测日: ${JSON.stringify(mixedSnap)}`);
    assert.equal(mixedSnap.tgaX, '2026-11-25', `周频 TGA 未吸附到不晚于 2026-12-01 的真实观测日: ${JSON.stringify(mixedSnap)}`);

    // 再点 1 次准备金图 ◀，让三腿锁定在更靠里的清晰可见日期供截图审阅
    await page.click('[data-inspector-for="funding-reserves-chart"] [data-step="-1"]');

    // 额外验证非日期横轴图表（linear 行权价 GEX、category 期限 VIX、heatmap CFTC）的 ◀/▶ 步进
    for (const cid of ['gex-spy', 'vix-curve', 'cftc-heat']) {
      const before = await page.evaluate((id) => {
        const insp = document.querySelector(`[data-inspector-for="${id}"]`);
        return { x: insp?.dataset.pinnedX || '', idx: Number(insp?.dataset.pinnedIndex || '-1') };
      }, cid);
      await page.click(`[data-inspector-for="${cid}"] [data-step="-1"]`);
      const after = await page.evaluate((id) => {
        const insp = document.querySelector(`[data-inspector-for="${id}"]`);
        const readout = insp?.querySelector('.inspector-readout')?.textContent?.trim() || '';
        return { x: insp?.dataset.pinnedX || '', idx: Number(insp?.dataset.pinnedIndex || '-1'), readout };
      }, cid);
      assert.equal(after.idx, before.idx - 1, `${cid} 点击 ◀ 未向前步进`);
      assert.notEqual(after.x, before.x, `${cid} 点击 ◀ 后 X 标签未更新`);
      assert.ok(after.readout && !/\b(?:NaN|undefined|null)\b/.test(after.readout), `${cid} 步进后读数异常: ${after.readout}`);
      await page.click(`[data-inspector-for="${cid}"] [data-step="latest"]`);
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

    // 截图 1：桌面端首屏 + 双语卡片 + 传导链 + FSI 图表顶部读数条与 ◀/▶ 按钮（1440px 宽度）
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForTimeout(250);
    const heroEndY = await page.evaluate(() => {
      const fsi = document.getElementById('fsi');
      if (!fsi) return 900;
      const rect = fsi.getBoundingClientRect();
      return Math.min(2300, Math.max(900, Math.ceil(rect.bottom + window.scrollY + 24)));
    });
    await page.setViewportSize({ width: 1440, height: heroEndY });
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'preview-v2-desktop-hero.png'), fullPage: false });

    // 截图 2：桌面端美元融资压力三腿共振点击 ◀ 步进后的同步锁定状态与垂直标线
    const fundingHeight = await page.evaluate(() => {
      const el = document.getElementById('funding-pressure');
      return el ? Math.ceil(el.getBoundingClientRect().height) : 1400;
    });
    await page.setViewportSize({ width: 1440, height: Math.min(2500, fundingHeight + 160) });
    await page.evaluate(() => {
      const el = document.getElementById('funding-pressure');
      if (el) {
        const y = el.getBoundingClientRect().top + window.scrollY - 78;
        window.scrollTo(0, Math.max(0, y));
      }
    });
    await page.waitForTimeout(350);
    await page.locator('#funding-pressure').screenshot({
      path: path.join(SCREENSHOT_DIR, 'preview-v2-desktop-funding-pinned.png'),
    });

    assert.deepEqual(pageErrors, [], `桌面端交互后存在 pageerror: ${pageErrors.join('; ')}`);
    await context.close();

    // 2. 移动端 390x844 验收与截图（含图表读数条与双语标题，零溢出）
    const mobile = await openDashboard(browser, server.url, { width: 390, height: 844 });
    assert.deepEqual(mobile.pageErrors, [], `移动端存在 pageerror: ${mobile.pageErrors.join('; ')}`);
    assert.deepEqual(mobile.consoleErrors, [], `移动端存在 console.error: ${mobile.consoleErrors.join('; ')}`);
    await assertNoHorizontalOverflow(mobile.page, '移动端 390x844');

    const mobileExplainerOk = await mobile.page.evaluate(() => {
      const firstCard = document.querySelector('.metric-card');
      const w = firstCard?.querySelector('[data-line="what"]');
      const c = firstCard?.querySelector('[data-line="current"]');
      const en = firstCard?.querySelector('.card-en');
      return Boolean(w && c && en && w.getBoundingClientRect().height > 0 && c.getBoundingClientRect().height > 0 && en.getBoundingClientRect().height > 0);
    });
    assert.ok(mobileExplainerOk, '移动端首张卡片常驻 2 行白话或英文副标未正常显示');

    // 移动端步进 1 格并滚至 FSI 模块截图（390x844 清晰展示双语标题 + 卡片 + 图表读数条 + ◀/▶/最新）
    await mobile.page.click('[data-inspector-for="fsi-history"] [data-step="-1"]');
    await assertNoHorizontalOverflow(mobile.page, '移动端步进后 390x844');
    await mobile.page.evaluate(() => {
      const el = document.getElementById('fsi');
      if (el) {
        const y = el.getBoundingClientRect().top + window.scrollY - 102;
        window.scrollTo(0, Math.max(0, y));
      }
    });
    await mobile.page.waitForTimeout(300);
    await mobile.page.screenshot({ path: path.join(SCREENSHOT_DIR, 'preview-v2-mobile.png'), fullPage: false });
    await mobile.context.close();

    console.log('PASS test_dashboard_browser.mjs (107 bilingual cards, 37 chart inspectors, click-to-pin + ◀/▶/最新 + 3-leg sync + desktop/mobile 0 overflow, 3 v2 screenshots saved)');
  } finally {
    await browser.close();
    await server.close();
  }
});
