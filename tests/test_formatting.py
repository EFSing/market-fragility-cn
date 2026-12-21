"""中文金融四档美元金额格式化、JS 同构与全站零直译残留测试。"""
from datetime import UTC, datetime
from json import dumps
import math
import re
import subprocess

from bs4 import BeautifulSoup
import pytest

from mfc.ai_summary import SYSTEM_PROMPT, build_summary_snapshot
from mfc.content.explainers import format_value
from mfc.content.formatting import format_bn_usd_cn, format_usd_cn
from mfc.pipeline import build_fixture_inputs, run_build
from mfc.render.assets import JS
from mfc.render.html import _card_facts, _fmt_amount_usd, _fmt_inspector_num

FORBIDDEN_DISPLAY_TOKENS = ("十亿美元", "百万美元", "十亿/周", "（十亿）")


@pytest.mark.parametrize("amount,signed,suffix,expected", [
    (None, False, "", "—"),
    (float("nan"), False, "", "—"),
    (float("inf"), False, "", "—"),
    (float("-inf"), False, "", "—"),
    (True, False, "", "—"),
    (0, False, "", "0 美元"),
    (0, True, "", "0 美元"),
    (-0.0, True, "/周", "0 美元/周"),
    (-0.0001, False, "", "0 美元"),
    (-0.0001, True, "/周", "0 美元/周"),
    (320, False, "", "320 美元"),
    (8500, False, "", "8,500 美元"),
    (8500, True, "", "+8,500 美元"),
    (-8500, False, "", "-8,500 美元"),
    (9999.6, False, "", "1 万美元"),
    (-9999.6, False, "", "-1 万美元"),
    (120000, False, "", "12 万美元"),
    (568000, False, "", "56.8 万美元"),
    (5200000, False, "", "520 万美元"),
    (43200000, False, "", "4,320 万美元"),
    (99999600, False, "", "1 亿美元"),
    (999600, False, "", "100 万美元"),
    (456000000, False, "", "4.56 亿美元"),
    (1002000000, False, "", "10.02 亿美元"),
    (1230000000, True, "", "+12.3 亿美元"),
    (-1230000000, True, "/周", "-12.3 亿美元/周"),
    (1500000000, False, "", "15 亿美元"),
    (9999600000, False, "", "100 亿美元"),
    (66900000000, False, "", "669 亿美元"),
    (66930000000, False, "", "669.3 亿美元"),
    (123450000000, False, "", "1,234.5 亿美元"),
    (-45600000000, False, "", "-456 亿美元"),
    (999996000000, False, "", "1.00 万亿美元"),
    (-999996000000, False, "", "-1.00 万亿美元"),
    (2940000000000, False, "", "2.94 万亿美元"),
    (5850000000000, False, "", "5.85 万亿美元"),
    (12345670000000000, False, "", "12,345.67 万亿美元"),
])
def test_format_usd_cn_all_tiers_and_boundaries(amount, signed, suffix, expected):
    assert format_usd_cn(amount, signed=signed, suffix=suffix) == expected
    if amount is not None and not isinstance(amount, bool) and math.isfinite(amount):
        assert format_bn_usd_cn(amount / 1e9, signed=signed, suffix=suffix) == expected


def test_format_value_and_cftc_contract_unit():
    assert format_value(66.9, "十亿美元") == "669 亿美元"
    assert format_value(1.002, "十亿美元") == "10.02 亿美元"
    assert format_value(2.94, "万亿美元") == "2.94 万亿美元"
    assert format_value(0.85, "万亿美元") == "8,500 亿美元"
    assert format_value(43.2, "百万美元") == "4,320 万美元"
    assert format_value(123_460_000, "美元／1% 价格变动") == "1.23 亿美元"
    assert format_value(43_200_000, "美元／1% 价格变动") == "4,320 万美元"
    assert format_value(123456, "张") == "123,456 张"
    assert _fmt_amount_usd(66.9e9) == "669 亿美元"
    assert _fmt_amount_usd(500e6) == "5 亿美元"
    assert _fmt_amount_usd(8500) == "8,500 美元"
    assert _fmt_inspector_num(2.94, "万亿美元") == "2.94 万亿美元"
    assert _fmt_inspector_num(8500, "亿美元") == "8,500 亿美元"
    assert _fmt_inspector_num(10200, "亿美元") == "1.02 万亿美元"
    assert _fmt_inspector_num(0.432, "亿美元") == "4,320 万美元"
    assert _fmt_inspector_num(-0.0000000001, "亿美元") == "0 美元"


def test_card_facts_weekly_change_formats_usd_units():
    card = {"id": "WRESBAL", "unit": "十亿美元", "details": {"weekly_change": -12.3}}
    facts = _card_facts(card)
    assert "一周变动 -123 亿美元" in facts
    assert all("十亿美元" not in item for item in facts)


def test_js_format_number_matches_python_inspector():
    match = re.search(
        r"(  const USD_UNIT_SCALES = \{[\s\S]*?  const formatNumber = \(val, unit\) => \{[\s\S]*?\n  \};)",
        JS,
    )
    assert match is not None
    cases = [
        (0, "美元"),
        (-0.0001, "美元"),
        (8500, "美元"),
        (9999.6, "美元"),
        (56.8, "万美元"),
        (4320, "万美元"),
        (9999.96, "万美元"),
        (0.432, "亿美元"),
        (1.2346, "亿美元"),
        (10.02, "亿美元"),
        (669.0, "亿美元"),
        (669.3, "亿美元"),
        (9999.96, "亿美元"),
        (-456.0, "亿美元"),
        (0.85, "万亿美元"),
        (2.94, "万亿美元"),
        (5.85, "万亿美元"),
        (123456, "张"),
    ]
    script = (
        f"{match.group(1)}\n"
        f"const cases = {dumps(cases, ensure_ascii=False)};\n"
        "console.log(JSON.stringify(cases.map(([v, u]) => formatNumber(v, u))));\n"
    )
    proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
    import json
    js_results = json.loads(proc.stdout)
    py_results = [_fmt_inspector_num(v, u) for v, u in cases]
    assert js_results == py_results


def test_rendered_html_charts_and_ai_snapshot_have_zero_literal_usd_units(tmp_path):
    stamp = datetime(2026, 12, 7, 2, tzinfo=UTC)
    inputs = build_fixture_inputs(stamp.date())
    build = run_build(tmp_path / "index.html", tmp_path / "data", fixture=True, save_state=False,
                      as_of=stamp.date(), inputs=inputs)
    html = build.output.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(("script", "style")):
        tag.decompose()
    visible_text = soup.get_text(" ", strip=True)
    for token in FORBIDDEN_DISPLAY_TOKENS:
        assert token not in visible_text, f"页面可见文本残留 {token}"

    charts_json = dumps(build.view_model["charts"], ensure_ascii=False)
    for token in FORBIDDEN_DISPLAY_TOKENS:
        assert token not in charts_json, f"图表 JSON 残留 {token}"

    snapshot = build_summary_snapshot(build.view_model)
    snapshot_json = dumps(snapshot, ensure_ascii=False)
    for token in FORBIDDEN_DISPLAY_TOKENS:
        assert token not in snapshot_json, f"AI 快照 JSON 残留 {token}"

    for token in FORBIDDEN_DISPLAY_TOKENS:
        assert token not in JS, f"前端 JS 残留 {token}"

    # 图表单位核对
    expected_units = {
        "funding-reserves-chart": "万亿美元",
        "funding-tga-chart": "亿美元",
        "repo-acceptance": "亿美元",
        "locus-volume": "亿美元",
        "backstop-history": "亿美元",
        "net-liquidity-history": "万亿美元",
        "liquidity-contributions": "亿美元",
        "rmp-history": "亿美元",
        "bank-holdings": "万亿美元",
        "gex-spy": "亿美元",
        "gex-qqq": "亿美元",
    }
    for cid, expected_unit in expected_units.items():
        chart = build.view_model["charts"][cid]
        assert chart["layout"]["yaxis"]["title"]["text"] == expected_unit, cid
        for trace in chart["data"]:
            assert trace["meta"]["unit"] == expected_unit, (cid, trace["name"])

    tga_notes = [note["text"] for note in build.view_model["charts"]["funding-tga-chart"]["layout"]["annotations"]]
    assert tga_notes == ["9,000 亿美元", "1.00 万亿美元"]

    # SYSTEM_PROMPT 必须原字包含定稿措辞
    assert (
        "所有美元金额必须严格使用地道中文金融单位（万亿美元、亿美元、万美元、美元，"
        "例如「2.94 万亿美元」「669 亿美元」「10.02 亿美元」「4,320 万美元」），"
        "严禁出现「十亿美元」「百万美元」「$B」「$M」等英文直译或中英夹杂写法。"
    ) in SYSTEM_PROMPT
