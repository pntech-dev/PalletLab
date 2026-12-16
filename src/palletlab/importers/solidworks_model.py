"""Prepare SolidWorks native geometry for the model-based pallet workflow."""

from __future__ import annotations

from pathlib import Path
import re
import time

import numpy as np
import pyvista as pv

from palletlab.importers.step_model import (
    ImportedStepModel, StepFace, _dependencies_current, _save_cached_model,
    _surface_centroid, load_cached_step_model, native_cache_configuration,
)


def _transform(data: object) -> tuple[np.ndarray, np.ndarray]:
    values = np.asarray(data, dtype=float)
    if values.shape != (16,) or not np.isfinite(values).all() or abs(values[12]) < 1e-12:
        raise ValueError("SolidWorks вернул некорректное преобразование компонента.")
    return values[:9].reshape(3, 3) * values[12], values[9:12]


def _flag(obj, *names: str) -> None:
    if hasattr(obj, "_FlagAsMethod"):
        for name in names:
            obj._FlagAsMethod(name)


def _check_open_document(doc, opened_here: bool) -> None:
    # SolidWorks can mark a freshly opened read-only document dirty itself.
    if not opened_here and doc.GetSaveFlag():
        raise RuntimeError("Открытая модель SolidWorks может содержать несохранённые изменения. "
                           "Сохраните её или закройте перед импортом.")


def _open_document_paths(app) -> tuple[set[str], set[str]]:
    """Record documents present before opening an assembly and its references."""
    _flag(app, "GetDocuments")
    paths: set[str] = set()
    unnamed_titles: set[str] = set()
    for doc in app.GetDocuments() or ():
        if doc is None:
            raise RuntimeError("Не удалось определить открытые документы SolidWorks. Повторите импорт.")
        _flag(doc, "GetPathName", "GetTitle")
        name = str(doc.GetPathName() or "")
        if name:
            paths.add(str(Path(name)).casefold())
        else:
            unnamed_titles.add(str(doc.GetTitle() or "").casefold())
    return paths, unnamed_titles


def _check_component_document(doc, component_path: str, open_paths: set[str], unnamed_titles: set[str]) -> None:
    previously_open = bool(component_path and str(Path(component_path)).casefold() in open_paths)
    if not previously_open and unnamed_titles:
        _flag(doc, "GetTitle")
        previously_open = str(doc.GetTitle() or "").casefold() in unnamed_titles
    if previously_open and doc.GetSaveFlag():
        raise RuntimeError(f"Открытый компонент может содержать несохранённые изменения: {component_path}. "
                           "Сохраните его или закройте перед импортом.")


def _cached_model_for_open_document(path: Path, app, doc, open_paths: set[str], unnamed_titles: set[str]):
    """Reuse a cache only after checking configuration and previously open components."""
    configuration = native_cache_configuration(path)
    if not configuration or str(doc.ConfigurationManager.ActiveConfiguration.Name) != configuration:
        return None
    # Unsaved virtual components cannot be reliably matched to cached paths.
    if unnamed_titles:
        return None
    model = load_cached_step_model(path)
    if model is None or model.configuration != configuration:
        return None
    for name, _size, _modified in model.dependencies:
        if str(Path(name)).casefold() not in open_paths:
            continue
        component = app.GetOpenDocumentByName(name)
        if component is None:
            return None
        _flag(component, "GetSaveFlag")
        if component.GetSaveFlag():
            return None
    if (str(doc.ConfigurationManager.ActiveConfiguration.Name) != configuration
            or not _dependencies_current(model.dependencies)):
        return None
    return model


def _component_visibility(component) -> tuple[bool, bool]:
    """Use explicit suppression states: IsSuppressed also reports lightweight parts."""
    state = int(component.GetSuppression2())
    if state == 0:
        return False, False
    if state not in (1, 2, 3, 4):
        raise RuntimeError(f"SolidWorks вернул неизвестное состояние компонента: {state}")
    return not component.IsHidden(False), state in (1, 4)


def _interconnect_source(component, known_sources: dict[str, Path] | None = None) -> Path:
    """Find the actual imported file, including for nested imported components."""
    current = component
    for _ in range(128):
        if current is None:
            break
        _flag(current, "GetImportedPath", "GetParent")
        imported = str(current.GetImportedPath() or "")
        if imported:
            key = imported.casefold()
            if known_sources is not None and key in known_sources:
                return known_sources[key]
            path = Path(imported)
            if not path.is_absolute():
                raise RuntimeError(f"SolidWorks вернул некорректный путь компонента 3D Interconnect: {imported}")
            if known_sources is not None:
                known_sources[key] = path
            return path
        current = current.GetParent()
    raise RuntimeError("SolidWorks не сообщил исходный файл компонента 3D Interconnect. "
                       "Проверьте ссылки сборки и повторите импорт.")


def _is_empty_interconnect_container(name: str, bodies: list) -> bool:
    path = Path(name)
    return (not bodies and re.fullmatch(r"ebom-freeparts(?:_\d+)?\.stp\.sldprt", path.name.casefold()) is not None
            and "ic~~" in {piece.casefold() for piece in path.parts})


def _tessellate_face(body, face, pythoncom, client) -> np.ndarray:
    """Ask SolidWorks to tessellate a face whose display mesh is absent."""
    _flag(body, "GetTessellation")
    face_list = client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, (face,))
    entire_body = client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, ())
    for selection in (face_list, entire_body):
        tessellation = body.GetTessellation(selection)
        if tessellation is None:
            continue
        tessellation.NeedFaceFacetMap = True
        _flag(tessellation, "Tessellate", "GetFaceFacets", "GetFacetFins", "GetFinVertices", "GetVertexPoint")
        if not tessellation.Tessellate():
            continue
        triangles = []
        for facet in tessellation.GetFaceFacets(face) or ():
            fins = tessellation.GetFacetFins(facet) or ()
            if len(fins) != 3:
                raise RuntimeError("SolidWorks вернул нетреугольную сетку грани.")
            for fin in fins:
                vertices = tessellation.GetFinVertices(fin)
                triangles.append(tessellation.GetVertexPoint(vertices[0]))
        if triangles:
            return np.asarray(triangles, dtype=float).reshape(-1, 3)
    return np.empty((0, 3), dtype=float)


class _MissingFaceMesh(RuntimeError):
    pass


def _read_component_geometry(part, in_assembly, pythoncom, client, geometry_cache):
    if not in_assembly:
        _flag(part, "GetBodies2")
    key = (str(part.GetPathName()).casefold(), str(part.ReferencedConfiguration)) if in_assembly else None
    body_groups = []
    can_reuse = bool(key)
    for body_type in (0, 1):
        if in_assembly:
            body_info = client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_VARIANT, None)
            bodies = part.GetBodies3(body_type, body_info)
            if bodies and (not body_info.value or any(info != 1 for info in body_info.value)):
                can_reuse = False
        else:
            bodies = part.GetBodies2(body_type, True)
        body_groups.extend(bodies or ())
    if key is not None:
        key = (*key, *(str(body.Name) for body in body_groups))
    geometry = geometry_cache.get(key) if can_reuse and key is not None else None
    if geometry is None:
        geometry = []
        for body in body_groups:
            _flag(body, "GetFaces")
            for face in body.GetFaces() or ():
                _flag(face, "GetTessTriangles", "GetSurface")
                raw = face.GetTessTriangles(True)
                if raw is None or len(raw) == 0:
                    vertices = _tessellate_face(body, face, pythoncom, client)
                else:
                    vertices = np.asarray(raw, dtype=float).reshape(-1, 3)
                if not len(vertices):
                    raise _MissingFaceMesh()
                if len(vertices) % 3 or not np.isfinite(vertices).all():
                    raise RuntimeError("SolidWorks вернул повреждённую сетку модели.")
                surface = face.GetSurface()
                _flag(surface, "IsPlane")
                normal = None
                if surface.IsPlane():
                    plane = np.asarray(surface.PlaneParams, dtype=float)
                    if plane.shape != (6,):
                        raise RuntimeError("Не удалось определить плоскость грани SolidWorks.")
                    normal = plane[:3]
                geometry.append((vertices, normal))
        if can_reuse and key is not None and geometry:
            geometry_cache[key] = geometry
    return geometry, body_groups


def _lightweight_display_geometry(component) -> np.ndarray | None:
    if int(component.GetSuppression2()) not in (1, 4):
        return None
    _flag(component, "GetTessTriangles")
    raw = component.GetTessTriangles(True)
    if raw is None or len(raw) == 0:
        return None
    vertices = np.asarray(raw, dtype=float).reshape(-1, 3)
    if len(vertices) % 3 or not np.isfinite(vertices).all():
        raise RuntimeError("SolidWorks вернул повреждённую сетку модели.")
    return vertices


def load_solidworks_model(filename: str | Path, progress=None, diagnostics=None) -> ImportedStepModel:
    """Read visible SolidWorks geometry without modifying or saving the source."""
    import pythoncom
    import win32com.client

    path = Path(filename).expanduser().resolve()
    kind = path.suffix.lower()
    if kind not in {".sldprt", ".sldasm"} or not path.is_file():
        raise ValueError("Выберите существующую деталь или сборку SolidWorks.")
    initial_stat = path.stat()
    pythoncom.CoInitialize()
    app = doc = None
    opened_here = False
    start = time.perf_counter()
    try:
        if progress:
            progress(3, "Подключаемся к SolidWorks…")
        if diagnostics:
            diagnostics("solidworks-connect-start")
        try:
            app = win32com.client.Dispatch("SldWorks.Application")
        except Exception as exc:
            raise RuntimeError("Не удалось запустить SolidWorks. Проверьте установку программы и её API.") from exc
        _flag(app, "GetOpenDocumentByName", "OpenDoc6", "CloseDoc")
        if diagnostics:
            diagnostics("solidworks-connect-complete")
            diagnostics("solidworks-document-lookup-start")
        if progress:
            progress(3, "Ожидаем ответа SolidWorks…")
        open_paths, unnamed_titles = _open_document_paths(app)
        doc = app.GetOpenDocumentByName(str(path))
        if diagnostics:
            diagnostics("solidworks-document-lookup-complete", alreadyOpen=doc is not None)
        if doc is None:
            errors = win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
            warnings = win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
            if diagnostics:
                diagnostics("solidworks-open-start")
            if progress:
                progress(3, "Ожидаем открытия модели в SolidWorks — большие сборки могут открываться дольше…")
            doc = app.OpenDoc6(str(path), 1 if kind == ".sldprt" else 2, 3, "", errors, warnings)
            if doc is None or errors.value:
                raise RuntimeError(f"Не удалось открыть модель SolidWorks (код {errors.value}).")
            opened_here = True
        _flag(doc, "GetSaveFlag", "GetTitle")
        _check_open_document(doc, opened_here)
        if diagnostics:
            diagnostics("solidworks-opened", elapsedMs=(time.perf_counter() - start) * 1000)

        try:
            cached_model = _cached_model_for_open_document(path, app, doc, open_paths, unnamed_titles)
        except Exception:
            cached_model = None
        if cached_model is not None:
            _check_open_document(doc, opened_here)
            current_stat = path.stat()
            if (initial_stat.st_size, initial_stat.st_mtime_ns) != (current_stat.st_size, current_stat.st_mtime_ns):
                raise RuntimeError("Файл модели изменился во время импорта. Повторите загрузку.")
            if progress:
                progress(90, "Модель загружена из кэша SolidWorks.")
            if diagnostics:
                diagnostics("solidworks-cache-hit")
            return cached_model

        dependencies: dict[str, tuple[str, int, int]] = {}
        def dependency(file_path: Path, *, allow_missing: bool = False) -> None:
            if str(file_path).casefold() in dependencies:
                return
            try:
                stat = file_path.stat()
            except FileNotFoundError:
                if not allow_missing:
                    raise
                dependencies[str(file_path).casefold()] = (str(file_path), -1, -1)
            else:
                dependencies[str(file_path).casefold()] = (str(file_path), stat.st_size, stat.st_mtime_ns)
        dependency(path)
        identity = (np.eye(3), np.zeros(3))
        parts = []
        imported_sources: dict[str, Path] = {}
        if kind == ".sldprt":
            parts.append((doc, identity, False))
        else:
            _flag(doc, "GetComponents")
            if diagnostics:
                diagnostics("solidworks-components-start")
            if progress:
                progress(4, "Получаем список компонентов сборки SolidWorks…")
            components = doc.GetComponents(False) or ()
            if diagnostics:
                diagnostics("solidworks-components-complete", componentCount=len(components))
            for component_index, component in enumerate(components):
                if progress and component_index % 100 == 0:
                    progress(4 + round(5 * component_index / max(1, len(components))),
                             f"Проверяем компоненты: {component_index}/{len(components)}")
                if component is None:
                    raise RuntimeError("SolidWorks вернул неполный список компонентов сборки. "
                                       "Откройте сборку в SolidWorks, дождитесь её полной загрузки и повторите импорт.")
                _flag(component, "GetModelDoc2", "GetPathName", "GetSuppression2", "IsHidden", "GetBodies3")
                visible, lightweight = _component_visibility(component)
                if not visible:
                    continue
                component_path = str(component.GetPathName() or "")
                interconnect = "ic~~" in {piece.casefold() for piece in Path(component_path).parts}
                if interconnect:
                    imported_source = _interconnect_source(component, imported_sources)
                    dependency(imported_source, allow_missing=True)
                component_doc = component.GetModelDoc2()
                if component_doc is None:
                    if not lightweight or Path(component_path).suffix.lower() not in {".sldprt", ".sldasm"}:
                        raise RuntimeError(f"Недоступен компонент сборки SolidWorks: {component_path}")
                    component_type = 1 if Path(component_path).suffix.lower() == ".sldprt" else 2
                else:
                    _flag(component_doc, "GetType", "GetSaveFlag")
                    _check_component_document(component_doc, component_path, open_paths, unnamed_titles)
                    component_type = component_doc.GetType()
                if component_path and "^" not in component_path and not interconnect:
                    dependency(Path(component_path))
                if component_type != 1:
                    if lightweight:
                        _flag(component, "GetChildren")
                        if not component.GetChildren():
                            raise RuntimeError(f"SolidWorks не загрузил компоненты облегчённой сборки: {component_path}")
                    if interconnect and dependencies[str(imported_source).casefold()][1] == -1:
                        _flag(component, "GetChildren")
                        if not component.GetChildren():
                            raise RuntimeError(f"SolidWorks не загрузил детали связанной сборки: {imported_source}")
                    continue
                transform = component.Transform2
                if transform is None:
                    raise RuntimeError(f"Не удалось определить положение компонента: {component_path}")
                parts.append((component, _transform(transform.ArrayData), True))
        if not parts:
            raise RuntimeError("В модели SolidWorks не найдены доступные видимые детали.")

        points, cells, face_ids, faces = [], [], [], []
        geometry_cache: dict[tuple[object, ...], list[tuple[np.ndarray, np.ndarray | None]]] = {}
        visual_only_components: dict[str, str] = {}
        offset = 0
        for index, (part, (rotation, translation), in_assembly) in enumerate(parts):
            try:
                geometry, body_groups = _read_component_geometry(part, in_assembly, pythoncom, win32com.client, geometry_cache)
            except _MissingFaceMesh as exc:
                component_name = str(part.GetPathName()) if in_assembly else str(path)
                display = _lightweight_display_geometry(part) if in_assembly else None
                if display is None:
                    raise RuntimeError(f"SolidWorks не предоставил сетку грани компонента: {component_name}") from exc
                geometry, body_groups = [(display, None)], []
                visual_only_components[component_name.casefold()] = component_name
            if not geometry:
                component_name = str(part.GetPathName()) if in_assembly else str(path)
                if in_assembly and _is_empty_interconnect_container(component_name, body_groups):
                    continue
                raise RuntimeError(f"Не удалось получить геометрию компонента SolidWorks: {component_name}")
            for vertices, local_normal in geometry:
                transformed = (vertices @ rotation + translation) * 1000.0
                point = normal = None
                if local_normal is not None:
                    local_cells = np.column_stack((np.full(len(vertices) // 3, 3),
                                                   np.arange(len(vertices)).reshape(-1, 3)))
                    point = _surface_centroid(transformed, local_cells)
                    normal = local_normal @ rotation
                    normal_length = float(np.linalg.norm(normal))
                    if not np.isfinite(normal_length) or normal_length < 1e-12:
                        raise RuntimeError("SolidWorks вернул некорректную нормаль плоской грани.")
                    normal = normal / normal_length
                count = len(vertices) // 3
                faces.append(StepFace(len(faces), point, normal))
                points.append(transformed)
                triangles = np.arange(offset, offset + len(vertices), dtype=np.int64).reshape(-1, 3)
                cells.append(np.column_stack((np.full(count, 3), triangles)))
                face_ids.append(np.full(count, len(faces) - 1, dtype=np.int32))
                offset += len(vertices)
            if progress:
                progress(10 + round(80 * (index + 1) / len(parts)), f"Подготавливаем компоненты: {index + 1}/{len(parts)}")
        if not points:
            raise RuntimeError("В модели SolidWorks не найдены отображаемые грани.")
        mesh = pv.PolyData(np.vstack(points), np.concatenate(cells).reshape(-1))
        mesh.cell_data["step_face_index"] = np.concatenate(face_ids)
        edge_mesh = mesh.clean(point_merging=True, tolerance=0)
        edges = edge_mesh.extract_feature_edges(feature_angle=30, boundary_edges=True, non_manifold_edges=True,
                                                feature_edges=True, manifold_edges=False)
        bounds = mesh.bounds
        diagonal = float(np.linalg.norm((bounds[1] - bounds[0], bounds[3] - bounds[2], bounds[5] - bounds[4])))
        configuration = str(doc.ConfigurationManager.ActiveConfiguration.Name)
        model = ImportedStepModel(mesh, edges, tuple(faces), max(diagonal * 1e-6, 1e-9), path,
                                  tuple(dependencies.values()), configuration, tuple(visual_only_components.values()))
        final_stat = path.stat()
        if ((initial_stat.st_size, initial_stat.st_mtime_ns) != (final_stat.st_size, final_stat.st_mtime_ns)
                or not _dependencies_current(model.dependencies)):
            raise RuntimeError("Файлы модели изменились во время импорта. Повторите загрузку.")
        _save_cached_model(model)
        if diagnostics:
            diagnostics("solidworks-geometry-ready", faceCount=len(faces), componentCount=len(parts))
        return model
    finally:
        if app is not None and doc is not None and opened_here:
            app.CloseDoc(doc.GetTitle())
        pythoncom.CoUninitialize()
