"""Collect available notices from the exact Python and npm build environment.

This inventory aids review; missing notices and binary vendor terms must be
resolved separately before a distribution is declared license-complete.
"""

from __future__ import annotations

import json
from importlib.metadata import distributions
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "build" / "third-party-notices" / "THIRD_PARTY_NOTICES.txt"


def is_notice(name: str) -> bool:
    lower = name.lower()
    return lower in {"license", "licence", "copying", "notice", "copyright"} or lower.startswith(
        ("license.", "license-", "licence.", "licence-", "copying.", "copying-", "notice.", "notice-", "copyright.", "copyright-")
    )


def add_notice(lines: list[str], path: Path, label: str) -> None:
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        lines.append(f"Could not read: {label}\n")
        return
    lines.append(f"--- {label} ---\n{content.rstrip()}\n")


def generate() -> Path:
    lines = [
        "Third-party license inventory from the build environment\n",
        "This inventory includes installed build dependencies as well as runtime dependencies. "
        "It does not establish that all component terms, source or redistribution rights "
        "have been verified. Entries without notice files require review.\n",
    ]
    for dist in sorted(distributions(), key=lambda item: (item.metadata.get("Name") or "").lower()):
        name = dist.metadata.get("Name") or "unknown"
        license_name = dist.metadata.get("License-Expression") or dist.metadata.get("License") or "not specified"
        lines.append(f"\nPython: {name} {dist.version}\nDeclared license: {license_name.strip()}\n")
        paths = [file for file in (dist.files or []) if is_notice(file.name)]
        if not paths:
            lines.append("No installed notice file found; review upstream terms.\n")
        for item in paths:
            add_notice(lines, Path(dist.locate_file(item)), str(item))

    lock = ROOT / "frontend" / "package-lock.json"
    if not (ROOT / "frontend" / "node_modules").is_dir():
        raise RuntimeError("Run npm ci in frontend before packaging third-party notices")
    packages = json.loads(lock.read_text(encoding="utf-8"))["packages"]
    for package_path, metadata in sorted(packages.items()):
        if not package_path.startswith("node_modules/"):
            continue
        directory = ROOT / "frontend" / package_path
        if not (directory / "package.json").is_file():
            continue  # Packages for other operating systems are not installed.
        package = json.loads((directory / "package.json").read_text(encoding="utf-8"))
        lines.append(f"\nnpm: {package.get('name', package_path)} {package.get('version', '?')}\n")
        lines.append(f"Declared license: {metadata.get('license', package.get('license', 'not specified'))}\n")
        notices = sorted(path for path in directory.iterdir() if path.is_file() and is_notice(path.name))
        if not notices:
            lines.append("No installed notice file found; review upstream terms.\n")
        for path in notices:
            add_notice(lines, path, f"{package_path}/{path.name}")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text("\n".join(lines), encoding="utf-8")
    return OUTPUT


if __name__ == "__main__":
    print(generate())
