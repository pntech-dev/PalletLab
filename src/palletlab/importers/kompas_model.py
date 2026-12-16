"""Direct KOMPAS-3D model import through its Automation API."""

from __future__ import annotations

from pathlib import Path
from collections import Counter
import hashlib
import json
import logging
import time

import numpy as np
import pyvista as pv

from palletlab.importers.step_model import (
    ImportedStepModel, StepFace, _dependencies_current, _save_cached_model,
    _surface_centroid, load_cached_step_model, native_cache_configuration,
)

LOGGER = logging.getLogger(__name__)


def _items(value):
    if value is None:
        return ()
    return value if isinstance(value, (tuple, list)) else (value,)


def _face_mesh(tessellation):
    """Retry a missing display mesh once; some faces have no triangulation."""
    result = tessellation.GetFacetPoints()
    if not result[0] or result[1] is None or result[2] is None:
        try:
            if tessellation.RebuildTessellation():
                result = tessellation.GetFacetPoints()
        except Exception:
            LOGGER.debug('kompas.face.rebuild_failed', exc_info=True)
    if not result[0] or result[1] is None or result[2] is None:
        return None
    try:
        vertices = np.asarray(result[1], dtype=float).reshape(-1, 3)
        triangles = np.asarray(result[2], dtype=np.int64).reshape(-1, 3)
        normals = None if result[3] is None else np.asarray(result[3], dtype=float).reshape(-1, 3)
    except (TypeError, ValueError):
        return None
    if (not len(vertices) or not len(triangles) or not np.isfinite(vertices).all()
            or triangles.min() < 0 or triangles.max() >= len(vertices)):
        return None
    return vertices, triangles, normals


def _can_share_geometry(part):
    try:
        return bool(part.Detail and not part.IsLocal)
    except Exception:
        return False


def incomplete_component_bounds(filename: str | Path, component_names: tuple[str, ...]):
    """Return conservative source-space boxes for every incomplete component instance.

    API5 component bounds are expressed in the parent component's coordinates.
    Reopen read-only and transform all eight box corners through the parent tree.
    A missing or changed document makes the result unusable.
    """
    from itertools import product
    import pythoncom
    from win32com.client import Dispatch, gencache

    path = Path(filename).expanduser().resolve()
    expected = {str(Path(name).expanduser().resolve()).casefold() for name in component_names}
    if not expected:
        return ()
    pythoncom.CoInitialize()
    doc = None
    opened_here = False
    try:
        api = gencache.EnsureModule('{69AC2981-37C0-4379-84FD-5DD2F3C0A520}', 0, 1, 0)
        app = api.IApplication(Dispatch('Kompas.Application.7'))
        app5 = Dispatch('Kompas.Application.5')
        documents = app.Documents
        existing = []
        for index in range(documents.Count):
            item = documents.Item(index)
            if item is None:
                continue
            opened = api.IKompasDocument(item)
            if opened.Changed:
                return None
            existing.append(opened)
            if str(opened.PathName).casefold() == str(path).casefold():
                doc = opened
        if doc is None:
            doc = documents.Open(str(path), False, True)
            opened_here = True
        if doc is None:
            return None
        root = api.IKompasDocument3D(doc).TopPart
        found = set()
        boxes = []

        def visit(part, parent, is_root=False):
            if not is_root and part.Hidden:
                return
            if not is_root and part.LoadState != 0:
                raise ValueError('component is not fully loaded')
            name = str(Path(str(part.FileName or path)).expanduser().resolve()).casefold()
            if name in expected:
                obj = app5.TransferInterface(part, 1, 0)
                bounds = obj.GetGabarit(True, True, 0., 0., 0., 0., 0., 0.)
                if not isinstance(bounds, tuple) or len(bounds) != 7 or not bounds[0]:
                    raise ValueError('component bounds unavailable')
                values = np.asarray(bounds[1:], dtype=float)
                if not np.isfinite(values).all() or np.any(values[:3] > values[3:]):
                    raise ValueError('invalid component bounds')
                corners = np.asarray(list(product(*zip(values[:3], values[3:]))), dtype=float)
                transformed = corners @ parent[:3, :3] + parent[3, :3]
                if not np.isfinite(transformed).all():
                    raise ValueError('invalid component placement')
                boxes.append((transformed.min(axis=0), transformed.max(axis=0)))
                found.add(name)
            for index in range(part.Parts.Count):
                child = api.IPart7(part.Parts.Item(index))
                matrix = np.asarray(child.Placement.GetMatrix3D(), dtype=float).reshape(4, 4)
                if not np.isfinite(matrix).all() or not np.allclose(matrix[:, 3], (0, 0, 0, 1)):
                    raise ValueError('invalid component placement')
                visit(child, matrix @ parent)

        visit(root, np.eye(4), True)
        if found != expected or doc.Changed or any(item.Changed for item in existing):
            return None
        return tuple(boxes)
    except Exception:
        LOGGER.warning('kompas.incomplete_component_bounds.failed', exc_info=True)
        return None
    finally:
        try:
            if doc is not None and opened_here and not doc.Changed:
                doc.Close(0)
        except Exception:
            LOGGER.warning('kompas.incomplete_component_bounds.close_failed', exc_info=True)
        finally:
            pythoncom.CoUninitialize()


def load_kompas_model(filename: str | Path, progress=None, diagnostics=None) -> ImportedStepModel:
    """Read face meshes directly from a saved KOMPAS document and cache them."""
    import pythoncom
    from win32com.client import Dispatch, gencache

    path = Path(filename).expanduser().resolve()
    if path.suffix.lower() not in {'.a3d', '.m3d'} or not path.is_file():
        raise ValueError('Выберите существующую деталь или сборку КОМПАС-3D.')
    pythoncom.CoInitialize()
    doc = None
    opened_here = False
    try:
        if progress:
            progress(3, 'Подключаемся к КОМПАС-3D…')
        try:
            api = gencache.EnsureModule('{69AC2981-37C0-4379-84FD-5DD2F3C0A520}', 0, 1, 0)
            app = api.IApplication(Dispatch('Kompas.Application.7'))
        except Exception as exc:
            raise RuntimeError('Не удалось подключиться к КОМПАС-3D. Проверьте установку программы и её API.') from exc

        documents = app.Documents
        open_documents = []
        for i in range(documents.Count):
            item = documents.Item(i)
            if item is None:
                continue
            existing = api.IKompasDocument(item)
            # A changed component can affect an assembly even when its file has
            # not changed. Refuse uncertain state rather than serve stale data.
            if existing.Changed:
                raise RuntimeError('В КОМПАС-3D есть несохранённые документы. Сохраните или закройте их перед импортом.')
            open_documents.append(existing)
            if str(existing.PathName).casefold() == str(path).casefold():
                doc = existing
        if doc is None:
            doc = documents.Open(str(path), False, True)
            if doc is None:
                raise RuntimeError('Не удалось открыть модель в КОМПАС-3D.')
            opened_here = True

        root = api.IKompasDocument3D(doc).TopPart
        dependencies = {}
        components = []
        tree_state = []

        def visit(part, matrix, is_root=False):
            if not is_root and part.Hidden:
                return
            if not is_root and part.LoadState != 0:
                raise RuntimeError('Компонент КОМПАС-3D загружен не полностью. Откройте сборку с полной загрузкой компонентов.')
            name = str(part.FileName or '')
            if name:
                component_path = Path(name).expanduser().resolve()
                key = str(component_path).casefold()
                if key not in dependencies:
                    try:
                        st = component_path.stat()
                    except OSError as exc:
                        raise RuntimeError(f'Недоступен компонент сборки КОМПАС-3D: {name}') from exc
                    dependencies[key] = (str(component_path), st.st_size, st.st_mtime_ns)
            elif not part.IsLocal and not is_root:
                raise RuntimeError('Не удалось определить исходный файл компонента КОМПАС-3D.')
            components.append((part, matrix))
            tree_state.append((name, matrix.tolist(), bool(part.Detail), bool(part.IsLocal)))
            children = part.Parts
            for index in range(children.Count):
                child = api.IPart7(children.Item(index))
                local = np.asarray(child.Placement.GetMatrix3D(), dtype=float).reshape(4, 4)
                visit(child, local @ matrix)

        visit(root, np.eye(4), True)
        if str(path).casefold() not in dependencies:
            st = path.stat()
            dependencies[str(path).casefold()] = (str(path), st.st_size, st.st_mtime_ns)
        dependency_values = tuple(dependencies.values())
        # A cache is usable only after opening the CAD document and checking
        # its current component tree and all open documents.
        configuration = 'kompas-v1-' + hashlib.sha256(json.dumps(tree_state, ensure_ascii=False).encode('utf-8')).hexdigest()
        if native_cache_configuration(path) == configuration:
            cached = load_cached_step_model(path)
            if (cached is not None and cached.dependencies == dependency_values and not doc.Changed
                    and not any(document.Changed for document in open_documents)):
                if diagnostics:
                    diagnostics('kompas-cache-hit')
                return cached

        points, cells, face_ids, faces = [], [], [], []
        shared_geometry = {}
        incomplete_components = set()
        source_counts = Counter(name.casefold() for name, *_ in tree_state if name)
        geometry_start = time.perf_counter()
        cache_reuses = 0
        last_progress_at = 0.0
        offset = 0
        for index, (part, matrix) in enumerate(components):
            name = tree_state[index][0]
            shareable = source_counts[name.casefold()] > 1 and _can_share_geometry(part)
            reference = part.Reference if shareable else None
            shareable = shareable and reference is not None
            shared = shared_geometry.get(reference) if shareable else None
            face_objects = None
            geometry = None
            if shared is not None:
                # Identical inserts may override visibility independently.
                face_objects = [api.IFace(item) for item in _items(api.IFeature7(part).ModelObjects(6))]
                visibility = tuple(bool(face.Hidden) for face in face_objects)
                if visibility == shared[1]:
                    geometry = shared[0]
            if geometry is None:
                geometry = []
                complete = True
                if face_objects is None:
                    objects = api.IFeature7(part).ModelObjects(6)  # o3d_face
                    face_objects = [api.IFace(item) for item in _items(objects)]
                visibility = tuple(bool(face.Hidden) for face in face_objects)
                for face, hidden in zip(face_objects, visibility):
                    if hidden:
                        continue
                    mesh_data = _face_mesh(api.ITessellation7(face.Tessellation))
                    if mesh_data is None:
                        complete = False
                        continue
                    vertices, triangles, normals = mesh_data
                    point = normal = None
                    if face.BaseSurface3DType == 2:  # ksPlane
                        if normals is None or not len(normals):
                            complete = False
                        else:
                            normal = normals[0]
                            length = np.linalg.norm(normal)
                            if not np.isfinite(length) or length < 1e-12:
                                normal = None
                                complete = False
                            else:
                                normal = normal / length
                                point = _surface_centroid(vertices, np.column_stack((np.full(len(triangles), 3), triangles)))
                    geometry.append((vertices, triangles, point, normal))
                if not complete:
                    incomplete_components.add(str(part.FileName or path))
                elif shareable and geometry:
                    try:
                        for similar in _items(root.GetSimilarInstances(part)):
                            similar = api.IPart7(similar)
                            if (_can_share_geometry(similar)
                                    and similar.Reference is not None
                                    and str(similar.FileName or '').casefold() == name.casefold()):
                                shared_geometry[similar.Reference] = (geometry, visibility)
                    except Exception:
                        LOGGER.debug('kompas.similar_instances.unavailable', exc_info=True)
            else:
                cache_reuses += 1
            for vertices, triangles, point, normal in geometry:
                vertices = vertices @ matrix[:3, :3] + matrix[3, :3]
                if normal is not None:
                    normal = normal @ matrix[:3, :3]
                    normal = normal / np.linalg.norm(normal)
                    point = point @ matrix[:3, :3] + matrix[3, :3]
                faces.append(StepFace(len(faces), point, normal))
                points.append(vertices)
                cells.append(np.column_stack((np.full(len(triangles), 3), triangles + offset)))
                face_ids.append(np.full(len(triangles), len(faces) - 1, dtype=np.int32))
                offset += len(vertices)
            now = time.perf_counter()
            if progress and (now - last_progress_at >= 0.25 or index + 1 == len(components)):
                progress(10 + round(80 * (index + 1) / len(components)), f'Подготавливаем компоненты: {index + 1}/{len(components)}')
                last_progress_at = now
            if diagnostics and ((index + 1) % 100 == 0 or index + 1 == len(components)):
                diagnostics('kompas-components-progress', processed=index + 1, total=len(components),
                            reused=cache_reuses, elapsedMs=round((time.perf_counter() - geometry_start) * 1000))
        if not points:
            raise RuntimeError('В модели КОМПАС-3D не найдены отображаемые грани.')
        mesh = pv.PolyData(np.vstack(points), np.concatenate(cells).reshape(-1))
        mesh.cell_data['step_face_index'] = np.concatenate(face_ids)
        edges = mesh.clean(point_merging=True, tolerance=0).extract_feature_edges(
            feature_angle=30, boundary_edges=True, non_manifold_edges=True, feature_edges=True, manifold_edges=False)
        bounds = mesh.bounds
        diagonal = float(np.linalg.norm((bounds[1] - bounds[0], bounds[3] - bounds[2], bounds[5] - bounds[4])))
        model = ImportedStepModel(mesh, edges, tuple(faces), max(diagonal * 1e-6, 1e-9), path,
                                  dependency_values, configuration, tuple(sorted(incomplete_components)))
        if not _dependencies_current(dependency_values) or doc.Changed or any(document.Changed for document in open_documents):
            raise RuntimeError('Файлы модели изменились во время импорта. Повторите загрузку.')
        _save_cached_model(model)
        return model
    finally:
        if doc is not None and opened_here and not doc.Changed:
            doc.Close(0)  # kdDoNotSaveChanges
        pythoncom.CoUninitialize()
