"""日历可平移的演练数据，档位和缺失语义与实网输入相同。"""
from datetime import UTC, date, datetime, time, timedelta
from math import sin

import numpy as np
import pandas as pd

from .metrics.engine import MetricsInputs
from .models import SeriesPoint, TimeSeries
from .sources.cboe import VixTermPoint, YAHOO_TERM_SOURCE
from .sources.cftc import DISAGGREGATED_MARKETS, TFF_MARKETS
from .sources.crypto import FundingObservation
from .sources.fed_official import BUNDLED_FOMC
from .sources.fred_catalog import CATALOG
from .sources.squeezemetrics import DIX_HISTORY_LIMIT, DixObservation
from .sources.ssga import SpyConcentration, SpyConcentrationHistory
from .sources.treasury import Auction
from .sources.yahoo import DAILY_TICKERS, PARALLEL_TICKERS, OptionChain, OptionContract, PriceBar


def build_fixture_inputs(as_of: date) -> MetricsInputs:
    stamp = datetime.combine(as_of, time(21), UTC)
    cutoff = as_of - timedelta(days=1)
    business = tuple(item.date() for item in pd.bdate_range(end=cutoff, periods=1515))
    weeks = tuple(item.date() for item in pd.date_range(end=cutoff, periods=365, freq="W-WED"))
    fridays = tuple(item.date() for item in pd.date_range(end=cutoff, periods=365, freq="W-FRI"))
    quarters = tuple(item.date() for item in pd.date_range(end=cutoff, periods=38, freq="QS"))
    calendar_offsets = tuple(timedelta(days=i) for i in range(2100, -1, -1))
    calendar = tuple(cutoff - offset for offset in calendar_offsets)
    rng = np.random.default_rng(2718)
    prices = {
        "SOFR": (3.98, .04), "IORB": (3.96, .02), "IOER": (2.2, .40), "DFF": (3.95, .08),
        "SOFR1": (3.88, .04), "SOFR25": (3.94, .04), "SOFR75": (4.04, .04), "SOFR99": (4.13, .08),
        "BGCR": (4.01, .04), "TGCRRATE": (4.0, .04), "EFFR": (3.93, .025), "OBFR": (3.92, .024),
        "DGS2": (3.91, .24), "DGS5": (4.03, .22), "DGS10": (4.20, .26), "DGS30": (4.67, .30),
        "DTB3": (3.89, .11), "DCPF3M": (4.11, .12), "DFII10": (1.89, .19), "T10YIE": (2.21, .14),
        "T10Y2Y": (29, 20), "T10Y3M": (31, 18), "THREEFYTP10": (53, 24), "DTWEXBGS": (111, 4),
        "BAMLC0A0CMEY": (5.1, .3), "BAMLH0A0HYM2EY": (7.4, .5), "BAMLH0A3HYCEY": (12.5, 1.1),
        "NFCI": (-.38, .31), "ANFCI": (-.28, .34), "STLFSI4": (-.21, .4),
        "VIXCLS": (20, 5), "VXVCLS": (22, 4), "WALCL": (6700, 180), "WRESBAL": (2920, 115),
        "WTREGEN": (855, 110), "RRPONTSYD": (130, 90), "RPONTSYD": (1.8, 1.6),
        "SWPT": (2, 1.9), "WLCFLPCL": (8, 5), "H41RESPPALGTRFNWW": (1.1, 1.0), "WLRRAFOIAL": (278, 25),
        "WSHOBL": (350, 55), "WSHOSHO": (6300, 180), "WSHONBNL": (3600, 105), "WSHOMCB": (2050, 75),
        "WSEFINTL1": (3300, 90), "TASACBW027SBOG": (4360, 180), "GDP": (27800, 3200),
    }

    def series(id, dates, values, unit=None, age=None, source="演练"):
        spec = CATALOG.get(id)
        return TimeSeries(id, tuple(SeriesPoint(day, float(value), stamp) for day, value in zip(dates, values)),
                          unit or spec.display_unit, spec.frequency if spec else "Daily", source,
                          age if age is not None else spec.max_age_days)

    fred, nyfed = {}, {}
    for i, (id, spec) in enumerate(CATALOG.items()):
        days = (quarters if spec.frequency.startswith("Quarterly") else fridays
                if spec.frequency.endswith("Friday") else weeks if spec.frequency.startswith("Weekly")
                else calendar if spec.frequency.endswith("7-Day") else business)
        if spec.discontinued_after is not None and spec.frequency.endswith("7-Day"):
            archive_cutoff = min(cutoff, spec.discontinued_after)
            days = tuple(archive_cutoff - offset for offset in calendar_offsets)
        days = tuple(day for day in days if day >= spec.start_date)
        base, slope = prices.get(id, ((1200 + i * 20, 200) if "VOL" in id else (110 + 5 * i, 55)))
        x = np.arange(len(days))
        values = base + slope * (.52 * np.sin(x / (7 + i % 10)) + .32 * np.sin(x / 73) + .22 * x / max(len(x), 1))
        if id in ("WRESBAL", "WTREGEN") and len(days) >= 6:
            values[-6:] = np.linspace(2970, 2858, 6) if id == "WRESBAL" else np.linspace(890, 1018, 6)
        if id == "SOFR" and len(days) >= 15:
            values[-15:] = 4.03 + .025 * np.sin(np.arange(15))
        if id == "IORB" and len(days) >= 21:
            values[-21:] = 3.97
        target = nyfed if spec.provider == "NY Fed" else fred
        target[id] = series(id, days, values)

    for id in ("SOFR", "SOFR1", "SOFR25", "SOFR75", "SOFR99", "SOFRVOL"):
        points = fred[id].points[-15:]
        nyfed[id] = series(id, [row.observation_date for row in points], [row.value for row in points])
    nyfed["NYFED_REPO"] = series("NYFED_REPO", business[-500:], [max(0, sin(i / 6)) * 2.7 for i in range(500)],
                                "十亿美元", 5)
    nyfed["NYFED_ON_RRP"] = series("NYFED_ON_RRP", business[-500:], [14 + 8 * sin(i / 19) for i in range(500)],
                                  "十亿美元", 5)
    h41 = {id: series(id, [row.observation_date for row in fred[id].points[-8:]],
                       [row.value for row in fred[id].points[-8:]]) for id in ("WALCL", "WRESBAL", "WTREGEN")}

    cftc = {}
    report_dates = tuple(item.date() for item in pd.date_range(end=cutoff, periods=312, freq="W-TUE"))
    definitions = [(market, category) for market in TFF_MARKETS.values()
                   for category in ("asset_managers", "leveraged_funds")]
    definitions += [(market, "managed_money") for market in DISAGGREGATED_MARKETS.values()]
    for index, (market, category) in enumerate(definitions):
        long = [92000 + index * 3000 + 40000 * sin(i / 33 + index) + i * 130 for i in range(312)]
        short = [97000 + index * 3600 + 30000 * sin(i / 20 - index) + i * 230 for i in range(312)]
        for leg, values in (("long", long), ("short", short), ("net", np.array(long) - np.array(short))):
            id = f"{market}.{category}.{leg}"
            cftc[id] = series(id, report_dates, values, "合约", 15)

    market = {}
    common_moves = rng.normal(.00053, .009, len(business))
    parallel_rng = np.random.default_rng(2719)
    for i, id in enumerate(symbol for symbol in DAILY_TICKERS if not symbol.startswith("^")):
        noise = parallel_rng if id in PARALLEL_TICKERS else rng
        moves = common_moves * (.35 + .1 * (i % 6)) + noise.normal(.00023, .006, len(business))
        values = (78 + i * 7) * np.exp(np.cumsum(moves))
        market[id] = tuple(PriceBar(day, stamp, value * .998, value * 1.015, value * .986, value, value,
                                    int(5_000_000 + 350_000 * (j % 8)))
                           for j, (day, value) in enumerate(zip(business, values)))
    for id, dates, values in (
        ("^GSPC", fridays, 3100 * np.exp(np.cumsum(rng.normal(.0016, .025, len(fridays))))),
        ("^VIX", business, 22 + 2 * np.sin(np.arange(len(business)) / 5)),
        ("^VIX3M", business, 21 + 2 * np.sin(np.arange(len(business)) / 11)),
    ):
        market[id] = tuple(PriceBar(day, stamp, v, v * 1.02, v * .97, v, v, None)
                           for day, v in zip(dates, values))
    market["XLRE"] = market["XLRE"][:-1]
    # One late bank close exercises the same-session credit vote and freshness badge.
    market["KRE"] = market["KRE"][:-1]

    auctions = tuple(Auction(f"演练{i:06}", "Note" if i % 7 else "Bill", "5-Year" if i % 7 else "13-Week",
                             day, day + timedelta(days=i % 3), day - timedelta(days=6),
                             int((22 + i % 6 * 5) * 1e9), None, day, stamp, "演练")
                     for i, day in enumerate(business) if i % 2 == 0)
    upcoming = tuple(Auction(f"演练未来{i}", "Note", "10-Year", as_of + timedelta(days=2 + i * 4),
                             as_of + timedelta(days=4 + i * 4), as_of - timedelta(days=1),
                             int((38 + i) * 1e9), None, as_of - timedelta(days=1), stamp, "演练")
                     for i in range(4))
    curve = tuple(VixTermPoint(spot.observation_date, stamp, spot.close, months.close,
                               None if i == 99 else 23 + 3 * sin(i / 5),
                               YAHOO_TERM_SOURCE if i == 99 else "Cboe 演练")
                  for i, (spot, months) in enumerate(zip(market["^VIX"][-100:], market["^VIX3M"][-100:])))
    funding_rates = {asset: tuple(FundingObservation(asset, "演练", asset + "USDT",
                                                     stamp - timedelta(hours=8 * (72 - i)), stamp,
                                                     .03 * sin(i / 6 + phase)) for i in range(73))
                     for asset, phase in (("BTC", 0), ("ETH", 3))}
    holdings = SpyConcentrationHistory(tuple(SpyConcentration(day, stamp, 27 + .025 * i, 39 + .026 * i, 503)
                                              for i, day in enumerate(business[-47:])))
    options = []
    for ticker, spot in (("SPY", 675), ("QQQ", 612)):
        for expiration in (as_of + timedelta(days=n) for n in (7, 15, 30, 65)):
            contracts = tuple(OptionContract(
                f"{ticker}{expiration}{leg}{i}", expiration, leg, spot * .85 + i * 5,
                1.2, 1.4, 1.3, 100, 1000 + (i * 131) % (2700 if leg == "put" else 1600),
                .18 + abs(i - 18) * .003, None, stamp, "USD", "REGULAR",
            ) for i in range(34) for leg in ("call", "put"))
            options.append(OptionChain(ticker, expiration, contracts, stamp, business[-1], {"regularMarketPrice": spot}))
    dts = series("TGA_DTS", business[-40:], [950 + 40 * sin(i / 7) for i in range(40)], "十亿美元", 7)
    dix_history = tuple(DixObservation(day, stamp, 42 + 3 * sin(i / 26) + 1.4 * sin(i / 7),
                                       1.6 + 3.3 * sin(i / 19), 3500 + 2.6 * i + 130 * sin(i / 31))
                        for i, day in enumerate(business[-DIX_HISTORY_LIMIT:]))
    return MetricsInputs(fred=fred, nyfed=nyfed, h41=h41, cftc=cftc, market=market, funding_rates=funding_rates,
                         auctions=auctions, upcoming_auctions=upcoming, auction_coverage_start=business[0],
                         auction_coverage_end=business[-1], dts=dts, fomc=BUNDLED_FOMC,
                         vix_curve=curve, spy_holdings=holdings, option_chains=tuple(options),
                         fed_iorb=fred["IORB"], dix_history=dix_history)
