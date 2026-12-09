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
    assert len(charts) == 38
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


def test_all_modules_cards_charts_and_permanent_two_line_explainers(fixture_build):
    html = fixture_build.output.read_text(encoding="utf-8")
    model = fixture_build.view_model
    soup = BeautifulSoup(html, "html.parser")

    # 顶部导航 7 章节全部锚点有效
    nav_links = soup.select(".site-header .nav a[href^='#']")
    assert len(nav_links) == 7
    for link in nav_links:
        target_id = link["href"].lstrip("#")
        assert soup.find(id=target_id) is not None, target_id

    # 21 个模块全部渲染
    expected_modules = [m["id"] for m in model["modules"]]
    assert len(expected_modules) == 21
    for mid in expected_modules:
        assert soup.find("section", id=mid) is not None, f"missing module {mid}"

    # 109 张卡片全部渲染且每张均带有不可折叠常驻 2 行白话
    expected_cards = [c["id"] for m in model["modules"] for c in m["cards"]]
    rendered_cards = soup.select(".metric-card")
    assert len(rendered_cards) == len(expected_cards) == 109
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

    # 38 张图表容器完整对齐
    chart_els = soup.select("[data-chart-id]")
    assert {el["data-chart-id"] for el in chart_els} == set(model["charts"].keys())

    # 五阶段传导链 5 张步骤卡含白话与可展开明细
    stages = soup.select(".chain-steps .stage-card")
    assert len(stages) == 5
    for st in stages:
        assert st.select_one('.explainer p[data-line="what"]') is not None
        assert st.select_one('.explainer p[data-line="current"]') is not None
        assert st.select_one("details.stage-detail") is not None

    # 三腿因果链与 3M/6M/1Y/3Y 切换按钮
    assert len(soup.select("#funding-pressure .tx-node")) == 3
    range_btns = soup.select("#funding-pressure [data-range]")
    assert [btn["data-range"] for btn in range_btns] == ["3M", "6M", "1Y", "3Y"]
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

    # 全部 7 个章节与 21 个模块均有英文副标且前端完整渲染
    assert len(model["sections"]) == 7
    for sec in model["sections"]:
        assert sec.get("title_en"), sec["id"]
        zone = soup.select_one(f'section.zone#{sec["id"]} .zone-en')
        assert zone is not None and zone.get_text(strip=True) == sec["title_en"]

    for mod in model["modules"]:
        assert mod.get("title_en"), mod["id"]
        panel_id = "liquidity-calendar-panel" if mod["id"] == "liquidity-calendar" else mod["id"]
        mod_en = soup.select_one(f"section.module#{panel_id} .module-en")
        assert mod_en is not None and mod_en.get_text(strip=True) == mod["title_en"]

    # 109 张卡片均含 name_en 与精致英文副标，底部 2 行白话保持纯中文流畅表达
    for mod in model["modules"]:
        for card in mod["cards"]:
            assert card.get("name_en"), card["id"]
    card_els = soup.select(".metric-card")
    assert len(card_els) == 109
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

    # 全部 38 张非空图表均带预填充读数条、◀/▶/最新步进按钮及键盘聚焦支持
    inspectors = soup.select(".chart-inspector")
    assert len(inspectors) == 38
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

    # 全部 38 张图表强制锁定 dragmode=False / fixedrange=True / autosize=False
    charts = model["charts"]
    assert len(charts) == 38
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

    # 全页 DOM 零重复 id，且 liquidity-calendar 章节与面板 ID 分离
    all_ids = [el["id"] for el in soup.find_all(id=True)]
    assert len(all_ids) == len(set(all_ids)), [x for x in all_ids if all_ids.count(x) > 1]
    assert soup.select_one("section.zone#liquidity-calendar") is not None
    assert soup.select_one("section.module#liquidity-calendar-panel") is not None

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

    # 演练模式 ready 状态：位于 #overview 首位（紧接 #key-takeaway 之前），且不破坏 21 模块计数
    overview = soup.select_one("section.zone#overview")
    overview_sections = [el.get("id") for el in overview.find_all("section", recursive=False)]
    assert overview_sections[0] == "ai-summary"
    assert overview_sections[1] == "key-takeaway"

    ai_el = soup.select_one("section#ai-summary")
    assert ai_el is not None
    assert ai_el.get("data-ai-status") == "ready"
    assert "AI 每日白话总结" in ai_el.get_text()
    assert "DeepSeek Reasoner Daily Brief" in ai_el.get_text()
    assert "局部偏紧" in ai_el.select_one(".ai-badges").get_text()
    assert "离线演练" in ai_el.select_one(".ai-badges").get_text()
    assert re.search(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2} 北京时间", ai_el.select_one(".ai-meta").get_text())
    assert ai_el.select_one('[data-ai-part="headline"] .ai-headline-text').get_text(strip=True)
    assert len(ai_el.select('[data-ai-part="key-changes"] .ai-changes-list li')) >= 2
    assert ai_el.select_one('[data-ai-part="upcoming-risks"] .ai-risks-text').get_text(strip=True)
    assert len(ai_el.select('[data-ai-part="watch-checklist"] .ai-check-list li')) >= 2
    assert "不构成投资建议" in ai_el.select_one(".ai-foot").get_text()

    # cached + stale_report + 私有字段隔离 + XSS 转义
    mutated = deepcopy(fixture_build.view_model)
    payload = '</script><img src=x onerror="alert(1)">'
    mutated["ai_summary"].update({
        "status": "cached",
        "status_zh": "沿用缓存",
        "trigger": "alert_upgrade",
        "trigger_zh": "告警升级加更",
        "stale_report": True,
        "off_peak": True,
        "headline": f"资金面观察 {payload}",
        "reasoning_content": "INTERNAL_CHAIN_OF_THOUGHT_SECRET",
        "api_key": "sk-secret-key-should-never-render",
    })
    cached_html = render_dashboard_html(mutated)
    cached_soup = BeautifulSoup(cached_html, "html.parser")
    cached_ai = cached_soup.select_one("#ai-summary")
    assert cached_ai.get("data-ai-status") == "cached"
    badges_txt = cached_ai.select_one(".ai-badges").get_text(" ", strip=True)
    assert "沿用缓存" in badges_txt and "报告已超 36 小时" in badges_txt and "告警升级加更" in badges_txt
    assert "低谷时段生成" in cached_ai.select_one(".ai-meta").get_text()
    assert "<img" not in cached_html and payload not in cached_html
    cached_visible = cached_ai.get_text(" ", strip=True)
    assert "INTERNAL_CHAIN_OF_THOUGHT_SECRET" not in cached_visible
    assert "sk-secret-key-should-never-render" not in cached_visible

    # unconfigured 状态：温和待配置密钥占位卡，无红框
    unconf = deepcopy(fixture_build.view_model)
    unconf["ai_summary"] = {
        **unconf["ai_summary"],
        "status": "unconfigured",
        "status_zh": "待配置密钥",
        "trigger": "no_api_key",
        "trigger_zh": "未配置总结服务",
        "headline": None,
        "key_changes": [],
        "upcoming_risks": None,
        "watch_checklist": [],
    }
    unconf_soup = BeautifulSoup(render_dashboard_html(unconf), "html.parser")
    unconf_ai = unconf_soup.select_one("#ai-summary")
    assert unconf_ai.get("data-ai-status") == "unconfigured"
    assert "tone-gray" in unconf_ai["class"] and "tone-red" not in unconf_ai["class"]
    assert "待配置密钥" in unconf_ai.get_text() and "DEEPSEEK_API_KEY" in unconf_ai.get_text()

    # unavailable 状态：温和灰态占位卡
    unavail = deepcopy(unconf)
    unavail["ai_summary"].update({
        "status": "unavailable",
        "status_zh": "暂无总结",
        "trigger": "peak_hours",
        "trigger_zh": "等待低谷时段",
    })
    unavail_soup = BeautifulSoup(render_dashboard_html(unavail), "html.parser")
    unavail_ai = unavail_soup.select_one("#ai-summary")
    assert unavail_ai.get("data-ai-status") == "unavailable"
    assert "tone-gray" in unavail_ai["class"]
    assert "等待低谷时段" in unavail_ai.get_text()
    assert "低谷半价窗口" in unavail_ai.get_text()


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
    assert "5 日均值" in sm_facts and "十亿美元" in sm_facts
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

    # 全页 DOM 零重复 [id]（含 ai-summary 与 21 模块）
    all_ids = [el["id"] for el in soup.find_all(id=True)]
    assert "ai-summary" in all_ids and "dark-pool-dix" in all_ids
    assert len(all_ids) == len(set(all_ids)), [x for x in all_ids if all_ids.count(x) > 1]
