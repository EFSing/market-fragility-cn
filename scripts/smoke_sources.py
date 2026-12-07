"""在临时目录中验证采集器和健康记录。"""
import argparse
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

# 允许在仅安装 requirements-dev.txt 的环境中直接运行脚本。
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mfc.health import HealthRegistry
from mfc.http_client import HttpClient
from mfc.models import SourceStatus, utc_now
from mfc.sources.cboe import CboeSource
from mfc.sources.cftc import CftcSource
from mfc.sources.crypto import CryptoSource
from mfc.sources.fed_official import FedOfficialSource
from mfc.sources.fred import FredSource
from mfc.sources.nyfed import NYFedSource
from mfc.sources.ssga import SsgaSource
from mfc.sources.treasury import TreasurySource
from mfc.state_store import StateStore

LIVE_PROBES = (
    "fred:SOFR", "fred:DGS10", "nyfed:SOFR", "nyfed:SOFR99", "nyfed:BGCR",
    "nyfed:BGCRVOL", "nyfed:NYFED_REPO", "nyfed:NYFED_ON_RRP", "fed:h41:WALCL",
    "fed:h41:WRESBAL", "fed:h41:WTREGEN", "fed:iorb", "fed:fomc", "treasury:dts",
    "treasury:auctions", "treasury:auctions_query", "treasury:upcoming",
    "treasury:treasurydirect", "cboe:VIX", "cboe:VIX3M", "cboe:VIX9D",
    "cboe:term_structure", "cftc:tff", "cftc:disaggregated", "ssga:spy", "crypto:BTC",
    "crypto:ETH",
)
DIAGNOSTIC_ONLY = {"treasury:auctions_query"}


def offline(health):
    day = utc_now().date() - timedelta(days=1)

    class MockFred:
        def get(self, url, **kwargs):
            if not url.endswith("?id=SOFR") or "headers" in kwargs:
                raise ValueError("FRED 请求契约不符合预期")
            return SimpleNamespace(text=f"observation_date,SOFR\n{day},3.25\n")

    fred = FredSource(MockFred(), health)
    with patch.dict(os.environ, {"MFCN_FORCE_FRED_CACHE": "0"}):
        live = fred.fetch("SOFR")
    with patch.dict(os.environ, {"MFCN_FORCE_FRED_CACHE": "1"}), patch.object(
        MockFred, "get", side_effect=AssertionError("离线回退不得访问网络")
    ) as mock:
        cached = fred.fetch("SOFR")
        mock.assert_not_called()
    if (live.status, cached.status) != (SourceStatus.LIVE, SourceStatus.CACHED) or live.data != cached.data:
        raise ValueError("FRED 模拟抓取与强制缓存回退不一致")
    return ("fred:SOFR",)


def live(health):
    client = HttpClient(max_attempts=1, timeout=(4, 7))
    fred = FredSource(client, health)
    nyfed = NYFedSource(client, health)
    fed = FedOfficialSource(client, health)
    treasury = TreasurySource(client, health)
    cboe = CboeSource(client, health, fred)
    cftc = CftcSource(client, health)
    crypto = CryptoSource(client, health)
    jobs = (
        lambda: fred.fetch_many(("SOFR", "DGS10")),
        nyfed.fetch_sofr, nyfed.fetch_bgcr, nyfed.fetch_repo, nyfed.fetch_on_rrp,
        fed.fetch_h41, fed.fetch_iorb, fed.fetch_fomc, treasury.fetch_dts,
        treasury.fetch_auctions, lambda: treasury.fetch_auctions(legacy=True), treasury.fetch_upcoming,
        treasury.fetch_treasury_direct, cboe.fetch_term_structure,
        lambda: cftc.fetch_tff(weeks=12), lambda: cftc.fetch_disaggregated(weeks=12),
        SsgaSource(client, health).fetch, lambda: crypto.fetch("BTC"), lambda: crypto.fetch("ETH"),
    )
    with ThreadPoolExecutor(max_workers=6) as workers:
        futures = [workers.submit(job) for job in jobs]
        for future in futures:
            future.result()
    return LIVE_PROBES


def _temp_parent() -> Path | None:
    if os.name == "nt" and Path("D:/").exists():
        root = Path("D:/Temp")
        root.mkdir(exist_ok=True)
        return root
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--offline", action="store_true", help="模拟网络响应并验证本地缓存")
    mode.add_argument("--live", action="store_true", help="对官方公开接口执行有界只读探测")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    with TemporaryDirectory(prefix="mfcn-smoke-", dir=_temp_parent()) as directory:
        registry = HealthRegistry(StateStore(directory))
        selected = live(registry) if args.live else offline(registry)
        registry.save()
        restored = HealthRegistry(registry.store)
        restored.load()
        records = restored.snapshot()
        if records != registry.snapshot():
            raise ValueError("健康记录落盘往返结果不一致")
        print(f"{'公开接口实网探测' if args.live else '离线契约检查'}（状态按真实观测日判定）")
        print("数据源                         状态    最新观测日  说明")
        print("-" * 75)
        failed = []
        for key in selected:
            record = records.get(key)
            if record is None:
                print(f"{key:<30} {'不可用':<5} {'—':<11} 无健康记录")
                failed.append(key)
                continue
            observation = str(record.observation_date or "—")
            print(f"{key:<30} {record.status.label_zh:<5} {observation:<11} {record.error or ''}")
            if record.status in {SourceStatus.UNAVAILABLE, SourceStatus.STALE} and key not in DIAGNOSTIC_ONLY:
                failed.append(key)
        print(f"检查 {len(selected)} 项。必验项异常 {len(failed)} 项。")
        return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
