from copy import deepcopy
from datetime import UTC, datetime
from json import loads
import re

from bs4 import BeautifulSoup
import pytest

from mfc.pipeline import build_fixture_inputs, run_build
from mfc.render import render_dashboard_html


@pytest.fixture(scope="module")
def fixture_build(tmp_path_factory):
    root = tmp_path_factory.mktemp("render")
    stamp = datetime(2026, 12, 7, 2, tzinfo=UTC)
    inputs = build_fixture_inputs(stamp.date())
    return run_build(root / "index.html", root / "data", fixture=True, save_state=False,
                     as_of=stamp.date(), inputs=inputs)


def test_light_theme_styles_and_plotly_light_palette(fixture_build):
    html = fixture_build.output.read_text(encoding="utf-8")
    assert '<meta name="color-scheme" content="light">' in html
    assert "color-scheme: light;" in html
    assert "--bg: #f6f8fb;" in html
    assert "--surface: #ffffff;" in html
    assert "color-scheme:dark" not in html and "#0d1117" not in html

    charts = fixture_build.view_model["charts"]
    assert len(charts) == 44
    for cid, spec in charts.items():
        layout = spec["layout"]
        assert layout["plot_bgcolor"] == "#ffffff", cid
        assert layout["hoverlabel"]["bgcolor"] == "#ffffff", cid
        assert layout["hoverlabel"]["font"]["color"] == "#0f172a", cid
        assert layout["xaxis"]["gridcolor"] == "#e2e8f0", cid
        assert layout["yaxis"]["gridcolor"] == "#e2e8f0", cid
        if layout["xaxis"]["type"] == "date":
            assert layout["hovermode"] == "x unified", cid
        else:
            assert layout["hovermode"] in {"closest", "x unified"}, cid


def test_takeaway_prints_summary_once_and_uses_a_distinct_current_line(fixture_build):
    html = fixture_build.output.read_text(encoding="utf-8")
    section = BeautifulSoup(html, "html.parser").select_one("#key-takeaway")
    model = next(item for item in fixture_build.view_model["modules"] if item["id"] == "key-takeaway")
    summary = model["data"]["summary_zh"]
    assert model["cards"][0]["display_value"] == summary
    assert section.get_text(" ", strip=True).count(summary) == 1
    current = section.select_one('[data-line="current"] .exp-text').get_text(strip=True)
    assert summary not in current and "监测" in current


def test_parallel_overview_links_to_independent_tracks_and_dated_credit_anchors(fixture_build):
    soup = BeautifulSoup(fixture_build.output.read_text(encoding="utf-8"), "html.parser")
    assert soup.select_one('.nav a[href="#parallel-stress"]') is None
    assert [link["href"] for link in soup.select("#parallel-overview a")] == [
        "#fragility-chain", "#corporate-private-credit", "#ai-capex-sensitivity"]
    # 企业与非银信用压力归位 L2（紧邻 #credit），AI 基建融资敏感代理归位 L3（紧邻 #ai-breadth）
    cond_ids = [el["id"] for el in soup.select("section.zone#conditions > section.module")]
    assert cond_ids.index("corporate-private-credit") == cond_ids.index("credit") + 1
    crowd_ids = [el["id"] for el in soup.select("section.zone#crowding > section.module")]
    assert abs(crowd_ids.index("ai-capex-sensitivity") - crowd_ids.index("ai-breadth")) == 1
    for mid, count in (("corporate-private-credit", 5), ("ai-capex-sensitivity", 4)):
        mod = soup.select_one(f"section.module#{mid}")
        assert mod is not None and "is-parallel-track" in (mod.get("class") or [])
        assert "并行监测 · 独立计数" in mod.select_one(".module-head").get_text()
        assert len(mod.select(".metric-card")) == count + 1
        assert mod.select_one(f'[data-inspector-for="{mid}-relative"]')
        assert mod.select_one(f'[data-inspector-for="{mid}-counts"]')
    assert "待补验" in soup.select_one('[data-card-id="BANK_SPILLOVER"]').get_text()
    assert soup.select_one('#corporate-private-credit a[href="#credit-effective-yields"]')
    market_health = {row["id"]: row for row in fixture_build.view_model["health"]["rows"]}
    for symbol in ("HYG", "LQD", "IEI", "BIZD", "BKLN", "KBE", "KRE", "DLR", "EQIX"):
        row = market_health["yahoo:price:" + symbol]
        assert row["status"] == "live" and row["lagging_market_close"] == (symbol == "KRE")


def test_all_modules_cards_charts_and_permanent_two_line_explainers(fixture_build):
    html = fixture_build.output.read_text(encoding="utf-8")
    model = fixture_build.view_model
    soup = BeautifulSoup(html, "html.parser")

    # 顶部导航 6 大区全部锚点有效，与 view_model["sections"] 严格一致
    nav_links = soup.select(".site-header .nav a[href^='#']")
    expected_sections = ["overview", "backdrop", "conditions", "crowding", "amplifiers", "calendar-health"]
    assert [link["href"].lstrip("#") for link in nav_links] == expected_sections
    for link in nav_links:
        target_id = link["href"].lstrip("#")
        assert soup.find("section", id=target_id) is not None, target_id

    # 日历与健康合并至 #calendar-health，保留 #liquidity-calendar 与 #data-health，右上角 health-pill 直达 #data-health
    cal_health_mods = [el["id"] for el in soup.select("section.zone#calendar-health > section.module")]
    assert cal_health_mods == ["liquidity-calendar", "data-health"]
    assert soup.select_one('.site-header a.health-pill[href="#data-health"]') is not None

    # 吸顶位置条与一键目录抽屉结构完整
    loc_bar = soup.select_one("#location-bar.location-bar")
    assert loc_bar is not None
    assert loc_bar.select_one("[data-location-zone]").get_text(strip=True) == "总览"
    assert loc_bar.select_one("[data-location-module]").get_text(strip=True) == "AI 每日深度研报"
    assert loc_bar.select_one("[data-reading-progress]") is not None
    toc_toggle = loc_bar.select_one("#toc-toggle")
    assert toc_toggle is not None and toc_toggle.get("aria-expanded") == "false"
    assert toc_toggle.get("aria-controls") == "toc-drawer"
    toc_drawer = soup.select_one("#toc-drawer.toc-drawer")
    assert toc_drawer is not None and toc_drawer.has_attr("hidden")
    assert len(toc_drawer.select(".toc-group")) == 6
    toc_mod_ids = [a["data-toc-module-link"] for a in toc_drawer.select("[data-toc-module-link]")]
    dom_mod_ids = [el["id"] for el in soup.select("main section.zone > section.module[id]")]
    assert toc_mod_ids == dom_mod_ids
    assert len(toc_mod_ids) == 26
    assert "并行" in toc_drawer.select_one('[data-toc-module-link="corporate-private-credit"]').get_text()
    assert "并行" in toc_drawer.select_one('[data-toc-module-link="ai-capex-sensitivity"]').get_text()

    # 24 个数据模块全部渲染
    expected_modules = [m["id"] for m in model["modules"]]
    assert len(expected_modules) == 24
    for mid in expected_modules:
        assert soup.find("section", id=mid) is not None, f"missing module {mid}"

    # 123 张卡片全部渲染且每张均带有不可折叠常驻 2 行白话
    expected_cards = [c["id"] for m in model["modules"] for c in m["cards"]]
    rendered_cards = soup.select(".metric-card")
    assert len(rendered_cards) == len(expected_cards) == 123
    for card_el in rendered_cards:
        explainer = card_el.select_one(".explainer")
        assert explainer is not None, card_el.get("data-card-id")
        assert explainer.find_parent("details") is None, "explainer must never be collapsed"
        what_p = explainer.select_one('p[data-line="what"]')
        curr_p = explainer.select_one('p[data-line="current"]')
        assert what_p is not None and curr_p is not None
        assert "看什么" in what_p.get_text()
        assert "当前" in curr_p.get_text()
        assert what_p.select_one(".exp-text").get_text(strip=True)
        assert curr_p.select_one(".exp-text").get_text(strip=True)

    # 44 张图表容器完整对齐
    chart_els = soup.select("[data-chart-id]")
    assert {el["data-chart-id"] for el in chart_els} == set(model["charts"].keys())

    # 五阶段传导链 5 张步骤卡含白话与可展开明细
    stages = soup.select(".chain-steps .stage-card")
    assert len(stages) == 5
    for st in stages:
        assert st.select_one('.explainer p[data-line="what"]') is not None
        assert st.select_one('.explainer p[data-line="current"]') is not None
        assert st.select_one("details.stage-detail") is not None

    # 三腿因果链与 3M/6M/1Y/3Y/全量 切换按钮
    assert len(soup.select("#funding-pressure .tx-node")) == 3
    range_btns = soup.select("#funding-pressure [data-range]")
    assert [btn["data-range"] for btn in range_btns] == ["3M", "6M", "1Y", "3Y", "ALL"]
    assert soup.select_one('#funding-pressure [data-range="6M"]')["aria-pressed"] == "true"

    # 条件尾部收益默认折叠
    tail_details = soup.select_one("#tail-returns details.disclosure")
    assert tail_details is not None and not tail_details.has_attr("open")

    # AI 成分股 19 只标签板（50/200 日各 19 只）
    boards = soup.select("#ai-breadth .member-board")
    assert len(boards) == 2
    assert all(len(board.select(".member-chip")) == 19 for board in boards)

    # 恢复信号说明与日历/健康筛选控件
    assert "做市商 Gamma" in soup.select_one("#recovery").get_text()
    assert len(soup.select("[data-calendar-filter]")) == 4
    assert len(soup.select("[data-health-filter]")) == 3

    # 可见正文不含 NaN / undefined / null
    for tag in soup(["script", "style"]):
        tag.decompose()
    visible_text = soup.get_text(" ", strip=True)
    assert not re.search(r"\b(?:NaN|undefined|null)\b", visible_text)


def test_contextual_badges_and_hero_state_legend(fixture_build):
    html = fixture_build.output.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")

    badges = [el.get_text(strip=True) for el in soup.select(".metric-card .badge")]
    assert "参考" not in badges

    for cid in ("takeaway", "recent_changes", "tail_returns", "liquidity_calendar"):
        card = soup.select_one(f'[data-card-id="{cid}"]')
        assert card is not None and card.select_one(".badge").get_text(strip=True) == "摘要"
    takeaway_badges = soup.select('[data-card-id="takeaway"] .card-badges > *')
    assert [el.get_text(strip=True) for el in takeaway_badges] == ["摘要"]

    for cid in ("spy_top5", "spy_top10"):
        assert soup.select_one(f'[data-card-id="{cid}"] .badge').get_text(strip=True) == "样本累积中"

    assert soup.select_one('[data-card-id="WALCL"] .badge').get_text(strip=True) == "背景"
    untriggered = soup.select('#recovery [data-state="context"] .badge')
    assert untriggered and all(el.get_text(strip=True) == "未触发" for el in untriggered)

    legend = soup.select_one(".hero .legend-bar")
    assert legend is not None
    legend_text = legend.get_text(" ", strip=True)
    for token in ("标签图例", "正常", "观察", "升高", "压力", "背景", "未触发", "缓存", "过期"):
        assert token in legend_text


def test_xss_escaping_in_cards_health_and_embedded_json(fixture_build):
    payload = '</script><img src=x onerror="alert(1)">'
    mutated = deepcopy(fixture_build.view_model)
    mutated["title_zh"] = f"看板 {payload}"
    mutated["modules"][0]["title_en"] = f"Module {payload}"
    mutated["modules"][0]["cards"][0]["name_en"] = f"Metric {payload}"
    mutated["modules"][0]["cards"][0]["explanation"]["current"] = f"说明 {payload}"
    mutated["health"]["rows"][0]["issue_zh"] = f"异常 {payload}"
    mutated["health"]["rows"][0]["diagnostic"] = payload

    rendered = render_dashboard_html(mutated)
    assert "<img" not in rendered
    assert 'onerror="alert(1)"' not in rendered
    assert payload not in rendered
    encoded = re.search(r'<script id="mfc-view-model" type="application/json">(.*?)</script>', rendered).group(1)
    assert loads(encoded) == mutated


def test_offline_fallback_and_stale_or_cached_gray_rendering(fixture_build):
    mutated = deepcopy(fixture_build.view_model)
    lpi_mod = next(m for m in mutated["modules"] if m["id"] == "lpi")
    lpi_mod["data"]["stale"] = True
    lpi_mod["cards"][0]["source_status"] = "stale"
    lpi_mod["cards"][0]["state_zh"] = "过期"
    lpi_mod["cards"][0]["color"] = "gray"

    rates_mod = next(m for m in mutated["modules"] if m["id"] == "rates")
    dgs10 = next(c for c in rates_mod["cards"] if c["id"] == "DGS10")
    dgs10["source_status"] = "cached"
    dgs10["state_zh"] = "缓存"
    dgs10["color"] = "gray"

    rendered = render_dashboard_html(mutated)
    assert "图表组件未载入，可继续查看下方数值与表格" in rendered

    soup = BeautifulSoup(rendered, "html.parser")
    lpi_card = soup.select_one('[data-card-id="LPI"]')
    assert lpi_card is not None
    assert "tone-gray" in lpi_card["class"]
    assert lpi_card.get("data-stale") == "true"
    assert "过期" in lpi_card.select_one(".badge").get_text()
    assert "超过鲜度门槛" in soup.select_one("#lpi").get_text()

    dgs10_card = soup.select_one('[data-card-id="DGS10"]')
    assert dgs10_card is not None
    assert "tone-gray" in dgs10_card["class"]
    assert dgs10_card.get("data-source") == "cached"
    assert "缓存" in dgs10_card.select_one(".badge").get_text()


def test_bilingual_labels_and_chart_inspector_markup(fixture_build):
    html = fixture_build.output.read_text(encoding="utf-8")
    model = fixture_build.view_model
    soup = BeautifulSoup(html, "html.parser")

    # 全部 6 个大区与 24 个模块均有英文副标且前端完整渲染
    assert len(model["sections"]) == 6
    for sec in model["sections"]:
        assert sec.get("title_en"), sec["id"]
        zone = soup.select_one(f'section.zone#{sec["id"]} .zone-en')
        assert zone is not None and zone.get_text(strip=True) == sec["title_en"]

    for mod in model["modules"]:
        assert mod.get("title_en"), mod["id"]
        mod_en = soup.select_one(f'section.module#{mod["id"]} .module-en')
        assert mod_en is not None and mod_en.get_text(strip=True) == mod["title_en"]

    # 123 张卡片均含 name_en 与精致英文副标，底部 2 行白话保持纯中文流畅表达
    for mod in model["modules"]:
        for card in mod["cards"]:
            assert card.get("name_en"), card["id"]
    card_els = soup.select(".metric-card")
    assert len(card_els) == 123
    for card_el in card_els:
        en_el = card_el.select_one(".card-en")
        assert en_el is not None and en_el.get_text(strip=True), card_el.get("data-card-id")

    hy_en = soup.select_one('[data-card-id="BAMLH0A0HYM2"] .card-en').get_text(" ", strip=True)
    assert "US High Yield OAS" in hy_en and "BAMLH0A0HYM2" in hy_en
    walcl_en = soup.select_one('[data-card-id="WALCL"] .card-en').get_text(" ", strip=True)
    assert "WALCL" in walcl_en

    # 五阶段传导链步骤卡及子信号明细均附英文专业名称
    stage_ens = [el.get_text(strip=True) for el in soup.select(".chain-steps .stage-en")]
    assert stage_ens == ["Backdrop", "Repo strain", "Reserve scarcity", "Transmission", "Amplification"]
    assert len(soup.select(".chain-steps .stage-signals .sig-en")) >= 15

    # 全部 44 张非空图表均带预填充读数条、◀/▶/最新步进按钮及键盘聚焦支持
    inspectors = soup.select(".chart-inspector")
    assert len(inspectors) == 44
    for panel in soup.select(".chart-panel"):
        assert panel.get("tabindex") == "0"
        insp = panel.select_one(".chart-inspector")
        assert insp is not None
        x_txt = insp.select_one(".inspector-x").get_text(strip=True)
        items_txt = insp.select_one(".inspector-items").get_text(" ", strip=True)
        assert x_txt and items_txt
        assert not re.search(r"\b(?:NaN|undefined|null)\b", f"{x_txt} {items_txt}")
        assert insp.select_one('[data-step="-1"]') is not None
        assert insp.select_one('[data-step="1"]') is not None
        assert insp.select_one('[data-step="latest"]') is not None


def test_mobile_chart_height_lock_and_no_drag_zoom(fixture_build):
    html = fixture_build.output.read_text(encoding="utf-8")
    model = fixture_build.view_model
    soup = BeautifulSoup(html, "html.parser")

    # 全部 44 张图表强制锁定 dragmode=False / fixedrange=True / autosize=False
    charts = model["charts"]
    assert len(charts) == 44
    for cid, spec in charts.items():
        layout = spec["layout"]
        assert layout["dragmode"] is False, cid
        assert layout["xaxis"]["fixedrange"] is True, cid
        assert layout["yaxis"]["fixedrange"] is True, cid
        assert layout["autosize"] is False, cid
        assert layout["height"] >= 220, cid

        plot_el = soup.select_one(f'.plot[data-chart-id="{cid}"]')
        assert plot_el is not None, cid
        expected_h = str(int(round(float(layout["height"]))))
        assert plot_el.get("data-chart-height") == expected_h, cid
        assert f"height:{expected_h}px" in (plot_el.get("style") or "").replace(" ", ""), cid
        assert "plot-empty" not in (plot_el.get("class") or []), cid

    # 空图不强制固定大高度，保留 .plot-empty 样式
    mutated = deepcopy(model)
    mutated["charts"]["funding-reserves-chart"]["data"] = []
    empty_soup = BeautifulSoup(render_dashboard_html(mutated), "html.parser")
    empty_plot = empty_soup.select_one('.plot[data-chart-id="funding-reserves-chart"]')
    assert empty_plot is not None
    assert "plot-empty" in (empty_plot.get("class") or [])
    assert not empty_plot.has_attr("data-chart-height")
    assert "height:" not in (empty_plot.get("style") or "")

    # CSS / JS 防压缩与防误触硬门禁
    assert "min-height: 220px;" in html
    assert "min-height: 88px;" not in html
    assert "touch-action: pan-y !important;" in html
    assert "Plotly.Plots.resize" not in html
    assert "ResizeObserver" in html
    assert "responsive: false" in html
    assert "doubleClick: false" in html
    toolbar_hint = soup.select_one("#funding-pressure .toolbar-hint").get_text(strip=True)
    assert "拖拽缩放" not in toolbar_hint
    assert "三张图表自动同步对齐" in toolbar_hint


def test_unique_ids_td_val_wrapper_and_concise_english_names(fixture_build):
    html = fixture_build.output.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")

    # 全页 DOM 零重复 id，且日历与健康在 #calendar-health 下各保独立模块 ID
    all_ids = [el["id"] for el in soup.find_all(id=True)]
    assert len(all_ids) == len(set(all_ids)), [x for x in all_ids if all_ids.count(x) > 1]
    assert soup.select_one("section.zone#calendar-health") is not None
    assert soup.select_one("section.module#liquidity-calendar") is not None
    assert soup.select_one("section.module#data-health") is not None

    # 全站所有数据表非空单元格统一包在单一 .td-val 容器内
    data_tds = [td for td in soup.select(".table td") if "empty-row" not in (td.get("class") or [])]
    assert len(data_tds) > 0
    for td in data_tds:
        elem_children = [ch for ch in td.children if getattr(ch, "name", None)]
        assert len(elem_children) == 1, str(td)
        assert elem_children[0].name == "div" and "td-val" in (elem_children[0].get("class") or []), str(td)

    # 精炼英文简称覆盖 <=54 字符但仍冗长的系列（TASACBW027SBOG / ANFCI / THREEFYTP10）
    tasa_en = soup.select_one('[data-card-id="TASACBW027SBOG"] .card-en')
    assert tasa_en is not None
    assert "Commercial Bank Treasury & Agency Holdings" in tasa_en.get_text(" ", strip=True)
    assert tasa_en.get("title") == "Treasury and Agency Securities, All Commercial Banks"

    anfci_en = soup.select_one('[data-card-id="ANFCI"] .card-en')
    assert anfci_en is not None
    assert "Chicago Fed Adjusted NFCI" in anfci_en.get_text(" ", strip=True)
    assert anfci_en.get("title") == "Chicago Fed Adjusted National Financial Conditions Index"

    tp10_en = soup.select_one('[data-card-id="THREEFYTP10"] .card-en')
    assert tp10_en is not None
    assert "10Y Zero-Coupon Term Premium" in tp10_en.get_text(" ", strip=True)

    # recent-changes 表复用精炼英文简称，不泄露原始超长 FRED 句子
    mutated = deepcopy(fixture_build.view_model)
    rc_mod = next(m for m in mutated["modules"] if m["id"] == "recent-changes")
    rc_mod["data"]["recent"]["transitions"] = [
        {
            "id": "DFII10",
            "name_zh": "10Y TIPS 实际利率",
            "name_en": "Market Yield on U.S. Treasury Securities at 10-Year Constant Maturity, Quoted on an Investment Basis, Inflation-Indexed",
            "from_state": "normal",
            "to_state": "watch",
            "previous_observation_date": "2026-11-30",
            "observation_date": "2026-12-07",
            "reason": "test",
        },
        {
            "id": "RPONTSYD",
            "name_zh": "联储隔夜回购操作（SRF）",
            "name_en": "Overnight Repurchase Agreements: Treasury Securities Purchased by the Federal Reserve in the Temporary Open Market Operations",
            "from_state": "normal",
            "to_state": "elevated",
            "previous_observation_date": "2026-11-30",
            "observation_date": "2026-12-07",
            "reason": "test",
        },
    ]
    rc_soup = BeautifulSoup(render_dashboard_html(mutated), "html.parser")
    idents = [el.get_text(" ", strip=True) for el in rc_soup.select("#recent-changes .table .identity")]
    assert idents == ["10Y TIPS Real Yield · DFII10", "Fed Overnight Repo (SRF / TOMO) · RPONTSYD"]
    assert all("Quoted on an Investment Basis" not in t and "Temporary Open Market Operations" not in t for t in idents)
    titles = [el.get("title") for el in rc_soup.select("#recent-changes .table .identity")]
    assert "Inflation-Indexed" in (titles[0] or "") and "Temporary Open Market Operations" in (titles[1] or "")


def test_ai_summary_panel_renders_all_four_states_safely(fixture_build):
    html = fixture_build.output.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")

    # 演练模式 ready 状态（Schema v3）：位于 #overview 首位（紧接 #key-takeaway 之前）
    overview = soup.select_one("section.zone#overview")
    overview_sections = [el.get("id") for el in overview.find_all("section", recursive=False)]
    assert overview_sections[0] == "ai-summary"
    assert overview_sections[1] == "key-takeaway"

    ai_el = soup.select_one("section#ai-summary")
    assert ai_el is not None
    assert ai_el.get("data-ai-status") == "ready"
    assert ai_el.get("data-ai-schema") == "3"
    assert ai_el.get("aria-label") == "AI 每日深度研报"
    assert "tone-orange" in (ai_el.get("class") or [])
    head_el = ai_el.select_one(".ai-summary-head")
    assert head_el is not None
    assert "AI 每日深度研报" in head_el.get_text()
    assert "DeepSeek Reasoner Daily Brief" in head_el.get_text()

    badges_el = ai_el.select_one(".ai-badges")
    regime_badge = badges_el.select_one(".ai-regime-badge")
    assert regime_badge is not None and regime_badge.get_text(strip=True) == "转谨慎"
    assert "tone-orange" in (regime_badge.get("class") or [])
    verdict_tag = badges_el.select_one(".ai-verdict-tag")
    assert verdict_tag is not None and verdict_tag.get_text(strip=True) == "局部偏紧"
    assert "离线演练" in badges_el.get_text()

    assert re.search(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2} 北京时间", ai_el.select_one(".ai-meta").get_text())
    assert "对应数据基准日" in ai_el.select_one(".ai-meta").get_text()

    # 第一层（10 秒白话速览层）：默认展示，不在 <details> 内
    quick_layer = ai_el.select_one(".ai-quick-layer")
    assert quick_layer is not None and quick_layer.find_parent("details") is None
    takeaway_el = quick_layer.select_one('.ai-takeaway-card[data-ai-part="plain-takeaway"]')
    assert takeaway_el is not None
    assert "首次定档「转谨慎」" in takeaway_el.select_one('[data-ai-part="regime-tilt"]').get_text(strip=True)
    assert len(takeaway_el.select_one(".ai-takeaway-text").get_text(strip=True)) >= 20

    line_cards = quick_layer.select('.ai-lines-grid[data-ai-part="three-lines-brief"] .ai-line-card')
    assert [el.get("data-ai-line") for el in line_cards] == ["funding", "credit", "ai_equity"]
    for card in line_cards:
        assert card.select_one(".ai-line-label").get_text(strip=True)
        assert card.select_one(".ai-line-status").get_text(strip=True)
        assert card.select_one(".ai-line-metric").get_text(strip=True)
        assert card.select_one(".ai-line-oneliner").get_text(strip=True)

    stance_el = quick_layer.select_one('.ai-stance-bar[data-ai-part="stance"]')
    assert stance_el is not None and "今日风控姿态" in stance_el.get_text()
    assert "风险预算" in stance_el.select_one(".ai-stance-text").get_text(strip=True)

    watch_items = quick_layer.select('.ai-watchpoints[data-ai-part="watchpoints"] .ai-watch-item')
    assert [el.get("data-watch-direction") for el in watch_items] == ["up", "down", "watch"]
    assert "is-up" in watch_items[0]["class"] and "↑" in watch_items[0].select_one(".ai-watch-badge").get_text()
    assert "is-down" in watch_items[1]["class"] and "↓" in watch_items[1].select_one(".ai-watch-badge").get_text()
    assert "is-watch" in watch_items[2]["class"] and "◎" in watch_items[2].select_one(".ai-watch-badge").get_text()

    # 第二层（完整专业数据拆解）：默认折叠 <details class="ai-deep-dive">（无 open 属性）
    deep_dive = ai_el.select_one("details.ai-deep-dive")
    assert deep_dive is not None and not deep_dive.has_attr("open")
    assert "展开完整数据拆解" in deep_dive.select_one("summary.ai-deep-summary").get_text()

    headline_box = deep_dive.select_one('.ai-headline-box[data-ai-part="headline"]')
    assert headline_box is not None and headline_box.select_one(".ai-headline-text").get_text(strip=True)

    sec_cards = deep_dive.select('.ai-sections-stack[data-ai-part="sections"] .ai-section-card')
    assert len(sec_cards) == 3
    assert [el.get("data-ai-section") for el in sec_cards] == ["funding", "equity_dark_pool", "credit_calendar"]
    assert [el.select_one(".ai-sec-num").get_text(strip=True) for el in sec_cards] == ["01", "02", "03"]
    for card in sec_cards:
        assert card.select_one(".ai-sec-title").get_text(strip=True)
        assert len(card.select_one(".ai-sec-body").get_text(strip=True)) >= 60

    cond_grid = deep_dive.select_one(".ai-conditions-grid")
    assert cond_grid is not None
    down_card = cond_grid.select_one('.ai-cond-down[data-ai-part="downgrade-conditions"]')
    up_card = cond_grid.select_one('.ai-cond-up[data-ai-part="upgrade-conditions"]')
    assert down_card is not None and "↓ 降档 / 转松条件" in down_card.get_text()
    assert up_card is not None and "↑ 升级 / 转紧条件" in up_card.get_text()
    assert len(down_card.select(".ai-cond-list li")) >= 2
    assert len(up_card.select(".ai-cond-list li")) >= 2

    caveats_el = deep_dive.select_one('.ai-caveats[data-ai-part="data-caveats"]')
    assert caveats_el is not None
    assert caveats_el.get_text(" ", strip=True).startswith("数据时差与边界：")
    assert "离线研报演练" in caveats_el.get_text()
    assert "不构成任何投资或买卖建议" in deep_dive.select_one('.ai-foot[data-ai-part="disclaimer"]').get_text()

    # cached + stale_report + off_peak + verdict_tag 与 regime_label 去重 + 私有字段隔离 + XSS 转义
    mutated = deepcopy(fixture_build.view_model)
    payload = '</script><img src=x onerror="alert(1)">'
    mutated["ai_summary"].update({
        "status": "cached",
        "status_zh": "沿用缓存",
        "trigger": "alert_upgrade",
        "trigger_zh": "告警升级加更",
        "verdict_tag": "转谨慎",
        "regime_tilt": f"维持「转谨慎」，向「中性」边界倾斜 {payload}",
        "plain_takeaway": f"市场总体偏紧但未失控 {payload}",
        "stance_zh": f"控制杠杆并保留尾部对冲 {payload}",
        "stale_report": True,
        "off_peak": True,
        "headline": f"资金面观察 {payload}",
        "downgrade_conditions": [f"连续三次低于 +3bp {payload}"],
        "upgrade_conditions": [f"连续三次高于 +5bp {payload}"],
        "data_caveats": f"信用数据滞后一日 {payload}",
        "reasoning_content": "INTERNAL_CHAIN_OF_THOUGHT_SECRET",
        "api_key": "sk-secret-key-should-never-render",
    })
    mutated["ai_summary"]["three_lines_brief"][0]["one_liner"] = f"隔夜利差回落 {payload}"
    mutated["ai_summary"]["watchpoints"][0]["text"] = f"紧盯准备金缓冲 {payload}"
    mutated["ai_summary"]["sections"][0]["body"] = f"隔夜利差回落 {payload}"
    cached_html = render_dashboard_html(mutated)
    cached_soup = BeautifulSoup(cached_html, "html.parser")
    cached_ai = cached_soup.select_one("#ai-summary")
    assert cached_ai.get("data-ai-status") == "cached"
    assert cached_ai.select_one(".ai-verdict-tag") is None
    badges_txt = cached_ai.select_one(".ai-badges").get_text(" ", strip=True)
    assert "转谨慎" in badges_txt and "沿用缓存" in badges_txt
    assert "报告已超 36 小时" in badges_txt and "告警升级加更" in badges_txt
    assert "低谷时段生成" in cached_ai.select_one(".ai-meta").get_text()
    assert "<img" not in cached_html and payload not in cached_html
    cached_visible = cached_ai.get_text(" ", strip=True)
    assert "INTERNAL_CHAIN_OF_THOUGHT_SECRET" not in cached_visible
    assert "sk-secret-key-should-never-render" not in cached_visible

    # 旧版 Schema v2 缓存兼容降级：不白屏不退回占位，首屏平滑展示 headline + stance_zh 与旧缓存提示
    legacy_v2 = deepcopy(fixture_build.view_model)
    legacy_v2["ai_summary"].update({
        "schema_version": 2,
        "status": "cached",
        "status_zh": "沿用缓存",
        "plain_takeaway": None,
        "three_lines_brief": [],
        "watchpoints": [],
    })
    v2_soup = BeautifulSoup(render_dashboard_html(legacy_v2), "html.parser")
    v2_ai = v2_soup.select_one("#ai-summary")
    assert v2_ai is not None and v2_ai.get("data-ai-status") == "cached"
    assert v2_ai.get("data-ai-schema") == "2"
    assert "is-placeholder" not in (v2_ai.get("class") or [])
    assert "当前沿用旧版缓存" in v2_ai.select_one('[data-ai-part="legacy-note"]').get_text()
    assert v2_ai.select_one('.ai-quick-layer [data-ai-part="headline"]') is not None
    assert v2_ai.select_one('.ai-quick-layer [data-ai-part="stance"]') is not None
    v2_deep = v2_ai.select_one("details.ai-deep-dive")
    assert v2_deep is not None and not v2_deep.has_attr("open")
    assert len(v2_deep.select(".ai-section-card")) == 3
    assert not re.search(r"\b(?:None|undefined|null)\b", v2_ai.get_text(" ", strip=True))

    # 防御性空值处理：缺失可选字段不报错且不渲染 None / undefined
    sparse = deepcopy(fixture_build.view_model)
    sparse["ai_summary"] = {
        "schema_version": 2,
        "status": "ready",
        "tone": "yellow",
        "headline": "精简快照测试：仅提供开篇定性。",
    }
    sparse_soup = BeautifulSoup(render_dashboard_html(sparse), "html.parser")
    sparse_ai = sparse_soup.select_one("#ai-summary")
    assert sparse_ai is not None and sparse_ai.get("data-ai-status") == "ready"
    assert sparse_ai.select_one(".ai-caveats") is None
    assert sparse_ai.select_one(".ai-stance-bar") is None
    assert not re.search(r"\b(?:None|undefined|null)\b", sparse_ai.get_text(" ", strip=True))

    # unconfigured 状态：温和待配置密钥占位卡，无红框
    unconf = deepcopy(fixture_build.view_model)
    unconf["ai_summary"] = {
        **unconf["ai_summary"],
        "status": "unconfigured",
        "status_zh": "待配置密钥",
        "trigger": "no_api_key",
        "trigger_zh": "未配置总结服务",
        "tone": None,
        "regime_label": None,
        "regime_tilt": None,
        "verdict_tag": None,
        "stance_zh": None,
        "headline": None,
        "plain_takeaway": None,
        "three_lines_brief": [],
        "watchpoints": [],
        "sections": [],
        "downgrade_conditions": [],
        "upgrade_conditions": [],
        "data_caveats": None,
    }
    unconf_soup = BeautifulSoup(render_dashboard_html(unconf), "html.parser")
    unconf_ai = unconf_soup.select_one("#ai-summary")
    assert unconf_ai.get("data-ai-status") == "unconfigured"
    assert "tone-gray" in unconf_ai["class"] and "tone-red" not in unconf_ai["class"]
    assert "待配置密钥" in unconf_ai.get_text() and "DEEPSEEK_API_KEY" in unconf_ai.get_text()
    assert not re.search(r"\b(?:None|undefined|null)\b", unconf_ai.get_text(" ", strip=True))

    # unavailable 状态：温和灰态占位卡
    unavail = deepcopy(unconf)
    unavail["ai_summary"].update({
        "status": "unavailable",
        "status_zh": "暂无总结",
        "trigger": "peak_hours",
        "trigger_zh": "高峰时段跳过",
    })
    unavail_soup = BeautifulSoup(render_dashboard_html(unavail), "html.parser")
    unavail_ai = unavail_soup.select_one("#ai-summary")
    assert unavail_ai.get("data-ai-status") == "unavailable"
    assert "tone-gray" in unavail_ai["class"]
    assert "高峰时段跳过" in unavail_ai.get_text()
    assert "工作日高峰时段" in unavail_ai.get_text()
    assert "低谷时段" in unavail_ai.get_text()
    assert "实质变化" in unavail_ai.get_text()
    assert not re.search(r"\b(?:None|undefined|null)\b", unavail_ai.get_text(" ", strip=True))


def test_dark_pool_module_facts_tags_and_dual_axis_chart(fixture_build):
    html = fixture_build.output.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")

    dp_sec = soup.select_one("section#dark-pool-dix")
    assert dp_sec is not None
    assert "不改动原五阶段传导链公式" in dp_sec.select_one(".module-subtitle").get_text()
    assert dp_sec.select_one(".grid.grid-2") is not None

    dix_card = dp_sec.select_one('[data-card-id="DIX"]')
    sm_card = dp_sec.select_one('[data-card-id="SM_GEX"]')
    assert dix_card is not None and sm_card is not None

    dix_facts = dix_card.select_one(".card-facts").get_text(" ", strip=True)
    for token in ("5 日均值", "20 日均值", "5 日变动", "同期标普"):
        assert token in dix_facts, dix_facts
    dix_badges = dix_card.select_one(".card-badges").get_text(" ", strip=True)
    assert any(label in dix_badges for label in ("暗池强承接", "中性承接", "承接偏弱", "承接疲弱"))

    sm_facts = sm_card.select_one(".card-facts").get_text(" ", strip=True)
    assert "5 日均值" in sm_facts
    assert re.search(r"(?:0 美元|[+-][\d,]+(?:\.\d{1,2})? (?:万亿美元|亿美元|万美元|美元))", sm_facts)
    assert "十亿美元" not in sm_facts
    sm_badges = sm_card.select_one(".card-badges").get_text(" ", strip=True)
    assert ("正 Gamma 抑波缓冲" in sm_badges) or ("负 Gamma 放大波动" in sm_badges)

    # 双 Y 轴图表容器与初始读数条
    assert dp_sec.select_one(".chart-grid.is-single") is not None
    insp = dp_sec.select_one('[data-inspector-for="dark-pool-dix-chart"]')
    assert insp is not None
    readout = insp.select_one(".inspector-readout").get_text(" ", strip=True)
    assert "DIX 暗池指数" in readout and "%" in readout
    assert "DIX 5 日均线" in readout
    assert "标普 500（SPX）" in readout and "点" in readout

    chart_spec = fixture_build.view_model["charts"]["dark-pool-dix-chart"]
    assert chart_spec["layout"]["yaxis2"]["fixedrange"] is True
    assert chart_spec["layout"]["yaxis2"]["side"] == "right"
    assert "__mfc_pin_marker_y2__" in html and "yaxis2.fixedrange" in html

    # 全页 DOM 零重复 [id]（含 ai-summary 与 24 模块）
    all_ids = [el["id"] for el in soup.find_all(id=True)]
    assert "ai-summary" in all_ids and "dark-pool-dix" in all_ids
    assert len(all_ids) == len(set(all_ids)), [x for x in all_ids if all_ids.count(x) > 1]


def test_close_gate_marks_daily_votes_and_stages_only(fixture_build):
    model = fixture_build.view_model
    modules = {m["id"]: m for m in model["modules"]}
    assert model["market_close_date"] == modules["recovery"]["market_close_date"] == "2026-12-04"
    cards = {c["id"]: c for m in model["modules"] for c in m["cards"]}
    assert cards["sector_correlation"]["lag_calendar_days"] == 1 and cards["sector_correlation"]["lagging_market_close"]
    assert cards["vix_inversion"]["lag_calendar_days"] == 0
    for id in ("LPI", "BTC_funding", "ETH_funding", "ndx_cover", "WRESBAL", "liquidity_calendar"):
        assert cards[id]["lag_calendar_days"] is None and not cards[id]["lagging_market_close"]
    signals = {s["id"]: s for stage in modules["fragility-chain"]["data"]["stages"]
               for s in stage["signals"] + stage["hard_triggers"]}
    assert signals["sectors"]["lagging_market_close"] and signals["sectors"]["lag_calendar_days"] == 1
    assert signals["effr_hard"]["lag_calendar_days"] == 0 and signals["discount"]["lag_calendar_days"] is None
    soup = BeautifulSoup(fixture_build.output.read_text(encoding="utf-8"), "html.parser")
    assert "前日读数·待补验" in soup.select_one(".stage-signals li:has(.micro-tag)").get_text()
    assert "XLRE" in soup.select_one('[data-card-id="sector_correlation"]').get_text()
    assert "Yahoo 次源同日补齐" in soup.select_one("#health-table").get_text()
    for id in modules["credit"]["data"]["effective_yield_ids"]:
        assert soup.select_one(f'#credit [data-card-id="{id}"] .explainer')
    cache = dict(model["ai_summary"], status="cached", snapshot_counts={"confirmed_stages": 5})
    mismatch = BeautifulSoup(render_dashboard_html({**model, "ai_summary": cache}), "html.parser")
    assert "传导链当前确认" in mismatch.select_one("#ai-summary > .snapshot-notice").get_text()


def test_fragility_chain_desktop_detail_panel_and_mobile_fallback(fixture_build):
    html = fixture_build.output.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")

    chain = soup.select_one("section#fragility-chain")
    assert chain is not None

    # 头部「展开全部明细」切换按钮与共享整行宽幅明细面板
    expand_btn = chain.select_one("#chain-expand-all.chain-toggle-btn.chain-desktop-only")
    assert expand_btn is not None
    assert expand_btn.get("aria-expanded") == "false"
    assert expand_btn.get("aria-controls") == "chain-detail-panel"
    assert "展开全部明细" in expand_btn.get_text(strip=True)

    panel = chain.select_one("#chain-detail-panel.chain-detail-panel.chain-desktop-only")
    assert panel is not None
    assert panel.has_attr("hidden")
    assert panel.get("data-panel-mode") == "closed"
    assert panel.select_one('[data-chain-action="expand-all"]') is not None
    assert panel.select_one('[data-chain-action="close"]') is not None

    # 上方 5 卡均含桌面端操作指示条与移动端/无 JS 降级 <details>
    cards = chain.select(".chain-steps .stage-card[data-stage-index]")
    assert [c.get("data-stage-index") for c in cards] == ["0", "1", "2", "3", "4"]
    expected_counts = [4, 4, 5, 4, 4]
    for card, cnt in zip(cards, expected_counts):
        cue = card.select_one(".stage-card-foot.chain-desktop-only [data-stage-cue]")
        assert cue is not None
        assert f"查看明细（{cnt} 项）" == cue.get_text(strip=True)
        assert card.select_one("details.stage-detail") is not None

    # 下方宽幅面板预渲染 5 个阶段分组及全部 21 项横排信号卡
    panes = panel.select(".chain-stage-group[data-chain-pane]")
    assert [p.get("data-chain-pane") for p in panes] == ["0", "1", "2", "3", "4"]
    assert [len(p.select(".chain-signal-card")) for p in panes] == expected_counts
    assert len(panel.select(".chain-signal-card")) == 21
    assert len(panes[2].select(".chain-signal-card.is-hard .micro-tag.is-hard")) == 2
    assert "前日读数·待补验" in panes[4].get_text()
    for sig_card in panel.select(".chain-signal-card"):
        assert sig_card.select_one(".chain-sig-name").get_text(strip=True)
        assert sig_card.select_one(".chain-sig-en").get_text(strip=True)
        assert sig_card.select_one(".chain-sig-badge").get_text(strip=True)
        assert sig_card.select_one(".chain-sig-reason").get_text(strip=True)
        assert "观测日" in sig_card.select_one(".chain-sig-meta").get_text(strip=True)

    # 全页 DOM id 唯一性校验包含新增控件
    all_ids = [el["id"] for el in soup.find_all(id=True)]
    assert "chain-expand-all" in all_ids and "chain-detail-panel" in all_ids
    assert len(all_ids) == len(set(all_ids)), [x for x in all_ids if all_ids.count(x) > 1]

    # 宽幅明细面板同样对异常输入执行 XSS 转义
    payload = '</script><img src=x onerror="alert(1)">'
    mutated = deepcopy(fixture_build.view_model)
    fc_mod = next(m for m in mutated["modules"] if m["id"] == "fragility-chain")
    fc_mod["data"]["stages"][1]["signals"][0]["reason"] = f"测试条件 {payload}"
    xss_html = render_dashboard_html(mutated)
    assert "<img" not in xss_html and payload not in xss_html


def test_yield_curve_three_layer_ui_normal_and_triggered_states(fixture_build, tmp_path):
    from dataclasses import replace
    from datetime import timedelta
    from mfc.models import SeriesPoint, TimeSeries

    # 1. 常态（fixture 默认 T10Y2Y 为正斜率正常）：总览零 DOM、L1 浅灰监测条、L2 T10Y2Y CONTEXT 卡片 + 正斜率微胶囊
    normal_html = fixture_build.output.read_text(encoding="utf-8")
    normal_soup = BeautifulSoup(normal_html, "html.parser")
    assert fixture_build.view_model["yield_curve_alert"]["status"] == "normal"
    assert fixture_build.view_model["yield_curve_alert"]["show_overview_banner"] is False
    assert normal_soup.select_one("#yield-curve-overview-banner") is None
    assert normal_soup.select_one('[data-yc-surface="overview"]') is None

    backdrop = normal_soup.select_one("section.zone#backdrop > aside#yield-curve-backdrop")
    assert backdrop is not None
    assert "is-calm" in (backdrop.get("class") or [])
    assert backdrop.get("data-yc-status") == "normal"
    # 位于 #lpi 下方、#tail-returns 上方
    backdrop_children = [el.get("id") for el in normal_soup.select_one("section.zone#backdrop").find_all(recursive=False) if el.get("id")]
    assert backdrop_children.index("yield-curve-backdrop") == backdrop_children.index("lpi") + 1
    assert backdrop_children.index("tail-returns") == backdrop_children.index("yield-curve-backdrop") + 1
    backdrop_text = backdrop.get_text(" ", strip=True)
    assert "2Y-10Y 收益率曲线背景监测" in backdrop_text
    assert "2Y–10Y Yield Curve" in backdrop_text
    assert "正斜率正常" in backdrop_text
    assert "10Y-3M" in backdrop_text
    assert backdrop.select_one('a.yc-jump-link[href="#rates"]') is not None

    t10y2y = normal_soup.select_one('#rates [data-card-id="T10Y2Y"]')
    assert t10y2y is not None
    assert t10y2y.get("data-state") == "context"
    assert t10y2y.select_one(".badge").get_text(strip=True) == "背景"
    assert "正斜率正常" in t10y2y.select_one(".card-badges").get_text(" ", strip=True)
    assert "正斜率" in t10y2y.select_one('[data-line="current"] .exp-text').get_text(" ", strip=True)
    assert "倒挂" in t10y2y.select_one('[data-line="what"] .exp-text').get_text(" ", strip=True)

    # 2. rate-spreads 图表常态下必含 0 bp 水平虚线与标注，全正值不含 0 以下淡红带
    normal_chart = fixture_build.view_model["charts"]["rate-spreads"]
    normal_shapes = normal_chart["layout"]["shapes"]
    zero_lines = [s for s in normal_shapes if s.get("type") == "line" and s.get("y0") == 0 and s.get("y1") == 0]
    assert len(zero_lines) == 1 and zero_lines[0]["line"]["dash"] == "dash"
    assert any("0 bp 倒挂线" in a.get("text", "") for a in normal_chart["layout"]["annotations"])
    assert normal_chart["layout"]["yaxis"]["rangemode"] == "tozero"
    assert normal_chart["layout"]["yaxis"]["zeroline"] is False

    # 3. 触发态三连测（near_inversion / post_inversion_watch / inverted）均亮总览横幅且三层同步联动
    cases = [
        (
            "near_inversion", "yellow", "贴近倒挂",
            {"status": "near_inversion", "status_label_zh": "贴近倒挂", "tone": "yellow",
             "show_overview_banner": True, "spread_bp": 8.0, "as_of": "2026-12-07",
             "is_stale": False, "near_threshold_bp": 15.0, "consecutive_inverted_days": 0,
             "days_since_uninversion": None, "last_inversion_duration_days": 0,
             "t10y3m_bp": 12.0, "t10y3m_confirm_label_zh": "10Y-3M 同步保持正斜率",
             "detail_zh": "10 年期与 2 年期美债利差不足 15 bp，尚未倒挂。", "anchor_href": "#rates"},
            ("贴近倒挂", "不足 15 bp"),
        ),
        (
            "post_inversion_watch", "orange", "刚解倒挂观察期",
            {"status": "post_inversion_watch", "status_label_zh": "刚解倒挂观察期", "tone": "orange",
             "show_overview_banner": True, "spread_bp": 9.0, "as_of": "2026-12-07",
             "is_stale": False, "post_inversion_window_days": 60, "consecutive_inverted_days": 0,
             "days_since_uninversion": 12, "last_inversion_duration_days": 28,
             "t10y3m_bp": 6.0, "t10y3m_confirm_label_zh": "10Y-3M 同步保持正斜率",
             "detail_zh": "上一轮倒挂持续 28 个交易日，解倒挂后已过 12 个交易日。历史上，经济与市场下行压力常在解倒挂后的牛陡阶段滞后显现。",
             "anchor_href": "#rates"},
            ("刚解倒挂观察期", "牛陡", "12", "28"),
        ),
        (
            "inverted", "red", "倒挂中",
            {"status": "inverted", "status_label_zh": "倒挂中", "tone": "red",
             "show_overview_banner": True, "spread_bp": -22.0, "as_of": "2026-12-07",
             "is_stale": False, "consecutive_inverted_days": 24, "trough_bp": -31.0,
             "trough_date": "2026-11-20", "days_since_uninversion": None, "last_inversion_duration_days": 0,
             "t10y3m_bp": -15.0, "t10y3m_confirm_label_zh": "10Y-3M 同步倒挂互证",
             "detail_zh": "10 年期美债收益率已连续 24 个交易日低于 2 年期，本轮利差最低为 -31 bp（2026-11-20）。",
             "anchor_href": "#rates"},
            ("倒挂中", "24", "-31 bp", "同步倒挂互证"),
        ),
    ]
    for status, tone, label, alert_payload, tokens in cases:
        mutated = deepcopy(fixture_build.view_model)
        mutated["yield_curve_alert"] = alert_payload
        soup = BeautifulSoup(render_dashboard_html(mutated), "html.parser")

        # 总览横幅位于 ai-summary 下方、key-takeaway 上方，不干扰 <section> 列表与 26 模块目录
        overview = soup.select_one("section.zone#overview")
        assert [el.get("id") for el in overview.find_all("section", recursive=False)][:2] == ["ai-summary", "key-takeaway"]
        direct_ids = [el.get("id") for el in overview.find_all(recursive=False) if el.get("id")]
        assert direct_ids.index("yield-curve-overview-banner") == direct_ids.index("ai-summary") + 1
        assert direct_ids.index("key-takeaway") == direct_ids.index("yield-curve-overview-banner") + 1
        assert len(soup.select("#toc-drawer [data-toc-module-link]")) == 26

        banner = soup.select_one("#yield-curve-overview-banner")
        assert banner is not None and f"tone-{tone}" in (banner.get("class") or [])
        assert banner.get("data-yc-status") == status
        assert label in banner.get_text(" ", strip=True)
        assert banner.select_one('a.yc-jump-link[href="#rates"]') is not None

        bd = soup.select_one("#yield-curve-backdrop")
        assert bd is not None and "is-alert" in (bd.get("class") or []) and f"tone-{tone}" in (bd.get("class") or [])
        bd_txt = bd.get_text(" ", strip=True)
        for token in tokens:
            assert token in bd_txt, (status, token, bd_txt)

        card = soup.select_one('#rates [data-card-id="T10Y2Y"]')
        assert card.get("data-state") == "context"
        assert card.select_one(".badge").get_text(strip=True) == "背景"
        assert label in card.select_one(".card-badges").get_text(" ", strip=True)
        card_txt = card.get_text(" ", strip=True)
        assert not re.search(r"\b(?:NaN|undefined|null)\b", card_txt)

    # 4. unavailable / stale 状态：总览无横幅、L1 低调灰态提示
    stale_model = deepcopy(fixture_build.view_model)
    stale_model["yield_curve_alert"] = {
        "status": "unavailable", "status_label_zh": "数据不可用", "tone": "gray",
        "show_overview_banner": False, "spread_bp": -12.0, "as_of": "2026-11-01",
        "is_stale": True, "t10y3m_bp": None, "t10y3m_confirm_label_zh": "10Y-3M 暂缺",
        "detail_zh": "最新利差已过期，暂停判断。", "anchor_href": "#rates",
    }
    stale_soup = BeautifulSoup(render_dashboard_html(stale_model), "html.parser")
    assert stale_soup.select_one("#yield-curve-overview-banner") is None
    stale_bd = stale_soup.select_one("#yield-curve-backdrop")
    assert stale_bd is not None and "is-calm" in (stale_bd.get("class") or [])
    assert "数据不可用" in stale_bd.get_text(" ", strip=True)
    assert "鲜度门槛" in stale_soup.select_one('#rates [data-card-id="T10Y2Y"] [data-line="current"]').get_text(" ", strip=True)

    # 5. XSS 与危险 href 防护
    xss_model = deepcopy(fixture_build.view_model)
    bad = '</script><img src=x onerror="alert(1)">'
    xss_model["yield_curve_alert"] = {
        **cases[2][3],
        "detail_zh": f"说明 {bad}",
        "t10y3m_confirm_label_zh": f"互证 {bad}",
        "anchor_href": "javascript:alert(1)",
    }
    xss_html = render_dashboard_html(xss_model)
    assert "<img" not in xss_html and bad not in xss_html
    xss_soup = BeautifulSoup(xss_html, "html.parser")
    assert all("javascript:" not in (a.get("href") or "").lower() for a in xss_soup.select("a[href]"))
    assert xss_soup.select_one('#yield-curve-overview-banner a.yc-jump-link')["href"] == "#rates"
    assert xss_soup.select_one('#yield-curve-backdrop a.yc-jump-link')["href"] == "#rates"

    # 6. 端到端倒挂构建：rate-spreads 图表含 0 bp 虚线与 0 以下淡红背景带
    stamp = datetime(2026, 12, 7, 2, tzinfo=UTC)
    inv_inputs = build_fixture_inputs(stamp.date())
    days = [stamp.date() - timedelta(days=i) for i in range(60) if (stamp.date() - timedelta(days=i)).weekday() < 5][:25]
    inv_points = tuple(SeriesPoint(d, -18.0 - (idx % 5), stamp) for idx, d in enumerate(reversed(days)))
    inv_inputs = replace(inv_inputs, fred={
        **inv_inputs.fred,
        "T10Y2Y": TimeSeries("T10Y2Y", inv_points, "bp", "Daily", "FRED", 5),
    })
    inv_build = run_build(tmp_path / "inv.html", tmp_path / "inv_data", fixture=True, save_state=False,
                          as_of=stamp.date(), inputs=inv_inputs)
    inv_chart = inv_build.view_model["charts"]["rate-spreads"]
    inv_shapes = inv_chart["layout"]["shapes"]
    assert any(s.get("type") == "line" and s.get("y0") == 0 and s.get("y1") == 0 for s in inv_shapes)
    red_bands = [s for s in inv_shapes if s.get("type") == "rect" and s.get("y1") == 0 and s.get("y0", 0) < 0]
    assert len(red_bands) == 1 and red_bands[0]["layer"] == "below"


def test_chart_adaptive_meta_dual_axis_rebase_views_and_windows(fixture_build):
    html = fixture_build.output.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    charts = fixture_build.view_model["charts"]

    # 1. 全站 44 张图均输出合法 mfc_meta.y_mode 与升级后的桌面高度
    valid_modes = {"adaptive", "tozero_adaptive", "fixed_score", "keep"}
    funding_ids = {"funding-price-chart", "funding-reserves-chart", "funding-tga-chart"}
    assert len(charts) == 44
    for cid, spec in charts.items():
        meta = spec.get("mfc_meta")
        assert isinstance(meta, dict) and meta.get("y_mode") in valid_modes, (cid, meta)
        if cid in funding_ids:
            assert spec["layout"]["height"] >= 280, cid
            assert meta.get("shared_range_group") == "funding", cid
            assert not meta.get("time_windows"), cid
        elif cid == "cftc-heat":
            assert spec["layout"]["height"] >= 240, cid
        else:
            assert spec["layout"]["height"] >= 310, cid

    # 2. 分类策略核对
    expected_modes = {
        "funding-price-chart": "adaptive",
        "funding-reserves-chart": "adaptive",
        "funding-tga-chart": "adaptive",
        "net-liquidity-history": "adaptive",
        "bank-holdings": "adaptive",
        "financial-conditions": "adaptive",
        "credit-oas": "adaptive",
        "credit-spreads": "adaptive",
        "credit-effective-yields": "adaptive",
        "locus-volume": "adaptive",
        "locus-spreads": "adaptive",
        "repo-tail-history": "adaptive",
        "rate-spreads": "adaptive",
        "spy-concentration-history": "adaptive",
        "dark-pool-dix-chart": "adaptive",
        "tape-relatives": "adaptive",
        "ai-relatives": "adaptive",
        "ai-capex-sensitivity-relative": "adaptive",
        "corporate-private-credit-relative": "adaptive",
        "backstop-history": "tozero_adaptive",
        "repo-acceptance": "tozero_adaptive",
        "liquidity-contributions": "tozero_adaptive",
        "fsi-history": "fixed_score",
        "lpi-history": "fixed_score",
        "lpi-factors": "fixed_score",
        "reserves-gdp-history": "fixed_score",
        "ai-stress-breadth": "fixed_score",
        "cftc-heat": "fixed_score",
        "gex-spy": "keep",
        "gex-qqq": "keep",
        "vix-curve": "keep",
        "sector-correlation": "keep",
        "liquidity-calendar-chart": "keep",
        "crypto-history": "keep",
        "corporate-private-credit-counts": "keep",
        "ai-capex-sensitivity-counts": "keep",
    }
    for cid, mode in expected_modes.items():
        assert charts[cid]["mfc_meta"]["y_mode"] == mode, cid

    for floor_id in ("funding-reserves-chart", "funding-tga-chart", "net-liquidity-history",
                     "bank-holdings", "credit-oas", "credit-effective-yields",
                     "locus-volume", "backstop-history", "repo-acceptance"):
        assert charts[floor_id]["mfc_meta"].get("y_floor") == 0, floor_id

    assert charts["funding-reserves-chart"]["mfc_meta"].get("near_refs")
    assert charts["funding-tga-chart"]["mfc_meta"].get("near_refs")
    assert charts["rate-spreads"]["mfc_meta"].get("near_refs")

    # 3. 4 张相对强弱图窗口首日 = 100 动态重基准与读数格式
    for cid in ("tape-relatives", "ai-relatives", "ai-capex-sensitivity-relative",
                "corporate-private-credit-relative"):
        spec = charts[cid]
        assert spec["mfc_meta"].get("rebase", {}).get("base") == 100.0, cid
        assert spec["layout"]["yaxis"]["title"]["text"] == "指数（窗口首日=100）", cid
        assert any(s.get("type") == "line" and s.get("y0") == 100 and s.get("y1") == 100
                   for s in spec["layout"]["shapes"]), cid
        start_day = spec["layout"]["xaxis"]["range"][0][:10]
        for tr in spec["data"]:
            first_in_win = next(
                (yv for xv, yv in zip(tr["x"], tr["y"]) if str(xv)[:10] >= start_day),
                None,
            )
            assert first_in_win is not None and abs(first_in_win - 100.0) < 1e-6, (cid, tr["name"], first_in_win)
        insp = soup.select_one(f'[data-inspector-for="{cid}"]')
        assert insp is not None
        assert "点（" in insp.get_text(" ", strip=True) and "%" in insp.get_text(" ", strip=True), cid
        assert insp.select_one(".inspector-note") is None, cid

    # 4. 双 Y 轴图表：spy-concentration-history、credit-spreads、dark-pool-dix-chart
    for cid in ("spy-concentration-history", "credit-spreads", "dark-pool-dix-chart"):
        spec = charts[cid]
        y2 = spec["layout"].get("yaxis2")
        assert isinstance(y2, dict), cid
        assert y2["side"] == "right" and y2["overlaying"] == "y" and y2["fixedrange"] is True, cid
        assert spec["layout"]["margin"]["r"] >= 66, cid

    cs_traces = {tr["name"]: tr.get("yaxis", "y") for tr in charts["credit-spreads"]["data"]}
    assert cs_traces == {
        "金融商业票据减国库券": "y",
        "国库券减隔夜融资": "y",
        "高收益减投资级": "y2",
        "CCC 级减 BB 级": "y2",
    }
    spy_traces = {tr["name"]: tr.get("yaxis", "y") for tr in charts["spy-concentration-history"]["data"]}
    assert spy_traces == {"前 5 大权重": "y", "前 10 大权重": "y2"}

    # 5. 5 张视图胶囊图元数据、默认 legendonly 状态与 DOM 渲染
    view_expectations = {
        "credit-oas": ("focus", 2, {"CCC 级及以下"}),
        "credit-effective-yields": ("focus", 2, {"CCC 及以下"}),
        "locus-volume": ("secured", 3, {"隔夜银行融资成交量", "有效联邦基金成交量"}),
        "locus-spreads": ("all", 3, set()),
        "backstop-history": ("all", 3, set()),
    }
    for cid, (default_view, btn_count, hidden_names) in view_expectations.items():
        spec = charts[cid]
        assert spec["mfc_meta"]["default_view"] == default_view, cid
        assert len(spec["mfc_meta"]["views"]) == btn_count, cid
        hidden_actual = {tr["name"] for tr in spec["data"] if tr.get("visible") == "legendonly"}
        assert hidden_actual == hidden_names, (cid, hidden_actual)
        assert not any(tr.get("visible") is False for tr in spec["data"]), cid
        view_btns = soup.select(f'[data-chart-controls="{cid}"] [data-chart-view]')
        assert len(view_btns) == btn_count, cid
        pressed = [b["data-chart-view"] for b in view_btns if b.get("aria-pressed") == "true"]
        assert pressed == [default_view], (cid, pressed)

    # 6. 单图时间窗胶囊：历史长序列图有按钮，非历史结构图不渲染
    for cid in ("net-liquidity-history", "bank-holdings", "financial-conditions",
                "credit-oas", "locus-volume", "tape-relatives", "fsi-history", "dark-pool-dix-chart"):
        win_btns = soup.select(f'[data-chart-controls="{cid}"] [data-chart-window]')
        assert len(win_btns) >= 2, cid
        assert any(b["data-chart-window"] == "ALL" for b in win_btns), cid
    for cid in ("gex-spy", "gex-qqq", "vix-curve", "cftc-heat",
                "sector-correlation", "liquidity-calendar-chart", "crypto-history",
                "funding-price-chart", "funding-reserves-chart", "funding-tga-chart"):
        assert not soup.select(f'[data-chart-controls="{cid}"] [data-chart-window]'), cid

    # 7. 中文金融单位零回退（页面可见文本、图表 JSON 与前端 JS 不含直译词）
    from json import dumps as json_dumps
    from mfc.render.assets import JS as RENDER_JS
    for tag in soup(("script", "style")):
        tag.decompose()
    visible_text = soup.get_text(" ", strip=True)
    charts_json = json_dumps(charts, ensure_ascii=False)
    for forbidden in ("十亿美元", "百万美元", "十亿/周", "（十亿）"):
        assert forbidden not in visible_text, f"可见文本残留禁用单位: {forbidden}"
        assert forbidden not in charts_json, f"图表 JSON 残留禁用单位: {forbidden}"
        assert forbidden not in RENDER_JS, f"前端 JS 残留禁用单位: {forbidden}"


