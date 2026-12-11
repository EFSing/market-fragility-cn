from datetime import date

from mfc.models import SourceStatus
from mfc.sources.cboe import CboeSource, parse_cboe_csv
from mfc.sources.cftc import CftcSource
from mfc.sources.fred import FredSource
from mfc.sources.yahoo import PriceBar


def cboe_rows(*rows):
    return "\ufeffDATE,OPEN,HIGH,LOW,CLOSE\n" + "\n".join(f"12/{day}/2026,1,2,1,{close}" for day, close in rows)


def test_cboe_alignment_and_vix9d_same_day_filter(registry, mock_http, stamp):
    feeds = (
        cboe_rows((1, 10), (3, 13), (4, 14)),
        cboe_rows((2, 20), (3, 23), (4, 24)),
        cboe_rows((2, 29), (4, 49)),
    )
    source = CboeSource(mock_http(feeds * 2), registry)
    latest = source.fetch_term_structure(as_of=stamp.date())
    assert latest.status == SourceStatus.LIVE
    assert [(x.observation_date.day, x.vix, x.vix3m, x.vix9d) for x in latest.data] == [
        (3, 13, 23, None), (4, 14, 24, 49),
    ]
    required = source.fetch_term_structure(as_of=stamp.date(), require_vix9d=True)
    assert [x.observation_date.day for x in required.data] == [4]
    assert parse_cboe_csv("DATE,CLOSE\n2026-12-03,.\n2026-12-04,13.2") == {date(2026, 12, 4): 13.2}


def test_cboe_falls_back_to_an_aligned_fred_pair(registry, mock_http, stamp):
    class Client:
        def get(self, url, **kwargs):
            if url.endswith("VIXCLS"):
                return type("Response", (), {"text": "DATE,VIXCLS\n2026-12-03,17\n2026-12-04,18"})
            if url.endswith("VXVCLS"):
                return type("Response", (), {"text": "DATE,VXVCLS\n2026-12-04,21"})
            raise OSError("Cboe unavailable")

    client = Client()
    result = CboeSource(client, registry, FredSource(client, registry)).fetch_term_structure(
        as_of=stamp.date(), include_vix9d=False
    )
    assert result.status == SourceStatus.LIVE
    assert len(result.data) == 1
    assert result.data[0].source == "FRED"
    assert result.data[0].vix == 18 and result.data[0].vix3m == 21
    assert registry.snapshot()["cboe:VIX"].status == SourceStatus.UNAVAILABLE


def test_yahoo_extends_only_after_official_pair_and_only_on_shared_close_dates(registry, mock_http, stamp):
    source = CboeSource(mock_http((cboe_rows((1, 15), (2, 19)), cboe_rows((1, 17)),
                                   cboe_rows((1, 18), (3, 22)))), registry)
    feeds = source.fetch_indices(as_of=stamp.date())

    def bars(values):
        return tuple(PriceBar(date(2026, 12, d), stamp, v, v, v, v, v, None) for d, v in values)

    market = {"SPY": bars([(4, 600)]), "^VIX": bars([(1, 90), (3, 20), (4, 18), (7, 28)]),
              "^VIX3M": bars([(1, 80), (2, 24), (3, 21), (7, 25)])}
    curve = source.resolve_term_structure(feeds, market, as_of=stamp.date())
    assert [(p.observation_date.day, p.vix, p.vix3m, p.vix9d, p.source) for p in curve.data] == [
        (1, 15, 17, 18, "Cboe"), (3, 20, 21, 22, "Yahoo 次源同日补齐"),
    ]
    assert curve.health.provenance == "Yahoo 次源同日补齐" and curve.health.error is None
    market["SPY"] = bars([(1, 600)])
    assert source.resolve_term_structure(feeds, market, as_of=stamp.date()).data == curve.data[:1]
    market["SPY"] = bars([(4, 600)])
    market["^VIX3M"] = bars([(2, 23)])
    assert source.resolve_term_structure({}, market, as_of=stamp.date()).data is None
    market["^VIX3M"] = bars([(4, 24)])
    only, = source.resolve_term_structure({}, market, as_of=stamp.date()).data
    assert (only.vix, only.vix3m, only.vix9d, only.source) == (18, 24, None, "Yahoo 次源同日补齐")


def test_cftc_tff_and_disaggregated_fields_and_codes(registry, mock_http, stamp):
    row = {
        "report_date_as_yyyy_mm_dd": "2026-12-01T00:00:00.000",
        "lev_money_positions_long": "100", "lev_money_positions_short": "220",
        "asset_mgr_positions_long": "500", "asset_mgr_positions_short": "180",
    }
    codes = ("042601", "044601", "043602", "20974+", "13874+", "209742")
    tff = [{**row, "cftc_contract_market_code": code} for code in codes]
    disaggregated = [{
        "report_date_as_yyyy_mm_dd": "2026-12-01T00:00:00.000", "cftc_contract_market_code": "088691",
        "m_money_positions_long_all": "1050", "m_money_positions_short_all": "550",
    }]
    client = mock_http((tff, disaggregated, OSError("failure")))
    source = CftcSource(client, registry)
    leveraged = source.fetch_tff(as_of=stamp.date(), weeks=12)
    assert leveraged.status == SourceStatus.LIVE
    assert len(leveraged.data) == 30
    assert leveraged.data["UST2Y.leveraged_funds.net"].latest.value == -120
    assert leveraged.data["UST5Y.asset_managers.short"].latest.value == 180
    assert leveraged.data["UST10Y.asset_managers.net"].latest.value == 320
    assert leveraged.data["NDX.asset_managers.long"].latest.value == 500
    assert leveraged.data["SP500.leveraged_funds.long"].latest.value == 100
    assert client.calls[0][0].endswith("gpe5-46if.json")
    assert "20974+" in client.calls[0][1]["params"]["$where"]
    managed = source.fetch_disaggregated(as_of=stamp.date())
    assert managed.data["GOLD.managed_money.net"].latest.value == 500
    assert managed.health.observation_date == date(2026, 12, 1)
    assert client.calls[1][0].endswith("72hh-3qpy.json")
    assert f"{stamp.date().fromordinal(stamp.date().toordinal() - 312 * 7)}T00:00:00" in client.calls[1][1]["params"]["$where"]
    assert source.fetch_disaggregated(as_of=stamp.date()).status == SourceStatus.UNAVAILABLE
