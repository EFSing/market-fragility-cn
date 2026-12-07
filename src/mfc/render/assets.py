CSS = """
:root{color-scheme:dark;--bg:#0d1117;--panel:#161b22;--alt:#111923;--border:#263042;
--text:#edf3fa;--muted:#a7b4c7;--accent:#56dac3;--green:#5cdeb1;--yellow:#f5d16c;
--orange:#fdad77;--red:#ff889e;--gray:#bac4d4;--section-gap:54px;
font:15px/1.6 "PingFang SC","Microsoft YaHei","Noto Sans SC",system-ui,sans-serif}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);min-width:0}
button,a,summary{-webkit-tap-highlight-color:transparent}
a{color:inherit;text-decoration:none} button,summary{cursor:pointer}
a:focus-visible,button:focus-visible,summary:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
h1,h2,h3,p,figure{margin:0} h1,h2,h3{line-height:1.3}
h1{font-size:clamp(1.85rem,4vw,3.25rem);letter-spacing:-.035em}
h2{font-size:clamp(1.44rem,2.2vw,2rem);font-weight:700}
h3{font-size:1.15rem} small,.muted{color:var(--muted)}
.wrap{width:min(1360px,100% - 56px);margin-inline:auto;min-width:0}
.site-header{position:sticky;z-index:100;top:0;border-bottom:1px solid var(--border);background:#0d1117f5}
.site-header .wrap{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:69px}
.brand{display:flex;align-items:center;gap:10px;font-size:.91rem;font-weight:700;white-space:nowrap}
.brand-icon{width:13px;height:13px;border:2px solid var(--accent);border-radius:3px;transform:rotate(45deg)}
.nav{display:flex;align-items:center;gap:4px;flex-wrap:wrap}
.nav a{padding:7px 9px;border-radius:6px;color:var(--muted);font-size:.8rem;font-weight:600}
.nav a:hover{color:var(--text);background:#243044}
.nav-badge{padding:4px 9px;font-size:.75rem;color:var(--accent);border:1px solid #2f544d;
border-radius:6px;background:#172923;white-space:nowrap}
.hero{background:radial-gradient(ellipse at 88% 0,#113127 0,transparent 55%),
linear-gradient(150deg,#151d27 0,#0d1117 74%);border-bottom:1px solid var(--border);padding:55px 0 35px}
.hero-content{display:flex;justify-content:space-between;align-items:flex-end;gap:22px}
.hero-text{min-width:0}
.build-meta{display:flex;flex-wrap:wrap;gap:7px 20px;margin-top:13px;color:var(--muted);font-size:.87rem;font-variant-numeric:tabular-nums}
.fixture-note{color:#f5d16c;font-size:.86rem;margin-top:12px}
.hero-index{min-width:190px;border-left:1px solid #387a69;padding:4px 0 4px 17px;color:var(--muted);font-size:.82rem}
.hero-index .badge{margin-top:7px}
main{padding-bottom:40px}
[id]{scroll-margin-top:90px}
.zone{padding-top:var(--section-gap)}
.zone-title{display:flex;align-items:baseline;gap:11px;padding-bottom:10px;border-bottom:1px solid var(--border)}
.zone-level{font:600 .9rem/1.2 Consolas,monospace;color:var(--accent)}
.module{margin-top:20px;border:1px solid var(--border);border-radius:13px;background:#111821;padding:19px;min-width:0}
.module-heading{margin-bottom:13px}
.section-note{margin:0 0 13px;color:var(--muted);font-size:.88rem;line-height:1.7}
.module-heading .section-note{margin:4px 0 0}
.module + .module{margin-top:17px}
.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;min-width:0}
.grid-2{grid-template-columns:repeat(2,minmax(0,1fr))}
.grid-3{grid-template-columns:repeat(3,minmax(0,1fr))}
.metric-card{--tone:var(--gray);min-width:0;background:var(--panel);border:1px solid var(--border);
border-top:2px solid var(--tone);border-radius:9px;padding:13px;display:flex;flex-direction:column;gap:7px;
overflow-wrap:anywhere}
.metric-card.wide{padding:18px}
.card-heading{display:flex;justify-content:space-between;gap:8px;align-items:flex-start}
.card-heading h3{font-size:.92rem;min-width:0;font-weight:700}
.wide .card-heading h3{font-size:1rem}
.card-value{font-size:clamp(1.2rem,2.1vw,1.72rem);line-height:1.18;font-weight:750;color:var(--text);
font-variant-numeric:tabular-nums;letter-spacing:-.025em;overflow-wrap:anywhere}
.wide .card-value{font-size:clamp(1.48rem,2.7vw,2.23rem)}
.headline-text{font-size:clamp(1.02rem,1.6vw,1.27rem)!important;line-height:1.55;letter-spacing:0}
.badge{font-size:.75rem;font-weight:700;padding:1px 7px;border-radius:4px;color:var(--tone,var(--gray));
background:color-mix(in srgb,var(--tone,var(--gray)) 10%,#131a24);border:1px solid color-mix(in srgb,var(--tone,var(--gray)) 32%,#263042);
white-space:nowrap;flex:0 0 auto}
.tone-green{--tone:var(--green)} .tone-yellow{--tone:var(--yellow)} .tone-orange{--tone:var(--orange)}
.tone-red{--tone:var(--red)} .tone-gray{--tone:var(--gray)}
.tone-gray[data-source="cached"] .card-value{color:var(--muted)}
.card-meta{display:flex;flex-wrap:wrap;gap:2px 10px;color:var(--muted);font-size:.76rem;font-variant-numeric:tabular-nums}
.card-facts{color:#c8d3e1;font-size:.79rem;display:flex;flex-wrap:wrap;gap:2px 10px}
.explainer{margin-top:auto;padding-top:8px;border-top:1px solid var(--border);font-size:.79rem;color:#c3cfde;line-height:1.5}
.explainer p+p{margin-top:5px}.explainer strong{display:inline-block;color:#deebfb;margin-right:6px;font-size:.76rem}
.explainer [data-line=current] strong{color:var(--tone)}
.chart-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-top:13px;min-width:0}
.chart-panel{background:#101823;border:1px solid var(--border);border-radius:9px;padding:11px 4px 1px;min-width:0;overflow:hidden}
.chart-title{padding:0 10px 1px;font-size:.85rem;color:#d9e6f6;font-weight:700}
.plot{min-height:82px;width:100%;min-width:0}
.plot-empty{padding:24px 12px;text-align:center;color:var(--muted);font-size:.84rem}
.js-plotly-plot .plotly{max-width:100%}
.funding-grid{display:grid;gap:10px;margin-top:12px}
.row-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:13px}
.row-actions button{font:inherit;font-size:.8rem;color:var(--muted);background:#161f2c;border:1px solid var(--border);
border-radius:6px;padding:4px 10px}
.row-actions button:hover,.row-actions button[aria-pressed=true]{color:var(--accent);border-color:#3d8275;background:#142b29}
.steps{list-style:none;display:grid;grid-template-columns:repeat(5,minmax(0,1fr));padding:0;margin:12px 0 0;gap:9px}
.step{border:1px solid var(--border);background:var(--panel);border-top:2px solid var(--tone);border-radius:8px;padding:10px;min-width:0}
.step summary{display:block;list-style:none}
.step summary::-webkit-details-marker{display:none}
.step summary::after{content:"查看子项 ＋";display:block;color:var(--muted);font-size:.73rem;margin-top:2px}
.step[open] summary::after{content:"收起子项 −"}
.stage-index{font:600 .74rem/1.4 Consolas,monospace;color:var(--tone)}
.stage-title{display:block;font-size:.89rem;font-weight:750;margin:3px 0 4px}
.stage-signals{padding:7px 0 0;margin:8px 0 0;list-style:none;border-top:1px solid var(--border);font-size:.76rem}
.stage-signals li{display:flex;gap:5px;justify-content:space-between;margin-bottom:4px}
.stage-signals b{font-weight:500;color:var(--tone);white-space:nowrap}
.disclosure{margin-top:13px;padding:9px 11px;border:1px solid var(--border);border-radius:7px;background:#121b26}
.disclosure>summary{font-size:.88rem;font-weight:650;color:#dce8f7}
.disclosure[open]>summary{margin-bottom:9px}
.bullets{margin:8px 0;padding-left:18px;color:#d6e2ef;font-size:.86rem}
.subheading{margin:12px 0 5px;font-size:.87rem;color:#dce8f7;font-weight:700}
.table{width:100%;border-collapse:collapse;margin-top:10px;table-layout:auto;font-size:.80rem}
.table th{text-align:left;color:#b7c7dc;font-weight:650;background:#192332}
.table td,.table th{padding:7px 8px;border-bottom:1px solid var(--border);vertical-align:top;overflow-wrap:anywhere}
.table tbody tr:nth-child(even){background:#131b26}
.table .identity{font-size:.72rem;color:var(--muted);display:block}
.tiny-note{font-size:.79rem;color:var(--muted);margin-top:9px}
.member-list{display:flex;gap:6px;flex-wrap:wrap;margin:10px 0}
.member-list span{padding:2px 6px;border:1px solid var(--border);border-radius:4px;font-size:.75rem;color:var(--tone)}
footer{border-top:1px solid var(--border);padding:21px 0 33px;color:var(--muted);font-size:.82rem}
[hidden]{display:none!important}
@media(max-width:1100px){.grid{grid-template-columns:repeat(3,minmax(0,1fr))}.grid-2{grid-template-columns:repeat(2,minmax(0,1fr))}
.site-header .wrap{gap:5px}.brand{font-size:.79rem}.nav a{padding:6px 5px}}
@media(max-width:820px){.site-header .wrap{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px;padding-block:7px}.nav{grid-row:2;grid-column:1/-1}
.nav-badge{grid-row:1;grid-column:2}.hero{padding:37px 0 24px}.hero-index{display:none}
.steps,.grid{grid-template-columns:repeat(2,minmax(0,1fr))}[id]{scroll-margin-top:111px}}
@media(max-width:580px){:root{--section-gap:32px}.wrap{width:calc(100% - 24px)}.nav{gap:1px}.nav a{padding:4px 6px;font-size:.73rem}
.zone-title{padding-bottom:8px}.module{padding:10px;margin-top:12px}.module-heading{margin-bottom:9px}.grid,.grid-2,.grid-3,.chart-grid{grid-template-columns:minmax(0,1fr);gap:8px}
.steps{gap:6px}.step{padding:8px}.metric-card{padding:11px}.metric-card.wide{padding:12px}.hero-text .build-meta{display:grid;gap:3px}
.chart-title{font-size:.79rem}.table,.table tbody,.table tr,.table td{display:block;width:100%}.table thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.table tr{border-bottom:1px solid var(--border);padding:3px 0}.table td{display:grid;grid-template-columns:minmax(0,98px) minmax(0,1fr);gap:7px;padding:3px 6px;border:0}
.table td:before{content:attr(data-label);color:var(--muted);font-weight:650}.table .identity{display:inline}.build-meta{font-size:.8rem}
}
@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto!important}}
"""

JS = r"""
document.addEventListener('DOMContentLoaded', async () => {
  const payload = JSON.parse(document.getElementById('chart-config').textContent);
  const selectors = Array.from(document.querySelectorAll('[data-range]'));
  const plots = new Map();
  const funding = payload.funding;
  let busy = false;
  let selected = '6M';
  const empty = (target, text) => {
    target.classList.add('plot-empty');
    target.textContent = text;
  };
  const jobs = payload.charts.map(async ({id, data, layout}) => {
    const target = document.getElementById(id);
    if (!data.length) {
      empty(target, '暂无可绘制观测');
      return;
    }
    if (!window.Plotly) {
      empty(target, '图表组件未载入，可继续查看数值和表格');
      return;
    }
    try {
      await Plotly.newPlot(target, data, layout,
        {responsive:true, displayModeBar:false, scrollZoom:false, displaylogo:false});
      plots.set(id, target);
    } catch {
      empty(target, '图表暂无法绘制');
    }
  });
  await Promise.all(jobs);
  const applyRange = async (range, label, from) => {
    if (busy) return;
    busy = true;
    selected = label;
    for (const button of selectors) button.setAttribute('aria-pressed', String(button.dataset.range === label));
    try {
      await Promise.allSettled(funding.filter(id => id !== from && plots.has(id))
        .map(id => Plotly.relayout(plots.get(id), {'xaxis.range':range, 'xaxis.autorange':false})));
    } finally {
      busy = false;
      document.getElementById('funding-pressure').dataset.fundingRange = selected;
    }
  };
  for (const id of funding) {
    const plot = plots.get(id);
    if (plot && typeof plot.on === 'function') {
      plot.on('plotly_relayout', event => {
        if (busy) return;
        const explicit = event['xaxis.range'];
        const left = event['xaxis.range[0]'];
        const right = event['xaxis.range[1]'];
        const range = explicit || (left && right ? [left, right] : null);
        if (range) void applyRange(range, 'custom', id);
        else if (event['xaxis.autorange']) void applyRange(payload.ranges['3Y'], '3Y');
      });
    }
  }
  for (const button of selectors) {
    button.addEventListener('click', () => void applyRange(payload.ranges[button.dataset.range], button.dataset.range));
  }
  const calendar = Array.from(document.querySelectorAll('[data-calendar-filter]'));
  for (const button of calendar) {
    button.addEventListener('click', () => {
      const target = button.dataset.calendarFilter;
      for (const item of calendar) item.setAttribute('aria-pressed', String(item === button));
      for (const row of document.querySelectorAll('#calendar-events tbody tr[data-event]')) {
        row.hidden = target !== 'all' && row.dataset.event !== target;
      }
    });
  }
  document.documentElement.dataset.dashboardReady = 'true';
});
"""
