"""Tests for conservative filtering of STEP entity graphs."""

from OCP import StepGeom, StepShape

from palletlab.importers.step_fast import omit_expensive_faces


def test_omit_only_expensive_unparameterized_faces(monkeypatch):
    class Surface:
        def NbControlPointsListI(self): return 40
        def NbControlPointsListJ(self): return 30

    class SurfaceCurve:
        def NbAssociatedGeometry(self): return 1

    class Edge:
        def __init__(self, curve): self.curve = curve
        def EdgeGeometry(self): return self.curve

    class Oriented:
        def __init__(self, curve): self.edge = Edge(curve)
        def EdgeElement(self): return self.edge

    class Loop:
        def __init__(self, curve): self.curve = curve
        def NbEdgeList(self): return 120
        def EdgeListValue(self, _index): return Oriented(self.curve)

    class Bound:
        def __init__(self, curve): self.loop = Loop(curve)
        def Bound(self): return self.loop

    class Face:
        def __init__(self, curve): self.curve = curve
        def FaceGeometry(self): return Surface()
        def NbBounds(self): return 1
        def BoundsValue(self, _index): return Bound(self.curve)

    class Shell:
        def __init__(self, faces): self.faces = faces
        def NbCfsFaces(self): return len(self.faces)
        def CfsFacesValue(self, index): return self.faces[index - 1]
        def SetCfsFaces(self, array): self.faces = array.values

    class Array:
        def __init__(self, _lower, upper): self.values = [None] * upper
        def SetValue(self, index, face): self.values[index - 1] = face

    class Model:
        def __init__(self, shells): self.shells = shells
        def NbEntities(self): return len(self.shells)
        def Value(self, index): return self.shells[index - 1]

    class Session:
        calls = 0
        def ComputeGraph(self, force):
            assert force
            self.calls += 1
            return True

    class Reader:
        def __init__(self, shells): self.model, self.session = Model(shells), Session()
        def StepModel(self): return self.model
        def WS(self): return self.session

    monkeypatch.setattr(StepGeom, "StepGeom_BSplineSurface", Surface)
    monkeypatch.setattr(StepGeom, "StepGeom_SurfaceCurve", SurfaceCurve)
    monkeypatch.setattr(StepShape, "StepShape_ConnectedFaceSet", Shell)
    monkeypatch.setattr(StepShape, "StepShape_HArray1OfFace", Array)
    slow = Face(None)
    usable = Face(SurfaceCurve())
    shell = Shell([slow, usable])
    only_slow = Shell([slow])
    reader = Reader([shell, only_slow])

    assert omit_expensive_faces(reader) == 1
    assert shell.faces == [usable]
    assert only_slow.faces == [slow]  # Never empty an entire shell.
    assert reader.session.calls == 1
