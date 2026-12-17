"""Background STEP import operations for toolkit-independent frontends."""

from __future__ import annotations

import json
import logging
import os
import hashlib
from dataclasses import replace
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Lock, Thread
from typing import Any
from uuid import uuid4

import numpy as np

from palletlab.importers.step_import_protocol import consume_messages
from palletlab.core.calculator import calculate_direction, direction_for_envelope
from palletlab.core.models import BeamSection, InsertionSlot, LayerInput
from palletlab.core.persistence import ProjectPersistenceError, project_from_dict
from palletlab.core.project_state import beam_layer_ids
from palletlab.core.validation import CalculationError
from palletlab.step_performance import StepPerformanceTrace, geometry_footprint, write_step_performance


_MODEL_STANDARD_SECTION = BeamSection(70, 50)
LOGGER = logging.getLogger(__name__)


class StepImportService:
    """Run one isolated STEP import worker and expose its JSON-safe status.

    Tessellating a STEP assembly can take long enough to freeze a webview if it
    runs on the bridge thread.  The existing worker already owns the OpenCascade
    and cache boundary; this service only supervises it and turns its stdout
    protocol into a pollable operation for React and future frontends.
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._operations: dict[str, dict[str, Any]] = {}
        self._processes: dict[str, subprocess.Popen[str]] = {}

    def start(self, filename: str | Path) -> dict[str, Any]:
        """Start a worker and return an operation identifier without blocking."""
        path = Path(filename).expanduser().resolve()
        if path.suffix.lower() not in {".step", ".stp", ".sldprt", ".sldasm", ".a3d", ".m3d"}:
            return {"ok": False, "error": "Выберите модель STEP, SolidWorks или КОМПАС-3D."}
        if not path.is_file():
            return {"ok": False, "error": f"Файл не найден: {path}"}

        try:
            source_stat = path.stat()
        except OSError:
            return {"ok": False, "error": "Не удалось прочитать модель."}

        operation_id = uuid4().hex
        # Native SolidWorks configurations can change in an open session without
        # changing the file timestamp, so refresh them at each import.
        cached_asset = None if path.suffix.lower() in {".sldprt", ".sldasm", ".a3d", ".m3d"} else _cached_web_asset(path)
        cached_warning = None
        if cached_asset is not None:
            from palletlab.importers.step_model import cached_face_counts, missing_faces_warning
            counts = cached_face_counts(path)
            if counts is None:
                cached_asset = None
            elif any(counts):
                cached_warning = missing_faces_warning(*counts)
        with self._lock:
            self._operations[operation_id] = {
                "ok": True,
                "operationId": operation_id,
                "state": "completed" if cached_asset is not None else "running",
                "progress": 100 if cached_asset is not None else 0,
                "label": "Модель загружена из кэша." if cached_asset is not None else "Запускаем импорт модели…",
                "path": str(path),
                "sourceSize": source_stat.st_size,
                "sourceModifiedNs": source_stat.st_mtime_ns,
                "warnings": [cached_warning] if cached_warning else [],
            }
        if cached_asset is not None:
            LOGGER.info("step.import.cached operation=%s asset=%s", operation_id, json.dumps(_asset_diagnostics(cached_asset)))
            return self.status(operation_id)
        Thread(target=self._run, args=(operation_id, path), daemon=True).start()
        return self.status(operation_id)

    def status(self, operation_id: object) -> dict[str, Any]:
        """Return the latest stable operation state without exposing processes."""
        if not isinstance(operation_id, str) or not operation_id:
            return {"ok": False, "error": "Некорректный идентификатор импорта."}
        with self._lock:
            operation = self._operations.get(operation_id)
            if operation is None:
                return {"ok": False, "error": "Импорт STEP-модели не найден."}
            return dict(operation)

    def cancel(self, operation_id: object) -> dict[str, Any]:
        """Stop a still-running worker; completed operations remain readable."""
        if not isinstance(operation_id, str) or not operation_id:
            return {"ok": False, "error": "Некорректный идентификатор импорта."}
        with self._lock:
            operation = self._operations.get(operation_id)
            process = self._processes.get(operation_id)
            if operation is None:
                return {"ok": False, "error": "Импорт STEP-модели не найден."}
            if operation["state"] != "running":
                return dict(operation)
            operation.update(
                state="cancelling",
                label="Отменяем загрузку модели…",
            )
        if process is not None and process.poll() is None:
            process.terminate()
        return self.status(operation_id)

    def model_snapshot(self, operation_id: object) -> dict[str, Any]:
        """Return cached render geometry while retaining the original STEP face IDs."""
        status = self.status(operation_id)
        if not status.get("ok"):
            return status
        if status.get("state") != "completed":
            return {"ok": False, "error": "Модель ещё не подготовлена."}
        trace = StepPerformanceTrace()
        try:
            from palletlab.importers.step_model import load_cached_step_model

            cached_asset = _cached_web_asset(Path(str(status["path"])))
            if cached_asset is not None:
                trace.checkpoint("asset-cache-hit", assetBytes=cached_asset.stat().st_size)
                LOGGER.info("step.snapshot.cached operation=%s asset=%s", operation_id,
                            json.dumps(_asset_diagnostics(cached_asset)))
                report = trace.report()
                write_step_performance("model-snapshot", report)
                return {"ok": True, "assetPath": str(cached_asset), "performance": report}
            model = load_cached_step_model(str(status["path"]))
            if model is None:
                raise RuntimeError("Кэш STEP-модели не найден.")
            trace.checkpoint("cache-load", **geometry_footprint(model.mesh, model.edges))
            asset = _write_model_asset(model)
            trace.checkpoint("snapshot-packed", **asset["metrics"])
            report = trace.report()
            LOGGER.info("step.snapshot.completed operation=%s trace=%s", operation_id, json.dumps(report))
            write_step_performance("model-snapshot", report)
            return {"ok": True, "assetPath": asset["path"], "performance": report}
        except Exception as exc:
            LOGGER.exception("step.snapshot.failed operation=%s", operation_id)
            trace.checkpoint("failed", error=str(exc))
            write_step_performance("model-snapshot", trace.report())
            return {"ok": False, "error": str(exc)}

    def build_pallet(self, operation_id: object, project: object, face_index: object) -> dict[str, Any]:
        """Build the standard STEP-driven pallet from one selected CAD face."""
        if not isinstance(face_index, int) or isinstance(face_index, bool) or face_index < 0:
            return {"ok": False, "error": "Некорректная грань опоры."}
        status = self.status(operation_id)
        if not status.get("ok"):
            return status
        if status.get("state") != "completed":
            return {"ok": False, "error": "Модель ещё не подготовлена."}
        trace = StepPerformanceTrace()
        LOGGER.info("step.build.start operation=%s face=%s", operation_id, face_index)
        try:
            from palletlab.application.service import ApplicationService
            from palletlab.application.snapshots import project_snapshot
            from palletlab.importers.step_model import (
                coplanar_supports,
                load_cached_step_model,
                pallet_inputs_from_supports,
            )

            state = project_from_dict(project)
            model = load_cached_step_model(str(status["path"]))
            if model is None:
                raise RuntimeError("Кэш STEP-модели не найден.")
            trace.checkpoint("cache-load", **geometry_footprint(model.mesh, model.edges))
            supports = coplanar_supports(model, face_index)
            trace.checkpoint("support-detection", supportCount=len(supports))
            if state.length_input is None or state.width_input is None:
                raise RuntimeError("В проекте отсутствуют параметры поддона.")
            provisional_bearing_height = _MODEL_STANDARD_SECTION.height * 3
            length, width, placement_matrix = pallet_inputs_from_supports(
                model,
                supports,
                length_beam_height=_MODEL_STANDARD_SECTION.height,
                length_beam_width=_MODEL_STANDARD_SECTION.width,
                width_beam_height=_MODEL_STANDARD_SECTION.height,
                width_beam_width=_MODEL_STANDARD_SECTION.width,
                length_margin_start=state.length_input.margin_start,
                length_margin_end=state.length_input.margin_end,
                width_margin_start=state.width_input.margin_start,
                width_margin_end=state.width_input.margin_end,
                round_pallet_size=state.rounding_step != 0,
                rounding_step=state.rounding_step or 5,
                reference_support_index=face_index,
                pallet_height=provisional_bearing_height,
                return_placement_matrix=True,
            )
            if state.pallet_margins is not None:
                state.pallet_margins = (length.margin_start, length.margin_end, width.margin_start, width.margin_end)
            trace.checkpoint("model-placement-matrix")
            layers, top_edge_sections = _model_pallet_layers(length, width)
            state.manual_beams.clear()
            state.beam_sections.clear()
            state.layer_sections = top_edge_sections
            controller, errors = ApplicationService._controller_for(state)
            result = controller.calculate_layers(layers, show_error=False)
            if result is None:
                raise CalculationError(errors[-1] if errors else "Не удалось построить поддон по модели.")
            bearing_height = _model_bearing_height(result)
            # Inputs need a height before the pallet exists. Correct the local
            # Z translation from the calculated top support plane, not from an
            # assumed stack height. The model rests on that physical plane.
            placement_matrix[2, 3] += bearing_height - provisional_bearing_height
            trace.checkpoint(
                "pallet-calculation",
                bearingHeight=bearing_height,
            )
            report = trace.report()
            LOGGER.info("step.build.completed operation=%s face=%s trace=%s", operation_id, face_index, json.dumps(report))
            write_step_performance("build-pallet", report)
            return {
                "ok": True,
                "snapshot": project_snapshot(state),
                "modelTransform": _viewport_transform(placement_matrix),
                "placementMatrix": [[float(value) for value in row] for row in placement_matrix],
                "supportCount": len(supports),
                "referenceFace": face_index,
                "performance": report,
            }
        except (CalculationError, ProjectPersistenceError, RuntimeError, ValueError) as exc:
            LOGGER.warning("step.build.failed operation=%s type=%s", operation_id, type(exc).__name__)
            trace.checkpoint("failed", error=str(exc))
            write_step_performance("build-pallet", trace.report())
            return {"ok": False, "error": str(exc)}

    def add_beams_under_support(
        self, operation_id: object, project: object, face_index: object, layer_ids: object,
    ) -> dict[str, Any]:
        """Insert same-section layer beams at a selected equipment support, atomically."""
        if (not isinstance(face_index, int) or isinstance(face_index, bool) or face_index < 0
                or not isinstance(layer_ids, list) or not layer_ids
                or any(not isinstance(item, str) or not item for item in layer_ids)
                or len(set(layer_ids)) != len(layer_ids)):
            return {"ok": False, "error": "Выберите опору и доступные слои поддона."}
        status = self.status(operation_id)
        if not status.get("ok") or status.get("state") != "completed":
            return {"ok": False, "error": "Модель ещё не подготовлена."}
        try:
            from palletlab.application.service import ApplicationService, _locked_layer_content, _locked_layer_geometry
            from palletlab.application.snapshots import project_snapshot
            from palletlab.importers.step_model import load_cached_step_model

            state = project_from_dict(project)
            placement = state.step_model
            if not placement or not placement.get("placement_matrix"):
                raise ValueError("Постройте поддон по модели оборудования перед выбором опоры.")
            if Path(str(placement["source"])).resolve() != Path(str(status["path"])).resolve():
                raise ValueError("Выбранная модель не соответствует проекту.")
            source_stat = Path(str(status["path"])).stat()
            if ("sourceSize" in status and (source_stat.st_size != status["sourceSize"]
                    or source_stat.st_mtime_ns != status["sourceModifiedNs"])):
                raise ValueError("Модель изменилась после загрузки. Откройте её заново.")
            selected = [layer for layer in state.layers if layer.layer_id in layer_ids]
            if len(selected) != len(layer_ids):
                raise ValueError("Один из выбранных слоёв больше не существует.")
            unavailable = [layer.layer_id for layer in selected
                           if layer.layer_id in state.locked_layer_ids or layer.layer_id in state.hidden_layer_ids]
            if unavailable:
                raise ValueError("Слой недоступен (заблокирован или скрыт): " + ", ".join(unavailable))
            model = load_cached_step_model(str(status["path"]))
            if model is None:
                raise ValueError("Кэш модели недоступен. Повторно откройте STEP-модель.")
            if face_index >= len(model.faces):
                raise ValueError("Выбранная грань опоры недоступна.")
            face = model.faces[face_index]
            if face.point is None or face.normal is None:
                raise ValueError("Выберите плоскую нижнюю грань опоры оборудования.")
            matrix = np.asarray(placement["placement_matrix"], dtype=float)
            local = matrix[:3, :3] @ face.point + matrix[:3, 3]
            normal = matrix[:3, :3] @ face.normal
            normal_length = float(np.linalg.norm(normal))
            if normal_length < 1e-12 or abs(float(normal[2])) < 0.99 * normal_length:
                raise ValueError("Выберите плоскую грань опоры, параллельную поддону.")
            starts = placement["starts"]
            margins = state.pallet_margins
            if margins is None:
                length = next((layer.direction for layer in state.layers if layer.axis == "length"), state.length_input)
                width = next((layer.direction for layer in state.layers if layer.axis == "width"), state.width_input)
                if length is None or width is None:
                    raise ValueError("Не удалось определить отступы поддона.")
                margins = (length.margin_start, length.margin_end, width.margin_start, width.margin_end)
            local[0] += margins[0] - starts[0]
            local[1] += margins[2] - starts[1]

            controller, errors = ApplicationService._controller_for(state)
            if controller.recalculate_from_state(show_error=False) is None:
                raise ValueError(errors[-1] if errors else "Не удалось рассчитать поддон.")
            locked_content = _locked_layer_content(state)
            locked_geometry = _locked_layer_geometry(state)
            already_covered = []
            added_layers = []
            for layer in selected:
                result = state.result
                if result is None:
                    raise ValueError("Не удалось рассчитать поддон.")
                envelope = result.length_result if layer.axis == "length" else result.width_result
                direction = calculate_direction(direction_for_envelope(layer.direction, envelope.raw_pallet_size))
                center = float(local[0 if layer.axis == "length" else 1])
                along = float(local[1 if layer.axis == "length" else 0])
                physical_layers = beam_layer_ids(state.layers, state.manual_beams)
                layer_beams = [beam for beam in result.beams_3d
                               if physical_layers.get(beam.layer_id) == layer.layer_id]
                expected_orientation = "width" if layer.axis == "length" else "length"
                if any(
                    beam.orientation == expected_orientation
                    and abs(center - (beam.x if layer.axis == "length" else beam.y)) < 1e-5
                    and abs(along - (beam.y if layer.axis == "length" else beam.x))
                    <= (beam.size_y if layer.axis == "length" else beam.size_x) / 2 + 1e-7
                    for beam in layer_beams
                ):
                    already_covered.append(layer.layer_id)
                    continue
                index = next((i for i in range(len(direction.gaps))
                              if direction.beam_centers[i] <= center <= direction.beam_centers[i + 1]), None)
                if index is None:
                    raise ValueError(f"На слое {layer.layer_id} опора находится вне области вставки.")
                gap = center - direction.beam_centers[index] - direction.beam_width
                maximum = direction.gaps[index] - direction.beam_width
                if gap < -1e-7 or gap > maximum + 1e-7:
                    raise ValueError(f"На слое {layer.layer_id} под опорой нет места для бруса.")
                # Individual section overrides can be wider than the layer default.
                for beam in layer_beams:
                    position, width = (beam.x, beam.size_x) if layer.axis == "length" else (beam.y, beam.size_y)
                    if abs(center - position) < (direction.beam_width + width) / 2 - 1e-7:
                        raise ValueError(f"На слое {layer.layer_id} брус пересечёт существующий брус.")
                slot = InsertionSlot(layer.axis, index, max(0.0, maximum), max(0.0, gap), layer.layer_id)
                if not controller.begin_insertion(slot) or controller.confirm_insertion(max(0.0, gap)) is None:
                    raise ValueError(errors[-1] if errors else f"Не удалось добавить брус на слое {layer.layer_id}.")
                if controller.recalculate_from_state(show_error=False) is None:
                    raise ValueError(errors[-1] if errors else "Не удалось пересчитать поддон.")
                added_layers.append(layer.layer_id)
            if not added_layers:
                raise ValueError("На выбранных слоях брусья уже находятся под этой опорой.")
            if _locked_layer_content(state) != locked_content or _locked_layer_geometry(state) != locked_geometry:
                raise ValueError("Операция изменяет заблокированный слой. Сначала разблокируйте его.")
            return {"ok": True, "snapshot": project_snapshot(state), "addedLayers": added_layers,
                    "alreadyCoveredLayers": already_covered}
        except (CalculationError, ProjectPersistenceError, RuntimeError, ValueError, OSError, KeyError) as exc:
            LOGGER.warning("step.add_under_support.failed operation=%s face=%s reason=%s", operation_id, face_index, exc)
            return {"ok": False, "error": str(exc)}

    def _run(self, operation_id: str, path: Path) -> None:
        process: subprocess.Popen[str] | None = None
        LOGGER.info("step.import.start operation=%s", operation_id)
        try:
            environment = os.environ.copy()
            environment["PALLETLAB_STEP_WEB_ASSET"] = "1"
            environment["PALLETLAB_LOG_OPERATION"] = operation_id
            source_root = str(Path(__file__).resolve().parents[2])
            environment["PYTHONPATH"] = source_root + os.pathsep + environment.get("PYTHONPATH", "")
            arguments = (
                [sys.executable, "--step-import", str(path)]
                if getattr(sys, "frozen", False)
                else [sys.executable, "-m", "palletlab.importers.step_import_worker", str(path)]
            )
            process = subprocess.Popen(  # noqa: S603 - arguments are an executable plus a worker path; shell is never invoked.
                arguments,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=environment,
            )
            with self._lock:
                self._processes[operation_id] = process

            buffer = ""
            worker_error: str | None = None
            worker_done = False
            stdout = process.stdout
            if stdout is None:
                raise RuntimeError("STEP-worker stdout is unavailable.")
            for chunk in stdout:
                messages, buffer = consume_messages(buffer, chunk)
                for message in messages:
                    if message["kind"] == "progress":
                        self._update(
                            operation_id,
                            progress=int(message["value"]),
                            label=str(message["label"]),
                        )
                    elif message["kind"] == "stage" and message["name"] in {"faces", "indeterminate"}:
                        self._set_phase(operation_id, str(message["name"]), message.get("progress"))
                    elif message["kind"] == "error":
                        worker_error = str(message["message"])
                    elif message["kind"] == "warning":
                        with self._lock:
                            self._operations[operation_id].setdefault("warnings", []).append(str(message["message"]))
                    elif message["kind"] == "metrics":
                        write_step_performance("import-worker", dict(message["trace"]))
                    elif message["kind"] == "done":
                        worker_done = True

            exit_code = process.wait()
            with self._lock:
                cancelling = self._operations[operation_id]["state"] == "cancelling"
            if cancelling:
                LOGGER.info("step.import.cancelled operation=%s", operation_id)
                self._finish(operation_id, "cancelled", "Загрузка модели отменена.")
            elif exit_code == 0 and worker_done and worker_error is None:
                LOGGER.info("step.import.completed operation=%s", operation_id)
                self._finish(operation_id, "completed", "Модель подготовлена и сохранена в кэше.", 100)
            else:
                LOGGER.error("step.import.failed operation=%s exit_code=%s", operation_id, exit_code)
                stderr = process.stderr.read().strip() if process.stderr is not None else ""
                self._fail(operation_id, worker_error or stderr or "Импорт модели завершился с ошибкой.")
        except OSError as exc:
            LOGGER.exception("step.import.failed operation=%s", operation_id)
            self._fail(operation_id, str(exc))
        finally:
            with self._lock:
                self._processes.pop(operation_id, None)

    def _update(self, operation_id: str, *, progress: int, label: str) -> None:
        with self._lock:
            operation = self._operations.get(operation_id)
            if operation is not None and operation["state"] == "running":
                operation.update(progress=max(0, min(100, progress)), label=label)

    def _set_phase(self, operation_id: str, phase: str, progress: object = None) -> None:
        with self._lock:
            operation = self._operations.get(operation_id)
            if operation is not None and operation["state"] == "running":
                operation.update(phase=phase, phaseProgress=progress if phase == "faces" else None)

    def _finish(self, operation_id: str, state: str, label: str, progress: int | None = None) -> None:
        with self._lock:
            operation = self._operations.get(operation_id)
            if operation is not None:
                operation.update(state=state, label=label)
                if progress is not None:
                    operation["progress"] = progress

    def _fail(self, operation_id: str, error: str) -> None:
        with self._lock:
            operation = self._operations.get(operation_id)
            if operation is not None:
                operation.update(state="failed", error=error, label="Не удалось загрузить модель.")


def _asset_diagnostics(path: Path) -> dict[str, Any]:
    """Read small header metadata without loading cached geometry into memory."""
    try:
        with path.open("rb") as stream:
            if stream.read(8) != b"PLSTEP01":
                return {}
            length = int.from_bytes(stream.read(4), "little")
            if length > 1_000_000:
                return {}
            header = json.loads(stream.read(length))
        buffers = header["buffers"]
        return {"assetBytes": path.stat().st_size, "bounds": header.get("bounds"),
                "vertexCount": buffers["positions"]["byteLength"] // 12,
                "triangleCount": buffers["indices"]["byteLength"] // 12,
                "selectableFaceCount": buffers["selectableFaceIds"]["byteLength"] // 4,
                "edgePointCount": buffers["edgePoints"]["byteLength"] // 12}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return {}


def _write_model_asset(model: Any) -> dict[str, Any]:
    """Write one directly-fetchable binary viewport asset without JSON/base64 copies."""
    mesh, edges, faces = model.mesh, model.edges, model.faces
    raw_faces = np.asarray(mesh.faces, dtype=np.uint32)
    if raw_faces.size % 4 != 0 or not np.all(raw_faces[::4] == 3):
        raise RuntimeError("STEP-кэш содержит нетреугольную грань, которую нельзя показать в web viewport.")
    triangles = raw_faces.reshape(-1, 4)
    face_ids = np.asarray(mesh.cell_data["step_face_index"], dtype=np.int32).reshape(-1)
    if len(triangles) != len(face_ids):
        raise RuntimeError("STEP-кэш содержит несогласованные идентификаторы граней.")
    positions = np.asarray(mesh.points, dtype=np.float32).reshape(-1)
    edge_points = np.asarray(edges.points, dtype=np.float32).reshape(-1)
    edge_cells = np.asarray(edges.lines, dtype=np.uint32).reshape(-1)
    if positions.size % 3 != 0 or edge_points.size % 3 != 0:
        raise RuntimeError("STEP-кэш содержит некорректные координаты геометрии.")
    selectable_faces = [
        face.index
        for face in faces
        if face.point is not None and face.normal is not None
    ]
    bounds = [float(value) for value in mesh.bounds]
    arrays = {
        "positions": positions,
        "indices": triangles[:, 1:].reshape(-1),
        "triangleFaceIds": face_ids,
        "selectableFaceIds": np.asarray(selectable_faces, dtype=np.int32),
        "edgePoints": edge_points,
        "edgeCells": edge_cells,
    }
    encoded = {
        name: np.ascontiguousarray(values.astype(values.dtype.newbyteorder("<"), copy=False))
        for name, values in arrays.items()
    }
    offset = 0
    buffers: dict[str, dict[str, Any]] = {}
    for name, values in encoded.items():
        buffers[name] = {"offset": offset, "byteLength": values.nbytes, "dtype": values.dtype.str}
        offset += values.nbytes
    header = json.dumps({"version": 1, "bounds": bounds, "buffers": buffers}, separators=(",", ":")).encode("utf-8")
    padding = (-len(header)) % 4
    path = _web_asset_path(model.source_path)
    directory = path.parent
    directory.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", dir=directory, prefix="step-web-", suffix=".tmp", delete=False) as stream:
            temporary_path = Path(stream.name)
            stream.write(b"PLSTEP01")
            stream.write(len(header).to_bytes(4, "little"))
            stream.write(header)
            stream.write(b"\0" * padding)
            for values in encoded.values():
                stream.write(memoryview(values))
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    _prune_web_assets(directory)
    from palletlab.core.storage import prune_cache
    prune_cache(protected=path)
    return {
        "path": str(path),
        "metrics": {
            "assetBytes": path.stat().st_size,
            "geometryBytes": offset,
            "triangleCount": len(triangles),
        },
    }


def _web_asset_path(source_path: Path) -> Path:
    source = source_path.expanduser().resolve()
    stat = source.stat()
    identity = f"{source}\0{stat.st_size}\0{stat.st_mtime_ns}\0web-v1".encode("utf-8")
    key = hashlib.sha256(identity).hexdigest()
    root = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache")) / "PalletLab" / "step_cache" / "web_assets"
    return root / f"step-web-v1-{key}.bin"


def _cached_web_asset(source_path: Path) -> Path | None:
    try:
        from palletlab.importers.step_model import _cache_path
        if source_path.suffix.lower() in {".sldprt", ".sldasm", ".a3d", ".m3d"}:
            from palletlab.importers.step_model import native_cache_configuration
            if native_cache_configuration(source_path) is None:
                return None
        path = _web_asset_path(source_path)
        if not path.is_file():
            return None
        if path.stat().st_mtime_ns < _cache_path(source_path).stat().st_mtime_ns:
            return None
        with path.open("rb") as stream:
            magic = stream.read(8)
            header_length = int.from_bytes(stream.read(4), "little")
            header = json.loads(stream.read(header_length))
        if magic != b"PLSTEP01" or header.get("version") != 1:
            path.unlink(missing_ok=True)
            return None
        return path
    except (OSError, ValueError, json.JSONDecodeError):
        return None


def _prune_web_assets(directory: Path) -> None:
    try:
        assets = sorted(directory.glob("step-web-v1-*.bin"), key=lambda item: item.stat().st_mtime_ns, reverse=True)
        for asset in assets[32:]:
            asset.unlink(missing_ok=True)
    except OSError:
        pass


def _viewport_transform(placement_matrix: Any) -> list[float]:
    """Convert Python XYZ affine transform to the viewport's XZY coordinate system."""
    matrix = np.asarray(placement_matrix, dtype=float)
    if matrix.shape != (4, 4):
        raise RuntimeError("Некорректное преобразование STEP-модели.")
    swap_yz = np.array(((1, 0, 0, 0), (0, 0, 1, 0), (0, 1, 0, 0), (0, 0, 0, 1)), dtype=float)
    viewport_matrix = swap_yz @ matrix @ swap_yz
    # Geometry coordinates are divided from millimetres to metres before the
    # matrix is applied in Three.js. Rotation/mirroring are unitless, but the
    # translation must use the same metre coordinate system.
    viewport_matrix[:3, 3] /= 1000
    # Three.js Matrix4.fromArray expects column-major storage.
    return [float(value) for value in viewport_matrix.T.reshape(-1)]


def _model_pallet_layers(length_input: Any, width_input: Any) -> tuple[list[LayerInput], dict[tuple[str, int], BeamSection]]:
    """Use the same three-layer STEP construction as the existing desktop UI."""
    length = replace(
        length_input,
        beam_height=_MODEL_STANDARD_SECTION.height,
        beam_width=_MODEL_STANDARD_SECTION.width,
    )
    width = replace(
        width_input,
        beam_height=_MODEL_STANDARD_SECTION.height,
        beam_width=_MODEL_STANDARD_SECTION.width,
    )
    directions = {"length": length, "width": width}
    bottom_axis = (
        "length"
        if calculate_direction(length).pallet_size >= calculate_direction(width).pallet_size
        else "width"
    )
    middle_axis = "width" if bottom_axis == "length" else "length"
    # Every centre in the upper layer is inferred from an actual machine
    # support.  Unlike a generic pallet, shortening outer upper beams would
    # put supports at the edge 45 mm below the remaining bearing plane.
    # Keep the whole support layer at one height.
    top_sections: dict[tuple[str, int], BeamSection] = {}
    return (
        [
            LayerInput(bottom_axis, bottom_axis, directions[bottom_axis]),
            LayerInput(middle_axis, middle_axis, directions[middle_axis]),
            LayerInput("layer-1", bottom_axis, directions[bottom_axis]),
        ],
        top_sections,
    )


def _model_bearing_height(result: Any) -> float:
    """Return the single top plane of the STEP model's support layer."""
    support_beams = [beam for beam in result.beams_3d if beam.layer_id == "layer-1"]
    if not support_beams:
        raise CalculationError("Не найдены несущие брусья верхнего слоя поддона.")
    tops = [beam.z + beam.size_z / 2 for beam in support_beams]
    bearing_height = tops[0]
    if any(not np.isclose(top, bearing_height, atol=1e-6) for top in tops[1:]):
        raise CalculationError("Несущие брусья верхнего слоя находятся на разной высоте.")
    return float(bearing_height)
