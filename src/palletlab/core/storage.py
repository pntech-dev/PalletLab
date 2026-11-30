"""Storage accounting and bounded, disposable STEP caches."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

DEFAULT_CACHE_MB = 5000


def data_root() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache")) / "PalletLab"


def cache_limit_bytes() -> int:
    try:
        data = json.loads((data_root() / "web_settings.json").read_text(encoding="utf-8"))
        value = data.get("application", {}).get("cacheLimitMb", DEFAULT_CACHE_MB)
        if type(value) is int and 100 <= value <= 50000:
            return value * 1_000_000
    except (OSError, ValueError, AttributeError):
        pass
    return DEFAULT_CACHE_MB * 1_000_000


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
    for path in root.rglob("*") if root.exists() else ():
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
    # Frozen distributions have a well-defined installation directory. In development
    # the source tree is not an installed application and is deliberately excluded.
    application = 0
    if getattr(sys, "frozen", False):
        for path in Path(sys.executable).parent.rglob("*"):
            try:
                if path.is_file() and not path.is_symlink():
                    application += path.stat().st_size
            except OSError:
                continue
    return {"application": application, "cache": cache, "logs": logs, "other": other}
