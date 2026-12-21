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
  --header-height: 62px;
  --location-bar-height: 36px;
  --sticky-offset: 98px;
  --zone-accent: #0f766e;
  --zone-soft: #f0fdfa;
  --zone-border: #99f6e4;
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

/* 6 大区柔和辨识色标 */
.zone-overview, [data-active-zone="overview"], [data-toc-zone="overview"] {
  --zone-accent: #0f766e;
  --zone-soft: #f0fdfa;
  --zone-border: #99f6e4;
}
.zone-backdrop, [data-active-zone="backdrop"], [data-toc-zone="backdrop"] {
  --zone-accent: #4338ca;
  --zone-soft: #eef2ff;
  --zone-border: #c7d2fe;
}
.zone-conditions, [data-active-zone="conditions"], [data-toc-zone="conditions"] {
  --zone-accent: #0369a1;
  --zone-soft: #f0f9ff;
  --zone-border: #bae6fd;
}
.zone-crowding, [data-active-zone="crowding"], [data-toc-zone="crowding"] {
  --zone-accent: #6d28d9;
  --zone-soft: #f5f3ff;
  --zone-border: #ddd6fe;
}
.zone-amplifiers, [data-active-zone="amplifiers"], [data-toc-zone="amplifiers"] {
  --zone-accent: #b45309;
  --zone-soft: #fffbeb;
  --zone-border: #fde68a;
}
.zone-calendar-health, [data-active-zone="calendar-health"], [data-toc-zone="calendar-health"] {
  --zone-accent: #334155;
  --zone-soft: #f1f5f9;
  --zone-border: #cbd5e1;
}

/* 顶部吸顶导航栏 */
.site-header {
  position: sticky;
  top: 0;
  z-index: 100;
  background: rgba(255, 255, 255, 0.94);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--border);
}
.site-header .wrap {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  min-height: 60px;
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
.nav-scroll-wrap {
  position: relative;
  display: flex;
  justify-content: center;
  flex: 1 1 auto;
  min-width: 0;
}
.nav {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
  justify-content: center;
  min-width: 0;
}
.nav a {
  padding: 5px 11px;
  border-radius: 7px;
  border: 1px solid transparent;
  color: #475569;
  font-size: 0.82rem;
  font-weight: 600;
  white-space: nowrap;
  transition: background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease, box-shadow 0.15s ease;
}
.nav a:hover {
  color: var(--text);
  background: var(--surface-muted);
}
.nav a.is-active {
  color: #0f172a;
  font-weight: 750;
  background: #eefaf8;
  border-color: #0f766e;
  box-shadow: inset 0 -2.5px 0 #0f766e, 0 1px 2px rgba(15, 118, 110, 0.12);
}

/* 吸顶位置条 + 阅读进度条 */
.location-bar {
  position: sticky;
  top: var(--header-height, 60px);
  z-index: 95;
  height: 36px;
  background: rgba(255, 255, 255, 0.94);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--border);
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.03);
}
.location-bar-inner {
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.location-crumb {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  flex: 1 1 auto;
  overflow: hidden;
  font-size: 0.78rem;
  line-height: 1.25;
}
.location-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--zone-accent, var(--accent));
  box-shadow: 0 0 0 2.5px var(--zone-soft, var(--accent-soft));
  flex-shrink: 0;
  transition: background-color 0.18s ease, box-shadow 0.18s ease;
}
.location-zone {
  font-weight: 750;
  color: var(--text);
  white-space: nowrap;
  flex-shrink: 0;
}
.location-sep {
  color: #94a3b8;
  font-weight: 600;
  flex-shrink: 0;
}
.location-module {
  color: var(--text-body);
  font-weight: 550;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
}
.toc-toggle {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 26px;
  padding: 0 10px;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text);
  font-size: 0.76rem;
  font-weight: 650;
  white-space: nowrap;
  flex-shrink: 0;
  transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease;
}
.toc-toggle:hover {
  background: var(--surface-subtle);
  border-color: #cbd5e1;
}
.toc-toggle[aria-expanded="true"] {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent);
}
.toc-caret {
  display: inline-block;
  font-size: 0.72rem;
  transition: transform 0.16s ease;
}
.toc-toggle[aria-expanded="true"] .toc-caret {
  transform: rotate(180deg);
}
.reading-progress {
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 2px;
  background: rgba(226, 232, 240, 0.55);
  overflow: hidden;
  pointer-events: none;
}
.reading-progress-fill {
  height: 100%;
  width: 0%;
  background: linear-gradient(90deg, #0f766e 0%, var(--zone-accent, #0f766e) 100%);
  transition: width 0.08s linear;
}

/* 一键分层目录抽屉（桌面右上菜单 / 手机底部抽屉） */
.toc-backdrop {
  position: fixed;
  inset: 0;
  z-index: 190;
  background: rgba(15, 23, 42, 0.34);
  backdrop-filter: blur(2px);
  -webkit-backdrop-filter: blur(2px);
}
.toc-drawer {
  position: fixed;
  top: calc(var(--sticky-offset, 98px) + 6px);
  right: max(24px, calc((100vw - 1360px) / 2));
  z-index: 200;
  width: min(392px, calc(100vw - 24px));
  max-height: min(74vh, 640px);
  display: flex;
  flex-direction: column;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: 0 18px 44px rgba(15, 23, 42, 0.16);
  overflow: hidden;
}
.toc-handle {
  display: none;
}
.toc-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 15px 11px;
  border-bottom: 1px solid var(--border);
  background: var(--surface-subtle);
  flex-shrink: 0;
}
.toc-head-title {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
}
.toc-head-title strong {
  font-size: 0.92rem;
  font-weight: 750;
  color: var(--text);
}
.toc-count {
  font-size: 0.72rem;
  font-weight: 600;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.toc-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text-body);
  font-size: 0.8rem;
  font-weight: 700;
  flex-shrink: 0;
}
.toc-close:hover {
  background: var(--surface-muted);
  color: var(--text);
}
.toc-body {
  padding: 10px 12px 14px;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.toc-group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.toc-zone-link {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 6px 9px;
  border-radius: 7px;
  border: 1px solid transparent;
  background: var(--surface-subtle);
  color: var(--text);
  font-size: 0.81rem;
  font-weight: 750;
  transition: background-color 0.14s ease, border-color 0.14s ease;
}
.toc-zone-link:hover {
  background: var(--zone-soft);
  border-color: var(--zone-border);
}
.toc-zone-link.is-active {
  background: var(--zone-soft);
  border-color: var(--zone-border);
  color: #0f172a;
}
.toc-zone-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--zone-accent);
  flex-shrink: 0;
}
.toc-zone-tag {
  font-size: 0.67rem;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--surface);
  color: var(--zone-accent);
  border: 1px solid var(--zone-border);
  white-space: nowrap;
  flex-shrink: 0;
}
.toc-zone-title {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.toc-zone-count {
  font-size: 0.7rem;
  font-weight: 650;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}
.toc-module-list {
  list-style: none;
  padding: 2px 0 2px 13px;
  margin: 0 0 0 12px;
  border-left: 1.5px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.toc-module-link {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 5px 9px;
  border-radius: 6px;
  color: var(--text-body);
  font-size: 0.79rem;
  font-weight: 550;
  transition: background-color 0.14s ease, color 0.14s ease;
}
.toc-module-link:hover {
  background: var(--surface-muted);
  color: var(--text);
}
.toc-module-link.is-active {
  background: var(--zone-soft);
  color: #0f172a;
  font-weight: 750;
  box-shadow: inset 3px 0 0 var(--zone-accent);
}
.toc-module-title {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.toc-parallel-tag {
  font-size: 0.65rem;
  font-weight: 700;
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--zone-soft);
  color: var(--zone-accent);
  border: 1px solid var(--zone-border);
  white-space: nowrap;
  flex-shrink: 0;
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
.hero-kpi-en {
  margin-top: 1px;
  font-size: 0.68rem;
  color: var(--muted);
  font-weight: 500;
  line-height: 1.3;
  letter-spacing: 0.01em;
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
[id] { scroll-margin-top: calc(var(--sticky-offset, 98px) + 12px); }

.zone { padding-top: var(--section-gap); }
.zone-header {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 14px 18px 13px;
  border-radius: var(--radius-md);
  background: linear-gradient(135deg, var(--zone-soft, var(--surface-subtle)) 0%, #ffffff 72%);
  border: 1px solid var(--border);
  border-top: 3px solid var(--zone-accent, var(--accent));
  box-shadow: var(--shadow-sm);
}
.zone-header-top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 14px;
}
.zone-title-wrap {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 6px 10px;
  min-width: 0;
}
.zone-en {
  font-size: 0.84rem;
  font-weight: 550;
  color: var(--muted);
  letter-spacing: 0.01em;
  line-height: 1.35;
}
.zone-tag {
  font-size: 0.74rem;
  font-weight: 750;
  padding: 2px 9px;
  border-radius: 5px;
  background: var(--surface);
  color: var(--zone-accent, var(--indigo));
  border: 1px solid var(--zone-border, var(--indigo-border));
  white-space: nowrap;
}
.zone-count {
  font-size: 0.73rem;
  font-weight: 650;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.zone-desc {
  font-size: 0.84rem;
  color: var(--text-body);
  line-height: 1.5;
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
.module.is-parallel-track {
  border-left: 4px solid var(--zone-accent, #0369a1);
  background: linear-gradient(180deg, #fafcff 0%, #ffffff 76px);
}
.module-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 16px;
  margin-bottom: 14px;
}
.module-head-main {
  min-width: 0;
  flex: 1 1 auto;
}
.module-head-badges {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
  max-width: 100%;
}
.parallel-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 0.73rem;
  font-weight: 700;
  color: var(--zone-accent, #0369a1);
  background: var(--zone-soft, #f0f9ff);
  border: 1px solid var(--zone-border, #bae6fd);
  white-space: nowrap;
}
.parallel-pill::before {
  content: "";
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--zone-accent, #0369a1);
  flex-shrink: 0;
}
.module-title-row {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 3px 10px;
  min-width: 0;
}
.module-head h3 {
  font-size: 1.08rem;
  font-weight: 750;
  color: var(--text);
}
.module-en {
  font-size: 0.8rem;
  font-weight: 550;
  color: var(--muted);
  letter-spacing: 0.01em;
  line-height: 1.4;
  overflow-wrap: anywhere;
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

/* AI 每日深度研报浅色研报面板（Schema v2） */
.ai-summary-panel {
  padding: 0;
  overflow: hidden;
  border-top: 3.5px solid var(--tone-bar, var(--accent));
  box-shadow: var(--shadow-md);
  background: var(--surface);
}
.ai-summary-panel.is-placeholder {
  border-top: 3px solid #cbd5e1;
  box-shadow: var(--shadow-sm);
}
.ai-summary-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 16px;
  padding: 16px 22px 14px;
  background: linear-gradient(135deg, var(--tone-bg, #f8fafc) 0%, #ffffff 64%);
  border-bottom: 1px solid var(--border-subtle);
}
.ai-summary-panel.is-placeholder .ai-summary-head {
  background: linear-gradient(135deg, #f8fafc 0%, #ffffff 74%);
  padding: 13px 22px 12px;
}
.ai-head-main {
  min-width: 0;
  flex: 1 1 220px;
}
.ai-title-row {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 4px 10px;
  min-width: 0;
}
.ai-mark {
  width: 9px;
  height: 9px;
  border-radius: 2px;
  background: var(--tone-bar, var(--accent));
  transform: rotate(45deg);
  align-self: center;
  flex-shrink: 0;
}
.ai-title-row h3 {
  font-size: 1.12rem;
  font-weight: 800;
  color: var(--text);
  letter-spacing: -0.015em;
  white-space: nowrap;
}
.ai-en {
  font-size: 0.77rem;
  font-weight: 550;
  color: var(--muted);
  letter-spacing: 0.015em;
  line-height: 1.35;
  overflow-wrap: anywhere;
}
.ai-badges {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  flex: 0 1 auto;
  max-width: 100%;
}
.ai-regime-badge {
  font-size: 0.78rem;
  font-weight: 750;
  padding: 3px 11px;
  letter-spacing: 0.015em;
}
.ai-verdict-tag {
  background: var(--surface);
  color: var(--text-body);
  border-color: var(--tone-border, var(--border));
}
.ai-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px 16px;
  padding: 8px 22px;
  background: var(--surface-subtle);
  border-bottom: 1px solid var(--border-subtle);
  font-size: 0.76rem;
  color: var(--muted);
}
.ai-meta span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.ai-meta strong {
  color: var(--text-body);
  font-weight: 650;
}
.ai-offpeak-chip {
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 0.7rem;
  font-weight: 650;
  background: var(--accent-soft);
  color: var(--accent);
  border: 1px solid var(--accent-border);
}
.ai-body {
  padding: 18px 22px 18px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
}
.ai-quick-layer {
  display: flex;
  flex-direction: column;
  gap: 13px;
  min-width: 0;
}
.ai-legacy-note {
  padding: 7px 12px;
  border-radius: var(--radius-sm);
  background: var(--surface-subtle);
  border: 1px dashed var(--border);
  font-size: 0.76rem;
  color: var(--muted);
  line-height: 1.5;
}
.ai-takeaway-card {
  padding: 15px 18px 15px;
  border-radius: var(--radius-md);
  background: linear-gradient(135deg, var(--tone-bg, var(--surface-subtle)) 0%, #ffffff 72%);
  border: 1px solid var(--tone-border, var(--border));
  border-left: 4px solid var(--tone-bar, var(--accent));
  min-width: 0;
}
.ai-takeaway-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 10px;
  margin-bottom: 8px;
}
.ai-takeaway-text {
  font-size: clamp(0.98rem, 1.15vw, 1.07rem);
  font-weight: 620;
  line-height: 1.72;
  color: var(--text);
  overflow-wrap: anywhere;
}
.ai-lines-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 11px;
  min-width: 0;
}
.ai-line-card {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 12px 14px;
  border-radius: var(--radius-md);
  background: var(--surface);
  border: 1px solid var(--border);
  border-top: 3px solid var(--tone-bar, #94a3b8);
  box-shadow: var(--shadow-sm);
  min-width: 0;
}
.ai-line-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px 8px;
  min-width: 0;
}
.ai-line-title-wrap {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
}
.ai-line-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--tone-bar, #94a3b8);
  box-shadow: 0 0 0 3px var(--tone-bg, #f1f5f9);
  flex-shrink: 0;
}
.ai-line-label {
  font-size: 0.86rem;
  font-weight: 750;
  color: var(--text);
  line-height: 1.3;
  min-width: 0;
}
.ai-line-status {
  font-size: 0.7rem;
  padding: 1px 8px;
}
.ai-line-metric-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.ai-line-metric {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 5px;
  background: var(--surface-muted);
  border: 1px solid var(--border);
  color: var(--text);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.73rem;
  font-weight: 700;
  line-height: 1.45;
  font-variant-numeric: tabular-nums;
  max-width: 100%;
  overflow-wrap: anywhere;
}
.ai-line-oneliner {
  font-size: 0.84rem;
  line-height: 1.6;
  color: var(--text-body);
  overflow-wrap: anywhere;
}
.ai-stance-bar {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 8px 11px;
  align-items: baseline;
  padding: 11px 15px;
  border-radius: var(--radius-md);
  background: var(--accent-soft);
  border: 1px solid var(--accent-border);
  min-width: 0;
}
.ai-stance-tag {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 5px;
  font-size: 0.73rem;
  font-weight: 750;
  background: var(--surface);
  color: var(--accent);
  border: 1px solid var(--accent-border);
  white-space: nowrap;
}
.ai-stance-text {
  font-size: 0.88rem;
  font-weight: 600;
  line-height: 1.62;
  color: #134e4a;
  min-width: 0;
  overflow-wrap: anywhere;
}
.ai-watchpoints {
  padding: 12px 15px 13px;
  border-radius: var(--radius-md);
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}
.ai-watch-head {
  font-size: 0.78rem;
  font-weight: 750;
  letter-spacing: 0.02em;
  color: var(--text);
}
.ai-watch-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.ai-watch-item {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 8px 10px;
  align-items: baseline;
  font-size: 0.84rem;
  line-height: 1.6;
  color: var(--text-body);
}
.ai-watch-badge {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 0.72rem;
  font-weight: 750;
  white-space: nowrap;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text-body);
}
.ai-watch-item.is-up .ai-watch-badge {
  background: #fff7ed;
  color: #c2410c;
  border-color: #fed7aa;
}
.ai-watch-item.is-down .ai-watch-badge {
  background: #ecfdf5;
  color: #047857;
  border-color: #a7f3d0;
}
.ai-watch-item.is-watch .ai-watch-badge {
  background: #eff6ff;
  color: #1d4ed8;
  border-color: #bfdbfe;
}
.ai-watch-text {
  min-width: 0;
  overflow-wrap: anywhere;
}

/* 第二层：原生折叠专业数据拆解 */
.ai-deep-dive {
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface-subtle);
  overflow: hidden;
  min-width: 0;
}
.ai-deep-summary {
  list-style: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 16px;
  background: linear-gradient(180deg, #f8fafc 0%, #f1f5f9 100%);
  color: var(--text);
  transition: background-color 0.15s ease;
  user-select: none;
}
.ai-deep-summary::-webkit-details-marker { display: none; }
.ai-deep-summary:hover {
  background: #eef2f7;
}
.ai-deep-summary-main {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 4px 10px;
  min-width: 0;
}
.ai-deep-summary-title {
  font-size: 0.86rem;
  font-weight: 750;
  color: var(--accent);
}
.ai-deep-summary-meta {
  font-size: 0.74rem;
  font-weight: 550;
  color: var(--muted);
}
.ai-deep-chevron {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 6px;
  background: var(--surface);
  border: 1px solid var(--border);
  color: var(--text-body);
  font-size: 0.8rem;
  flex-shrink: 0;
  transition: transform 0.18s ease, background-color 0.15s ease, color 0.15s ease;
}
.ai-deep-dive[open] > .ai-deep-summary {
  border-bottom: 1px solid var(--border);
}
.ai-deep-dive[open] > .ai-deep-summary .ai-deep-chevron {
  transform: rotate(180deg);
  background: var(--accent-soft);
  border-color: var(--accent-border);
  color: var(--accent);
}
.ai-deep-content {
  padding: 15px 16px 0;
  background: var(--surface);
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
}
.ai-deep-content .ai-foot {
  margin: 0 -16px;
  padding: 10px 16px 12px;
}
.ai-headline-box {
  padding: 14px 16px 13px;
  border-radius: var(--radius-md);
  background: linear-gradient(180deg, var(--surface-subtle) 0%, #ffffff 100%);
  border: 1px solid var(--border);
  border-left: 3.5px solid var(--tone-bar, var(--accent));
  min-width: 0;
}
.ai-headline-top {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 10px;
  margin-bottom: 7px;
}
.ai-kicker {
  font-size: 0.73rem;
  font-weight: 800;
  letter-spacing: 0.04em;
  color: var(--tone, var(--accent));
}
.ai-regime-tilt {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 0.73rem;
  font-weight: 650;
  line-height: 1.4;
  background: rgba(255, 255, 255, 0.92);
  color: var(--tone, var(--text));
  border: 1px solid var(--tone-border, var(--border));
  max-width: 100%;
  overflow-wrap: anywhere;
}
.ai-headline-text {
  font-size: clamp(0.92rem, 1.05vw, 0.98rem);
  font-weight: 600;
  line-height: 1.68;
  color: var(--text);
  overflow-wrap: anywhere;
  font-variant-numeric: tabular-nums;
}
.ai-conditions-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 13px;
  align-items: stretch;
  min-width: 0;
}
.ai-cond-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px 16px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  min-width: 0;
}
.ai-cond-down {
  background: linear-gradient(180deg, #f2fcf7 0%, #ffffff 100%);
  border-color: #a7f3d0;
  border-top: 2.5px solid #10b981;
}
.ai-cond-up {
  background: linear-gradient(180deg, #fffaf3 0%, #ffffff 100%);
  border-color: #fed7aa;
  border-top: 2.5px solid #f97316;
}
.ai-cond-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 10px;
}
.ai-cond-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 0.77rem;
  font-weight: 750;
  line-height: 1.45;
}
.ai-cond-down .ai-cond-badge {
  background: #ecfdf5;
  color: #047857;
  border: 1px solid #a7f3d0;
}
.ai-cond-up .ai-cond-badge {
  background: #fff7ed;
  color: #c2410c;
  border: 1px solid #fed7aa;
}
.ai-cond-hint {
  font-size: 0.72rem;
  color: var(--muted);
  font-weight: 500;
}
.ai-cond-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1 0 auto;
}
.ai-cond-list li {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 9px;
  align-items: start;
  font-size: 0.86rem;
  line-height: 1.62;
  color: var(--text-body);
  font-variant-numeric: tabular-nums;
}
.ai-cond-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  margin-top: 9px;
  flex-shrink: 0;
}
.ai-cond-down .ai-cond-dot { background: #10b981; }
.ai-cond-up .ai-cond-dot { background: #f97316; }
.ai-sections-stack {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}
.ai-section-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-left: 3px solid var(--accent-border);
  border-radius: var(--radius-md);
  padding: 15px 20px 16px;
  min-width: 0;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.025);
}
.ai-sec-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 12px;
  margin-bottom: 9px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--border-subtle);
}
.ai-sec-title-wrap {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
  flex: 1 1 180px;
}
.ai-sec-num {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 26px;
  height: 22px;
  padding: 0 6px;
  border-radius: 5px;
  background: var(--accent-soft);
  color: var(--accent);
  border: 1px solid var(--accent-border);
  font-size: 0.73rem;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.02em;
  flex-shrink: 0;
}
.ai-sec-title {
  font-size: 0.96rem;
  font-weight: 750;
  color: var(--text);
  line-height: 1.38;
  min-width: 0;
  overflow-wrap: anywhere;
}
.ai-sec-tag {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 0.7rem;
  font-weight: 650;
  color: var(--muted);
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  white-space: nowrap;
  flex-shrink: 0;
}
.ai-sec-body {
  font-size: 0.91rem;
  line-height: 1.75;
  color: var(--text-body);
  max-width: 74em;
  overflow-wrap: anywhere;
  font-variant-numeric: tabular-nums;
}
.ai-caveats {
  padding: 9px 13px;
  border-radius: var(--radius-sm);
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-left: 3px solid #94a3b8;
  font-size: 0.79rem;
  line-height: 1.62;
  color: var(--muted);
  overflow-wrap: anywhere;
}
.ai-caveats strong {
  color: var(--text-body);
  font-weight: 650;
}
.ai-item-text {
  min-width: 0;
  overflow-wrap: anywhere;
}
.ai-empty-note {
  font-size: 0.83rem;
  color: var(--muted);
}
.ai-foot {
  padding: 10px 22px 12px;
  border-top: 1px solid var(--border-subtle);
  background: var(--surface-subtle);
  font-size: 0.74rem;
  color: var(--muted);
  line-height: 1.58;
}
.ai-placeholder-body {
  padding: 13px 22px 15px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 0.85rem;
  line-height: 1.62;
  color: var(--text-body);
}
.ai-placeholder-body code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.78rem;
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--surface-muted);
  color: var(--text);
  border: 1px solid var(--border);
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
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 6px 10px;
  min-width: 0;
}
.card-title-group {
  min-width: 0;
  flex: 1 1 155px;
}
.card-heading h4 {
  font-size: 0.9rem;
  font-weight: 700;
  color: var(--text);
  line-height: 1.35;
  min-width: 0;
}
.metric-card.wide .card-heading h4 { font-size: 0.98rem; }
.card-en {
  margin-top: 2px;
  font-size: 0.72rem;
  font-weight: 500;
  color: #64748b;
  line-height: 1.35;
  overflow-wrap: break-word;
  word-break: normal;
}
.card-code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.69rem;
  font-weight: 600;
  color: #475569;
}
.card-badges {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex: 0 1 auto;
  flex-wrap: wrap;
  justify-content: flex-start;
  max-width: 100%;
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
  max-width: 100%;
}
.micro-tag.is-accent {
  background: var(--accent-soft);
  color: var(--accent);
  border-color: var(--accent-border);
}
.micro-tag.is-pending {
  background: #f1f5f9;
  color: #64748b;
  border-color: #cbd5e1;
  font-weight: 550;
}
.micro-tag.is-warn {
  background: #fffbeb;
  color: #b45309;
  border-color: #fde68a;
}
.micro-tag.is-orange {
  background: #fff7ed;
  color: #c2410c;
  border-color: #fed7aa;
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
.health-freshness-legend {
  line-height: 1.65;
  font-size: 0.8rem;
  color: var(--text-body);
}
.health-freshness-legend .micro-tag {
  margin: 0 3px;
  vertical-align: baseline;
}
.ai-summary-panel .snapshot-notice {
  margin: 0 0 12px;
  line-height: 1.6;
}

/* 2Y-10Y 收益率曲线三层联动：总览条件提醒横幅 & L1 背景监测条/轻卡 */
.yc-overview-banner {
  margin-top: 14px;
  padding: 11px 16px;
  border-radius: var(--radius-md);
  background: linear-gradient(135deg, var(--tone-bg, #fff7ed) 0%, #ffffff 78%);
  border: 1px solid var(--tone-border, var(--border));
  border-left: 4px solid var(--tone-bar, #f97316);
  box-shadow: var(--shadow-sm);
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 14px;
  min-width: 0;
}
.yc-banner-main {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 10px;
  min-width: 0;
  flex: 1 1 320px;
  font-size: 0.84rem;
  line-height: 1.5;
  color: var(--text-body);
}
.yc-banner-title {
  font-weight: 750;
  color: var(--text);
  white-space: nowrap;
}
.yc-banner-num {
  font-size: 0.9rem;
  font-weight: 800;
  color: var(--tone, var(--text));
  white-space: nowrap;
}
.yc-banner-summary {
  color: var(--text-body);
  overflow-wrap: anywhere;
}
.yc-banner-confirm {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  border-radius: 4px;
  background: rgba(255, 255, 255, 0.85);
  border: 1px solid var(--tone-border, var(--border));
  color: var(--text-body);
  font-size: 0.74rem;
  font-weight: 600;
}
.yc-backdrop {
  margin-top: 16px;
  border-radius: var(--radius-md);
  min-width: 0;
  box-shadow: var(--shadow-sm);
}
.yc-backdrop.is-calm {
  padding: 12px 16px;
  background: var(--surface-subtle);
  border: 1px solid var(--border);
  border-left: 3px solid #94a3b8;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px 16px;
}
.yc-backdrop.is-alert {
  padding: 14px 18px 15px;
  background: linear-gradient(135deg, var(--tone-bg, #fff7ed) 0%, #ffffff 74%);
  border: 1px solid var(--tone-border, var(--border));
  border-left: 4px solid var(--tone-bar, #f97316);
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.yc-backdrop-main {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
  flex: 1 1 360px;
}
.yc-backdrop-top,
.yc-backdrop-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 12px;
  min-width: 0;
}
.yc-backdrop.is-calm .yc-backdrop-top {
  justify-content: flex-start;
  gap: 6px 10px;
}
.yc-title-wrap {
  display: inline-flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 4px 8px;
  min-width: 0;
}
.yc-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--tone-bar, #94a3b8);
  box-shadow: 0 0 0 2.5px var(--tone-bg, #f1f5f9);
  align-self: center;
  flex-shrink: 0;
}
.yc-title {
  font-size: 0.9rem;
  font-weight: 750;
  color: var(--text);
  line-height: 1.35;
}
.yc-en {
  font-size: 0.74rem;
  font-weight: 550;
  color: var(--muted);
  letter-spacing: 0.01em;
}
.yc-inline-chips,
.yc-facts {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 8px;
  min-width: 0;
}
.yc-metric-pill {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  border-radius: 5px;
  background: var(--surface);
  border: 1px solid var(--border);
  color: var(--text);
  font-size: 0.79rem;
  font-weight: 750;
}
.yc-fact-chip {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 5px;
  background: rgba(255, 255, 255, 0.9);
  border: 1px solid var(--border);
  color: var(--text-body);
  font-size: 0.76rem;
  font-weight: 600;
  line-height: 1.45;
  max-width: 100%;
  overflow-wrap: anywhere;
}
.yc-backdrop.is-alert .yc-fact-chip {
  border-color: var(--tone-border, var(--border));
}
.yc-fact-chip.is-primary {
  font-size: 0.82rem;
  font-weight: 800;
  color: var(--tone, var(--text));
  background: var(--surface);
}
.yc-asof {
  font-size: 0.74rem;
  color: var(--muted);
  white-space: nowrap;
}
.yc-detail {
  font-size: 0.82rem;
  line-height: 1.58;
  color: var(--text-body);
  overflow-wrap: anywhere;
}
.yc-jump-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 5px 11px;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--accent);
  font-size: 0.78rem;
  font-weight: 700;
  white-space: nowrap;
  flex-shrink: 0;
  transition: background-color 0.14s ease, border-color 0.14s ease, color 0.14s ease;
}
.yc-jump-link:hover {
  background: var(--accent-soft);
  border-color: var(--accent-border);
  color: var(--accent);
}
.yc-overview-banner .yc-jump-link,
.yc-backdrop.is-alert .yc-jump-link {
  border-color: var(--tone-border, var(--border));
  color: var(--tone, var(--accent));
}
.yc-overview-banner .yc-jump-link:hover,
.yc-backdrop.is-alert .yc-jump-link:hover {
  background: var(--tone-bg, var(--accent-soft));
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
.stage-en {
  font-size: 0.72rem;
  font-weight: 550;
  color: var(--muted);
  line-height: 1.3;
  margin-top: -3px;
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
.sig-en { font-weight: 500; color: var(--muted); font-size: 0.71rem; }
.sig-state { font-weight: 700; white-space: nowrap; color: var(--tone); }
.sig-reason { color: var(--muted); font-size: 0.72rem; }

/* 传导链桌面端交互切换条与共享整行宽幅明细面板 */
.chain-toggle-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 30px;
  padding: 0 12px;
  border-radius: 7px;
  border: 1px solid var(--border);
  background: var(--surface-subtle);
  color: var(--text);
  font-size: 0.78rem;
  font-weight: 650;
  white-space: nowrap;
  transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease, box-shadow 0.15s ease;
}
.chain-toggle-btn:hover {
  background: var(--accent-soft);
  border-color: var(--accent-border);
  color: var(--accent);
}
.chain-toggle-btn.is-active,
.chain-toggle-btn[aria-expanded="true"] {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent);
  box-shadow: 0 1px 3px rgba(15, 118, 110, 0.12);
}
.chain-toggle-caret {
  display: inline-block;
  font-size: 0.74rem;
  line-height: 1;
  transition: transform 0.16s ease;
}
.chain-toggle-btn[aria-expanded="true"] .chain-toggle-caret {
  transform: rotate(180deg);
}
.stage-card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 8px 12px;
  border-top: 1px solid var(--border-subtle);
  background: var(--surface);
  border-radius: 0 0 calc(var(--radius-md) - 1px) calc(var(--radius-md) - 1px);
  font-size: 0.75rem;
  font-weight: 650;
  color: var(--accent);
  white-space: nowrap;
  transition: background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease;
}
.stage-foot-text {
  overflow: hidden;
  text-overflow: ellipsis;
}
.stage-foot-caret {
  font-size: 0.74rem;
  line-height: 1;
  color: var(--muted);
  flex-shrink: 0;
  transition: transform 0.16s ease, color 0.15s ease;
}
#fragility-chain:not([data-chain-enhanced="true"]) .chain-desktop-only {
  display: none;
}
@media (min-width: 861px) {
  #fragility-chain[data-chain-enhanced="true"] .stage-detail {
    display: none;
  }
  #fragility-chain[data-chain-enhanced="true"] .stage-card {
    position: relative;
    overflow: visible;
    cursor: pointer;
    transition: transform 0.16s ease, box-shadow 0.16s ease, border-color 0.16s ease, background-color 0.16s ease;
  }
  #fragility-chain[data-chain-enhanced="true"] .stage-card .stage-main {
    border-radius: calc(var(--radius-md) - 2px) calc(var(--radius-md) - 2px) 0 0;
  }
  #fragility-chain[data-chain-enhanced="true"] .stage-card:hover {
    transform: translateY(-2px);
    border-color: var(--tone-border);
    box-shadow: 0 6px 16px rgba(15, 23, 42, 0.08);
  }
  #fragility-chain[data-chain-enhanced="true"] .stage-card:hover .stage-card-foot {
    background: var(--surface-subtle);
  }
  #fragility-chain[data-chain-enhanced="true"] .stage-card:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }
  #fragility-chain[data-chain-enhanced="true"] .stage-card.is-selected {
    transform: none;
    border-color: var(--tone-bar);
    box-shadow: 0 0 0 1.5px var(--tone-bar), 0 8px 20px rgba(15, 23, 42, 0.09);
  }
  #fragility-chain[data-chain-enhanced="true"] .stage-card.is-selected .stage-main {
    background: linear-gradient(180deg, var(--tone-bg) 0%, #ffffff 78%);
  }
  #fragility-chain[data-chain-enhanced="true"] .stage-card.is-selected .stage-card-foot {
    background: var(--tone-bg);
    border-top-color: var(--tone-border);
    color: var(--tone);
  }
  #fragility-chain[data-chain-enhanced="true"] .stage-card.is-selected .stage-foot-caret {
    transform: rotate(180deg);
    color: var(--tone);
  }
  #fragility-chain[data-chain-enhanced="true"] .stage-card.is-selected::before,
  #fragility-chain[data-chain-enhanced="true"] .stage-card.is-selected::after {
    content: "";
    position: absolute;
    left: 50%;
    transform: translateX(-50%);
    width: 0;
    height: 0;
    border-style: solid;
    pointer-events: none;
    z-index: 2;
  }
  #fragility-chain[data-chain-enhanced="true"] .stage-card.is-selected::before {
    bottom: -10px;
    border-width: 9px 9px 0 9px;
    border-color: var(--tone-bar) transparent transparent transparent;
  }
  #fragility-chain[data-chain-enhanced="true"] .stage-card.is-selected::after {
    bottom: -7.5px;
    border-width: 8px 8px 0 8px;
    border-color: var(--tone-bg) transparent transparent transparent;
  }
}

.chain-detail-panel {
  margin-top: 14px;
  background: linear-gradient(180deg, #fafcff 0%, #f8fafc 100%);
  border: 1px solid var(--border);
  border-top: 3px solid var(--accent);
  border-radius: var(--radius-md);
  padding: 15px 18px 17px;
  box-shadow: var(--shadow-md);
}
.chain-detail-panel[data-panel-mode="single"] {
  border-color: var(--tone-border, var(--border));
  border-top: 3px solid var(--tone-bar, var(--accent));
  box-shadow: inset 3px 0 0 var(--tone-bar, var(--accent)), var(--shadow-md);
}
.chain-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 14px;
  padding-bottom: 12px;
  margin-bottom: 14px;
  border-bottom: 1px solid var(--border);
}
.chain-panel-title-wrap {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 9px;
  min-width: 0;
}
.chain-panel-idx {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  border-radius: 5px;
  background: var(--tone-bg, var(--accent-soft));
  color: var(--tone, var(--accent));
  border: 1px solid var(--tone-border, var(--accent-border));
  font-size: 0.74rem;
  font-weight: 750;
  white-space: nowrap;
}
.chain-panel-sep {
  color: #cbd5e1;
  font-weight: 700;
}
.chain-panel-name {
  font-size: 0.98rem;
  font-weight: 750;
  color: var(--text);
}
.chain-panel-en {
  font-size: 0.78rem;
  font-weight: 550;
  color: var(--muted);
  letter-spacing: 0.01em;
}
.chain-panel-count {
  font-size: 0.78rem;
  font-weight: 650;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.chain-panel-actions {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  flex-shrink: 0;
}
.chain-panel-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 28px;
  padding: 0 11px;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text-body);
  font-size: 0.76rem;
  font-weight: 650;
  white-space: nowrap;
  transition: background-color 0.14s ease, border-color 0.14s ease, color 0.14s ease;
}
.chain-panel-btn:hover {
  background: var(--accent-soft);
  border-color: var(--accent-border);
  color: var(--accent);
}
.chain-panel-btn.is-close:hover {
  background: var(--surface-muted);
  border-color: #cbd5e1;
  color: var(--text);
}
.chain-panel-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.chain-stage-group {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.chain-detail-panel[data-panel-mode="all"] .chain-stage-group + .chain-stage-group {
  padding-top: 14px;
  border-top: 1px dashed var(--border);
}
.chain-detail-panel[data-panel-mode="single"] .chain-group-head {
  display: none;
}
.chain-group-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 12px;
}
.chain-group-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 8px;
  min-width: 0;
}
.chain-group-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--tone-bar);
  box-shadow: 0 0 0 2.5px var(--tone-bg);
  flex-shrink: 0;
}
.chain-group-idx {
  font-size: 0.76rem;
  font-weight: 750;
  color: var(--tone);
}
.chain-group-sep {
  color: #cbd5e1;
  font-weight: 700;
}
.chain-group-name {
  font-size: 0.9rem;
  font-weight: 750;
  color: var(--text);
}
.chain-group-en {
  font-size: 0.75rem;
  font-weight: 550;
  color: var(--muted);
}
.chain-group-meta {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 8px;
}
.chain-group-count {
  font-size: 0.75rem;
  font-weight: 600;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.chain-signal-grid {
  list-style: none;
  padding: 0;
  margin: 0;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.chain-signal-grid[data-cols="1"] { grid-template-columns: minmax(0, 1fr); }
.chain-signal-grid[data-cols="2"] { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.chain-signal-grid[data-cols="4"] { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.chain-signal-card {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 11px 13px 10px;
  border-radius: var(--radius-sm);
  background: var(--surface);
  border: 1px solid var(--border);
  border-left: 3px solid var(--tone-bar);
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
}
.chain-signal-card.is-on {
  background: #fffcf8;
  border-color: var(--tone-border);
  border-left-color: var(--tone-bar);
}
.chain-sig-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
}
.chain-sig-titles {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.chain-sig-name-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
}
.chain-sig-name {
  font-size: 0.85rem;
  font-weight: 700;
  color: var(--text);
  line-height: 1.35;
}
.chain-sig-en {
  font-size: 0.71rem;
  font-weight: 500;
  color: var(--muted);
  line-height: 1.3;
}
.chain-sig-badge {
  flex-shrink: 0;
  margin-top: 1px;
}
.chain-sig-reason {
  font-size: 0.79rem;
  color: var(--text-body);
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.chain-sig-meta {
  margin-top: auto;
  padding-top: 7px;
  border-top: 1px dashed var(--border-subtle);
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 4px 8px;
  font-size: 0.72rem;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.chain-sig-date {
  white-space: nowrap;
}
.chain-sig-empty {
  font-size: 0.8rem;
  color: var(--muted);
  margin: 0;
}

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
  transition: border-color 0.15s ease;
}
.chart-panel:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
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
.chart-controls {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 8px;
  margin: 2px 4px 6px;
  min-width: 0;
}
.chart-segmented {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 2px;
  padding: 2px;
  border-radius: 7px;
  background: var(--surface-muted);
  border: 1px solid var(--border);
  max-width: 100%;
}
.chart-segmented button {
  border: 1px solid transparent;
  background: transparent;
  color: var(--muted);
  font-size: 0.72rem;
  font-weight: 650;
  line-height: 1.3;
  padding: 3px 8px;
  border-radius: 5px;
  white-space: nowrap;
  min-height: 24px;
  transition: all 0.14s ease;
}
.chart-segmented button:hover { color: var(--text); }
.chart-segmented button[aria-pressed="true"] {
  background: var(--surface);
  color: var(--accent);
  border-color: var(--accent-border);
  box-shadow: var(--shadow-sm);
}
.chart-windows {
  margin-left: auto;
}
.inspector-empty-note {
  color: var(--muted);
  font-style: normal;
  font-size: 0.73rem;
}
.chart-inspector {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px 10px;
  margin: 4px 4px 6px;
  padding: 6px 9px;
  border-radius: var(--radius-sm);
  background: var(--surface-subtle);
  border: 1px solid var(--border-subtle);
  font-size: 0.75rem;
  line-height: 1.45;
  min-width: 0;
}
.inspector-readout {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 10px;
  min-width: 0;
  flex: 1 1 auto;
  font-variant-numeric: tabular-nums;
}
.inspector-x {
  font-weight: 750;
  color: var(--text);
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 4px;
  padding: 1px 6px;
  font-size: 0.73rem;
  max-width: 100%;
  overflow-wrap: anywhere;
  flex-shrink: 0;
}
.inspector-items {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 3px 10px;
  min-width: 0;
}
.inspector-item {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
  color: var(--text-body);
  min-width: 0;
  max-width: 100%;
  overflow-wrap: anywhere;
}
.inspector-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}
.inspector-name {
  color: var(--muted);
  font-weight: 550;
}
.inspector-val {
  color: var(--text);
  font-weight: 700;
  white-space: nowrap;
}
.inspector-note {
  display: inline-flex;
  align-items: center;
  padding: 0 6px;
  border-radius: 4px;
  font-size: 0.69rem;
  font-weight: 650;
  background: #fffbeb;
  color: #b45309;
  border: 1px solid #fde68a;
  max-width: 100%;
  overflow-wrap: anywhere;
}
.inspector-controls {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}
.inspector-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 28px;
  min-width: 30px;
  padding: 0 7px;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text-body);
  font-size: 0.74rem;
  font-weight: 700;
  line-height: 1;
  transition: background-color 0.14s ease, border-color 0.14s ease, color 0.14s ease;
  white-space: nowrap;
}
.inspector-btn:hover:not(:disabled) {
  background: var(--accent-soft);
  border-color: var(--accent-border);
  color: var(--accent);
}
.inspector-btn:active:not(:disabled) {
  background: #ccfbf1;
}
.inspector-btn:disabled {
  opacity: 0.42;
  cursor: default;
}
.inspector-latest {
  padding: 0 9px;
  font-size: 0.72rem;
  font-weight: 650;
}
.inspector-latest[data-at-latest="true"] {
  background: var(--accent-soft);
  border-color: var(--accent-border);
  color: var(--accent);
  opacity: 0.85;
}
.plot {
  width: 100%;
  max-width: 100%;
  min-height: 220px;
  min-width: 0;
  touch-action: pan-y !important;
  user-select: none;
  -webkit-user-select: none;
}
.plot.plot-empty {
  min-height: auto;
  height: auto !important;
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
.js-plotly-plot,
.js-plotly-plot .plotly,
.js-plotly-plot .svg-container,
.js-plotly-plot .main-svg,
.js-plotly-plot .draglayer,
.js-plotly-plot .nsewdrag {
  touch-action: pan-y !important;
}
.js-plotly-plot .nsewdrag {
  cursor: pointer !important;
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
.summary-band .micro-tag {
  white-space: normal;
  line-height: 1.45;
  padding: 3px 8px;
  overflow-wrap: break-word;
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
.table td .td-val { display: block; min-width: 0; }
.table td.num .td-val { text-align: right; }
.table .td-title { font-weight: 650; color: var(--text); }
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
  #fragility-chain[data-chain-enhanced="true"] .stage-card.is-selected::before,
  #fragility-chain[data-chain-enhanced="true"] .stage-card.is-selected::after {
    display: none;
  }
  .chain-signal-grid[data-cols="4"],
  .chain-signal-grid[data-cols="3"] {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .split-layout { grid-template-columns: minmax(0, 1fr); }
}

@media (max-width: 860px) {
  :root {
    --header-height: 82px;
    --sticky-offset: 118px;
  }
  .wrap { width: calc(100% - 28px); }
  .site-header .wrap {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 6px 10px;
    padding-block: 8px;
  }
  .nav-scroll-wrap {
    grid-row: 2;
    grid-column: 1 / -1;
    justify-content: flex-start;
  }
  .nav {
    justify-content: flex-start;
    gap: 3px;
  }
  .health-pill { grid-row: 1; grid-column: 2; }
  .grid, .grid-3, .grid-5 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .chain-steps {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    align-items: start;
  }
  .chain-desktop-only { display: none !important; }
  .stage-card .explainer {
    flex: 0 0 auto;
    margin-top: 0;
  }
  .stage-detail { display: block; }
  .factor-dates, .health-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .member-boards { grid-template-columns: minmax(0, 1fr); }
  .transmission-bar {
    grid-template-columns: minmax(0, 1fr);
    gap: 6px;
  }
  .tx-arrow { transform: rotate(90deg); line-height: 1; }
}

@media (max-width: 720px) {
  .ai-conditions-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 10px;
  }
  .ai-lines-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 8px;
  }
  .toc-drawer {
    top: auto;
    right: 0;
    left: 0;
    bottom: 0;
    width: 100%;
    max-height: 78vh;
    border-radius: 16px 16px 0 0;
    border-bottom: 0;
    border-left: 0;
    border-right: 0;
    box-shadow: 0 -10px 32px rgba(15, 23, 42, 0.2);
  }
  .toc-handle {
    display: block;
    width: 38px;
    height: 4px;
    border-radius: 999px;
    background: #cbd5e1;
    margin: 8px auto 0;
    flex-shrink: 0;
  }
  .toc-head {
    padding: 10px 16px 10px;
  }
  .toc-body {
    padding: 10px 14px 20px;
  }
  .toc-zone-link {
    padding: 8px 10px;
    font-size: 0.84rem;
  }
  .toc-module-link {
    padding: 7px 10px;
    font-size: 0.82rem;
  }
}

@media (max-width: 600px) {
  :root {
    --section-gap: 26px;
    --header-height: 74px;
    --sticky-offset: 110px;
  }
  .wrap { width: calc(100% - 20px); }
  .site-header .wrap {
    min-height: 0;
    padding-block: 6px;
    gap: 5px 8px;
  }
  .brand { font-size: 0.83rem; gap: 7px; min-width: 0; }
  .nav-scroll-wrap {
    overflow: hidden;
  }
  .nav-scroll-wrap::before,
  .nav-scroll-wrap::after {
    content: "";
    position: absolute;
    top: 0;
    bottom: 0;
    width: 24px;
    pointer-events: none;
    z-index: 2;
    opacity: 0;
    transition: opacity 0.16s ease;
  }
  .nav-scroll-wrap::before {
    left: 0;
    background: linear-gradient(90deg, rgba(255, 255, 255, 0.96) 0%, rgba(255, 255, 255, 0) 100%);
  }
  .nav-scroll-wrap::after {
    right: 0;
    background: linear-gradient(270deg, rgba(255, 255, 255, 0.96) 0%, rgba(255, 255, 255, 0) 100%);
  }
  .nav-scroll-wrap.has-left-fade::before,
  .nav-scroll-wrap.has-right-fade::after {
    opacity: 1;
  }
  .nav {
    width: 100%;
    flex-wrap: nowrap;
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
    scrollbar-width: none;
    padding-bottom: 2px;
    gap: 4px;
  }
  .nav::-webkit-scrollbar { display: none; }
  .nav a { padding: 4px 8px; font-size: 0.75rem; flex-shrink: 0; }
  .health-pill { padding: 4px 8px; font-size: 0.7rem; }
  .location-bar { height: 35px; }
  .location-crumb { font-size: 0.74rem; gap: 5px; }
  .toc-toggle { height: 25px; padding: 0 8px; font-size: 0.73rem; }
  .zone-header { padding: 11px 13px 11px; gap: 5px; }
  .zone-desc { font-size: 0.79rem; }
  .micro-tag {
    white-space: normal;
    line-height: 1.45;
    padding: 3px 8px;
    overflow-wrap: break-word;
  }
  .hero { padding: 16px 0 14px; }
  .hero-kpis { grid-template-columns: minmax(0, 1fr); gap: 8px; }
  .legend-bar { margin-top: 12px; padding: 7px 10px; gap: 5px 8px; }
  .module { padding: 13px; border-radius: 10px; }
  .ai-summary-panel { padding: 0; }
  .ai-summary-head { padding: 10px 13px 9px; gap: 6px 8px; }
  .ai-summary-panel.is-placeholder .ai-summary-head { padding: 10px 13px 9px; }
  .ai-title-row h3 { font-size: 0.98rem; }
  .ai-en { font-size: 0.7rem; }
  .ai-meta { padding: 6px 13px; gap: 3px 10px; font-size: 0.7rem; }
  .ai-body { padding: 10px 12px 12px; gap: 8px; }
  .ai-quick-layer { gap: 8px; }
  .ai-takeaway-card { padding: 10px 12px; }
  .ai-takeaway-top { margin-bottom: 5px; gap: 4px 8px; }
  .ai-takeaway-text { font-size: 0.89rem; line-height: 1.62; }
  .ai-lines-grid { gap: 6px; }
  .ai-line-card { padding: 8px 11px; gap: 4px; }
  .ai-line-label { font-size: 0.81rem; }
  .ai-line-metric { padding: 1px 7px; font-size: 0.7rem; }
  .ai-line-oneliner { font-size: 0.79rem; line-height: 1.48; }
  .ai-stance-bar { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 8px; padding: 8px 11px; }
  .ai-stance-tag { padding: 1px 7px; font-size: 0.7rem; }
  .ai-stance-text { font-size: 0.8rem; line-height: 1.5; flex: 1 1 200px; }
  .ai-watchpoints { padding: 8px 11px 9px; gap: 5px; }
  .ai-watch-head { font-size: 0.74rem; }
  .ai-watch-list { gap: 5px; }
  .ai-watch-item { grid-template-columns: auto minmax(0, 1fr); gap: 6px 8px; align-items: baseline; font-size: 0.78rem; line-height: 1.48; }
  .ai-watch-badge { padding: 0 7px; font-size: 0.69rem; }
  .ai-deep-summary { padding: 9px 11px; }
  .ai-deep-summary-title { font-size: 0.8rem; }
  .ai-deep-summary-meta { font-size: 0.7rem; }
  .ai-deep-content { padding: 11px 11px 0; gap: 10px; }
  .ai-deep-content .ai-foot { margin: 0 -11px; padding: 8px 11px 10px; }
  .ai-headline-box { padding: 11px 12px; }
  .ai-headline-text { font-size: 0.88rem; line-height: 1.65; }
  .ai-cond-card { padding: 12px 13px; gap: 8px; }
  .ai-cond-list li { font-size: 0.83rem; line-height: 1.6; }
  .ai-section-card { padding: 13px 14px 14px; }
  .ai-sec-title { font-size: 0.92rem; }
  .ai-sec-body { font-size: 0.86rem; line-height: 1.75; max-width: none; }
  .ai-caveats { padding: 8px 11px; font-size: 0.76rem; }
  .ai-foot { padding: 9px 14px 11px; font-size: 0.72rem; }
  .ai-placeholder-body { padding: 11px 14px 13px; font-size: 0.82rem; }
  .grid, .grid-2, .grid-3, .grid-5, .chart-grid, .chain-steps {
    grid-template-columns: minmax(0, 1fr);
    gap: 10px;
  }
  .factor-dates, .health-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px; }
  .chart-panel { padding: 10px 4px 2px; }
  .chart-controls { margin: 2px 2px 5px; gap: 5px; }
  .chart-windows { margin-left: 0; }
  .chart-segmented button { padding: 4px 8px; min-height: 26px; font-size: 0.71rem; }
  .chart-inspector {
    flex-direction: column;
    align-items: stretch;
    gap: 5px;
    margin: 4px 2px 6px;
    padding: 5px 8px;
    font-size: 0.72rem;
    line-height: 1.35;
  }
  .inspector-items { gap: 2px 8px; }
  .inspector-controls { justify-content: flex-end; }
  .zone-en { font-size: 0.78rem; }
  .module-en { font-size: 0.74rem; }
  .yc-overview-banner {
    padding: 10px 12px;
    flex-direction: column;
    align-items: stretch;
    gap: 8px;
  }
  .yc-banner-main {
    flex: 1 1 auto;
    font-size: 0.8rem;
    gap: 5px 7px;
  }
  .yc-backdrop.is-calm {
    padding: 11px 12px;
    flex-direction: column;
    align-items: stretch;
    gap: 8px;
  }
  .yc-backdrop.is-alert {
    padding: 12px 13px;
    gap: 8px;
  }
  .yc-backdrop-main {
    flex: 1 1 auto;
  }
  .yc-backdrop-head {
    flex-direction: column;
    align-items: stretch;
    gap: 7px;
  }
  .yc-title { font-size: 0.86rem; }
  .yc-en { font-size: 0.7rem; }
  .yc-detail { font-size: 0.79rem; }
  .yc-jump-link {
    align-self: flex-start;
    font-size: 0.75rem;
    padding: 4px 10px;
  }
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
    padding: 10px 8px;
  }
  .table td {
    display: grid;
    grid-template-columns: minmax(0, 84px) minmax(0, 1fr);
    gap: 4px 10px;
    align-items: start;
    justify-items: start;
    padding: 4px 4px;
    border: 0;
    text-align: left !important;
    white-space: normal !important;
  }
  .table td.num .td-val { text-align: left; }
  .table td::before {
    content: attr(data-label);
    grid-column: 1;
    color: var(--muted);
    font-weight: 650;
    font-size: 0.75rem;
    line-height: 1.5;
  }
  .table td > * {
    grid-column: 2;
    justify-self: start;
    min-width: 0;
    max-width: 100%;
  }
  .table td > .td-val {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 2px;
    width: 100%;
    min-width: 0;
    line-height: 1.5;
  }
  .table .td-title {
    font-weight: 650;
    color: var(--text);
  }
  .table .identity {
    display: block;
    width: 100%;
    font-size: 0.72rem;
    line-height: 1.4;
    color: var(--muted);
    overflow-wrap: break-word;
  }
  .table td .badge,
  .table td .micro-tag {
    width: auto;
    max-width: 100%;
    align-self: flex-start;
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
  const fundingSet = new Set(fundingIds);
  const fundingRanges = interactions.funding_ranges || {};
  const plots = new Map();
  const chartStates = new Map();

  const clone = (obj) => JSON.parse(JSON.stringify(obj));

  const parseTs = (raw) => {
    if (typeof raw === 'number') return raw;
    const str = String(raw || '').trim();
    if (!str) return NaN;
    const normalized = str.includes(' ') && !str.includes('T') ? str.replace(' ', 'T') : str;
    return Date.parse(normalized);
  };

  const formatXLabel = (raw, axisType) => {
    if (axisType === 'date') {
      const str = String(raw);
      if (str.length > 10 && str.includes('T') && !str.slice(11, 19).startsWith('00:00:00')) {
        return `${str.slice(0, 10)} ${str.slice(11, 16)} UTC`;
      }
      return str.slice(0, 10);
    }
    if (axisType === 'linear') {
      const num = Number(raw);
      if (Number.isFinite(num)) {
        return Math.abs(num - Math.round(num)) < 1e-9
          ? String(Math.round(num))
          : num.toFixed(2).replace(/\.?0+$/, '');
      }
    }
    return String(raw);
  };

  const USD_UNIT_SCALES = {
    '万亿美元': 1e12,
    '亿美元': 1e8,
    '万美元': 1e4,
    '美元': 1,
  };

  const roundDec = (val, digits) => {
    const factor = 10 ** digits;
    return Math.floor(val * factor + 0.5 + 1e-12) / factor;
  };

  const formatTrimmed = (val, maxDigits) => val.toLocaleString('en-US', {
    minimumFractionDigits: 0,
    maximumFractionDigits: maxDigits,
  });

  const formatUsdCn = (amountUsd, { signed = false, suffix = '' } = {}) => {
    if (typeof amountUsd !== 'number' || !Number.isFinite(amountUsd)) return '—';
    const absVal = Math.abs(amountUsd);
    if (absVal === 0) return `0 美元${suffix}`;
    const sign = amountUsd < 0 ? '-' : (signed && amountUsd > 0 ? '+' : '');

    const formatYi = (valYi) => {
      if (valYi >= 100) {
        const rounded = roundDec(valYi, 1);
        if (rounded >= 10000) {
          const trillions = Math.max(1, roundDec(absVal / 1e12, 2));
          return `${sign}${trillions.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} 万亿美元${suffix}`;
        }
        return `${sign}${formatTrimmed(rounded, 1)} 亿美元${suffix}`;
      }
      const rounded = roundDec(valYi, 2);
      if (rounded >= 100) {
        return `${sign}${formatTrimmed(roundDec(valYi, 1), 1)} 亿美元${suffix}`;
      }
      return `${sign}${formatTrimmed(rounded, 2)} 亿美元${suffix}`;
    };

    if (absVal >= 1e12) {
      const trillions = roundDec(absVal / 1e12, 2);
      return `${sign}${trillions.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} 万亿美元${suffix}`;
    }
    if (absVal >= 1e8) {
      return formatYi(absVal / 1e8);
    }
    if (absVal >= 1e4) {
      const wan = absVal / 1e4;
      if (wan >= 100) {
        const rounded = Math.floor(wan + 0.5 + 1e-12);
        if (rounded >= 10000) {
          return formatYi(Math.max(1, absVal / 1e8));
        }
        return `${sign}${rounded.toLocaleString('en-US')} 万美元${suffix}`;
      }
      const rounded = roundDec(wan, 1);
      if (rounded >= 100) {
        return `${sign}100 万美元${suffix}`;
      }
      return `${sign}${formatTrimmed(rounded, 1)} 万美元${suffix}`;
    }
    const yuan = Math.floor(absVal + 0.5 + 1e-12);
    if (yuan === 0) return `0 美元${suffix}`;
    if (yuan >= 10000) return `${sign}1 万美元${suffix}`;
    return `${sign}${yuan.toLocaleString('en-US')} 美元${suffix}`;
  };

  const formatNumber = (val, unit) => {
    if (!Number.isFinite(val)) return '—';
    if (unit && Object.prototype.hasOwnProperty.call(USD_UNIT_SCALES, unit)) {
      return formatUsdCn(val * USD_UNIT_SCALES[unit]);
    }
    const abs = Math.abs(val);
    let text;
    if ((unit === '张' || unit === '项') && Math.abs(val - Math.round(val)) < 1e-6) {
      text = Math.round(val).toLocaleString('en-US');
    } else if (unit === '比值' || unit === '相关系数' || (!unit && abs < 10)) {
      text = val.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 3 });
    } else if (unit === '%' && abs > 0 && abs < 0.1) {
      text = val.toLocaleString('en-US', { minimumFractionDigits: 4, maximumFractionDigits: 4 });
    } else {
      text = val.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }
    if (!unit) return text;
    if (unit === '%') return `${text}%`;
    return `${text} ${unit}`;
  };

  const heatDotColor = (pct) => {
    if (pct <= 25) return '#0284c7';
    if (pct <= 50) return '#38bdf8';
    if (pct <= 75) return '#f59e0b';
    return '#dc2626';
  };

  const formatRebasedNumber = (val) => {
    if (!Number.isFinite(val)) return '—';
    const delta = val - 100;
    const sign = delta >= 0 ? '+' : '';
    return `${val.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} 点（${sign}${delta.toFixed(1)}%）`;
  };

  const estimateLegendRows = (labels, usableWidth, isNarrow) => {
    if (!Array.isArray(labels) || labels.length === 0) return 0;
    const maxW = Math.max(isNarrow ? 150 : 180, usableWidth);
    const cjkW = isNarrow ? 10.5 : 11.2;
    const asciiW = isNarrow ? 6.4 : 6.8;
    const itemPad = isNarrow ? 36 : 38;
    let rows = 1;
    let rowW = 0;
    for (const label of labels) {
      let w = itemPad;
      const text = String(label || '');
      for (const ch of text) {
        w += ch.charCodeAt(0) > 127 ? cjkW : asciiW;
      }
      if (rowW > 0 && rowW + w > maxW) {
        rows += 1;
        rowW = w;
      } else {
        rowW += w;
      }
    }
    return rows;
  };

  const buildXListFromTraces = (state, traces) => {
    const { axisType, isHeatmap, fallbackUnit, fallbackUnit2, isRebased } = state;
    if (isHeatmap) {
      const tr = traces[0];
      const xs = Array.isArray(tr.x) ? tr.x : [];
      const zs = Array.isArray(tr.z) && Array.isArray(tr.z[0]) ? tr.z[0] : [];
      const unit = tr.meta && 'unit' in tr.meta ? String(tr.meta.unit) : fallbackUnit;
      const name = String(tr.name || '净持仓分位');
      const list = [];
      for (let i = 0; i < xs.length; i += 1) {
        const zv = zs[i];
        if (!Number.isFinite(zv)) continue;
        list.push({
          key: String(xs[i]),
          raw: xs[i],
          label: String(xs[i]),
          ts: NaN,
          dayKey: null,
          num: i,
          items: [{ traceIndex: 0, color: heatDotColor(zv), name, val: zv, unit, note: null, yaxis: 'y' }],
        });
      }
      return list;
    }

    const map = new Map();
    for (let ti = 0; ti < traces.length; ti += 1) {
      const tr = traces[ti];
      const xs = Array.isArray(tr.x) ? tr.x : [];
      const ys = Array.isArray(tr.y) ? tr.y : [];
      const custom = Array.isArray(tr.customdata) ? tr.customdata : [];
      const trYAxis = tr.yaxis || 'y';
      const unit = tr.meta && 'unit' in tr.meta
        ? String(tr.meta.unit)
        : (trYAxis === 'y2' ? fallbackUnit2 : fallbackUnit);
      const markerColor = tr.marker && tr.marker.color;
      const lineColor = tr.line && tr.line.color;
      const trName = String(tr.name || '');
      for (let i = 0; i < xs.length; i += 1) {
        const yv = ys[i];
        if (!Number.isFinite(yv)) continue;
        const xv = xs[i];
        const key = axisType === 'linear' ? Number(xv) : String(xv);
        let entry = map.get(key);
        if (!entry) {
          entry = {
            key,
            raw: xv,
            label: formatXLabel(xv, axisType),
            ts: axisType === 'date' ? parseTs(xv) : NaN,
            dayKey: axisType === 'date' ? String(xv).slice(0, 10) : null,
            num: axisType === 'linear' ? Number(xv) : NaN,
            items: [],
          };
          map.set(key, entry);
        }
        let color = '#0f766e';
        if (Array.isArray(markerColor) && markerColor[i]) color = String(markerColor[i]);
        else if (typeof markerColor === 'string') color = markerColor;
        else if (typeof lineColor === 'string') color = lineColor;
        const note = !isRebased && i < custom.length && custom[i] ? String(custom[i]) : null;
        entry.items.push({ traceIndex: ti, color, name: trName, val: yv, unit, note, yaxis: trYAxis });
      }
    }
    const list = Array.from(map.values());
    if (axisType === 'date') {
      list.sort((a, b) => (a.ts - b.ts) || String(a.raw).localeCompare(String(b.raw)));
    } else if (axisType === 'linear') {
      list.sort((a, b) => a.num - b.num);
    }
    return list;
  };

  const buildChartState = (id, spec, panelEl, targetEl) => {
    if (!spec || !Array.isArray(spec.data) || spec.data.length === 0) return null;
    const layout = spec.layout || {};
    const meta = spec.mfc_meta || {};
    const axisType = (layout.xaxis && layout.xaxis.type) || 'date';
    const hasYAxis2 = Boolean(layout.yaxis2);
    const fallbackUnit = (layout.yaxis && layout.yaxis.title && layout.yaxis.title.text) || '';
    const fallbackUnit2 = (layout.yaxis2 && layout.yaxis2.title && layout.yaxis2.title.text) || '';
    const rawTraces = clone(spec.data);
    const workingTraces = clone(spec.data);
    const traceVisible = rawTraces.map((t) => Boolean(t && t.visible !== 'legendonly' && t.visible !== false));
    const isHeatmap = rawTraces.length === 1 && rawTraces[0].type === 'heatmap';
    const isStackedBar = layout.barmode === 'relative' && rawTraces.every((t) => t.type === 'bar');
    const useOverlay = !isHeatmap && !isStackedBar;
    const baseShapes = clone(Array.isArray(layout.shapes) ? layout.shapes : []);
    const baseAnnotations = clone(Array.isArray(layout.annotations) ? layout.annotations : []);
    const currentXRange = layout.xaxis && Array.isArray(layout.xaxis.range) && layout.xaxis.range.length === 2
      ? [...layout.xaxis.range]
      : null;
    const rawAttrHeight = targetEl ? Number(targetEl.dataset.chartHeight) : NaN;
    const fixedHeight = Number.isFinite(rawAttrHeight) && rawAttrHeight > 0
      ? rawAttrHeight
      : (Number.isFinite(Number(layout.height)) && Number(layout.height) > 0 ? Number(layout.height) : 310);
    const traceLabels = layout.showlegend === false
      ? []
      : rawTraces.filter((t) => t && t.showlegend !== false).map((t) => String(t.name || ''));
    const legendCount = traceLabels.length;
    const desktopMargin = clone(layout.margin || { l: 66, r: hasYAxis2 ? 72 : 30, t: 36, b: 50 });
    const desktopXAxis = layout.xaxis || {};
    const desktopYAxis = layout.yaxis || {};
    const desktopYAxis2 = layout.yaxis2 || null;
    const desktopLegend = layout.legend || {};
    const rebaseCfg = meta.rebase || null;
    const isRebased = Boolean(rebaseCfg);
    const views = Array.isArray(meta.views) ? meta.views : [];
    const activeView = meta.default_view || (views[0] ? views[0].id : '');
    const timeWindows = Array.isArray(meta.time_windows) ? meta.time_windows : [];
    const activeWindow = meta.default_window || '';
    const state = {
      id,
      spec,
      meta,
      axisType,
      fallbackUnit,
      fallbackUnit2,
      rawTraces,
      workingTraces,
      traceVisible,
      isHeatmap,
      isStackedBar,
      hasYAxis2,
      useOverlay,
      baseShapes,
      baseAnnotations,
      currentXRange,
      yMode: meta.y_mode || 'keep',
      yFloor: meta.y_floor !== undefined ? meta.y_floor : null,
      y2Mode: meta.y2_mode || (hasYAxis2 ? 'adaptive' : 'keep'),
      y2Floor: meta.y2_floor !== undefined ? meta.y2_floor : null,
      yPad: Number.isFinite(Number(meta.y_pad)) ? Number(meta.y_pad) : 0.10,
      nearRefs: Array.isArray(meta.near_refs) ? meta.near_refs : [],
      rebaseCfg,
      isRebased,
      views,
      activeView,
      timeWindows,
      activeWindow,
      sharedRangeGroup: meta.shared_range_group || null,
      xList: [],
      overlayIndex: rawTraces.length,
      overlayIndex2: hasYAxis2 ? rawTraces.length + 1 : -1,
      currentIndex: 0,
      panelEl,
      targetEl,
      fixedHeight,
      lastWidth: 0,
      traceLabels,
      legendCount,
      desktopMargin,
      desktopX: {
        tickangle: desktopXAxis.tickangle !== undefined ? desktopXAxis.tickangle : 'auto',
        nticks: desktopXAxis.nticks !== undefined ? desktopXAxis.nticks : 6,
        automargin: false,
        tickfontSize: (desktopXAxis.tickfont && desktopXAxis.tickfont.size) || 10.5,
        titleStandoff: (desktopXAxis.title && desktopXAxis.title.standoff) || 10,
      },
      desktopY: {
        tickfontSize: (desktopYAxis.tickfont && desktopYAxis.tickfont.size) || 10.5,
        titleText: (desktopYAxis.title && desktopYAxis.title.text) || '',
        titleStandoff: (desktopYAxis.title && desktopYAxis.title.standoff) || 8,
      },
      desktopY2: desktopYAxis2
        ? {
            tickfontSize: (desktopYAxis2.tickfont && desktopYAxis2.tickfont.size) || 10.5,
            titleText: (desktopYAxis2.title && desktopYAxis2.title.text) || '',
            titleStandoff: (desktopYAxis2.title && desktopYAxis2.title.standoff) || 6,
          }
        : null,
      desktopLegend: {
        y: desktopLegend.y !== undefined ? desktopLegend.y : 1.05,
        yanchor: desktopLegend.yanchor || 'bottom',
        fontSize: (desktopLegend.font && desktopLegend.font.size) || 10.5,
      },
      inspectorEl: panelEl ? panelEl.querySelector(`[data-inspector-for="${id}"]`) : null,
      readoutEl: null,
      prevBtn: null,
      nextBtn: null,
      latestBtn: null,
      viewButtons: panelEl ? Array.from(panelEl.querySelectorAll('[data-chart-view]')) : [],
      windowButtons: panelEl ? Array.from(panelEl.querySelectorAll('[data-chart-window]')) : [],
      lastPlotlyClickAt: 0,
    };
    state.xList = buildXListFromTraces(state, workingTraces);
    if (state.xList.length === 0) return null;
    state.currentIndex = state.xList.length - 1;
    state.readoutEl = state.inspectorEl ? state.inspectorEl.querySelector('[data-inspector-readout]') : null;
    state.prevBtn = state.inspectorEl ? state.inspectorEl.querySelector('[data-step="-1"]') : null;
    state.nextBtn = state.inspectorEl ? state.inspectorEl.querySelector('[data-step="1"]') : null;
    state.latestBtn = state.inspectorEl ? state.inspectorEl.querySelector('[data-step="latest"]') : null;
    return state;
  };

  const computeAxisRange = (state, axisKey, xRange) => {
    const mode = axisKey === 'y2' ? state.y2Mode : state.yMode;
    const floor = axisKey === 'y2' ? state.y2Floor : state.yFloor;
    if (!mode || mode === 'keep' || state.isHeatmap) return null;
    const hasWindow = state.axisType === 'date' && Array.isArray(xRange) && xRange.length === 2;
    const startDay = hasWindow ? String(xRange[0]).slice(0, 10) : null;
    const endDay = hasWindow ? String(xRange[1]).slice(0, 10) : null;

    const collectValues = (restrictWindow) => {
      if (state.isStackedBar && axisKey === 'y') {
        const buckets = new Map();
        for (let ti = 0; ti < state.workingTraces.length; ti += 1) {
          if (state.traceVisible[ti] === false) continue;
          const tr = state.workingTraces[ti];
          if ((tr.yaxis || 'y') !== 'y') continue;
          const xs = Array.isArray(tr.x) ? tr.x : [];
          const ys = Array.isArray(tr.y) ? tr.y : [];
          for (let i = 0; i < xs.length; i += 1) {
            const v = ys[i];
            if (!Number.isFinite(v)) continue;
            const d = String(xs[i]).slice(0, 10);
            if (restrictWindow && startDay && endDay && (d < startDay || d > endDay)) continue;
            const key = String(xs[i]);
            let acc = buckets.get(key);
            if (!acc) {
              acc = { pos: 0, neg: 0 };
              buckets.set(key, acc);
            }
            if (v >= 0) acc.pos += v;
            else acc.neg += v;
          }
        }
        const vals = [];
        for (const acc of buckets.values()) {
          vals.push(acc.pos, acc.neg);
        }
        return vals;
      }

      const vals = [];
      for (let ti = 0; ti < state.workingTraces.length; ti += 1) {
        if (state.traceVisible[ti] === false) continue;
        const tr = state.workingTraces[ti];
        if ((tr.yaxis || 'y') !== axisKey) continue;
        const xs = Array.isArray(tr.x) ? tr.x : [];
        const ys = Array.isArray(tr.y) ? tr.y : [];
        for (let i = 0; i < xs.length; i += 1) {
          const v = ys[i];
          if (!Number.isFinite(v)) continue;
          if (restrictWindow && startDay && endDay) {
            const d = String(xs[i]).slice(0, 10);
            if (d < startDay || d > endDay) continue;
          }
          vals.push(v);
        }
      }
      return vals;
    };

    let vals = collectValues(hasWindow);
    if (!vals.length && hasWindow) {
      vals = collectValues(false);
    }
    if (!vals.length) return null;

    let dMin = vals[0];
    let dMax = vals[0];
    for (let i = 1; i < vals.length; i += 1) {
      if (vals[i] < dMin) dMin = vals[i];
      if (vals[i] > dMax) dMax = vals[i];
    }

    if (mode === 'fixed_score') {
      return [dMin <= 1 ? -2 : 0, Math.max(102, dMax > 100 ? dMax + 2 : 102)];
    }

    if (mode === 'tozero_adaptive') {
      if (dMin >= 0) {
        return [0, dMax <= 0 ? 1 : dMax * 1.12];
      }
      if (dMax <= 0) {
        return [dMin * 1.12, 0];
      }
      const pad = (dMax - dMin) * state.yPad;
      return [dMin - pad, dMax + pad];
    }

    // adaptive
    const span = dMax - dMin;
    let low;
    let high;
    if (span < 1e-9) {
      const half = Math.max(Math.abs(dMin) * 0.05, 1e-3);
      low = dMin - half;
      high = dMax + half;
    } else {
      let refMin = dMin;
      let refMax = dMax;
      for (const ref of state.nearRefs) {
        if ((ref.axis || 'y') !== axisKey) continue;
        const ry = Number(ref.y);
        if (!Number.isFinite(ry)) continue;
        const dist = ry < dMin ? dMin - ry : (ry > dMax ? ry - dMax : 0);
        const tol = Math.max(span * 0.65, Number(ref.tol) || 0);
        if (dist <= tol) {
          refMin = Math.min(refMin, ry);
          refMax = Math.max(refMax, ry);
        }
      }
      const pad = Math.max((refMax - refMin) * state.yPad, 1e-4);
      low = refMin - pad;
      high = refMax + pad;
    }
    if (floor !== null && floor !== undefined && dMin >= floor) {
      low = Math.max(floor, low);
    }
    return [low, high];
  };

  const buildVisibleAnnotations = (state, yRange, y2Range) => {
    return state.baseAnnotations.map((ann) => {
      const copy = clone(ann);
      const yVal = Number(copy.y);
      const axisRange = copy.yref === 'y2' ? y2Range : ((!copy.yref || copy.yref === 'y') ? yRange : null);
      if (Number.isFinite(yVal) && Array.isArray(axisRange) && axisRange.length === 2) {
        copy.visible = yVal >= axisRange[0] && yVal <= axisRange[1];
      }
      return copy;
    });
  };

  const appendAxisRescaleToPayload = (state, payload, xRange) => {
    const yRange = computeAxisRange(state, 'y', xRange);
    const y2Range = state.hasYAxis2 ? computeAxisRange(state, 'y2', xRange) : null;
    if (yRange) {
      payload['yaxis.range'] = yRange;
      payload['yaxis.autorange'] = false;
      payload['yaxis.rangemode'] = 'normal';
    }
    if (y2Range) {
      payload['yaxis2.range'] = y2Range;
      payload['yaxis2.autorange'] = false;
      payload['yaxis2.rangemode'] = 'normal';
    }
    if (state.baseAnnotations.length > 0 && (yRange || y2Range)) {
      payload.annotations = buildVisibleAnnotations(state, yRange, y2Range);
    }
    return { yRange, y2Range };
  };

  const rebaseChartTraces = (state, xRange) => {
    if (!state.isRebased) return;
    const prevKey = state.xList[state.currentIndex] ? state.xList[state.currentIndex].key : null;
    const startDay = Array.isArray(xRange) && xRange.length === 2 ? String(xRange[0]).slice(0, 10) : null;
    const baseTarget = Number(state.rebaseCfg && state.rebaseCfg.base) || 100;
    for (let ti = 0; ti < state.rawTraces.length; ti += 1) {
      const rawTr = state.rawTraces[ti];
      const xs = Array.isArray(rawTr.x) ? rawTr.x : [];
      const ys = Array.isArray(rawTr.y) ? rawTr.y : [];
      let baseVal = null;
      if (startDay) {
        for (let i = 0; i < xs.length; i += 1) {
          const yv = ys[i];
          if (Number.isFinite(yv) && Math.abs(yv) > 1e-12 && String(xs[i]).slice(0, 10) >= startDay) {
            baseVal = yv;
            break;
          }
        }
      }
      if (baseVal === null) {
        for (let i = 0; i < ys.length; i += 1) {
          if (Number.isFinite(ys[i]) && Math.abs(ys[i]) > 1e-12) {
            baseVal = ys[i];
            break;
          }
        }
      }
      const nextY = ys.map((yv) => (baseVal !== null && Number.isFinite(yv) ? (baseTarget * yv) / baseVal : yv));
      const nextCustom = nextY.map((yv) => {
        if (!Number.isFinite(yv)) return '';
        const d = yv - baseTarget;
        return `${d >= 0 ? '+' : ''}${d.toFixed(1)}%`;
      });
      state.workingTraces[ti].y = nextY;
      state.workingTraces[ti].customdata = nextCustom;
    }
    state.xList = buildXListFromTraces(state, state.workingTraces);
    if (prevKey !== null) {
      const matched = state.xList.findIndex((e) => e.key === prevKey);
      state.currentIndex = matched >= 0 ? matched : Math.max(0, state.xList.length - 1);
    } else {
      state.currentIndex = Math.max(0, state.xList.length - 1);
    }
  };

  const buildPinShapes = (state, idx) => {
    const entry = state.xList[idx];
    const xCoord = state.axisType === 'category' ? idx : entry.raw;
    const line = {
      type: 'line',
      xref: 'x',
      x0: xCoord,
      x1: xCoord,
      yref: 'paper',
      y0: 0,
      y1: 1,
      line: { color: '#0f766e', width: 1.5, dash: 'dot' },
      name: 'mfc-pin-crosshair',
    };
    if (state.isHeatmap) {
      return [
        line,
        {
          type: 'rect',
          xref: 'x',
          x0: idx - 0.48,
          x1: idx + 0.48,
          yref: 'paper',
          y0: 0,
          y1: 1,
          line: { color: '#0f766e', width: 2 },
          fillcolor: 'rgba(15,118,110,0.06)',
          name: 'mfc-pin-box',
        },
      ];
    }
    return [line];
  };

  const buildOverlayPoints = (state, idx) => {
    const entry = state.xList[idx];
    const primary = { hx: [], hy: [], hc: [] };
    const secondary = { hx: [], hy: [], hc: [] };
    if (!entry) return { primary, secondary };
    for (const item of entry.items) {
      if (state.traceVisible[item.traceIndex] === false) continue;
      const bucket = item.yaxis === 'y2' ? secondary : primary;
      bucket.hx.push(entry.raw);
      bucket.hy.push(item.val);
      bucket.hc.push(item.color);
    }
    return { primary, secondary };
  };

  const renderInspectorReadout = (state) => {
    const entry = state.xList[state.currentIndex];
    if (!entry || !state.inspectorEl || !state.readoutEl) return;
    state.inspectorEl.dataset.pinnedX = entry.label;
    state.inspectorEl.dataset.pinnedIndex = String(state.currentIndex);

    const frag = document.createDocumentFragment();
    const xSpan = document.createElement('span');
    xSpan.className = 'inspector-x';
    xSpan.textContent = entry.label;
    frag.appendChild(xSpan);

    const itemsWrap = document.createElement('span');
    itemsWrap.className = 'inspector-items';
    const anyTraceVisible = state.traceVisible.some((v) => v !== false);
    const visibleItems = entry.items.filter((item) => state.traceVisible[item.traceIndex] !== false);
    if (!anyTraceVisible) {
      const note = document.createElement('span');
      note.className = 'inspector-empty-note';
      note.textContent = '当前所有曲线已隐藏（点击图例恢复）';
      itemsWrap.appendChild(note);
    } else if (!visibleItems.length) {
      const note = document.createElement('span');
      note.className = 'inspector-empty-note';
      note.textContent = '该观测点暂无可见曲线读数';
      itemsWrap.appendChild(note);
    } else {
      for (const item of visibleItems) {
        const itemEl = document.createElement('span');
        itemEl.className = 'inspector-item';

        const dot = document.createElement('span');
        dot.className = 'inspector-dot';
        dot.style.background = item.color;
        itemEl.appendChild(dot);

        if (item.name) {
          const nameEl = document.createElement('span');
          nameEl.className = 'inspector-name';
          nameEl.textContent = item.name;
          itemEl.appendChild(nameEl);
        }

        const valEl = document.createElement('span');
        valEl.className = 'inspector-val';
        valEl.textContent = state.isRebased ? formatRebasedNumber(item.val) : formatNumber(item.val, item.unit);
        itemEl.appendChild(valEl);

        if (item.note) {
          const noteEl = document.createElement('span');
          noteEl.className = 'inspector-note';
          noteEl.textContent = item.note;
          itemEl.appendChild(noteEl);
        }
        itemsWrap.appendChild(itemEl);
      }
    }
    frag.appendChild(itemsWrap);
    state.readoutEl.replaceChildren(frag);

    const atFirst = state.currentIndex <= 0;
    const atLatest = state.currentIndex >= state.xList.length - 1;
    if (state.prevBtn) state.prevBtn.disabled = atFirst;
    if (state.nextBtn) state.nextBtn.disabled = atLatest;
    if (state.latestBtn) {
      state.latestBtn.disabled = atLatest;
      state.latestBtn.dataset.atLatest = String(atLatest);
    }
  };

  const findIndexOnOrBeforeDay = (state, targetDayKey) => {
    let best = 0;
    for (let i = 0; i < state.xList.length; i += 1) {
      const d = state.xList[i].dayKey;
      if (d && d <= targetDayKey) best = i;
      else if (d && d > targetDayKey) break;
    }
    return best;
  };

  const findNearestIndexFromX = (state, xVal) => {
    if (xVal === null || xVal === undefined) return -1;
    if (state.axisType === 'category') {
      const str = String(xVal);
      const exact = state.xList.findIndex((e) => e.key === str);
      if (exact >= 0) return exact;
      const n = Math.round(Number(xVal));
      if (Number.isFinite(n)) return Math.max(0, Math.min(state.xList.length - 1, n));
      return -1;
    }
    if (state.axisType === 'linear') {
      const target = Number(xVal);
      if (!Number.isFinite(target)) return -1;
      let bestIdx = 0;
      let bestDiff = Infinity;
      for (let i = 0; i < state.xList.length; i += 1) {
        const diff = Math.abs(state.xList[i].num - target);
        if (diff < bestDiff) {
          bestDiff = diff;
          bestIdx = i;
        }
      }
      return bestIdx;
    }
    const str = String(xVal);
    const exact = state.xList.findIndex((e) => e.key === str);
    if (exact >= 0) return exact;
    const day = str.slice(0, 10);
    const sameDay = state.xList.findIndex((e) => e.dayKey === day);
    if (sameDay >= 0 && !str.includes('T') && !str.includes(' ')) return sameDay;
    const targetTs = parseTs(str);
    if (!Number.isFinite(targetTs)) return -1;
    let bestIdx = 0;
    let bestDiff = Infinity;
    for (let i = 0; i < state.xList.length; i += 1) {
      const diff = Math.abs(state.xList[i].ts - targetTs);
      if (diff < bestDiff) {
        bestDiff = diff;
        bestIdx = i;
      }
    }
    return bestIdx;
  };

  const findNearestIndexFromClick = (state, plot, clientX, clientY) => {
    const fl = plot && plot._fullLayout;
    const xaxis = fl && fl.xaxis;
    const size = fl && fl._size;
    if (!xaxis || !size || typeof xaxis.p2c !== 'function') return -1;
    const rect = plot.getBoundingClientRect();
    const relX = clientX - rect.left - size.l;
    const relY = clientY - rect.top - size.t;
    if (relX < 0 || relX > size.w || relY < 0 || relY > size.h) return -1;
    const clickC = xaxis.p2c(relX);
    if (!Number.isFinite(clickC)) return -1;
    if (state.axisType === 'category') {
      return Math.max(0, Math.min(state.xList.length - 1, Math.round(clickC)));
    }
    let bestIdx = -1;
    let bestDiff = Infinity;
    for (let i = 0; i < state.xList.length; i += 1) {
      const entry = state.xList[i];
      const cVal = typeof xaxis.d2c === 'function'
        ? xaxis.d2c(entry.raw)
        : (state.axisType === 'linear' ? entry.num : entry.ts);
      if (!Number.isFinite(cVal)) continue;
      const diff = Math.abs(cVal - clickC);
      if (diff < bestDiff) {
        bestDiff = diff;
        bestIdx = i;
      }
    }
    return bestIdx;
  };

  // 三腿联动控制状态提前声明，供步进自动平移与范围切换互调
  const rangeButtons = Array.from(document.querySelectorAll('#funding-pressure [data-range]'));
  const fundingSection = document.getElementById('funding-pressure');
  let syncing = false;
  let activeRange = '6M';

  const updatePlotPin = async (state, { ensureVisible = false } = {}) => {
    const plot = plots.get(state.id);
    if (!plot || !window.Plotly) return;
    const entry = state.xList[state.currentIndex];
    const relayoutPayload = { shapes: [...state.baseShapes, ...buildPinShapes(state, state.currentIndex)] };
    let pannedRange = null;
    if (ensureVisible && state.axisType === 'date' && plot.layout && plot.layout.xaxis && Array.isArray(plot.layout.xaxis.range) && plot.layout.xaxis.range.length === 2) {
      const r0 = parseTs(plot.layout.xaxis.range[0]);
      const r1 = parseTs(plot.layout.xaxis.range[1]);
      if (Number.isFinite(r0) && Number.isFinite(r1) && Number.isFinite(entry.ts) && (entry.ts < r0 || entry.ts > r1)) {
        const span = Math.max(86400000, r1 - r0);
        const pad = Math.min(span * 0.1, 7 * 86400000);
        const startMs = entry.ts < r0 ? entry.ts - pad : entry.ts + pad - span;
        const endMs = startMs + span;
        pannedRange = [new Date(startMs).toISOString().slice(0, 10), new Date(endMs).toISOString().slice(0, 10)];
        state.currentXRange = [...pannedRange];
        relayoutPayload['xaxis.range'] = pannedRange;
        relayoutPayload['xaxis.autorange'] = false;
        appendAxisRescaleToPayload(state, relayoutPayload, pannedRange);
      }
    }
    try {
      await window.Plotly.relayout(plot, relayoutPayload);
      if (state.useOverlay) {
        const { primary, secondary } = buildOverlayPoints(state, state.currentIndex);
        await window.Plotly.restyle(
          plot,
          { x: [primary.hx], y: [primary.hy], 'marker.line.color': [primary.hc] },
          [state.overlayIndex]
        );
        if (state.hasYAxis2 && state.overlayIndex2 >= 0) {
          await window.Plotly.restyle(
            plot,
            { x: [secondary.hx], y: [secondary.hy], 'marker.line.color': [secondary.hc] },
            [state.overlayIndex2]
          );
        }
      }
      if (pannedRange && fundingSet.has(state.id)) {
        void applyFundingRange(pannedRange, 'custom', state.id);
      }
    } catch {
      // 保持读数条可用
    }
  };

  const pinChart = (id, nextIdx, { syncGroup = true, ensureVisible = false, isLatestAction = false } = {}) => {
    const state = chartStates.get(id);
    if (!state) return;
    const clamped = Math.max(0, Math.min(state.xList.length - 1, nextIdx));
    state.currentIndex = clamped;
    renderInspectorReadout(state);
    void updatePlotPin(state, { ensureVisible });

    if (syncGroup && fundingSet.has(id)) {
      const targetDay = state.xList[clamped].dayKey;
      for (const otherId of fundingIds) {
        if (otherId === id || !chartStates.has(otherId)) continue;
        const other = chartStates.get(otherId);
        other.currentIndex = isLatestAction
          ? other.xList.length - 1
          : (targetDay ? findIndexOnOrBeforeDay(other, targetDay) : other.currentIndex);
        renderInspectorReadout(other);
        void updatePlotPin(other, { ensureVisible: false });
      }
    }
  };

  const showEmpty = (target, text) => {
    target.classList.add('plot-empty');
    target.style.height = '';
    target.textContent = text;
  };

  const NARROW_WIDTH = 520;

  const getTargetPlotArea = (state, isNarrow) => {
    if (state.isHeatmap) return isNarrow ? 155 : 165;
    if (isNarrow) return 196;
    return fundingSet.has(state.id) ? 202 : 222;
  };

  const getResponsiveConfig = (state, width) => {
    if (width >= NARROW_WIDTH) {
      const margin = clone(state.desktopMargin);
      margin.r = state.hasYAxis2 ? Math.max(72, margin.r || 72) : (margin.r || 30);
      margin.b = state.isHeatmap ? 34 : (margin.b || 50);
      const usableW = Math.max(180, width - margin.l - margin.r);
      const rows = estimateLegendRows(state.traceLabels, usableW, false);
      margin.t = rows === 0 ? 18 : (rows === 1 ? 46 : 22 + rows * 22);
      const targetPlotArea = getTargetPlotArea(state, false);
      const height = Math.max(state.fixedHeight, targetPlotArea + margin.t + margin.b);
      return {
        isNarrow: false,
        height,
        margin,
        xTickAngle: state.desktopX.tickangle,
        xNTicks: state.desktopX.nticks,
        xAutomargin: false,
        xTickFontSize: state.desktopX.tickfontSize,
        xTitleStandoff: state.desktopX.titleStandoff,
        yTickFontSize: state.desktopY.tickfontSize,
        yTitleText: state.desktopY.titleText,
        yTitleStandoff: state.desktopY.titleStandoff,
        y2TickFontSize: state.desktopY2 ? state.desktopY2.tickfontSize : 10.5,
        y2TitleText: state.desktopY2 ? state.desktopY2.titleText : '',
        y2TitleStandoff: state.desktopY2 ? state.desktopY2.titleStandoff : 6,
        legendY: 1.02,
        legendYAnchor: 'bottom',
        legendFontSize: state.desktopLegend.fontSize,
      };
    }

    const margin = state.isHeatmap
      ? { l: 66, r: 46, t: 16, b: 32 }
      : state.hasYAxis2
        ? { l: 48, r: 58, t: 46, b: 42 }
        : { l: 48, r: 14, t: 46, b: 42 };
    const usableW = Math.max(140, width - margin.l - margin.r);
    const rows = estimateLegendRows(state.traceLabels, usableW, true);
    margin.t = rows === 0 ? 16 : (rows === 1 ? 46 : 22 + rows * 23);
    const targetPlotArea = getTargetPlotArea(state, true);
    const height = Math.max(state.isHeatmap ? 220 : 255, targetPlotArea + margin.t + margin.b);

    return {
      isNarrow: true,
      height,
      margin,
      xTickAngle: 0,
      xNTicks: 4,
      xAutomargin: false,
      xTickFontSize: 9.5,
      xTitleStandoff: 6,
      yTickFontSize: 9.5,
      yTitleText: state.isHeatmap ? '' : state.desktopY.titleText,
      yTitleStandoff: 4,
      y2TickFontSize: 9.5,
      y2TitleText: state.desktopY2 ? state.desktopY2.titleText : '',
      y2TitleStandoff: 4,
      legendY: 1.02,
      legendYAnchor: 'bottom',
      legendFontSize: 9.5,
    };
  };

  const ensureMinPlotHeight = async (state, plot, width) => {
    const fl = plot && plot._fullLayout;
    if (!fl || !fl._size || !window.Plotly) return;
    const isNarrow = width < NARROW_WIDTH;
    const targetPlotArea = getTargetPlotArea(state, isNarrow);
    const actualPlotH = Math.round(fl._size.h || 0);
    if (actualPlotH >= targetPlotArea) return;
    const deficit = targetPlotArea - actualPlotH;
    const nextHeight = Math.round((fl.height || state.fixedHeight) + deficit + 2);
    if (state.targetEl) state.targetEl.style.height = `${nextHeight}px`;
    try {
      await window.Plotly.relayout(plot, { height: nextHeight });
    } catch {}
  };

  const applyResponsiveToLayout = (plotLayout, state, width) => {
    const cfg = getResponsiveConfig(state, width);
    plotLayout.width = width;
    plotLayout.height = cfg.height;
    if (state.targetEl) state.targetEl.style.height = `${cfg.height}px`;
    plotLayout.autosize = false;
    plotLayout.dragmode = false;
    plotLayout.margin = cfg.margin;
    plotLayout.xaxis = {
      ...(plotLayout.xaxis || {}),
      fixedrange: true,
      tickangle: cfg.xTickAngle,
      nticks: cfg.xNTicks,
      automargin: cfg.xAutomargin,
      tickfont: { ...((plotLayout.xaxis && plotLayout.xaxis.tickfont) || {}), size: cfg.xTickFontSize },
      title: { ...((plotLayout.xaxis && plotLayout.xaxis.title) || {}), standoff: cfg.xTitleStandoff },
    };
    plotLayout.yaxis = {
      ...(plotLayout.yaxis || {}),
      fixedrange: true,
      tickfont: { ...((plotLayout.yaxis && plotLayout.yaxis.tickfont) || {}), size: cfg.yTickFontSize },
      title: { ...((plotLayout.yaxis && plotLayout.yaxis.title) || {}), text: cfg.yTitleText, standoff: cfg.yTitleStandoff },
    };
    if (state.hasYAxis2 && plotLayout.yaxis2) {
      plotLayout.yaxis2 = {
        ...plotLayout.yaxis2,
        fixedrange: true,
        tickfont: { ...(plotLayout.yaxis2.tickfont || {}), size: cfg.y2TickFontSize },
        title: { ...(plotLayout.yaxis2.title || {}), text: cfg.y2TitleText, standoff: cfg.y2TitleStandoff },
      };
    }
    if (plotLayout.showlegend !== false) {
      plotLayout.legend = {
        ...(plotLayout.legend || {}),
        orientation: 'h',
        y: cfg.legendY,
        yanchor: cfg.legendYAnchor,
        x: 0,
        xanchor: 'left',
        font: { ...((plotLayout.legend && plotLayout.legend.font) || {}), size: cfg.legendFontSize },
      };
    }
    return plotLayout;
  };

  const buildResponsiveRelayout = (state, width) => {
    const cfg = getResponsiveConfig(state, width);
    if (state.targetEl) state.targetEl.style.height = `${cfg.height}px`;
    const payload = {
      width,
      height: cfg.height,
      autosize: false,
      dragmode: false,
      margin: cfg.margin,
      'xaxis.fixedrange': true,
      'xaxis.tickangle': cfg.xTickAngle,
      'xaxis.nticks': cfg.xNTicks,
      'xaxis.automargin': cfg.xAutomargin,
      'xaxis.tickfont.size': cfg.xTickFontSize,
      'xaxis.title.standoff': cfg.xTitleStandoff,
      'yaxis.fixedrange': true,
      'yaxis.tickfont.size': cfg.yTickFontSize,
      'yaxis.title.text': cfg.yTitleText,
      'yaxis.title.standoff': cfg.yTitleStandoff,
    };
    if (state.hasYAxis2) {
      payload['yaxis2.fixedrange'] = true;
      payload['yaxis2.tickfont.size'] = cfg.y2TickFontSize;
      payload['yaxis2.title.text'] = cfg.y2TitleText;
      payload['yaxis2.title.standoff'] = cfg.y2TitleStandoff;
    }
    if (state.legendCount > 0) {
      payload['legend.y'] = cfg.legendY;
      payload['legend.yanchor'] = cfg.legendYAnchor;
      payload['legend.font.size'] = cfg.legendFontSize;
    }
    return payload;
  };

  const syncViewButtonsFromVisibility = (state) => {
    if (!state.views.length || !state.viewButtons.length) return;
    let matchedId = '';
    for (const view of state.views) {
      const targetSet = view.traces ? new Set(view.traces) : null;
      const matches = state.rawTraces.every((tr, idx) => {
        const expected = targetSet === null ? true : targetSet.has(tr.name);
        return Boolean(state.traceVisible[idx]) === expected;
      });
      if (matches) {
        matchedId = view.id;
        break;
      }
    }
    state.activeView = matchedId;
    if (state.panelEl) state.panelEl.dataset.activeView = matchedId;
    for (const btn of state.viewButtons) {
      btn.setAttribute('aria-pressed', String(btn.dataset.chartView === matchedId));
    }
  };

  const applyTraceVisibilityAndRescale = async (state) => {
    renderInspectorReadout(state);
    const plot = plots.get(state.id);
    if (!plot || !window.Plotly) return;
    const indices = state.rawTraces.map((_, i) => i);
    const visList = state.traceVisible.map((v) => (v ? true : 'legendonly'));
    try {
      await window.Plotly.restyle(plot, { visible: visList }, indices);
      const relayoutPayload = { shapes: [...state.baseShapes, ...buildPinShapes(state, state.currentIndex)] };
      appendAxisRescaleToPayload(state, relayoutPayload, state.currentXRange);
      await window.Plotly.relayout(plot, relayoutPayload);
      if (state.useOverlay) {
        const { primary, secondary } = buildOverlayPoints(state, state.currentIndex);
        await window.Plotly.restyle(
          plot,
          { x: [primary.hx], y: [primary.hy], 'marker.line.color': [primary.hc] },
          [state.overlayIndex]
        );
        if (state.hasYAxis2 && state.overlayIndex2 >= 0) {
          await window.Plotly.restyle(
            plot,
            { x: [secondary.hx], y: [secondary.hy], 'marker.line.color': [secondary.hc] },
            [state.overlayIndex2]
          );
        }
      }
    } catch {
      // 保持读数条可用
    }
  };

  const applyViewPreset = async (state, viewId) => {
    const view = state.views.find((v) => v.id === viewId);
    if (!view) return;
    state.activeView = view.id;
    if (state.panelEl) state.panelEl.dataset.activeView = view.id;
    for (const btn of state.viewButtons) {
      btn.setAttribute('aria-pressed', String(btn.dataset.chartView === view.id));
    }
    const targetSet = view.traces ? new Set(view.traces) : null;
    for (let i = 0; i < state.rawTraces.length; i += 1) {
      state.traceVisible[i] = targetSet === null ? true : targetSet.has(state.rawTraces[i].name);
    }
    await applyTraceVisibilityAndRescale(state);
  };

  const applyChartWindow = async (state, winKey) => {
    const win = state.timeWindows.find((w) => w.key === winKey);
    if (!win || !Array.isArray(win.range) || win.range.length !== 2) return;
    state.activeWindow = win.key;
    if (state.panelEl) state.panelEl.dataset.activeWindow = win.key;
    for (const btn of state.windowButtons) {
      btn.setAttribute('aria-pressed', String(btn.dataset.chartWindow === win.key));
    }
    const nextRange = [...win.range];
    state.currentXRange = nextRange;
    if (state.isRebased) {
      rebaseChartTraces(state, nextRange);
    }
    const startDay = String(nextRange[0]).slice(0, 10);
    const endDay = String(nextRange[1]).slice(0, 10);
    const curDay = state.xList[state.currentIndex] && state.xList[state.currentIndex].dayKey;
    if (win.key !== 'ALL' && curDay && (curDay < startDay || curDay > endDay)) {
      state.currentIndex = findIndexOnOrBeforeDay(state, endDay);
    }
    renderInspectorReadout(state);
    const plot = plots.get(state.id);
    if (!plot || !window.Plotly) return;
    try {
      if (state.isRebased) {
        const idxs = state.workingTraces.map((_, i) => i);
        await window.Plotly.restyle(
          plot,
          {
            y: state.workingTraces.map((tr) => tr.y),
            customdata: state.workingTraces.map((tr) => tr.customdata),
          },
          idxs
        );
      }
      const relayoutPayload = {
        'xaxis.range': nextRange,
        'xaxis.autorange': false,
        shapes: [...state.baseShapes, ...buildPinShapes(state, state.currentIndex)],
      };
      appendAxisRescaleToPayload(state, relayoutPayload, nextRange);
      await window.Plotly.relayout(plot, relayoutPayload);
      if (state.useOverlay) {
        const { primary, secondary } = buildOverlayPoints(state, state.currentIndex);
        await window.Plotly.restyle(
          plot,
          { x: [primary.hx], y: [primary.hy], 'marker.line.color': [primary.hc] },
          [state.overlayIndex]
        );
        if (state.hasYAxis2 && state.overlayIndex2 >= 0) {
          await window.Plotly.restyle(
            plot,
            { x: [secondary.hx], y: [secondary.hy], 'marker.line.color': [secondary.hc] },
            [state.overlayIndex2]
          );
        }
      }
    } catch {
      // 保持读数条可用
    }
  };

  // 先基于内嵌 JSON 初始化全部读数条与按钮事件（离线/无 Plotly CDN 下同样完整可用）
  const chartNodes = Array.from(document.querySelectorAll('[data-chart-id]'));
  for (const target of chartNodes) {
    const id = target.dataset.chartId;
    const spec = charts[id];
    const panelEl = target.closest('.chart-panel');
    const state = buildChartState(id, spec, panelEl, target);
    if (!state) continue;
    chartStates.set(id, state);
    renderInspectorReadout(state);

    if (state.prevBtn) {
      state.prevBtn.addEventListener('click', () => {
        pinChart(id, state.currentIndex - 1, { syncGroup: true, ensureVisible: true });
      });
    }
    if (state.nextBtn) {
      state.nextBtn.addEventListener('click', () => {
        pinChart(id, state.currentIndex + 1, { syncGroup: true, ensureVisible: true });
      });
    }
    if (state.latestBtn) {
      state.latestBtn.addEventListener('click', () => {
        pinChart(id, state.xList.length - 1, { syncGroup: true, ensureVisible: true, isLatestAction: true });
      });
    }
    if (panelEl) {
      panelEl.addEventListener('keydown', (ev) => {
        if (ev.key === 'ArrowLeft') {
          ev.preventDefault();
          pinChart(id, state.currentIndex - 1, { syncGroup: true, ensureVisible: true });
        } else if (ev.key === 'ArrowRight') {
          ev.preventDefault();
          pinChart(id, state.currentIndex + 1, { syncGroup: true, ensureVisible: true });
        } else if (ev.key === 'End') {
          ev.preventDefault();
          pinChart(id, state.xList.length - 1, { syncGroup: true, ensureVisible: true, isLatestAction: true });
        }
      });
    }
    for (const btn of state.viewButtons) {
      btn.addEventListener('click', () => {
        void applyViewPreset(state, btn.dataset.chartView);
      });
    }
    for (const btn of state.windowButtons) {
      btn.addEventListener('click', () => {
        void applyChartWindow(state, btn.dataset.chartWindow);
      });
    }
  }

  // 全局轻点与滑动/拖拽区分器（捕获阶段监听 window，兼容 Plotly 透明 dragcover 覆盖层）
  const gesture = {
    active: false,
    moved: false,
    hasDown: false,
    pointerId: null,
    downX: 0,
    downY: 0,
    downScrollY: 0,
  };
  const checkGestureMoved = (clientX, clientY) => {
    if (Math.hypot(clientX - gesture.downX, clientY - gesture.downY) > 8 || Math.abs(window.scrollY - gesture.downScrollY) > 6) {
      gesture.moved = true;
    }
  };
  window.addEventListener('pointermove', (ev) => {
    if (!gesture.active || ev.pointerId !== gesture.pointerId) return;
    checkGestureMoved(ev.clientX, ev.clientY);
  }, { passive: true, capture: true });
  window.addEventListener('pointerup', (ev) => {
    if (!gesture.active || ev.pointerId !== gesture.pointerId) return;
    checkGestureMoved(ev.clientX, ev.clientY);
    gesture.active = false;
  }, { passive: true, capture: true });
  window.addEventListener('pointercancel', (ev) => {
    if (!gesture.active || ev.pointerId !== gesture.pointerId) return;
    gesture.moved = true;
    gesture.active = false;
  }, { passive: true, capture: true });

  // 再挂载 Plotly 图表、初始垂直定位标线、高亮点与点击锁定监听
  const renderJobs = chartNodes.map(async (target) => {
    const id = target.dataset.chartId;
    const spec = charts[id];
    const state = chartStates.get(id);
    if (!spec || !Array.isArray(spec.data) || spec.data.length === 0 || !state) {
      showEmpty(target, '暂无可绘制观测');
      return;
    }
    if (!window.Plotly) {
      showEmpty(target, '图表组件未载入，可继续查看下方数值与表格');
      return;
    }
    try {
      const plotData = clone(state.workingTraces).map((tr, idx) => ({
        ...tr,
        visible: state.traceVisible[idx] ? true : 'legendonly',
      }));
      if (state.useOverlay) {
        const { primary, secondary } = buildOverlayPoints(state, state.currentIndex);
        plotData.push({
          type: 'scatter',
          mode: 'markers',
          showlegend: false,
          hoverinfo: 'skip',
          name: '__mfc_pin_marker__',
          yaxis: 'y',
          x: primary.hx,
          y: primary.hy,
          marker: {
            size: 9,
            color: '#ffffff',
            line: { color: primary.hc, width: 2.5 },
          },
        });
        if (state.hasYAxis2) {
          plotData.push({
            type: 'scatter',
            mode: 'markers',
            showlegend: false,
            hoverinfo: 'skip',
            name: '__mfc_pin_marker_y2__',
            yaxis: 'y2',
            x: secondary.hx,
            y: secondary.hy,
            marker: {
              size: 9,
              color: '#ffffff',
              line: { color: secondary.hc, width: 2.5 },
            },
          });
        }
      }
      const plotLayout = clone(spec.layout || {});
      plotLayout.shapes = [...state.baseShapes, ...buildPinShapes(state, state.currentIndex)];

      const initWidth = Math.max(240, Math.floor(target.clientWidth));
      const fixedHeight = Number(target.dataset.chartHeight) || Number(plotLayout.height) || 310;
      state.fixedHeight = fixedHeight;
      state.lastWidth = initWidth;
      applyResponsiveToLayout(plotLayout, state, initWidth);

      const initYRange = computeAxisRange(state, 'y', state.currentXRange);
      const initY2Range = state.hasYAxis2 ? computeAxisRange(state, 'y2', state.currentXRange) : null;
      if (initYRange && plotLayout.yaxis) {
        plotLayout.yaxis.range = initYRange;
        plotLayout.yaxis.autorange = false;
        plotLayout.yaxis.rangemode = 'normal';
      }
      if (initY2Range && plotLayout.yaxis2) {
        plotLayout.yaxis2.range = initY2Range;
        plotLayout.yaxis2.autorange = false;
        plotLayout.yaxis2.rangemode = 'normal';
      }
      if (state.baseAnnotations.length > 0 && (initYRange || initY2Range)) {
        plotLayout.annotations = buildVisibleAnnotations(state, initYRange, initY2Range);
      }

      await window.Plotly.newPlot(target, plotData, plotLayout, {
        responsive: false,
        displayModeBar: false,
        scrollZoom: false,
        displaylogo: false,
        doubleClick: false,
      });
      await ensureMinPlotHeight(state, target, initWidth);
      plots.set(id, target);

      target.addEventListener('pointerdown', (ev) => {
        if (ev.pointerType === 'mouse' && ev.button !== 0) return;
        gesture.active = true;
        gesture.moved = false;
        gesture.hasDown = true;
        gesture.pointerId = ev.pointerId;
        gesture.downX = ev.clientX;
        gesture.downY = ev.clientY;
        gesture.downScrollY = window.scrollY;
      }, { passive: true, capture: true });

      if (typeof target.on === 'function') {
        target.on('plotly_click', (ev) => {
          if (gesture.moved || !ev || !Array.isArray(ev.points) || !ev.points.length) return;
          state.lastPlotlyClickAt = performance.now();
          const idx = findNearestIndexFromX(state, ev.points[0].x);
          if (idx >= 0) {
            pinChart(id, idx, { syncGroup: true, ensureVisible: false });
          }
        });
        target.on('plotly_legendclick', (ev) => {
          const idx = ev && Number(ev.curveNumber);
          if (!Number.isInteger(idx) || idx < 0 || idx >= state.rawTraces.length) return false;
          state.traceVisible[idx] = !state.traceVisible[idx];
          syncViewButtonsFromVisibility(state);
          void applyTraceVisibilityAndRescale(state);
          return false;
        });
        target.on('plotly_legenddoubleclick', () => false);
      }

      target.addEventListener('click', (ev) => {
        if (ev.target && ev.target.closest && ev.target.closest('.legend')) return;
        const moved = gesture.moved || (
          gesture.hasDown && (
            Math.hypot(ev.clientX - gesture.downX, ev.clientY - gesture.downY) > 8 ||
            Math.abs(window.scrollY - gesture.downScrollY) > 6
          )
        );
        gesture.hasDown = false;
        if (moved || performance.now() - state.lastPlotlyClickAt < 120) return;
        const idx = findNearestIndexFromClick(state, target, ev.clientX, ev.clientY);
        if (idx >= 0) {
          pinChart(id, idx, { syncGroup: true, ensureVisible: false });
        }
      });
    } catch {
      showEmpty(target, '图表暂无法绘制，可继续查看下方数值与表格');
    }
  });
  await Promise.all(renderJobs);

  // 三腿联动控制（按钮切换 + 全量范围 + 同步自适应 Y 轴 + 步进自动平移同步）
  const computeFundingAllRange = () => {
    let minDay = null;
    let maxDay = null;
    for (const id of fundingIds) {
      const st = chartStates.get(id);
      if (!st || !st.xList.length) continue;
      const first = st.xList[0].dayKey;
      const last = st.xList[st.xList.length - 1].dayKey;
      if (first && (minDay === null || first < minDay)) minDay = first;
      if (last && (maxDay === null || last > maxDay)) maxDay = last;
    }
    return minDay && maxDay ? [minDay, maxDay] : null;
  };

  const applyFundingRange = async (range, label, sourceId) => {
    const resolvedRange = label === 'ALL' ? computeFundingAllRange() : range;
    if (syncing || !Array.isArray(resolvedRange) || resolvedRange.length !== 2) return;
    syncing = true;
    activeRange = label;
    for (const btn of rangeButtons) {
      btn.setAttribute('aria-pressed', String(btn.dataset.range === label));
    }
    const startDay = String(resolvedRange[0]).slice(0, 10);
    const endDay = String(resolvedRange[1]).slice(0, 10);
    try {
      const jobs = [];
      for (const id of fundingIds) {
        const st = chartStates.get(id);
        if (!st) continue;
        st.currentXRange = [...resolvedRange];
        const curDay = st.xList[st.currentIndex] && st.xList[st.currentIndex].dayKey;
        const pinChanged = label !== 'ALL' && curDay && (curDay < startDay || curDay > endDay);
        if (pinChanged) {
          st.currentIndex = findIndexOnOrBeforeDay(st, endDay);
          renderInspectorReadout(st);
        }
        const plot = plots.get(id);
        if (plot && window.Plotly) {
          const payload = {
            shapes: [...st.baseShapes, ...buildPinShapes(st, st.currentIndex)],
          };
          if (id !== sourceId) {
            payload['xaxis.range'] = resolvedRange;
            payload['xaxis.autorange'] = false;
          }
          appendAxisRescaleToPayload(st, payload, resolvedRange);
          jobs.push(
            window.Plotly.relayout(plot, payload).then(async () => {
              if (pinChanged && st.useOverlay) {
                const { primary, secondary } = buildOverlayPoints(st, st.currentIndex);
                await window.Plotly.restyle(
                  plot,
                  { x: [primary.hx], y: [primary.hy], 'marker.line.color': [primary.hc] },
                  [st.overlayIndex]
                );
                if (st.hasYAxis2 && st.overlayIndex2 >= 0) {
                  await window.Plotly.restyle(
                    plot,
                    { x: [secondary.hx], y: [secondary.hy], 'marker.line.color': [secondary.hc] },
                    [st.overlayIndex2]
                  );
                }
              }
            })
          );
        }
      }
      if (jobs.length) await Promise.allSettled(jobs);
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
      if (key === 'ALL') {
        void applyFundingRange(null, 'ALL');
        return;
      }
      const range = fundingRanges[key];
      if (range) void applyFundingRange(range, key);
    });
  }

  // 五阶段传导链桌面端交互：上方 5 卡等高切换 + 下方共享整行宽幅明细面板（移动端保持卡内原位展开）
  const chainSection = document.getElementById('fragility-chain');
  const chainPanel = document.getElementById('chain-detail-panel');
  const chainExpandAllBtn = document.getElementById('chain-expand-all');
  if (chainSection && chainPanel) {
    chainSection.dataset.chainEnhanced = 'true';
    const stageCards = Array.from(chainSection.querySelectorAll('.chain-steps .stage-card[data-stage-index]'));
    const stagePanes = Array.from(chainPanel.querySelectorAll('[data-chain-pane]'));
    const paneByIndex = new Map(stagePanes.map((el) => [el.dataset.chainPane, el]));
    const headSingle = chainPanel.querySelector('[data-chain-head-single]');
    const headAll = chainPanel.querySelector('[data-chain-head-all]');
    const panelIdxEl = chainPanel.querySelector('[data-panel-idx]');
    const panelNameEl = chainPanel.querySelector('[data-panel-name]');
    const panelEnEl = chainPanel.querySelector('[data-panel-en]');
    const panelBadgeEl = chainPanel.querySelector('[data-panel-badge]');
    const panelCountEl = chainPanel.querySelector('[data-panel-count]');
    const panelHardEl = chainPanel.querySelector('[data-panel-hard]');
    const panelExpandAllBtn = chainPanel.querySelector('[data-chain-action="expand-all"]');
    const panelCloseBtn = chainPanel.querySelector('[data-chain-action="close"]');
    const expandAllLabel = chainExpandAllBtn ? chainExpandAllBtn.querySelector('[data-chain-expand-label]') : null;
    const desktopMql = window.matchMedia ? window.matchMedia('(min-width: 861px)') : null;
    const toneClasses = ['tone-green', 'tone-yellow', 'tone-orange', 'tone-red', 'tone-gray'];

    let chainMode = 'closed';
    let selectedStage = null;

    const isChainDesktop = () => (desktopMql ? desktopMql.matches : window.innerWidth > 860);

    const syncStageCardA11y = () => {
      const desktop = isChainDesktop();
      const isAll = chainMode === 'all';
      for (const card of stageCards) {
        const idx = card.dataset.stageIndex;
        const isSelected = chainMode === 'single' && idx === selectedStage;
        if (desktop) {
          card.setAttribute('tabindex', '0');
          card.setAttribute('role', 'button');
          card.setAttribute('aria-controls', 'chain-detail-panel');
          card.setAttribute('aria-expanded', String(isSelected || isAll));
        } else {
          card.removeAttribute('tabindex');
          card.removeAttribute('role');
          card.removeAttribute('aria-controls');
          card.removeAttribute('aria-expanded');
        }
      }
    };

    const renderChainState = () => {
      const isAll = chainMode === 'all';
      const isSingle = chainMode === 'single' && selectedStage !== null && paneByIndex.has(selectedStage);
      const effectiveMode = isAll ? 'all' : (isSingle ? 'single' : 'closed');
      chainMode = effectiveMode;
      if (!isSingle) selectedStage = null;

      chainSection.dataset.chainMode = effectiveMode;
      chainSection.dataset.selectedStage = selectedStage ?? '';
      chainPanel.dataset.panelMode = effectiveMode;

      if (chainExpandAllBtn) {
        chainExpandAllBtn.setAttribute('aria-expanded', String(isAll));
        chainExpandAllBtn.classList.toggle('is-active', isAll);
        if (expandAllLabel) {
          expandAllLabel.textContent = isAll ? '收起全部' : '展开全部明细';
        }
      }

      for (const card of stageCards) {
        const idx = card.dataset.stageIndex;
        const isSelected = isSingle && idx === selectedStage;
        card.classList.toggle('is-selected', isSelected);
        card.classList.toggle('is-all-open', isAll);
        const cueEl = card.querySelector('[data-stage-cue]');
        if (cueEl) {
          cueEl.textContent = isSelected ? '正在查看' : (cueEl.dataset.cueDefault || '查看明细');
        }
      }

      for (const tc of toneClasses) chainPanel.classList.remove(tc);

      if (effectiveMode === 'closed') {
        chainPanel.hidden = true;
      } else if (effectiveMode === 'single') {
        const activePane = paneByIndex.get(selectedStage);
        const d = activePane.dataset;
        const tone = d.stageTone || 'gray';
        chainPanel.classList.add(`tone-${tone}`);
        chainPanel.hidden = false;
        if (headSingle) headSingle.hidden = false;
        if (headAll) headAll.hidden = true;
        if (panelIdxEl) panelIdxEl.textContent = `阶段 ${selectedStage}`;
        if (panelNameEl) panelNameEl.textContent = d.stageName || '';
        if (panelEnEl) {
          panelEnEl.textContent = d.stageEn || '';
          panelEnEl.hidden = !d.stageEn;
        }
        if (panelBadgeEl) panelBadgeEl.textContent = d.stageStatusZh || '—';
        if (panelCountEl) panelCountEl.textContent = d.stageCount || '';
        if (panelHardEl) panelHardEl.hidden = d.stageHardOn !== 'true';
        if (panelExpandAllBtn) panelExpandAllBtn.hidden = false;
        if (panelCloseBtn) panelCloseBtn.textContent = '收起 ×';
        for (const pane of stagePanes) {
          pane.hidden = pane !== activePane;
        }
      } else {
        chainPanel.hidden = false;
        if (headSingle) headSingle.hidden = true;
        if (headAll) headAll.hidden = false;
        if (panelExpandAllBtn) panelExpandAllBtn.hidden = true;
        if (panelCloseBtn) panelCloseBtn.textContent = '收起全部 ×';
        for (const pane of stagePanes) {
          pane.hidden = false;
        }
      }

      syncStageCardA11y();
    };

    const toggleStage = (idx) => {
      if (!isChainDesktop() || !paneByIndex.has(idx)) return;
      if (chainMode === 'single' && selectedStage === idx) {
        chainMode = 'closed';
        selectedStage = null;
      } else {
        chainMode = 'single';
        selectedStage = idx;
      }
      renderChainState();
    };

    for (const card of stageCards) {
      const idx = card.dataset.stageIndex;
      card.addEventListener('click', (ev) => {
        if (!isChainDesktop()) return;
        if (ev.target && ev.target.closest && ev.target.closest('details.stage-detail')) return;
        toggleStage(idx);
      });
      card.addEventListener('keydown', (ev) => {
        if (!isChainDesktop()) return;
        if (ev.key === 'Enter' || ev.key === ' ') {
          ev.preventDefault();
          toggleStage(idx);
        }
      });
    }

    if (chainExpandAllBtn) {
      chainExpandAllBtn.addEventListener('click', () => {
        if (!isChainDesktop()) return;
        if (chainMode === 'all') {
          chainMode = 'closed';
          selectedStage = null;
        } else {
          chainMode = 'all';
          selectedStage = null;
        }
        renderChainState();
      });
    }

    if (panelExpandAllBtn) {
      panelExpandAllBtn.addEventListener('click', () => {
        if (!isChainDesktop()) return;
        chainMode = 'all';
        selectedStage = null;
        renderChainState();
      });
    }

    if (panelCloseBtn) {
      panelCloseBtn.addEventListener('click', () => {
        chainMode = 'closed';
        selectedStage = null;
        renderChainState();
      });
    }

    chainSection.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape' && isChainDesktop() && chainMode !== 'closed') {
        if (typeof isTocOpen === 'function' && isTocOpen()) return;
        ev.preventDefault();
        chainMode = 'closed';
        selectedStage = null;
        renderChainState();
      }
    });

    if (desktopMql) {
      if (typeof desktopMql.addEventListener === 'function') {
        desktopMql.addEventListener('change', syncStageCardA11y);
      } else if (typeof desktopMql.addListener === 'function') {
        desktopMql.addListener(syncStageCardA11y);
      }
    }

    renderChainState();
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

  // 防迷路导航系统：动态吸顶补偿 + rAF 滚动追踪 + 位置条 + 进度条 + 分层目录抽屉
  const headerEl = document.querySelector('.site-header');
  const locBarEl = document.getElementById('location-bar');
  const locZoneEl = locBarEl ? locBarEl.querySelector('[data-location-zone]') : null;
  const locModEl = locBarEl ? locBarEl.querySelector('[data-location-module]') : null;
  const progressFillEl = locBarEl ? locBarEl.querySelector('[data-reading-progress]') : null;
  const navWrapEl = document.querySelector('[data-nav-wrap]');
  const navEl = document.querySelector('.nav');
  const navLinks = Array.from(document.querySelectorAll('.nav a[href^="#"]'));
  const tocToggleBtn = document.getElementById('toc-toggle');
  const tocDrawerEl = document.getElementById('toc-drawer');
  const tocBackdropEl = document.getElementById('toc-backdrop');
  const tocCloseBtn = document.getElementById('toc-close');
  const tocZoneLinks = Array.from(document.querySelectorAll('[data-toc-zone-link]'));
  const tocModLinks = Array.from(document.querySelectorAll('[data-toc-module-link]'));

  const trackedZones = Array.from(document.querySelectorAll('section.zone[data-nav-section]')).map((el) => {
    const zoneId = el.dataset.navSection || el.id;
    const zoneTitle = el.dataset.zoneTitle || el.querySelector('.zone-header h2')?.textContent?.trim() || zoneId;
    const mods = Array.from(el.querySelectorAll(':scope > section.module[id]')).map((modEl) => ({
      id: modEl.id,
      title: modEl.dataset.moduleTitle || modEl.querySelector('h3')?.textContent?.trim() || modEl.id,
      el: modEl,
    }));
    return { id: zoneId, title: zoneTitle, el, mods };
  });

  let stickyOffset = 98;
  let activeZoneId = '';
  let activeModId = '';
  let scrollRafId = 0;

  const measureStickyOffset = () => {
    const headerH = headerEl ? Math.ceil(headerEl.getBoundingClientRect().height) : 60;
    const locH = locBarEl ? Math.ceil(locBarEl.getBoundingClientRect().height) : 0;
    stickyOffset = headerH + locH;
    document.documentElement.style.setProperty('--header-height', `${headerH}px`);
    document.documentElement.style.setProperty('--sticky-offset', `${stickyOffset}px`);
  };

  const updateNavFades = () => {
    if (!navWrapEl || !navEl) return;
    const maxScrollLeft = navEl.scrollWidth - navEl.clientWidth;
    if (maxScrollLeft <= 4) {
      navWrapEl.classList.remove('has-left-fade', 'has-right-fade');
      return;
    }
    navWrapEl.classList.toggle('has-left-fade', navEl.scrollLeft > 4);
    navWrapEl.classList.toggle('has-right-fade', navEl.scrollLeft < maxScrollLeft - 4);
  };

  const applyActiveLocation = (zone, mod) => {
    if (!zone) return;
    const zoneChanged = zone.id !== activeZoneId;
    const modChanged = (mod ? mod.id : '') !== activeModId;
    if (!zoneChanged && !modChanged) return;
    activeZoneId = zone.id;
    activeModId = mod ? mod.id : '';

    if (zoneChanged) {
      let activeNavLink = null;
      for (const link of navLinks) {
        const match = link.getAttribute('href') === `#${zone.id}`;
        link.classList.toggle('is-active', match);
        if (match) {
          link.setAttribute('aria-current', 'location');
          activeNavLink = link;
        } else {
          link.removeAttribute('aria-current');
        }
      }
      if (activeNavLink && navEl && navEl.scrollWidth > navEl.clientWidth + 4) {
        const targetLeft = activeNavLink.offsetLeft - (navEl.clientWidth - activeNavLink.offsetWidth) / 2;
        const maxLeft = Math.max(0, navEl.scrollWidth - navEl.clientWidth);
        navEl.scrollTo({ left: Math.max(0, Math.min(maxLeft, targetLeft)), behavior: 'smooth' });
        setTimeout(updateNavFades, 180);
      }
      for (const link of tocZoneLinks) {
        const match = link.dataset.tocZoneLink === zone.id;
        link.classList.toggle('is-active', match);
        if (match) link.setAttribute('aria-current', 'location');
        else link.removeAttribute('aria-current');
      }
    }

    if (modChanged) {
      for (const link of tocModLinks) {
        const match = link.dataset.tocModuleLink === activeModId;
        link.classList.toggle('is-active', match);
        if (match) link.setAttribute('aria-current', 'location');
        else link.removeAttribute('aria-current');
      }
    }

    if (locBarEl) locBarEl.dataset.activeZone = zone.id;
    if (locZoneEl) locZoneEl.textContent = zone.title;
    if (locModEl) locModEl.textContent = mod ? mod.title : zone.title;
  };

  const syncScrollPosition = () => {
    scrollRafId = 0;
    const maxScroll = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
    if (progressFillEl) {
      const pct = maxScroll > 0 ? Math.min(100, Math.max(0, (window.scrollY / maxScroll) * 100)) : 0;
      progressFillEl.style.width = `${pct.toFixed(1)}%`;
    }
    if (!trackedZones.length) return;

    const atBottom = maxScroll > 20 && window.scrollY >= maxScroll - 8;
    if (atBottom) {
      const lastZone = trackedZones[trackedZones.length - 1];
      const lastMod = lastZone.mods.length ? lastZone.mods[lastZone.mods.length - 1] : null;
      applyActiveLocation(lastZone, lastMod);
      return;
    }

    const refY = stickyOffset + 24;
    let currentZone = trackedZones[0];
    for (const z of trackedZones) {
      if (z.el.getBoundingClientRect().top <= refY) {
        currentZone = z;
      } else {
        break;
      }
    }

    let currentMod = currentZone.mods.length ? currentZone.mods[0] : null;
    for (const m of currentZone.mods) {
      if (m.el.getBoundingClientRect().top <= refY) {
        currentMod = m;
      } else {
        break;
      }
    }
    applyActiveLocation(currentZone, currentMod);
  };

  const scheduleScrollSync = () => {
    if (!scrollRafId) {
      scrollRafId = window.requestAnimationFrame(syncScrollPosition);
    }
  };

  const scrollToTargetId = (id, { updateHash = true } = {}) => {
    const target = document.getElementById(id);
    if (!target) return;
    measureStickyOffset();
    const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const targetTop = Math.max(0, Math.round(target.getBoundingClientRect().top + window.scrollY - stickyOffset - 12));
    window.scrollTo({ top: targetTop, left: 0, behavior: reduced ? 'auto' : 'smooth' });
    if (updateHash && window.history && typeof window.history.replaceState === 'function') {
      try {
        window.history.replaceState(null, '', `#${id}`);
      } catch {}
    }
    scheduleScrollSync();
    setTimeout(syncScrollPosition, 360);
  };

  const isTocOpen = () => Boolean(tocDrawerEl && !tocDrawerEl.hidden);

  const openToc = () => {
    if (!tocDrawerEl || !tocToggleBtn) return;
    measureStickyOffset();
    tocDrawerEl.hidden = false;
    if (tocBackdropEl) tocBackdropEl.hidden = false;
    tocToggleBtn.setAttribute('aria-expanded', 'true');
    const activeTocItem = tocDrawerEl.querySelector('.toc-module-link.is-active')
      || tocDrawerEl.querySelector('.toc-zone-link.is-active');
    if (activeTocItem && typeof activeTocItem.scrollIntoView === 'function') {
      activeTocItem.scrollIntoView({ block: 'nearest' });
    }
  };

  const closeToc = ({ restoreFocus = false } = {}) => {
    if (!tocDrawerEl || !tocToggleBtn) return;
    tocDrawerEl.hidden = true;
    if (tocBackdropEl) tocBackdropEl.hidden = true;
    tocToggleBtn.setAttribute('aria-expanded', 'false');
    if (restoreFocus) tocToggleBtn.focus();
  };

  if (tocToggleBtn && tocDrawerEl) {
    tocToggleBtn.addEventListener('click', () => {
      if (isTocOpen()) closeToc();
      else openToc();
    });
  }
  if (tocCloseBtn) {
    tocCloseBtn.addEventListener('click', () => closeToc({ restoreFocus: true }));
  }
  if (tocBackdropEl) {
    tocBackdropEl.addEventListener('click', () => closeToc());
  }
  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape' && isTocOpen()) {
      ev.preventDefault();
      closeToc({ restoreFocus: true });
    }
  });
  if (tocDrawerEl) {
    tocDrawerEl.addEventListener('click', (ev) => {
      const link = ev.target && ev.target.closest ? ev.target.closest('a[href^="#"]') : null;
      if (!link) return;
      const targetId = (link.getAttribute('href') || '').slice(1);
      if (!targetId || !document.getElementById(targetId)) return;
      ev.preventDefault();
      closeToc();
      scrollToTargetId(targetId);
    });
  }
  for (const jumpLink of document.querySelectorAll('a[data-smooth-jump][href^="#"]')) {
    jumpLink.addEventListener('click', (ev) => {
      const targetId = (jumpLink.getAttribute('href') || '').slice(1);
      if (!targetId || !document.getElementById(targetId)) return;
      ev.preventDefault();
      scrollToTargetId(targetId);
    });
  }
  if (navEl) {
    navEl.addEventListener('scroll', updateNavFades, { passive: true });
  }
  window.addEventListener('scroll', scheduleScrollSync, { passive: true });
  window.addEventListener('resize', () => {
    measureStickyOffset();
    updateNavFades();
    scheduleScrollSync();
  }, { passive: true });

  if (typeof ResizeObserver === 'function') {
    const stickyRo = new ResizeObserver(() => {
      measureStickyOffset();
      updateNavFades();
      scheduleScrollSync();
    });
    if (headerEl) stickyRo.observe(headerEl);
    if (locBarEl) stickyRo.observe(locBarEl);
  }

  measureStickyOffset();
  updateNavFades();
  syncScrollPosition();

  // 仅在容器宽度真实变化时重算宽度与窄屏排版（杜绝 iOS 上下滚动隐藏地址栏触发压缩）
  if (window.Plotly && plots.size && typeof ResizeObserver === 'function') {
    const pendingWidths = new Map();
    let resizeTimer = null;

    const flushWidthUpdates = async () => {
      resizeTimer = null;
      const updates = Array.from(pendingWidths.entries());
      pendingWidths.clear();
      await Promise.allSettled(
        updates.map(async ([id, nextWidth]) => {
          const plot = plots.get(id);
          const state = chartStates.get(id);
          if (!plot || !state) return;
          if (Math.abs(nextWidth - state.lastWidth) < 2) return;
          state.lastWidth = nextWidth;
          const payload = buildResponsiveRelayout(state, nextWidth);
          try {
            await window.Plotly.relayout(plot, payload);
            await ensureMinPlotHeight(state, plot, nextWidth);
          } catch {}
        })
      );
    };

    const ro = new ResizeObserver((entries) => {
      let changed = false;
      for (const entry of entries) {
        const id = entry.target && entry.target.dataset && entry.target.dataset.observeChartId;
        if (!id) continue;
        const plot = plots.get(id);
        const state = chartStates.get(id);
        if (!plot || !state) continue;
        const measured = plot.clientWidth > 0
          ? plot.clientWidth
          : (entry.contentRect && entry.contentRect.width > 0 ? entry.contentRect.width : 0);
        const nextWidth = Math.max(240, Math.floor(measured));
        if (Math.abs(nextWidth - state.lastWidth) >= 2) {
          pendingWidths.set(id, nextWidth);
          changed = true;
        }
      }
      if (changed) {
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(flushWidthUpdates, 120);
      }
    });

    for (const [id, state] of chartStates.entries()) {
      const observeEl = state.panelEl || plots.get(id);
      if (observeEl && plots.has(id)) {
        observeEl.dataset.observeChartId = id;
        ro.observe(observeEl);
      }
    }
  }

  document.documentElement.dataset.dashboardReady = 'true';
});
"""
