"""浅色金融研报风样式表与静态看板交互脚本。"""

PLOTLY_CDN_URL = "https://cdn.plot.ly/plotly-2.35.2.min.js"

CSS = """
:root {
  color-scheme: light;
  --bg: #f6f8fb;
  --surface: #ffffff;
  --surface-subtle: #f8fafc;
  --surface-muted: #f1f5f9;
  --border: #e2e8f0;
  --border-subtle: #eef2f6;
  --text: #0f172a;
  --text-body: #334155;
  --muted: #64748b;
  --accent: #0f766e;
  --accent-soft: #f0fdfa;
  --accent-border: #99f6e4;
  --indigo: #1d4ed8;
  --indigo-soft: #eff6ff;
  --indigo-border: #bfdbfe;
  --shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.04);
  --shadow-md: 0 4px 12px rgba(15, 23, 42, 0.05);
  --section-gap: 44px;
  --radius-lg: 12px;
  --radius-md: 10px;
  --radius-sm: 6px;
  font-family: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC", system-ui, -apple-system, sans-serif;
  font-size: 15px;
  line-height: 1.6;
}

*, *::before, *::after { box-sizing: border-box; }
html { scroll-behavior: smooth; background: var(--bg); }
body {
  margin: 0;
  background: var(--bg);
  color: var(--text-body);
  min-width: 0;
  -webkit-font-smoothing: antialiased;
  text-rendering: optimizeLegibility;
}
button, a, summary { -webkit-tap-highlight-color: transparent; }
a { color: inherit; text-decoration: none; }
button, summary { cursor: pointer; font-family: inherit; }
a:focus-visible, button:focus-visible, summary:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
h1, h2, h3, h4, p, figure, ul, ol { margin: 0; }
h1, h2, h3, h4 { color: var(--text); line-height: 1.3; }
h1 { font-size: clamp(1.55rem, 3.1vw, 2.35rem); font-weight: 800; letter-spacing: -0.025em; }
h2 { font-size: clamp(1.22rem, 1.8vw, 1.55rem); font-weight: 750; letter-spacing: -0.015em; }
h3 { font-size: 1.02rem; font-weight: 700; }
.tabular, .card-value, .build-meta, .card-meta, .table td, .pill-num {
  font-variant-numeric: tabular-nums;
}

.wrap {
  width: min(1360px, 100% - 48px);
  margin-inline: auto;
  min-width: 0;
}

/* 语义状态色 */
.tone-green {
  --tone: #047857;
  --tone-bg: #ecfdf5;
  --tone-border: #a7f3d0;
  --tone-bar: #10b981;
}
.tone-yellow {
  --tone: #b45309;
  --tone-bg: #fffbeb;
  --tone-border: #fde68a;
  --tone-bar: #f59e0b;
}
.tone-orange {
  --tone: #c2410c;
  --tone-bg: #fff7ed;
  --tone-border: #fed7aa;
  --tone-bar: #f97316;
}
.tone-red {
  --tone: #b91c1c;
  --tone-bg: #fef2f2;
  --tone-border: #fecaca;
  --tone-bar: #ef4444;
}
.tone-gray {
  --tone: #475569;
  --tone-bg: #f1f5f9;
  --tone-border: #cbd5e1;
  --tone-bar: #94a3b8;
}

/* 顶部吸顶导航栏 */
.site-header {
  position: sticky;
  top: 0;
  z-index: 100;
  background: rgba(255, 255, 255, 0.92);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--border);
}
.site-header .wrap {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  min-height: 62px;
  padding-block: 6px;
}
.brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  font-size: 0.94rem;
  font-weight: 750;
  color: var(--text);
  white-space: nowrap;
  flex-shrink: 0;
}
.brand-mark {
  width: 14px;
  height: 14px;
  border-radius: 3px;
  border: 2.5px solid var(--accent);
  background: var(--accent-soft);
  transform: rotate(45deg);
  flex-shrink: 0;
}
.nav {
  display: flex;
  align-items: center;
  gap: 2px;
  flex-wrap: wrap;
  justify-content: center;
  min-width: 0;
}
.nav a {
  padding: 6px 10px;
  border-radius: var(--radius-sm);
  color: var(--muted);
  font-size: 0.82rem;
  font-weight: 600;
  white-space: nowrap;
  transition: background-color 0.15s ease, color 0.15s ease;
}
.nav a:hover {
  color: var(--text);
  background: var(--surface-muted);
}
.nav a.is-active {
  color: var(--accent);
  background: var(--accent-soft);
}
.health-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 5px 11px;
  border-radius: 999px;
  font-size: 0.76rem;
  font-weight: 650;
  white-space: nowrap;
  border: 1px solid var(--tone-border);
  background: var(--tone-bg);
  color: var(--tone);
  flex-shrink: 0;
  transition: filter 0.15s ease;
}
.health-pill:hover { filter: brightness(0.97); }
.health-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--tone-bar);
  flex-shrink: 0;
}

/* 首屏研报 Hero 区 */
.hero {
  background:
    radial-gradient(ellipse at 88% -10%, rgba(15, 118, 110, 0.07) 0%, transparent 52%),
    radial-gradient(ellipse at 12% 110%, rgba(29, 78, 216, 0.04) 0%, transparent 45%),
    linear-gradient(180deg, #ffffff 0%, #f6f8fb 100%);
  border-bottom: 1px solid var(--border);
  padding: 28px 0 24px;
}
.hero-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.45fr) minmax(0, 1fr);
  gap: 24px;
  align-items: center;
}
.hero-eyebrow {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}
.eyebrow-label {
  font-size: 0.76rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: var(--accent);
  text-transform: uppercase;
}
.mode-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 0.74rem;
  font-weight: 650;
  border: 1px solid var(--accent-border);
  background: var(--accent-soft);
  color: var(--accent);
}
.mode-chip.is-fixture {
  border-color: #fde68a;
  background: #fffbeb;
  color: #b45309;
}
.build-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 18px;
  margin-top: 10px;
  color: var(--muted);
  font-size: 0.83rem;
}
.build-meta span { display: inline-flex; align-items: center; gap: 5px; }
.build-meta strong { color: var(--text-body); font-weight: 650; }
.fixture-banner {
  margin-top: 12px;
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  border: 1px solid #fde68a;
  background: #fffbeb;
  color: #92400e;
  font-size: 0.81rem;
  line-height: 1.5;
}

.hero-kpis {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.hero-kpi {
  background: var(--surface);
  border: 1px solid var(--border);
  border-top: 3px solid var(--tone-bar);
  border-radius: var(--radius-md);
  padding: 12px 13px;
  box-shadow: var(--shadow-sm);
  min-width: 0;
}
.hero-kpi-label {
  font-size: 0.75rem;
  color: var(--muted);
  font-weight: 600;
}
.hero-kpi-value {
  margin-top: 4px;
  font-size: 1.24rem;
  font-weight: 800;
  color: var(--text);
  font-variant-numeric: tabular-nums;
  line-height: 1.25;
}
.hero-kpi-foot {
  margin-top: 6px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-size: 0.74rem;
  color: var(--muted);
}
.legend-bar {
  margin-top: 16px;
  padding: 7px 12px;
  border-radius: var(--radius-md);
  background: rgba(255, 255, 255, 0.88);
  border: 1px solid var(--border-subtle);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
  font-size: 0.76rem;
  line-height: 1.5;
  color: var(--muted);
  min-width: 0;
  max-width: 100%;
}
.legend-title {
  font-weight: 700;
  color: var(--text-body);
  white-space: nowrap;
}
.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
  min-width: 0;
  max-width: 100%;
}
.legend-bar .badge {
  font-size: 0.7rem;
  padding: 1px 7px;
}
.legend-note, .legend-sep {
  color: var(--muted);
}

/* 主内容区与章节分层 */
main { padding-bottom: 56px; }
[id] { scroll-margin-top: 78px; }

.zone { padding-top: var(--section-gap); }
.zone-header {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 14px;
  padding-bottom: 10px;
  border-bottom: 2px solid var(--border);
}
.zone-title-wrap {
  display: flex;
  align-items: baseline;
  gap: 10px;
  min-width: 0;
}
.zone-tag {
  font-size: 0.76rem;
  font-weight: 750;
  padding: 2px 8px;
  border-radius: 5px;
  background: var(--indigo-soft);
  color: var(--indigo);
  border: 1px solid var(--indigo-border);
  white-space: nowrap;
}
.zone-desc {
  font-size: 0.84rem;
  color: var(--muted);
}

.module {
  margin-top: 18px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 20px;
  box-shadow: var(--shadow-sm);
  min-width: 0;
}
.module + .module { margin-top: 16px; }
.module-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 16px;
  margin-bottom: 14px;
}
.module-head h3 {
  font-size: 1.08rem;
  font-weight: 750;
  color: var(--text);
}
.module-subtitle {
  margin-top: 3px;
  font-size: 0.84rem;
  color: var(--muted);
  line-height: 1.55;
}
.sub-group-title {
  margin: 18px 0 10px;
  padding-left: 9px;
  border-left: 3px solid var(--accent);
  font-size: 0.88rem;
  font-weight: 700;
  color: var(--text);
}
.sub-group-title.is-secondary {
  border-left-color: #94a3b8;
  color: var(--text-body);
}

/* 通用网格 */
.grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  min-width: 0;
}
.grid-2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.grid-3 { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.grid-5 { grid-template-columns: repeat(5, minmax(0, 1fr)); }
.split-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.85fr);
  gap: 16px;
  align-items: stretch;
  min-width: 0;
}

/* 指标卡片 & 常驻 2 行白话 */
.metric-card {
  min-width: 0;
  background: var(--surface);
  border: 1px solid var(--border);
  border-top: 3px solid var(--tone-bar, #94a3b8);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-sm);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  overflow-wrap: anywhere;
}
.metric-card.wide {
  border-top-width: 3px;
}
.metric-card.takeaway-card {
  border-top: 1px solid var(--accent-border);
  border-left: 4px solid var(--accent);
  background-color: var(--surface);
  background-image: linear-gradient(90deg, #f0fdfa 0%, #ffffff 28%);
}
.metric-card[data-source="stale"],
.metric-card[data-stale="true"] {
  background: #f8fafc;
  border-color: #cbd5e1;
  border-style: dashed;
  border-top-style: solid;
  border-top-color: #94a3b8;
}
.metric-card[data-source="cached"] .card-value,
.metric-card[data-source="stale"] .card-value,
.metric-card[data-source="unavailable"] .card-value,
.metric-card[data-stale="true"] .card-value {
  color: #64748b;
}

.card-body {
  padding: 13px 14px 11px;
  display: flex;
  flex-direction: column;
  gap: 7px;
  flex: 1 0 auto;
  min-width: 0;
}
.metric-card.wide .card-body {
  padding: 16px 18px 13px;
}
.card-heading {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 8px;
  min-width: 0;
}
.card-heading h4 {
  font-size: 0.9rem;
  font-weight: 700;
  color: var(--text);
  line-height: 1.35;
  min-width: 0;
}
.metric-card.wide .card-heading h4 { font-size: 0.98rem; }
.card-badges {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex-shrink: 0;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 0.72rem;
  font-weight: 700;
  line-height: 1.4;
  color: var(--tone);
  background: var(--tone-bg);
  border: 1px solid var(--tone-border);
  white-space: nowrap;
  flex: 0 0 auto;
}
.micro-tag {
  display: inline-flex;
  align-items: center;
  padding: 1px 7px;
  border-radius: 4px;
  font-size: 0.71rem;
  font-weight: 650;
  background: var(--surface-muted);
  color: var(--text-body);
  border: 1px solid var(--border);
  white-space: nowrap;
}
.micro-tag.is-accent {
  background: var(--accent-soft);
  color: var(--accent);
  border-color: var(--accent-border);
}
.micro-tag.is-warn {
  background: #fffbeb;
  color: #b45309;
  border-color: #fde68a;
}
.micro-tag.is-hard {
  background: #fef2f2;
  color: #b91c1c;
  border-color: #fecaca;
}

.card-value {
  font-size: clamp(1.18rem, 1.8vw, 1.56rem);
  line-height: 1.2;
  font-weight: 800;
  color: var(--text);
  letter-spacing: -0.02em;
  overflow-wrap: anywhere;
}
.metric-card.wide .card-value {
  font-size: clamp(1.38rem, 2.2vw, 1.92rem);
}
.card-value.is-summary {
  font-size: clamp(0.98rem, 1.18vw, 1.12rem);
  font-weight: 650;
  line-height: 1.65;
  letter-spacing: 0;
  color: var(--text);
}

.card-facts {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  font-size: 0.77rem;
  color: var(--text-body);
  font-variant-numeric: tabular-nums;
}
.card-facts span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.card-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 3px 10px;
  font-size: 0.74rem;
  color: var(--muted);
}

/* 分位小进度条 */
.pct-meter {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 0.74rem;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.pct-track {
  flex: 1;
  height: 5px;
  border-radius: 999px;
  background: var(--surface-muted);
  overflow: hidden;
  min-width: 48px;
}
.pct-fill {
  height: 100%;
  border-radius: 999px;
  background: var(--tone-bar);
}

/* 常驻 2 行白话区（不可折叠） */
.explainer {
  margin-top: auto;
  background: var(--surface-subtle);
  border-top: 1px solid var(--border-subtle);
  padding: 9px 13px 10px;
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 0.78rem;
  line-height: 1.5;
  color: var(--text-body);
}
.explainer p {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 7px;
  align-items: baseline;
}
.exp-tag {
  display: inline-block;
  padding: 0 6px;
  border-radius: 4px;
  font-size: 0.69rem;
  font-weight: 700;
  line-height: 1.65;
  white-space: nowrap;
}
.exp-tag-what {
  background: #e2e8f0;
  color: #334155;
}
.exp-tag-current {
  background: var(--tone-bg);
  color: var(--tone);
  border: 1px solid var(--tone-border);
}
.exp-text {
  min-width: 0;
  overflow-wrap: anywhere;
}

/* 提示横幅与信息条 */
.info-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 14px;
  padding: 10px 14px;
  border-radius: var(--radius-sm);
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  font-size: 0.83rem;
  color: var(--text-body);
  margin-bottom: 12px;
}
.info-strip.is-warn {
  background: #fffbeb;
  border-color: #fde68a;
  color: #92400e;
}
.info-strip.is-accent {
  background: var(--accent-soft);
  border-color: var(--accent-border);
  color: #115e59;
}

/* 五阶段脆弱性传导链步骤卡 */
.chain-steps {
  list-style: none;
  padding: 0;
  margin: 14px 0 0;
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 10px;
}
.stage-card {
  min-width: 0;
  background: var(--surface);
  border: 1px solid var(--border);
  border-top: 3px solid var(--tone-bar);
  border-radius: var(--radius-md);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  box-shadow: var(--shadow-sm);
}
.stage-main {
  padding: 12px 12px 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  flex: 0 0 auto;
}
.stage-card .explainer {
  flex: 1 0 auto;
  margin-top: 0;
}
.stage-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.stage-idx {
  font-size: 0.72rem;
  font-weight: 750;
  color: var(--tone);
  letter-spacing: 0.02em;
}
.stage-name {
  font-size: 0.95rem;
  font-weight: 750;
  color: var(--text);
}
.stage-counts {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  font-size: 0.76rem;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.stage-detail {
  border-top: 1px solid var(--border-subtle);
  background: var(--surface);
  padding: 7px 12px;
  font-size: 0.76rem;
}
.stage-detail summary {
  list-style: none;
  color: var(--accent);
  font-weight: 650;
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.stage-detail summary::-webkit-details-marker { display: none; }
.stage-detail summary::after { content: "展开明细 ＋"; font-size: 0.72rem; color: var(--muted); }
.stage-detail[open] summary::after { content: "收起 −"; }
.stage-signals {
  list-style: none;
  padding: 8px 0 0;
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.stage-signals li {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding-top: 5px;
  border-top: 1px dashed var(--border);
}
.stage-signals li:first-child { border-top: 0; padding-top: 0; }
.sig-row {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 6px;
}
.sig-name { font-weight: 600; color: var(--text); }
.sig-state { font-weight: 700; white-space: nowrap; color: var(--tone); }
.sig-reason { color: var(--muted); font-size: 0.72rem; }

/* 融资三腿共振因果视觉条 & 联动控制 */
.transmission-bar {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr) auto minmax(0, 1fr);
  align-items: center;
  gap: 8px;
  margin: 12px 0 14px;
  padding: 12px 14px;
  border-radius: var(--radius-md);
  background: var(--surface-subtle);
  border: 1px solid var(--border);
}
.tx-node {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 8px 11px;
  border-radius: var(--radius-sm);
  background: var(--surface);
  border: 1px solid var(--tone-border);
  min-width: 0;
}
.tx-dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--tone-bar);
  flex-shrink: 0;
}
.tx-title { font-size: 0.84rem; font-weight: 700; color: var(--text); }
.tx-sub { font-size: 0.74rem; color: var(--muted); }
.tx-arrow {
  color: var(--accent);
  font-weight: 800;
  font-size: 1rem;
  text-align: center;
  user-select: none;
}

.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  margin: 16px 0 10px;
}
.toolbar-label {
  font-size: 0.84rem;
  font-weight: 650;
  color: var(--text);
}
.toolbar-hint {
  font-size: 0.77rem;
  color: var(--muted);
  margin-left: 8px;
  font-weight: 400;
}
.segmented {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 3px;
  border-radius: 8px;
  background: var(--surface-muted);
  border: 1px solid var(--border);
  flex-wrap: wrap;
}
.segmented button {
  border: 1px solid transparent;
  background: transparent;
  color: var(--muted);
  font-size: 0.79rem;
  font-weight: 650;
  padding: 4px 11px;
  border-radius: 6px;
  transition: all 0.14s ease;
  white-space: nowrap;
}
.segmented button:hover { color: var(--text); }
.segmented button[aria-pressed="true"] {
  background: var(--surface);
  color: var(--accent);
  border-color: var(--border);
  box-shadow: var(--shadow-sm);
}

/* 图表容器 */
.chart-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin-top: 14px;
  min-width: 0;
}
.chart-grid.is-single { grid-template-columns: minmax(0, 1fr); }
.funding-stack {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
  margin-top: 8px;
  min-width: 0;
}
.chart-panel {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 12px 10px 4px;
  min-width: 0;
  overflow: hidden;
}
.chart-title {
  padding: 0 6px 4px;
  font-size: 0.86rem;
  font-weight: 700;
  color: var(--text);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.plot {
  width: 100%;
  max-width: 100%;
  min-height: 88px;
  min-width: 0;
}
.plot-empty {
  padding: 32px 14px;
  text-align: center;
  color: var(--muted);
  font-size: 0.83rem;
  background: var(--surface-subtle);
  border-radius: var(--radius-sm);
  margin: 6px 4px 10px;
}
.js-plotly-plot, .js-plotly-plot .plotly, .js-plotly-plot .svg-container {
  max-width: 100% !important;
}

/* LPI 因子观测日铭牌 */
.factor-dates {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  margin-top: 10px;
}
.factor-date-item {
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 7px 10px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
  font-size: 0.78rem;
  font-variant-numeric: tabular-nums;
}
.factor-date-item span { color: var(--muted); }
.factor-date-item strong { color: var(--text); font-weight: 650; }

/* AI 成分股标签板 */
.member-boards {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 14px;
}
.member-board {
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 12px 14px;
}
.member-board-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 9px;
  font-size: 0.83rem;
  font-weight: 700;
  color: var(--text);
}
.member-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.member-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: 5px;
  font-size: 0.74rem;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}
.member-chip.is-above {
  background: #ecfdf5;
  color: #047857;
  border: 1px solid #a7f3d0;
}
.member-chip.is-below {
  background: #fef2f2;
  color: #b91c1c;
  border: 1px solid #fecaca;
}

/* 恢复信号统计头与健康摘要格 */
.summary-band {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px 18px;
  padding: 12px 15px;
  border-radius: var(--radius-md);
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  margin-bottom: 14px;
}
.summary-count {
  font-size: 1.05rem;
  font-weight: 800;
  color: var(--text);
  font-variant-numeric: tabular-nums;
}
.health-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}
.health-stat {
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-left: 3px solid var(--tone-bar);
  border-radius: var(--radius-sm);
  padding: 10px 12px;
}
.health-stat-label { font-size: 0.76rem; color: var(--muted); font-weight: 600; }
.health-stat-val { font-size: 1.32rem; font-weight: 800; color: var(--text); font-variant-numeric: tabular-nums; margin-top: 2px; }

/* 折叠面板与数据表 */
.disclosure {
  margin-top: 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface-subtle);
  padding: 11px 14px;
}
.disclosure > summary {
  font-size: 0.88rem;
  font-weight: 700;
  color: var(--text);
  list-style: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.disclosure > summary::-webkit-details-marker { display: none; }
.disclosure > summary::after {
  content: "点击展开 ＋";
  font-size: 0.76rem;
  font-weight: 600;
  color: var(--accent);
}
.disclosure[open] > summary { margin-bottom: 10px; }
.disclosure[open] > summary::after { content: "点击收起 −"; }

.table-wrap {
  width: 100%;
  min-width: 0;
  overflow-x: auto;
}
.table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.81rem;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  overflow: hidden;
}
.table th {
  text-align: left;
  font-weight: 700;
  color: var(--muted);
  background: var(--surface-subtle);
  padding: 8px 10px;
  border-bottom: 1px solid var(--border);
  white-space: nowrap;
}
.table td {
  padding: 8px 10px;
  border-bottom: 1px solid var(--border-subtle);
  vertical-align: top;
  color: var(--text-body);
  overflow-wrap: anywhere;
}
.table tbody tr:last-child td { border-bottom: 0; }
.table tbody tr:hover { background: #f8fafc; }
.table .num { text-align: right; white-space: nowrap; }
.table .identity {
  display: block;
  font-size: 0.72rem;
  color: var(--muted);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
.empty-row {
  text-align: center;
  color: var(--muted);
  padding: 18px 10px !important;
}

/* 页脚 */
footer {
  border-top: 1px solid var(--border);
  background: var(--surface);
  padding: 24px 0 34px;
  color: var(--muted);
  font-size: 0.81rem;
  line-height: 1.7;
}
footer .wrap { display: flex; flex-direction: column; gap: 6px; }
footer strong { color: var(--text-body); }

[hidden] { display: none !important; }

/* 响应式断点 */
@media (max-width: 1160px) {
  .grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .grid-5 { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .hero-grid { grid-template-columns: minmax(0, 1fr); gap: 16px; }
  .chain-steps { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .split-layout { grid-template-columns: minmax(0, 1fr); }
}

@media (max-width: 860px) {
  .wrap { width: calc(100% - 28px); }
  .site-header .wrap {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 6px 10px;
    padding-block: 8px;
  }
  .nav {
    grid-row: 2;
    grid-column: 1 / -1;
    justify-content: flex-start;
    gap: 3px;
  }
  .health-pill { grid-row: 1; grid-column: 2; }
  .grid, .grid-3, .grid-5 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .chain-steps { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .factor-dates, .health-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .member-boards { grid-template-columns: minmax(0, 1fr); }
  .transmission-bar {
    grid-template-columns: minmax(0, 1fr);
    gap: 6px;
  }
  .tx-arrow { transform: rotate(90deg); line-height: 1; }
  [id] { scroll-margin-top: 108px; }
}

@media (max-width: 600px) {
  :root { --section-gap: 28px; }
  .wrap { width: calc(100% - 20px); }
  .brand { font-size: 0.84rem; gap: 7px; }
  .nav a { padding: 4px 7px; font-size: 0.74rem; }
  .health-pill { padding: 4px 8px; font-size: 0.71rem; }
  .hero { padding: 18px 0 16px; }
  .hero-kpis { grid-template-columns: minmax(0, 1fr); gap: 8px; }
  .legend-bar { margin-top: 12px; padding: 7px 10px; gap: 5px 8px; }
  .module { padding: 13px; border-radius: 10px; }
  .grid, .grid-2, .grid-3, .grid-5, .chart-grid, .chain-steps {
    grid-template-columns: minmax(0, 1fr);
    gap: 10px;
  }
  .factor-dates, .health-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px; }
  .chart-panel { padding: 10px 4px 2px; }
  .toolbar { gap: 8px; }
  .segmented button { padding: 4px 9px; font-size: 0.76rem; }

  /* 移动端无溢出卡片表格 */
  .table-wrap { overflow-x: visible; }
  .table, .table tbody, .table tr, .table td { display: block; width: 100%; }
  .table thead {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }
  .table tr {
    border-bottom: 1px solid var(--border);
    padding: 8px 6px;
  }
  .table td {
    display: grid;
    grid-template-columns: minmax(0, 92px) minmax(0, 1fr);
    gap: 8px;
    padding: 3px 4px;
    border: 0;
    text-align: left !important;
    white-space: normal !important;
  }
  .table td::before {
    content: attr(data-label);
    color: var(--muted);
    font-weight: 650;
    font-size: 0.75rem;
  }
  .table td.empty-row { display: block; text-align: center !important; }
  .table td.empty-row::before { content: none; }
}

@media (prefers-reduced-motion: reduce) {
  html { scroll-behavior: auto; }
  * { transition-duration: 0.001ms !important; }
}
"""

JS = r"""
document.addEventListener('DOMContentLoaded', async () => {
  const modelEl = document.getElementById('mfc-view-model');
  if (!modelEl) {
    document.documentElement.dataset.dashboardReady = 'true';
    return;
  }
  let viewModel = {};
  try {
    viewModel = JSON.parse(modelEl.textContent || '{}');
  } catch {
    document.documentElement.dataset.dashboardReady = 'true';
    return;
  }

  const charts = viewModel.charts || {};
  const interactions = viewModel.chart_interactions || {};
  const fundingIds = Array.isArray(interactions.funding_charts) ? interactions.funding_charts : [];
  const fundingRanges = interactions.funding_ranges || {};
  const plots = new Map();

  const showEmpty = (target, text) => {
    target.classList.add('plot-empty');
    target.textContent = text;
  };

  const chartNodes = Array.from(document.querySelectorAll('[data-chart-id]'));
  const renderJobs = chartNodes.map(async (target) => {
    const id = target.dataset.chartId;
    const spec = charts[id];
    if (!spec || !Array.isArray(spec.data) || spec.data.length === 0) {
      showEmpty(target, '暂无可绘制观测');
      return;
    }
    if (!window.Plotly) {
      showEmpty(target, '图表组件未载入，可继续查看下方数值与表格');
      return;
    }
    try {
      await window.Plotly.newPlot(target, spec.data, spec.layout || {}, {
        responsive: true,
        displayModeBar: false,
        scrollZoom: false,
        displaylogo: false,
      });
      plots.set(id, target);
    } catch {
      showEmpty(target, '图表暂无法绘制，可继续查看下方数值与表格');
    }
  });
  await Promise.all(renderJobs);

  // 三腿联动控制（按钮切换 + 双向拖动缩放同步）
  const rangeButtons = Array.from(document.querySelectorAll('[data-range]'));
  const fundingSection = document.getElementById('funding-pressure');
  let syncing = false;
  let activeRange = '6M';

  const applyFundingRange = async (range, label, sourceId) => {
    if (syncing || !Array.isArray(range) || range.length !== 2) return;
    syncing = true;
    activeRange = label;
    for (const btn of rangeButtons) {
      btn.setAttribute('aria-pressed', String(btn.dataset.range === label));
    }
    try {
      const targets = fundingIds.filter((id) => id !== sourceId && plots.has(id));
      await Promise.allSettled(
        targets.map((id) =>
          window.Plotly.relayout(plots.get(id), {
            'xaxis.range': range,
            'xaxis.autorange': false,
          })
        )
      );
    } finally {
      syncing = false;
      if (fundingSection) fundingSection.dataset.fundingRange = activeRange;
    }
  };

  for (const id of fundingIds) {
    const plot = plots.get(id);
    if (plot && typeof plot.on === 'function') {
      plot.on('plotly_relayout', (ev) => {
        if (syncing || !ev) return;
        const explicit = ev['xaxis.range'];
        const left = ev['xaxis.range[0]'];
        const right = ev['xaxis.range[1]'];
        const nextRange = explicit || (left && right ? [left, right] : null);
        if (nextRange) {
          void applyFundingRange(nextRange, 'custom', id);
        } else if (ev['xaxis.autorange'] && fundingRanges['3Y']) {
          void applyFundingRange(fundingRanges['3Y'], '3Y');
        }
      });
    }
  }

  for (const btn of rangeButtons) {
    btn.addEventListener('click', () => {
      const key = btn.dataset.range;
      const range = fundingRanges[key];
      if (range) void applyFundingRange(range, key);
    });
  }

  // 流动性日历筛选
  const calButtons = Array.from(document.querySelectorAll('[data-calendar-filter]'));
  const calRows = Array.from(document.querySelectorAll('#calendar-events tbody tr[data-event]'));
  const calEmpty = document.getElementById('calendar-empty-row');
  for (const btn of calButtons) {
    btn.addEventListener('click', () => {
      const target = btn.dataset.calendarFilter;
      for (const item of calButtons) {
        item.setAttribute('aria-pressed', String(item === btn));
      }
      let visible = 0;
      for (const row of calRows) {
        const show = target === 'all' || row.dataset.event === target;
        row.hidden = !show;
        if (show) visible += 1;
      }
      if (calEmpty) calEmpty.hidden = visible > 0;
    });
  }

  // 数据健康表筛选
  const healthButtons = Array.from(document.querySelectorAll('[data-health-filter]'));
  const healthRows = Array.from(document.querySelectorAll('#health-table tbody tr[data-health-status]'));
  const healthEmpty = document.getElementById('health-empty-row');
  const healthVisibleCount = document.getElementById('health-visible-count');
  for (const btn of healthButtons) {
    btn.addEventListener('click', () => {
      const target = btn.dataset.healthFilter;
      for (const item of healthButtons) {
        item.setAttribute('aria-pressed', String(item === btn));
      }
      let visible = 0;
      for (const row of healthRows) {
        const st = row.dataset.healthStatus;
        const show =
          target === 'all' ||
          (target === 'live' && st === 'live') ||
          (target === 'nonlive' && st !== 'live');
        row.hidden = !show;
        if (show) visible += 1;
      }
      if (healthEmpty) healthEmpty.hidden = visible > 0;
      if (healthVisibleCount) healthVisibleCount.textContent = String(visible);
    });
  }

  // 顶部导航栏滚动高亮
  const navLinks = Array.from(document.querySelectorAll('.nav a[href^="#"]'));
  const sections = navLinks
    .map((link) => document.getElementById(link.getAttribute('href').slice(1)))
    .filter(Boolean);
  if ('IntersectionObserver' in window && sections.length) {
    const setActive = (id) => {
      for (const link of navLinks) {
        const match = link.getAttribute('href') === `#${id}`;
        link.classList.toggle('is-active', match);
        if (match) link.setAttribute('aria-current', 'location');
        else link.removeAttribute('aria-current');
      }
    };
    const visibleMap = new Map();
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          visibleMap.set(entry.target.id, entry.isIntersecting);
        }
        const firstVisible = sections.find((sec) => visibleMap.get(sec.id));
        if (firstVisible) setActive(firstVisible.id);
      },
      { rootMargin: '-20% 0px -65% 0px', threshold: 0 }
    );
    for (const sec of sections) observer.observe(sec);
    setActive(sections[0].id);
  }

  // 响应式窗口缩放防抖
  if (window.Plotly && plots.size) {
    let resizeTimer = null;
    window.addEventListener('resize', () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => {
        for (const plot of plots.values()) {
          try { window.Plotly.Plots.resize(plot); } catch {}
        }
      }, 120);
    });
  }

  document.documentElement.dataset.dashboardReady = 'true';
});
"""
