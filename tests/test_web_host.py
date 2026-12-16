import json
from pathlib import Path
from urllib.request import urlopen

import pytest

from palletlab.desktop.web_host import WebApplicationApi, _StepAssetServer, _WebSettings, _frontend_content_type


def test_frontend_mime_types_do_not_depend_on_windows_registry(monkeypatch) -> None:
    monkeypatch.setattr("palletlab.desktop.web_host.mimetypes.guess_type", lambda _name: ("text/plain", None))
    assert _frontend_content_type(Path("index.html")) == "text/html"
    assert _frontend_content_type(Path("index.js")) == "text/javascript"
    assert _frontend_content_type(Path("module.MJS")) == "text/javascript"
    assert _frontend_content_type(Path("style.css")) == "text/css"
    assert _frontend_content_type(Path("other.bin")) == "text/plain"


def test_asset_server_forbids_webview_caching_of_frontend_and_step_files(tmp_path) -> None:
    root = tmp_path / "dist"
    root.mkdir()
    (root / "index.html").write_text("<html></html>", encoding="utf-8")
    step = tmp_path / "model.step"
    step.write_text("ISO-10303-21;", encoding="utf-8")

    server = _StepAssetServer()
    base_url = server.set_frontend_root(root)
    step_url = server.register(step)
    try:
        with urlopen(base_url) as frontend:  # noqa: S310 - loopback URL built by the server under test
            assert frontend.headers["Cache-Control"] == "no-store"
        with urlopen(step_url) as served_step:  # noqa: S310 - loopback URL built by the server under test
            assert served_step.headers["Cache-Control"] == "no-store"
    finally:
        server._server.shutdown()
        server._server.server_close()


def test_asset_server_keeps_original_bundle_during_rebuild(tmp_path) -> None:
    root = tmp_path / "dist"
    assets = root / "assets"
    assets.mkdir(parents=True)
    (root / "index.html").write_text("old index", encoding="utf-8")
    chunk = assets / "model-old.js"
    chunk.write_text("old module", encoding="utf-8")
    server = _StepAssetServer()
    base_url = server.set_frontend_root(root)
    try:
        chunk.unlink()
        (root / "index.html").write_text("new index", encoding="utf-8")
        with urlopen(base_url) as response:  # noqa: S310 - loopback URL built by the server under test
            assert response.read() == b"old index"
        with urlopen(base_url + "assets/model-old.js") as response:  # noqa: S310 - loopback URL built by the server under test
            assert response.read() == b"old module"
    finally:
        server._server.shutdown()
        server._server.server_close()


def test_web_application_api_reports_compatible_snapshot_version() -> None:
    status = WebApplicationApi().status()

    assert status["application"] == "PalletLab"
    assert status["snapshotVersion"] == 1


def test_viewport_error_diagnostic_is_local_and_bounded(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    api = WebApplicationApi()
    assert api.report_viewport_error("Error: example\nComponent stack") == {"ok": True}
    log = tmp_path / "PalletLab" / "viewport-error.log"
    assert log.read_text(encoding="utf-8") == "Error: example\nComponent stack"
    assert api.report_viewport_error("x" * 16001) == {"ok": False}
    assert log.read_text(encoding="utf-8") == "Error: example\nComponent stack"


def test_editor_event_records_values_and_rejects_invalid_data(caplog) -> None:
    api = WebApplicationApi()
    with caplog.at_level("INFO", logger="palletlab.editor"):
        assert api.report_editor_event("project.change", {"rounding": {"before": 5, "after": 50}}) == {"ok": True}
    assert '"after":50' in caplog.text
    assert api.report_editor_event("unknown", {}) == {"ok": False}
    assert api.report_editor_event("project.change", {"payload": "x" * 250_001}) == {"ok": False}


def test_beam_edit_logs_selection_and_section_without_project(monkeypatch, caplog) -> None:
    api = WebApplicationApi()
    monkeypatch.setattr("palletlab.desktop.web_host.ApplicationService.change_beam_sections",
                        lambda _self, _project, _selection, _section: {"ok": True})
    with caplog.at_level("INFO", logger="palletlab.operations"):
        result = api.change_beam_sections({"secret": "project-content"}, {"layer-1": [2]}, {"height": 70, "width": 50})
    assert result == {"ok": True}
    assert "beam.change_section.start" in caplog.text
    assert '"layer-1": [2]' in caplog.text
    assert '"height": 70' in caplog.text
    assert "beam.change_section.completed" in caplog.text
    assert "project-content" not in caplog.text


def test_section_preview_matches_commit_without_changing_project_or_logging_edit(caplog) -> None:
    api = WebApplicationApi()
    project = api.default_project()
    original = json.dumps(project, sort_keys=True)
    with caplog.at_level("INFO", logger="palletlab.operations"):
        preview = api.preview_beam_sections(project, {"length": [1]}, {"height": 100, "width": 75})
    assert preview["ok"], preview
    assert json.dumps(project, sort_keys=True) == original
    assert "beam.change_section" not in caplog.text
    applied = api.change_beam_sections(project, {"length": [1]}, {"height": 100, "width": 75})
    assert preview["snapshot"]["pallet"] == applied["snapshot"]["pallet"]


def test_array_preview_matches_commit_without_recording_an_edit(caplog) -> None:
    api = WebApplicationApi()
    project = api.default_project()
    original = json.dumps(project, sort_keys=True)
    source = {"layerId": "length", "layerIndex": 1}
    options = {"count": 2, "direction": "positive", "mode": "target",
               "targets": [{"layerId": "length", "layerIndex": 2}]}
    with caplog.at_level("INFO", logger="palletlab.operations"):
        preview = api.preview_array_beams(project, source, options)
    assert preview["ok"], preview
    assert json.dumps(project, sort_keys=True) == original
    assert "beam.array" not in caplog.text
    applied = api.array_beams(project, source, options)
    assert preview["snapshot"]["pallet"] == applied["snapshot"]["pallet"]


def test_restore_step_uses_import_service_and_reports_missing_path(monkeypatch, tmp_path) -> None:
    api = WebApplicationApi()
    source = str(tmp_path / "model.step")
    monkeypatch.setattr(api._step_imports, "start", lambda path: {"ok": True, "path": path})
    assert api.restore_step_model(source) == {"ok": True, "path": source}
    assert not api.restore_step_model("")["ok"]


def test_web_api_uses_a_native_folder_choice_for_kompas_export(monkeypatch, tmp_path) -> None:
    api = WebApplicationApi()
    project = {"project": "payload"}
    monkeypatch.setattr(api, "_choose_directory", lambda _title: str(tmp_path))
    monkeypatch.setattr(
        "palletlab.desktop.web_host.ApplicationService.export_kompas",
        lambda _service, received_project, directory, include_assembly, _include_export_model: {
            "ok": True, "project": received_project, "directory": directory, "include_assembly": include_assembly,
        },
    )

    response = api.export_kompas(project)

    assert response == {
        "ok": True, "project": project, "directory": str(tmp_path), "include_assembly": True,
    }


def test_web_api_selects_export_directory(monkeypatch, tmp_path) -> None:
    api = WebApplicationApi()
    monkeypatch.setattr(api, "_choose_directory", lambda _title: str(tmp_path))

    assert api.choose_export_directory() == {"ok": True, "path": str(tmp_path)}


def test_web_api_uses_the_export_directory_from_the_modal(monkeypatch, tmp_path) -> None:
    api = WebApplicationApi()
    project = {"project": "payload"}
    monkeypatch.setattr(api, "_choose_directory", lambda _title: pytest.fail("unexpected directory dialog"))
    received = []
    monkeypatch.setattr(
        "palletlab.desktop.web_host.ApplicationService.export_kompas",
        lambda _service, received_project, directory, include_assembly, _include_export_model: received.append(
            (received_project, directory, include_assembly)
        ) or {"ok": True},
    )

    response = api.export_kompas(project, False, str(tmp_path))

    assert response == {"ok": True}
    assert received == [(project, str(tmp_path), False)]


def test_web_api_passes_pallet_model_selection_to_kompas_export(monkeypatch, tmp_path) -> None:
    api = WebApplicationApi()
    monkeypatch.setattr(api, "_choose_directory", lambda _title: str(tmp_path))
    received = []
    monkeypatch.setattr(
        "palletlab.desktop.web_host.ApplicationService.export_kompas",
        lambda _service, _project, _directory, include_assembly, _include_export_model: received.append(include_assembly) or {"ok": True},
    )

    response = api.export_kompas({"project": "payload"}, include_assembly=False)

    assert response == {"ok": True}
    assert received == [False]


def test_web_api_passes_export_model_selection_to_kompas_export(monkeypatch, tmp_path) -> None:
    api = WebApplicationApi()
    received = []
    monkeypatch.setattr(
        "palletlab.desktop.web_host.ApplicationService.export_kompas",
        lambda _service, _project, _directory, include_assembly, include_export_model: (
            received.append((include_assembly, include_export_model)) or {"ok": True}
        ),
    )

    response = api.export_kompas({"project": "payload"}, True, str(tmp_path), True)

    assert response == {"ok": True}
    assert received == [(True, True)]


@pytest.mark.parametrize("cad", ["kompas", "solidworks"])
def test_web_api_passes_history_to_structured_export(monkeypatch, tmp_path, cad) -> None:
    api = WebApplicationApi()
    received = []
    history = {"undo": [{"snapshot": 1}], "redo": []}
    monkeypatch.setattr(f"palletlab.desktop.web_host.ApplicationService.export_{cad}",
                        lambda _service, *args, **kwargs: received.append(kwargs) or {"ok": True})
    if cad == "kompas":
        response = api.export_kompas({}, True, str(tmp_path), False, "Проект", history)
    else:
        response = api.export_solidworks({}, {}, True, str(tmp_path), False, "Проект", history)
    assert response["ok"]
    assert received[0]["history"] == history


@pytest.mark.parametrize("cad", ["kompas", "solidworks"])
def test_exported_project_is_added_to_recent_projects(monkeypatch, tmp_path, cad) -> None:
    api = WebApplicationApi()
    api._settings = _WebSettings(tmp_path / "settings.json")
    project_path = tmp_path / "Поддон_3100x1800.palletlab.json"
    project_path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(f"palletlab.desktop.web_host.ApplicationService.export_{cad}",
                        lambda _service, *args, **kwargs: {"ok": True, "projectPath": str(project_path)})
    if cad == "kompas":
        response = api.export_kompas({}, True, str(tmp_path), False, "")
    else:
        response = api.export_solidworks({}, {}, True, str(tmp_path), False, "")
    assert response["ok"]
    assert api.recent_projects()[0]["path"] == str(project_path)


def test_web_api_passes_pallet_model_selection_to_solidworks_export(monkeypatch, tmp_path) -> None:
    api = WebApplicationApi()
    options = {"partTemplate": "part.prtdot"}
    monkeypatch.setattr(api, "_choose_directory", lambda _title: str(tmp_path))
    received = []
    monkeypatch.setattr(
        "palletlab.desktop.web_host.ApplicationService.export_solidworks",
        lambda _service, _project, _directory, _options, include_assembly, _include_export_model: (
            received.append(include_assembly) or {"ok": True}
        ),
    )

    response = api.export_solidworks({"project": "payload"}, options, include_assembly=False)

    assert response == {"ok": True}
    assert received == [False]


def test_web_api_passes_export_model_selection_to_solidworks_export(monkeypatch, tmp_path) -> None:
    api = WebApplicationApi()
    received = []
    monkeypatch.setattr(
        "palletlab.desktop.web_host.ApplicationService.export_solidworks",
        lambda _service, _project, _directory, _options, include_assembly, include_export_model: (
            received.append((include_assembly, include_export_model)) or {"ok": True}
        ),
    )

    response = api.export_solidworks({"project": "payload"}, {}, True, str(tmp_path), True)

    assert response == {"ok": True}
    assert received == [(True, True)]


def test_web_api_uses_the_modal_directory_for_solidworks(monkeypatch, tmp_path) -> None:
    api = WebApplicationApi()
    project = {"project": "payload"}
    options = {"partTemplate": "part.prtdot"}
    monkeypatch.setattr(api, "_choose_directory", lambda _title: pytest.fail("unexpected directory dialog"))
    received = []
    monkeypatch.setattr(
        "palletlab.desktop.web_host.ApplicationService.export_solidworks",
        lambda _service, received_project, directory, received_options, include_assembly, _include_export_model: received.append(
            (received_project, directory, received_options, include_assembly)
        ) or {"ok": True},
    )

    response = api.export_solidworks(project, options, False, str(tmp_path))

    assert response == {"ok": True}
    assert received == [(project, str(tmp_path), options, False)]


def test_web_api_returns_one_solidworks_template_path(monkeypatch, tmp_path) -> None:
    api = WebApplicationApi()
    part = tmp_path / "part.prtdot"
    monkeypatch.setattr(api, "_choose_file", lambda mode: str(part) if mode == "solidworks_part" else None)

    response = api.select_solidworks_template("part")

    assert response == {"ok": True, "path": str(part)}


def test_web_api_returns_solidworks_drawing_template_path(monkeypatch, tmp_path) -> None:
    api = WebApplicationApi()
    drawing = tmp_path / "drawing.drwdot"
    monkeypatch.setattr(api, "_choose_file", lambda mode: str(drawing) if mode == "solidworks_drawing" else None)

    assert api.select_solidworks_template("drawing") == {"ok": True, "path": str(drawing)}


def test_web_api_rejects_an_unknown_solidworks_template_type() -> None:
    assert WebApplicationApi().select_solidworks_template("invalid") == {
        "ok": False,
        "error": "Некорректный тип шаблона SolidWorks.",
    }


def test_web_settings_persist_solidworks_options(tmp_path) -> None:
    path = tmp_path / "web_settings.json"
    options = {
        "partTemplate": r"C:\templates\part.prtdot",
        "assemblyTemplate": r"C:\templates\assembly.asmdot",
        "drawingTemplate": r"C:\templates\drawing.drwdot",
        "materialLibrary": r"C:\materials\solidworks materials.sldmat",
        "materialName": "Pine",
    }

    assert _WebSettings(path).save_solidworks_options(options) is True
    assert _WebSettings(path).solidworks_options() == options


def test_web_settings_migrate_legacy_solidworks_drawing_template(tmp_path) -> None:
    path = tmp_path / "web_settings.json"
    path.write_text(json.dumps({
        "solidworks": {
            "partTemplate": "part.prtdot",
            "assemblyTemplate": "assembly.asmdot",
            "materialLibrary": "materials.sldmat",
            "materialName": "Pine",
        },
        "drawingTemplates": {"solidworks": "drawing.drwdot"},
    }), encoding="utf-8")

    assert _WebSettings(path).solidworks_options() == {
        "partTemplate": "part.prtdot",
        "assemblyTemplate": "assembly.asmdot",
        "drawingTemplate": "drawing.drwdot",
        "materialLibrary": "materials.sldmat",
        "materialName": "Pine",
    }


def test_web_settings_persist_drawing_templates(tmp_path) -> None:
    path = tmp_path / "web_settings.json"
    settings = _WebSettings(path)

    assert settings.save_drawing_template("solidworks", r"C:\templates\drawing.drwdot") is True
    assert settings.save_drawing_template("kompas", r"C:\templates\drawing.cdt") is True
    assert _WebSettings(path).drawing_templates() == {
        "solidworks": r"C:\templates\drawing.drwdot",
        "kompas": r"C:\templates\drawing.cdt",
    }


def test_web_api_returns_drawing_template_path(monkeypatch, tmp_path) -> None:
    api = WebApplicationApi()
    template = tmp_path / "drawing.cdt"
    monkeypatch.setattr(api, "_choose_file", lambda mode: str(template) if mode == "kompas_drawing" else None)

    assert api.select_drawing_template("kompas") == {"ok": True, "path": str(template)}


def test_web_api_creates_drawings_from_a_native_folder_choice(monkeypatch, tmp_path) -> None:
    api = WebApplicationApi()
    project = {"project": "payload"}
    monkeypatch.setattr(api, "_choose_directory", lambda _title: str(tmp_path))
    monkeypatch.setattr(
        "palletlab.desktop.web_host.ApplicationService.create_drawings",
        lambda _service, *args: {"ok": True, "args": args},
    )

    response = api.create_drawings(project, "kompas", "assembly", "legacy-template.cdt")

    assert response["args"][:6] == (project, "kompas", "assembly", str(tmp_path), None, False)
    assert response["args"][6]["drawingSpecification"] is True


def test_web_api_creates_drawings_in_the_just_exported_folder(monkeypatch, tmp_path) -> None:
    api = WebApplicationApi()
    project = {"project": "payload"}
    choose_directory_calls = []
    monkeypatch.setattr(api, "_choose_directory", lambda title: choose_directory_calls.append(title))
    received = []
    monkeypatch.setattr(
        "palletlab.desktop.web_host.ApplicationService.create_drawings",
        lambda _service, *args: received.append(args) or {"ok": True},
    )

    response = api.create_drawings(project, "kompas", "parts", None, str(tmp_path))

    assert response == {"ok": True}
    assert received[0][:6] == (project, "kompas", "parts", str(tmp_path), None, False)
    assert choose_directory_calls == []


def test_web_api_forwards_export_model_selection_to_drawing_service(monkeypatch, tmp_path) -> None:
    api = WebApplicationApi()
    received = []
    monkeypatch.setattr(
        "palletlab.desktop.web_host.ApplicationService.create_drawings",
        lambda _service, *args: received.append(args) or {"ok": True},
    )

    response = api.create_drawings(
        {"project": "payload"}, "kompas", "assembly", None, str(tmp_path), True
    )

    assert response == {"ok": True}
    assert received[0][:6] == ({"project": "payload"}, "kompas", "assembly", str(tmp_path), None, True)


def test_web_api_uses_saved_solidworks_drawing_template(monkeypatch, tmp_path) -> None:
    api = WebApplicationApi()
    options = {
        "partTemplate": "part.prtdot",
        "assemblyTemplate": "assembly.asmdot",
        "drawingTemplate": "drawing.drwdot",
        "materialLibrary": "materials.sldmat",
        "materialName": "Pine",
    }
    assert api._settings.save_solidworks_options(options)
    monkeypatch.setattr(api, "_choose_directory", lambda _title: str(tmp_path))
    received = []
    monkeypatch.setattr(
        "palletlab.desktop.web_host.ApplicationService.create_drawings",
        lambda _service, *args: received.append(args) or {"ok": True},
    )

    response = api.create_drawings({"project": "payload"}, "solidworks", "assembly", None)

    assert response == {"ok": True}
    assert received[0][:6] == ({"project": "payload"}, "solidworks", "assembly", str(tmp_path), "drawing.drwdot", False)


def test_save_as_uses_distinct_dialog_mode(monkeypatch) -> None:
    api = WebApplicationApi()
    modes = []
    monkeypatch.setattr(api, "_choose_file", lambda mode: modes.append(mode) or None)
    assert api.save_project({}, save_as=True) == {"ok": False, "cancelled": True}
    assert api.save_project({}) == {"ok": False, "cancelled": True}
    assert modes == ["save_as", "save"]


def test_startup_window_preference_persists_and_preserves_settings(tmp_path) -> None:
    path = tmp_path / "settings.json"
    store = _WebSettings(path)
    assert store.application_settings()["showStartupWindow"] is True
    settings = store.application_settings()
    settings["rounding"] = "5"
    assert store.save_application_settings(settings)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["onboardingCompleted"] = True
    payload["recentProjects"] = [{"path": "test", "lastOpened": ""}]
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert not store.set_startup_window_preference("false")
    assert store.set_startup_window_preference(False)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["onboardingCompleted"] is True
    assert saved["recentProjects"] == payload["recentProjects"]
    assert saved["application"] == {**payload["application"], "showStartupWindow": False}
    reloaded = _WebSettings(path)
    assert reloaded.application_settings()["showStartupWindow"] is False
    assert reloaded.set_startup_window_preference(True)
    assert _WebSettings(path).application_settings()["showStartupWindow"] is True


def test_startup_window_preference_defaults_to_enabled_for_existing_settings(tmp_path) -> None:
    path = tmp_path / "settings.json"
    store = _WebSettings(path)
    settings = store.application_settings()
    assert store.save_application_settings(settings)
    payload = json.loads(path.read_text(encoding="utf-8"))
    del payload["application"]["showStartupWindow"]
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert _WebSettings(path).application_settings()["showStartupWindow"] is True
    assert store.set_startup_window_preference(False)
    assert _WebSettings(path).application_settings()["showStartupWindow"] is False


def test_application_settings_persist_and_do_not_replace_cad_settings(tmp_path) -> None:
    store = _WebSettings(tmp_path / "settings.json")
    assert store.save_drawing_template("kompas", "drawing.cdt")
    settings = store.application_settings()
    settings.update({"rounding": "5", "autosaveEnabled": False, "autosaveMinutes": 10,
                     "showDimensions": False, "showGrid": False, "camera": "top",
                     "modelTransparency": 45, "checkUpdates": False})
    assert store.save_application_settings(settings)
    reloaded = _WebSettings(tmp_path / "settings.json")
    assert reloaded.application_settings() == settings
    assert reloaded.drawing_templates() == {"kompas": "drawing.cdt"}
    assert not store.save_application_settings({**settings, "autosaveMinutes": 0})
    assert not store.save_application_settings({**settings, "showGrid": "false"})
    assert not store.save_application_settings({**settings, "modelTransparency": -1})
    assert not store.save_application_settings({**settings, "modelTransparency": 101})
    assert not store.save_application_settings({**settings, "modelTransparency": "45"})
    assert store.application_settings() == settings


def test_onboarding_completion_persists_without_changing_other_settings(tmp_path) -> None:
    path = tmp_path / "settings.json"
    store = _WebSettings(path)
    settings = store.application_settings()
    assert not store.onboarding_completed()
    assert store.save_application_settings(settings)
    assert store.save_drawing_template("kompas", "drawing.cdt")
    assert not _WebSettings(path).onboarding_completed()

    assert store.complete_onboarding()
    reloaded = _WebSettings(path)
    assert reloaded.onboarding_completed()
    assert reloaded.application_settings() == settings
    assert reloaded.drawing_templates() == {"kompas": "drawing.cdt"}
    assert reloaded.save_application_settings({**settings, "rounding": "5"})
    assert _WebSettings(path).onboarding_completed()


def test_onboarding_completion_reports_write_failure(tmp_path, monkeypatch) -> None:
    store = _WebSettings(tmp_path / "settings.json")
    def fail_write(_payload):
        raise OSError("write failed")
    monkeypatch.setattr(store, "_write", fail_write)
    assert not store.complete_onboarding()
    assert not store.onboarding_completed()


def test_import_onboarding_completion_is_independent_and_persistent(tmp_path) -> None:
    path = tmp_path / "settings.json"
    store = _WebSettings(path)
    assert not store.onboarding_completed()
    assert not store.import_onboarding_completed()
    assert store.complete_onboarding()
    assert not store.import_onboarding_completed()
    assert store.complete_import_onboarding()
    reloaded = _WebSettings(path)
    assert reloaded.onboarding_completed()
    assert reloaded.import_onboarding_completed()
    assert reloaded.save_application_settings(reloaded.application_settings())
    assert _WebSettings(path).import_onboarding_completed()


def test_release_notes_only_show_for_an_update_and_remain_pending(tmp_path) -> None:
    path = tmp_path / "settings.json"
    fresh = _WebSettings(path)
    assert fresh.release_notes_status("0.5.0-beta", True) == {"ok": True, "legacyUser": False, "show": False}
    assert not _WebSettings(path).release_notes_status("0.5.0-beta", True)["show"]
    updated = _WebSettings(path)
    assert updated.release_notes_status("0.6.0-beta", True)["show"]
    assert _WebSettings(path).release_notes_status("0.6.0-beta", True)["show"]
    assert updated.complete_release_notes("0.6.0-beta")
    assert not _WebSettings(path).release_notes_status("0.6.0-beta", True)["show"]
    assert not _WebSettings(path).release_notes_status("0.5.0-beta", True)["show"]
    assert not _WebSettings(path).release_notes_status("0.6.0-beta", True)["show"]


def test_release_notes_migrate_existing_install_and_skip_missing_content(tmp_path) -> None:
    path = tmp_path / "settings.json"
    old = _WebSettings(path)
    assert old.save_application_settings(old.application_settings())
    migrated = _WebSettings(path)
    assert migrated.release_notes_status("0.5.0-beta", True) == {"ok": True, "legacyUser": True, "show": True}
    assert _WebSettings(path).release_notes_status("0.5.0-beta", True)["show"]
    assert not _WebSettings(path).release_notes_status("0.6.0-beta", False)["show"]
    assert not _WebSettings(path).release_notes_status("0.6.0-beta", True)["show"]


def test_release_notes_failed_write_does_not_report_completion(tmp_path, monkeypatch) -> None:
    store = _WebSettings(tmp_path / "settings.json")
    def fail_write(_payload):
        raise OSError("write failed")
    monkeypatch.setattr(store, "_write", fail_write)
    assert not store.release_notes_status("0.5.0-beta", True)["ok"]
    assert not store.complete_release_notes("0.5.0-beta")


def test_shortcuts_persist_with_application_settings(tmp_path) -> None:
    path = tmp_path / "settings.json"
    store = _WebSettings(path)
    settings = store.application_settings()
    assert "shortcuts" not in settings
    settings["shortcuts"] = {"open": "Alt+KeyO", "fit": "KeyQ"}
    assert store.save_application_settings(settings)
    assert _WebSettings(path).application_settings()["shortcuts"] == settings["shortcuts"]


def test_recent_projects_preserve_order_and_remove_only_list_entries(tmp_path) -> None:
    settings_path = tmp_path / "settings.json"
    first = tmp_path / "first.palletlab.json"
    second = tmp_path / "second.palletlab.json"
    first.write_text("first", encoding="utf-8")
    second.write_text("second", encoding="utf-8")
    store = _WebSettings(settings_path)
    assert store.remember_recent_project(str(first))
    assert store.remember_recent_project(str(second))
    assert store.remember_recent_project(str(first))
    entries = _WebSettings(settings_path).recent_projects()
    assert [entry["name"] for entry in entries] == [first.name, second.name]
    assert all(entry["available"] is True and entry["lastOpened"] for entry in entries)
    second.unlink()
    assert _WebSettings(settings_path).recent_projects()[1]["available"] is False
    assert store.remove_recent_project(str(second))
    assert [entry["path"] for entry in _WebSettings(settings_path).recent_projects()] == [str(first)]
    assert first.read_text(encoding="utf-8") == "first"


def test_new_project_does_not_save_over_previous_project(tmp_path, monkeypatch) -> None:
    api = WebApplicationApi()
    api._settings = _WebSettings(tmp_path / "settings.json")
    old_path = tmp_path / "old.palletlab.json"
    new_path = tmp_path / "new.palletlab.json"
    api._project_path = str(old_path)
    monkeypatch.setattr(api, "_choose_file", lambda _mode: str(new_path))
    assert api.new_project()["ok"]
    assert api.save_project(api.default_project())["ok"]
    assert new_path.is_file()
    assert not old_path.exists()


def test_recent_project_open_requires_recorded_path_and_keeps_current_on_error(tmp_path, monkeypatch) -> None:
    api = WebApplicationApi()
    api._settings = _WebSettings(tmp_path / "settings.json")
    path = tmp_path / "missing.palletlab.json"
    assert not api.open_recent_project(str(path))["ok"]
    assert api._settings.remember_recent_project(str(path))
    api._project_path = "current.palletlab.json"
    assert not api.open_recent_project(str(path))["ok"]
    assert api._project_path == "current.palletlab.json"


def test_open_and_save_add_only_successful_projects_to_recents(tmp_path, monkeypatch) -> None:
    api = WebApplicationApi()
    api._settings = _WebSettings(tmp_path / "settings.json")
    path = tmp_path / "project.palletlab.json"
    monkeypatch.setattr(api, "_choose_file", lambda _mode: str(path))
    project = api.default_project()
    assert api.save_project(project, True)["ok"]
    assert api.recent_projects()[0]["path"] == str(path)
    api._project_path = None
    assert api.open_recent_project(str(path))["ok"]
    assert api._project_path == str(path)
    assert len(api.recent_projects()) == 1


def test_export_directory_defaults_to_desktop_and_migrates_existing_settings(tmp_path, monkeypatch) -> None:
    import json

    monkeypatch.setattr(_WebSettings, "_desktop_directory", staticmethod(lambda: "redirected desktop"))
    path = tmp_path / "settings.json"
    store = _WebSettings(path)
    defaults = store.application_settings()
    assert defaults["exportDirectory"] == "redirected desktop"
    legacy = {key: value for key, value in defaults.items() if key != "exportDirectory"}
    legacy["rounding"] = "5"
    path.write_text(json.dumps({"application": legacy}), encoding="utf-8")
    migrated = store.application_settings()
    assert migrated == {**legacy, "exportDirectory": "redirected desktop"}
    migrated["exportDirectory"] = str(tmp_path / "exports")
    assert store.save_application_settings(migrated)
    assert _WebSettings(path).application_settings() == migrated
    assert not store.save_application_settings({**migrated, "exportDirectory": 42})


def test_web_autosave_survives_settings_instances_and_is_clearable(tmp_path) -> None:
    from palletlab.application.service import ApplicationService

    path = tmp_path / "settings.json"
    project = ApplicationService().default_project()
    store = _WebSettings(path)
    assert store.save_recovery_project(project)
    assert _WebSettings(path).recovery_project() == project
    assert not store.save_recovery_project({})
    assert store.recovery_project() == project
    assert store.clear_recovery_project()
    assert store.recovery_project() is None


def test_open_contact_uses_default_application_and_rejects_unsafe_addresses(monkeypatch) -> None:
    opened = []
    monkeypatch.setattr("palletlab.desktop.web_host.webbrowser.open", lambda url: opened.append(url) or True)
    api = WebApplicationApi()
    assert api.open_contact("repository", "https://example.com/project")["ok"]
    assert api.open_contact("email", "user+work@example.com")["ok"]
    assert opened == ["https://example.com/project", "mailto:user%2Bwork@example.com"]
    for kind, value in [("repository", "file:///secret"), ("repository", "https://user@host/"),
                        ("email", "user@example.com?body=hello"), ("email", "user@example.com\nBcc:other@example.com"),
                        ("invalid", "https://example.com")]:
        assert not api.open_contact(kind, value)["ok"]
    monkeypatch.setattr("palletlab.desktop.web_host.webbrowser.open", lambda _url: False)
    assert not api.open_contact("repository", "https://example.com")["ok"]


def test_copy_contact_uses_unicode_clipboard_and_reports_failure(monkeypatch) -> None:
    import sys
    from types import SimpleNamespace

    calls = []
    clipboard = SimpleNamespace(
        CF_UNICODETEXT=13,
        OpenClipboard=lambda: calls.append("open"),
        EmptyClipboard=lambda: calls.append("empty"),
        SetClipboardText=lambda value, kind: calls.append((value, kind)),
        CloseClipboard=lambda: calls.append("close"),
    )
    monkeypatch.setitem(sys.modules, "win32clipboard", clipboard)
    api = WebApplicationApi()
    assert api.copy_text("адрес@example.com")["ok"]
    assert calls == ["open", "empty", ("адрес@example.com", 13), "close"]
    assert not api.copy_text("")["ok"]
    def fail(_value, _kind):
        raise OSError("clipboard unavailable")
    clipboard.SetClipboardText = fail
    assert not api.copy_text("test@example.com")["ok"]
    assert calls[-1] == "close"


def test_combined_settings_save_is_atomic_and_preserves_drawing_templates(tmp_path) -> None:
    store = _WebSettings(tmp_path / "settings.json")
    assert store.save_drawing_template("kompas", "drawing.cdt")
    settings = store.application_settings()
    solidworks = {"partTemplate": "part.prtdot", "assemblyTemplate": "assembly.asmdot",
                  "drawingTemplate": "", "materialLibrary": "materials.sldmat", "materialName": "Pine"}
    assert store.save_program_settings(settings, solidworks)
    new_settings = {**settings, "rounding": "5"}
    assert not store.save_program_settings(new_settings, {**solidworks, "materialName": ""})
    assert store.application_settings() == settings
    assert store.solidworks_options() == solidworks
    assert store.save_program_settings(new_settings, None)
    reloaded = _WebSettings(tmp_path / "settings.json")
    assert reloaded.application_settings() == new_settings
    assert reloaded.solidworks_options() == solidworks
    assert reloaded.drawing_templates() == {"kompas": "drawing.cdt"}


def test_solidworks_materials_load_saved_library(monkeypatch) -> None:
    monkeypatch.setattr("palletlab.desktop.web_host.available_materials", lambda path: ("Pine", "Oak"))
    api = WebApplicationApi()
    assert api.solidworks_materials("materials.sldmat") == {"ok": True, "materials": ["Pine", "Oak"]}
    assert not api.solidworks_materials("")["ok"]


def test_normal_exit_discards_recovery_and_rejects_late_autosaves(tmp_path) -> None:
    store = _WebSettings(tmp_path / "settings.json")
    project = WebApplicationApi().default_project()
    assert store.save_recovery_project(project)
    assert store.finish_recovery_session()
    assert not store.save_recovery_project(project)
    assert _WebSettings(tmp_path / "settings.json").recovery_project() is None


def test_web_host_clears_recovery_only_after_normal_exit(monkeypatch, tmp_path) -> None:
    import sys
    from types import SimpleNamespace
    from palletlab.desktop import web_host

    events = []
    class FakeApi:
        def __init__(self):
            self._settings = SimpleNamespace(finish_recovery_session=lambda: events.append("clean"))
        def frontend_url(self, _root):
            return "http://localhost/"
        def attach_window(self, _window):
            pass

    start_options = {}
    fake_webview = SimpleNamespace(
        create_window=lambda *_args, **_kwargs: object(),
        start=lambda **kwargs: start_options.update(kwargs),
    )
    monkeypatch.setattr(web_host, "WebApplicationApi", FakeApi)
    monkeypatch.setattr(web_host, "frontend_entrypoint", lambda: tmp_path / "index.html")
    monkeypatch.setitem(sys.modules, "webview", fake_webview)
    web_host.run_web_application()
    assert events == ["clean"]
    assert Path(start_options["icon"]).name == "icon.ico"
    assert Path(start_options["icon"]).is_file()

    events.clear()
    def crash(**_kwargs):
        raise RuntimeError("webview failed")
    fake_webview.start = crash
    with pytest.raises(RuntimeError, match="webview failed"):
        web_host.run_web_application()
    assert events == []


def test_drawing_preferences_persist_and_defaults(tmp_path) -> None:
    store = _WebSettings(tmp_path / "settings.json")
    settings = store.application_settings()
    assert settings["drawingSpecification"] is True
    assert settings["drawingRequirements"] is True
    settings.update(drawingSpecification=False, drawingRequirements=False,
                    partRequirements="Part\nSecond line", assemblyRequirements="Assembly")
    assert store.save_application_settings(settings)
    saved = store.application_settings()
    assert saved["drawingSpecification"] is False
    assert saved["drawingRequirements"] is False
    assert saved["partRequirements"] == "Part\nSecond line"
    assert saved["assemblyRequirements"] == "Assembly"


def test_beam_sections_persist_and_validate(tmp_path) -> None:
    store = _WebSettings(tmp_path / "settings.json")
    settings = store.application_settings()
    assert settings["beamSections"] == [
        {"height": 70, "width": 50},
        {"height": 25, "width": 100},
        {"height": 100, "width": 100},
        {"height": 100, "width": 200},
    ]

    custom_sections = [{"height": 40, "width": 120}, {"height": 60.5, "width": 80}]
    assert store.save_application_settings({**settings, "beamSections": custom_sections})
    assert store.application_settings()["beamSections"] == custom_sections

    assert not store.save_application_settings({**settings, "beamSections": [{"height": 0, "width": 50}]})
    assert not store.save_application_settings({
        **settings,
        "beamSections": [{"height": 50, "width": 50}, {"height": 50, "width": 50}],
    })
    assert store.application_settings()["beamSections"] == custom_sections
