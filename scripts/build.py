"""构建静态中文市场脆弱性看板。"""
import argparse
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mfc.pipeline import run_build


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(os.getenv("MFCN_OUTPUT") or "dist/index.html"),
                        help="输出路径，.json 直接生成视图模型")
    parser.add_argument("--data-dir", type=Path, default=Path("data"), help="数据与缓存目录")
    parser.add_argument("--fixture", action="store_true", help="使用合成数据进行全离线演练")
    parser.add_argument("--no-save-state", action="store_true", help="使用临时缓存副本，保留现有本地状态")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    report = run_build(args.output, args.data_dir, fixture=args.fixture, save_state=not args.no_save_state)
    counts = {status: sum(row.status.value == status for row in report.health.values())
              for status in ("live", "cached", "stale", "unavailable")}
    print(f"已生成 {report.output.resolve()}")
    print(f"数据源 {len(report.health)} 项，在线 {counts['live']}，缓存 {counts['cached']}，"
          f"过期 {counts['stale']}，不可用 {counts['unavailable']}。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
