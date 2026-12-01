"""Storage accounting and bounded, disposable STEP caches."""
from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULT_CACHE_MB = 5000
DEFAULT_LOG_MB = 300


def data_root() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache")) / "PalletLab"


def _limit_bytes(key: str, default: int, minimum: int = 100) -> int:
    try:
        data = json.loads((data_root() / "web_settings.json").read_text(encoding="utf-8"))
        value = data.get("application", {}).get(key, default)
        if type(value) is int and minimum <= value <= 50000:
            return value * 1_000_000
    except (OSError, ValueError, AttributeError):
        pass
    return default * 1_000_000


def cache_limit_bytes() -> int:
    return _limit_bytes("cacheLimitMb", DEFAULT_CACHE_MB)


def log_limit_bytes() -> int:
    return _limit_bytes("logLimitMb", DEFAULT_LOG_MB, 1)


def _files(root: Path):
    if not root.exists() or root.is_symlink():
        return
    for directory, dirs, files in os.walk(root, followlinks=False):
        base = Path(directory)
        dirs[:] = [name for name in dirs if not (base / name).is_symlink()]
        for name in files:
            path = base / name
            if not path.is_symlink() and path.is_file():
                yield path


def log_entries() -> list[Path]:
    root = data_root()
    return [path for path in _files(root) if path.relative_to(root).parts[0] != "step_cache" and path.suffix.lower() == ".log"]


def clear_storage(category: str) -> None:
    if category == "cache":
        entries = list(_files(data_root() / "step_cache"))
    elif category == "logs":
        entries = log_entries()
    else:
        raise ValueError("Unknown storage category")
    failures = []
    for path in entries:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            failures.append(path)
    if failures:
        raise OSError("Some files could not be removed")


def prune_logs() -> None:
    """Remove the oldest complete log files when the configured limit is exceeded."""
    try:
        entries = [(p, p.stat()) for p in log_entries()]
        entries.sort(key=lambda item: item[1].st_mtime_ns)
        total = sum(stat.st_size for _, stat in entries)
        for path, stat in entries:
            if total <= log_limit_bytes():
                break
            try:
                path.unlink()
                total -= stat.st_size
            except OSError:
                continue
    except OSError:
        pass


def cache_entries() -> list[Path]:
    root = data_root() / "step_cache"
    return list(root.glob("step-view-*.npz")) + list((root / "web_assets").glob("step-web-v1-*.bin"))


def prune_cache(protected: Path | None = None) -> None:
    """Remove oldest disposable files; keep the asset currently being handed to the UI."""
    try:
        entries = [(p, p.stat()) for p in cache_entries() if p.is_file()]
        entries.sort(key=lambda item: item[1].st_mtime_ns)
        total = sum(stat.st_size for _, stat in entries)
        for path, stat in entries:
            if total <= cache_limit_bytes():
                break
            if path == protected:
                continue
            try:
                path.unlink()
                total -= stat.st_size
            except OSError:
                continue
    except OSError:
        pass


def storage_usage() -> dict[str, int]:
    root = data_root()
    cache = logs = other = 0
    for path in _files(root):
        try:
            if not path.is_file() or path.is_symlink():
                continue
            size = path.stat().st_size
            relative = path.relative_to(root)
            if relative.parts[0] == "step_cache":
                cache += size
            elif path.suffix.lower() == ".log":
                logs += size
            else:
                other += size
        except OSError:
            continue
    return {"cache": cache, "logs": logs, "other": other}
