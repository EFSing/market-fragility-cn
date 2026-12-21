from dataclasses import replace
from datetime import date, timedelta
from json import dumps, loads
from pathlib import Path
from types import SimpleNamespace
import re

import pytest

from mfc.ai_summary import PUBLIC_FIELDS, build_summary_snapshot, valid_public_ai_summary
from mfc.health import HealthRegistry, result
from mfc.models import SourceStatus
from mfc.pipeline import build_fixture_inputs, collect_live_inputs, run_build
from mfc.render import render_dashboard_html
from mfc.sources._series_cache import merge_cache
from mfc.sources.squeezemetrics import DIX_SOURCE_ID
from mfc.sources.yahoo import DAILY_TICKERS, WEEKLY_TICKERS
from mfc.state_store import StateStore


@pytest.fixture(scope="module")
def dates_and_inputs():
    from datetime import UTC, datetime
    stamp = datetime(2026, 12, 7, 2, tzinfo=UTC)
    return stamp, build_fixture_inputs(stamp.date())


def _module(model, id):
    return next(module for module in model["modules"] if module["id"] == id)


def test_temporary_outputs_stay_outside_archive(tmp_path):
    archive = Path("D:/ChatGPT/archive")
    if archive.exists():
        assert not tmp_path.resolve().is_relative_to(archive.resolve())


def test_fixture_build_exposes_all_modules_and_complete_json_contract(tmp_path, dates_and_inputs):
    stamp, inputs = dates_and_inputs
    output = tmp_path / "dashboard.json"
    public_summary = tmp_path / "ai-summary.json"
    build = run_build(output, tmp_path / "unused", fixture=True, save_state=False,
                      as_of=stamp.date(), inputs=inputs, ai_summary_output=public_summary)
    model = loads(output.read_text(encoding="utf-8"))
    assert model == build.view_model and model["schema_version"] == 1 and model["mode"] == "fixture"
    assert len(model["modules"]) == len({module["id"] for module in model["modules"]}) == 24
    assert len(model["charts"]) == 44 and sum(len(module["cards"]) for module in model["modules"]) == 123
    summary = loads(public_summary.read_text(encoding="utf-8"))
    assert summary == model["ai_summary"] and set(summary) == set(PUBLIC_FIELDS)
    assert summary["status"] == "ready" and summary["model"] == "deepseek-reasoner（演练样例）"
    assert summary["schema_version"] == 3 and valid_public_ai_summary(summary)
    assert len(inputs.market) == 50 and len(inputs.cftc) >= 40 and len(inputs.auctions) >= 700
    assert model["built_at"]["beijing"].endswith("+08:00")
    for module in model["modules"]:
        if module["id"] == "parallel-overview":
            assert [line["target"] for line in module["data"]["lines"]] == [
                "fragility-chain", "corporate-private-credit", "ai-capex-sensitivity",
            ]
        else:
            assert module["cards"]
        assert module["title_en"].strip()
        for card in module["cards"]:
            assert card["name_en"].strip()
            assert card["state_zh"] != "参考"
            assert 20 <= len(card["explanation"]["what"]) <= 42
            assert card["explanation"]["current"].strip()
        for chart in module["chart_ids"]:
            assert chart in model["charts"]
    assert [(sec["id"], sec["title_zh"], sec["title_en"], sec["tag"], sec["desc"]) for sec in model["sections"]] == [
        ("overview", "总览", "Overview", "核心研判", "AI 双层研报、全局研判结论、三线总览与五阶段传导链"),
        ("backdrop", "L1 宏观背景", "L1 · Backdrop", "第一层", "慢变量宏观流动性背景与历史条件尾部收益"),
        ("conditions", "L2 融资与信用", "L2 · Funding & Credit", "第二层", "美元融资三腿、准备金与回购、企业/非银信用压力及官方利差利率"),
        ("crowding", "L3 拥挤与 AI", "L3 · Crowding & AI", "第三层", "标普头部集中度、AI 基建融资敏感代理与龙头股广度"),
        ("amplifiers", "L4 放大器与恢复", "L4 · Amplifiers & Recovery", "第四层", "盘面风格、做市商 Gamma、暗池承接与去杠杆恢复确认"),
        ("calendar-health", "日历与健康", "Calendar & Health", "日历与透明", "未来 120 天流动性压力日历与全量采集源鲜度状态"),
    ]
    directory = {sec["id"]: sec["module_ids"] for sec in model["sections"]}
    assert directory["overview"][0] == "ai-summary"
    assert directory["calendar-health"] == ["liquidity-calendar", "data-health"]
    assert _module(model, "corporate-private-credit")["section"] == "conditions"
    assert _module(model, "ai-capex-sensitivity")["section"] == "crowding"
    assert _module(model, "liquidity-calendar")["section"] == "calendar-health"
    for sec, ids in directory.items():
        assert [id for id in ids if id not in ("ai-summary", "data-health")] == [
            module["id"] for module in model["modules"] if module["section"] == sec
        ]
    cards_by_id = {card["id"]: card for module in model["modules"] for card in module["cards"]}
    for summary_id in ("takeaway", "recent_changes", "tail_returns", "liquidity_calendar"):
        assert cards_by_id[summary_id]["state_zh"] == "摘要"
    assert cards_by_id["spy_top5"]["state_zh"] == "样本累积中"
    assert cards_by_id["spy_top10"]["state_zh"] == "样本累积中"
    assert cards_by_id["WALCL"]["state_zh"] == "背景"
    assert cards_by_id["GLD"]["state_zh"] == "背景"
    for rec_id in ("recovery", "vix_inversion", "BTC_funding", "ETH_funding", "ndx_cover", "sector_correlation"):
        card = cards_by_id[rec_id]
        if card["state"] == "context":
            assert card["state_zh"] == "未触发"
        elif card["state"] == "watch":
            assert card["state_zh"] == "观察"
    assert len(model["health"]["rows"]) >= 120
    ioer = next(row for row in model["health"]["rows"] if row["id"] == "fred:IOER")
    assert build.health["fred:IOER"].status == SourceStatus.LIVE
    assert ioer["delay_days"] is None and ioer["issue_zh"] == "历史归档（官方已停更）"
    assert _module(model, "lpi")["data"]["common_as_of_week"]
    assert _module(model, "spy-concentration")["data"]["sample_count"] == 47
    assert model["chart_interactions"]["funding_ranges"].keys() == {"3M", "6M", "1Y", "3Y"}
    assert all(model["charts"][id]["data"] for id in model["chart_interactions"]["funding_charts"])
    assert dumps(model, ensure_ascii=False, allow_nan=False)
    assert not (tmp_path / "unused").exists()

    module_ids = [module["id"] for module in model["modules"]]
    assert module_ids[module_ids.index("dealer-gex"):module_ids.index("recovery") + 1] == [
        "dealer-gex", "dark-pool-dix", "recovery",
    ]
    dark = _module(model, "dark-pool-dix")
    assert dark["section"] == "amplifiers" and dark["chart_ids"] == ["dark-pool-dix-chart"]
    assert build.health[DIX_SOURCE_ID].status == SourceStatus.LIVE and len(inputs.dix_history) >= 800
    assert [card["code_ref"] for card in dark["cards"]] == ["DIX", "SM_GEX"]
    assert re.fullmatch(r"\d+\.\d%", dark["cards"][0]["display_value"])
    assert re.fullmatch(r"(?:0 美元|[+-][\d,]+(?:\.\d{1,2})? (?:万亿美元|亿美元|万美元|美元))",
                        dark["cards"][1]["display_value"])
    chart = model["charts"]["dark-pool-dix-chart"]
    assert [len(trace["x"]) for trace in chart["data"]] == [504, 504, 504]
    assert {line["y0"] for line in chart["layout"]["shapes"]} == {40, 45}
    assert chart["data"][1]["line"]["dash"] == "dash" and chart["data"][2]["yaxis"] == "y2"
    yaxis2 = chart["layout"]["yaxis2"]
    assert yaxis2["title"]["text"] == "点" and yaxis2["fixedrange"] and not yaxis2["showgrid"]
    assert yaxis2["overlaying"] == "y" and yaxis2["side"] == "right"

    snapshot = build_summary_snapshot(model)
    assert len(snapshot["fragility_chain"]["stages"]) == 5
    assert len(snapshot["funding_pressure"]["legs"]) == 3
    assert len(snapshot["recovery"]["votes"]) == 5
    assert snapshot["dark_pool"]["DIX"]["ma_5"] == dark["cards"][0]["details"]["ma_5"]
    assert set(snapshot["dealer_gex"]) == {"SPY_GEX", "QQQ_GEX"}
    assert {item["id"] for item in snapshot["notable_indicators"]} == {
        item["id"] for module in model["modules"] for item in module["cards"]
        if item["state"] in {"watch", "elevated", "stress"}
    }
    end = (stamp.date() + timedelta(days=14)).isoformat()
    assert snapshot["upcoming_calendar_14d"]
    assert all(model["as_of"] <= event["event_date"] <= end for event in snapshot["upcoming_calendar_14d"])


def test_one_missing_leg_leaves_other_series_and_html_valid(tmp_path, dates_and_inputs):
    stamp, inputs = dates_and_inputs
    reduced = replace(inputs, fred={key: value for key, value in inputs.fred.items() if key != "WRESBAL"},
                      h41={key: value for key, value in inputs.h41.items() if key != "WRESBAL"})
    build = run_build(tmp_path / "index.html", tmp_path / "data", fixture=True, save_state=False,
                      as_of=stamp.date(), inputs=reduced)
    module = _module(build.view_model, "funding-pressure")
    assert module["data"]["incomplete_data"] is True
    by_id = {card["id"]: card for card in module["cards"]}
    assert by_id["reserves_pressure"]["state_zh"] == "不可用"
    assert build.view_model["charts"]["funding-reserves-chart"]["data"] == []
    assert build.view_model["charts"]["funding-tga-chart"]["data"]
    assert build.view_model["charts"]["funding-price-chart"]["data"]
    text = build.output.read_text(encoding="utf-8")
    assert "美股与美元流动性脆弱性看板" in text and 'lang="zh-CN"' in text
    encoded = re.search(r'<script id="mfc-view-model" type="application/json">(.*?)</script>', text).group(1)
    assert loads(encoded) == build.view_model


def test_fixture_keeps_ioer_archive_after_recent_history_rolls_forward(tmp_path):
    build = run_build(tmp_path / "dashboard.json", tmp_path / "data", fixture=True, as_of=date(2028, 1, 3))
    ioer = build.health["fred:IOER"]
    assert ioer.observation_date == date(2021, 7, 28)
    assert ioer.status == SourceStatus.LIVE and ioer.delay_days is None
    row = next(row for row in build.view_model["health"]["rows"] if row["id"] == "fred:IOER")
    assert row["status"] == "live" and row["delay_days"] is None
    assert row["issue_zh"] == "历史归档（官方已停更）"


@pytest.mark.parametrize("flags,force", [((), False), (("--force-ai-refresh",), True), (("--force-ai-summary",), True)])
def test_build_cli_passes_opt_in_ai_refresh(monkeypatch, flags, force):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    monkeypatch.setattr("sys.dont_write_bytecode", True)
    from scripts import build

    def run(output, data_dir, **kwargs):
        assert kwargs["force_ai_summary"] is force
        return SimpleNamespace(output=output, health={})

    monkeypatch.setattr(build, "run_build", run)
    monkeypatch.setattr("sys.argv", ["scripts/build.py", *flags])
    assert build.main() == 0


def test_force_cache_fixture_uses_seeded_cache_and_preserves_source_files(tmp_path, dates_and_inputs, monkeypatch):
    stamp, inputs = dates_and_inputs
    data = tmp_path / "data"
    archive = data / "fred-cache" / "DGS10.csv"
    merge_cache(archive, {"DGS10": {stamp.date() - timedelta(days=3): 4.21}}, stamp)
    store = StateStore(data)
    store.write("dash-state", {"untouched": 123})
    original = {path.name: path.read_bytes() for path in data.rglob("*") if path.is_file()}
    monkeypatch.setenv("MFCN_FORCE_FRED_CACHE", "1")
    build = run_build(tmp_path / "cache.json", data, fixture=True, save_state=False,
                      as_of=stamp.date(), inputs=inputs)
    assert build.health["fred:DGS10"].status == SourceStatus.CACHED
    assert build.health["fred:DGS2"].status == SourceStatus.UNAVAILABLE
    rates = {card["id"]: card for card in _module(build.view_model, "rates")["cards"]}
    assert rates["DGS10"]["state_zh"] == "缓存" and rates["DGS10"]["value"] == 4.21
    assert rates["DGS10"]["color"] == "gray"
    assert original == {path.name: path.read_bytes() for path in data.rglob("*") if path.is_file()}


def test_state_writes_are_explicit_and_fixture_never_writes_production(tmp_path, dates_and_inputs):
    stamp, inputs = dates_and_inputs
    store = StateStore(tmp_path / "state")
    run_build(tmp_path / "writes.json", store.data_dir, inputs=inputs, as_of=stamp.date())
    assert store.path("health").exists() and store.path("chain-state").exists()
    assert store.read("dash-state")["snapshots"]
    assert store.read("gex-history")["snapshots"]
    snapshot = {p.name: p.read_bytes() for p in store.data_dir.glob("*.json")}
    run_build(tmp_path / "fixture.json", store.data_dir, inputs=inputs, as_of=stamp.date(), fixture=True)
    assert snapshot == {p.name: p.read_bytes() for p in store.data_dir.glob("*.json")}


@pytest.mark.parametrize("low_memory", (False, True))
@pytest.mark.parametrize("inject_client", (False, True))
def test_live_orchestration_wires_every_source_with_isolated_provider_failure(
    tmp_path, dates_and_inputs, monkeypatch, low_memory, inject_client,
):
    stamp, sample = dates_and_inputs
    health = HealthRegistry(StateStore(tmp_path))
    as_of = stamp.date()
    import mfc.pipeline as pipe

    monkeypatch.setenv("MFCN_LOW_MEMORY", "1" if low_memory else "0")
    worker_limits = {}
    original_jobs = pipe._run_jobs
    client_type = pipe.HttpClient
    created_clients, provider_args, fred_workers = [], {}, []

    class InjectedClient(client_type):
        def __bool__(self):
            return False

    def create_client(**kwargs):
        client = client_type(**kwargs)
        created_clients.append(client)
        return client

    def record_workers(jobs, *args, workers, **kwargs):
        group = "providers" if "fred" in jobs else "yahoo_history" if "yahoo:price:SPY" in jobs else "options"
        worker_limits[group] = workers
        return original_jobs(jobs, *args, workers=workers, **kwargs)

    monkeypatch.setattr(pipe, "_run_jobs", record_workers)
    monkeypatch.setattr(pipe, "HttpClient", create_client)

    def feed(key, value):
        return result(health, key, value, frequency="日频", max_age_days=15, as_of=as_of,
                      observation_date=as_of if value is not None else None, fetched_at=stamp)

    def multiple(prefix, values):
        return {id: feed(f"{prefix}:{id}", data) for id, data in values.items()}

    def provider(name, **methods):
        def initialize(*args):
            provider_args[name] = args
            return SimpleNamespace(**methods)

        monkeypatch.setattr(pipe, name, initialize)

    def unexpected(**kwargs):
        raise OSError("fixture connectivity")

    def fetch_fred(*, workers, **kwargs):
        fred_workers.append(workers)
        return multiple("fred", sample.fred)

    provider("FredSource", fetch_many=fetch_fred)
    provider("NYFedSource", fetch_sofr=lambda **kw: multiple("nyfed", {id: item for id, item in sample.nyfed.items()
                                                                     if id.startswith("SOFR")}),
             fetch_bgcr=lambda **kw: multiple("nyfed", {id: sample.nyfed[id] for id in ("BGCR", "BGCRVOL")}),
             fetch_repo=lambda **kw: feed("nyfed:NYFED_REPO", sample.nyfed["NYFED_REPO"]),
             fetch_on_rrp=lambda **kw: feed("nyfed:NYFED_ON_RRP", sample.nyfed["NYFED_ON_RRP"]))
    provider("FedOfficialSource", fetch_h41=lambda **kw: multiple("fed:h41", sample.h41),
             fetch_iorb=lambda **kw: feed("fed:iorb", sample.fed_iorb),
             fetch_fomc=lambda **kw: feed("fed:fomc", sample.fomc))
    provider("TreasurySource", fetch_dts=lambda **kw: feed("treasury:dts", sample.dts),
             fetch_coupon_auctions=lambda **kw: feed("treasury:coupons", sample.auctions),
             fetch_upcoming=lambda **kw: feed("treasury:upcoming", sample.upcoming_auctions))
    provider("CboeSource", fetch_indices=lambda **kw: {},
             resolve_term_structure=lambda *args, **kw: feed("cboe:term_structure", sample.vix_curve))
    provider("CryptoSource", fetch=lambda id, **kw: feed("crypto:" + id, sample.funding_rates[id]))
    provider("CftcSource", fetch_tff=lambda **kw: feed("cftc:tff", sample.cftc), fetch_disaggregated=unexpected)
    provider("SsgaSource", fetch=lambda **kw: feed("ssga:spy", sample.spy_holdings))
    provider("SqueezeMetricsSource", fetch=lambda **kw: feed(DIX_SOURCE_ID, sample.dix_history))
    provider("YahooSource",
             fetch_history=lambda id, **kw: feed(f"yahoo:price:{id}", sample.market[id][-2:]),
             fetch_option_expirations=lambda id: feed(f"yahoo:expirations:{id}",
                                                      [item.expiration for item in sample.option_chains if item.symbol == id]),
             fetch_option_chain=lambda id, day, **kw: feed(f"yahoo:options:{id}:{day}",
                                                           next(item for item in sample.option_chains
                                                                if item.symbol == id and item.expiration == day)))
    injected = InjectedClient() if inject_client else None
    collected = collect_live_inputs(health, as_of=as_of, client=injected)
    if inject_client:
        assert created_clients == []
        common_client = fred_client = injected
    else:
        common_client, fred_client = created_clients
        assert common_client.timeout == (4, 8) and common_client.max_attempts == 2
        assert fred_client.timeout == (5, 25) and fred_client.max_attempts == 2
    assert provider_args["FredSource"] == (fred_client, health)
    assert provider_args["YahooSource"] == (health,)
    assert all(args[0] is common_client for name, args in provider_args.items()
               if name not in {"FredSource", "YahooSource"})
    assert fred_workers == [2]
    assert collected.fred == sample.fred
    assert collected.fed_iorb == sample.fed_iorb and len(collected.nyfed) == len(sample.nyfed)
    assert collected.h41 == sample.h41 and collected.dts == sample.dts
    assert collected.auctions == sample.auctions and collected.upcoming_auctions == sample.upcoming_auctions
    assert set(collected.market) == {*WEEKLY_TICKERS, *DAILY_TICKERS}
    assert len(collected.option_chains) == len(sample.option_chains)
    assert collected.cftc == sample.cftc and collected.spy_holdings == sample.spy_holdings
    assert collected.vix_curve == sample.vix_curve and collected.funding_rates == sample.funding_rates
    assert collected.dix_history == sample.dix_history and health.snapshot()[DIX_SOURCE_ID].status == SourceStatus.LIVE
    assert health.snapshot()["cftc:disaggregated"].status == SourceStatus.UNAVAILABLE
    expected = {"providers": 3, "yahoo_history": 2, "options": 2} if low_memory else {
        "providers": 10, "yahoo_history": 6, "options": 4,
    }
    assert worker_limits == expected


def test_html_escapes_embedded_untrusted_diagnostic_and_title():
    injected = "</script><img src=broken>"
    model = {"title_zh": injected, "mode_label_zh": "离线", "disclaimer_zh": "声明",
             "diagnostic": injected, "modules": []}
    rendered = render_dashboard_html(model)
    assert "<img" not in rendered and injected not in rendered
    assert rendered.count("</script>") == 3
    assert loads(re.search(r'<script id="mfc-view-model" type="application/json">(.*?)</script>',
                           rendered).group(1)) == model
