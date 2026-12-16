"""Checks for generated files that should not be shipped in release archives."""

import hashlib
import runpy
import sys
import zipfile
from pathlib import Path

import pytest


@pytest.mark.parametrize("archive_with_symbols", ["update", "portable"])
def test_release_archives_reject_debug_symbols(tmp_path, monkeypatch, archive_with_symbols):
    update = tmp_path / "update.zip"
    portable = tmp_path / "portable.zip"
    required = (
        "PalletLab/PalletLab.exe",
        "PalletLab/_internal/VERSION",
        "PalletLab/_internal/LICENSE",
        "PalletLab/_internal/DISTRIBUTION_NOTICES.md",
        "PalletLab/_internal/THIRD_PARTY_NOTICES.txt",
        "PalletLab/_internal/frontend/dist/index.html",
        "PalletLab/_internal/tools/SolidWorksDrawingHelper/SolidWorksDrawingHelper.exe",
    )
    for path, kind in ((update, "update"), (portable, "portable")):
        with zipfile.ZipFile(path, "w") as archive:
            for name in required:
                archive.writestr(name, b"test")
            if kind == "update":
                archive.writestr("PalletLabUpdater/PalletLabUpdater.exe", b"test")
                for name in ("LICENSE", "DISTRIBUTION_NOTICES.md", "THIRD_PARTY_NOTICES.txt"):
                    archive.writestr(f"PalletLabUpdater/_internal/{name}", b"test")
                archive.writestr("PalletLabUpdater/_internal/palletlab/ui/assets/update-close.svg", b"test")
            if kind == archive_with_symbols:
                archive.writestr("PalletLab/_internal/helper.PDB", b"debug symbols")
    update.with_name(update.name + ".sha256").write_text(hashlib.sha256(update.read_bytes()).hexdigest())
    monkeypatch.setattr(sys, "argv", ["package_smoke.py", str(portable), str(update)])
    namespace = runpy.run_path(str(Path(__file__).with_name("package_smoke.py")))
    with pytest.raises(RuntimeError, match="debug symbol"):
        namespace["main"]()


def test_release_update_rejects_missing_updater_icon(tmp_path, monkeypatch):
    update = tmp_path / "update.zip"
    with zipfile.ZipFile(update, "w") as archive:
        for name in (
            "PalletLab/PalletLab.exe",
            "PalletLab/_internal/VERSION",
            "PalletLab/_internal/LICENSE",
            "PalletLab/_internal/DISTRIBUTION_NOTICES.md",
            "PalletLab/_internal/THIRD_PARTY_NOTICES.txt",
            "PalletLab/_internal/frontend/dist/index.html",
            "PalletLab/_internal/tools/SolidWorksDrawingHelper/SolidWorksDrawingHelper.exe",
            "PalletLabUpdater/PalletLabUpdater.exe",
            "PalletLabUpdater/_internal/LICENSE",
            "PalletLabUpdater/_internal/DISTRIBUTION_NOTICES.md",
            "PalletLabUpdater/_internal/THIRD_PARTY_NOTICES.txt",
        ):
            archive.writestr(name, b"test")
    update.with_name(update.name + ".sha256").write_text(hashlib.sha256(update.read_bytes()).hexdigest())
    monkeypatch.setattr(sys, "argv", ["package_smoke.py", str(tmp_path / "portable.zip"), str(update)])
    namespace = runpy.run_path(str(Path(__file__).with_name("package_smoke.py")))
    with pytest.raises(RuntimeError, match="update-close.svg"):
        namespace["main"]()


@pytest.mark.parametrize("missing_from", ["portable", "update", "updater"])
def test_release_archives_reject_missing_gpl_license(tmp_path, monkeypatch, missing_from):
    update = tmp_path / "update.zip"
    portable = tmp_path / "portable.zip"
    app_files = (
        "PalletLab/PalletLab.exe",
        "PalletLab/_internal/VERSION",
        "PalletLab/_internal/LICENSE",
        "PalletLab/_internal/DISTRIBUTION_NOTICES.md",
        "PalletLab/_internal/THIRD_PARTY_NOTICES.txt",
        "PalletLab/_internal/frontend/dist/index.html",
        "PalletLab/_internal/tools/SolidWorksDrawingHelper/SolidWorksDrawingHelper.exe",
    )
    updater_files = (
        "PalletLabUpdater/PalletLabUpdater.exe",
        "PalletLabUpdater/_internal/LICENSE",
        "PalletLabUpdater/_internal/DISTRIBUTION_NOTICES.md",
        "PalletLabUpdater/_internal/THIRD_PARTY_NOTICES.txt",
        "PalletLabUpdater/_internal/palletlab/ui/assets/update-close.svg",
    )
    for path, kind in ((portable, "portable"), (update, "update")):
        with zipfile.ZipFile(path, "w") as archive:
            for name in app_files + (updater_files if kind == "update" else ()):
                if missing_from == kind and name == "PalletLab/_internal/LICENSE":
                    continue
                if missing_from == "updater" and name == "PalletLabUpdater/_internal/LICENSE":
                    continue
                archive.writestr(name, b"test")
    update.with_name(update.name + ".sha256").write_text(hashlib.sha256(update.read_bytes()).hexdigest())
    monkeypatch.setattr(sys, "argv", ["package_smoke.py", str(portable), str(update)])
    namespace = runpy.run_path(str(Path(__file__).with_name("package_smoke.py")))
    with pytest.raises(RuntimeError, match="LICENSE"):
        namespace["main"]()
