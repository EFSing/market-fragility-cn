from datetime import date, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

from mfc.models import SourceStatus
from mfc.sources.crypto import CryptoSource, parse_funding
from mfc.sources.yahoo import AI_TICKERS, DAILY_TICKERS, SECTOR_ETFS, WEEKLY_TICKERS, YahooSource


def test_yahoo_price_baskets_and_real_weekly_session_dates(monkeypatch, registry, stamp):
    calls = []
    index = pd.DatetimeIndex(["2026-11-27", "2026-11-30", "2026-12-02", "2026-12-03"], tz="America/New_York")
    frame = pd.DataFrame({
        "Open": [10, 11, 12, float("nan")], "High": [12, 13, 15, float("nan")],
        "Low": [9, 8, 11, float("nan")], "Close": [11, 12, 14, float("nan")],
        "Adj Close": [10.5, 11.5, 13.5, float("nan")], "Volume": [100, 200, 300, 0],
    }, index=index)

    class Ticker:
        def __init__(self, ticker):
            self.ticker = ticker

        def history(self, **kwargs):
            calls.append((self.ticker, kwargs))
            if self.ticker == "MU":
                raise OSError("ticker failed")
            return frame

    monkeypatch.setattr("mfc.sources.yahoo.yf.Ticker", Ticker)
    monkeypatch.setattr("mfc.sources.yahoo.utc_now", lambda: stamp)
    basket = YahooSource(registry).fetch_baskets(as_of=stamp.date())
    assert tuple(basket) == (*WEEKLY_TICKERS, *DAILY_TICKERS)
    assert len(AI_TICKERS) == 19 and len(SECTOR_ETFS) == 11
    assert len(calls) == 50
    for symbol in ("HYG", "LQD", "IEI", "BIZD", "BKLN", "KBE", "KRE", "DLR", "EQIX"):
        assert basket[symbol].status == SourceStatus.LIVE
        assert basket[symbol].data[-1].adjusted_close == 13.5
    assert {"RSP", "IWM", "GLD", "USO"} <= set(basket)
    assert all(kwargs["period"] == ("max" if ticker in (*WEEKLY_TICKERS, "^VIX") else "4y")
               for ticker, kwargs in calls)
    assert all(kwargs["interval"] == "1d" for _, kwargs in calls)
    assert basket["MU"].status == SourceStatus.UNAVAILABLE
    assert basket["NVDA"].status == SourceStatus.LIVE
    assert [bar.observation_date.day for bar in basket["SPY"].data] == [27, 30, 2]
    weekly = basket["^GSPC"].data
    assert [bar.observation_date for bar in weekly] == [date(2026, 11, 27), date(2026, 12, 2)]
    assert (weekly[-1].open, weekly[-1].low, weekly[-1].high, weekly[-1].close, weekly[-1].volume) == (11, 8, 15, 14, 500)


def test_benchmark_excludes_in_progress_bar_and_accepts_an_early_close(monkeypatch, registry):
    day = date(2026, 11, 27)
    prior = date(2026, 11, 25)
    frame = pd.DataFrame({key: [600, 602] for key in ("Open", "Low", "High", "Close")},
                         index=pd.DatetimeIndex([prior, day], tz="America/New_York"))
    end = pd.Timestamp("2026-11-27T13:00:00-05:00")
    instrument = SimpleNamespace(history=lambda **kw: frame, history_metadata={
        "currentTradingPeriod": {"regular": {"end": end}},
    })
    monkeypatch.setattr("mfc.sources.yahoo.yf.Ticker", lambda ticker: instrument)
    for minutes, expected in ((-1, prior), (1, day)):
        stamp = (end + pd.Timedelta(minutes=minutes)).to_pydatetime()
        monkeypatch.setattr("mfc.sources.yahoo.utc_now", lambda: stamp)
        assert YahooSource(registry).fetch_history("SPY", as_of=day).health.observation_date == expected


@pytest.fixture
def postclose(monkeypatch, registry):
    frame = pd.DataFrame({
        "Open": [700., 701., 701.15], "High": [710., 712., 701.88], "Low": [690., 690., 688.45],
        "Close": [700., 697.43, None], "Adj Close": [699., 697.43, None], "Volume": [100, 200, 74816897],
    }, index=pd.DatetimeIndex(["2026-12-11", "2026-12-14", "2026-12-15"], tz="America/New_York"))
    meta = {
        "exchangeTimezoneName": "America/New_York", "gmtoffset": -18000,
        "regularMarketPrice": 688.57, "regularMarketTime": 1797368400,
        "currentTradingPeriod": {"regular": {"start": 1797345000, "end": 1797368400}},
    }
    instrument = SimpleNamespace(history=lambda **kw: frame, history_metadata=meta)
    monkeypatch.setattr("mfc.sources.yahoo.yf.Ticker", lambda ticker: instrument)

    def fetch(now="2026-12-16T01:04Z", as_of=date(2026, 12, 15)):
        monkeypatch.setattr("mfc.sources.yahoo.utc_now", lambda: pd.Timestamp(now).to_pydatetime())
        return YahooSource(registry).fetch_history("SPY", as_of=as_of)

    return frame, meta, fetch


@pytest.mark.parametrize("rolled", [False, True])
def test_yahoo_last_close_from_same_session_meta(postclose, rolled):
    frame, meta, fetch = postclose
    if rolled:
        for key in ("start", "end"):
            meta["currentTradingPeriod"]["regular"][key] += 86400
    frame.iloc[1, frame.columns.get_loc("Close")] = None
    response = fetch()
    assert [bar.observation_date.day for bar in response.data] == [11, 15]
    last = response.data[-1]
    assert last.close == last.adjusted_close == 688.57
    assert response.health.observation_date == date(2026, 12, 15)
    assert response.health.provenance == "Yahoo meta 收盘价补齐"
    assert pd.isna(frame.iloc[-1]["Close"])


@pytest.mark.parametrize("now,trade", [
    ("2026-12-15T14:00Z", "2026-12-15T21:00Z"),
    ("2026-12-15T20:59Z", "2026-12-15T20:59Z"),
    ("2026-12-15T22:00Z", "2026-12-15T20:59Z"),
    ("2026-12-15T22:00Z", "2026-12-14T21:00Z"),
    ("2026-12-15T22:00Z", "2026-12-15T01:00Z"),
    ("2026-12-15T22:00Z", None),
])
def test_yahoo_requires_both_clocks_after_same_session_close(postclose, now, trade):
    _, meta, fetch = postclose
    meta["regularMarketTime"] = pd.Timestamp(trade) if trade else None
    response = fetch(now)
    assert response.health.observation_date == date(2026, 12, 14)
    assert response.health.provenance is None


@pytest.mark.parametrize("price", [None, 0, -1, float("nan"), float("inf")])
def test_yahoo_rejects_invalid_meta_price(postclose, price):
    _, meta, fetch = postclose
    meta["regularMarketPrice"] = price
    response = fetch()
    assert response.health.observation_date == date(2026, 12, 14)
    assert response.health.provenance is None


def test_yahoo_preserves_valid_close_and_adjustment(postclose):
    frame, _, fetch = postclose
    frame.loc[frame.index[-1], ["Close", "Adj Close"]] = [689., 688.]
    response = fetch()
    assert (response.data[-1].close, response.data[-1].adjusted_close) == (689., 688.)
    assert response.health.provenance is None


@pytest.mark.parametrize("invalid", [0, -1, float("inf")])
def test_yahoo_repairs_nonpositive_or_nonfinite_close(postclose, invalid):
    frame, _, fetch = postclose
    frame["Close"] = [700, 697, invalid]
    response = fetch()
    assert response.data[-1].close == response.data[-1].adjusted_close == 688.57
    assert response.health.provenance == "Yahoo meta 收盘价补齐"


def test_yahoo_fills_only_missing_adjustment(postclose):
    frame, _, fetch = postclose
    frame.loc[frame.index[-1], "Close"] = 688.57001
    response = fetch()
    assert response.data[-1].close == response.data[-1].adjusted_close == 688.57001
    assert response.health.provenance == "Yahoo meta 收盘价补齐"


def test_yahoo_does_not_label_earlier_as_of(postclose):
    _, _, fetch = postclose
    response = fetch(as_of=date(2026, 12, 14))
    assert response.health.observation_date == date(2026, 12, 14)
    assert response.health.provenance is None


def test_yahoo_ignores_empty_placeholder(postclose):
    frame, _, fetch = postclose
    frame.loc[frame.index[-1], ["Open", "High", "Low", "Volume"]] = 0
    response = fetch()
    assert response.health.observation_date == date(2026, 12, 14)
    assert response.health.provenance is None


def test_yahoo_early_close_with_formatted_metadata(postclose):
    frame, meta, fetch = postclose
    frame.index = pd.DatetimeIndex(["2026-11-24", "2026-11-25", "2026-11-27"], tz="America/New_York")
    end = pd.Timestamp("2026-11-27T13:00:00-05:00")
    meta["currentTradingPeriod"]["regular"] = {"start": end - pd.Timedelta(hours=3.5), "end": end}
    meta["regularMarketTime"] = end
    response = fetch("2026-11-27T18:01Z", end.date())
    assert response.health.observation_date == end.date()
    assert response.health.provenance == "Yahoo meta 收盘价补齐"


def test_yahoo_normalizes_option_chain_and_preserves_trade_time(monkeypatch, registry, stamp):
    class Ticker:
        options = ("2026-12-18", "2026-12-11", "2026-12-11")

        def __init__(self, ticker):
            assert ticker in {"SPY", "QQQ"}

        def option_chain(self, expiration, *, tz):
            assert expiration == "2026-12-11"
            call = {
                "contractSymbol": "SPY261211C00680000", "strike": 680, "volume": 12,
                "openInterest": 32, "bid": 4.5, "ask": 4.7, "impliedVolatility": 0.18,
                "inTheMoney": False, "currency": "USD", "contractSize": "REGULAR",
                "lastTradeDate": pd.Timestamp("2026-12-04 19:30:00", tz="UTC"),
            }
            put = {**call, "contractSymbol": "SPY261211P00680000", "volume": float("nan")}
            return SimpleNamespace(calls=pd.DataFrame([call]), puts=pd.DataFrame([put]),
                                   underlying={"regularMarketTime": 1796414400, "regularMarketPrice": 679})

    monkeypatch.setattr("mfc.sources.yahoo.yf.Ticker", Ticker)
    source = YahooSource(registry)
    assert source.fetch_option_expirations("QQQ").data == (date(2026, 12, 11), date(2026, 12, 18))
    chain = source.fetch_option_chain("SPY", "2026-12-11", as_of=stamp.date())
    assert chain.status == SourceStatus.LIVE
    assert chain.data.observation_date == date(2026, 12, 4)
    call, put = chain.data.contracts
    assert (call.kind, call.last_trade_at.hour, call.implied_volatility, call.open_interest) == ("call", 19, 0.18, 32)
    assert put.kind == "put" and put.volume is None
    assert source.fetch_option_chain("NVDA", "2026-12-11").status == SourceStatus.UNAVAILABLE


def _funding_payload(venue, asset, marked, rates, interval=8):
    dates = [str(int((marked - timedelta(hours=interval * i)).timestamp()) * 1000) for i in range(len(rates))]
    if venue == "OKX":
        return {"code": "0", "data": [
            {"instId": f"{asset}-USDT-SWAP", "fundingTime": day, "realizedRate": rate, "fundingRate": "0.07"}
            for rate, day in zip(rates, dates, strict=True)
        ]}
    return {"retCode": 0, "result": {"category": "linear", "list": [
        {"symbol": f"{asset}USDT", "fundingRateTimestamp": day, "fundingRate": rate}
        for rate, day in zip(rates, dates, strict=True)
    ]}}


@pytest.mark.parametrize("venue,asset", [("OKX", "BTC"), ("Bybit", "ETH")])
def test_funding_validates_raw_units_and_settlement_frequency(stamp, venue, asset):
    split = stamp - timedelta(hours=2)
    payload = _funding_payload(venue, asset, split, ["0.0001", "-0.0002", "0.0003"])
    parsed = parse_funding(payload, venue, asset, stamp)
    assert [row.rate_percent for row in parsed] == [-0.02, 0.01]
    assert parsed[-1].settled_at == split
    assert parsed[-1].observation_date == split.date()
    assert parsed[-1].unit == "% / 8 小时结算期"
    for invalid in ("1.0", "0.02", "0.01%", "NaN"):
        bad = _funding_payload(venue, asset, split, [invalid, "0.0001"])
        with pytest.raises(ValueError):
            parse_funding(bad, venue, asset, stamp)
    wrong_interval = _funding_payload(venue, asset, split, ["0.0001", "0.0002"], interval=4)
    with pytest.raises(ValueError, match="8 小时"):
        parse_funding(wrong_interval, venue, asset, stamp)


def test_crypto_isolates_bad_primary_and_preserves_successful_backup(
    registry, mock_http, monkeypatch, stamp,
):
    monkeypatch.setattr("mfc.sources.crypto.utc_now", lambda: stamp)
    bad_okx = _funding_payload("OKX", "BTC", stamp, ["0.05", "0.0001"])
    good_bybit = _funding_payload("Bybit", "BTC", stamp, ["0.0003", "0.0001"])
    good_okx = _funding_payload("OKX", "ETH", stamp, ["-0.0002", "0.0001"])
    client = mock_http((bad_okx, OSError("Binance offline"), good_bybit, good_okx))
    source = CryptoSource(client, registry)
    btc, eth = source.fetch("BTC"), source.fetch("ETH")
    assert btc.status == eth.status == SourceStatus.LIVE
    assert btc.data[-1].venue == "Bybit" and btc.data[-1].rate_percent == 0.03
    assert eth.data[-1].venue == "OKX" and eth.data[-1].rate_percent == -0.02
    assert registry.snapshot()["crypto:OKX:BTC"].status == SourceStatus.UNAVAILABLE
    assert len(client.calls) == 4


def test_crypto_binance_priority_and_shared_validation(registry, mock_http, monkeypatch, stamp):
    monkeypatch.setattr("mfc.sources.crypto.utc_now", lambda: stamp)
    rows = [{"symbol": "ETHUSDT", "fundingTime": int(day.timestamp() * 1000), "fundingRate": rate}
            for day, rate in ((stamp - timedelta(hours=8), "0"), (stamp, "-0.005"))]
    client = mock_http((OSError("OKX offline"), rows))
    data = CryptoSource(client, registry).fetch("ETH").data
    assert data[-1].venue == "Binance" and data[-1].rate_percent == -0.5
    assert client.calls[-1][0].endswith("/fapi/v1/fundingRate")
    with pytest.raises(ValueError):
        parse_funding([*rows[:-1], {**rows[-1], "fundingRate": "0.00501"}], "Binance", "ETH", stamp)
