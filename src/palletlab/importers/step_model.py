"""STEP import and support-face detection used by the model-based pallet flow."""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyvista as pv

from palletlab.core.models import DirectionInput
from palletlab.core.storage import prune_cache

try:
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepTools import BRepTools
    from OCP.Bnd import Bnd_Box
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED, TopAbs_VERTEX
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
except ImportError as error:  # pragma: no cover - depends on the CAD runtime
    raise RuntimeError(
        "Не найден OpenCascade. Установите зависимости проекта: pip install -r requirements.txt"
    ) from error


DEFAULT_RGB = np.array((184, 194, 204), dtype=np.uint8)
REFERENCE_RGB = np.array((255, 176, 26), dtype=np.uint8)
SUPPORT_RGB = np.array((230, 41, 51), dtype=np.uint8)
PARALLEL_COSINE = math.cos(math.radians(0.5))
HORIZONTAL_COSINE = math.cos(math.radians(2.0))
CACHE_VERSION = 10
NATIVE_GEOMETRY_VERSION = 2
CACHE_MAX_FILES = 32
CACHE_MAX_BYTES = 5_000_000_000
LARGE_STEP_BYTES = 20_000_000
VERY_LARGE_STEP_BYTES = 100_000_000


@dataclass(frozen=True)
class StepFace:
    """Exact planar data for a displayed B-Rep face."""

    index: int
    point: np.ndarray | None
    normal: np.ndarray | None


@dataclass(frozen=True)
class ImportedStepModel:
    """Display mesh plus the B-Rep information required for face selection."""

    mesh: pv.PolyData
    edges: pv.PolyData
    faces: tuple[StepFace, ...]
    plane_tolerance: float
    source_path: Path
    dependencies: tuple[tuple[str, int, int], ...] = ()
    configuration: str | None = None
    visual_only_components: tuple[str, ...] = ()
    missing_face_count: int = 0
    omitted_face_definitions: int = 0


def _dependencies_current(dependencies) -> bool:
    for name, size, modified in dependencies:
        try:
            stat = Path(name).stat()
        except FileNotFoundError:
            if (size, modified) == (-1, -1):
                continue
            return False
        if (size, modified) == (-1, -1) or stat.st_size != size or stat.st_mtime_ns != modified:
            return False
    return True


def missing_native_dependencies(filename: str | Path) -> tuple[str, ...]:
    """Return missing imported source paths recorded in a valid native cache."""
    source_path = Path(filename).expanduser().resolve()
    if native_cache_configuration(source_path) is None:
        return ()
    try:
        with np.load(_cache_path(source_path), allow_pickle=False) as cached:
            dependencies = json.loads(str(cached["dependencies"]))
        return tuple(name for name, size, modified in dependencies if (size, modified) == (-1, -1))
    except (OSError, ValueError, KeyError, TypeError):
        return ()


def cache_directory() -> Path:
    """Return PalletLab's per-user cache directory without touching a STEP folder."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    root = Path(local_app_data) if local_app_data else Path.home() / ".cache"
    return root / "PalletLab" / "step_cache"


def _cache_path(source_path: Path) -> Path:
    source = source_path.stat()
    identity = f"{source_path}\0{source.st_size}\0{source.st_mtime_ns}".encode("utf-8")
    key = hashlib.sha256(identity).hexdigest()
    return cache_directory() / f"step-view-v{CACHE_VERSION}-{key}.npz"


def _discard_cache(path: Path) -> None:
    """Remove an unusable cache entry; cache failures must not break import."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _prune_cache(directory: Path) -> None:
    """Bound cache growth and remove obsolete formats after a successful write."""
    try:
        entries = sorted(
            (entry for entry in directory.glob("step-view-*.npz") if entry.is_file()),
            key=lambda entry: entry.stat().st_mtime_ns,
            reverse=True,
        )
        total = sum(entry.stat().st_size for entry in entries)
        for position, entry in enumerate(entries):
            if (not entry.name.startswith(f"step-view-v{CACHE_VERSION}-")
                    or position >= CACHE_MAX_FILES):
                size = entry.stat().st_size
                _discard_cache(entry)
                total -= size
    except OSError:
        pass


def _load_cached_model(source_path: Path) -> ImportedStepModel | None:
    try:
        path = _cache_path(source_path)
        source = source_path.stat()
    except OSError:
        return None
    if not path.is_file():
        return None
    try:
        with np.load(path, allow_pickle=False) as cached:
            if (int(cached["cache_version"]) != CACHE_VERSION
                    or str(cached["source_path"]) != str(source_path)
                    or int(cached["source_size"]) != source.st_size
                    or int(cached["source_mtime_ns"]) != source.st_mtime_ns):
                _discard_cache(path)
                return None
            dependencies = tuple(tuple(item) for item in json.loads(str(cached["dependencies"]))) if "dependencies" in cached else ()
            configuration = str(cached["configuration"]) if "configuration" in cached and str(cached["configuration"]) else None
            if source_path.suffix.lower() in {".sldprt", ".sldasm", ".a3d", ".m3d"}:
                if "native_geometry_version" not in cached or int(cached["native_geometry_version"]) != NATIVE_GEOMETRY_VERSION:
                    return None
                if not dependencies:
                    return None
                if not _dependencies_current(dependencies):
                    return None
            mesh = pv.PolyData(np.asarray(cached["points"]), np.asarray(cached["cells"]))
            mesh.cell_data["step_face_index"] = np.asarray(cached["cell_face_indices"], dtype=np.int32)
            points = np.asarray(cached["face_points"], dtype=float)
            normals = np.asarray(cached["face_normals"], dtype=float)
            faces = tuple(
                StepFace(index, None if np.isnan(point).any() else point,
                         None if np.isnan(normal).any() else normal)
                for index, (point, normal) in enumerate(zip(points, normals))
            )
            # Feature contours are VTK line cells, not polygon faces.
            edges = pv.PolyData(np.asarray(cached["edge_points"]), lines=np.asarray(cached["edge_cells"]))
            diagonal = float(np.linalg.norm((mesh.bounds[1] - mesh.bounds[0], mesh.bounds[3] - mesh.bounds[2], mesh.bounds[5] - mesh.bounds[4])))
            visual_only = tuple(json.loads(str(cached["visual_only_components"]))) if "visual_only_components" in cached else ()
            missing_faces = int(cached["missing_face_count"])
            omitted_faces = int(cached["omitted_face_definitions"])
            if missing_faces < 0 or omitted_faces < 0:
                raise ValueError("Invalid missing face count")
            return ImportedStepModel(mesh, edges, faces, max(diagonal * 1e-6, 1e-9), source_path, dependencies,
                                     configuration, visual_only, missing_faces, omitted_faces)
    except Exception:  # Cache data is untrusted and can be interrupted/corrupt.
        _discard_cache(path)
        return None


def load_cached_step_model(filename: str | Path) -> ImportedStepModel | None:
    """Load a completed cache without opening OpenCascade or tessellating again."""
    return _load_cached_model(Path(filename).expanduser().resolve())


def cached_face_counts(filename: str | Path) -> tuple[int, int] | None:
    """Read cache completeness without loading the potentially large mesh."""
    source = Path(filename).expanduser().resolve()
    try:
        stat = source.stat()
        with np.load(_cache_path(source), allow_pickle=False) as cached:
            if (int(cached["cache_version"]) != CACHE_VERSION
                    or str(cached["source_path"]) != str(source)
                    or int(cached["source_size"]) != stat.st_size
                    or int(cached["source_mtime_ns"]) != stat.st_mtime_ns):
                return None
            count = int(cached["missing_face_count"])
            omitted = int(cached["omitted_face_definitions"])
            return (count, omitted) if count >= 0 and omitted >= 0 else None
    except Exception:  # Cache files may be truncated or corrupted.
        return None


def missing_faces_warning(count: int, omitted: int = 0) -> str:
    detail = f"Не удалось отобразить граней: {count}. " if count else ""
    if omitted:
        detail += f"Для ускорения пропущено определений сложных граней: {omitted}; они могут встречаться в нескольких компонентах. "
    return (detail +
            "Модель может выглядеть некорректно, а некоторые опоры могут быть недоступны. "
            "Проверьте модель и расположение опор перед построением поддона.")


def native_cache_configuration(filename: str | Path) -> str | None:
    """Validate native source dependencies without loading the display mesh."""
    source_path = Path(filename).expanduser().resolve()
    try:
        stat = source_path.stat()
        with np.load(_cache_path(source_path), allow_pickle=False) as cached:
            if (int(cached["cache_version"]) != CACHE_VERSION
                    or str(cached["source_path"]) != str(source_path)
                    or int(cached["source_size"]) != stat.st_size
                    or int(cached["source_mtime_ns"]) != stat.st_mtime_ns):
                return None
            configuration = str(cached["configuration"])
            if "native_geometry_version" not in cached or int(cached["native_geometry_version"]) != NATIVE_GEOMETRY_VERSION:
                return None
            dependencies = json.loads(str(cached["dependencies"]))
            if not configuration or not dependencies:
                return None
            if not _dependencies_current(dependencies):
                return None
            return configuration
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _save_cached_model(model: ImportedStepModel) -> None:
    """Persist only display geometry and exact support-plane descriptors."""
    path = _cache_path(model.source_path)
    temporary: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        source = model.source_path.stat()
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".npz", delete=False) as handle:
            temporary = Path(handle.name)
        np.savez(
            temporary,
            cache_version=np.uint8(CACHE_VERSION), source_path=str(model.source_path),
            native_geometry_version=np.uint8(NATIVE_GEOMETRY_VERSION),
            source_size=np.uint64(source.st_size), source_mtime_ns=np.uint64(source.st_mtime_ns),
            dependencies=json.dumps(model.dependencies),
            configuration=model.configuration or "",
            visual_only_components=json.dumps(model.visual_only_components),
            missing_face_count=np.int64(model.missing_face_count),
            omitted_face_definitions=np.int64(model.omitted_face_definitions),
            points=model.mesh.points, cells=model.mesh.faces,
            edge_points=model.edges.points, edge_cells=model.edges.lines,
            cell_face_indices=model.mesh.cell_data["step_face_index"],
            face_points=np.asarray([face.point if face.point is not None else (np.nan, np.nan, np.nan) for face in model.faces]),
            face_normals=np.asarray([face.normal if face.normal is not None else (np.nan, np.nan, np.nan) for face in model.faces]),
        )
        temporary.replace(path)
        _prune_cache(path.parent)
        prune_cache()
    except OSError:
        # Caching is only an acceleration. A read-only profile must not stop import.
        return
    finally:
        if temporary is not None and temporary.exists():
            _discard_cache(temporary)


def _planar_face_geometry(face) -> tuple[np.ndarray | None, np.ndarray | None]:
    surface = BRepAdaptor_Surface(face, True)
    if surface.GetType() != GeomAbs_Plane:
        return None, None
    plane = surface.Plane()
    location = plane.Location()
    direction = plane.Axis().Direction()
    normal = np.array((direction.X(), direction.Y(), direction.Z()), dtype=float)
    if face.Orientation() == TopAbs_REVERSED:
        normal *= -1.0
    return np.array((location.X(), location.Y(), location.Z()), dtype=float), normal


def _surface_centroid(points: np.ndarray, cells: np.ndarray | list[int]) -> np.ndarray:
    """Return the area-weighted centroid of tessellated face triangles.

    A plane's origin is arbitrary in STEP.  In particular, it is not the
    centre of a circular foot, so support coordinates must be derived from the
    actual face surface instead.
    """
    indices = np.asarray(cells, dtype=np.int64).reshape(-1, 4)[:, 1:]
    triangles = points[indices]
    areas = np.linalg.norm(
        np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]), axis=1,
    ) / 2.0
    valid = areas > 0
    total_area = float(areas[valid].sum())
    if total_area <= 0:
        return points.mean(axis=0)
    return np.average(triangles[valid].mean(axis=1), axis=0, weights=areas[valid])


def _face_triangles(face) -> tuple[np.ndarray, np.ndarray] | None:
    location = TopLoc_Location()
    triangulation = BRep_Tool.Triangulation_s(face, location)
    if triangulation is None or triangulation.NbTriangles() == 0:
        return None
    transformation = location.Transformation()
    points = np.empty((triangulation.NbNodes(), 3), dtype=float)
    for node_index in range(1, triangulation.NbNodes() + 1):
        point = triangulation.Node(node_index).Transformed(transformation)
        points[node_index - 1] = (point.X(), point.Y(), point.Z())
    cells = np.empty((triangulation.NbTriangles(), 4), dtype=np.int64)
    cells[:, 0] = 3
    reversed_face = face.Orientation() == TopAbs_REVERSED
    for triangle_index in range(1, triangulation.NbTriangles() + 1):
        first, second, third = triangulation.Triangle(triangle_index).Get()
        if reversed_face:
            second, third = third, second
        cells[triangle_index - 1, 1:] = (first - 1, second - 1, third - 1)
    return points, cells


def _shape_diagonal(shape) -> float:
    """Determine model scale without trusting unbounded helper geometry."""
    box = Bnd_Box()
    BRepBndLib.Add_s(shape, box)
    if not box.IsVoid():
        minimum_corner = box.CornerMin()
        maximum_corner = box.CornerMax()
        diagonal = float(np.linalg.norm((
            maximum_corner.X() - minimum_corner.X(),
            maximum_corner.Y() - minimum_corner.Y(),
            maximum_corner.Z() - minimum_corner.Z(),
        )))
        if math.isfinite(diagonal) and 1e-9 < diagonal < 1e12:
            return diagonal
    minimum = np.full(3, np.inf)
    maximum = np.full(3, -np.inf)
    explorer = TopExp_Explorer(shape, TopAbs_VERTEX)
    cast_vertex = getattr(TopoDS, "Vertex_s", None) or TopoDS.Vertex
    while explorer.More():
        vertex = cast_vertex(explorer.Current())
        point = BRep_Tool.Pnt_s(vertex).Transformed(vertex.Location().Transformation())
        coordinates = np.array((point.X(), point.Y(), point.Z()), dtype=float)
        minimum = np.minimum(minimum, coordinates)
        maximum = np.maximum(maximum, coordinates)
        explorer.Next()
    diagonal = float(np.linalg.norm(maximum - minimum))
    if not math.isfinite(diagonal) or diagonal <= 1e-9:
        raise ValueError("Не удалось определить габарит STEP-модели.")
    return diagonal


def _tessellation_parameters(diagonal: float, source_size: int) -> tuple[float, float]:
    """Choose a lighter but still face-selectable mesh for large assemblies."""
    relative_deflection = 1e-4
    angular_deflection = 12.0
    if source_size >= VERY_LARGE_STEP_BYTES:
        relative_deflection, angular_deflection = 5e-4, 20.0
    elif source_size >= LARGE_STEP_BYTES:
        relative_deflection, angular_deflection = 2.5e-4, 16.0
    return max(diagonal * relative_deflection, 1e-9), math.radians(angular_deflection)


def load_step_model(filename: str | Path, progress=None, diagnostics=None) -> ImportedStepModel:
    """Read a STEP file once and retain a mapping between triangles and B-Rep faces."""
    source_path = Path(filename).expanduser().resolve()
    if source_path.suffix.lower() not in {".step", ".stp"}:
        raise ValueError("Выберите STEP-модель с расширением .step или .stp.")
    if not source_path.is_file():
        raise ValueError(f"Файл не найден: {source_path}")
    original_stat = source_path.stat()
    if progress:
        progress(2, "Проверяем кэш модели…")
    cached = _load_cached_model(source_path)
    if cached is not None:
        if diagnostics:
            diagnostics("vtk-cache-load")
        if progress:
            progress(100, "Модель загружена из кэша.")
        return cached
    if progress:
        progress(5, "Читаем STEP-файл…")
    if diagnostics:
        diagnostics("step-read-start")
    reader = STEPControl_Reader()
    if reader.ReadFile(str(source_path)) != IFSelect_RetDone:
        raise ValueError(f"OpenCascade не смог прочитать STEP-файл: {source_path}")
    omitted_faces = 0
    if source_path.stat().st_size >= VERY_LARGE_STEP_BYTES:
        if progress:
            progress(6, "Проверяем сложные грани STEP…")
        from palletlab.importers.step_fast import omit_expensive_faces
        try:
            omitted_faces = omit_expensive_faces(reader)
        except Exception as error:
            # The entity graph may already be modified. Discard it completely
            # before falling back to the normal STEP reader.
            if diagnostics:
                diagnostics("step-fast-fallback", error=str(error))
            reader = STEPControl_Reader()
            if reader.ReadFile(str(source_path)) != IFSelect_RetDone:
                raise ValueError(f"OpenCascade не смог повторно прочитать STEP-файл: {source_path}") from error
        if diagnostics:
            diagnostics("step-complex-faces-omitted", faceDefinitions=omitted_faces)
    if diagnostics:
        diagnostics("step-file-read-complete")
        diagnostics("step-transfer-start")
    if progress:
        progress(7, "Преобразуем геометрию STEP… \n Для сложных моделей это может занять время.")
    reader.TransferRoots()
    if diagnostics:
        diagnostics("step-transfer-complete")
    shape = reader.OneShape()
    if shape.IsNull():
        raise ValueError("STEP-файл прочитан, но не содержит геометрии.")
    if progress:
        progress(10, "Подготавливаем геометрию…")
    if diagnostics:
        diagnostics("step-read-complete")
    # Select tessellation tolerances according to model and file size.
    deflection, angular_deflection = _tessellation_parameters(
        _shape_diagonal(shape), source_path.stat().st_size,
    )
    BRepMesh_IncrementalMesh(shape, deflection, False, angular_deflection, True).Perform()
    if diagnostics:
        diagnostics("occt-tessellation-complete")
    counter = TopExp_Explorer(shape, TopAbs_FACE)
    face_count = 0
    while counter.More():
        face_count += 1
        counter.Next()
    faces: list[StepFace] = []
    point_blocks: list[np.ndarray] = []
    cell_blocks: list[np.ndarray] = []
    face_index_blocks: list[np.ndarray] = []
    point_offset = 0
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    cast_face = getattr(TopoDS, "Face_s", None) or TopoDS.Face
    index = 0
    processed = 0
    retried_faces = 0
    recovered_faces = 0
    if progress:
        progress(10, f"Преобразуем грани: 0/{face_count:,}")
    if diagnostics:
        diagnostics("face-conversion-progress", processed=0, total=face_count)
    while explorer.More():
        face = cast_face(explorer.Current())
        triangles = _face_triangles(face)
        if triangles is None:
            # A coarse assembly mesh can miss small faces. Retry just this face
            # with a finer absolute deflection before omitting it from the view.
            retried_faces += 1
            try:
                BRepTools.Clean_s(face)
                BRepMesh_IncrementalMesh(
                    face, min(deflection * 0.1, 0.1), False, min(angular_deflection, 0.2), False,
                ).Perform()
                triangles = _face_triangles(face)
            except Exception as error:
                if diagnostics:
                    diagnostics("face-remesh-failed", faceIndex=processed, error=str(error))
            if triangles is not None:
                recovered_faces += 1
        if triangles is not None:
            face_points, face_cells = triangles
            point, normal = _planar_face_geometry(face)
            if point is not None:
                # Keep a point on the plane, but make it the real face centre
                # rather than the arbitrary OpenCascade plane origin.
                point = _surface_centroid(face_points, face_cells)
            faces.append(StepFace(index, point, normal))
            point_blocks.append(face_points)
            translated_cells = face_cells.copy()
            translated_cells[:, 1:] += point_offset
            cell_blocks.append(translated_cells)
            face_index_blocks.append(np.full(len(face_cells), index, dtype=np.int32))
            point_offset += len(face_points)
            index += 1
        explorer.Next()
        processed += 1
        if progress and (processed % max(1, face_count // 100) == 0 or processed == face_count):
            progress(10 + round(85 * processed / max(1, face_count)), f"Преобразуем грани: {processed:,}/{face_count:,}")
            if diagnostics:
                diagnostics("face-conversion-progress", processed=processed, total=face_count)
    if diagnostics:
        diagnostics("face-conversion-complete")
        diagnostics(
            "face-triangles-collected",
            faceCount=len(faces),
            missingFaceCount=face_count - len(faces),
            retriedFaceCount=retried_faces,
            recoveredFaceCount=recovered_faces,
            triangleCount=sum(len(block) for block in face_index_blocks),
        )
    if not faces:
        raise ValueError("В STEP-модели не найдено отображаемых граней.")
    if progress:
        progress(93, "Подготавливаем геометрию…")
    mesh = pv.PolyData(np.vstack(point_blocks), np.concatenate(cell_blocks).reshape(-1))
    mesh.cell_data["step_face_index"] = np.concatenate(face_index_blocks)
    mesh.compute_normals(cell_normals=False, point_normals=True, inplace=True)
    if diagnostics:
        diagnostics("vtk-mesh-built", triangleCount=mesh.n_cells, vertexCount=mesh.n_points)
    if progress:
        progress(93, "Выделяем рёбра деталей…")
    edges = mesh.extract_feature_edges(
        feature_angle=30, boundary_edges=True, non_manifold_edges=True,
        feature_edges=True, manifold_edges=False,
    )
    if diagnostics:
        diagnostics("feature-edges-extracted", edgeCellCount=edges.n_cells)
    diagonal = float(np.linalg.norm((mesh.bounds[1] - mesh.bounds[0], mesh.bounds[3] - mesh.bounds[2], mesh.bounds[5] - mesh.bounds[4])))
    missing_faces = face_count - len(faces)
    model = ImportedStepModel(mesh, edges, tuple(faces), max(diagonal * 1e-6, 1e-9), source_path,
                              missing_face_count=missing_faces, omitted_face_definitions=omitted_faces)
    final_stat = source_path.stat()
    if (original_stat.st_size, original_stat.st_mtime_ns) != (final_stat.st_size, final_stat.st_mtime_ns):
        raise ValueError("STEP-файл изменился во время импорта. Повторите загрузку модели.")
    if progress:
        progress(96, "Сохраняем кэш модели…")
    _save_cached_model(model)
    if diagnostics:
        diagnostics("vtk-cache-written", missingFaceCount=missing_faces)
    if progress:
        progress(100, "Подготавливаем модель…")
    return model


def coplanar_supports(model: ImportedStepModel, reference_index: int) -> tuple[StepFace, ...]:
    """Find planar B-Rep faces in the selected support plane, in any orientation."""
    reference = model.faces[reference_index]
    if reference.point is None or reference.normal is None:
        raise ValueError("Выберите плоскую нижнюю грань опоры.")
    return tuple(
        candidate for candidate in model.faces
        if candidate.point is not None and candidate.normal is not None
        and abs(float(np.dot(candidate.normal, reference.normal))) >= PARALLEL_COSINE
        and abs(float(np.dot(candidate.point - reference.point, reference.normal))) <= model.plane_tolerance
    )


def _support_frame(model: ImportedStepModel, reference_index: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Build a stable pallet frame from the selected lower support plane.

    STEP assemblies are often exported with an arbitrary global orientation.
    The face normal nearest the machine centre becomes local +Z, while a
    projected global axis provides repeatable local X/Y directions.
    """
    reference = model.faces[reference_index]
    if reference.point is None or reference.normal is None:
        raise ValueError("Выберите плоскую нижнюю грань опоры.")
    origin = reference.point
    normal = reference.normal / np.linalg.norm(reference.normal)
    centre = np.array(((model.mesh.bounds[0] + model.mesh.bounds[1]) / 2,
                       (model.mesh.bounds[2] + model.mesh.bounds[3]) / 2,
                       (model.mesh.bounds[4] + model.mesh.bounds[5]) / 2))
    # A lower face's CAD orientation is not dependable.  Always point local
    # +Z into the assembly, so the pallet is built below the machine.
    if float(np.dot(centre - origin, normal)) < 0:
        normal *= -1.0
    world_axes = np.eye(3)
    anchor = world_axes[int(np.argmin(np.abs(world_axes @ normal)))]
    x_axis = anchor - np.dot(anchor, normal) * normal
    x_axis /= np.linalg.norm(x_axis)
    y_axis = np.cross(normal, x_axis)
    return origin, x_axis, y_axis, normal


def support_axis_coordinate(model: ImportedStepModel, reference_index: int, point: np.ndarray, axis: int) -> float:
    """Project a model point into the selected support plane's X or Y axis."""
    origin, x_axis, y_axis, _normal = _support_frame(model, reference_index)
    return float(np.dot(point - origin, x_axis if axis == 0 else y_axis))


def _support_frame_mesh(source: pv.PolyData, frame: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]) -> pv.PolyData:
    """Copy display geometry into the selected support plane's local frame."""
    origin, x_axis, y_axis, z_axis = frame
    transformed = source.copy(deep=True)
    relative = transformed.points - origin
    transformed.points = np.column_stack((relative @ x_axis, relative @ y_axis, relative @ z_axis))
    return transformed


def _coalesced_beam_positions(
    values: list[float], tolerance: float, beam_width: float,
    extents: list[tuple[float, float]] | None = None,
) -> tuple[float, ...]:
    """Maximise covered support faces, then favour evenly distributed beams.

    Candidates remain centred on actual support coordinates.  Projected face
    intervals determine contact; absent mesh data, only a support centre can
    establish contact.  Dynamic programming counts each face once, even if
    a broad face overlaps several non-intersecting beams.
    """
    if not values:
        return ()
    candidates = sorted(set(values))
    intervals = extents if extents is not None else [(value, value) for value in values]
    contact_epsilon = min(tolerance, 1e-7)
    coverage = [sum(1 << i for i, (low, high) in enumerate(intervals)
                    if low < center + beam_width / 2 - contact_epsilon
                    and high > center - beam_width / 2 + contact_epsilon)
                for center in candidates]
    # For interval-shaped projections a face covered by two selected beams
    # also covers every candidate between them, so the previous mask suffices.
    best: list[tuple[int, float, tuple[float, ...]]] = []
    for i, center in enumerate(candidates):
        current = (coverage[i].bit_count(), -(center - candidates[0]) ** 2, (center,))
        for j in range(i):
            if center - candidates[j] < beam_width - 1e-7:
                continue
            previous = best[j]
            choice = (previous[0] + (coverage[i] & ~coverage[j]).bit_count(),
                      previous[1] - (center - candidates[j]) ** 2, (*previous[2], center))
            if choice[:2] > current[:2]:
                current = choice
        best.append(current)
    winner = max(best, key=lambda item: (item[0], item[1] - (candidates[-1] - item[2][-1]) ** 2,
                                         tuple(-value for value in item[2])))
    return winner[2]


def pallet_inputs_from_supports(
    model: ImportedStepModel,
    supports: tuple[StepFace, ...],
    *,
    length_beam_height: float,
    length_beam_width: float,
    width_beam_height: float,
    width_beam_width: float,
    length_margin_start: float,
    length_margin_end: float,
    width_margin_start: float,
    width_margin_end: float,
    round_pallet_size: bool,
    rounding_step: int,
    reference_support_index: int | None = None,
    pallet_height: float | None = None,
    return_placement_matrix: bool = False,
) -> tuple[DirectionInput, DirectionInput, pv.PolyData, pv.PolyData] | tuple[DirectionInput, DirectionInput, np.ndarray]:
    """Create editable pallet inputs and place the machine on its support plane.

    Each unique support X/Y coordinate receives a cross/longitudinal beam; edge
    beams remain present in the existing pallet model.  The pallet encloses the
    complete imported machine with a small fixed safety margin.
    """
    if not supports:
        raise ValueError("Не найдены грани опор в выбранной плоскости.")
    reference = next((face for face in supports if face.index == reference_support_index), supports[0])
    if reference.point is None:
        raise ValueError("У выбранной опоры нет координаты точки.")
    frame = _support_frame(model, reference.index)
    origin, x_axis, y_axis, z_axis = frame
    relative_mesh_points = np.asarray(model.mesh.points) - origin
    local_mesh_points = np.column_stack((
        relative_mesh_points @ x_axis,
        relative_mesh_points @ y_axis,
        relative_mesh_points @ z_axis,
    ))
    local_points = {
        face.index: np.array((
            support_axis_coordinate(model, reference.index, face.point, 0),
            support_axis_coordinate(model, reference.index, face.point, 1),
            float(np.dot(face.point - frame[0], frame[3])),
        ))
        for face in supports if face.point is not None
    }
    xmin, ymin, _zmin = local_mesh_points.min(axis=0)
    xmax, ymax, _zmax = local_mesh_points.max(axis=0)
    machine_length, machine_width = xmax - xmin, ymax - ymin
    if machine_length <= 0 or machine_width <= 0:
        raise ValueError("STEP-модель не имеет конечных габаритов в плоскости поддона.")
    tolerance = max(model.plane_tolerance, 1e-6)
    margin_x_start = max(length_margin_start, 2 * length_beam_width)
    margin_x_end = max(length_margin_end, 2 * length_beam_width)
    margin_y_start = max(width_margin_start, 2 * width_beam_width)
    margin_y_end = max(width_margin_end, 2 * width_beam_width)
    def face_extents(axis: np.ndarray) -> list[tuple[float, float]]:
        face_ids = model.mesh.cell_data.get("step_face_index")
        bounds = []
        for face in supports:
            if face.index not in local_points:
                continue
            indices = np.flatnonzero(face_ids == face.index) if face_ids is not None else ()
            points = model.mesh.extract_cells(indices).points if len(indices) else ()
            if len(points):
                projected = (np.asarray(points) - origin) @ axis
                bounds.append((float(projected.min()), float(projected.max())))
            else:
                coordinate = float(np.dot(face.point - origin, axis))
                bounds.append((coordinate, coordinate))
        return bounds

    support_x = _coalesced_beam_positions(
        [float(local_points[face.index][0]) for face in supports if face.index in local_points],
        tolerance, length_beam_width, face_extents(x_axis),
    )
    support_y = _coalesced_beam_positions(
        [float(local_points[face.index][1]) for face in supports if face.index in local_points],
        tolerance, width_beam_width, face_extents(y_axis),
    )
    if not support_x or not support_y:
        raise ValueError("Не удалось определить координаты опор.")

    def measured_positions(
        positions: tuple[float, ...], origin: float, size: float,
    ) -> tuple[tuple[float, ...], float, float]:
        relative = tuple(value - positions[0] for value in positions)
        default_start = float(math.floor(positions[0] - origin + 0.5))
        default_end = float(math.floor(origin + size - positions[-1] + 0.5))
        return relative, default_start, default_end

    x_relative, x_first, x_last = measured_positions(
        support_x, xmin, machine_length,
    )
    y_relative, y_first, y_last = measured_positions(
        support_y, ymin, machine_width,
    )

    def direction(
        relative_positions: tuple[float, ...], first_distance: float, last_distance: float,
        beam_height: float, beam_width: float, margin_start: float, margin_end: float,
    ) -> DirectionInput:
        positions = tuple(margin_start + first_distance + value for value in relative_positions)
        return DirectionInput(
            beam_height=beam_height,
            beam_width=beam_width,
            support_distances=tuple(right - left for left, right in zip(relative_positions, relative_positions[1:])),
            first_edge_to_support=first_distance,
            last_support_to_edge=last_distance,
            margin_start=margin_start,
            margin_end=margin_end,
            round_pallet_size=round_pallet_size,
            rounding_step=rounding_step,
            support_positions=positions,
        )

    length_input = direction(
        x_relative, x_first, x_last, length_beam_height, length_beam_width, margin_x_start, margin_x_end
    )
    width_input = direction(
        y_relative, y_first, y_last, width_beam_height, width_beam_width, margin_y_start, margin_y_end
    )
    # A regular two-layer pallet uses the sum of both beam heights.  Callers
    # building a custom layer stack may supply its actual bearing height.
    bearing_height = pallet_height if pallet_height is not None else length_beam_height + width_beam_height
    if bearing_height <= 0:
        raise ValueError("Высота поддона должна быть больше нуля.")

    # The pallet calculator uses its outer corner as (0, 0).  Anchor the
    # selected support grid to those calculated beam centres directly.  This
    # keeps the CAD model and pallet in one coordinate system even when the
    # source model contains fractional coordinates.
    x_translation = margin_x_start + x_first - support_x[0]
    y_translation = margin_y_start + y_first - support_y[0]
    placement_matrix = np.array((
        (x_axis[0], x_axis[1], x_axis[2], -float(np.dot(origin, x_axis)) + x_translation),
        (y_axis[0], y_axis[1], y_axis[2], -float(np.dot(origin, y_axis)) + y_translation),
        (z_axis[0], z_axis[1], z_axis[2], -float(np.dot(origin, z_axis)) + bearing_height),
        (0.0, 0.0, 0.0, 1.0),
    ), dtype=float)
    if return_placement_matrix:
        return length_input, width_input, placement_matrix

    def place(source: pv.PolyData) -> pv.PolyData:
        transformed = source.copy(deep=True)
        points = np.asarray(source.points)
        transformed.points = points @ placement_matrix[:3, :3].T + placement_matrix[:3, 3]
        return transformed
    return (
        length_input,
        width_input,
        place(model.mesh),
        place(model.edges),
    )
