from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import pandas as pd
import yfinance as yf

from mfc.health import HealthRegistry, result
from mfc.models import utc_now

from ._values import number

WEEKLY_TICKERS = ("^GSPC",)
AI_TICKERS = (
    "NVDA", "MU", "MSFT", "GOOGL", "AMZN", "META", "AVGO", "ORCL", "VRT", "ETN",
    "PWR", "CEG", "TSM", "ANET", "DELL", "SMCI", "KLAC", "AMAT", "LRCX",
)
SECTOR_ETFS = ("XLK", "XLF", "XLV", "XLY", "XLP", "XLE", "XLI", "XLB", "XLU", "XLRE", "XLC")
PARALLEL_TICKERS = ("HYG", "LQD", "IEI", "BIZD", "BKLN", "KBE", "KRE", "DLR", "EQIX")
DAILY_TICKERS = (*AI_TICKERS, "SMH", "SOXX", "SPY", "QQQ", "RSP", "IWM", "GLD", "USO", *SECTOR_ETFS,
                 "^VIX", "^VIX3M", *PARALLEL_TICKERS)
OPTION_TICKERS = ("SPY", "QQQ")
PRICE_TICKERS = (*WEEKLY_TICKERS, *DAILY_TICKERS)


@dataclass(frozen=True, slots=True)
class PriceBar:
    observation_date: date
    fetched_at: datetime
    open: float
    high: float
    low: float
    close: float
    adjusted_close: float | None
    volume: int | None


@dataclass(frozen=True, slots=True)
class OptionContract:
    contract_symbol: str
    expiration: date
    kind: str
    strike: float
    bid: float | None
    ask: float | None
    last_price: float | None
    volume: int | None
    open_interest: int | None
    implied_volatility: float | None
    in_the_money: bool | None
    last_trade_at: datetime | None
    currency: str | None
    contract_size: str | None


@dataclass(frozen=True, slots=True)
class OptionChain:
    symbol: str
    expiration: date
    contracts: tuple[OptionContract, ...]
    fetched_at: datetime
    observation_date: date | None
    underlying: dict


def _unsigned_integer(raw: object) -> int | None:
    value = number(raw)
    return int(value) if value is not None and value >= 0 and value.is_integer() else None


def _timestamp(raw: object) -> datetime | None:
    if raw is None or pd.isna(raw):
        return None
    value = pd.to_datetime(raw, utc=True, unit="s" if isinstance(raw, (int, float)) else None)
    return value.to_pydatetime()


def _positive(raw: object) -> bool:
    return (number(raw) or 0) > 0


def _fill_last_close(frame: pd.DataFrame, instrument, fetched: datetime,
                     close_minutes: int) -> tuple[pd.DataFrame, date | None]:
    if frame.empty or not frame.index.is_monotonic_increasing or not frame.index.is_unique:
        return frame, None
    row = frame.iloc[-1]
    if _positive(row.get("Close")) and _positive(row.get("Adj Close")):
        return frame, None
    if not any(_positive(row.get(key)) for key in ("Open", "High", "Low", "Volume")):
        return frame, None

    day = pd.Timestamp(frame.index[-1]).date()
    try:
        meta = getattr(instrument, "history_metadata", {}) or {}
        price = number(meta.get("regularMarketPrice"))
        traded = _timestamp(meta.get("regularMarketTime"))
        if price is None or price <= 0 or traded is None or traded > fetched:
            return frame, None
        zone = meta.get("exchangeTimezoneName") or "America/New_York"
        trade = pd.Timestamp(traded).tz_convert(zone)
        if trade.date() != day:
            return frame, None
        # Yahoo may already report the next session. Never infer an early
        # close from a quote timestamp alone.
        end = trade.normalize() + pd.Timedelta(hours=16, minutes=close_minutes)
        regular = meta.get("currentTradingPeriod", {}).get("regular", {})
        reported = _timestamp(regular.get("end"))
        if reported and pd.Timestamp(reported).tz_convert(zone).date() == day:
            reported_end = pd.Timestamp(reported).tz_convert(zone)
            if reported_end.hour < 16 and (reported_end.hour, reported_end.minute) != (13, 0):
                return frame, None
            end = reported_end
            start = _timestamp(regular.get("start"))
            if start and (start >= end or pd.Timestamp(start).tz_convert(zone).date() != day):
                return frame, None
        if trade < end:
            return frame, None
    except (AttributeError, KeyError, OverflowError, TypeError, ValueError):
        return frame, None

    # The latest session has adjustment factor 1. Preserve valid provider values.
    filled = frame.copy()
    for key in ("Close", "Adj Close"):
        if key in filled and pd.api.types.is_integer_dtype(filled[key]):
            filled[key] = filled[key].astype(float)
    if not _positive(row.get("Close")):
        filled.at[frame.index[-1], "Close"] = price
    if not _positive(row.get("Adj Close")):
        filled.at[frame.index[-1], "Adj Close"] = filled.at[frame.index[-1], "Close"]
    return filled, day


def parse_price_bars(frame: pd.DataFrame, fetched_at: datetime) -> tuple[PriceBar, ...]:
    required = ["Open", "High", "Low", "Close"]
    if not set(required) <= set(frame.columns):
        raise ValueError("Yahoo 行情缺少 OHLC 字段")
    values = {}
    for index, row in frame.iterrows():
        if pd.isna(index):
            continue
        ohlc = [number(row[field]) for field in required]
        if any(value is None for value in ohlc):
            continue
        day = pd.Timestamp(index).date()  # Yahoo 的日线索引使用交易所时区。
        values[day] = PriceBar(day, fetched_at, *ohlc, number(row.get("Adj Close")),
                               _unsigned_integer(row.get("Volume")))
    return tuple(bar for _, bar in sorted(values.items()))


def weekly_bars(daily: tuple[PriceBar, ...]) -> tuple[PriceBar, ...]:
    weeks: dict[date, list[PriceBar]] = {}
    for bar in daily:
        monday = bar.observation_date - timedelta(days=bar.observation_date.weekday())
        weeks.setdefault(monday, []).append(bar)
    return tuple(
        PriceBar(
            bars[-1].observation_date, max(bar.fetched_at for bar in bars), bars[0].open,
            max(bar.high for bar in bars), min(bar.low for bar in bars), bars[-1].close,
            bars[-1].adjusted_close,
            sum(bar.volume for bar in bars) if all(bar.volume is not None for bar in bars) else None,
        )
        for _, bars in sorted(weeks.items())
    )


def parse_option_chain(symbol: str, expiration: date, response, fetched_at: datetime) -> OptionChain:
    contracts = []
    for kind, frame in (("call", response.calls), ("put", response.puts)):
        if frame is None:
            continue
        for row in frame.to_dict("records"):
            strike = number(row.get("strike"))
            code = row.get("contractSymbol")
            if strike is None or strike <= 0 or not isinstance(code, str) or not code:
                continue
            itm = row.get("inTheMoney")
            contracts.append(OptionContract(
                code, expiration, kind, strike, number(row.get("bid")), number(row.get("ask")),
                number(row.get("lastPrice")), _unsigned_integer(row.get("volume")),
                _unsigned_integer(row.get("openInterest")), number(row.get("impliedVolatility")),
                bool(itm) if itm is not None and not pd.isna(itm) else None,
                _timestamp(row.get("lastTradeDate")), row.get("currency"), row.get("contractSize"),
            ))
    underlying = dict(response.underlying or {})
    timestamps = [contract.last_trade_at for contract in contracts if contract.last_trade_at]
    underlying_time = _timestamp(underlying.get("regularMarketTime"))
    if underlying_time is not None:
        timestamps.append(underlying_time)
    observed = max(timestamps).date() if timestamps else None
    return OptionChain(symbol, expiration, tuple(sorted(contracts, key=lambda x: (x.kind, x.strike))),
                       fetched_at, observed, underlying)


class YahooSource:
    def __init__(self, health: HealthRegistry):
        self.health = health

    def fetch_history(self, ticker: str, *, as_of: date | None = None, period: str | None = None):
        ticker = ticker.upper()
        weekly = ticker in WEEKLY_TICKERS
        if period is None:
            period = "max" if weekly or ticker == "^VIX" else "4y"
        frequency, age = ("Weekly", 10) if weekly else ("Daily", 7)
        data = ()
        error = None
        filled_day = None
        try:
            if ticker not in PRICE_TICKERS:
                raise ValueError(f"未配置 Yahoo 行情代码 {ticker}")
            instrument = yf.Ticker(ticker)
            history = instrument.history(period=period, interval="1d", auto_adjust=False, timeout=10)
            fetched = utc_now()
            local = pd.Timestamp(fetched).tz_convert("America/New_York")
            # Yahoo can include the still-trading session in a daily response.
            # VIX indices continue calculating until 16:15 ET.
            close_minutes = 15 if ticker in {"^VIX", "^VIX3M"} else 0
            session_end = local.normalize() + pd.Timedelta(hours=16, minutes=close_minutes)
            if local < session_end and not history.empty:
                metadata = getattr(instrument, "history_metadata", {}) or {}
                raw_end = metadata.get("currentTradingPeriod", {}).get("regular", {}).get("end")
                reported = _timestamp(raw_end)
                if reported and reported.astimezone(local.tzinfo).date() == local.date():
                    session_end = reported
            cutoff = local.date() - timedelta(days=(local < session_end))
            history, filled_day = _fill_last_close(history, instrument, fetched, close_minutes)
            data = tuple(bar for bar in parse_price_bars(history, fetched)
                         if bar.observation_date <= min(as_of or cutoff, cutoff))
            if weekly:
                data = weekly_bars(data)
            if not data:
                error = "Yahoo 无有效行情"
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        latest = data[-1] if data else None
        return result(self.health, f"yahoo:price:{ticker}", data or None, frequency=frequency,
                      max_age_days=age, observation_date=latest.observation_date if latest else None,
                      fetched_at=latest.fetched_at if latest else None, as_of=as_of, error=error,
                      provenance="Yahoo meta 收盘价补齐" if latest and latest.observation_date == filled_day else None)

    def fetch_baskets(self, *, as_of: date | None = None, period: str | None = None):
        return {ticker: self.fetch_history(ticker, as_of=as_of, period=period)
                for ticker in PRICE_TICKERS}

    def fetch_option_expirations(self, ticker: str):
        ticker = ticker.upper()
        checked = utc_now()
        data = None
        error = None
        try:
            if ticker not in OPTION_TICKERS:
                raise ValueError(f"未配置 Yahoo 期权标的 {ticker}")
            data = tuple(sorted({date.fromisoformat(value) for value in yf.Ticker(ticker).options}))
            if not data:
                error = "Yahoo 无可用到期日"
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        return result(self.health, f"yahoo:expirations:{ticker}", data or None, frequency="每次查询",
                      max_age_days=1, observation_date=checked.date() if data else None,
                      fetched_at=checked if data else None, error=error)

    def fetch_option_chain(self, ticker: str, expiration: str | date, *, as_of: date | None = None):
        ticker = ticker.upper()
        data = None
        error = None
        try:
            if ticker not in OPTION_TICKERS:
                raise ValueError(f"未配置 Yahoo 期权标的 {ticker}")
            day = date.fromisoformat(expiration) if isinstance(expiration, str) else expiration
            response = yf.Ticker(ticker).option_chain(day.isoformat(), tz=UTC)
            chain = parse_option_chain(ticker, day, response, utc_now())
            if not chain.contracts:
                raise ValueError("Yahoo 无有效期权合约")
            data = chain
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        return result(self.health, f"yahoo:options:{ticker}:{expiration}", data,
                      frequency="每次查询", max_age_days=7,
                      observation_date=data.observation_date if data else None,
                      fetched_at=data.fetched_at if data else None, as_of=as_of, error=error)
