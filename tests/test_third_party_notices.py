import json
from pathlib import Path
from types import SimpleNamespace

from tools import collect_third_party_notices as collector


def test_inventory_preserves_notices_and_reports_missing_files(tmp_path, monkeypatch):
    site = tmp_path / "site"
    site.mkdir()
    (site / "LICENSE").write_text("Original Python copyright and terms", encoding="utf-8")
    dist = SimpleNamespace(
        metadata={"Name": "test-python", "License": "MIT"},
        version="1.2.3",
        files=[Path("LICENSE")],
        locate_file=lambda path: site / path,
    )
    npm = tmp_path / "frontend" / "node_modules"
    for name in ("has-notice", "missing-notice"):
        package = npm / name
        package.mkdir(parents=True)
        (package / "package.json").write_text(json.dumps({"name": name, "version": "1.0"}), encoding="utf-8")
    (npm / "has-notice" / "LICENSE-MIT").write_text("Original npm copyright and terms", encoding="utf-8")
    (tmp_path / "frontend" / "package-lock.json").write_text(json.dumps({"packages": {
        "node_modules/has-notice": {"license": "MIT"},
        "node_modules/missing-notice": {"license": "BSD-3-Clause"},
    }}), encoding="utf-8")
    output = tmp_path / "build" / "notices.txt"
    monkeypatch.setattr(collector, "ROOT", tmp_path)
    monkeypatch.setattr(collector, "OUTPUT", output)
    monkeypatch.setattr(collector, "distributions", lambda: [dist])

    assert collector.generate() == output
    result = output.read_text(encoding="utf-8")
    assert "test-python 1.2.3" in result and "Original Python copyright and terms" in result
    assert "has-notice 1.0" in result and "Original npm copyright and terms" in result
    assert "missing-notice 1.0" in result and "No installed notice file found" in result
