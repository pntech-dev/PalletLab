from __future__ import annotations

import pytest

from palletlab.exporters.layout import create_layout


@pytest.mark.parametrize("project_folder", ["", "Проект"])
def test_export_layout_separates_packaging(tmp_path, project_folder):
    pallet, package = create_layout(tmp_path, project_folder, True)
    root = tmp_path / project_folder
    assert pallet == root / "Поддон" and pallet.is_dir()
    assert package == root / "УЧ-Поддон" and package.is_dir()


def test_export_layout_without_equipment_does_not_create_packaging(tmp_path):
    pallet, package = create_layout(tmp_path, "Проект", False)
    assert pallet.is_dir()
    assert package is None
    assert not (tmp_path / "Проект" / "УЧ-Поддон").exists()


def test_export_layout_preserves_existing_folders(tmp_path):
    existing = tmp_path / "УЧ-Поддон"
    existing.mkdir()
    (existing / "important.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(FileExistsError):
        create_layout(tmp_path, "", True)
    assert (existing / "important.txt").read_text(encoding="utf-8") == "keep"
    assert not (tmp_path / "Поддон").exists()


@pytest.mark.parametrize("name", ["..", "../outside", "CON", "name."])
def test_export_layout_rejects_invalid_project_names(tmp_path, name):
    with pytest.raises(ValueError):
        create_layout(tmp_path, name, False)
