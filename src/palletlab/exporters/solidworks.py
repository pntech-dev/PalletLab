"""Export the calculated pallet to native SolidWorks parts and an assembly.

SolidWorks is deliberately imported lazily.  This keeps the main application
usable on workstations where the CAD system is not installed.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import json
import logging
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import TYPE_CHECKING, Callable, Sequence
from xml.etree import ElementTree

if TYPE_CHECKING:
    from palletlab.core.models import Beam3D, PalletResult
from palletlab.core.materials import PalletMaterial, get_material
from palletlab.exporters.naming import beam_display_name
from palletlab.exporters.drawings import (
    DrawingExportError,
    DrawingScope,
    DrawingTemplateError,
    SpecificationRow,
    assembly_specification_rows,
)


LOGGER = logging.getLogger(__name__)

# ГОСТ 2.302-68: permitted reduction scales for a large assembly drawing.
# We deliberately never invent an arbitrary ratio merely to fill a sheet.
GOST_REDUCTION_SCALES: tuple[tuple[int, int], ...] = (
    (1, 1), (1, 2), (1, 5), (1, 10), (1, 15), (1, 20), (1, 25),
    (1, 40), (1, 50), (1, 75), (1, 100), (1, 200), (1, 400),
    (1, 500), (1, 800), (1, 1000),
)


BASE_PLANE_NAME = "Спереди"
SOLIDWORKS_API_DIR = Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\api\redist")
_HELPER_NAME = "SolidWorksDrawingHelper.exe"


def _drawing_helper_path() -> Path:
    """Locate the helper both in a source checkout and a PyInstaller build."""
    bundled_root = getattr(sys, "_MEIPASS", None)
    if bundled_root:
        return Path(bundled_root) / "tools" / "SolidWorksDrawingHelper" / _HELPER_NAME
    root = Path(__file__).resolve().parents[3]
    release = root / "build" / "SolidWorksDrawingHelper" / _HELPER_NAME
    if release.is_file():
        return release
    return root / "tools" / "SolidWorksDrawingHelper" / "bin" / "Debug" / "net10.0-windows" / _HELPER_NAME


DRAWING_HELPER = _drawing_helper_path()

class SolidWorksExportError(RuntimeError):
    """A user-facing failure while preparing or exporting a CAD model."""


class SolidWorksTemplateError(SolidWorksExportError):
    """SolidWorks has no usable part or assembly template configured."""

    def __init__(self, missing: tuple[str, ...]) -> None:
        self.missing = missing
        labels = {"part": "детали (.prtdot)", "assembly": "сборки (.asmdot)"}
        super().__init__("Не найден шаблон " + " и ".join(labels[item] for item in missing) + ".")


class SolidWorksMaterialLibraryError(SolidWorksExportError):
    """SolidWorks material library is absent, invalid, or not configured."""


@dataclass(frozen=True)
class TemplatePaths:
    part: Path
    assembly: Path | None


def create_drawings(
    model_directory: str | Path,
    scope: DrawingScope,
    configured_template: str | Path | None = None,
    pallet_result: PalletResult | None = None,
    model_path: str | Path | None = None,
    specification_rows: tuple[SpecificationRow, ...] | None = None,
    alongside_models: bool = False,
    drawing_settings: dict[str, object] | None = None,
) -> Path:
    """Create associative SolidWorks drawings for the exported native models.

    A ``.drwdot`` selected by the operator takes priority.  When it is absent,
    SolidWorks' own default drawing template is used, so an organisation's
    ESKD/GOST styles remain intact.
    """
    directory = Path(model_directory)
    if model_path is not None:
        selected_model = Path(model_path)
        if not selected_model.is_file():
            raise DrawingExportError(f"Модель для чертежа не найдена: {selected_model}")
        models_to_draw = [selected_model]
        metadata = (
            _write_packaging_drawing_metadata(selected_model.parent if alongside_models else directory, specification_rows)
            if specification_rows is not None else None
        )
    else:
        metadata = _drawing_metadata_path(directory)
        if pallet_result and not metadata.is_file():
            metadata = _write_drawing_metadata(directory, pallet_result)
        models = sorted(model for model in directory.glob("*.SLDPRT") if not model.name.startswith("~$"))
        manifest_path = directory / ".palletlab-models.json"
        manifest = {}
        if manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                LOGGER.warning("Could not read exported model names", exc_info=True)
        assembly = next(
            (
                model for model in sorted(directory.glob("*.SLDASM"))
                if not model.name.startswith("~$") and model.stem not in ("Модель_экспорта", "УЧ-Поддон")
                and (not manifest.get("assembly") or model.name == manifest["assembly"])
            ),
            None,
        )
        if scope is DrawingScope.PARTS_AND_ASSEMBLY:
            models_to_draw = [*models, *([assembly] if assembly else [])]
        elif scope is DrawingScope.PARTS_ONLY:
            models_to_draw = models
        else:
            models_to_draw = [assembly] if assembly else []
    if not models_to_draw:
        raise DrawingExportError("В выбранной папке не найдены модели SolidWorks для создания чертежей.")

    api = None
    try:
        api = _load_solidworks_api()
        api["pythoncom"].CoInitialize()
        sw = api["SldWorks"]()
        if sw is None:
            raise DrawingExportError("Не удалось запустить SolidWorks.")
        sw.Visible = True
        template = _resolve_drawing_template(api, sw, configured_template)
        drawings = (Path(model_path).parent if model_path is not None else directory) if alongside_models else directory / "Чертежи"
        drawings.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="palletlab-drawing-") as temporary:
            for model in models_to_draw:
                assembly_metadata = metadata if model.suffix.casefold() == ".sldasm" and metadata is not None and metadata.is_file() else None
                helper_metadata = assembly_metadata
                if drawing_settings is not None:
                    payload = json.loads(assembly_metadata.read_text(encoding="utf-8")) if assembly_metadata else {}
                    payload["drawingSettings"] = drawing_settings
                    helper_metadata = Path(temporary) / "drawing.json"
                    helper_metadata.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                _create_drawing_with_helper(template, model, drawings / f"{model.stem}.SLDDRW", helper_metadata)
        return drawings
    except (DrawingExportError, DrawingTemplateError):
        raise
    except Exception as exc:
        raise DrawingExportError(f"Не удалось создать чертёж SolidWorks: {exc}") from exc
    finally:
        if api is not None:
            api["pythoncom"].CoUninitialize()


def _create_drawing_with_helper(template: Path, model_path: Path, filename: Path, metadata: Path | None = None) -> None:
    """Use strongly typed .NET interop, avoiding pywin32's COM dispatch bugs."""
    if not DRAWING_HELPER.is_file():
        raise DrawingExportError(
            "Не найден модуль создания чертежей SolidWorks. Переустановите приложение или соберите SolidWorksDrawingHelper."
        )
    completed = subprocess.run(  # noqa: S603 - fixed local helper; arguments are passed without a shell.
        [str(DRAWING_HELPER), str(template), str(model_path), str(filename), *([str(metadata)] if metadata else [])],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if completed.returncode:
        detail = completed.stderr.strip() or completed.stdout.strip() or f"код {completed.returncode}"
        raise DrawingExportError(f"Модуль SolidWorks не создал чертёж {model_path.name}: {detail}")


def _drawing_metadata_path(directory: Path) -> Path:
    return directory / ".palletlab-drawing.json"


def _write_packaging_drawing_metadata(
    directory: Path, specification_rows: tuple[SpecificationRow, ...],
) -> Path:
    metadata = directory / ".palletlab-packaging-drawing.json"
    payload = {
        "schema": 2,
        "specification": [
            {
                "position": row.position,
                "name": row.name,
                "dimensions": row.dimensions,
                "quantity": row.quantity,
                "designation": row.designation,
            }
            for row in specification_rows
        ],
    }
    try:
        metadata.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    except OSError as exc:
        raise DrawingExportError(f"Не удалось сохранить спецификацию упаковочной сборки: {exc}") from exc
    return metadata


def _write_drawing_metadata(directory: Path, result: PalletResult,
                            parts: dict | None = None, groups: dict | None = None) -> Path:
    """Persist the pallet envelope used to choose the sheet scale and layout."""
    metadata = _drawing_metadata_path(directory)
    payload = {
        "schema": 2,
        "pallet": {
            "length": result.pallet_length,
            "width": result.pallet_width,
            "height": result.pallet_height,
        },
        "specification": [
            {
                "position": row.position,
                "name": row.name,
                "dimensions": row.dimensions,
                "quantity": row.quantity,
                "designation": row.designation,
            }
            for row in _exported_specification_rows(result, parts, groups)
        ],
    }
    metadata.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return metadata


def _exported_specification_rows(result: PalletResult, parts: dict | None, groups: dict | None) -> tuple[SpecificationRow, ...]:
    if parts is None or groups is None:
        return assembly_specification_rows(result)
    rows = []
    for index, (key, filename) in enumerate(parts.items(), start=1):
        orientation, size_x, size_y, size_z = key
        length, width = (size_y, size_x) if orientation == "width" else (size_x, size_y)
        rows.append(SpecificationRow(index, beam_display_name(length, width, size_z), "", len(groups[key]), filename.stem))
    return tuple(rows)


def _resolve_drawing_template(api: dict[str, object], sw, configured_template: str | Path | None) -> Path:
    configured = Path(configured_template) if configured_template else None
    preferences = api["const"]["user_preferences"]
    default = _solidworks_template(sw, preferences.swDefaultTemplateDrawing)
    template = configured if configured and configured.is_file() else default
    if template is None or not template.is_file():
        raise DrawingTemplateError(
            "Не найден шаблон чертежа SolidWorks (.drwdot). Выберите его или настройте стандартный шаблон чертежа в SolidWorks."
        )
    return template


def _create_drawing(api: dict[str, object], sw, template: Path, model_path: Path, filename: Path) -> None:
    model_path = _open_model_for_drawing(api, model_path)
    try:
        _new_document(sw, template, filename.name, api["const"]["paper_sizes"].swDwgPaperA3size)
    except Exception as exc:
        raise DrawingExportError(f"SolidWorks не создал лист чертежа {filename.name}: {exc}") from exc
    # NewDocument returns IModelDoc2 through pythonnet.  Drawing-only methods
    # are exposed by the Automation DrawingDoc interface, so obtain the same
    # active document via pywin32 (as is already done for IAssemblyDoc).
    drawing = api["win32"].GetActiveObject("SldWorks.Application").ActiveDoc
    if drawing is None:
        raise DrawingExportError("Не удалось получить документ чертежа SolidWorks.")
    try:
        _flag_methods(drawing, "Create3rdAngleViews2", "ForceRebuild3", "ViewZoomtofit2")
        created = drawing.Create3rdAngleViews2(str(model_path))
    except Exception as exc:
        raise DrawingExportError(f"SolidWorks не вставил стандартные виды для {model_path.name}: {exc}") from exc
    if not created:
        raise DrawingExportError(f"SolidWorks не создал стандартные виды для {model_path.name}.")
    _use_sheet_scale_and_fit(drawing)
    _remove_surface_finish_symbols(drawing)
    # Standard views are associative.  GOST/ESKD appearance, projection
    # convention and annotation styles are supplied by the .drwdot file.
    for method, args in (("ForceRebuild3", (True,)), ("ViewZoomtofit2", ())):
        try:
            _flag_methods(drawing, method)
            getattr(drawing, method)(*args)
        except Exception:
            LOGGER.debug("SolidWorks does not expose optional drawing method %s.", method, exc_info=True)
    try:
        _save_drawing(api, drawing, filename)
    except Exception as exc:
        raise DrawingExportError(f"SolidWorks не сохранил чертёж {filename.name}: {exc}") from exc


def _open_model_for_drawing(api: dict[str, object], model_path: Path) -> Path:
    """Open the model with correctly typed COM ``out`` parameters.

    ``OpenDoc6`` requires ByRef integer variables for Errors and Warnings.
    Plain Python integers cause DISP_E_TYPEMISMATCH in pywin32.
    """
    document_type = 2 if model_path.suffix.casefold() == ".sldasm" else 1  # swDocASSEMBLY / swDocPART
    try:
        application = api["win32"].GetActiveObject("SldWorks.Application")
        byref_i4 = api["pythoncom"].VT_BYREF | api["pythoncom"].VT_I4
        errors = api["win32"].VARIANT(byref_i4, 0)
        warnings = api["win32"].VARIANT(byref_i4, 0)
        opened = application.OpenDoc6(str(model_path), document_type, 1, "", errors, warnings)
        if isinstance(opened, tuple):
            opened = opened[0]
    except Exception as exc:
        raise DrawingExportError(f"SolidWorks не открыл модель {model_path.name} (OpenDoc6): {exc}") from exc
    if opened is None:
        raise DrawingExportError(
            f"SolidWorks не открыл модель {model_path.name}; код загрузки: {errors.value}, предупреждения: {warnings.value}."
        )
    return model_path


def _save_drawing(api: dict[str, object], drawing, filename: Path) -> None:
    """Save a DrawingDoc without ModelDoc-only calls such as ClearSelection2."""
    version = api["Convert"].ToInt32(api["const"]["save_version"].swSaveAsCurrentVersion)
    options = api["Convert"].ToInt32(api["const"]["save_options"].swSaveAsOptions_Silent)
    try:
        _flag_methods(drawing, "SaveAs3")
        drawing.SaveAs3(str(filename), version, options)
    except Exception:
        extension = drawing.Extension
        _flag_methods(extension, "SaveAs")
        extension.SaveAs(str(filename), version, options, None)
    if not filename.exists():
        raise DrawingExportError(f"SolidWorks не записал файл {filename.name}.")


def _use_sheet_scale_and_fit(drawing) -> None:
    """Use a GOST scale on the sheet and make every model view inherit it."""
    try:
        sheet = drawing.GetCurrentSheet()
        numerator, denominator = _sheet_scale(sheet)
        scale = _nearest_gost_reduction_scale(numerator / denominator)
        _flag_methods(sheet, "SetScale")
        sheet.SetScale(scale[0], scale[1], True, True)
        for view in _model_views(drawing):
            view.UseSheetScale = True
    except Exception:
        # A custom template can expose a limited Sheet interface.  Its existing
        # scale remains valid; do not prevent a drawing from being saved.
        LOGGER.debug("SolidWorks did not expose sheet-scale controls.", exc_info=True)


def _sheet_scale(sheet) -> tuple[int, int]:
    """Read ITableAnnotation-compatible COM variants returned by GetScale."""
    scale = sheet.GetScale()
    if isinstance(scale, (tuple, list)) and len(scale) >= 2:
        return int(scale[0]), int(scale[1])
    raise ValueError("SolidWorks did not return a sheet scale.")


def _nearest_gost_reduction_scale(maximum: float) -> tuple[int, int]:
    """Return the largest permitted GOST scale not exceeding ``maximum``."""
    allowed = [(numerator / denominator, numerator, denominator) for numerator, denominator in GOST_REDUCTION_SCALES]
    return next((numerator, denominator) for value, numerator, denominator in allowed if value <= maximum + 1e-9)


def _model_views(drawing):
    view = drawing.GetFirstView()
    if view is not None:
        view = view.GetNextView()  # the first item is the sheet, not a model view
    while view is not None:
        yield view
        view = view.GetNextView()


def _remove_surface_finish_symbols(drawing) -> None:
    """Remove template-inherited surface-roughness annotations from assemblies."""
    try:
        for view in _model_views(drawing):
            for annotation in view.GetAnnotations() or ():
                specific = annotation.GetSpecificAnnotation()
                # ISFSymbol is the only annotation type with this member set;
                # Delete is intentionally best-effort for older SW releases.
                if specific is not None and specific.__class__.__name__.lower().endswith("sfsymbol"):
                    annotation.Select3(False, None)
                    drawing.Extension.DeleteSelection2(0)
    except Exception:
        LOGGER.debug("SolidWorks did not expose removable surface-finish symbols.", exc_info=True)


def _format_number(value: float) -> str:
    value = float(value)
    return str(int(value)) if value.is_integer() else f"{value:g}".replace(".", "_")


def _metres(value_mm: float) -> float:
    return float(value_mm) / 1000.0


def create_output_directory(parent: str | Path, result: PalletResult) -> Path:
    """Create a new non-conflicting folder for one pallet export."""
    parent_path = Path(parent)
    base_name = "Поддон_{}x{}_SolidWorks".format(
        _format_number(result.pallet_length), _format_number(result.pallet_width)
    )
    output = parent_path / base_name
    suffix = 2
    while output.exists():
        output = parent_path / f"{base_name}_{suffix}"
        suffix += 1
    output.mkdir(parents=True)
    return output


def export_pallet(
    result: PalletResult,
    parent_directory: str | Path,
    configured_templates: tuple[str | Path | None, str | Path | None] = (None, None),
    material_id: str = "pine",
    material_library: str | Path | None = None,
    material_name: str | None = None,
    include_assembly: bool = True,
    step_model_path: str | Path | None = None,
    placement_matrix: Sequence[Sequence[float]] | None = None,
    warnings: list[str] | None = None,
    project_folder: str | None = None,
) -> Path:
    """Create native parts and optionally an assembly; return the new folder."""
    if (step_model_path is None) != (placement_matrix is None):
        raise SolidWorksExportError("Для модели экспорта нужны STEP-файл и матрица размещения.")
    if step_model_path is not None and not include_assembly:
        raise SolidWorksExportError("Модель упаковки требует включённую модель поддона.")
    api = _load_solidworks_api()
    api["pythoncom"].CoInitialize()
    try:
        material = get_material(material_id)
        library = _validate_material_library(material_library, material_name)
        from palletlab.exporters import pdm

        name_for = None
        vault_name = None
        pdm_error = False
        try:
            vault_name = pdm.vault_for_path(parent_directory)
            if vault_name:
                serials = pdm.SerialNumbers(vault_name)
                serial_error = False

                def name_for(kind: str, original: str) -> str:
                    nonlocal serial_error
                    if serial_error:
                        return original
                    try:
                        return serials.allocate(kind)
                    except Exception:
                        serial_error = True
                        LOGGER.exception("pdm.serial_allocation.failed")
                        if warnings is not None and not warnings:
                            warnings.append("Не удалось получить код PDM. Оставшиеся файлы сохраняются с обычными именами.")
                        return original
        except Exception:
            pdm_error = True
            LOGGER.exception("pdm.connection.failed")
            if warnings is not None:
                warnings.append("Не удалось получить код PDM. Файлы сохраняются с обычными именами.")
        return _export(
            api,
            result,
            Path(parent_directory),
            configured_templates,
            material,
            library,
            material_name,
            include_assembly,
            step_model_path,
            placement_matrix,
            name_for,
            bool(vault_name) or pdm_error,
            project_folder,
        )
    except SolidWorksExportError:
        raise
    except Exception as exc:
        raise SolidWorksExportError(str(exc)) from exc
    finally:
        api["pythoncom"].CoUninitialize()


def _load_solidworks_api() -> dict[str, object]:
    sldworks_dll = SOLIDWORKS_API_DIR / "SolidWorks.Interop.sldworks.dll"
    swconst_dll = SOLIDWORKS_API_DIR / "SolidWorks.Interop.swconst.dll"
    missing = [str(path) for path in (sldworks_dll, swconst_dll) if not path.exists()]
    if missing:
        raise SolidWorksExportError("Не найдены файлы SolidWorks или шаблоны:\n" + "\n".join(missing))
    try:
        import clr
        import pythoncom
        import win32com.client
        from System import Convert

        clr.AddReference(str(sldworks_dll))
        clr.AddReference(str(swconst_dll))
        from SolidWorks.Interop.sldworks import SldWorks
        from SolidWorks.Interop.swconst import (
            swEndConditions_e,
            swSaveAsOptions_e,
            swSaveAsVersion_e,
            swStandardViews_e,
            swDwgPaperSizes_e,
            swUserPreferenceStringValue_e,
            swUserPreferenceToggle_e,
        )
    except (ImportError, OSError) as exc:
        raise SolidWorksExportError("Не удалось подключить API SolidWorks. Переустановите компоненты pythonnet и pywin32 приложения.") from exc
    return {
        "SldWorks": SldWorks,
        "Convert": Convert,
        "const": {
            "end_conditions": swEndConditions_e,
            "save_options": swSaveAsOptions_e,
            "save_version": swSaveAsVersion_e,
            "views": swStandardViews_e,
            "paper_sizes": swDwgPaperSizes_e,
            "user_preferences": swUserPreferenceStringValue_e,
            "user_preference_toggles": swUserPreferenceToggle_e,
        },
        "pythoncom": pythoncom,
        "win32": win32com.client,
    }


def _export(
    api: dict[str, object],
    result: PalletResult,
    parent_directory: Path,
    configured_templates,
    material: PalletMaterial,
    material_library: Path,
    material_name: str,
    include_assembly: bool = True,
    step_model_path: str | Path | None = None,
    placement_matrix: Sequence[Sequence[float]] | None = None,
    name_for: Callable[[str, str], str] | None = None,
    preserve_on_error: bool = False,
    project_folder: str | None = None,
) -> Path:
    if (step_model_path is None) != (placement_matrix is None):
        raise SolidWorksExportError("Для модели экспорта нужны STEP-файл и матрица размещения.")
    if step_model_path is not None and not include_assembly:
        raise SolidWorksExportError("Модель упаковки требует включённую модель поддона.")
    sw = api["SldWorks"]()
    if sw is None:
        raise SolidWorksExportError("Не удалось запустить SolidWorks.")
    sw.Visible = True
    templates = _resolve_templates(api, sw, configured_templates, include_assembly)
    _ensure_material_library_is_configured(api, sw, material_library)
    if project_folder is None:
        output = create_output_directory(parent_directory, result)
        packaging_directory = output
    else:
        from palletlab.exporters.layout import create_layout
        output, packaging_directory = create_layout(parent_directory, project_folder, step_model_path is not None)
    generated_documents: list[Path] = []
    try:
        groups: dict[tuple[str, float, float, float], list[Beam3D]] = defaultdict(list)
        for beam in result.beams_3d:
            groups[(beam.orientation, beam.size_x, beam.size_y, beam.size_z)].append(beam)

        parts: dict[tuple[str, float, float, float], Path] = {}
        part_name_counts: dict[str, int] = {}
        for key, beams in groups.items():
            orientation, size_x, size_y, size_z = key
            length, cross_width = (size_y, size_x) if orientation == "width" else (size_x, size_y)
            part_name = beam_display_name(length, cross_width, size_z)
            filename_stem = part_name.replace(" ", "_")
            part_name_counts[filename_stem] = part_name_counts.get(filename_stem, 0) + 1
            if part_name_counts[filename_stem] > 1:
                filename_stem += f"_{part_name_counts[filename_stem]}"
            if name_for:
                filename_stem = name_for("part", filename_stem)
            filename = output / f"{filename_stem}.SLDPRT"
            _create_beam(api, sw, templates.part, material, material_library, material_name, length, cross_width, size_z, filename)
            generated_documents.append(filename)
            parts[key] = filename

        if include_assembly:
            if templates.assembly is None:
                raise SolidWorksExportError("Не настроен шаблон сборки SolidWorks.")
            assembly_stem = f"Поддон_{_format_number(result.pallet_length)}x{_format_number(result.pallet_width)}"
            if name_for:
                assembly_stem = name_for("assembly", assembly_stem)
            assembly_file = output / f"{assembly_stem}.SLDASM"
            _create_assembly(api, sw, templates.assembly, result, parts, assembly_file)
            generated_documents.append(assembly_file)
            _write_drawing_metadata(output, result, parts, groups)
            if step_model_path is not None:
                if placement_matrix is None:
                    raise SolidWorksExportError("Для модели экспорта не задана матрица размещения STEP-модели.")
                package_stem = name_for("assembly", "УЧ-Поддон") if name_for else "УЧ-Поддон"
                if packaging_directory is None:
                    raise SolidWorksExportError("Не создана папка упаковочной сборки.")
                imported_model = _create_export_assembly(
                    api,
                    sw,
                    templates.assembly,
                    templates.part,
                    assembly_file,
                    Path(step_model_path),
                    placement_matrix,
                    packaging_directory / f"{package_stem}.SLDASM",
                    name_for,
                )
                generated_documents.append(packaging_directory / f"{package_stem}.SLDASM")
                (output / ".palletlab-models.json").write_text(
                    json.dumps({"assembly": assembly_file.name, "packaging": f"{package_stem}.SLDASM",
                                "equipment": Path(imported_model).name if imported_model is not None else Path(step_model_path).name}),
                    encoding="utf-8",
                )
        # pythonnet returns an untyped __ComObject for GetOpenDocumentByName;
        # use IDispatch so GetSaveFlag and GetTitle are accessible.
        try:
            cleanup_sw = api["win32"].GetActiveObject("SldWorks.Application") if "win32" in api else sw
            _close_saved_generated_documents(cleanup_sw, generated_documents)
        except Exception:
            LOGGER.warning("cad.cleanup.unavailable", exc_info=True)
        return output
    except Exception as exc:
        if preserve_on_error:
            locations = str(output)
            if packaging_directory is not None and packaging_directory != output and packaging_directory.exists():
                locations += f"; {packaging_directory}"
            raise SolidWorksExportError(
                f"Не удалось сохранить файлы в папку PDM: {exc}\n"
                f"Частично созданные файлы оставлены в папке: {locations}"
            ) from exc
        shutil.rmtree(output, ignore_errors=True)
        raise


def _close_saved_generated_documents(sw, paths: Sequence[Path]) -> None:
    """Close saved generated parts while keeping assemblies and drawings open."""
    _flag_methods(sw, "GetOpenDocumentByName", "CloseDoc")
    for path in reversed(paths):
        if path.suffix.casefold() != ".sldprt":
            continue
        try:
            document = sw.GetOpenDocumentByName(str(path))
            if document is None:
                continue
            _flag_methods(document, "GetSaveFlag", "GetTitle")
            if document.GetSaveFlag():
                LOGGER.info("cad.cleanup.skipped_dirty path=%s", path)
                continue
            sw.CloseDoc(document.GetTitle())
            LOGGER.info("cad.cleanup.closed path=%s", path)
        except Exception:
            LOGGER.warning("cad.cleanup.failed path=%s", path, exc_info=True)


def _resolve_templates(api: dict[str, object], sw, configured_templates, include_assembly: bool = True) -> TemplatePaths:
    configured_part, configured_assembly = (Path(path) if path else None for path in configured_templates)
    preferences = api["const"]["user_preferences"]
    default_part = _solidworks_template(sw, preferences.swDefaultTemplatePart)
    default_assembly = _solidworks_template(sw, preferences.swDefaultTemplateAssembly)
    part = configured_part if configured_part and configured_part.is_file() else default_part
    assembly = configured_assembly if configured_assembly and configured_assembly.is_file() else default_assembly
    required = (("part", part), ("assembly", assembly)) if include_assembly else (("part", part),)
    missing = tuple(name for name, path in required if path is None or not path.is_file())
    if missing:
        raise SolidWorksTemplateError(missing)
    return TemplatePaths(part=part, assembly=assembly)


def _solidworks_template(sw, preference) -> Path | None:
    try:
        value = sw.GetUserPreferenceStringValue(preference)
    except Exception:
        return None
    return Path(value) if value else None


def _flag_methods(com_object, *names: str) -> None:
    flag = getattr(com_object, "_FlagAsMethod", None)
    if flag is not None:
        for name in names:
            flag(name)


def _new_document(sw, template: Path, name: str, paper_size: int = 0):
    if sw.NewDocument(str(template), paper_size, 0.0, 0.0) is None:
        raise SolidWorksExportError(f"SolidWorks не создал документ: {name}")
    document = sw.IActiveDoc2
    if document is None:
        raise SolidWorksExportError(f"Не удалось получить документ: {name}")
    return document


def _create_beam(api, sw, template: Path, material: PalletMaterial, material_library: Path, material_name: str, length: float, width: float, height: float, filename: Path) -> None:
    model = _new_document(sw, template, filename.name)
    model.ClearSelection2(True)
    if not model.Extension.SelectByID2(BASE_PLANE_NAME, "PLANE", 0.0, 0.0, 0.0, False, 0, None, 0):
        raise SolidWorksExportError(f"Не удалось выбрать плоскость '{BASE_PLANE_NAME}'.")
    sketch_manager = model.SketchManager
    sketch_manager.InsertSketch(True)
    sketch_manager.CreateCornerRectangle(
        -_metres(width) / 2.0, -_metres(height) / 2.0, 0.0,
        _metres(width) / 2.0, _metres(height) / 2.0, 0.0,
    )
    sketch_manager.InsertSketch(True)
    sketch = model.Extension.GetLastFeatureAdded()
    model.ClearSelection2(True)
    if sketch is None or not sketch.Select2(False, 0):
        raise SolidWorksExportError("Не удалось подготовить эскиз бруса.")
    blind = api["Convert"].ToInt32(api["const"]["end_conditions"].swEndCondBlind)
    extrusion = model.FeatureManager.FeatureExtrusion2(True, False, False, blind, blind, _metres(length), 0.0,
        False, False, False, False, 0.0, 0.0, False, False, False, False, True, True, True, 0, 0.0, False)
    if extrusion is None:
        raise SolidWorksExportError("Не удалось создать брус в SolidWorks.")
    _apply_material(_part_document(api, model), material, material_library, material_name)
    _save(api, model, filename)


def _part_document(api: dict[str, object], model):
    """Return the active part through IDispatch when pythonnet gives ModelDoc2.

    The interop wrapper exposes the new document as ``IModelDoc2``.  Material
    assignment is a member of ``IPartDoc`` only; obtaining the same active
    document through pywin32 gives access to that part-specific interface.
    """
    try:
        document = api["win32"].GetActiveObject("SldWorks.Application").ActiveDoc
        if document is not None:
            return document
    except Exception:
        LOGGER.debug("SolidWorks did not expose an IPartDoc wrapper.", exc_info=True)
    return model


def _apply_material(model, material: PalletMaterial, material_library: Path, material_name: str) -> None:
    """Assign the SolidWorks material and preserve readable export metadata.

    ``SetMaterialPropertyName2`` belongs to ``IPartDoc`` (the document
    itself), not to ``IModelDocExtension``.  Passing an empty database tells
    SolidWorks to use its configured default ``.sldmat`` database.
    """
    configuration = _active_configuration_name(model)
    try:
        _flag_methods(model, "SetMaterialPropertyName2")
        model.SetMaterialPropertyName2(configuration, material_library.name, material_name)
    except Exception as exc:
        raise SolidWorksExportError(
            f"Не удалось назначить материал '{material.name}' детали SolidWorks. "
            "Проверьте доступ к библиотеке материалов SolidWorks."
        ) from exc

    # These properties are supplemental: the native material assignment above
    # is what SolidWorks uses for the material tree and mass properties.
    try:
        manager = model.Extension.CustomPropertyManager("")
        manager.Add2("Материал", 30, material.name)
        manager.Add2("Плотность, кг/м³", 30, str(material.density_kg_m3))
    except Exception:
        LOGGER.debug("SolidWorks did not accept supplemental material metadata.", exc_info=True)


def _active_configuration_name(model) -> str:
    """Return the exact active configuration for a part material assignment."""
    try:
        configuration = model.ConfigurationManager.ActiveConfiguration
        if configuration is not None and configuration.Name:
            return str(configuration.Name)
    except Exception:
        LOGGER.debug("SolidWorks did not expose an active configuration.", exc_info=True)
    # Empty is the SolidWorks API fallback when a minimal template has no
    # available ConfigurationManager object.
    return ""


def available_materials(material_library: str | Path) -> tuple[str, ...]:
    """Return material names from a user-selected SolidWorks .sldmat file."""
    library = Path(material_library)
    try:
        root = ElementTree.parse(library).getroot()  # noqa: S314 - the user explicitly selects this local CAD library.
        names = tuple(node.attrib["name"] for node in root.iter() if node.tag.endswith("material") and node.attrib.get("name"))
    except (OSError, ElementTree.ParseError) as exc:
        raise SolidWorksMaterialLibraryError("Не удалось прочитать выбранную библиотеку материалов SolidWorks.") from exc
    if not names:
        raise SolidWorksMaterialLibraryError("В выбранной библиотеке SolidWorks нет материалов.")
    return names


def _validate_material_library(material_library: str | Path | None, material_name: str | None) -> Path:
    if not material_library:
        raise SolidWorksMaterialLibraryError("Не выбрана библиотека материалов SolidWorks (.sldmat).")
    library = Path(material_library)
    names = available_materials(library)
    if not material_name or material_name not in names:
        raise SolidWorksMaterialLibraryError("Не выбран материал из библиотеки SolidWorks.")
    return library


def _ensure_material_library_is_configured(api: dict[str, object], sw, library: Path) -> None:
    """Require an existing corporate SolidWorks setup; never alter it."""
    try:
        databases = sw.GetMaterialDatabases()
        configured = tuple(str(database) for database in (databases or ()))
        target = str(library.resolve()).casefold()
        if not any(str(Path(database).resolve()).casefold() == target for database in configured):
            raise SolidWorksMaterialLibraryError(
                "Выбранная библиотека не подключена в SolidWorks. "
                "Добавьте её в Параметры → Расположение файлов → Базы данных материалов."
            )
    except Exception as exc:
        if isinstance(exc, SolidWorksMaterialLibraryError):
            raise
        raise SolidWorksExportError(
            "Не удалось проверить список библиотек материалов SolidWorks."
        ) from exc


def _save(api, model, filename: Path, *, save_references: bool = False) -> None:
    if not filename.parent.is_dir():
        raise SolidWorksExportError(f"Папка для сохранения больше недоступна: {filename.parent}.")
    if filename.exists():
        raise SolidWorksExportError(f"Файл уже существует, сохранение отменено: {filename}.")
    _flag_methods(model, "ClearSelection2", "EditRebuild3")
    model.ClearSelection2(True)
    model.EditRebuild3()
    version = int(api["Convert"].ToInt32(api["const"]["save_version"].swSaveAsCurrentVersion))
    options = int(api["Convert"].ToInt32(api["const"]["save_options"].swSaveAsOptions_Silent))
    if save_references:
        # STEP assemblies contain unsaved imported components. Without this
        # flag SolidWorks saves the assembly but loses them on reopening.
        options |= 4  # swSaveAsOptions_SaveReferenced
    if hasattr(model, "_FlagAsMethod"):
        extension = model.Extension
        _flag_methods(extension, "SaveAs")
        byref_i4 = api["pythoncom"].VT_BYREF | api["pythoncom"].VT_I4
        errors = api["win32"].VARIANT(byref_i4, 0)
        warnings = api["win32"].VARIANT(byref_i4, 0)
        export_data = api["win32"].VARIANT(api["pythoncom"].VT_DISPATCH, None)
        try:
            saved = extension.SaveAs(str(filename), version, options, export_data, errors, warnings)
        except Exception as exc:
            LOGGER.exception("cad.save.failed path=%s", filename)
            raise SolidWorksExportError(f"Ошибка SolidWorks при сохранении {filename}: {exc}") from exc
        LOGGER.info("cad.save path=%s saved=%s errors=%s warnings=%s", filename, saved, errors.value, warnings.value)
        if not saved:
            raise SolidWorksExportError(
                f"SolidWorks не сохранил файл {filename} "
                f"(код ошибки: {errors.value}, предупреждения: {warnings.value})."
            )
    else:
        extension = model.Extension
        _flag_methods(extension, "SaveAs")
        saved = extension.SaveAs(str(filename), version, options, None)
        if saved is False:
            raise SolidWorksExportError(f"SolidWorks не сохранил файл {filename}.")
    if not filename.exists():
        raise SolidWorksExportError(f"SolidWorks не сохранил файл {filename.name}.")


def _matrix(beam: Beam3D) -> tuple[float, ...]:
    """Map PalletLab's X/Y/Z to the proven SolidWorks assembly axes.

    PalletLab: X — length, Y — width, Z — height.
    SolidWorks template: X — length, Y — height, negative Z — width.
    The local Z axis of every generated part is its long edge.
    """
    if beam.orientation == "length":
        # Beam spans the pallet's X direction.
        # The local cross-width axis points into +Z, so all longitudinal
        # beams use positive SolidWorks Z coordinates.  The local height axis
        # is inverted to keep the transformation right-handed.
        axes = ((0.0, 0.0, 1.0), (0.0, -1.0, 0.0), (1.0, 0.0, 0.0))
        # The part extrusion starts at its local Z=0 face, while a Beam3D
        # coordinate is its centre.  All lengthwise beams start at X=0.
        origin = (0.0, _metres(beam.z), _metres(beam.y))
    else:
        # Beam spans the pallet's Y direction.  Its local Z=0 start face is
        # pinned to SolidWorks Z=0 and the beam grows in the positive Z
        # direction, rather than placing the pallet in negative coordinates.
        axes = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        # All widthwise beams start at Y=0 (SolidWorks Z=0).
        origin = (_metres(beam.x), _metres(beam.z), 0.0)
    return (*axes[0], *axes[1], *axes[2], *origin, 1.0, 0.0, 0.0, 0.0)


def _create_assembly(api, sw, template: Path, result: PalletResult, parts, filename: Path) -> None:
    _new_document(sw, template, filename.name)
    assembly = api["win32"].GetActiveObject("SldWorks.Application").ActiveDoc
    if assembly is None:
        raise SolidWorksExportError("Не удалось получить сборку SolidWorks.")
    if assembly is None:
        raise SolidWorksExportError("Не удалось получить сборку SolidWorks.")
    placements = []
    for beam in result.beams_3d:
        key = (beam.orientation, beam.size_x, beam.size_y, beam.size_z)
        placements.append((parts[key], _matrix(beam)))
    pythoncom = api["pythoncom"]
    names = api["win32"].VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BSTR, tuple(str(path) for path, _ in placements))
    transforms = api["win32"].VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, tuple(value for _, matrix in placements for value in matrix))
    coordinate_systems = api["win32"].VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BSTR, tuple("" for _ in placements))
    _flag_methods(assembly, "AddComponents3", "EditRebuild3", "ShowNamedView2", "ViewZoomtofit2")
    if assembly.AddComponents3(names, transforms, coordinate_systems) is None:
        raise SolidWorksExportError("SolidWorks не добавил детали в сборку.")
    assembly.EditRebuild3()
    try:
        assembly.ShowNamedView2("", api["Convert"].ToInt32(api["const"]["views"].swIsometricView))
        assembly.ViewZoomtofit2()
    except Exception:
        LOGGER.debug("SolidWorks does not support optional assembly view fitting.", exc_info=True)
    _save(api, assembly, filename)


def _solidworks_step_component_transform(placement_matrix: Sequence[Sequence[float]]) -> tuple[float, ...]:
    """Map the STEP placement from pallet coordinates into SolidWorks axes."""
    if len(placement_matrix) != 4 or any(len(row) != 4 for row in placement_matrix):
        raise SolidWorksExportError("Матрица размещения STEP-модели должна иметь размер 4×4.")
    # AddComponents3 stores the transformed local axes in rows. PalletLab's
    # matrix stores them in columns, and the pallet assembly uses +Z for width.
    rotation = tuple(
        (float(placement_matrix[0][column]), float(placement_matrix[2][column]),
         float(placement_matrix[1][column]))
        for column in range(3)
    )
    translation = (
        float(placement_matrix[0][3]) / 1000.0,
        float(placement_matrix[2][3]) / 1000.0,
        float(placement_matrix[1][3]) / 1000.0,
    )
    return (*rotation[0], *rotation[1], *rotation[2], *translation, 1.0, 0.0, 0.0, 0.0)


def _create_export_assembly(
    api: dict[str, object],
    sw,
    template: Path,
    part_template: Path,
    pallet_assembly: Path,
    step_model_path: Path,
    placement_matrix: Sequence[Sequence[float]],
    filename: Path,
    name_for: Callable[[str, str], str] | None = None,
) -> Path:
    started = time.perf_counter()
    if not pallet_assembly.is_file():
        raise SolidWorksExportError(f"Модель поддона не найдена: {pallet_assembly}")
    if not step_model_path.is_file():
        raise SolidWorksExportError(f"Исходная STEP-модель не найдена: {step_model_path}")

    if step_model_path.suffix.lower() in {".sldprt", ".sldasm"}:
        from palletlab.importers.step_model import native_cache_configuration
        configuration = native_cache_configuration(step_model_path)
        if not configuration:
            raise SolidWorksExportError("Модель SolidWorks или её компоненты изменились. Загрузите модель заново.")
        application = api["win32"].GetActiveObject("SldWorks.Application")
        _flag_methods(application, "GetOpenDocumentByName")
        existing = application.GetOpenDocumentByName(str(step_model_path))
        if existing is not None:
            _flag_methods(existing, "GetSaveFlag")
            if existing.GetSaveFlag() or str(existing.ConfigurationManager.ActiveConfiguration.Name) != configuration:
                raise SolidWorksExportError("Конфигурация или содержимое открытой модели изменились. Загрузите модель заново.")
        imported_part = step_model_path
    else:
        model_directory = filename.parent / "Модель_экспорта"
        model_directory.mkdir(exist_ok=True)
        copied_model = model_directory / step_model_path.name
        try:
            shutil.copy2(step_model_path, copied_model)
        except OSError as exc:
            raise SolidWorksExportError(f"Не удалось скопировать STEP-модель в папку экспорта: {exc}") from exc
        imported_part = model_directory / f"{step_model_path.stem}.SLDPRT"
        application = api["win32"].GetActiveObject("SldWorks.Application")
        if name_for:
            imported_part = _import_step_model(api, application, copied_model, imported_part, part_template, template, name_for)
        else:
            imported_part = _import_step_model(api, application, copied_model, imported_part, part_template, template)

    LOGGER.info("cad.package.source_ready duration_ms=%d native=%s", round((time.perf_counter() - started) * 1000),
                step_model_path.suffix.lower() in {".sldprt", ".sldasm"})
    _new_document(sw, template, filename.name)
    assembly = api["win32"].GetActiveObject("SldWorks.Application").ActiveDoc
    if assembly is None:
        raise SolidWorksExportError("Не удалось получить модель упаковки SolidWorks.")
    identity = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0)
    transforms = (identity, _solidworks_step_component_transform(placement_matrix))
    pythoncom = api["pythoncom"]
    names = api["win32"].VARIANT(
        pythoncom.VT_ARRAY | pythoncom.VT_BSTR, (str(pallet_assembly), str(imported_part))
    )
    matrices = api["win32"].VARIANT(
        pythoncom.VT_ARRAY | pythoncom.VT_R8, tuple(value for matrix in transforms for value in matrix)
    )
    coordinate_systems = api["win32"].VARIANT(
        pythoncom.VT_ARRAY | pythoncom.VT_BSTR, ("", "")
    )
    _flag_methods(assembly, "AddComponents3", "EditRebuild3", "ShowNamedView2", "ViewZoomtofit2")
    if assembly.AddComponents3(names, matrices, coordinate_systems) is None:
        raise SolidWorksExportError("SolidWorks не добавил модели в сборку экспорта.")
    LOGGER.info("cad.package.components_added duration_ms=%d", round((time.perf_counter() - started) * 1000))
    assembly.EditRebuild3()
    try:
        assembly.ShowNamedView2("", api["Convert"].ToInt32(api["const"]["views"].swIsometricView))
        assembly.ViewZoomtofit2()
    except Exception:
        LOGGER.debug("SolidWorks does not support optional package-assembly view fitting.", exc_info=True)
    _ensure_packaging_directory(filename.parent)
    _save(api, assembly, filename)
    LOGGER.info("cad.package.saved duration_ms=%d", round((time.perf_counter() - started) * 1000))
    return Path(imported_part)


def _ensure_packaging_directory(directory: Path) -> None:
    """Restore the export's empty packaging folder if it disappeared during preparation."""
    if not directory.parent.is_dir():
        raise SolidWorksExportError(f"Родительская папка экспорта недоступна: {directory.parent}.")
    try:
        directory.mkdir(exist_ok=True)
    except OSError as exc:
        raise SolidWorksExportError(f"Не удалось подготовить папку упаковки {directory}: {exc}") from exc
    LOGGER.info("cad.package.directory_ready path=%s", directory)


def _import_step_model(
    api: dict[str, object], application, step_path: Path, imported_part: Path, part_template: Path,
    assembly_template: Path,
    name_for: Callable[[str, str], str] | None = None,
) -> Path:
    """Import a neutral STEP file with SolidWorks' translator and save it natively."""
    template_preference = api["const"]["user_preferences"].swDefaultTemplatePart
    assembly_preference = api["const"]["user_preferences"].swDefaultTemplateAssembly
    always_default_preference = api["const"]["user_preference_toggles"].swAlwaysUseDefaultTemplates
    interconnect_preference = api["const"]["user_preference_toggles"].swMultiCAD_Enable3DInterconnect
    multibody_preference = api["const"]["user_preference_toggles"].swImportMultBodyAsPartData
    search_folders_preference = api["const"]["user_preference_toggles"].swUseFolderSearchRules
    previous_template = application.GetUserPreferenceStringValue(template_preference)
    previous_assembly = application.GetUserPreferenceStringValue(assembly_preference)
    previous_always_default = application.GetUserPreferenceToggle(always_default_preference)
    previous_interconnect = application.GetUserPreferenceToggle(interconnect_preference)
    previous_multibody = application.GetUserPreferenceToggle(multibody_preference)
    previous_search_folders = application.GetUserPreferenceToggle(search_folders_preference)
    _flag_methods(application, "GetCurrentWorkingDirectory", "SetCurrentWorkingDirectory")
    try:
        previous_directory = application.GetCurrentWorkingDirectory()
        if not isinstance(previous_directory, str) or not previous_directory:
            raise ValueError("SolidWorks не вернул текущую папку")
    except Exception as exc:
        raise SolidWorksExportError("Не удалось определить рабочую папку SolidWorks перед импортом STEP.") from exc
    try:
        if not application.SetCurrentWorkingDirectory(str(imported_part.parent.resolve())):
            raise SolidWorksExportError("Не удалось задать папку экспорта для компонентов STEP в SolidWorks.")
        application.SetUserPreferenceToggle(search_folders_preference, False)
        if application.GetUserPreferenceToggle(search_folders_preference):
            raise SolidWorksExportError("Не удалось отключить поиск компонентов вне папки экспорта SolidWorks.")
        if not application.SetUserPreferenceStringValue(template_preference, str(part_template)):
            raise SolidWorksExportError("Не удалось временно настроить шаблон детали для импорта STEP в SolidWorks.")
        if not application.SetUserPreferenceStringValue(assembly_preference, str(assembly_template)):
            raise SolidWorksExportError("Не удалось временно настроить шаблон сборки для импорта STEP в SolidWorks.")
        application.SetUserPreferenceToggle(always_default_preference, True)
        if application.GetUserPreferenceToggle(always_default_preference) is not True:
            raise SolidWorksExportError("Не удалось отключить запрос шаблона при импорте STEP в SolidWorks.")

        # 3D Interconnect can show a modal assembly-template dialog during
        # STEP import even when default templates are configured.
        application.SetUserPreferenceToggle(interconnect_preference, False)
        if application.GetUserPreferenceToggle(interconnect_preference):
            raise SolidWorksExportError("Не удалось отключить 3D Interconnect для импорта STEP.")
        application.SetUserPreferenceToggle(multibody_preference, False)
        if application.GetUserPreferenceToggle(multibody_preference):
            raise SolidWorksExportError("Не удалось настроить импорт многотельной STEP-модели.")

        import_data = application.GetImportFileData(str(step_path))
        if import_data is None:
            raise SolidWorksExportError(
                f"SolidWorks не подготовил параметры импорта STEP-модели {step_path.name}."
            )
        import_data.MapConfigurationData = False
        byref_i4 = api["pythoncom"].VT_BYREF | api["pythoncom"].VT_I4
        errors = api["win32"].VARIANT(byref_i4, 0)
        imported = application.LoadFile4(str(step_path), "r", import_data, errors)
        if isinstance(imported, tuple):
            imported = imported[0]
        if imported is None and errors.value == 1:
            # Some valid STEP assemblies (including exports from C3D) are
            # rejected by the SolidWorks translator. Re-encode their B-rep
            # geometry with the same OpenCascade reader used by the viewport.
            compatible_path = step_path.with_name("palletlab-compatible.step")
            if compatible_path == step_path:
                compatible_path = step_path.with_name("palletlab-compatible-copy.step")
            _write_compatible_step(step_path, compatible_path)
            import_data = application.GetImportFileData(str(compatible_path))
            if import_data is not None:
                import_data.MapConfigurationData = False
                errors = api["win32"].VARIANT(byref_i4, 0)
                imported = application.LoadFile4(str(compatible_path), "r", import_data, errors)
                if isinstance(imported, tuple):
                    imported = imported[0]
        if imported is None:
            raise SolidWorksExportError(
                f"SolidWorks не импортировал STEP-модель {step_path.name}; "
                f"код загрузки: {errors.value}."
            )
        _flag_methods(imported, "GetType")
        document_type = imported.GetType()
        if document_type not in (1, 2):
            raise SolidWorksExportError(f"SolidWorks вернул неподдерживаемый тип STEP-модели: {document_type}.")
        if name_for:
            imported_part = imported_part.with_name(name_for("assembly" if document_type == 2 else "part", imported_part.stem) + ".SLDPRT")
        native_model = imported_part.with_suffix(".SLDASM") if document_type == 2 else imported_part
        if document_type == 2:
            _validate_imported_assembly_paths(api, imported, native_model.parent)
            _save(api, imported, native_model, save_references=True)
            _validate_imported_assembly_paths(api, imported, native_model.parent, require_saved=True)
        else:
            _save(api, imported, native_model)
        return native_model
    finally:
        restore_errors = []
        try:
            application.SetUserPreferenceToggle(search_folders_preference, previous_search_folders)
            if application.GetUserPreferenceToggle(search_folders_preference) != previous_search_folders:
                restore_errors.append("поиск компонентов")
        except Exception as exc:
            restore_errors.append(f"поиск компонентов: {exc}")
        try:
            if not application.SetCurrentWorkingDirectory(previous_directory):
                restore_errors.append("рабочая папка")
        except Exception as exc:
            restore_errors.append(f"рабочая папка: {exc}")
        try:
            if not application.SetUserPreferenceStringValue(template_preference, previous_template):
                restore_errors.append("шаблон детали")
        except Exception as exc:
            restore_errors.append(f"шаблон детали: {exc}")
        try:
            if not application.SetUserPreferenceStringValue(assembly_preference, previous_assembly):
                restore_errors.append("шаблон сборки")
        except Exception as exc:
            restore_errors.append(f"шаблон сборки: {exc}")
        try:
            application.SetUserPreferenceToggle(multibody_preference, previous_multibody)
            if application.GetUserPreferenceToggle(multibody_preference) != previous_multibody:
                restore_errors.append("настройка импорта многотельных моделей")
        except Exception as exc:
            restore_errors.append(f"настройка импорта многотельных моделей: {exc}")
        try:
            application.SetUserPreferenceToggle(interconnect_preference, previous_interconnect)
            if application.GetUserPreferenceToggle(interconnect_preference) != previous_interconnect:
                restore_errors.append("3D Interconnect")
        except Exception as exc:
            restore_errors.append(f"3D Interconnect: {exc}")
        try:
            application.SetUserPreferenceToggle(always_default_preference, previous_always_default)
            if application.GetUserPreferenceToggle(always_default_preference) != previous_always_default:
                restore_errors.append("настройка шаблонов")
        except Exception as exc:
            restore_errors.append(f"настройка шаблонов: {exc}")
        if restore_errors:
            raise SolidWorksExportError(
                "Не удалось восстановить настройки SolidWorks после импорта STEP: "
                + ", ".join(restore_errors)
            )


def _validate_imported_assembly_paths(
    api: dict[str, object], assembly, directory: Path, *, require_saved: bool = False,
) -> None:
    """Never save referenced documents outside the newly created import folder."""
    try:
        _flag_methods(assembly, "GetComponents")
        components = assembly.GetComponents(False)
        if components is None:
            raise SolidWorksExportError("SolidWorks не вернул компоненты импортированной сборки; сохранение отменено.")
        root = directory.resolve()
        missing: set[Path] = set()
        for item in components:
            component = api["win32"].Dispatch(item)
            _flag_methods(component, "GetPathName")
            name = component.GetPathName()
            if not isinstance(name, str) or not name or not Path(name).resolve().is_relative_to(root):
                raise SolidWorksExportError(
                    "Импортированная сборка SolidWorks ссылается на компонент вне папки экспорта: "
                    f"{name or 'путь не указан'}. Сохранение отменено."
                )
            if require_saved and not component.IsVirtual and not Path(name).is_file():
                missing.add(Path(name))
        if missing:
            example = sorted(missing, key=str)[0]
            raise SolidWorksExportError(
                f"SolidWorks не сохранил файлы компонентов импортированной сборки ({len(missing)}). "
                f"Например: {example.name}. Экспорт отменён."
            )
    except SolidWorksExportError:
        raise
    except Exception as exc:
        raise SolidWorksExportError("Не удалось проверить пути компонентов импортированной сборки SolidWorks.") from exc


def _write_compatible_step(source: Path, destination: Path) -> None:
    """Re-encode STEP geometry when the SolidWorks translator rejects the source.

    Keep the original alongside this file: STEPControl transfers geometry, not
    all assembly names, colours or other product metadata.
    """
    try:
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.Interface import Interface_Static
        from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer

        reader = STEPControl_Reader()
        if reader.ReadFile(str(source)) != IFSelect_RetDone or reader.TransferRoots() == 0:
            raise ValueError("OpenCascade не смог прочитать геометрию")
        shape = reader.OneShape()
        if shape.IsNull():
            raise ValueError("STEP-файл не содержит геометрии")
        writer = STEPControl_Writer()
        previous_assembly_mode = Interface_Static.IVal_s("write.step.assembly")
        try:
            # Import the geometric compound as a single STEP representation.
            # Expanding a large compound into hundreds of nested documents can
            # exhaust SolidWorks' resources before the model is loaded.
            if not Interface_Static.SetIVal_s("write.step.assembly", 0):
                raise ValueError("OpenCascade не смог настроить совместимое представление")
            if writer.Transfer(shape, STEPControl_AsIs) != IFSelect_RetDone:
                raise ValueError("OpenCascade не смог подготовить геометрию")
            if writer.Write(str(destination)) != IFSelect_RetDone or not destination.is_file():
                raise ValueError("OpenCascade не смог сохранить совместимую копию")
        finally:
            Interface_Static.SetIVal_s("write.step.assembly", previous_assembly_mode)
    except Exception as exc:
        raise SolidWorksExportError(f"Не удалось подготовить STEP-модель для SolidWorks: {exc}") from exc
