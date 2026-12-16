"""Icon for the standalone updater and its windows."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PyQt5.QtGui import QIcon


def _application_icon_path() -> Path:
    """Locate the icon in source and frozen builds."""
    return Path(__file__).resolve().parent / "assets" / "updater_icon.ico"


@lru_cache(maxsize=1)
def application_icon() -> QIcon:
    """Return the bundled application icon in source and frozen builds."""
    return QIcon(str(_application_icon_path()))
