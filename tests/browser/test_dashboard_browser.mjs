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
    async function verifyParallelTracks(page) {
      const overview = page.locator('#parallel-overview');
      const links = overview.locator('a');
      assert.deepEqual(await links.evaluateAll(nodes => nodes.map(node => node.hash)), [
        '#fragility-chain', '#corporate-private-credit', '#ai-capex-sensitivity',
      ]);
      const boxes = await links.evaluateAll(nodes => nodes.map(node => {
        const { x, y, width } = node.getBoundingClientRect();
        return { x, y, width };
      }));
      if (page.viewportSize().width >= 1000) {
        assert.ok(boxes.every(box => box.y === boxes[0].y));
      } else {
        assert.ok(boxes.every((box, i) => box.width > 0 && (!i || box.y > boxes[i - 1].y)));
      }
      for (const id of ['corporate-private-credit', 'ai-capex-sensitivity']) {
        await overview.locator(`a[href="#${id}"]`).click();
        const module = page.locator(`#${id}`);
        const inspector = module.locator(`[data-inspector-for="${id}-relative"]`);
        const plot = module.locator(`#${id}-relative .nsewdrag`);
        const index = async () => Number(await inspector.getAttribute('data-pinned-index'));
        const last = await index();
        const box = await plot.boundingBox();
        await plot.click({ position: { x: box.width * .45, y: box.height * .5 } });
        await page.waitForFunction(({id, last}) =>
          Number(document.querySelector(`[data-inspector-for="${id}-relative"]`).dataset.pinnedIndex) < last,
          { id, last });
        const pinned = await index();
        await inspector.locator('[data-step="-1"]').click();
        assert.equal(await index(), pinned - 1);
        await inspector.locator('[data-step="1"]').click();
        assert.equal(await index(), pinned);
        await inspector.locator('[data-step="latest"]').click();
        assert.equal(await index(), last);
      }
    }

    async function verifyEffectiveYields(page, width) {
      const inspector = page.locator('[data-inspector-for="credit-effective-yields"]');
      const panel = page.locator('#credit-effective-yields');
      await panel.scrollIntoViewIfNeeded();
      assert.deepEqual(await panel.locator('.legendtext').allTextContents(), ['投资级（IG）', '高收益（HY）', 'CCC 及以下']);
      const index = async () => Number(await inspector.getAttribute('data-pinned-index'));
      const latest = await index();
      const plot = panel.locator('.nsewdrag');
      const box = await plot.boundingBox();
      await plot.click({position: {x: box.width * .5, y: box.height * .55}});
      await page.waitForFunction((end) =>
        Number(document.querySelector('[data-inspector-for="credit-effective-yields"]').dataset.pinnedIndex) < end, latest);
      const pinned = await index();
      await inspector.locator('[data-step="-1"]').click();
      assert.equal(await index(), pinned - 1);
      await inspector.locator('[data-step="1"]').click();
      assert.equal(await index(), pinned);
      assert.match(await inspector.innerText(), /%/);
      assert.match(await page.locator('[data-card-id="sector_correlation"]').innerText(), /前日读数·待补验/);
      assert.match(await page.locator('[data-card-id="sector_correlation"]').innerText(), /XLRE/);
      assert.match(await page.locator('[data-card-id="vix_inversion"]').innerText(), /Yahoo 次源同日补齐/);
      await panel.locator('..').screenshot({
        path: path.join(process.env.MFCN_SCREENSHOT_DIR || tmpDir, `effective-yields-${width}.png`),
      });
      await inspector.locator('[data-step="latest"]').click();
      assert.equal(await index(), latest);
    }

    async function verifyNavigationAndToc(page, label) {
      const initNav = await page.evaluate(() => {
        const navIds = Array.from(document.querySelectorAll('.site-header .nav a[href^="#"]'))
          .map((a) => a.getAttribute('href').slice(1));
        const locBar = document.getElementById('location-bar');
        const locRect = locBar ? locBar.getBoundingClientRect() : null;
        const headerRect = document.querySelector('.site-header')?.getBoundingClientRect();
        return {
          navIds,
          locBarHeight: locRect ? Math.round(locRect.height) : 0,
          headerHeight: headerRect ? Math.round(headerRect.height) : 0,
          tocHidden: Boolean(document.getElementById('toc-drawer')?.hidden),
          tocGroups: document.querySelectorAll('#toc-drawer .toc-group').length,
          tocModules: document.querySelectorAll('#toc-drawer [data-toc-module-link]').length,
        };
      });
      assert.deepEqual(
        initNav.navIds,
        ['overview', 'backdrop', 'conditions', 'crowding', 'amplifiers', 'calendar-health'],
        `${label} 顶栏导航不是 6 大区: ${JSON.stringify(initNav.navIds)}`
      );
      assert.ok(
        initNav.locBarHeight >= 32 && initNav.locBarHeight <= 40,
        `${label} 吸顶位置条高度超出紧凑范围 (32-40px): ${initNav.locBarHeight}`
      );
      assert.equal(initNav.tocHidden, true, `${label} 目录抽屉默认应闭合`);
      assert.equal(initNav.tocGroups, 6, `${label} 目录大区数量不符`);
      assert.equal(initNav.tocModules, 26, `${label} 目录模块数量不符`);

      // 打开目录抽屉 -> Esc 键关闭校验
      await page.click('#toc-toggle');
      await page.waitForFunction(() => document.getElementById('toc-drawer')?.hidden === false);
      assert.equal(await page.getAttribute('#toc-toggle', 'aria-expanded'), 'true', `${label} 目录按钮 aria-expanded 未置 true`);
      await page.keyboard.press('Escape');
      await page.waitForFunction(() => document.getElementById('toc-drawer')?.hidden === true);
      assert.equal(await page.getAttribute('#toc-toggle', 'aria-expanded'), 'false', `${label} 按 Esc 关闭目录后 aria-expanded 未复位`);

      // 通过目录抽屉依次跳转 L2 信用 / L3 AI / 日历与健康，断言抽屉自动关闭、位置条同步、顶栏高亮、标题零遮挡
      const hops = [
        { id: 'corporate-private-credit', zoneId: 'conditions', zoneTitle: 'L2 融资与信用', modTitle: '企业与非银信用压力' },
        { id: 'ai-capex-sensitivity', zoneId: 'crowding', zoneTitle: 'L3 拥挤与 AI', modTitle: 'AI 算力与基建融资敏感代理' },
        { id: 'data-health', zoneId: 'calendar-health', zoneTitle: '日历与健康', modTitle: '数据采集源健康与鲜度表' },
      ];
      for (const hop of hops) {
        await page.click('#toc-toggle');
        await page.waitForFunction(() => document.getElementById('toc-drawer')?.hidden === false);
        await page.click(`#toc-drawer [data-toc-module-link="${hop.id}"]`);
        await page.waitForFunction(() => document.getElementById('toc-drawer')?.hidden === true);
        await page.waitForFunction(
          ({ id, zoneId, modTitle }) => {
            const loc = document.getElementById('location-bar');
            const modText = loc?.querySelector('[data-location-module]')?.textContent?.trim() || '';
            const navActive = document.querySelector(`.nav a[href="#${zoneId}"]`)?.classList.contains('is-active');
            const stickyBottom = Math.max(
              document.querySelector('.site-header')?.getBoundingClientRect().bottom || 0,
              loc?.getBoundingClientRect().bottom || 0
            );
            const targetTop = document.getElementById(id)?.getBoundingClientRect().top ?? 9999;
            return (
              loc?.dataset.activeZone === zoneId
              && modText === modTitle
              && Boolean(navActive)
              && targetTop >= stickyBottom - 2
              && targetTop <= stickyBottom + 48
            );
          },
          hop,
          { timeout: 6000 }
        );
        const landing = await page.evaluate((targetId) => {
          const header = document.querySelector('.site-header');
          const locBar = document.getElementById('location-bar');
          const stickyBottom = Math.max(
            header ? header.getBoundingClientRect().bottom : 0,
            locBar ? locBar.getBoundingClientRect().bottom : 0
          );
          const target = document.getElementById(targetId);
          const heading = target?.querySelector('h3');
          const headingRect = heading ? heading.getBoundingClientRect() : null;
          const progressW = parseFloat(document.querySelector('[data-reading-progress]')?.style.width || '0');
          return {
            stickyBottom: Math.round(stickyBottom),
            headingTop: headingRect ? Math.round(headingRect.top) : -999,
            headingBottom: headingRect ? Math.round(headingRect.bottom) : -999,
            viewportH: window.innerHeight,
            zoneText: locBar?.querySelector('[data-location-zone]')?.textContent?.trim() || '',
            modText: locBar?.querySelector('[data-location-module]')?.textContent?.trim() || '',
            progressW,
          };
        }, hop.id);
        assert.equal(landing.zoneText, hop.zoneTitle, `${label} 跳转 ${hop.id} 后位置条大区异常: ${JSON.stringify(landing)}`);
        assert.equal(landing.modText, hop.modTitle, `${label} 跳转 ${hop.id} 后位置条模块异常: ${JSON.stringify(landing)}`);
        assert.ok(
          landing.headingTop >= landing.stickyBottom - 2 && landing.headingBottom <= landing.viewportH,
          `${label} 跳转 ${hop.id} 后标题被吸顶栏遮挡或滚出视口: ${JSON.stringify(landing)}`
        );
        assert.ok(landing.progressW > 0, `${label} 滚动后阅读进度条未增长: ${landing.progressW}`);
      }

      // 滚回顶部后位置条与进度条同步恢复，再点顶栏右上角 health-pill 直达 #data-health
      await page.evaluate(() => window.scrollTo({ top: 0, left: 0, behavior: 'instant' }));
      await page.waitForFunction(() => {
        const loc = document.getElementById('location-bar');
        return loc?.dataset.activeZone === 'overview'
          && loc?.querySelector('[data-location-module]')?.textContent?.trim() === 'AI 每日深度研报';
      });
      await page.click('.site-header a.health-pill[href="#data-health"]');
      await page.waitForFunction(() => {
        const loc = document.getElementById('location-bar');
        const stickyBottom = Math.max(
          document.querySelector('.site-header')?.getBoundingClientRect().bottom || 0,
          loc?.getBoundingClientRect().bottom || 0
        );
        const h3Top = document.querySelector('#data-health h3')?.getBoundingClientRect().top ?? -999;
        return loc?.dataset.activeZone === 'calendar-health' && h3Top >= stickyBottom - 2 && h3Top <= window.innerHeight;
      }, null, { timeout: 6000 });
      await page.evaluate(() => window.scrollTo({ top: 0, left: 0, behavior: 'instant' }));
      await page.waitForFunction(() => document.getElementById('location-bar')?.dataset.activeZone === 'overview');
    }

    async function verifyAiSummaryV3(page, label, { expectThreeCols }) {
      // 1. 初始状态：首屏 10 秒白话层完整可见，第二层 <details class="ai-deep-dive"> 默认闭合
      const initial = await page.evaluate(() => {
        const panel = document.getElementById('ai-summary');
        const headMain = panel?.querySelector('.ai-head-main');
        const h3 = panel?.querySelector('.ai-title-row h3');
        const h3Rect = h3?.getBoundingClientRect();
        const deep = panel?.querySelector('details.ai-deep-dive');
        const lines = Array.from(panel?.querySelectorAll('.ai-line-card') || []).map((el) => {
          const r = el.getBoundingClientRect();
          return {
            id: el.dataset.aiLine || '',
            top: Math.round(r.top),
            left: Math.round(r.left),
            h: Math.round(r.height),
            metric: el.querySelector('.ai-line-metric')?.textContent?.trim() || '',
            oneliner: el.querySelector('.ai-line-oneliner')?.textContent?.trim() || '',
          };
        });
        const watchDirs = Array.from(panel?.querySelectorAll('.ai-watch-item') || []).map((el) => ({
          dir: el.dataset.watchDirection || '',
          h: Math.round(el.getBoundingClientRect().height || 0),
        }));
        const quickParts = ['plain-takeaway', 'regime-tilt', 'three-lines-brief', 'stance', 'watchpoints'].map((key) => {
          const el = panel?.querySelector(`[data-ai-part="${key}"]`);
          return { key, textLen: (el?.textContent?.trim() || '').length, h: Math.round(el?.getBoundingClientRect().height || 0) };
        });
        return {
          exists: Boolean(panel),
          status: panel?.dataset.aiStatus || '',
          schema: panel?.dataset.aiSchema || '',
          h3Text: h3?.textContent?.trim() || '',
          regimeBadge: panel?.querySelector('.ai-regime-badge')?.textContent?.trim() || '',
          overflowX: panel ? panel.scrollWidth > panel.clientWidth + 1 : true,
          headMainW: Math.round(headMain?.getBoundingClientRect().width || 0),
          h3W: Math.round(h3Rect?.width || 0),
          h3H: Math.round(h3Rect?.height || 0),
          deepExists: Boolean(deep),
          deepOpen: Boolean(deep?.open),
          lines,
          watchDirs,
          quickParts,
        };
      });
      assert.ok(initial.exists && initial.status === 'ready' && initial.schema === '3', `${label} #ai-summary v3 属性异常: ${JSON.stringify(initial)}`);
      assert.equal(initial.h3Text, 'AI 每日深度研报');
      assert.equal(initial.regimeBadge, '转谨慎');
      assert.equal(initial.overflowX, false, `${label} #ai-summary 横向溢出`);
      assert.ok(initial.headMainW >= 180 && initial.h3W >= 100 && initial.h3H <= 34, `${label} #ai-summary 标题被挤压: ${JSON.stringify(initial)}`);
      assert.equal(initial.deepExists, true, `${label} 缺少 <details class="ai-deep-dive">`);
      assert.equal(initial.deepOpen, false, `${label} <details class="ai-deep-dive"> 默认必须闭合`);
      assert.deepEqual(initial.lines.map((l) => l.id), ['funding', 'credit', 'ai_equity']);
      assert.deepEqual(initial.watchDirs.map((w) => w.dir), ['up', 'down', 'watch']);
      for (const p of initial.quickParts) {
        assert.ok(p.textLen > 0 && p.h > 0, `${label} AI 首屏白话层段 ${p.key} 未显示: ${JSON.stringify(p)}`);
      }
      if (expectThreeCols) {
        assert.ok(
          Math.abs(initial.lines[0].top - initial.lines[1].top) <= 4 && Math.abs(initial.lines[1].top - initial.lines[2].top) <= 4,
          `${label} 三线速览卡在桌面端应 3 列并排: ${JSON.stringify(initial.lines)}`
        );
      } else {
        assert.ok(
          initial.lines[1].top > initial.lines[0].top && initial.lines[2].top > initial.lines[1].top,
          `${label} 三线速览卡在窄屏应纵向单列堆叠: ${JSON.stringify(initial.lines)}`
        );
      }

      // 2. 点击展开第二层 -> 校验专业摘要、3 节拆解、升降档条件、口径与免责声明全部可见
      await page.click('#ai-summary details.ai-deep-dive > summary');
      await page.waitForFunction(() => document.querySelector('#ai-summary details.ai-deep-dive')?.open === true);
      const expanded = await page.evaluate(() => {
        const panel = document.getElementById('ai-summary');
        const downEl = panel?.querySelector('.ai-cond-down');
        const upEl = panel?.querySelector('.ai-cond-up');
        const downRect = downEl?.getBoundingClientRect();
        const upRect = upEl?.getBoundingClientRect();
        const sections = Array.from(panel?.querySelectorAll('.ai-section-card') || []).map((card) => ({
          id: card.dataset.aiSection || '',
          num: card.querySelector('.ai-sec-num')?.textContent?.trim() || '',
          title: card.querySelector('.ai-sec-title')?.textContent?.trim() || '',
          bodyLen: (card.querySelector('.ai-sec-body')?.textContent?.trim() || '').length,
          h: Math.round(card.getBoundingClientRect().height || 0),
        }));
        const deepParts = ['headline', 'downgrade-conditions', 'upgrade-conditions', 'sections', 'data-caveats', 'disclaimer'].map((key) => {
          const el = panel?.querySelector(`[data-ai-part="${key}"]`);
          return { key, textLen: (el?.textContent?.trim() || '').length, h: Math.round(el?.getBoundingClientRect().height || 0) };
        });
        return {
          condSideBySide: Boolean(
            downRect && upRect
            && Math.abs(downRect.top - upRect.top) <= 4
            && upRect.left >= downRect.right - 2
            && Math.abs(downRect.height - upRect.height) <= 4
          ),
          condStacked: Boolean(downRect && upRect && upRect.top >= downRect.bottom - 2),
          downItems: downEl?.querySelectorAll('.ai-cond-list li').length || 0,
          upItems: upEl?.querySelectorAll('.ai-cond-list li').length || 0,
          sections,
          deepParts,
          overflowX: panel ? panel.scrollWidth > panel.clientWidth + 1 : true,
        };
      });
      assert.equal(expanded.overflowX, false, `${label} 展开 AI 深度拆解后发生横向溢出`);
      if (expectThreeCols) {
        assert.equal(expanded.condSideBySide, true, `${label} 双向改判卡未等高并排`);
      } else {
        assert.equal(expanded.condStacked, true, `${label} 双向改判卡在窄屏未堆叠单列`);
      }
      assert.ok(expanded.downItems >= 2 && expanded.upItems >= 2);
      assert.deepEqual(expanded.sections.map((s) => s.id), ['funding', 'equity_dark_pool', 'credit_calendar']);
      assert.deepEqual(expanded.sections.map((s) => s.num), ['01', '02', '03']);
      for (const sec of expanded.sections) {
        assert.ok(sec.title.length > 0 && sec.bodyLen >= 60 && sec.h > 40, `${label} 分节显示异常: ${JSON.stringify(sec)}`);
      }
      for (const p of expanded.deepParts) {
        assert.ok(p.textLen > 0 && p.h > 0, `${label} 展开后缺少段 ${p.key}: ${JSON.stringify(p)}`);
      }

      // 3. 再次点击折叠恢复默认收起态
      await page.click('#ai-summary details.ai-deep-dive > summary');
      await page.waitForFunction(() => document.querySelector('#ai-summary details.ai-deep-dive')?.open === false);
    }

    async function verifyFragilityChainDesktop(page) {
      const readChainDesktop = () =>
        page.evaluate(() => {
          const sec = document.getElementById('fragility-chain');
          const panel = document.getElementById('chain-detail-panel');
          const btn = document.getElementById('chain-expand-all');
          const cards = Array.from(sec?.querySelectorAll('.chain-steps .stage-card') || []);
          const heights = cards.map((c) => Math.round(c.getBoundingClientRect().height * 10) / 10);
          const tops = cards.map((c) => Math.round(c.getBoundingClientRect().top));
          const inlineDetailsHidden = cards.every((c) => {
            const d = c.querySelector('details.stage-detail');
            return !d || getComputedStyle(d).display === 'none';
          });
          const panelRect = panel ? panel.getBoundingClientRect() : null;
          const visiblePanes = Array.from(panel?.querySelectorAll('[data-chain-pane]') || [])
            .filter((el) => !el.hidden && el.getBoundingClientRect().height > 0)
            .map((el) => ({
              idx: el.dataset.chainPane,
              groupHeadVisible: getComputedStyle(el.querySelector('.chain-group-head')).display !== 'none',
              cards: Array.from(el.querySelectorAll('.chain-signal-card')).map((sc) => {
                const r = sc.getBoundingClientRect();
                return { top: Math.round(r.top), left: Math.round(r.left), width: Math.round(r.width), height: Math.round(r.height) };
              }),
            }));
          return {
            enhanced: sec?.dataset.chainEnhanced || '',
            mode: sec?.dataset.chainMode || '',
            selectedStage: sec?.dataset.selectedStage || '',
            heights,
            heightDiff: heights.length ? Math.max(...heights) - Math.min(...heights) : 999,
            sameRow: tops.length === 5 && Math.max(...tops) - Math.min(...tops) <= 2,
            inlineDetailsHidden,
            expandBtnVisible: Boolean(btn && btn.getBoundingClientRect().height > 0),
            expandBtnText: btn?.textContent?.trim() || '',
            expandBtnExpanded: btn?.getAttribute('aria-expanded') || '',
            panelHidden: Boolean(panel?.hidden),
            panelMode: panel?.dataset.panelMode || '',
            panelWidth: panelRect ? Math.round(panelRect.width) : 0,
            panelHeight: panelRect ? Math.round(panelRect.height) : 0,
            panelTitle: panel?.querySelector('[data-chain-head-single]')?.textContent?.replace(/\s+/g, ' ').trim() || '',
            selectedCards: cards.filter((c) => c.classList.contains('is-selected')).map((c) => c.dataset.stageIndex),
            selectedCue: cards.find((c) => c.classList.contains('is-selected'))?.querySelector('[data-stage-cue]')?.textContent?.trim() || '',
            visiblePanes,
          };
        });

      await page.locator('#fragility-chain').scrollIntoViewIfNeeded();
      const init = await readChainDesktop();
      assert.equal(init.enhanced, 'true', '桌面端传导链未启用增强模式');
      assert.equal(init.mode, 'closed', '桌面端传导链明细面板默认应收起');
      assert.equal(init.panelHidden, true, '桌面端 #chain-detail-panel 默认必须 hidden');
      assert.equal(init.expandBtnVisible, true, '桌面端「展开全部明细」按钮未显示');
      assert.equal(init.expandBtnExpanded, 'false');
      assert.equal(init.inlineDetailsHidden, true, '桌面端卡内 <details.stage-detail> 未隐藏');
      assert.equal(init.sameRow, true, `桌面端 5 张阶段卡未单行并排: ${JSON.stringify(init)}`);
      assert.ok(init.heightDiff <= 4, `桌面端初始 5 卡高度差超过 4px: ${JSON.stringify(init.heights)}`);

      // 点击阶段 0 -> 5 卡仍等高（差 <= 4px），下方整行宽幅面板显示阶段 0 的 4 项横排子信号
      await page.click('#fragility-chain .stage-card[data-stage-index="0"]');
      const stage0 = await readChainDesktop();
      assert.equal(stage0.mode, 'single');
      assert.equal(stage0.panelHidden, false, '点击阶段 0 后宽幅明细面板未显示');
      assert.ok(stage0.panelWidth >= 1000 && stage0.panelHeight > 80, `宽幅明细面板尺寸异常: ${JSON.stringify(stage0)}`);
      assert.ok(stage0.heightDiff <= 4, `点击阶段 0 后 5 卡高度差超过 4px: ${JSON.stringify(stage0.heights)}`);
      assert.deepEqual(stage0.selectedCards, ['0']);
      assert.equal(stage0.selectedCue, '正在查看');
      assert.ok(stage0.panelTitle.includes('阶段 0') && stage0.panelTitle.includes('背景'), `面板标题异常: ${stage0.panelTitle}`);
      assert.equal(stage0.visiblePanes.length, 1);
      assert.equal(stage0.visiblePanes[0].idx, '0');
      assert.equal(stage0.visiblePanes[0].groupHeadVisible, false, '单阶段模式下不应重复显示分组头');
      assert.equal(stage0.visiblePanes[0].cards.length, 4);
      assert.ok(
        new Set(stage0.visiblePanes[0].cards.map((c) => c.left)).size >= 2,
        `阶段 0 子信号未横排多列展示: ${JSON.stringify(stage0.visiblePanes[0].cards)}`
      );

      // 点击阶段 1 -> 切换至阶段 1，5 卡依然齐整等高
      await page.click('#fragility-chain .stage-card[data-stage-index="1"]');
      const stage1 = await readChainDesktop();
      assert.equal(stage1.mode, 'single');
      assert.equal(stage1.panelHidden, false);
      assert.ok(stage1.heightDiff <= 4, `点击阶段 1 后 5 卡高度差超过 4px: ${JSON.stringify(stage1.heights)}`);
      assert.deepEqual(stage1.selectedCards, ['1']);
      assert.equal(stage1.selectedCue, '正在查看');
      assert.ok(stage1.panelTitle.includes('阶段 1') && stage1.panelTitle.includes('回购承压'), `阶段 1 面板标题异常: ${stage1.panelTitle}`);
      assert.equal(stage1.visiblePanes.length, 1);
      assert.equal(stage1.visiblePanes[0].idx, '1');
      assert.equal(stage1.visiblePanes[0].cards.length, 4);

      // 键盘回车再次激活同一张阶段卡 -> 收起；空格 -> 重新打开
      await page.locator('#fragility-chain .stage-card[data-stage-index="1"]').focus();
      await page.keyboard.press('Enter');
      const afterKeyClose = await readChainDesktop();
      assert.equal(afterKeyClose.panelHidden, true, '键盘 Enter 再次激活阶段 1 未收起面板');
      await page.keyboard.press(' ');
      const afterKeyOpen = await readChainDesktop();
      assert.equal(afterKeyOpen.panelHidden, false, '键盘 Space 未展开阶段 1 面板');
      assert.deepEqual(afterKeyOpen.selectedCards, ['1']);

      // 点击「展开全部明细」-> 5 个阶段分组全可见，5 卡保持等高
      await page.click('#chain-expand-all');
      const allOpen = await readChainDesktop();
      assert.equal(allOpen.mode, 'all');
      assert.equal(allOpen.panelHidden, false);
      assert.equal(allOpen.expandBtnExpanded, 'true');
      assert.ok(allOpen.expandBtnText.includes('收起全部'), `全部展开按钮文案未切换: ${allOpen.expandBtnText}`);
      assert.ok(allOpen.heightDiff <= 4, `全部展开态下 5 卡高度差超过 4px: ${JSON.stringify(allOpen.heights)}`);
      assert.deepEqual(allOpen.visiblePanes.map((p) => p.idx), ['0', '1', '2', '3', '4']);
      assert.ok(allOpen.visiblePanes.every((p) => p.groupHeadVisible && p.cards.length >= 4), `全部展开态分组显示异常: ${JSON.stringify(allOpen.visiblePanes)}`);
      await assertNoHorizontalOverflow(page, '桌面端传导链全部展开态 1440x900');

      // 点击「收起」按钮 -> 面板隐藏、按钮复位
      await page.click('#chain-detail-panel [data-chain-action="close"]');
      const closed = await readChainDesktop();
      assert.equal(closed.mode, 'closed');
      assert.equal(closed.panelHidden, true, '点击「收起」后面板未隐藏');
      assert.equal(closed.expandBtnExpanded, 'false');
      assert.ok(closed.expandBtnText.includes('展开全部明细'));
    }

    async function verifyFragilityChainMobile(page) {
      await page.locator('#fragility-chain').scrollIntoViewIfNeeded();
      const before = await page.evaluate(() => {
        const panel = document.getElementById('chain-detail-panel');
        const expandBtn = document.getElementById('chain-expand-all');
        const foots = Array.from(document.querySelectorAll('#fragility-chain .stage-card-foot'));
        const details = Array.from(document.querySelectorAll('#fragility-chain details.stage-detail'));
        return {
          panelDisplay: panel ? getComputedStyle(panel).display : 'none',
          expandBtnDisplay: expandBtn ? getComputedStyle(expandBtn).display : 'none',
          footsHidden: foots.every((el) => getComputedStyle(el).display === 'none'),
          detailCount: details.length,
          detailsVisible: details.every((d) => getComputedStyle(d).display !== 'none' && d.getBoundingClientRect().height > 0),
          allClosed: details.every((d) => !d.open),
        };
      });
      assert.equal(before.panelDisplay, 'none', '移动端桌面宽幅明细面板必须隐藏');
      assert.equal(before.expandBtnDisplay, 'none', '移动端桌面切换按钮必须隐藏');
      assert.equal(before.footsHidden, true, '移动端桌面底部操作条必须隐藏');
      assert.equal(before.detailCount, 5);
      assert.equal(before.detailsVisible, true, '移动端卡内 <details.stage-detail> 未显示');
      assert.equal(before.allClosed, true, '移动端卡内 <details.stage-detail> 初始应折叠');

      await page.click('#fragility-chain .stage-card[data-stage-index="1"] details.stage-detail > summary');
      const expanded = await page.evaluate(() => {
        const d1 = document.querySelector('#fragility-chain .stage-card[data-stage-index="1"] details.stage-detail');
        const panel = document.getElementById('chain-detail-panel');
        const sigItems = Array.from(d1?.querySelectorAll('.stage-signals li') || []);
        return {
          open: Boolean(d1?.open),
          panelDisplay: panel ? getComputedStyle(panel).display : 'none',
          visibleSignals: sigItems.filter((li) => li.getBoundingClientRect().height > 0).length,
          overflow: document.documentElement.scrollWidth > document.documentElement.clientWidth,
        };
      });
      assert.equal(expanded.open, true, '移动端点击阶段 1 子信号明细未能就地展开');
      assert.equal(expanded.panelDisplay, 'none', '移动端展开卡内明细不应显示桌面共享面板');
      assert.equal(expanded.visibleSignals, 4, `移动端阶段 1 展开子信号数异常: ${expanded.visibleSignals}`);
      assert.equal(expanded.overflow, false, '移动端展开传导链明细后发生横向溢出');
      await assertNoHorizontalOverflow(page, '移动端传导链就地展开 390x844');

      // 收回阶段 1 明细恢复初始态
      await page.click('#fragility-chain .stage-card[data-stage-index="1"] details.stage-detail > summary');
    }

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
    await verifyEffectiveYields(page, 1440);
    await verifyParallelTracks(page);

    // 全页 DOM 零重复 [id] 校验
    const dupIdsDesktop = await page.evaluate(() => {
      const counts = new Map();
      for (const el of document.querySelectorAll('[id]')) {
        counts.set(el.id, (counts.get(el.id) || 0) + 1);
      }
      return Array.from(counts.entries()).filter(([, n]) => n > 1);
    });
    assert.deepEqual(dupIdsDesktop, [], `存在重复 HTML id: ${JSON.stringify(dupIdsDesktop)}`);

    // 1440px 桌面端（含 5 列网格）所有卡片标题宽度 >= 135px 且 .summary-band .micro-tag 不越界
    const desktopLayoutAudit = await page.evaluate(() => {
      const narrowHeadings = Array.from(document.querySelectorAll('.metric-card'))
        .map((c) => ({ id: c.dataset.cardId, w: Math.round(c.querySelector('.card-heading h4')?.getBoundingClientRect().width || 0) }))
        .filter((item) => item.w < 135);
      const band = document.querySelector('#recovery .summary-band');
      const tag = band?.querySelector('.micro-tag');
      const bandRight = band ? band.getBoundingClientRect().right : 0;
      const tagRight = tag ? tag.getBoundingClientRect().right : 0;
      return { narrowHeadings, bandRight, tagRight };
    });
    assert.deepEqual(desktopLayoutAudit.narrowHeadings, [], `桌面端卡片标题被挤压 (<135px): ${JSON.stringify(desktopLayoutAudit.narrowHeadings)}`);
    assert.ok(desktopLayoutAudit.tagRight <= desktopLayoutAudit.bandRight + 0.5, `桌面端 .summary-band .micro-tag 溢出右边界: ${JSON.stringify(desktopLayoutAudit)}`);

    // AI 每日深度研报面板（桌面端 1440x900，Schema v3 双层研报）+ 五阶段传导链宽幅面板 + 6 大区导航与目录抽屉验收
    await verifyAiSummaryV3(page, '桌面端 1440x900', { expectThreeCols: true });
    await verifyFragilityChainDesktop(page);
    await verifyNavigationAndToc(page, '桌面端 1440x900');

    // 全部 123 张卡片可见、含常驻 2 行白话及专业英文术语副标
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
    assert.equal(cardAudit.count, 123, `卡片数量不符: ${cardAudit.count}`);
    assert.deepEqual(cardAudit.broken, [], `存在卡片白话或英文副标异常: ${JSON.stringify(cardAudit.broken)}`);
    assert.ok(cardAudit.modEnCount >= 24, `模块英文副标数量不足: ${cardAudit.modEnCount}`);
    assert.equal(cardAudit.zoneEnCount, 6, `章节英文副标数量不足: ${cardAudit.zoneEnCount}`);
    assert.equal(cardAudit.stageEnCount, 5, `五阶段传导链英文副标数量不足: ${cardAudit.stageEnCount}`);

    // 全站 44 张非空图表初始即显示最新观测读数条（无 NaN/undefined）且含垂直定位标线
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
    assert.equal(inspectorInitAudit.count, 44, `图表读数条数量不符: ${inspectorInitAudit.count}`);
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

    // 双 Y 轴图表（dark-pool-dix-chart）：验证左轴不被 SPX 拉爆、yaxis2 锁定与点击/步进同步更新
    const readDixState = () =>
      page.evaluate(() => {
        const plot = document.getElementById('dark-pool-dix-chart');
        const insp = document.querySelector('[data-inspector-for="dark-pool-dix-chart"]');
        const yRange = plot?._fullLayout?.yaxis?.range || plot?.layout?.yaxis?.range || [];
        const y2Range = plot?._fullLayout?.yaxis2?.range || plot?.layout?.yaxis2?.range || [];
        const primaryOverlay = (plot?.data || []).find((tr) => tr && tr.name === '__mfc_pin_marker__');
        const secondaryOverlay = (plot?.data || []).find((tr) => tr && tr.name === '__mfc_pin_marker_y2__');
        return {
          hasSvg: Boolean(plot && plot.querySelector('svg.main-svg')),
          pinnedX: insp?.dataset.pinnedX || '',
          pinnedIdx: Number(insp?.dataset.pinnedIndex || '-1'),
          readout: insp?.querySelector('.inspector-readout')?.textContent?.trim() || '',
          yMax: Number(yRange[1]),
          y2Min: Number(y2Range[0]),
          y2Fixed: plot?.layout?.yaxis2?.fixedrange,
          primaryYMax: primaryOverlay ? Math.max(...(primaryOverlay.y || [0])) : NaN,
          secondaryYAxis: secondaryOverlay?.yaxis || '',
          secondaryYLen: secondaryOverlay?.y?.length || 0,
        };
      });

    const dixInit = await readDixState();
    assert.ok(dixInit.hasSvg, 'dark-pool-dix-chart 未渲染 SVG');
    assert.ok(Number.isFinite(dixInit.yMax) && dixInit.yMax < 100, `DIX 左 Y 轴被 SPX 拉爆: ${JSON.stringify(dixInit)}`);
    assert.ok(Number.isFinite(dixInit.y2Min) && dixInit.y2Min > 500, `DIX 右 Y 轴 SPX 范围异常: ${JSON.stringify(dixInit)}`);
    assert.equal(dixInit.y2Fixed, true, 'DIX 右 Y 轴未设置 fixedrange=true');
    assert.ok(dixInit.primaryYMax < 100, `DIX 主轴高亮点混入 SPX 数值: ${JSON.stringify(dixInit)}`);
    assert.equal(dixInit.secondaryYAxis, 'y2', `DIX 副轴高亮点未绑定 y2: ${JSON.stringify(dixInit)}`);
    assert.equal(dixInit.secondaryYLen, 1, `DIX 副轴高亮点数量异常: ${JSON.stringify(dixInit)}`);
    assert.ok(dixInit.readout.includes('%') && dixInit.readout.includes('点'), `DIX 初始读数条格式异常: ${dixInit.readout}`);

    // 点击 ◀ 步进 -> ▶ 前进 -> 点击画布锁点 -> 点击「最新」复位
    await page.click('[data-inspector-for="dark-pool-dix-chart"] [data-step="-1"]');
    const dixPrev = await readDixState();
    assert.equal(dixPrev.pinnedIdx, dixInit.pinnedIdx - 1, 'DIX 点击 ◀ 未回退 1 格');
    assert.ok(dixPrev.pinnedX < dixInit.pinnedX, `DIX 日期未前移: ${dixPrev.pinnedX} vs ${dixInit.pinnedX}`);
    assert.ok(dixPrev.yMax < 100, `DIX 步进后左 Y 轴失真: ${JSON.stringify(dixPrev)}`);
    assert.ok(dixPrev.readout.includes('%') && dixPrev.readout.includes('点') && !/\b(?:NaN|undefined|null)\b/.test(dixPrev.readout));

    await page.click('[data-inspector-for="dark-pool-dix-chart"] [data-step="1"]');
    const dixNext = await readDixState();
    assert.equal(dixNext.pinnedIdx, dixInit.pinnedIdx, 'DIX 点击 ▶ 未恢复到最新格');
    assert.ok(dixNext.yMax < 100, `DIX ▶ 后左 Y 轴失真: ${JSON.stringify(dixNext)}`);

    await page.locator('#dark-pool-dix-chart').scrollIntoViewIfNeeded();
    const dixBox = await page.locator('#dark-pool-dix-chart .nsewdrag').boundingBox();
    assert.ok(dixBox && dixBox.width > 100, '未能定位 DIX 绘图区域');
    await page.mouse.click(dixBox.x + dixBox.width * 0.45, dixBox.y + dixBox.height * 0.45);
    const dixClicked = await readDixState();
    assert.ok(dixClicked.pinnedIdx < dixInit.pinnedIdx - 5, `DIX 点击画布未锁定历史日期: ${JSON.stringify(dixClicked)}`);
    assert.ok(dixClicked.yMax < 100, `DIX 点击画布后左 Y 轴被 SPX 拉爆: ${JSON.stringify(dixClicked)}`);
    assert.equal(dixClicked.y2Fixed, true, 'DIX 点击画布后 yaxis2.fixedrange 丢失');
    assert.ok(dixClicked.readout.includes('%') && dixClicked.readout.includes('点'), `DIX 点击后读数缺失: ${dixClicked.readout}`);

    await page.click('[data-inspector-for="dark-pool-dix-chart"] [data-step="latest"]');
    const dixReset = await readDixState();
    assert.equal(dixReset.pinnedIdx, dixInit.pinnedIdx, 'DIX 点击「最新」未复位');
    assert.ok(dixReset.yMax < 100, `DIX 复位后左 Y 轴失真: ${JSON.stringify(dixReset)}`);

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
    await page.screenshot({ path: path.join(tmpDir, 'preview-v2-desktop-hero.png'), fullPage: false });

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
      path: path.join(tmpDir, 'preview-v2-desktop-funding-pinned.png'),
    });

    assert.deepEqual(pageErrors, [], `桌面端交互后存在 pageerror: ${pageErrors.join('; ')}`);
    await context.close();

    // 2. 移动端 390x844 验收、防迷路导航、AI v3 双层研报、传导链就地展开、双 Bug 强回归门禁
    const mobile = await openDashboard(browser, server.url, { width: 390, height: 844 });
    await verifyAiSummaryV3(mobile.page, '移动端 390x844', { expectThreeCols: false });
    await verifyFragilityChainMobile(mobile.page);
    await verifyNavigationAndToc(mobile.page, '移动端 390x844');
    await verifyEffectiveYields(mobile.page, 390);
    await verifyParallelTracks(mobile.page);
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

    // 门禁 1（Bug 1 回归）：反复模拟 iOS 上下滚动 + window resize（地址栏显隐），断言图表绝不被压扁且图例无滚动条
    for (const scrollY of [360, 1100, 2300, 3600, 2100, 900, 0]) {
      await mobile.page.evaluate((y) => {
        window.scrollTo({ top: y, left: 0, behavior: 'instant' });
        window.dispatchEvent(new Event('resize'));
      }, scrollY);
      await mobile.page.waitForTimeout(60);
    }
    await mobile.page.evaluate(() => {
      for (let i = 0; i < 6; i += 1) {
        window.dispatchEvent(new Event('resize'));
      }
    });
    await mobile.page.waitForTimeout(250);

    const mobileHeightAudit = await mobile.page.evaluate(() => {
      const coreIds = ['fsi-history', 'fsi-comparison', 'lpi-history', 'funding-price-chart', 'dark-pool-dix-chart'];
      const allIds = Array.from(document.querySelectorAll('.plot[data-chart-id]')).map((el) => el.dataset.chartId);
      const inspectChart = (id) => {
        const el = document.getElementById(id);
        const containerRect = el ? el.getBoundingClientRect() : null;
        const plotAreaEl = el?.querySelector('.cartesianlayer .subplot .plot')
          || el?.querySelector('.cartesianlayer .plot')
          || el?.querySelector('.cartesianlayer .xy')
          || el?.querySelector('.nsewdrag');
        const plotRect = plotAreaEl ? plotAreaEl.getBoundingClientRect() : null;
        const nsewEl = el?.querySelector('.nsewdrag');
        const nsewRect = nsewEl ? nsewEl.getBoundingClientRect() : null;
        const sb = el?.querySelector('.legend .scrollbar');
        const sbRect = sb ? sb.getBoundingClientRect() : null;
        const sbStyle = sb ? getComputedStyle(sb) : null;
        const hasVisibleScrollbar = Boolean(
          sb && sbRect && (sbRect.width > 0.5 && sbRect.height > 0.5)
          && sbStyle?.display !== 'none' && sbStyle?.visibility !== 'hidden'
        );
        const touchAction = nsewEl ? getComputedStyle(nsewEl).touchAction : '';
        const cursor = nsewEl ? getComputedStyle(nsewEl).cursor : '';
        return {
          id,
          containerHeight: containerRect ? Math.round(containerRect.height) : 0,
          plotAreaHeight: Math.round(Math.max(plotRect?.height || 0, nsewRect?.height || 0)),
          layoutSizeH: Math.round(el?._fullLayout?._size?.h || 0),
          hasVisibleScrollbar,
          touchAction,
          cursor,
          dragmode: el?.layout?.dragmode,
          xFixedRange: el?.layout?.xaxis?.fixedrange,
          yFixedRange: el?.layout?.yaxis?.fixedrange,
        };
      };
      return {
        core: coreIds.map(inspectChart),
        all: allIds.map(inspectChart),
      };
    });

    for (const item of mobileHeightAudit.core) {
      assert.ok(
        item.containerHeight >= 220,
        `移动端 ${item.id} 容器高度压扁 (<220px): ${JSON.stringify(item)}`
      );
      assert.ok(
        item.plotAreaHeight >= 110 && item.layoutSizeH >= 110,
        `移动端 ${item.id} 绘图区高度压扁 (<110px): ${JSON.stringify(item)}`
      );
      assert.equal(
        item.hasVisibleScrollbar,
        false,
        `移动端 ${item.id} 图例出现溢出滚动条: ${JSON.stringify(item)}`
      );
      assert.equal(item.touchAction, 'pan-y', `移动端 ${item.id} 未设置 touch-action: pan-y: ${item.touchAction}`);
      assert.equal(item.cursor, 'pointer', `移动端 ${item.id} 未设置 pointer 光标: ${item.cursor}`);
      assert.equal(item.dragmode, false, `移动端 ${item.id} dragmode 未关闭`);
      assert.equal(item.xFixedRange, true, `移动端 ${item.id} xaxis.fixedrange 未锁定`);
      assert.equal(item.yFixedRange, true, `移动端 ${item.id} yaxis.fixedrange 未锁定`);
    }
    // 全站 37 张图同样零压扁、零图例滚动条
    for (const item of mobileHeightAudit.all) {
      assert.ok(item.containerHeight >= 220, `移动端全站巡检 ${item.id} 容器高度异常: ${JSON.stringify(item)}`);
      assert.ok(item.plotAreaHeight >= 110, `移动端全站巡检 ${item.id} 绘图区高度异常: ${JSON.stringify(item)}`);
      assert.equal(item.hasVisibleScrollbar, false, `移动端全站巡检 ${item.id} 存在图例滚动条: ${JSON.stringify(item)}`);
    }

    // 移动端步进 1 格并截取 v3 手机端 FSI + 利差双图验证截图（390x844）
    await mobile.page.click('[data-inspector-for="fsi-history"] [data-step="-1"]');
    await assertNoHorizontalOverflow(mobile.page, '移动端步进后 390x844');
    await mobile.page.evaluate(() => {
      const panel = document.querySelector('[data-chart-panel="fsi-history"]');
      const header = document.querySelector('.site-header');
      if (panel) {
        const headerH = header ? Math.ceil(header.getBoundingClientRect().height) : 96;
        const y = panel.getBoundingClientRect().top + window.scrollY - headerH - 8;
        window.scrollTo({ top: Math.max(0, y), left: 0, behavior: 'instant' });
      }
    });
    await mobile.page.waitForTimeout(200);
    await mobile.page.screenshot({ path: path.join(tmpDir, 'preview-v3-mobile-fsi.png'), fullPage: false });

    // 门禁 2（Bug 2 回归）：在 lpi-history 上模拟水平/斜向拖拽，断言 xaxis.range 不变形且无 .zoomlayer .zoombox
    await mobile.page.evaluate(() => {
      const panel = document.querySelector('[data-chart-panel="lpi-history"]');
      const header = document.querySelector('.site-header');
      if (panel) {
        const headerH = header ? Math.ceil(header.getBoundingClientRect().height) : 96;
        const y = panel.getBoundingClientRect().top + window.scrollY - headerH - 8;
        window.scrollTo({ top: Math.max(0, y), left: 0, behavior: 'instant' });
      }
    });
    await mobile.page.waitForTimeout(200);

    const lpiBeforeDrag = await mobile.page.evaluate(() => {
      const plot = document.getElementById('lpi-history');
      const insp = document.querySelector('[data-inspector-for="lpi-history"]');
      const r = plot?.layout?.xaxis?.range || [];
      return {
        range: r.map((v) => String(v).slice(0, 10)),
        pinnedX: insp?.dataset.pinnedX || '',
      };
    });
    assert.equal(lpiBeforeDrag.range.length, 2, `LPI 缺少初始 xaxis.range: ${JSON.stringify(lpiBeforeDrag)}`);

    const lpiBox = await mobile.page.locator('#lpi-history .nsewdrag').boundingBox();
    assert.ok(lpiBox && lpiBox.width > 120 && lpiBox.height >= 110, `LPI 绘图区尺寸异常: ${JSON.stringify(lpiBox)}`);
    await mobile.page.mouse.move(lpiBox.x + lpiBox.width * 0.30, lpiBox.y + lpiBox.height * 0.42);
    await mobile.page.mouse.down();
    await mobile.page.mouse.move(lpiBox.x + lpiBox.width * 0.70, lpiBox.y + lpiBox.height * 0.62, { steps: 10 });
    const zoomBoxDuringDrag = await mobile.page.locator('#lpi-history .zoomlayer .zoombox').count();
    await mobile.page.mouse.up();
    await mobile.page.waitForTimeout(200);

    const lpiAfterDrag = await mobile.page.evaluate(() => {
      const plot = document.getElementById('lpi-history');
      const insp = document.querySelector('[data-inspector-for="lpi-history"]');
      const r = plot?.layout?.xaxis?.range || [];
      return {
        range: r.map((v) => String(v).slice(0, 10)),
        pinnedX: insp?.dataset.pinnedX || '',
        zoomBoxes: document.querySelectorAll('#lpi-history .zoomlayer .zoombox').length,
      };
    });
    assert.equal(zoomBoxDuringDrag, 0, 'LPI 拖拽过程中出现了灰色框选缩放框 .zoombox');
    assert.equal(lpiAfterDrag.zoomBoxes, 0, 'LPI 拖拽结束后残留 .zoombox');
    assert.deepEqual(
      lpiAfterDrag.range,
      lpiBeforeDrag.range,
      `LPI 拖拽后 xaxis.range 发生缩放变形: ${JSON.stringify(lpiAfterDrag.range)} vs ${JSON.stringify(lpiBeforeDrag.range)}`
    );
    assert.equal(
      lpiAfterDrag.pinnedX,
      lpiBeforeDrag.pinnedX,
      `LPI 拖拽误触发了锁定日期变更: ${lpiAfterDrag.pinnedX} vs ${lpiBeforeDrag.pinnedX}`
    );

    // 移开鼠标指针避免 hover 提示框遮挡曲线，再截取 v3 手机端拖拽测试后的 LPI 视图（390x844）
    await mobile.page.mouse.move(8, 8);
    await mobile.page.waitForTimeout(120);
    await mobile.page.screenshot({ path: path.join(tmpDir, 'preview-v3-mobile-lpi.png'), fullPage: false });

    // 验证移动端轻点锁定（click-to-pin）与「最新」复位仍然灵敏可用
    await mobile.page.mouse.click(lpiBox.x + lpiBox.width * 0.45, lpiBox.y + lpiBox.height * 0.48);
    const lpiAfterTap = await mobile.page.evaluate(() =>
      document.querySelector('[data-inspector-for="lpi-history"]')?.dataset.pinnedX || ''
    );
    assert.ok(lpiAfterTap < lpiBeforeDrag.pinnedX, `移动端轻点 LPI 图表未锁定历史日期: ${lpiAfterTap} vs ${lpiBeforeDrag.pinnedX}`);
    await mobile.page.click('[data-inspector-for="lpi-history"] [data-step="latest"]');
    const lpiReset = await mobile.page.evaluate(() =>
      document.querySelector('[data-inspector-for="lpi-history"]')?.dataset.pinnedX || ''
    );
    assert.equal(lpiReset, lpiBeforeDrag.pinnedX, '移动端点击「最新」未恢复最新日');

    // 验证移动端三腿时间窗口切换（3M/1Y/6M）与三腿步进同步
    await mobile.page.click('#funding-pressure [data-range="3M"]');
    await mobile.page.waitForFunction(() => document.getElementById('funding-pressure')?.dataset.fundingRange === '3M');
    const mobile3MRanges = await mobile.page.evaluate((ids) =>
      ids.map((id) => (document.getElementById(id)?.layout?.xaxis?.range || []).map((v) => String(v).slice(0, 10))),
      fundingIds
    );
    for (const r of mobile3MRanges) {
      assert.deepEqual(r, expectedRanges['3M'], `移动端切换 3M 未同步: ${JSON.stringify(mobile3MRanges)}`);
    }
    await mobile.page.click('#funding-pressure [data-range="6M"]');
    await mobile.page.waitForFunction(() => document.getElementById('funding-pressure')?.dataset.fundingRange === '6M');
    await mobile.page.click('[data-inspector-for="funding-reserves-chart"] [data-step="-1"]');
    const mobileSyncDates = await mobile.page.evaluate((ids) =>
      ids.map((id) => document.querySelector(`[data-inspector-for="${id}"]`)?.dataset.pinnedX || ''),
      fundingIds
    );
    assert.equal(mobileSyncDates[0], mobileSyncDates[1], `移动端三腿步进价格与准备金未同步: ${JSON.stringify(mobileSyncDates)}`);
    assert.equal(mobileSyncDates[2], mobileSyncDates[1], `移动端三腿步进 TGA 与准备金未同步: ${JSON.stringify(mobileSyncDates)}`);

    // 验证横竖屏宽度切换（390 -> 844 -> 390）后 ResizeObserver 正确重算宽度且高度不变
    await mobile.page.setViewportSize({ width: 844, height: 390 });
    await mobile.page.waitForTimeout(300);
    const landscapeMetrics = await mobile.page.evaluate(() => {
      const fsi = document.getElementById('fsi-history');
      const price = document.getElementById('funding-price-chart');
      return {
        fsiW: Math.round(fsi?._fullLayout?.width || 0),
        fsiH: Math.round(fsi?._fullLayout?.height || 0),
        priceW: Math.round(price?._fullLayout?.width || 0),
        priceH: Math.round(price?._fullLayout?.height || 0),
      };
    });
    assert.ok(landscapeMetrics.priceW > 600, `横屏切宽后单列图宽度未自适应: ${JSON.stringify(landscapeMetrics)}`);
    assert.equal(landscapeMetrics.priceH, 238, `横屏切宽后三腿图高度异常变化: ${JSON.stringify(landscapeMetrics)}`);
    assert.equal(landscapeMetrics.fsiH, 270, `横屏切宽后 FSI 高度异常变化: ${JSON.stringify(landscapeMetrics)}`);
    await mobile.page.setViewportSize({ width: 390, height: 844 });
    await mobile.page.waitForTimeout(300);
    const portraitAgain = await mobile.page.evaluate(() => {
      const fsi = document.getElementById('fsi-history');
      const price = document.getElementById('funding-price-chart');
      return {
        fsiW: Math.round(fsi?._fullLayout?.width || 0),
        fsiH: Math.round(fsi?._fullLayout?.height || 0),
        priceW: Math.round(price?._fullLayout?.width || 0),
        priceH: Math.round(price?._fullLayout?.height || 0),
      };
    });
    assert.ok(portraitAgain.priceW >= 300 && portraitAgain.priceW <= 360, `切回竖屏后单列图宽度未收敛: ${JSON.stringify(portraitAgain)}`);
    assert.equal(portraitAgain.priceH, 238, `切回竖屏后三腿图高度异常变化: ${JSON.stringify(portraitAgain)}`);
    assert.ok(portraitAgain.fsiW >= 300 && portraitAgain.fsiW <= 360, `切回竖屏后 FSI 宽度未收敛: ${JSON.stringify(portraitAgain)}`);
    assert.equal(portraitAgain.fsiH, 270, `切回竖屏后 FSI 高度异常变化: ${JSON.stringify(portraitAgain)}`);
    await assertNoHorizontalOverflow(mobile.page, '移动端横竖屏切换回 390x844');

    // 移动端 390x844 与 360x800 布局几何审计（展开所有 details 后巡检表格/胶囊/卡片标题/顶栏/热力图/summary-band）
    const runMobileGeometryAudit = async (targetPage, label) => {
      await assertNoHorizontalOverflow(targetPage, label);
      const audit = await targetPage.evaluate(() => {
        for (const d of document.querySelectorAll('details')) d.open = true;

        const header = document.querySelector('.site-header');
        const locBar = document.getElementById('location-bar');
        const headerHeight = header ? Math.ceil(header.getBoundingClientRect().height) : 0;
        const locBarHeight = locBar ? Math.ceil(locBar.getBoundingClientRect().height) : 0;
        const stickyHeight = headerHeight + locBarHeight;
        const zone = document.querySelector('section.zone');
        const scrollMarginTop = zone ? parseFloat(getComputedStyle(zone).scrollMarginTop || '0') : 0;

        const band = document.querySelector('#recovery .summary-band');
        const bandTag = band?.querySelector('.micro-tag');
        const bandRect = band ? band.getBoundingClientRect() : null;
        const bandTagRect = bandTag ? bandTag.getBoundingClientRect() : null;
        const bandOverflow = Boolean(bandRect && bandTagRect && bandTagRect.right > bandRect.right + 0.5);

        const narrowHeadings = Array.from(document.querySelectorAll('.metric-card'))
          .map((c) => ({
            id: c.dataset.cardId,
            w: Math.round(c.querySelector('.card-heading h4')?.getBoundingClientRect().width || 0),
          }))
          .filter((item) => item.w < 135);

        let droppedToLabelCol = 0;
        const widePills = [];
        const tables = ['#recent-changes .table', '#calendar-events', '#health-table', '#tail-returns .table', '#fragility-chain .table'];
        for (const sel of tables) {
          for (const td of document.querySelectorAll(`${sel} td:not(.empty-row)`)) {
            if (td.closest('tr')?.hidden) continue;
            const tdRect = td.getBoundingClientRect();
            if (tdRect.width === 0) continue;
            for (const ch of td.children) {
              const r = ch.getBoundingClientRect();
              if (r.left < tdRect.left + 70) {
                droppedToLabelCol += 1;
              }
            }
            for (const pill of td.querySelectorAll('.badge, .micro-tag')) {
              const pr = pill.getBoundingClientRect();
              if (pr.width > 140) {
                widePills.push({ table: sel, text: pill.textContent?.trim(), w: Math.round(pr.width) });
              }
            }
          }
        }

        const cftcHeat = document.getElementById('cftc-heat');
        const cftcYTitle = cftcHeat?.layout?.yaxis?.title?.text ?? null;

        const aiPanel = document.getElementById('ai-summary');
        const aiHeadMain = aiPanel?.querySelector('.ai-head-main');
        const aiH3 = aiPanel?.querySelector('.ai-title-row h3');
        const aiH3Rect = aiH3?.getBoundingClientRect();
        const aiPartsOk = ['plain-takeaway', 'three-lines-brief', 'watchpoints', 'headline', 'regime-tilt', 'stance', 'downgrade-conditions', 'upgrade-conditions', 'sections', 'data-caveats', 'disclaimer'].every((key) => {
          const el = aiPanel?.querySelector(`[data-ai-part="${key}"]`);
          return Boolean(el && el.textContent.trim() && el.getBoundingClientRect().height > 0);
        });
        const aiSectionsCount = Array.from(aiPanel?.querySelectorAll('.ai-section-card') || [])
          .filter((el) => el.textContent.trim().length > 60 && el.getBoundingClientRect().height > 40).length;
        const aiDownRect = aiPanel?.querySelector('.ai-cond-down')?.getBoundingClientRect();
        const aiUpRect = aiPanel?.querySelector('.ai-cond-up')?.getBoundingClientRect();
        const aiCondStacked = Boolean(aiDownRect && aiUpRect && aiUpRect.top >= aiDownRect.bottom - 2);
        const aiOverflow = aiPanel ? aiPanel.scrollWidth > aiPanel.clientWidth + 1 : true;
        const aiHeadMainW = Math.round(aiHeadMain?.getBoundingClientRect().width || 0);
        const aiH3W = Math.round(aiH3Rect?.width || 0);
        const aiH3H = Math.round(aiH3Rect?.height || 0);

        const dixPlot = document.getElementById('dark-pool-dix-chart');
        const dixYMax = Number((dixPlot?._fullLayout?.yaxis?.range || dixPlot?.layout?.yaxis?.range || [])[1]);
        const dixY2Fixed = dixPlot?.layout?.yaxis2?.fixedrange;
        const dixMarginR = Number(dixPlot?._fullLayout?.margin?.r ?? dixPlot?.layout?.margin?.r ?? 0);

        return {
          headerHeight,
          stickyHeight,
          scrollMarginTop,
          bandOverflow,
          bandRight: bandRect ? Math.round(bandRect.right) : 0,
          bandTagRight: bandTagRect ? Math.round(bandTagRect.right) : 0,
          narrowHeadings,
          droppedToLabelCol,
          widePills,
          cftcYTitle,
          aiPartsOk,
          aiSectionsCount,
          aiCondStacked,
          aiOverflow,
          aiHeadMainW,
          aiH3W,
          aiH3H,
          dixYMax,
          dixY2Fixed,
          dixMarginR,
        };
      });

      assert.ok(
        audit.stickyHeight < audit.scrollMarginTop,
        `${label} 吸顶总高度 (${audit.stickyHeight}) 未小于 scrollMarginTop (${audit.scrollMarginTop})`
      );
      assert.equal(
        audit.bandOverflow,
        false,
        `${label} .summary-band .micro-tag 溢出右边界: tagRight=${audit.bandTagRight} > bandRight=${audit.bandRight}`
      );
      assert.deepEqual(
        audit.narrowHeadings,
        [],
        `${label} 存在卡片标题宽度 < 135px: ${JSON.stringify(audit.narrowHeadings)}`
      );
      assert.equal(
        audit.droppedToLabelCol,
        0,
        `${label} 表格存在掉入左侧标签列的子节点: ${audit.droppedToLabelCol}`
      );
      assert.deepEqual(
        audit.widePills,
        [],
        `${label} 表格内状态胶囊被拉伸 (>140px): ${JSON.stringify(audit.widePills)}`
      );
      assert.equal(audit.cftcYTitle, '', `${label} CFTC 热力图窄屏未隐藏冗余 Y 轴标题: ${audit.cftcYTitle}`);
      assert.equal(audit.aiPartsOk, true, `${label} #ai-summary v2 结构段落显示异常`);
      assert.equal(audit.aiSectionsCount, 3, `${label} #ai-summary 3 节正文显示不全: ${audit.aiSectionsCount}`);
      assert.equal(audit.aiCondStacked, true, `${label} #ai-summary 双向改判卡在 <=720px 未堆叠为单列`);
      assert.equal(audit.aiOverflow, false, `${label} #ai-summary 出现横向溢出`);
      assert.ok(audit.aiHeadMainW >= 180 && audit.aiH3W >= 100 && audit.aiH3H <= 34, `${label} #ai-summary 标题被挤压: headMainW=${audit.aiHeadMainW}, h3W=${audit.aiH3W}, h3H=${audit.aiH3H}`);
      assert.ok(Number.isFinite(audit.dixYMax) && audit.dixYMax < 100, `${label} DIX 左轴范围异常: ${audit.dixYMax}`);
      assert.equal(audit.dixY2Fixed, true, `${label} DIX 右轴未锁定 fixedrange`);
      assert.ok(audit.dixMarginR >= 48, `${label} DIX 窄屏右边距不足以显示右轴刻度: ${audit.dixMarginR}`);
    };

    await runMobileGeometryAudit(mobile.page, '移动端 390x844');

    // 切换至 360x800 极窄屏并等待 ResizeObserver 重排后审计
    await mobile.page.setViewportSize({ width: 360, height: 800 });
    await mobile.page.waitForTimeout(300);
    await runMobileGeometryAudit(mobile.page, '移动端 360x800');

    // 768x1024 平板端零溢出、卡片标题宽度与 AI 研报双栏条件卡审计
    await mobile.page.setViewportSize({ width: 768, height: 1024 });
    await mobile.page.waitForTimeout(300);
    await assertNoHorizontalOverflow(mobile.page, '平板端 768x1024');
    const tabletAudit = await mobile.page.evaluate(() => {
      const narrowHeadings = Array.from(document.querySelectorAll('.metric-card'))
        .map((c) => ({ id: c.dataset.cardId, w: Math.round(c.querySelector('.card-heading h4')?.getBoundingClientRect().width || 0) }))
        .filter((item) => item.w < 135);
      const downRect = document.querySelector('#ai-summary .ai-cond-down')?.getBoundingClientRect();
      const upRect = document.querySelector('#ai-summary .ai-cond-up')?.getBoundingClientRect();
      const aiCondSideBySide = Boolean(
        downRect && upRect && Math.abs(downRect.top - upRect.top) <= 4 && upRect.left >= downRect.right - 2
      );
      return { narrowHeadings, aiCondSideBySide };
    });
    assert.deepEqual(tabletAudit.narrowHeadings, [], `平板端 768x1024 卡片标题宽度 < 135px: ${JSON.stringify(tabletAudit.narrowHeadings)}`);
    assert.equal(tabletAudit.aiCondSideBySide, true, '平板端 768x1024 #ai-summary 双向改判卡应保持双栏并排');

    await mobile.page.setViewportSize({ width: 390, height: 844 });
    await mobile.page.waitForTimeout(250);

    assert.deepEqual(mobile.pageErrors, [], `移动端交互后存在 pageerror: ${mobile.pageErrors.join('; ')}`);
    assert.deepEqual(mobile.consoleErrors, []);
    assert.deepEqual(consoleErrors, []);
    await mobile.context.close();

    console.log('PASS test_dashboard_browser.mjs (24 modules, 123 bilingual cards, 44 chart inspectors, AI summary + dual-axis DIX verified across 360/390/768/1440 viewports)');
  } finally {
    await browser.close();
    await server.close();
  }
});
