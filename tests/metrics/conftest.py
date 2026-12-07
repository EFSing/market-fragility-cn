from datetime import date, timedelta

import pytest

from mfc.models import SeriesPoint, TimeSeries
from mfc.sources.fred_catalog import CATALOG
from mfc.sources.treasury import Auction
from mfc.sources.yahoo import PriceBar


@pytest.fixture
def metrics_day():
    return date(2026, 12, 2)


@pytest.fixture
def series_factory(stamp, metrics_day):
    def build(id, values, *, end=metrics_day, step=1, unit=None, age=None):
        if not isinstance(values, dict):
            values = {end - timedelta(days=step * (len(values) - 1 - i)): value for i, value in enumerate(values)}
        spec = CATALOG.get(id)
        return TimeSeries(id, tuple(SeriesPoint(day, val, stamp) for day, val in sorted(values.items())),
                          unit or (spec.display_unit if spec else "%"),
                          spec.frequency if spec else "Daily", "fixture",
                          age if age is not None else spec.max_age_days if spec else 5)
    return build


@pytest.fixture
def bars_factory(stamp, metrics_day):
    def build(values, *, end=metrics_day, step=1, volume=100):
        if not isinstance(values, dict):
            values = {end - timedelta(days=step * (len(values) - 1 - i)): value for i, value in enumerate(values)}
        return tuple(PriceBar(day, stamp, price, price, price, price, price, volume)
                     for day, price in sorted(values.items()))
    return build


@pytest.fixture
def auction_factory(stamp):
    def build(id, day, *, issue=None, amount=32_000_000_000, kind="Note",
              term="2-Year", floating=False, announced=None, known=None):
        return Auction(id, kind, term, day, issue or day, announced or day - timedelta(days=2),
                       amount, amount, known or day, stamp, "fixture", floating)
    return build
