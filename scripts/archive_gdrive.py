"""将已通过发布门禁的看板产物增量归档到 Google Drive。"""

import argparse
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mfc.gdrive_archive import ArchiveConfigError, ArchiveError, archive_gdrive


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data"), help="本地状态与归档暂存目录")
    parser.add_argument("--html", type=Path, required=True, help="已通过门禁的静态 HTML")
    parser.add_argument("--ai-summary", type=Path, help="构建输出的公开 AI 总结 JSON")
    parser.add_argument("--snapshot", type=Path, required=True, help="构建输出的每日研究快照 JSON")
    parser.add_argument("--remote", help="rclone 远程名称")
    parser.add_argument("--root", help="远端归档根目录")
    parser.add_argument("--lock-file", type=Path, help="共享 rclone 锁文件")
    parser.add_argument("--retention-days", type=int, help="本地归档暂存保留天数")
    parser.add_argument("--dry-run", action="store_true", help="预演同步和归档打包")
    parser.add_argument("--force", action="store_true", help="跳过每日同步节流")
    try:
        result = archive_gdrive(**vars(parser.parse_args()))
    except (ArchiveError, ArchiveConfigError) as error:
        print(f"Google Drive 归档失败。{error}", file=sys.stderr)
        return 1
    except (OSError, ValueError, TypeError, RecursionError):
        print("Google Drive 归档失败。请检查输入文件、归档状态和目录权限。", file=sys.stderr)
        return 1
    print(f"Google Drive 归档 {result.status}，AI 研报 {result.ai_reports} 份，"
          f"研究快照 {result.daily_snapshots} 份，HTML {result.daily_html} 份，状态文件 {result.state_files} 份。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
