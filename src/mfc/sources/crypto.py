from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from mfc.freshness import is_fresh
from mfc.health import HealthRegistry, result
from mfc.http_client import HttpClient
from mfc.models import SourceStatus, utc_now

OKX = "https://www.okx.com/api/v5/public/funding-rate-history"
BINANCE = "https://fapi.binance.com/fapi/v1/fundingRate"
BYBIT = "https://api.bybit.com/v5/market/funding/history"
ASSETS = ("BTC", "ETH")
UNIT = "% / 8 小时结算期"
FREQUENCY = "每 8 小时"
MAX_AGE_DAYS = 1
_MAX_RAW_FRACTION = Decimal("0.005")
_SETTLEMENT_INTERVAL = timedelta(hours=8)


@dataclass(frozen=True, slots=True)
class FundingObservation:
    asset: str
    venue: str
    symbol: str
    settled_at: datetime
    fetched_at: datetime
    rate_percent: float
    unit: str = UNIT

    @property
    def observation_date(self) -> date:
        return self.settled_at.date()


def _fraction_to_percent(raw: object) -> float:
    try:
        value = Decimal(str(raw))
    except InvalidOperation as exc:
        raise ValueError("资金费率必须是交易所约定的无量纲小数") from exc
    if not value.is_finite() or abs(value) > _MAX_RAW_FRACTION:
        raise ValueError("资金费率超出 BTC/ETH 8 小时小数校验范围 ±0.005")
    return float(value * 100)


def parse_funding(payload: dict | list, venue: str, asset: str, fetched_at: datetime) -> tuple[FundingObservation, ...]:
    if venue == "OKX":
        if payload.get("code") != "0":
            raise ValueError(f"OKX: {payload.get('msg', '接口状态异常')}")
        symbol = f"{asset}-USDT-SWAP"
        entries, time_key, symbol_key, rate_key = payload["data"], "fundingTime", "instId", "realizedRate"
    elif venue == "Binance":
        if not isinstance(payload, list):
            raise ValueError("Binance 资金费率响应必须为列表")
        symbol = f"{asset}USDT"
        entries, time_key, symbol_key, rate_key = payload, "fundingTime", "symbol", "fundingRate"
    elif venue == "Bybit":
        if payload.get("retCode") != 0 or payload.get("result", {}).get("category") != "linear":
            raise ValueError(f"Bybit: {payload.get('retMsg', '接口状态或合约类别异常')}")
        symbol = f"{asset}USDT"
        entries = payload["result"]["list"]
        time_key, symbol_key, rate_key = "fundingRateTimestamp", "symbol", "fundingRate"
    else:
        raise ValueError("未知资金费率来源")
    values = {}
    for row in entries:
        if row.get(symbol_key) != symbol:
            raise ValueError(f"{venue} 合约标识与请求不一致")
        stamp = int(row[time_key])
        if not 1_000_000_000_000 <= stamp < 10_000_000_000_000:
            raise ValueError("资金费率时间戳必须使用 Unix 毫秒")
        when = datetime.fromtimestamp(stamp / 1000, UTC)
        if when <= fetched_at:
            values[when] = _fraction_to_percent(row[rate_key])
    ordered = sorted(values)
    observations = tuple(
        FundingObservation(asset, venue, symbol, when, fetched_at, values[when])
        for previous, when in zip(ordered, ordered[1:])
        if when - previous == _SETTLEMENT_INTERVAL
    )
    if not observations:
        raise ValueError("无能验证为 8 小时结算周期的已结算费率")
    return observations


class CryptoSource:
    def __init__(self, client: HttpClient, health: HealthRegistry):
        self.client = client
        self.health = health

    def fetch(self, asset: str, *, as_of: date | None = None):
        asset = asset.upper()
        as_of = as_of or utc_now().date()
        candidates = ()
        errors = []
        if asset not in ASSETS:
            errors.append(f"未配置永续合约标的 {asset}")
        else:
            feeds = (
                ("OKX", OKX, {"instId": f"{asset}-USDT-SWAP", "limit": 10}),
                ("Binance", BINANCE, {"symbol": f"{asset}USDT", "limit": 10}),
                ("Bybit", BYBIT, {"category": "linear", "symbol": f"{asset}USDT", "limit": 10}),
            )
            for venue, url, params in feeds:
                try:
                    payload = self.client.get(url, params=params).json()
                    data = parse_funding(payload, venue, asset, utc_now())
                    latest, error = data[-1], None
                    if not is_fresh(latest.observation_date, as_of, MAX_AGE_DAYS):
                        error = "最新已结算费率超出鲜度门禁"
                    if not candidates or latest.settled_at > candidates[-1].settled_at:
                        candidates = data
                except Exception as exc:
                    data, latest, error = None, None, f"{type(exc).__name__}: {exc}"
                feed = result(self.health, f"crypto:{venue}:{asset}", data, frequency=FREQUENCY,
                              max_age_days=MAX_AGE_DAYS, as_of=as_of, error=error,
                              observation_date=latest.observation_date if latest else None,
                              fetched_at=latest.fetched_at if latest else None)
                if feed.status == SourceStatus.LIVE:
                    candidates = data
                    break
                errors.append(f"{venue}: {error}")
        latest = candidates[-1] if candidates else None
        return result(self.health, f"crypto:{asset}", candidates or None, frequency=FREQUENCY,
                      max_age_days=MAX_AGE_DAYS, as_of=as_of, error="；".join(errors) or None,
                      observation_date=latest.observation_date if latest else None,
                      fetched_at=latest.fetched_at if latest else None)
