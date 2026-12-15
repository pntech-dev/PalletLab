"""Entrypoint behaviour that must also work in a frozen executable."""

from __future__ import annotations

import runpy
import os
import subprocess
import sys
from pathlib import Path

import pytest


def test_web_smoke_test_validates_the_built_frontend(monkeypatch, tmp_path):
    main_path = Path(__file__).parents[1] / "src" / "web_main.py"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [str(main_path), "--smoke-test"])

    with pytest.raises(SystemExit) as result:
        runpy.run_path(main_path, run_name="__main__")

    assert result.value.code == 0


def test_web_smoke_does_not_require_qt_or_pyvistaqt(tmp_path):
    root = Path(__file__).parents[1]
    script = """
import importlib.abc
import sys
class BlockLegacyQt(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'PyQt5', 'pyvistaqt'}:
            raise ModuleNotFoundError('blocked legacy Qt dependency')
        return None
sys.meta_path.insert(0, BlockLegacyQt())
from web_main import _smoke_test
raise SystemExit(_smoke_test())
"""
    env = {**os.environ, "PYTHONPATH": str(root / "src")}
    result = subprocess.run(  # noqa: S603 - fixed interpreter and local test code.
        [sys.executable, "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=90,
    )
    log = tmp_path / "palletlab-smoke-test-error.log"
    assert result.returncode == 0, log.read_text(encoding="utf-8") if log.exists() else result.stderr


def test_web_entrypoint_preserves_the_step_worker_mode(monkeypatch, tmp_path) -> None:
    main_path = Path(__file__).parents[1] / "src" / "web_main.py"
    imported = {}

    def fake_main(path: str) -> int:
        imported["path"] = path
        return 0

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [str(main_path), "--step-import", "model.step"])
    monkeypatch.setattr("palletlab.importers.step_import_worker.main", fake_main)

    with pytest.raises(SystemExit) as result:
        runpy.run_path(main_path, run_name="__main__")

    assert result.value.code == 0
    assert imported == {"path": "model.step"}
