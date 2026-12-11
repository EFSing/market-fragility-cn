import os
from json import dump
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, replace
from datetime import date, timedelta
from functools import partial
from pathlib import Path
from shutil import copy2, copytree
from tempfile import TemporaryDirectory

from ._fixture import build_fixture_inputs
from ._temporary import scratch_parent
from .ai_summary import build_ai_summary, to_public_ai_summary
from .gdrive_archive import build_research_snapshot
from .health import HealthRegistry, result
from .http_client import HttpClient
from .metrics import DashboardMetrics, MetricsInputs, evaluate_dashboard
from .metrics.amplifiers import load_gex_history, update_gex_history
from .metrics.fragility_chain import update_chain_state
from .metrics.what_changed import load_dash_snapshots, snapshot_from_chain, update_dash_state
from .models import FetchResult, SourceHealthRecord, SourceStatus, utc_now
from .sources.cboe import CboeSource
from .sources.cftc import CftcSource
from .sources.crypto import CryptoSource
from .sources.fed_official import FedOfficialSource
from .sources.fred import FredSource
from .sources.fred_catalog import CATALOG, FRED_IDS
from .sources.nyfed import NYFedSource
from .sources.squeezemetrics import DIX_MAX_AGE_DAYS, DIX_SOURCE_ID, SqueezeMetricsSource
from .sources.ssga import SsgaSource
from .sources.treasury import TreasurySource
from .sources.yahoo import DAILY_TICKERS, OPTION_TICKERS, WEEKLY_TICKERS, YahooSource
from .state_store import STATE_FILES, StateStore, atomic_text
from .view_model import build_view_model


@dataclass(frozen=True, slots=True)
class BuildResult:
    output: Path
    metrics: DashboardMetrics
    health: dict[str, SourceHealthRecord]
    view_model: dict


def _data(item):
    return item.data if isinstance(item, FetchResult) else None


def _series(items):
    return {key: entry.data for key, entry in (items or {}).items() if entry.data is not None}


def _run_jobs(jobs, health, as_of, *, workers):
    values = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(call): key for key, call in jobs.items()}
        for future in as_completed(futures):
            key = futures[future]
            try:
                values[key] = future.result()
            except Exception as exc:
                result(health, key, None, frequency="按来源更新", max_age_days=0, as_of=as_of,
                       error=f"采集失败：{type(exc).__name__} {exc}")
    return values


def _yahoo_bundle(yahoo, health, as_of, *, low_memory=False):
    price_jobs = {f"yahoo:price:{id}": partial(yahoo.fetch_history, id, as_of=as_of)
                  for id in (*WEEKLY_TICKERS, *DAILY_TICKERS)}
    listings = {f"yahoo:expirations:{id}": partial(yahoo.fetch_option_expirations, id) for id in OPTION_TICKERS}
    bundle = _run_jobs({**price_jobs, **listings}, health, as_of, workers=2 if low_memory else 6)
    chains = {}
    for symbol in OPTION_TICKERS:
        expiry = _data(bundle.get(f"yahoo:expirations:{symbol}")) or ()
        for day in [day for day in expiry if day > as_of][:6]:
            chains[f"yahoo:options:{symbol}:{day}"] = partial(yahoo.fetch_option_chain, symbol, day, as_of=as_of)
    fetched = _run_jobs(chains, health, as_of, workers=2 if low_memory else 4) if chains else {}
    prices = {key.rsplit(":", 1)[-1]: data for key, value in bundle.items()
              if key.startswith("yahoo:price:") and (data := _data(value))}
    return prices, tuple(value.data for value in fetched.values() if value.data is not None)


def collect_live_inputs(health: HealthRegistry, *, as_of: date, client: HttpClient | None = None,
                        save_state: bool = True) -> MetricsInputs:
    if client is None:
        client = HttpClient(timeout=(4, 8), max_attempts=2)
        fred_client = HttpClient(timeout=(5, 25), max_attempts=2)
    else:
        fred_client = client
    low_memory = os.getenv("MFCN_LOW_MEMORY") == "1"
    fred = FredSource(fred_client, health)
    nyfed, fed = NYFedSource(client, health), FedOfficialSource(client, health)
    treasury = TreasurySource(client, health)
    cboe, ssga = CboeSource(client, health, fred), SsgaSource(client, health)
    crypto, cftc = CryptoSource(client, health), CftcSource(client, health)
    dix = SqueezeMetricsSource(client, health)
    request = {
        "fred": partial(fred.fetch_many, workers=4 if low_memory else 8),
        "nyfed:sofr": nyfed.fetch_sofr, "nyfed:bgcr": nyfed.fetch_bgcr,
        "nyfed:NYFED_REPO": nyfed.fetch_repo, "nyfed:NYFED_ON_RRP": nyfed.fetch_on_rrp,
        "fed:h41": fed.fetch_h41, "fed:iorb": fed.fetch_iorb, "fed:fomc": fed.fetch_fomc,
        "treasury:dts": treasury.fetch_dts, "treasury:coupons": partial(treasury.fetch_coupon_auctions,
                                                                        lookback_days=365 * 8, max_pages=16),
        "treasury:upcoming": treasury.fetch_upcoming, "cboe:indices": cboe.fetch_indices,
        "ssga:spy": ssga.fetch, "cftc:tff": cftc.fetch_tff, "cftc:disaggregated": cftc.fetch_disaggregated,
        "crypto:BTC": partial(crypto.fetch, "BTC"), "crypto:ETH": partial(crypto.fetch, "ETH"),
        DIX_SOURCE_ID: partial(dix.fetch, save_state=save_state),
    }
    jobs = {key: partial(callback, as_of=as_of) for key, callback in request.items()}
    jobs["yahoo"] = partial(_yahoo_bundle, YahooSource(health), health, as_of, low_memory=low_memory)
    data = _run_jobs(jobs, health, as_of, workers=3 if low_memory else 10)
    rates = {**_series(data.get("nyfed:sofr")), **_series(data.get("nyfed:bgcr"))}
    for id in ("NYFED_REPO", "NYFED_ON_RRP"):
        if (feed := _data(data.get(f"nyfed:{id}"))) is not None:
            rates[id] = feed
    market, options = data.get("yahoo", ({}, ()))
    curve = cboe.resolve_term_structure(data.get("cboe:indices", {}), market, as_of=as_of,
                                        fred_feeds=data.get("fred", {}))
    dix_data = data.get(DIX_SOURCE_ID)
    return MetricsInputs(
        fred=_series(data.get("fred")), h41=_series(data.get("fed:h41")), nyfed=rates,
        market=market, option_chains=options,
        cftc={**(_data(data.get("cftc:tff")) or {}), **(_data(data.get("cftc:disaggregated")) or {})},
        auctions=_data(data.get("treasury:coupons")) or (), upcoming_auctions=_data(data.get("treasury:upcoming")) or (),
        funding_rates={id: _data(data.get(f"crypto:{id}")) or () for id in ("BTC", "ETH")},
        vix_curve=curve.data or (), spy_holdings=_data(data.get("ssga:spy")),
        dts=_data(data.get("treasury:dts")), fomc=_data(data.get("fed:fomc")), fed_iorb=_data(data.get("fed:iorb")),
        dix_history=_data(dix_data) or (), dix_cached=bool(dix_data and dix_data.status == SourceStatus.CACHED),
    )


def _copy_input_state(source: Path, scratch: Path, *, include_local_state=True):
    if (source / "fred-cache").is_dir():
        copytree(source / "fred-cache", scratch / "fred-cache")
    if include_local_state:
        for name in STATE_FILES.values():
            if (source / name).is_file():
                copy2(source / name, scratch / name)


def _fixture_health(inputs, health, as_of, *, cached_fred):
    def record(key, data=None, *, day=None, stamp=None, age=7, frequency="日频", cached=False,
               discontinued_after=None, provenance=None):
        if data is not None and hasattr(data, "observation_date"):
            day, stamp = data.observation_date, data.fetched_at
        result(health, key, data, as_of=as_of, frequency=frequency, max_age_days=age,
               observation_date=day, fetched_at=stamp, cached=cached, discontinued_after=discontinued_after,
               provenance=provenance)

    if not cached_fred:
        for id in FRED_IDS:
            item = inputs.fred.get(id)
            record(f"fred:{id}", item, age=item.max_age_days if item else 7, frequency=CATALOG[id].frequency,
                   discontinued_after=CATALOG[id].discontinued_after)
    for group, prefix in ((inputs.nyfed, "nyfed"), (inputs.h41, "fed:h41"), (inputs.cftc, "cftc")):
        for id, feed in group.items():
            record(f"{prefix}:{id}", feed, age=feed.max_age_days,
                   frequency="Weekly" if prefix == "cftc" else feed.frequency)
    for id in (*WEEKLY_TICKERS, *DAILY_TICKERS):
        bars = inputs.market.get(id, ())
        weekly = id in WEEKLY_TICKERS
        record(f"yahoo:price:{id}", bars[-1] if bars else None, age=10 if weekly else 5,
               frequency="Weekly" if weekly else "Daily")
    for chain in inputs.option_chains:
        record(f"yahoo:options:{chain.symbol}:{chain.expiration}", chain, age=5, frequency="每次查询")
    for symbol, rates in inputs.funding_rates.items():
        record(f"crypto:{symbol}", rates[-1] if rates else None, age=1, frequency="八小时")
    if inputs.vix_curve:
        latest = inputs.vix_curve[-1]
        official = [row for row in inputs.vix_curve if row.source.startswith("Cboe")]
        for id in ("VIX", "VIX9D", "VIX3M"):
            row = next((row for row in reversed(official) if id != "VIX9D" or row.vix9d is not None), None)
            record(f"cboe:{id}", row, age=7)
        record("cboe:term_structure", latest, age=7, provenance=latest.source)
    for key, rows in (("treasury:coupons", inputs.auctions), ("treasury:upcoming", inputs.upcoming_auctions)):
        if rows:
            latest = max(rows, key=lambda row: row.observation_date)
            record(key, latest, age=21, frequency="拍卖公告／结果")
    record("treasury:dts", inputs.dts)
    record("fed:iorb", inputs.fed_iorb, age=10)
    if inputs.fomc:
        record("fed:fomc", inputs.fomc, day=inputs.fomc.publication_date, stamp=inputs.fomc.fetched_at,
               age=400, frequency="公布日程")
    if inputs.spy_holdings and inputs.spy_holdings.observations:
        record("ssga:spy", inputs.spy_holdings.observations[-1])
    dix = next((row for row in reversed(inputs.dix_history) if row.observation_date <= as_of), None)
    record(DIX_SOURCE_ID, dix, age=DIX_MAX_AGE_DAYS, cached=inputs.dix_cached)


def _write_json(output, payload):
    with atomic_text(output) as file:
        dump(payload, file, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        file.write("\n")


def _build(output, store, as_of, inputs, fixture, save_state, ai_summary_output, snapshot_output,
           force_ai_summary, enable_ai_summary):
    from .render import render_dashboard_html

    health = HealthRegistry(store)
    if fixture:
        inputs = inputs if inputs is not None else build_fixture_inputs(as_of)
        cached = os.environ.get("MFCN_FORCE_FRED_CACHE") == "1"
        if cached:
            fred = FredSource(HttpClient(), health)
            inputs = replace(inputs, fred=_series(fred.fetch_many(as_of=as_of)))
        _fixture_health(inputs, health, as_of, cached_fred=cached)
    elif inputs is None:
        inputs = collect_live_inputs(health, as_of=as_of, save_state=save_state)
    else:
        _fixture_health(inputs, health, as_of, cached_fred=False)
    inputs = replace(inputs, gex_history=inputs.gex_history or load_gex_history(store),
                     dash_history=inputs.dash_history or load_dash_snapshots(store))
    metrics = evaluate_dashboard(inputs, as_of=as_of)
    payload = store.read("chain-state")
    if save_state:
        payload = update_chain_state(store, metrics.chain, metrics.fsi)
        update_dash_state(store, snapshot_from_chain(metrics.chain))
        for reading in metrics.dealer_gex.values():
            update_gex_history(store, reading)
        health.save()
    records = health.snapshot()
    model = build_view_model(metrics, inputs, records, built_at=utc_now(),
                             chain_events=payload.get("events", ()), fixture=fixture)
    model["ai_summary"] = to_public_ai_summary(build_ai_summary(
        model, store, fixture=fixture, save_state=save_state, force=force_ai_summary, enabled=enable_ai_summary,
    ))
    if ai_summary_output is not None:
        _write_json(ai_summary_output, model["ai_summary"])
    if snapshot_output is not None:
        _write_json(snapshot_output, build_research_snapshot(model))
    if output.suffix.casefold() == ".json":
        _write_json(output, model)
    else:
        with atomic_text(output) as file:
            file.write(render_dashboard_html(model))
    return BuildResult(output, metrics, records, model)


def run_build(
    output: Path | str = "dist/index.html", data_dir: Path | str = "data", *,
    fixture: bool = False, save_state: bool = True, as_of: date | None = None,
    inputs: MetricsInputs | None = None, ai_summary_output: Path | None = None, snapshot_output: Path | None = None,
    force_ai_summary: bool = False, enable_ai_summary: bool | None = None,
) -> BuildResult:
    output, data_dir = Path(output), Path(data_dir)
    as_of = as_of or utc_now().date()
    if ai_summary_output is not None:
        ai_summary_output = Path(ai_summary_output)
        if ai_summary_output.resolve() in {output.resolve(), StateStore(data_dir).path("ai-summary").resolve()}:
            raise ValueError("公开总结必须使用独立于页面和本地总结缓存的路径")
    if snapshot_output is not None:
        snapshot_output = Path(snapshot_output)
        reserved = {(data_dir / name).resolve() for name in STATE_FILES.values()}
        reserved.add(output.resolve())
        if ai_summary_output is not None:
            reserved.add(ai_summary_output.resolve())
        if snapshot_output.resolve() in reserved:
            raise ValueError("研究快照必须使用独立于页面、AI 总结和本地状态的路径")
    summary_options = (ai_summary_output, snapshot_output, force_ai_summary, enable_ai_summary)
    if save_state and not fixture:
        return _build(output, StateStore(data_dir), as_of, inputs, fixture, save_state, *summary_options)
    with TemporaryDirectory(prefix="mfcn-build-", dir=scratch_parent()) as folder:
        scratch = Path(folder)
        if not fixture or os.environ.get("MFCN_FORCE_FRED_CACHE") == "1":
            _copy_input_state(data_dir, scratch, include_local_state=not fixture)
        return _build(output, StateStore(scratch), as_of, inputs, fixture, save_state, *summary_options)
