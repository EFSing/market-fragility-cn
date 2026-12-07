import os
from pathlib import Path
from tempfile import gettempdir


def scratch_parent() -> Path | None:
    """优先使用 D 盘临时目录，避免把暂存写进归档区的重解析目标。"""
    if os.name != "nt" or not Path("D:/").exists():
        return None
    archive = Path("D:/ChatGPT/archive").resolve()
    preferred = Path("D:/Temp")
    if preferred.resolve().is_relative_to(archive):
        fallback = Path(gettempdir()).resolve()
        if fallback.is_relative_to(archive):
            raise OSError("临时目录的实际路径指向归档区")
        return fallback
    preferred.mkdir(exist_ok=True)
    return preferred
