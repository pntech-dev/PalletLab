from __future__ import annotations

import numpy as np
import pytest
import pyvista as pv

from palletlab.importers.solidworks_model import (
    _check_component_document, _check_open_document, _component_visibility, _interconnect_source, _is_empty_interconnect_container,
    _lightweight_display_geometry, _open_document_paths, _tessellate_face, _transform,
)
from palletlab.importers.step_import_worker import _import_error_message
from palletlab.importers.step_model import (
    ImportedStepModel, StepFace, _save_cached_model, load_cached_step_model, missing_native_dependencies,
    native_cache_configuration,
)


def test_solidworks_transform_uses_row_vectors_and_metres():
    rotation, translation = _transform((0, 0, -1, 0, 1, 0, 1, 0, 0, -0.025, 0.07, 0.025, 1, 0, 0, 0))
    assert np.allclose(np.array([1., 0, 0]) @ rotation + translation, [-0.025, 0.07, -0.975])


def test_solidworks_dirty_flag_only_blocks_previously_open_document():
    from types import SimpleNamespace

    doc = SimpleNamespace(GetSaveFlag=lambda: True)
    _check_open_document(doc, opened_here=True)
    with pytest.raises(RuntimeError, match="Сохраните её или закройте"):
        _check_open_document(doc, opened_here=False)


def test_solidworks_lightweight_components_are_not_mistaken_for_suppressed():
    from types import SimpleNamespace

    def component(state, hidden=False):
        return SimpleNamespace(GetSuppression2=lambda: state, IsHidden=lambda consider: hidden or consider)

    assert _component_visibility(component(1)) == (True, True)
    assert _component_visibility(component(4)) == (True, True)
    assert _component_visibility(component(2)) == (True, False)
    assert _component_visibility(component(0)) == (False, False)
    assert _component_visibility(component(1, hidden=True)) == (False, True)
    with pytest.raises(RuntimeError, match="неизвестное состояние"):
        _component_visibility(component(5))


def test_lightweight_display_mesh_is_used_only_with_valid_triangles():
    from types import SimpleNamespace

    component = SimpleNamespace(GetSuppression2=lambda: 1,
                                GetTessTriangles=lambda _: (0, 0, 0, 1, 0, 0, 0, 1, 0))
    assert _lightweight_display_geometry(component).shape == (3, 3)
    component.GetSuppression2 = lambda: 2
    assert _lightweight_display_geometry(component) is None


def test_solidworks_component_dirty_flag_checks_preexisting_documents_only(tmp_path):
    from types import SimpleNamespace

    existing = str(tmp_path / "existing.SLDASM")
    loaded = str(tmp_path / "loaded.SLDASM")
    doc = SimpleNamespace(GetPathName=lambda: existing, GetSaveFlag=lambda: True)
    app = SimpleNamespace(GetDocuments=lambda: (doc,))
    paths, titles = _open_document_paths(app)
    _check_component_document(doc, loaded, paths, titles)
    with pytest.raises(RuntimeError, match="Сохраните его или закройте"):
        _check_component_document(doc, existing, paths, titles)


def test_solidworks_unsaved_unnamed_component_is_not_ignored():
    from types import SimpleNamespace

    doc = SimpleNamespace(GetPathName=lambda: "", GetTitle=lambda: "Part1", GetSaveFlag=lambda: True)
    paths, titles = _open_document_paths(SimpleNamespace(GetDocuments=lambda: (doc,)))
    with pytest.raises(RuntimeError, match="несохранённые изменения"):
        _check_component_document(doc, "", paths, titles)


def test_solidworks_rpc_error_is_explained_without_hiding_other_errors():
    from types import SimpleNamespace

    error = SimpleNamespace(hresult=-2147023170)
    assert "Связь с SolidWorks прервалась" in _import_error_message(error, "assembly.sldasm")
    assert _import_error_message(ValueError("bad geometry"), "assembly.sldasm") == "bad geometry"


def test_interconnect_source_follows_parent_link(tmp_path):
    from types import SimpleNamespace

    source = tmp_path / "equipment.step"
    source.write_bytes(b"step")
    parent = SimpleNamespace(GetImportedPath=lambda: str(source), GetParent=lambda: None)
    child = SimpleNamespace(GetImportedPath=lambda: "", GetParent=lambda: parent)
    assert _interconnect_source(child) == source


def test_interconnect_source_preserves_missing_file_path(tmp_path):
    from types import SimpleNamespace

    component = SimpleNamespace(GetImportedPath=lambda: str(tmp_path / "missing.step"), GetParent=lambda: None)
    assert _interconnect_source(component) == tmp_path / "missing.step"


def test_interconnect_source_rejects_relative_path():
    from types import SimpleNamespace

    component = SimpleNamespace(GetImportedPath=lambda: "part.stp", GetParent=lambda: None)
    with pytest.raises(RuntimeError, match="некорректный путь"):
        _interconnect_source(component)


def test_only_empty_interconnect_freeparts_container_can_be_skipped(tmp_path):
    name = str(tmp_path / "IC~~" / "eBom-FreeParts.stp.SLDPRT")
    assert _is_empty_interconnect_container(name, [])
    assert _is_empty_interconnect_container(str(tmp_path / "IC~~" / "eBom-FreeParts_1.stp.SLDPRT"), [])
    assert not _is_empty_interconnect_container(name, [object()])
    assert not _is_empty_interconnect_container(str(tmp_path / "part.SLDPRT"), [])


def test_missing_display_mesh_is_tessellated_per_face():
    from types import SimpleNamespace

    class Tessellation:
        NeedFaceFacetMap = False
        def Tessellate(self): return True
        def GetFaceFacets(self, _face): return [8]
        def GetFacetFins(self, _facet): return [0, 1, 2]
        def GetFinVertices(self, fin): return (fin, (fin + 1) % 3)
        def GetVertexPoint(self, vertex): return [(0, 0, 0), (1, 0, 0), (0, 1, 0)][vertex]

    tessellation = Tessellation()
    body = SimpleNamespace(GetTessellation=lambda _: tessellation)
    pythoncom = SimpleNamespace(VT_ARRAY=0x2000, VT_DISPATCH=9)
    client = SimpleNamespace(VARIANT=lambda _type, value: value)
    vertices = _tessellate_face(body, object(), pythoncom, client)
    assert tessellation.NeedFaceFacetMap
    assert np.array_equal(vertices, [[0, 0, 0], [1, 0, 0], [0, 1, 0]])


def test_missing_face_tessellation_retries_with_entire_body():
    from types import SimpleNamespace

    class Tessellation:
        NeedFaceFacetMap = False
        def __init__(self, whole): self.whole = whole
        def Tessellate(self): return True
        def GetFaceFacets(self, _face): return [8] if self.whole else []
        def GetFacetFins(self, _facet): return [0, 1, 2]
        def GetFinVertices(self, fin): return (fin, 0)
        def GetVertexPoint(self, vertex): return [(0, 0, 0), (1, 0, 0), (0, 1, 0)][vertex]

    body = SimpleNamespace(GetTessellation=lambda selection: Tessellation(not selection))
    pythoncom = SimpleNamespace(VT_ARRAY=0x2000, VT_DISPATCH=9)
    client = SimpleNamespace(VARIANT=lambda _type, value: value)
    assert len(_tessellate_face(body, object(), pythoncom, client)) == 3


def test_native_cache_is_invalidated_by_changed_component(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    source = tmp_path / "assembly.SLDASM"
    component = tmp_path / "part.SLDPRT"
    source.write_bytes(b"assembly")
    component.write_bytes(b"part")
    mesh = pv.PolyData(np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]]), [3, 0, 1, 2])
    mesh.cell_data["step_face_index"] = np.array([0], dtype=np.int32)
    edges = mesh.extract_feature_edges()
    stat = component.stat()
    model = ImportedStepModel(mesh, edges, (StepFace(0, np.zeros(3), np.array([0., 0., 1.])),), 1e-6,
                              source, ((str(component), stat.st_size, stat.st_mtime_ns),), "Default")
    _save_cached_model(model)
    assert load_cached_step_model(source) is not None
    assert native_cache_configuration(source) == "Default"
    component.write_bytes(b"modified")
    assert load_cached_step_model(source) is None
    assert native_cache_configuration(source) is None


def test_native_cache_reuse_checks_open_components_and_configuration(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from palletlab.importers import solidworks_model as sm

    source = tmp_path / "assembly.SLDASM"
    component = tmp_path / "part.SLDPRT"
    source.write_bytes(b"assembly")
    component.write_bytes(b"part")
    stat = component.stat()
    model = SimpleNamespace(configuration="Default", dependencies=((str(component), stat.st_size, stat.st_mtime_ns),))
    monkeypatch.setattr(sm, "native_cache_configuration", lambda _path: "Default")
    monkeypatch.setattr(sm, "load_cached_step_model", lambda _path: model)
    doc = SimpleNamespace(ConfigurationManager=SimpleNamespace(ActiveConfiguration=SimpleNamespace(Name="Default")))
    opened_component = SimpleNamespace(GetSaveFlag=lambda: False)
    app = SimpleNamespace(GetOpenDocumentByName=lambda _path: opened_component)
    paths = {str(component).casefold()}
    assert sm._cached_model_for_open_document(source, app, doc, paths, set()) is model
    opened_component.GetSaveFlag = lambda: True
    assert sm._cached_model_for_open_document(source, app, doc, paths, set()) is None
    opened_component.GetSaveFlag = lambda: False
    doc.ConfigurationManager.ActiveConfiguration.Name = "Other"
    assert sm._cached_model_for_open_document(source, app, doc, paths, set()) is None
    doc.ConfigurationManager.ActiveConfiguration.Name = "Default"
    assert sm._cached_model_for_open_document(source, app, doc, paths, {"virtual"}) is None
    component.write_bytes(b"modified")
    assert sm._cached_model_for_open_document(source, app, doc, paths, set()) is None


def test_native_cache_without_visibility_fix_is_invalid(tmp_path, monkeypatch):
    import palletlab.importers.step_model as step_model

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    source = tmp_path / "assembly.SLDASM"
    source.write_bytes(b"assembly")
    mesh = pv.PolyData(np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]]), [3, 0, 1, 2])
    mesh.cell_data["step_face_index"] = np.array([0], dtype=np.int32)
    stat = source.stat()
    model = ImportedStepModel(mesh, mesh.extract_feature_edges(), (StepFace(0, None, None),), 1e-6,
                              source, ((str(source), stat.st_size, stat.st_mtime_ns),), "Default")
    _save_cached_model(model)
    cache = step_model._cache_path(source)
    with np.load(cache, allow_pickle=False) as data:
        legacy = {key: data[key] for key in data.files if key != "native_geometry_version"}
    np.savez(cache, **legacy)
    assert load_cached_step_model(source) is None
    assert native_cache_configuration(source) is None


def test_native_cache_tracks_absent_interconnect_source_until_it_appears(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    source = tmp_path / "assembly.SLDASM"
    missing = tmp_path / "linked.step"
    source.write_bytes(b"assembly")
    mesh = pv.PolyData(np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]]), [3, 0, 1, 2])
    mesh.cell_data["step_face_index"] = np.array([0], dtype=np.int32)
    stat = source.stat()
    model = ImportedStepModel(mesh, mesh.extract_feature_edges(), (StepFace(0, None, None),), 1e-6,
                              source, ((str(source), stat.st_size, stat.st_mtime_ns), (str(missing), -1, -1)),
                              "Default")
    _save_cached_model(model)
    assert load_cached_step_model(source) is not None
    assert missing_native_dependencies(source) == (str(missing),)
    missing.write_bytes(b"restored")
    assert load_cached_step_model(source) is None
    assert native_cache_configuration(source) is None


def test_native_cache_preserves_visual_only_component_warning(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    source = tmp_path / "assembly.SLDASM"
    source.write_bytes(b"assembly")
    mesh = pv.PolyData(np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]]), [3, 0, 1, 2])
    mesh.cell_data["step_face_index"] = np.array([0], dtype=np.int32)
    stat = source.stat()
    model = ImportedStepModel(mesh, mesh.extract_feature_edges(), (StepFace(0, None, None),), 1e-6,
                              source, ((str(source), stat.st_size, stat.st_mtime_ns),), "Default", ("part.SLDPRT",))
    _save_cached_model(model)
    restored = load_cached_step_model(source)
    assert restored is not None
    assert restored.visual_only_components == ("part.SLDPRT",)
    assert restored.faces[0].normal is None
