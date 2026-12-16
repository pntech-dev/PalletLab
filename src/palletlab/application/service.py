"""Commands shared by the current and future desktop frontends."""

from __future__ import annotations

from dataclasses import replace
from collections import Counter
import json
import logging
from math import isfinite
from pathlib import Path
from typing import Any, Callable, cast

from palletlab.application.snapshots import project_snapshot
from palletlab.controllers.pallet_controller import PalletController
from palletlab.core.models import BeamSection, DirectionInput, LayerInput
from palletlab.core.beam_array import array_centres
from palletlab.core.calculator import calculate_direction, direction_for_envelope
from palletlab.core.models import InsertionSlot
from palletlab.core.validation import CalculationError
from palletlab.core.materials import MATERIALS
from palletlab.core.persistence import (
    ProjectPersistenceError,
    load_project_with_history,
    project_from_dict,
    project_to_dict,
    save_project,
)
from palletlab.core.project_state import ProjectState, beam_layer_ids
from palletlab.exporters.kompas import KompasExportError, export_pallet as export_kompas_pallet
from palletlab.exporters.solidworks import SolidWorksExportError, export_pallet as export_solidworks_pallet
from palletlab.exporters.drawings import (
    DrawingExportError,
    DrawingScope,
    DrawingTemplateError,
    packaging_specification_rows,
)
from palletlab.exporters.kompas import create_drawings as create_kompas_drawings
from palletlab.exporters.solidworks import create_drawings as create_solidworks_drawings

LOGGER = logging.getLogger(__name__)


def _save_exported_project(state: ProjectState, output: Path, history: object | None,
                           length: float, width: float) -> Path:
    """Save beside the structured CAD folders without replacing existing projects."""
    root = output.parent
    index = 1
    while True:
        suffix = "" if index == 1 else f" ({index})"
        destination = root / f"Поддон_{length:g}x{width:g}{suffix}.palletlab.json"
        try:
            with destination.open("xb"):
                pass
        except FileExistsError:
            index += 1
            continue
        try:
            save_project(destination, state, history)
        except Exception:
            if destination.exists() and destination.stat().st_size == 0:
                destination.unlink()
            raise
        return destination


class ApplicationService:
    """Run validated project commands without exposing a GUI toolkit to callers."""

    def array_beams(self, project: object, source: object, options: object) -> dict[str, Any]:
        """Insert an array as one atomic edit of a layer's beam grid."""
        try:
            state = project_from_dict(project)
            if not isinstance(source, dict) or not isinstance(options, dict):
                raise ValueError("Некорректные параметры массива.")
            layer_id, index = source.get("layerId"), source.get("layerIndex")
            count, direction, mode = options.get("count"), options.get("direction"), options.get("mode")
            if (not isinstance(layer_id, str) or not isinstance(index, int) or isinstance(index, bool)
                    or not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= 200
                    or direction not in ("positive", "negative", "both") or mode not in ("gap", "target")):
                raise ValueError("Некорректные параметры массива.")
            if layer_id in state.locked_layer_ids:
                raise ValueError("Слой заблокирован. Сначала разблокируйте его.")
            controller, errors = self._controller_for(state)
            if controller.recalculate_from_state(show_error=False) is None or state.result is None:
                raise ValueError(errors[-1] if errors else "Не удалось рассчитать поддон.")
            original = state.result
            locked_geometry = _locked_layer_geometry(state)
            locked_content = _locked_layer_content(state)
            beam = next((b for b in original.beams_3d if (b.layer_id, b.layer_index) == (layer_id, index)), None)
            layer = next((item for item in state.layers if item.layer_id == layer_id), None)
            manual = next((item for item in state.manual_beams if item.beam_id == layer_id and index == 0), None)
            physical_ids = beam_layer_ids(state.layers, state.manual_beams)
            physical_layer = physical_ids.get(layer_id, layer_id)
            if physical_layer in state.locked_layer_ids:
                raise ValueError("Слой заблокирован. Сначала разблокируйте его.")
            if beam is None or (layer is None and manual is None):
                raise ValueError("Выберите исходный брус слоя.")
            axis = layer.axis if layer else ("length" if beam.orientation == "width" else "width")
            coordinate = (lambda b: b.x) if axis == "length" else (lambda b: b.y)
            width_of = (lambda b: b.size_x) if axis == "length" else (lambda b: b.size_y)
            source_width = width_of(beam)
            sides = (-1, 1) if direction == "both" else ((1,) if direction == "positive" else (-1,))
            targets = options.get("targets", [])
            if not isinstance(targets, list):
                raise ValueError("Выберите конечные брусья.")
            positions = []
            for side in sides:
                if mode == "gap":
                    gap = options.get("gap")
                    if not isinstance(gap, (int, float)) or isinstance(gap, bool):
                        raise ValueError("Укажите зазор между брусьями.")
                    positions.extend(array_centres(coordinate(beam), source_width, count, direction=side, gap=gap))
                else:
                    candidates = [b for b in original.beams_3d if any(
                        isinstance(t, dict) and (t.get("layerId"), t.get("layerIndex")) == (b.layer_id, b.layer_index)
                        for t in targets) and physical_ids.get(b.layer_id, b.layer_id) == physical_layer
                        and b.orientation == beam.orientation and (coordinate(b) - coordinate(beam)) * side > 0]
                    if len(candidates) != 1:
                        raise ValueError("Выберите по одному конечному брусу в каждом направлении.")
                    target = candidates[0]
                    positions.extend(array_centres(coordinate(beam), source_width, count, direction=side,
                                                   target=coordinate(target), target_width=width_of(target)))
            if manual is not None:
                known = {item.beam_id for item in state.manual_beams}
                for position in sorted(positions):
                    number = 1
                    while f"manual-{number}" in known:
                        number += 1
                    beam_id = f"manual-{number}"
                    known.add(beam_id)
                    side = "max" if position > coordinate(beam) else "min"
                    face = ("x_" if axis == "length" else "y_") + side
                    state.manual_beams.append(replace(
                        manual, beam_id=beam_id, reference_support=(layer_id, index),
                        reference_face=face, distance=abs(position - coordinate(beam)) - source_width,
                        second_reference_support=None, second_reference_face=None,
                    ))
                if controller.recalculate_from_state(show_error=False) is None:
                    raise ValueError(errors[-1] if errors else "Не удалось построить массив.")
                if _locked_layer_geometry(state) != locked_geometry or _locked_layer_content(state) != locked_content:
                    raise ValueError("Операция изменяет заблокированный слой.")
                return {"ok": True, "snapshot": project_snapshot(state)}
            for position in sorted(positions):
                current = state.result
                if current is None:
                    raise ValueError("Не удалось пересчитать поддон.")
                for other in current.beams_3d:
                    if (physical_ids.get(other.layer_id, other.layer_id) == physical_layer
                            and other.orientation == beam.orientation
                            and abs(coordinate(other) - position) < (source_width + width_of(other)) / 2 - 1e-7):
                        raise ValueError("Брус массива пересекается с существующим брусом.")
                current_layer = next(item for item in state.layers if item.layer_id == layer_id)
                envelope = current.length_result if axis == "length" else current.width_result
                grid = calculate_direction(direction_for_envelope(current_layer.direction, envelope.raw_pallet_size))
                slot_index = next((i for i in range(len(grid.gaps))
                                   if grid.beam_centers[i] < position < grid.beam_centers[i + 1]), None)
                if slot_index is None:
                    raise ValueError("Брус массива находится за пределами слоя.")
                clear_gap = position - grid.beam_centers[slot_index] - grid.beam_width
                maximum = grid.gaps[slot_index] - grid.beam_width
                slot = InsertionSlot(axis, slot_index, maximum, clear_gap, layer_id)
                if not controller.begin_insertion(slot) or controller.confirm_insertion(clear_gap) is None:
                    raise ValueError(errors[-1] if errors else "Брус массива не помещается в слой.")
                sections = state.layer_sections if state.multi_layer_mode else state.beam_sections
                sections[(layer_id, slot_index + 1)] = BeamSection(beam.size_z, source_width)
                if controller.recalculate_from_state(show_error=False) is None:
                    raise ValueError(errors[-1] if errors else "Не удалось пересчитать поддон.")
            def geometry(item):
                return (item.x, item.y, item.z, item.size_x, item.size_y, item.size_z, item.orientation)
            if Counter(map(geometry, original.beams_3d)) - Counter(map(geometry, state.result.beams_3d)):
                raise ValueError("Массив изменяет существующие брусья. Выберите другое расположение.")
            copies = Counter(map(geometry, state.result.beams_3d)) - Counter(map(geometry, original.beams_3d))
            copy_positions = sorted((item[0] if axis == "length" else item[1]) for item in copies.elements())
            if len(copy_positions) != len(positions) or any(abs(a - b) > 1e-6 for a, b in zip(copy_positions, sorted(positions))):
                raise ValueError("Не удалось сохранить точное расположение брусьев массива.")
            if _locked_layer_geometry(state) != locked_geometry or _locked_layer_content(state) != locked_content:
                raise ValueError("Операция изменяет заблокированный слой.")
            return {"ok": True, "snapshot": project_snapshot(state)}
        except (ProjectPersistenceError, CalculationError, ValueError) as exc:
            return {"ok": False, "error": str(exc)}

    def calculate(self, project: object) -> dict[str, Any]:
        """Validate *project*, rebuild it and return a frontend-safe snapshot."""
        try:
            state = project_from_dict(project)
        except ProjectPersistenceError as exc:
            return {"ok": False, "error": str(exc)}

        controller, errors = self._controller_for(state)
        result = controller.recalculate_from_state(show_error=False)
        if result is None:
            return {"ok": False, "error": errors[-1] if errors else "Не удалось рассчитать поддон."}
        return {"ok": True, "snapshot": project_snapshot(state)}

    def delete_beams(self, project: object, selection: object) -> dict[str, Any]:
        """Delete the selected rendered beams through the existing controller command."""
        try:
            state = project_from_dict(project)
        except ProjectPersistenceError as exc:
            return {"ok": False, "error": str(exc)}
        selections, error = _deletion_selection(selection)
        if error:
            return {"ok": False, "error": error}

        locked_before = _locked_layer_content(state)
        controller, errors = self._controller_for(state)
        if controller.recalculate_from_state(show_error=False) is None:
            return {"ok": False, "error": errors[-1] if errors else "Не удалось рассчитать поддон."}
        for layer_id, indices in selections.items():
            for index in indices:
                if not controller.set_deletion_selection(layer_id, index, True):
                    return {"ok": False, "error": errors[-1] if errors else "Выбранный брус больше не существует."}
        if controller.confirm_deletion() is None:
            return {"ok": False, "error": errors[-1] if errors else "Не удалось удалить выбранные брусья."}
        if controller.recalculate_from_state(show_error=False) is None:
            return {"ok": False, "error": errors[-1] if errors else "Не удалось пересчитать поддон."}
        if _locked_layer_content(state) != locked_before:
            return {"ok": False, "error": "Операция изменяет заблокированный слой. Сначала разблокируйте его."}
        return {"ok": True, "snapshot": project_snapshot(state)}

    def change_beam_sections(self, project: object, selection: object, section: object) -> dict[str, Any]:
        """Apply one validated cross-section to selected rendered beams."""
        try:
            state = project_from_dict(project)
        except ProjectPersistenceError as exc:
            return {"ok": False, "error": str(exc)}
        selections, error = _deletion_selection(selection)
        if error:
            return {"ok": False, "error": error}
        beam_section, error = _beam_section(section)
        if error:
            return {"ok": False, "error": error}

        locked_before = _locked_layer_content(state)
        controller, errors = self._controller_for(state)
        if controller.recalculate_from_state(show_error=False) is None:
            return {"ok": False, "error": errors[-1] if errors else "Не удалось рассчитать поддон."}
        for layer_id, indices in selections.items():
            for index in indices:
                controller.set_section_selection(layer_id, index, True)
        if controller.apply_section_change(beam_section) is None:
            return {"ok": False, "error": errors[-1] if errors else "Не удалось изменить сечение бруса."}
        if _locked_layer_content(state) != locked_before:
            return {"ok": False, "error": "Операция изменяет заблокированный слой. Сначала разблокируйте его."}
        return {"ok": True, "snapshot": project_snapshot(state)}

    def change_beam_distance(self, project: object, target: object, face_distance: object) -> dict[str, Any]:
        """Move a rendered beam face using the established controller rules.

        The viewport sends the identity already present in an editable dimension
        snapshot.  Keeping the conversion here means React never needs to know
        how support distances, manual beams, or pallet envelope dimensions are
        represented in the persisted project.
        """
        try:
            state = project_from_dict(project)
        except ProjectPersistenceError as exc:
            return {"ok": False, "error": str(exc)}
        layer_id, beam_index, error = _distance_target(target)
        if error:
            return {"ok": False, "error": error}
        if (
            not isinstance(face_distance, (int, float))
            or isinstance(face_distance, bool)
            or not isfinite(face_distance)
        ):
            return {"ok": False, "error": "Расстояние должно быть конечным числом."}

        locked_before = _locked_layer_content(state)
        controller, errors = self._controller_for(state)
        if controller.recalculate_from_state(show_error=False) is None:
            return {"ok": False, "error": errors[-1] if errors else "Не удалось рассчитать поддон."}
        controller.begin_distance_edit(layer_id, beam_index)
        locked_geometry = _locked_layer_geometry(state)
        if controller.confirm_distance_edit(float(face_distance)) is None:
            return {"ok": False, "error": errors[-1] if errors else "Не удалось изменить расстояние."}
        if controller.recalculate_from_state(show_error=False) is None:
            return {"ok": False, "error": errors[-1] if errors else "Не удалось пересчитать поддон."}
        if _locked_layer_content(state) != locked_before or _locked_layer_geometry(state) != locked_geometry:
            return {"ok": False, "error": "Операция изменяет заблокированный слой. Сначала разблокируйте его."}
        return {"ok": True, "snapshot": project_snapshot(state)}

    def insert_beam(self, project: object, slot: object, clear_gap: object) -> dict[str, Any]:
        """Insert one beam through a snapshot insertion slot."""
        try:
            state = project_from_dict(project)
        except ProjectPersistenceError as exc:
            return {"ok": False, "error": str(exc)}
        insertion_slot, error = _insertion_slot(slot)
        if error:
            return {"ok": False, "error": error}
        if not isinstance(clear_gap, (int, float)) or isinstance(clear_gap, bool) or not isfinite(clear_gap):
            return {"ok": False, "error": "Зазор должен быть конечным числом."}
        locked_before = _locked_layer_content(state)
        controller, errors = self._controller_for(state)
        if controller.recalculate_from_state(show_error=False) is None:
            return {"ok": False, "error": errors[-1] if errors else "Не удалось рассчитать поддон."}
        if not controller.begin_insertion(insertion_slot):
            return {"ok": False, "error": "Точка вставки больше недоступна."}
        if controller.confirm_insertion(float(clear_gap)) is None:
            return {"ok": False, "error": errors[-1] if errors else "Не удалось добавить брус."}
        if controller.recalculate_from_state(show_error=False) is None:
            return {"ok": False, "error": errors[-1] if errors else "Не удалось пересчитать поддон."}
        if _locked_layer_content(state) != locked_before:
            return {"ok": False, "error": "Операция изменяет заблокированный слой. Сначала разблокируйте его."}
        return {"ok": True, "snapshot": project_snapshot(state)}

    def add_manual_beam(self, project: object, supports: object, options: object) -> dict[str, Any]:
        """Create a manually supported beam selected in the web viewport."""
        try:
            state = project_from_dict(project)
        except ProjectPersistenceError as exc:
            return {"ok": False, "error": str(exc)}
        parsed_supports, error = _manual_supports(supports)
        if error:
            return {"ok": False, "error": error}
        distance, section, reference, reference_face, start_point, error = _manual_options(options)
        if error:
            return {"ok": False, "error": error}
        second_reference = None
        second_reference_face = None
        if isinstance(options, dict) and options.get("secondReference") is not None:
            parsed, error = _manual_supports([options["secondReference"], {"layerId": "_placeholder", "layerIndex": 0}])
            second_reference_face = options.get("secondReferenceFace")
            if error or reference is None or second_reference_face not in {"x_min", "x_max", "y_min", "y_max"}:
                return {"ok": False, "error": "Некорректная вторая грань точки отсчёта."}
            second_reference = parsed[0]
        locked_before = _locked_layer_content(state)
        controller, errors = self._controller_for(state)
        if controller.recalculate_from_state(show_error=False) is None:
            return {"ok": False, "error": errors[-1] if errors else "Не удалось рассчитать поддон."}
        result = controller.add_manual_beam(
            parsed_supports[0], parsed_supports[1], distance, section,
            reference_support=reference, reference_face=reference_face,
            start_point=start_point,
            second_reference_support=second_reference, second_reference_face=second_reference_face,
        )
        if result is None:
            return {"ok": False, "error": errors[-1] if errors else "Не удалось добавить брус."}
        if _locked_layer_content(state) != locked_before:
            return {"ok": False, "error": "Операция изменяет заблокированный слой. Сначала разблокируйте его."}
        return {"ok": True, "snapshot": project_snapshot(state)}

    def duplicate_layer(self, project: object, layer_id: object) -> dict[str, Any]:
        """Copy a complete physical layer directly above its source."""
        try:
            state = project_from_dict(project)
        except ProjectPersistenceError as exc:
            return {"ok": False, "error": str(exc)}
        index = next((i for i, layer in enumerate(state.layers) if layer.layer_id == layer_id), None)
        if index is None:
            return {"ok": False, "error": "Выбранный слой больше не существует."}
        controller, errors = self._controller_for(state)
        result = controller.recalculate_from_state(show_error=False)
        if result is None:
            return {"ok": False, "error": errors[-1] if errors else "Не удалось рассчитать поддон."}

        original_layers = beam_layer_ids(state.layers, state.manual_beams)
        original_beams = {beam.layer_id: beam for beam in result.beams_3d if beam.layer_id in original_layers}
        layer_results = {layer.layer_id: layer for layer in result.layers}
        anchored = []
        for manual in state.manual_beams:
            physical = original_layers.get(manual.beam_id)
            beam, layer = original_beams.get(manual.beam_id), layer_results.get(physical)
            if beam is None or layer is None:
                return {"ok": False, "error": "Не удалось определить положение ручного бруса. Проверьте его опоры."}
            anchored.append(replace(manual, physical_layer_id=physical,
                                    layer_offset=beam.z - beam.size_z / 2 - layer.base_z))

        used_ids = {layer.layer_id for layer in state.layers}
        number = 1
        while f"copy-{number}" in used_ids:
            number += 1
        new_id = f"copy-{number}"
        source = state.layers[index]
        if source.copy_source_number is not None:
            source_number = source.copy_source_number
        elif source.layer_id == "length":
            source_number = 1
        elif source.layer_id == "width":
            source_number = 2
        elif source.layer_id.startswith("layer-") and source.layer_id[6:].isdigit():
            suffix = int(source.layer_id[6:])
            source_number = 3 if suffix == 1 else suffix + 1
        else:
            source_number = index + 1
        copy_number = max((layer.copy_number or 0 for layer in state.layers
                           if layer.copy_source_number == source_number), default=0) + 1
        state.multi_layer_mode = True
        state.layers.insert(index + 1, replace(source, layer_id=new_id, align_top=index == 0 or source.align_top,
                                               copy_source_number=source_number, copy_number=copy_number))
        state.layer_sections.update({(new_id, beam_index): section
                                     for (owner, beam_index), section in list(state.layer_sections.items())
                                     if owner == layer_id})
        existing_ids = {beam.beam_id for beam in anchored}
        id_map: dict[str, str] = {}
        for beam in anchored:
            if beam.physical_layer_id == layer_id:
                number = 1
                while f"manual-{number}" in existing_ids:
                    number += 1
                new_beam_id = f"manual-{number}"
                existing_ids.add(new_beam_id)
                id_map[beam.beam_id] = new_beam_id

        def remap(key: tuple[str, int] | None) -> tuple[str, int] | None:
            return (new_id if key[0] == layer_id else id_map.get(key[0], key[0]), key[1]) if key is not None else None

        copies = [replace(beam, beam_id=id_map[beam.beam_id], physical_layer_id=new_id,
                          first_support=remap(beam.first_support),  # type: ignore[arg-type]
                          second_support=remap(beam.second_support),  # type: ignore[arg-type]
                          reference_support=remap(beam.reference_support),
                          second_reference_support=remap(beam.second_reference_support))
                  for beam in anchored if beam.beam_id in id_map]
        state.manual_beams = anchored + copies
        if layer_id in state.hidden_layer_ids:
            state.hidden_layer_ids.append(new_id)
        if layer_id in state.locked_layer_ids:
            state.locked_layer_ids.append(new_id)
        result = controller.recalculate_from_state(show_error=False)
        if result is None:
            return {"ok": False, "error": errors[-1] if errors else "Не удалось продублировать слой."}
        if any(not any(rendered.layer_id == beam.beam_id for rendered in result.beams_3d) for beam in state.manual_beams):
            return {"ok": False, "error": "Не удалось восстановить ручные брусья после дублирования."}
        return {"ok": True, "snapshot": project_snapshot(state), "layerId": new_id}

    def default_project(self) -> dict[str, Any]:
        """Return the same starting configuration as the current desktop reset."""
        length = DirectionInput(70, 50, (1070, 460, 1300, 499), 123, 552, 100, 100, True, 50)
        width = DirectionInput(70, 50, (560, 720), 277, 179, 100, 100, True, 50)
        layers = [
            LayerInput("length", "length", length),
            LayerInput("width", "width", width),
            LayerInput("layer-1", "length", length),
        ]
        state = ProjectState(
            length_input=length,
            width_input=width,
            layers=layers,
            multi_layer_mode=True,
        )
        return cast(dict[str, Any], project_to_dict(state))

    def materials(self) -> list[dict[str, str]]:
        """Return selectable pallet materials without leaking CAD-specific fields."""
        return [{"id": material.id, "name": material.name} for material in MATERIALS.values()]

    def save(self, project: object, path: str, history: object | None = None) -> dict[str, Any]:
        try:
            state = project_from_dict(project)
            save_project(Path(path), state, history)
        except (OSError, ProjectPersistenceError) as exc:
            LOGGER.exception("project.save.failed")
            return {"ok": False, "error": str(exc)}
        return {"ok": True}

    def load(self, path: str) -> dict[str, Any]:
        try:
            state, history, history_warning = load_project_with_history(Path(path))
            return {
                "ok": True,
                "project": project_to_dict(state),
                "history": history,
                "history_warning": history_warning,
            }
        except (OSError, ProjectPersistenceError) as exc:
            LOGGER.exception("project.load.failed")
            return {"ok": False, "error": str(exc)}

    def export_kompas(
        self,
        project: object,
        parent_directory: object,
        include_assembly: object = True,
        include_export_model: object = False,
        project_folder: object = None,
        history: object | None = None,
    ) -> dict[str, Any]:
        """Recalculate and export the current project through KOMPAS-3D.

        The bridge receives a persisted project rather than a viewport snapshot so
        CAD output is always produced by the same calculation path as PyQt.
        """
        state, directory, error = self._export_input(project, parent_directory)
        if error:
            return {"ok": False, "error": error}
        if not isinstance(include_assembly, bool):
            return {"ok": False, "error": "Некорректный выбор модели поддона."}
        if not isinstance(include_export_model, bool):
            return {"ok": False, "error": "Некорректный выбор модели экспорта."}
        if include_export_model and not include_assembly:
            return {"ok": False, "error": "Модель упаковки требует включённую модель поддона."}
        if project_folder is not None and not isinstance(project_folder, str):
            return {"ok": False, "error": "Некорректное имя подпапки проекта."}
        result, error = self._calculate_result(state)
        if error:
            return {"ok": False, "error": error}
        step_model_path, placement_matrix, error = _step_export_data(state, include_export_model, result.pallet_height)
        if error:
            return {"ok": False, "error": error}
        from palletlab.application.cad_conversion import CadConversionError, cross_cad_source, remove_converted_step
        try:
            if include_export_model:
                with cross_cad_source(step_model_path, 'kompas') as export_source:
                    output = export_kompas_pallet(
                        result,
                        directory,
                        state.material_id,
                        include_assembly,
                        step_model_path=export_source,
                        placement_matrix=placement_matrix,
                        **({"geometry_source_path": step_model_path} if export_source != step_model_path else {}),
                        **({"project_folder": project_folder} if project_folder is not None else {}),
                    )
                    if export_source != step_model_path:
                        remove_converted_step(Path(output), project_folder, export_source)
            else:
                output = export_kompas_pallet(result, directory, state.material_id, include_assembly,
                                              **({"project_folder": project_folder} if project_folder is not None else {}))
        except (KompasExportError, CadConversionError, OSError) as exc:
            LOGGER.exception("cad.export_kompas.failed")
            return {"ok": False, "error": str(exc)}
        response: dict[str, Any] = {"ok": True, "output": str(output)}
        if project_folder is not None:
            try:
                response["projectPath"] = str(_save_exported_project(project_from_dict(project), Path(output), history,
                                                                     result.pallet_length, result.pallet_width))
            except (OSError, ProjectPersistenceError) as exc:
                LOGGER.exception("cad.export_project_save.failed")
                return {"ok": False, "output": str(output), "error": f"Модели сохранены в {output}, но не удалось сохранить проект: {exc}"}
        if project_folder is not None and include_export_model:
            response["packagingOutput"] = str(Path(output).parent / "УЧ-Поддон")
        return response

    def export_solidworks(
        self,
        project: object,
        parent_directory: object,
        options: object,
        include_assembly: object = True,
        include_export_model: object = False,
        on_warning: Callable[[str], None] | None = None,
        project_folder: object = None,
        history: object | None = None,
    ) -> dict[str, Any]:
        """Recalculate and export the current project through SolidWorks."""
        state, directory, error = self._export_input(project, parent_directory)
        if error:
            return {"ok": False, "error": error}
        if not isinstance(include_assembly, bool):
            return {"ok": False, "error": "Некорректный выбор модели поддона."}
        if not isinstance(include_export_model, bool):
            return {"ok": False, "error": "Некорректный выбор модели экспорта."}
        if include_export_model and not include_assembly:
            return {"ok": False, "error": "Модель упаковки требует включённую модель поддона."}
        if project_folder is not None and not isinstance(project_folder, str):
            return {"ok": False, "error": "Некорректное имя подпапки проекта."}
        templates, material_library, material_name, error = _solidworks_options(options, include_assembly)
        if error:
            return {"ok": False, "error": error}
        result, error = self._calculate_result(state)
        if error:
            return {"ok": False, "error": error}
        step_model_path, placement_matrix, error = _step_export_data(state, include_export_model, result.pallet_height)
        if error:
            return {"ok": False, "error": error}
        from palletlab.application.cad_conversion import CadConversionError, cross_cad_source, remove_converted_step
        class ExportWarnings(list[str]):
            def append(self, message: str) -> None:
                super().append(message)
                if on_warning:
                    try:
                        on_warning(message)
                    except Exception:
                        LOGGER.exception("cad.export_warning.failed")

        warnings: list[str] = ExportWarnings()
        if step_model_path is not None and step_model_path.suffix.lower() in {".sldprt", ".sldasm"}:
            from palletlab.importers.step_model import missing_native_dependencies
            missing = missing_native_dependencies(step_model_path)
            if missing:
                warnings.append(
                    f"В исходной модели отсутствуют файлы 3D Interconnect ({len(missing)}). "
                    "Экспортируемая сборка сохранит существующие ссылки; геометрия может быть неактуальной. "
                    f"Например: {missing[0]}"
                )
        try:
            if include_export_model:
                with cross_cad_source(step_model_path, 'solidworks') as export_source:
                    output = export_solidworks_pallet(
                        result,
                        directory,
                        templates,
                        state.material_id,
                        material_library,
                        material_name,
                        include_assembly=include_assembly,
                        warnings=warnings,
                        step_model_path=export_source,
                        placement_matrix=placement_matrix,
                        **({"project_folder": project_folder} if project_folder is not None else {}),
                    )
                    if export_source != step_model_path:
                        remove_converted_step(Path(output), project_folder, export_source)
            else:
                output = export_solidworks_pallet(
                    result,
                    directory,
                    templates,
                    state.material_id,
                    material_library,
                    material_name,
                    include_assembly=include_assembly,
                    warnings=warnings,
                    **({"project_folder": project_folder} if project_folder is not None else {}),
                )
        except (SolidWorksExportError, CadConversionError, OSError) as exc:
            LOGGER.exception("cad.export_solidworks.failed")
            message = str(exc)
            if any("код PDM" in warning for warning in warnings) and not message.startswith("Не удалось сохранить файлы в папку PDM:"):
                message = f"Не удалось сохранить файлы в папку PDM: {message}"
            return {"ok": False, "error": message, "warnings": warnings}
        response: dict[str, Any] = {"ok": True, "output": str(output)}
        if project_folder is not None:
            try:
                response["projectPath"] = str(_save_exported_project(project_from_dict(project), Path(output), history,
                                                                     result.pallet_length, result.pallet_width))
            except (OSError, ProjectPersistenceError) as exc:
                LOGGER.exception("cad.export_project_save.failed")
                return {"ok": False, "output": str(output), "warnings": warnings,
                        "error": f"Модели сохранены в {output}, но не удалось сохранить проект: {exc}"}
        if project_folder is not None and include_export_model:
            response["packagingOutput"] = str(Path(output).parent / "УЧ-Поддон")
        if warnings:
            response["warnings"] = warnings
        return response

    def create_drawings(
        self,
        project: object,
        cad: object,
        scope: object,
        model_directory: object,
        template: object,
        include_export_model: object = False,
        drawing_settings: dict[str, object] | None = None,
        structured: object = False,
    ) -> dict[str, Any]:
        """Create native drawings from an existing web-exported CAD directory."""
        try:
            state = project_from_dict(project)
        except ProjectPersistenceError as exc:
            return {"ok": False, "error": str(exc)}
        if cad not in {"solidworks", "kompas"}:
            return {"ok": False, "error": "Выберите CAD-систему для создания чертежей."}
        scopes = {item.value: item for item in DrawingScope}
        if scope not in scopes:
            return {"ok": False, "error": "Выберите состав чертежей."}
        if not isinstance(include_export_model, bool):
            return {"ok": False, "error": "Некорректный выбор модели чертежа."}
        if not isinstance(structured, bool):
            return {"ok": False, "error": "Некорректный формат папок экспорта."}
        if include_export_model and scopes[scope] is not DrawingScope.ASSEMBLY_ONLY:
            return {"ok": False, "error": "Упаковочный чертёж должен быть чертежом модели сборки."}
        if not isinstance(model_directory, str) or not Path(model_directory).is_dir():
            return {"ok": False, "error": "Выберите папку с экспортированными CAD-моделями."}
        if template is not None and (not isinstance(template, str) or not template.strip()):
            return {"ok": False, "error": "Некорректный шаблон чертежа."}

        result, error = self._calculate_result(state)
        if error:
            return {"ok": False, "error": error}
        model_path = None
        specification_rows = None
        if include_export_model:
            source_path, _, error = _step_export_data(state, True)
            if error or source_path is None:
                return {"ok": False, "error": error or "Для модели экспорта не найдена исходная STEP-модель."}
            extension = ".SLDASM" if cad == "solidworks" else ".a3d"
            package_directory = Path(model_directory).parent / "УЧ-Поддон" if structured else Path(model_directory)
            model_path = package_directory / f"УЧ-Поддон{extension}"
            manifest_path = Path(model_directory) / ".palletlab-models.json"
            pallet_designation = None
            equipment_designation = None
            if cad == "solidworks" and manifest_path.is_file():
                try:
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                    package_name = manifest.get("packaging")
                    if isinstance(package_name, str) and Path(package_name).name == package_name:
                        model_path = package_directory / package_name
                    for field in ("assembly", "equipment"):
                        name = manifest.get(field)
                        if isinstance(name, str) and Path(name).name == name:
                            if field == "assembly":
                                pallet_designation = Path(name).stem
                            else:
                                equipment_designation = Path(name).stem
                except (OSError, ValueError, AttributeError):
                    LOGGER.warning("Could not read exported model names", exc_info=True)
            elif cad == "kompas":
                pallet_model = next(iter(sorted(Path(model_directory).glob("Поддон_*.a3d"))), None)
                if pallet_model is not None:
                    pallet_designation = pallet_model.stem
            if not model_path.is_file():
                model_path = package_directory / f"Модель_экспорта{extension}"
            specification_rows = packaging_specification_rows(
                result,
                source_path.name,
                pallet_is_subassembly=True,
                pallet_designation=pallet_designation,
                equipment_designation=equipment_designation,
            )
        try:
            create = create_solidworks_drawings if cad == "solidworks" else create_kompas_drawings
            if include_export_model:
                output = create(
                    Path(model_directory),
                    scopes[scope],
                    template or None,
                    result,
                    model_path,
                    specification_rows,
                    **({"alongside_models": True} if structured else {}),
                    **({"drawing_settings": drawing_settings} if drawing_settings is not None else {}),
                )
            else:
                output = create(Path(model_directory), scopes[scope], template or None, result,
                                **({"alongside_models": True} if structured else {}),
                                **({"drawing_settings": drawing_settings} if drawing_settings is not None else {}))
        except DrawingTemplateError as exc:
            return {"ok": False, "error": str(exc), "needsTemplate": True}
        except DrawingExportError as exc:
            LOGGER.exception("cad.create_drawings.failed")
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "output": str(output)}

    def _export_input(self, project: object, parent_directory: object) -> tuple[ProjectState | None, Path | None, str | None]:
        try:
            state = project_from_dict(project)
        except ProjectPersistenceError as exc:
            return None, None, str(exc)
        if not isinstance(parent_directory, str) or not parent_directory.strip():
            return None, None, "Выберите папку для экспорта."
        directory = Path(parent_directory)
        if not directory.is_dir():
            return None, None, "Выбранная папка для экспорта не существует."
        return state, directory, None

    def _calculate_result(self, state: ProjectState | None) -> tuple[Any | None, str | None]:
        if state is None:
            return None, "Некорректный проект."
        controller, errors = self._controller_for(state)
        result = controller.recalculate_from_state(show_error=False)
        if result is None:
            return None, errors[-1] if errors else "Не удалось рассчитать поддон."
        return result, None

    @staticmethod
    def _controller_for(state: ProjectState) -> tuple[PalletController, list[str]]:
        errors: list[str] = []
        controller = PalletController(
            state,
            _HeadlessView(),
            on_calculated=lambda _result: None,
            on_error=lambda error, _show: errors.append(str(error)),
            on_stale_changed=lambda _stale: None,
            timer=_HeadlessTimer(),
        )
        return controller, errors


def _deletion_selection(selection: object) -> tuple[dict[str, tuple[int, ...]], str | None]:
    """Validate the small bridge payload before it reaches controller state."""
    if not isinstance(selection, dict) or not selection:
        return {}, "Выберите хотя бы один брус для удаления."

    validated: dict[str, tuple[int, ...]] = {}
    for layer_id, indices in selection.items():
        if not isinstance(layer_id, str) or not isinstance(indices, list):
            return {}, "Некорректный набор брусьев для удаления."
        if any(not isinstance(index, int) or isinstance(index, bool) or index < 0 for index in indices):
            return {}, "Некорректный набор брусьев для удаления."
        unique_indices = tuple(sorted(set(indices)))
        if not unique_indices:
            return {}, "Некорректный набор брусьев для удаления."
        validated[layer_id] = unique_indices
    return validated, None


def _beam_section(section: object) -> tuple[BeamSection | None, str | None]:
    """Parse the frontend cross-section without accepting malformed numbers."""
    if not isinstance(section, dict):
        return None, "Некорректное сечение бруса."
    height = section.get("height")
    width = section.get("width")
    if (
        not isinstance(height, (int, float))
        or isinstance(height, bool)
        or not isinstance(width, (int, float))
        or isinstance(width, bool)
        or not isfinite(height)
        or not isfinite(width)
        or height <= 0
        or width <= 0
    ):
        return None, "Высота и ширина сечения должны быть числами больше нуля."
    return BeamSection(float(height), float(width)), None


def _distance_target(target: object) -> tuple[str, int, str | None]:
    """Validate an editable-dimension identity received over the web bridge."""
    if not isinstance(target, dict):
        return "", 0, "Некорректная размерная линия."
    layer_id = target.get("layerId")
    beam_index = target.get("beamIndex")
    if (
        not isinstance(layer_id, str)
        or not layer_id
        or not isinstance(beam_index, int)
        or isinstance(beam_index, bool)
        or beam_index < 0
    ):
        return "", 0, "Некорректная размерная линия."
    return layer_id, beam_index, None


def _insertion_slot(slot: object):
    from palletlab.core.models import InsertionSlot
    if not isinstance(slot, dict):
        return None, "Некорректная точка вставки."
    axis, layer_id, index, maximum, suggested = (
        slot.get("axis"), slot.get("layerId"), slot.get("afterBeamIndex"),
        slot.get("maximumClearGap"), slot.get("suggestedClearGap"),
    )
    if axis not in ("length", "width") or not isinstance(layer_id, str) or not isinstance(index, int) or index < 0:
        return None, "Некорректная точка вставки."
    if any(not isinstance(value, (int, float)) or isinstance(value, bool) or not isfinite(value) for value in (maximum, suggested)):
        return None, "Некорректная точка вставки."
    return InsertionSlot(axis, index, float(maximum), float(suggested), layer_id), None


def _manual_supports(value: object):
    if not isinstance(value, list) or len(value) != 2:
        return None, "Выберите две разные параллельные опоры."
    parsed = []
    for item in value:
        if not isinstance(item, dict) or not isinstance(item.get("layerId"), str) or not isinstance(item.get("layerIndex"), int):
            return None, "Некорректная опора для нового бруса."
        parsed.append((item["layerId"], item["layerIndex"]))
    if parsed[0] == parsed[1]:
        return None, "Выберите две разные параллельные опоры."
    return tuple(parsed), None


def _manual_options(value: object):
    if not isinstance(value, dict):
        return 0.0, None, None, None, None, "Некорректные параметры нового бруса."
    distance, section = value.get("distance"), value.get("section")
    beam_section, error = _beam_section(section)
    if error or not isinstance(distance, (int, float)) or isinstance(distance, bool) or not isfinite(distance):
        return 0.0, None, None, None, None, error or "Расстояние должно быть конечным числом."
    raw_start_point = value.get("startPoint")
    if raw_start_point is None:
        start_point = None
    elif (not isinstance(raw_start_point, list) or len(raw_start_point) != 3
          or any(not isinstance(item, (int, float)) or isinstance(item, bool) or not isfinite(item) for item in raw_start_point)):
        return 0.0, None, None, None, None, "Некорректная точка начала нового бруса."
    else:
        start_point = tuple(float(item) for item in raw_start_point)
    reference = value.get("reference")
    reference_face = value.get("referenceFace")
    if reference is None:
        return float(distance), beam_section, None, None, start_point, None
    parsed, error = _manual_supports([reference, {"layerId": "_placeholder", "layerIndex": 0}])
    if error or reference_face not in {"x_min", "x_max", "y_min", "y_max"}:
        return 0.0, None, None, None, None, "Некорректная грань точки отсчёта."
    return float(distance), beam_section, parsed[0], reference_face, start_point, None


def _solidworks_options(
    value: object, include_assembly: bool = True
) -> tuple[tuple[str | None, str | None] | None, str | None, str | None, str | None]:
    """Validate the explicit SolidWorks resources selected in the web UI."""
    if not isinstance(value, dict):
        return None, None, None, "Некорректные параметры экспорта SolidWorks."
    part_template = value.get("partTemplate")
    assembly_template = value.get("assemblyTemplate")
    material_library = value.get("materialLibrary")
    material_name = value.get("materialName")
    values = [
        ("шаблон детали", part_template),
        ("библиотека материалов", material_library),
        ("материал", material_name),
    ]
    if include_assembly:
        values.insert(1, ("шаблон сборки", assembly_template))
    missing = [label for label, item in values if not isinstance(item, str) or not item.strip()]
    if missing:
        return None, None, None, (
            "Не настроены параметры SolidWorks: " + ", ".join(missing)
            + ". Укажите их в настройках CAD и чертежей."
        )
    paths = [("шаблон детали", Path(part_template)), ("библиотека материалов", Path(material_library))]
    if include_assembly:
        paths.insert(1, ("шаблон сборки", Path(assembly_template)))
    missing_files = [label for label, path in paths if not path.is_file()]
    if missing_files:
        return None, None, None, (
            "Не найдены файлы SolidWorks: " + ", ".join(missing_files)
            + ". Проверьте пути в настройках CAD и чертежей."
        )
    return (
        (part_template, assembly_template if isinstance(assembly_template, str) and assembly_template.strip() else None),
        material_library,
        material_name,
        None,
    )


def _step_export_data(
    state: ProjectState,
    requested: bool,
    pallet_height: float | None = None,
) -> tuple[Path | None, tuple[tuple[float, ...], ...] | None, str | None]:
    """Return persisted STEP placement inputs only for an export assembly request."""
    if not requested:
        return None, None, None
    step_model = state.step_model
    if step_model is None:
        return None, None, "Для модели экспорта необходимо построить поддон по модели оборудования."
    source = step_model.get("source")
    matrix = step_model.get("placement_matrix")
    if not isinstance(source, str) or not source.strip():
        return None, None, "Для модели экспорта не найдена исходная модель оборудования."
    if Path(source).suffix.lower() in {".sldprt", ".sldasm", ".a3d", ".m3d"}:
        from palletlab.importers.step_model import native_cache_configuration
        if native_cache_configuration(source) is None:
            return None, None, "Исходная CAD-модель или её компоненты изменились. Загрузите модель заново."
    if matrix is None:
        transform = step_model.get("transform")
        if not isinstance(transform, list) or len(transform) != 16:
            return None, None, "Для модели экспорта необходима матрица размещения STEP-модели."
        viewport_matrix = [
            [float(transform[column * 4 + row]) for column in range(4)]
            for row in range(4)
        ]
        for row in range(3):
            viewport_matrix[row][3] *= 1000
        axis_swap = (0, 2, 1, 3)
        matrix = [
            [viewport_matrix[axis_swap[row]][axis_swap[column]] for column in range(4)]
            for row in range(4)
        ]
    if not isinstance(matrix, list) or len(matrix) != 4:
        return None, None, "Матрица размещения STEP-модели содержит некорректные параметры."
    if any(not isinstance(row, list) or len(row) != 4 for row in matrix):
        return None, None, "Матрица размещения STEP-модели содержит некорректные параметры."
    if any(
        isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value)
        for row in matrix for value in row
    ):
        return None, None, "Матрица размещения STEP-модели содержит некорректные параметры."
    placement_rows = [[float(value) for value in row] for row in matrix]
    if pallet_height is not None:
        # Projects created before the bearing-height field used three 70 mm layers.
        placement_rows[2][3] += pallet_height - float(step_model.get("bearing_height", 210))
    placement = tuple(tuple(row) for row in placement_rows)
    return Path(source), placement, None


class _Signal:
    def connect(self, _callback: object) -> None:
        pass


class _HeadlessTimer:
    """Satisfy controller scheduling without constructing a Qt event loop."""

    def __init__(self) -> None:
        self.timeout = _Signal()

    def setSingleShot(self, _value: bool) -> None:
        pass

    def setInterval(self, _value: int) -> None:
        pass

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass


class _HeadlessView:
    """Accept rendering notifications while the web viewport is still pending."""

    def show_pallet(self, _result: object, **_kwargs: object) -> None:
        pass


def _locked_layer_content(state: ProjectState) -> tuple[object, ...]:
    """Capture the editable data belonging to locked physical layers."""
    locked = set(state.locked_layer_ids)
    physical = beam_layer_ids(state.layers, state.manual_beams)
    return (
        tuple(layer for layer in state.layers if layer.layer_id in locked),
        tuple(sorted((key, value) for key, value in state.layer_sections.items()
                     if physical.get(key[0], key[0]) in locked)),
        tuple(beam for beam in state.manual_beams if physical.get(beam.beam_id) in locked),
    )


def _locked_layer_geometry(state: ProjectState) -> tuple[object, ...]:
    locked = set(state.locked_layer_ids)
    physical = beam_layer_ids(state.layers, state.manual_beams)
    return tuple(beam for beam in state.result.beams_3d
                 if physical.get(beam.layer_id, beam.layer_id) in locked) if state.result else ()
