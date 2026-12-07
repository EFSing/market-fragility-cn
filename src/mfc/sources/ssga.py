from dataclasses import asdict, dataclass
from datetime import date, datetime
from io import BytesIO

from openpyxl import load_workbook

from mfc.health import HealthRegistry, result
from mfc.http_client import HttpClient
from mfc.models import utc_now

from ._values import number

SPY_HOLDINGS = "https://www.ssga.com/library-content/products/fund-data/etfs/us/holdings-daily-us-en-spy.xlsx"
KEY = "spy-concentration-history"
FREQUENCY = "Daily, Close"
MAX_AGE_DAYS = 7


@dataclass(frozen=True, slots=True)
class SpyConcentration:
    observation_date: date
    fetched_at: datetime
    top5_percent: float
    top10_percent: float
    holdings_count: int


@dataclass(frozen=True, slots=True)
class SpyConcentrationHistory:
    observations: tuple[SpyConcentration, ...]

    @property
    def sample_count(self) -> int:
        return len(self.observations)

    @property
    def insufficient_60_days(self) -> bool:
        return self.sample_count < 60


def _holding_date(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        token = value.strip().removeprefix("As of ").strip()
        for fmt in ("%d-%b-%Y", "%Y-%m-%d", "%m/%d/%Y", "%B %d, %Y"):
            try:
                return datetime.strptime(token, fmt).date()
            except ValueError:
                continue
    return None


def parse_spy_holdings(content: bytes, fetched_at: datetime) -> SpyConcentration:
    workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    try:
        sheet = workbook["holdings"] if "holdings" in workbook.sheetnames else workbook.active
        as_of = None
        weights = []
        columns = None
        for row in sheet.iter_rows():
            if columns is None:
                labels = [str(cell.value or "").strip().lower() for cell in row]
                for cell in row:
                    as_of = as_of or _holding_date(cell.value)
                weight_column = next((i for i, label in enumerate(labels)
                                      if label in {"weight", "weight (%)", "weight %"}), None)
                if "ticker" in labels and weight_column is not None:
                    columns = labels.index("ticker"), weight_column
                continue
            ticker, weight = (row[index] for index in columns)
            if not ticker.value or str(ticker.value).strip() in {"", "-", "–"}:
                continue
            raw = weight.value
            value = number(raw.rstrip("%")) if isinstance(raw, str) else number(raw)
            if value is not None and "%" in (weight.number_format or "") and not isinstance(raw, str):
                value *= 100
            if value is not None and 0 < value <= 100:
                weights.append(value)
        if as_of is None or len(weights) < 10 or not 85 <= sum(weights) <= 105:
            raise ValueError("SSGA 工作簿缺少持仓日期、有效证券或可验证的百分比权重")
        weights.sort(reverse=True)
        return SpyConcentration(as_of, fetched_at, sum(weights[:5]), sum(weights[:10]), len(weights))
    finally:
        workbook.close()


def _decode_history(rows: list) -> dict[date, SpyConcentration]:
    observations = {}
    if not isinstance(rows, list):
        return observations
    for row in rows:
        try:
            copied = dict(row)
            copied["observation_date"] = date.fromisoformat(copied["observation_date"])
            copied["fetched_at"] = datetime.fromisoformat(copied["fetched_at"])
            item = SpyConcentration(**copied)
            if (item.fetched_at.utcoffset() is None
                    or not 0 < item.top5_percent <= item.top10_percent <= 100
                    or not isinstance(item.holdings_count, int) or item.holdings_count < 10):
                continue
            previous = observations.get(item.observation_date)
            if previous is None or previous.fetched_at <= item.fetched_at:
                observations[item.observation_date] = item
        except (KeyError, TypeError, ValueError):
            continue
    return observations


class SsgaSource:
    def __init__(self, client: HttpClient, health: HealthRegistry):
        self.client = client
        self.health = health

    def _current_history(self):
        content = self.health.store.read(KEY)
        return _decode_history(content.get("observations", []))

    def _append(self, item):
        def update(payload):
            observations = _decode_history(payload.get("observations", []))
            previous = observations.get(item.observation_date)
            if previous is None or previous.fetched_at <= item.fetched_at:
                observations[item.observation_date] = item
            rows = [
                {**asdict(point), "observation_date": point.observation_date.isoformat(),
                 "fetched_at": point.fetched_at.isoformat()}
                for _, point in sorted(observations.items())
            ]
            return {"observations": rows, "sample_count": len(rows), "insufficient_60_days": len(rows) < 60}
        return _decode_history(self.health.store.update(KEY, update, {})["observations"])

    def fetch(self, *, as_of: date | None = None):
        cached = True
        error = None
        try:
            item = parse_spy_holdings(self.client.get(SPY_HOLDINGS).content, utc_now())
        except Exception as exc:
            observations = self._current_history()
            error = f"SSGA 抓取失败 ({type(exc).__name__}): {exc}"
        else:
            try:
                observations = self._append(item)
                cached = max(observations) > item.observation_date
            except (OSError, ValueError, TypeError) as exc:
                observations = self._current_history()
                observations[item.observation_date] = item
                cached = max(observations) > item.observation_date
                error = f"SSGA 持仓历史写入失败: {exc}"
        history = SpyConcentrationHistory(tuple(point for _, point in sorted(observations.items())))
        latest = history.observations[-1] if history.observations else None
        return result(
            self.health, "ssga:spy", history if latest else None, frequency=FREQUENCY,
            max_age_days=MAX_AGE_DAYS, observation_date=latest.observation_date if latest else None,
            fetched_at=latest.fetched_at if latest else None, as_of=as_of, cached=cached, error=error,
        )
