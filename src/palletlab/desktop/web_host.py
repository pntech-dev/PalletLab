"""pywebview host for the compiled React application."""

from __future__ import annotations

from palletlab.exporters.drawings import DEFAULT_ASSEMBLY_REQUIREMENTS, DEFAULT_PART_REQUIREMENTS

import json
import logging
import os
import re
import webbrowser
import sys
import tempfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import mimetypes
from pathlib import Path
from threading import Lock, Thread
from typing import Any
from urllib.parse import quote, urlsplit

from palletlab.application.service import ApplicationService
from palletlab.application.cad_discovery import discover_solidworks_paths
from palletlab.application.step_import_service import StepImportService
from palletlab.application.update_manager import UpdateManager
from palletlab.application.snapshots import SNAPSHOT_VERSION
from palletlab.core.persistence import ProjectPersistenceError, project_from_dict
from palletlab.exporters.solidworks import SolidWorksMaterialLibraryError, available_materials
from palletlab.version import __version__
from palletlab.logging_setup import log_edit_operation, log_operation


class WebApplicationApi:
    """Minimal bridge exposed to JavaScript while application commands migrate."""

    def __init__(self) -> None:
        self._window: Any | None = None
        self._step_imports = StepImportService()
        self._updates = UpdateManager()
        self._assets = _StepAssetServer()
        self._settings = _WebSettings()
        self._project_path: str | None = None

    def attach_window(self, window: Any) -> None:
        self._window = window

    def frontend_url(self, root: Path) -> str:
        """Serve the bundled frontend from the same origin as STEP buffers."""
        return self._assets.set_frontend_root(root)

    def status(self) -> dict[str, Any]:
        """Return a dependency-free handshake for the frontend shell."""
        return {"application": "PalletLab", "version": __version__, "snapshotVersion": SNAPSHOT_VERSION}

    def report_viewport_error(self, details: object) -> dict[str, bool]:
        """Keep the latest 3D rendering exception locally for troubleshooting."""
        if not isinstance(details, str) or not details or len(details) > 16000:
            return {"ok": False}
        logging.getLogger("palletlab.viewport").error("viewport.failed details=%s", details)
        try:
            root = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache")) / "PalletLab"
            root.mkdir(parents=True, exist_ok=True)
            (root / "viewport-error.log").write_text(details, encoding="utf-8")
        except OSError:
            return {"ok": False}
        return {"ok": True}

    def report_editor_event(self, event: object, data: object) -> dict[str, bool]:
        """Record bounded editor diagnostics sent by the local web interface."""
        if event not in ("project.state", "project.change", "tool.state", "tool.action") or not isinstance(data, dict):
            return {"ok": False}
        try:
            payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        except (TypeError, ValueError, RecursionError):
            return {"ok": False}
        if len(payload) > 250_000:
            return {"ok": False}
        logging.getLogger("palletlab.editor").info("%s data=%s", event, payload)
        return {"ok": True}

    def copy_text(self, value: object) -> dict[str, object]:
        """Copy a contact value through the Windows clipboard."""
        if not isinstance(value, str) or not value.strip() or len(value) > 2048:
            return {"ok": False, "error": "Нет данных для копирования."}
        try:
            import win32clipboard

            win32clipboard.OpenClipboard()
            try:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardText(value, win32clipboard.CF_UNICODETEXT)
            finally:
                win32clipboard.CloseClipboard()
        except Exception:
            return {"ok": False, "error": "Не удалось скопировать в буфер обмена."}
        return {"ok": True}

    def open_contact(self, kind: object, value: object) -> dict[str, object]:
        """Open a configured repository URL or address in the default application."""
        if not isinstance(value, str) or not value or len(value) > 2048:
            return {"ok": False, "error": "Адрес не указан."}
        if kind == "repository":
            try:
                parsed = urlsplit(value)
                if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None or parsed.password is not None or any(char.isspace() for char in value):
                    raise ValueError
            except ValueError:
                return {"ok": False, "error": "Некорректный адрес репозитория."}
            target = value
        elif kind == "email":
            if not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", value):
                return {"ok": False, "error": "Некорректный адрес электронной почты."}
            target = "mailto:" + quote(value, safe="@")
        else:
            return {"ok": False, "error": "Неизвестный тип адреса."}
        try:
            if not webbrowser.open(target):
                return {"ok": False, "error": "Не удалось открыть приложение для этого адреса."}
        except Exception:
            return {"ok": False, "error": "Не удалось открыть приложение для этого адреса."}
        return {"ok": True}

    def check_update(self, manual: bool = False) -> dict[str, object]:
        previous = self._updates.last_check_at
        result = self._updates.check(manual=manual is True)
        current = self._updates.last_check_at
        if current and current != previous:
            self._settings.save_last_update_check(current)
        return {**result, "lastCheckedAt": current or self._settings.last_update_check()}

    def update_status(self) -> dict[str, object]:
        return {**self._updates.status(), "lastCheckedAt": self._updates.last_check_at or self._settings.last_update_check()}

    def download_update(self) -> dict[str, object]:
        return self._updates.download()

    def cancel_update(self) -> dict[str, object]:
        return self._updates.cancel()

    def install_update(self) -> dict[str, object]:
        if self._window is None:
            return {"state": "failed", "error": "Окно приложения недоступно."}
        result = self._updates.install()
        if result.get("state") == "installing":
            self._window.destroy()
        return result

    def calculate(self, project: object) -> dict[str, Any]:
        """Calculate a persisted project payload for the React frontend."""
        result = ApplicationService().calculate(project)
        if not result.get("ok"):
            logging.getLogger("palletlab.operations").info("project.calculate.failed")
        return result

    @log_edit_operation("beam.delete")
    def delete_beams(self, project: object, selection: object) -> dict[str, Any]:
        """Apply a web viewport beam selection through the domain controller."""
        return ApplicationService().delete_beams(project, selection)

    @log_edit_operation("beam.change_section")
    def change_beam_sections(self, project: object, selection: object, section: object) -> dict[str, Any]:
        """Change selected beam cross-sections through the domain controller."""
        return ApplicationService().change_beam_sections(project, selection, section)

    def preview_beam_sections(self, project: object, selection: object, section: object) -> dict[str, Any]:
        """Calculate an unsaved cross-section preview without recording an edit."""
        return ApplicationService().change_beam_sections(project, selection, section)

    @log_edit_operation("beam.change_distance")
    def change_beam_distance(self, project: object, target: object, face_distance: object) -> dict[str, Any]:
        """Apply an editable viewport dimension through the domain controller."""
        return ApplicationService().change_beam_distance(project, target, face_distance)

    @log_edit_operation("beam.insert")
    def insert_beam(self, project: object, slot: object, clear_gap: object) -> dict[str, Any]:
        return ApplicationService().insert_beam(project, slot, clear_gap)

    @log_edit_operation("beam.array")
    def array_beams(self, project: object, source: object, options: object) -> dict[str, Any]:
        return ApplicationService().array_beams(project, source, options)

    def preview_array_beams(self, project: object, source: object, options: object) -> dict[str, Any]:
        """Calculate an array preview without recording an edit."""
        service = ApplicationService()
        before = service.calculate(project)
        if not before.get("ok"):
            return before
        preview = service.array_beams(project, source, options)
        if preview.get("ok"):
            preview["originalBeams"] = before["snapshot"]["pallet"]["beams"]
        return preview

    @log_edit_operation("beam.add_manual")
    def add_manual_beam(self, project: object, supports: object, options: object) -> dict[str, Any]:
        return ApplicationService().add_manual_beam(project, supports, options)

    @log_edit_operation("layer.duplicate")
    def duplicate_layer(self, project: object, layer_id: object) -> dict[str, Any]:
        return ApplicationService().duplicate_layer(project, layer_id)

    def recovery_project(self) -> dict[str, object] | None:
        return self._settings.recovery_project()

    def save_recovery_project(self, project: object) -> dict[str, bool]:
        return {"ok": self._settings.save_recovery_project(project)}

    def clear_recovery_project(self) -> dict[str, bool]:
        return {"ok": self._settings.clear_recovery_project()}

    def storage_usage(self) -> dict[str, int]:
        from palletlab.core.storage import prune_logs, storage_usage
        prune_logs()
        return storage_usage()

    def clear_storage(self, category: str) -> dict[str, object]:
        from palletlab.core.storage import clear_storage, storage_usage
        try:
            clear_storage(category)
            return {"ok": True, "usage": storage_usage()}
        except (OSError, ValueError):
            return {"ok": False, "usage": storage_usage()}

    def application_settings(self) -> dict[str, object]:
        return self._settings.application_settings()

    def set_startup_window_preference(self, enabled: object) -> dict[str, bool]:
        return {"ok": self._settings.set_startup_window_preference(enabled)}

    def onboarding_completed(self) -> bool:
        return self._settings.onboarding_completed()

    def complete_onboarding(self) -> dict[str, bool]:
        return {"ok": self._settings.complete_onboarding()}

    def import_onboarding_completed(self) -> bool:
        return self._settings.import_onboarding_completed()

    def complete_import_onboarding(self) -> dict[str, bool]:
        return {"ok": self._settings.complete_import_onboarding()}

    def release_notes_status(self, has_content: object) -> dict[str, bool]:
        return self._settings.release_notes_status(__version__, has_content is True)

    def complete_release_notes(self) -> dict[str, bool]:
        return {"ok": self._settings.complete_release_notes(__version__)}

    def save_application_settings(self, settings: object) -> dict[str, object]:
        return self.save_program_settings(settings, None)

    def save_program_settings(self, settings: object, solidworks: object) -> dict[str, object]:
        if not self._settings.save_program_settings(settings, solidworks):
            return {"ok": False, "error": "Не удалось сохранить настройки программы."}
        from palletlab.core.storage import prune_cache, prune_logs
        prune_cache()
        prune_logs()
        return {"ok": True}

    def default_project(self) -> dict[str, Any]:
        """Provide the temporary frontend with a valid starting project."""
        return ApplicationService().default_project()

    def new_project(self) -> dict[str, bool]:
        self._project_path = None
        return {"ok": True}

    def materials(self) -> list[dict[str, str]]:
        return ApplicationService().materials()

    @log_operation("project.save")
    def save_project(
        self, project: object, save_as: bool = False, history: object | None = None
    ) -> dict[str, Any]:
        path = self._choose_file("save_as" if save_as else "save") if save_as or self._project_path is None else self._project_path
        if path is None:
            return {"ok": False, "cancelled": True}
        response = ApplicationService().save(project, path, history)
        if response.get("ok"):
            self._project_path = path
            self._settings.remember_recent_project(path)
        return response

    @log_operation("project.open")
    def open_project(self) -> dict[str, Any]:
        path = self._choose_file("open")
        if path is None:
            return {"ok": False, "cancelled": True}
        response = ApplicationService().load(path)
        if response.get("ok"):
            self._project_path = path
            self._settings.remember_recent_project(path)
        return response

    def recent_projects(self) -> list[dict[str, object]]:
        return self._settings.recent_projects()

    @log_operation("project.open_recent")
    def open_recent_project(self, path: object) -> dict[str, Any]:
        if not isinstance(path, str) or not any(item["path"] == path for item in self._settings.recent_projects()):
            return {"ok": False, "error": "Проект отсутствует в списке недавних."}
        response = ApplicationService().load(path)
        if response.get("ok"):
            self._project_path = path
            self._settings.remember_recent_project(path)
        return response

    def remove_recent_project(self, path: object) -> dict[str, bool]:
        return {"ok": isinstance(path, str) and self._settings.remove_recent_project(path)}

    def choose_export_directory(self) -> dict[str, Any]:
        directory = self._choose_directory("Выберите папку для сохранения CAD-экспорта")
        return {"ok": False, "cancelled": True} if directory is None else {"ok": True, "path": directory}

    def solidworks_pdm_path(self, directory: object) -> dict[str, Any]:
        if not isinstance(directory, str) or not Path(directory).is_dir():
            return {"ok": False, "error": "Папка экспорта не найдена."}
        from palletlab.exporters.pdm import vault_for_path

        try:
            return {"ok": True, "isPdm": bool(vault_for_path(directory))}
        except Exception:
            logging.getLogger(__name__).exception("pdm.path_check.failed")
            return {"ok": False, "error": "Не удалось определить, относится ли папка к PDM."}

    @log_operation("cad.export_kompas")
    def export_kompas(
        self,
        project: object,
        include_assembly: object = True,
        parent_directory: object = None,
        include_export_model: object = False,
        project_folder: object = None,
        history: object | None = None,
    ) -> dict[str, Any]:
        directory = parent_directory
        if directory is None:
            directory = self._choose_directory("Выберите папку для экспорта КОМПАС-3D")
        if directory is None:
            return {"ok": False, "cancelled": True}
        service = ApplicationService()
        if project_folder is None:
            return service.export_kompas(project, directory, include_assembly, include_export_model)
        response = service.export_kompas(project, directory, include_assembly, include_export_model, project_folder,
                                         **({"history": history} if history is not None else {}))
        self._remember_exported_project(response)
        return response

    def _remember_exported_project(self, response: dict[str, Any]) -> None:
        path = response.get("projectPath")
        if response.get("ok") and isinstance(path, str) and path:
            self._settings.remember_recent_project(path)

    def discover_cad_templates(self, current: object) -> dict[str, Any]:
        return {"ok": True, **discover_solidworks_paths(current)}

    def select_solidworks_template(self, kind: object) -> dict[str, Any]:
        """Select exactly one template for the settings modal."""
        if kind not in {"part", "assembly", "drawing"}:
            return {"ok": False, "error": "Некорректный тип шаблона SolidWorks."}
        path = self._choose_file(f"solidworks_{kind}")
        return {"ok": False, "cancelled": True} if path is None else {"ok": True, "path": path}

    def select_solidworks_material_library(self) -> dict[str, Any]:
        library = self._choose_file("solidworks_material")
        if library is None:
            return {"ok": False, "cancelled": True}
        try:
            names = available_materials(library)
        except SolidWorksMaterialLibraryError as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "materialLibrary": library, "materials": list(names)}

    def solidworks_materials(self, library: object) -> dict[str, Any]:
        if not isinstance(library, str) or not library:
            return {"ok": False, "error": "Не указана библиотека материалов."}
        try:
            return {"ok": True, "materials": list(available_materials(library))}
        except SolidWorksMaterialLibraryError as exc:
            return {"ok": False, "error": str(exc)}

    @log_operation("cad.export_solidworks")
    def export_solidworks(
        self,
        project: object,
        options: object,
        include_assembly: object = True,
        parent_directory: object = None,
        include_export_model: object = False,
        project_folder: object = None,
        history: object | None = None,
    ) -> dict[str, Any]:
        directory = parent_directory
        if directory is None:
            directory = self._choose_directory("Выберите папку для экспорта SolidWorks")
        if directory is None:
            return {"ok": False, "cancelled": True}
        service = ApplicationService()
        notified = False
        def notify_warning(message: str) -> None:
            nonlocal notified
            if self._window is not None:
                payload = json.dumps(message, ensure_ascii=True)
                self._window.evaluate_js(
                    f"window.dispatchEvent(new CustomEvent('palletlab:pdm-warning', {{detail: {payload}}}))"
                )
                notified = True

        if self._window is None:
            response = service.export_solidworks(project, directory, options, include_assembly, include_export_model,
                                                 **({"project_folder": project_folder} if project_folder is not None else {}),
                                                 **({"history": history} if history is not None else {}))
            self._remember_exported_project(response)
            return response
        response = service.export_solidworks(
            project, directory, options, include_assembly, include_export_model, on_warning=notify_warning,
            **({"project_folder": project_folder} if project_folder is not None else {}),
            **({"history": history} if history is not None else {})
        )
        self._remember_exported_project(response)
        return {**response, "warningsNotified": notified}

    def select_drawing_template(self, cad: object) -> dict[str, Any]:
        if cad not in {"solidworks", "kompas"}:
            return {"ok": False, "error": "Некорректная CAD-система."}
        path = self._choose_file(f"{cad}_drawing")
        return {"ok": False, "cancelled": True} if path is None else {"ok": True, "path": path}

    def drawing_settings(self) -> dict[str, Any]:
        return {"ok": True, "templates": self._settings.drawing_templates()}

    def save_drawing_template(self, cad: object, template: object) -> dict[str, Any]:
        if cad not in {"solidworks", "kompas"} or not isinstance(template, str) or not template:
            return {"ok": False, "error": "Некорректные настройки шаблона чертежа."}
        return {"ok": True} if self._settings.save_drawing_template(cad, template) else {
            "ok": False,
            "error": "Не удалось сохранить шаблон чертежа.",
        }

    @log_operation("cad.create_drawings")
    def create_drawings(
        self,
        project: object,
        cad: object,
        scope: object,
        template: object,
        model_directory: object = None,
        include_export_model: object = False,
        structured: object = False,
    ) -> dict[str, Any]:
        if model_directory is None:
            directory = self._choose_directory("Выберите папку экспорта с CAD-моделями")
            if directory is None:
                return {"ok": False, "cancelled": True}
        elif isinstance(model_directory, str) and Path(model_directory).is_dir():
            directory = model_directory
        else:
            return {"ok": False, "error": "Папка экспорта CAD-моделей недоступна."}
        service = ApplicationService()
        if cad == "solidworks" and not template:
            options = self._settings.solidworks_options()
            template = options.get("drawingTemplate") if options else None
        if cad == "kompas":
            template = None
        response = service.create_drawings(project, cad, scope, directory, template, include_export_model,
                                           self._settings.application_settings(),
                                           **({"structured": structured} if structured else {}))
        if not response.get("needsTemplate"):
            return response

        return {
            "ok": False,
            "error": "Не найден шаблон чертежа SolidWorks. Укажите его в Параметры → Параметры CAD.",
        }

    def solidworks_export_settings(self) -> dict[str, Any]:
        """Load web CAD preferences independently of the temporary web origin."""
        return {"ok": True, "options": self._settings.solidworks_options()}

    def save_solidworks_export_settings(self, options: object) -> dict[str, Any]:
        if not self._settings.save_solidworks_options(options):
            return {"ok": False, "error": "Не удалось сохранить настройки экспорта SolidWorks."}
        return {"ok": True}

    def import_step_model(self) -> dict[str, Any]:
        """Choose a source model and start its isolated cached import."""
        path = self._choose_file("step")
        return {"ok": False, "cancelled": True} if path is None else self._step_imports.start(path)

    def restore_step_model(self, path: object) -> dict[str, Any]:
        """Restore a model referenced by a project using the regular import/cache path."""
        if not isinstance(path, str) or not path.strip():
            return {"ok": False, "error": "В проекте не указан путь к STEP-модели."}
        return self._step_imports.start(path)

    def step_import_status(self, operation_id: object) -> dict[str, Any]:
        return self._step_imports.status(operation_id)

    def cancel_step_import(self, operation_id: object) -> dict[str, Any]:
        return self._step_imports.cancel(operation_id)

    def step_model_snapshot(self, operation_id: object) -> dict[str, Any]:
        response = self._step_imports.model_snapshot(operation_id)
        asset_path = response.pop("assetPath", None)
        if response.get("ok") and isinstance(asset_path, str):
            response["assetUrl"] = self._assets.register(Path(asset_path))
        return response

    @log_edit_operation("step.build_pallet")
    def build_step_pallet(self, operation_id: object, project: object, face_index: object) -> dict[str, Any]:
        return self._step_imports.build_pallet(operation_id, project, face_index)

    @log_edit_operation("beam.add_under_support")
    def add_beams_under_support(
        self, operation_id: object, project: object, face_index: object, layer_ids: object,
    ) -> dict[str, Any]:
        return self._step_imports.add_beams_under_support(operation_id, project, face_index, layer_ids)

    def _choose_file(self, mode: str) -> str | None:
        if self._window is None:
            raise RuntimeError("Web window is not ready.")
        import webview

        if getattr(getattr(self._window, "gui", None), "__name__", "").endswith(".winforms"):
            if mode == "save_as":
                return self._choose_save_as_windows()
            if mode == "step":
                return self._choose_step_windows()
        saving = mode in ("save", "save_as")
        selected = self._window.create_file_dialog(
            webview.FileDialog.SAVE if saving else webview.FileDialog.OPEN,
            save_filename="project.palletlab.json" if saving else "",
            file_types=(
                ("3D models (*.step;*.stp;*.sldprt;*.sldasm;*.a3d;*.m3d)",
                 "STEP model (*.step;*.stp)", "SolidWorks model (*.sldprt;*.sldasm)", "KOMPAS-3D model (*.a3d;*.m3d)")
                if mode == "step"
                else ("SolidWorks part template (*.prtdot)",)
                if mode == "solidworks_part"
                else ("SolidWorks assembly template (*.asmdot)",)
                if mode == "solidworks_assembly"
                else ("SolidWorks material library (*.sldmat)",)
                if mode == "solidworks_material"
                else ("SolidWorks drawing template (*.drwdot)",)
                if mode == "solidworks_drawing"
                else ("КОМПАС-3D drawing template (*.cdt)",)
                if mode == "kompas_drawing"
                else ("PalletLab project (*.palletlab.json)",)
            ),
        )
        return str(selected[0]) if selected else None

    def _choose_save_as_windows(self) -> str | None:
        # pywebview's Windows file-dialog API does not expose the title.
        from webview.platforms.winforms import BrowserView, WinForms

        parent = BrowserView.instances.get(self._window.uid)
        if parent is None:
            raise RuntimeError("Web window is not ready.")
        dialog = WinForms.SaveFileDialog()
        try:
            dialog.Title = "Сохранить как"
            dialog.Filter = "PalletLab project (*.palletlab.json)|*.palletlab.json"
            dialog.RestoreDirectory = True
            dialog.FileName = "project.palletlab.json"
            return str(dialog.FileName) if dialog.ShowDialog(parent) == WinForms.DialogResult.OK else None
        finally:
            dialog.Dispose()

    def _choose_step_windows(self) -> str | None:
        # pywebview does not expose the native file-dialog title.
        from webview.platforms.winforms import BrowserView, WinForms

        parent = BrowserView.instances.get(self._window.uid)
        if parent is None:
            raise RuntimeError("Web window is not ready.")
        dialog = WinForms.OpenFileDialog()
        try:
            dialog.Title = "Импорт модели"
            dialog.Filter = ("3D models (*.step;*.stp;*.sldprt;*.sldasm;*.a3d;*.m3d)|*.step;*.stp;*.sldprt;*.sldasm;*.a3d;*.m3d|"
                             "STEP model (*.step;*.stp)|*.step;*.stp|SolidWorks model (*.sldprt;*.sldasm)|*.sldprt;*.sldasm|"
                             "KOMPAS-3D model (*.a3d;*.m3d)|*.a3d;*.m3d")
            dialog.Multiselect = False
            dialog.RestoreDirectory = True
            return str(dialog.FileName) if dialog.ShowDialog(parent) == WinForms.DialogResult.OK else None
        finally:
            dialog.Dispose()

    def _choose_directory(self, title: str) -> str | None:
        if self._window is None:
            raise RuntimeError("Web window is not ready.")
        import webview

        selected = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory="", allow_multiple=False)
        return str(selected[0]) if selected else None


class _WebSettings:
    """Small persistent store for preferences that must survive a new webview URL."""

    _REQUIRED_SOLIDWORKS_KEYS = ("partTemplate", "assemblyTemplate", "materialLibrary", "materialName")
    _KEYS = (*_REQUIRED_SOLIDWORKS_KEYS, "drawingTemplate")

    def __init__(self, path: Path | None = None) -> None:
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache")) / "PalletLab"
        self._path = path or root / "web_settings.json"
        self._settings_existed_at_start = self._path.is_file() or (path is None and self._legacy_qt_settings_exist())
        self._lock = Lock()
        self._recovery_closed = False

    _DEFAULT_BEAM_SECTIONS: tuple[dict[str, float | int], ...] = (
        {"height": 70, "width": 50},
        {"height": 25, "width": 100},
        {"height": 100, "width": 100},
        {"height": 100, "width": 200},
    )

    _DEFAULTS: dict[str, object] = {
        "drawingSpecification": True, "drawingRequirements": True,
        "partRequirements": DEFAULT_PART_REQUIREMENTS, "assemblyRequirements": DEFAULT_ASSEMBLY_REQUIREMENTS,
        "rounding": "50", "autosaveEnabled": True, "autosaveMinutes": 1,
        "showDimensions": True, "showGrid": True, "camera": "isometric",
        "modelTransparency": 80, "checkUpdates": True, "showStartupWindow": True, "cacheLimitMb": 5000, "logLimitMb": 300,
        "beamSections": [dict(item) for item in _DEFAULT_BEAM_SECTIONS],
    }

    @staticmethod
    def _legacy_qt_settings_exist() -> bool:
        # Older desktop releases kept preferences in Qt's Windows registry key.
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\PalletLab\PalletLab"):
                return True
        except (ImportError, OSError):
            return False

    @staticmethod
    def _desktop_directory() -> str:
        try:
            from win32com.shell import shell, shellcon
            return str(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, None, 0))
        except Exception:
            return str(Path.home() / "Desktop")

    @staticmethod
    def _valid_beam_sections(value: object) -> bool:
        import math
        if not isinstance(value, list) or len(value) > 100:
            return False
        seen: set[tuple[float, float]] = set()
        for item in value:
            if not isinstance(item, dict):
                return False
            height, width = item.get("height"), item.get("width")
            if isinstance(height, bool) or isinstance(width, bool):
                return False
            if not isinstance(height, (int, float)) or not isinstance(width, (int, float)):
                return False
            h, w = float(height), float(width)
            if not (math.isfinite(h) and math.isfinite(w)) or not (1 <= h <= 5000) or not (1 <= w <= 5000):
                return False
            if (h, w) in seen:
                return False
            seen.add((h, w))
        return True

    @staticmethod
    def _copy_beam_sections(value: object) -> list[dict[str, float | int]]:
        if not isinstance(value, list):
            return []
        return [{"height": item["height"], "width": item["width"]} for item in value]

    @classmethod
    def _valid_settings(cls, value: object) -> bool:
        transparency = value.get("modelTransparency", cls._DEFAULTS["modelTransparency"]) if isinstance(value, dict) else None
        return (isinstance(value, dict)
                and value.get("rounding") in ("50", "5", "none")
                and value.get("camera") in ("isometric", "top", "front", "side")
                and isinstance(value.get("exportDirectory", ""), str)
                and all(type(value.get(key)) is bool for key in ("autosaveEnabled", "showDimensions", "showGrid", "checkUpdates"))
                and all(type(value.get(key, True)) is bool for key in ("drawingSpecification", "drawingRequirements"))
                and all(isinstance(value.get(key, ""), str) for key in ("partRequirements", "assemblyRequirements"))
                and type(value.get("showStartupWindow", True)) is bool
                and type(value.get("autosaveMinutes")) is int and 1 <= value["autosaveMinutes"] <= 1440
                and type(transparency) is int and 0 <= transparency <= 100
                and type(value.get("cacheLimitMb", 5000)) is int
                and 100 <= value.get("cacheLimitMb", 5000) <= 50000
                and type(value.get("logLimitMb", 300)) is int
                and 1 <= value.get("logLimitMb", 300) <= 50000
                and cls._valid_beam_sections(value.get("beamSections", cls._DEFAULTS["beamSections"])))

    def application_settings(self) -> dict[str, object]:
        with self._lock:
            try:
                payload = json.loads(self._path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                payload = {}
        value = payload.get("application") if isinstance(payload, dict) else None
        defaults = {**self._DEFAULTS, "exportDirectory": self._desktop_directory()}
        if self._valid_settings(value):
            result = {key: value.get(key, default) for key, default in defaults.items()}
            result["beamSections"] = self._copy_beam_sections(result["beamSections"])
            if isinstance(value.get("shortcuts"), dict):
                result["shortcuts"] = value["shortcuts"]
            return result
        defaults["beamSections"] = self._copy_beam_sections(defaults["beamSections"])
        return defaults

    def save_application_settings(self, value: object) -> bool:
        return self.save_program_settings(value, None)

    def set_startup_window_preference(self, enabled: object) -> bool:
        if type(enabled) is not bool:
            return False
        with self._lock:
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    payload = json.loads(self._path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    payload = {}
                if not isinstance(payload, dict):
                    payload = {}
                application = payload.get("application")
                if not self._valid_settings(application):
                    application = {**self._DEFAULTS, "exportDirectory": self._desktop_directory()}
                application["showStartupWindow"] = enabled
                payload["application"] = application
                self._write(payload)
                return True
            except OSError:
                return False

    def recent_projects(self) -> list[dict[str, object]]:
        with self._lock:
            try:
                payload = json.loads(self._path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return []
        entries = payload.get("recentProjects", []) if isinstance(payload, dict) else []
        if not isinstance(entries, list):
            return []
        result = []
        for item in entries[:20]:
            if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not item["path"]:
                continue
            path = Path(item["path"])
            try:
                available = path.is_file()
            except (OSError, ValueError):
                available = False
            opened = item.get("lastOpened")
            result.append({"path": str(path), "name": path.name, "lastOpened": opened if isinstance(opened, str) else "", "available": available})
        return result

    def remember_recent_project(self, path: str) -> bool:
        return self._update_recent_projects(path, remove=False)

    def remove_recent_project(self, path: str) -> bool:
        return self._update_recent_projects(path, remove=True)

    def _update_recent_projects(self, path: str, *, remove: bool) -> bool:
        if not isinstance(path, str) or not path or len(path) > 32767:
            return False
        with self._lock:
            try:
                try:
                    payload = json.loads(self._path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    payload = {}
                if not isinstance(payload, dict):
                    payload = {}
                entries = payload.get("recentProjects", [])
                if not isinstance(entries, list):
                    entries = []
                key = os.path.normcase(os.path.abspath(path))
                entries = [item for item in entries if isinstance(item, dict) and isinstance(item.get("path"), str) and os.path.normcase(os.path.abspath(item["path"])) != key]
                if not remove:
                    entries.insert(0, {"path": path, "lastOpened": datetime.now(timezone.utc).isoformat()})
                payload["recentProjects"] = entries[:20]
                self._path.parent.mkdir(parents=True, exist_ok=True)
                self._write(payload)
                return True
            except (OSError, ValueError):
                return False

    def onboarding_completed(self) -> bool:
        return self._guide_completed("onboardingCompleted")

    def import_onboarding_completed(self) -> bool:
        return self._guide_completed("importOnboardingCompleted")

    def _guide_completed(self, key: str) -> bool:
        with self._lock:
            try:
                payload = json.loads(self._path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return False
        return isinstance(payload, dict) and payload.get(key) is True

    def complete_onboarding(self) -> bool:
        return self._complete_guide("onboardingCompleted")

    def complete_import_onboarding(self) -> bool:
        return self._complete_guide("importOnboardingCompleted")

    def release_notes_status(self, version: str, has_content: bool) -> dict[str, bool]:
        with self._lock:
            try:
                try:
                    payload = json.loads(self._path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    payload = {}
                if not isinstance(payload, dict):
                    payload = {}
                previous = payload.get("lastRunVersion")
                existing = self._settings_existed_at_start or isinstance(previous, str)
                if not isinstance(previous, str):
                    payload["legacyInstallation"] = existing
                legacy = payload.get("legacyInstallation") is True
                pending = payload.get("pendingReleaseNotesVersion")
                if previous != version:
                    upgraded = existing
                    if isinstance(previous, str):
                        from palletlab.update_service import version_key
                        try:
                            upgraded = version_key(version) > version_key(previous)
                        except ValueError:
                            upgraded = False
                    pending = version if upgraded and has_content and payload.get("seenReleaseNotesVersion") != version else None
                if not has_content:
                    pending = None
                payload["lastRunVersion"] = version
                if pending:
                    payload["pendingReleaseNotesVersion"] = pending
                else:
                    payload.pop("pendingReleaseNotesVersion", None)
                self._path.parent.mkdir(parents=True, exist_ok=True)
                self._write(payload)
                return {"ok": True, "legacyUser": legacy, "show": pending == version}
            except OSError:
                return {"ok": False, "legacyUser": False, "show": False}

    def complete_release_notes(self, version: str) -> bool:
        with self._lock:
            try:
                try:
                    payload = json.loads(self._path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    payload = {}
                if not isinstance(payload, dict):
                    payload = {}
                payload["seenReleaseNotesVersion"] = version
                if payload.get("pendingReleaseNotesVersion") == version:
                    payload.pop("pendingReleaseNotesVersion", None)
                self._path.parent.mkdir(parents=True, exist_ok=True)
                self._write(payload)
                return True
            except OSError:
                return False

    def _complete_guide(self, key: str) -> bool:
        with self._lock:
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    payload = json.loads(self._path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    payload = {}
                if not isinstance(payload, dict):
                    payload = {}
                payload[key] = True
                self._write(payload)
                return True
            except OSError:
                return False

    def save_program_settings(self, value: object, solidworks: object) -> bool:
        if (not isinstance(value, dict) or not self._valid_settings(value)
                or (solidworks is not None and (not isinstance(solidworks, dict)
                    or any(not isinstance(solidworks.get(key), str) or not solidworks[key].strip()
                           for key in self._REQUIRED_SOLIDWORKS_KEYS)
                    or not isinstance(solidworks.get("drawingTemplate", ""), str)))):
            return False
        with self._lock:
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    payload = json.loads(self._path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    payload = {}
                if not isinstance(payload, dict):
                    payload = {}
                payload["application"] = {key: value.get(key, default) for key, default in self._DEFAULTS.items()}
                payload["application"]["beamSections"] = self._copy_beam_sections(payload["application"]["beamSections"])
                payload["application"]["exportDirectory"] = value.get("exportDirectory", self._desktop_directory())
                if isinstance(value.get("shortcuts"), dict):
                    payload["application"]["shortcuts"] = value["shortcuts"]
                if isinstance(solidworks, dict):
                    payload["solidworks"] = {key: solidworks.get(key, "") for key in self._KEYS}
                self._write(payload)
            except OSError:
                return False
        return True

    def last_update_check(self) -> str | None:
        with self._lock:
            try:
                payload = json.loads(self._path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return None
        value = payload.get("lastUpdateCheck") if isinstance(payload, dict) else None
        return value if isinstance(value, str) else None

    def save_last_update_check(self, timestamp: str) -> bool:
        with self._lock:
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    payload = json.loads(self._path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    payload = {}
                if not isinstance(payload, dict):
                    payload = {}
                payload["lastUpdateCheck"] = timestamp
                self._write(payload)
                return True
            except OSError:
                return False

    def recovery_project(self) -> dict[str, object] | None:
        with self._lock:
            try:
                payload = json.loads(self._path.with_name("web_autosave.json").read_text(encoding="utf-8"))
                project_from_dict(payload)
                return payload if isinstance(payload, dict) else None
            except (OSError, json.JSONDecodeError, ProjectPersistenceError):
                return None

    def save_recovery_project(self, project: object) -> bool:
        try:
            project_from_dict(project)
        except ProjectPersistenceError:
            return False
        with self._lock:
            if self._recovery_closed:
                return False
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                path = self._path.with_name("web_autosave.json")
                with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as stream:
                    json.dump(project, stream, ensure_ascii=False)
                    temporary = Path(stream.name)
                try:
                    temporary.replace(path)
                except OSError:
                    path.write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
                    temporary.unlink(missing_ok=True)
                return True
            except OSError:
                return False

    def clear_recovery_project(self) -> bool:
        with self._lock:
            try:
                self._path.with_name("web_autosave.json").unlink(missing_ok=True)
                return True
            except OSError:
                return False

    def finish_recovery_session(self) -> bool:
        """Discard recovery after a normal exit and reject late autosaves."""
        with self._lock:
            self._recovery_closed = True
            try:
                self._path.with_name("web_autosave.json").unlink(missing_ok=True)
                return True
            except OSError:
                return False

    def solidworks_options(self) -> dict[str, str] | None:
        with self._lock:
            try:
                payload = json.loads(self._path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return None
        options = payload.get("solidworks") if isinstance(payload, dict) else None
        if not isinstance(options, dict) or any(not isinstance(options.get(key), str) for key in self._REQUIRED_SOLIDWORKS_KEYS):
            return None
        drawing_template = options.get("drawingTemplate")
        if not isinstance(drawing_template, str):
            templates = payload.get("drawingTemplates")
            drawing_template = templates.get("solidworks", "") if isinstance(templates, dict) else ""
        return {**{key: options[key] for key in self._REQUIRED_SOLIDWORKS_KEYS},
                "drawingTemplate": drawing_template if isinstance(drawing_template, str) else ""}

    def save_solidworks_options(self, options: object) -> bool:
        if (not isinstance(options, dict)
                or any(not isinstance(options.get(key), str) or not options[key] for key in self._REQUIRED_SOLIDWORKS_KEYS)
                or not isinstance(options.get("drawingTemplate", ""), str)):
            return False
        normalized = {key: options.get(key, "") for key in self._KEYS}
        with self._lock:
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                payload = {}
                try:
                    payload = json.loads(self._path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    pass
                if not isinstance(payload, dict):
                    payload = {}
                payload["solidworks"] = normalized
                serialized = json.dumps(payload, ensure_ascii=False, indent=2)
                with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self._path.parent, delete=False) as stream:
                    stream.write(serialized)
                    temporary = Path(stream.name)
                try:
                    temporary.replace(self._path)
                except OSError:
                    # Some sandboxed Windows hosts deny atomic replacement in
                    # their temporary directory.  Preferences are noncritical,
                    # so a direct replacement is an acceptable fallback.
                    self._path.write_text(serialized, encoding="utf-8")
                    temporary.unlink(missing_ok=True)
            except OSError:
                return False
        return True

    def drawing_templates(self) -> dict[str, str]:
        with self._lock:
            try:
                payload = json.loads(self._path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return {}
        templates = payload.get("drawingTemplates") if isinstance(payload, dict) else None
        if not isinstance(templates, dict):
            return {}
        return {cad: value for cad, value in templates.items() if cad in {"solidworks", "kompas"} and isinstance(value, str)}

    def save_drawing_template(self, cad: str, template: str) -> bool:
        with self._lock:
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    payload = json.loads(self._path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    payload = {}
                if not isinstance(payload, dict):
                    payload = {}
                templates = payload.setdefault("drawingTemplates", {})
                if not isinstance(templates, dict):
                    templates = payload["drawingTemplates"] = {}
                templates[cad] = template
                self._write(payload)
            except OSError:
                return False
        return True

    def _write(self, payload: dict[str, object]) -> None:
        serialized = json.dumps(payload, ensure_ascii=False, indent=2)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self._path.parent, delete=False) as stream:
            stream.write(serialized)
            temporary = Path(stream.name)
        try:
            temporary.replace(self._path)
        except OSError:
            self._path.write_text(serialized, encoding="utf-8")
            temporary.unlink(missing_ok=True)


def _frontend_content_type(path: Path) -> str:
    """Serve web entrypoints consistently even when Windows registry MIME types differ."""
    known = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".html": "text/html"}
    return known.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"


class _StepAssetServer:
    """Serve bundled web assets and opaque STEP buffers from one loopback origin."""

    def __init__(self) -> None:
        self._assets: dict[str, Path] = {}
        self._lock = Lock()
        self._frontend_root: Path | None = None
        self._frontend_files: dict[str, bytes] = {}
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - stdlib handler contract
                if self.path.startswith("/step/"):
                    self._serve_step(self.path.removeprefix("/step/"))
                    return
                self._serve_frontend()

            def _serve_step(self, token: str) -> None:
                with owner._lock:
                    path = owner._assets.get(token)
                if path is None or not path.is_file():
                    self.send_error(404)
                    return
                size = path.stat().st_size
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(size))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                with path.open("rb") as stream:
                    while chunk := stream.read(1024 * 1024):
                        self.wfile.write(chunk)

            def _serve_frontend(self) -> None:
                with owner._lock:
                    root = owner._frontend_root
                    files = owner._frontend_files
                if root is None:
                    self.send_error(503)
                    return
                relative = "index.html" if self.path in ("/", "/index.html") else self.path.lstrip("/")
                path = (root / relative).resolve()
                content = files.get(relative)
                if root not in path.parents or content is None:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", _frontend_content_type(path))
                self.send_header("Content-Length", str(len(content)))
                # The WebView2 disk cache outlives the application process.
                # Without this header a rebuilt frontend bundle would keep
                # being served from that cache after every restart.
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, _format: str, *_args: object) -> None:
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=self._server.serve_forever, daemon=True).start()

    def register(self, path: Path) -> str:
        token = path.stem.rsplit("-", 1)[-1]
        with self._lock:
            self._assets.clear()
            self._assets[token] = path
        return f"http://127.0.0.1:{self._server.server_port}/step/{token}"

    def set_frontend_root(self, root: Path) -> str:
        root = root.resolve()
        # Keep a consistent bundle for the lifetime of this window. A Vite
        # rebuild can otherwise delete lazy-loaded chunks while it is open.
        files = {path.relative_to(root).as_posix(): path.read_bytes()
                 for path in root.rglob("*") if path.is_file() and root in path.resolve().parents}
        with self._lock:
            self._frontend_root = root
            self._frontend_files = files
        return f"http://127.0.0.1:{self._server.server_port}/"


def frontend_entrypoint() -> Path:
    """Locate the Vite entrypoint in source and frozen PyInstaller builds."""
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
    entrypoint = bundle_root / "frontend" / "dist" / "index.html"
    if not entrypoint.is_file():
        raise RuntimeError(f"React frontend is not built: {entrypoint}")
    return entrypoint


def run_web_application() -> None:
    """Open the compiled React application in a native Windows webview."""
    import webview

    api = WebApplicationApi()
    frontend = frontend_entrypoint()
    window = webview.create_window(
        f"PalletLab {__version__}",
        url=api.frontend_url(frontend.parent),
        js_api=api,
        width=1400,
        height=900,
        min_size=(1280, 1060),
        maximized=True,
    )
    api.attach_window(window)
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
    webview.start(icon=str(bundle_root / "icon.ico"))
    api._settings.finish_recovery_session()
