"""Create the folders for a single CAD export without overwriting existing files."""

from __future__ import annotations

from pathlib import Path
import re


def create_layout(parent: str | Path, project_folder: str, include_packaging: bool) -> tuple[Path, Path | None]:
    base = Path(parent)
    if project_folder:
        if (project_folder in {".", ".."} or project_folder != project_folder.strip()
                or project_folder.endswith(".") or re.search(r'[<>:"/\\|?*\x00-\x1f]', project_folder)
                or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", project_folder)):
            raise ValueError("Недопустимое имя подпапки проекта.")
        base = base / project_folder
        try:
            base.mkdir(exist_ok=False)
        except FileExistsError as exc:
            raise FileExistsError("Подпапка проекта уже существует. Выберите другое имя.") from exc
    pallet = base / "Поддон"
    packaging = base / "УЧ-Поддон" if include_packaging else None
    if pallet.exists() or (packaging is not None and packaging.exists()):
        raise FileExistsError("Папка «Поддон» или «УЧ-Поддон» уже существует. Выберите другую папку экспорта.")
    pallet.mkdir()
    if packaging is not None:
        packaging.mkdir()
    return pallet, packaging
