import json
import os

from palletlab.core import storage


def test_storage_prunes_both_cache_types_oldest_first(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = storage.data_root()
    cache = root / "step_cache"
    web = cache / "web_assets"
    web.mkdir(parents=True)
    (root / "web_settings.json").write_text(json.dumps({"application": {"cacheLimitMb": 100}}))
    old = cache / "step-view-v6-old.npz"
    new = web / "step-web-v1-new.bin"
    # Sparse files exercise the real byte limit without allocating 120 MB.
    for path in (old, new):
        with path.open("wb") as stream:
            stream.truncate(60_000_000)
    os.utime(old, (1, 1))
    os.utime(new, (2, 2))
    storage.prune_cache()
    assert not old.exists()
    assert new.exists()
    assert storage.storage_usage()["cache"] == 60_000_000


def test_invalid_cache_limit_falls_back_to_default(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = storage.data_root()
    root.mkdir()
    (root / "web_settings.json").write_text('{"application":{"cacheLimitMb":-1}}')
    assert storage.cache_limit_bytes() == storage.DEFAULT_CACHE_MB * 1_000_000


def test_clear_categories_preserves_other_files(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = storage.data_root()
    cache = root / "step_cache"
    cache.mkdir(parents=True)
    (cache / "cached.bin").write_bytes(b"cache")
    (root / "events.log").write_bytes(b"log")
    (root / "web_settings.json").write_bytes(b"settings")
    assert storage.storage_usage() == {"cache": 5, "logs": 3, "other": 8}
    storage.clear_storage("cache")
    assert storage.storage_usage() == {"cache": 0, "logs": 3, "other": 8}
    storage.clear_storage("logs")
    assert storage.storage_usage() == {"cache": 0, "logs": 0, "other": 8}


def test_log_limit_removes_oldest_files(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = storage.data_root()
    root.mkdir()
    (root / "web_settings.json").write_text('{"application":{"logLimitMb":1}}')
    old, new = root / "old.log", root / "new.log"
    for path in (old, new):
        with path.open("wb") as stream:
            stream.truncate(600_000)
    os.utime(old, (1, 1))
    os.utime(new, (2, 2))
    storage.prune_logs()
    assert not old.exists()
    assert new.exists()
