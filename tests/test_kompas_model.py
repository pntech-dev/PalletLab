from __future__ import annotations

import sys
from types import SimpleNamespace

import numpy as np
import pytest
from palletlab.importers.kompas_model import load_kompas_model


def test_direct_import_caches_and_invalidates_changed_component(tmp_path, monkeypatch):
    root_path, child_path = tmp_path / 'model.a3d', tmp_path / 'part.m3d'
    root_path.write_bytes(b'assembly')
    child_path.write_bytes(b'part')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    reads = []
    mesh_reads = []
    visibility = {'different': False}

    class Collection:
        def __init__(self, values): self.values = values
        @property
        def Count(self): return len(self.values)
        def Item(self, index): return self.values[index]

    face = SimpleNamespace(Hidden=False, BaseSurface3DType=2, Tessellation=object())
    class Feature:
        def __init__(self, part): self.part = part
        def ModelObjects(self, _kind):
            reads.append(self.part.FileName)
            if self.part.Detail and self.part.Reference == 2 and visibility['different']:
                return (SimpleNamespace(Hidden=True),)
            return (face,) if self.part.Detail else ()

    class Tessellation:
        def __init__(self, _obj): pass
        def GetFacetPoints(self):
            mesh_reads.append(1)
            return True, (0, 0, 0, 10, 0, 0, 0, 10, 0), (0, 1, 2), (0, 0, 1) * 3

    matrix = np.eye(4)
    matrix[3, 0] = 100
    child = SimpleNamespace(FileName=str(child_path), Hidden=False, LoadState=0, IsLocal=False,
                            Detail=True, InheritVisible=True, Reference=1, Parts=Collection([]),
                            Placement=SimpleNamespace(GetMatrix3D=lambda: matrix.reshape(-1)))
    second_matrix = np.eye(4)
    second_matrix[3, 0] = 200
    second_child = SimpleNamespace(FileName=str(child_path), Hidden=False, LoadState=0, IsLocal=False,
                                   Detail=True, InheritVisible=True, Reference=2, Parts=Collection([]),
                                   Placement=SimpleNamespace(GetMatrix3D=lambda: second_matrix.reshape(-1)))
    root = SimpleNamespace(FileName=str(root_path), IsLocal=False, Detail=False, Parts=Collection([child, second_child]),
                           GetSimilarInstances=lambda _part: (child, second_child))
    closed = []
    doc = SimpleNamespace(TopPart=root, Changed=False, Close=lambda option: closed.append(option))
    documents = Collection([])
    documents.Open = lambda *_args: doc
    def document_interface(value):
        assert value is not None, "Empty COM slots must not be cast to IKompasDocument"
        return value
    api = SimpleNamespace(IApplication=lambda value: value, IKompasDocument=document_interface,
                          IKompasDocument3D=lambda value: value, IPart7=lambda value: value,
                          IFeature7=Feature, IFace=lambda value: value, ITessellation7=Tessellation)
    client = SimpleNamespace(Dispatch=lambda _name: SimpleNamespace(Documents=documents),
                             gencache=SimpleNamespace(EnsureModule=lambda *_args: api))
    monkeypatch.setitem(sys.modules, 'pythoncom', SimpleNamespace(CoInitialize=lambda: None, CoUninitialize=lambda: None))
    monkeypatch.setitem(sys.modules, 'win32com.client', client)

    model = load_kompas_model(root_path)
    assert np.allclose(model.mesh.bounds, (100, 210, 0, 10, 0, 0))
    assert len(model.faces) == 2
    assert np.allclose(model.faces[0].normal, (0, 0, 1))
    assert len(reads) == 3
    assert len(mesh_reads) == 1
    documents.values.append(None)
    stages = []
    load_kompas_model(root_path, diagnostics=lambda stage: stages.append(stage))
    assert stages == ['kompas-cache-hit']
    assert len(reads) == 3
    assert len(mesh_reads) == 1
    child_path.write_bytes(b'changed part')
    load_kompas_model(root_path)
    assert len(reads) == 6
    assert len(mesh_reads) == 2
    assert closed == [0, 0, 0]
    visibility['different'] = True
    child_path.write_bytes(b'changed again')
    model = load_kompas_model(root_path)
    assert len(model.faces) == 1
    assert len(mesh_reads) == 3
    child.LoadState = 2
    with pytest.raises(RuntimeError, match='загружен не полностью'):
        load_kompas_model(root_path)
    child.LoadState = 0
    doc.Changed = True
    doc.PathName = str(root_path)
    documents.values.append(doc)
    with pytest.raises(RuntimeError, match='несохранённые документы'):
        load_kompas_model(root_path)
    assert closed == [0, 0, 0, 0, 0]


def test_items_handles_automation_single_value():
    from palletlab.importers.kompas_model import _items

    item = object()
    assert _items(item) == (item,)
    assert _items(None) == ()


def test_missing_face_indices_are_rebuilt_before_import():
    from palletlab.importers.kompas_model import _face_mesh

    class Tessellation:
        calls = 0
        def GetFacetPoints(self):
            self.calls += 1
            if self.calls == 1:
                return True, (0, 0, 0), None, None
            return True, (0, 0, 0, 1, 0, 0, 0, 1, 0), (0, 1, 2), (0, 0, 1) * 3
        def RebuildTessellation(self): return True

    tessellation = Tessellation()
    points, triangles, normals = _face_mesh(tessellation)
    assert tessellation.calls == 2
    assert points.shape == (3, 3)
    assert triangles.tolist() == [[0, 1, 2]]
    assert normals.shape == (3, 3)


def test_unavailable_face_mesh_is_reported_as_missing():
    from palletlab.importers.kompas_model import _face_mesh

    tessellation = SimpleNamespace(GetFacetPoints=lambda: (True, None, None, None),
                                   RebuildTessellation=lambda: False)
    assert _face_mesh(tessellation) is None
