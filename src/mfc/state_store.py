import json
import os
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from typing import Any


STATE_FILES = {
    "health": "health.json",
    "chain-state": "chain-state.json",
    "spy-concentration-history": "spy-concentration-history.json",
    "dash-state": "dash-state.json",
    "gex-history": "gex-history.json",
    "dix-history": "dix-history.json",
    "ai-summary": "ai-summary.json",
}

# 所有实例共享同一锁，覆盖线程内的读取、合并、替换事务。
_state_lock = RLock()


@contextmanager
def _atomic_file(path: Path, **options):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(
            dir=path.parent, **options,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as file:
            temporary = Path(file.name)
            yield file
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def atomic_text(path: Path):
    return _atomic_file(path, mode="w", encoding="utf-8", newline="")


def atomic_binary(path: Path):
    return _atomic_file(path, mode="wb")


class StateStore:
    def __init__(self, data_dir: Path | str = "data") -> None:
        self.data_dir = Path(data_dir)

    def path(self, key: str) -> Path:
        return self.data_dir / STATE_FILES[key]

    def read(self, key: str, default: Any = None) -> Any:
        if default is None:
            default = {}
        path = self.path(key)
        with _state_lock:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return default
            return data if isinstance(data, type(default)) else default

    def write(self, key: str, value: Any) -> None:
        with _state_lock, atomic_text(self.path(key)) as file:
            json.dump(value, file, ensure_ascii=False, indent=2, allow_nan=False)
            file.write("\n")

    def update[T](self, key: str, transform: Callable[[T], T], default: T) -> T:
        with _state_lock:
            value = transform(self.read(key, default))
            self.write(key, value)
            return value
