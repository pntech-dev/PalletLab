"""Avoid excessive STEP healing for unusually complex unparameterized faces.

Only the in-memory STEP entity graph is changed. The original source remains
available for CAD export. Faces are removed only from non-empty shells.
"""

from __future__ import annotations

MIN_SURFACE_POLES = 1000
MIN_BOUNDARY_EDGES = 100


def omit_expensive_faces(reader) -> int:
    """Remove expensive face definitions from loaded STEP shells in memory.

    Conservatively retain faces with unsupported boundaries, any surface curves,
    or no remaining shell faces. Return the number of omitted definitions.
    """
    from OCP.StepGeom import StepGeom_BSplineSurface, StepGeom_SurfaceCurve
    from OCP.StepShape import StepShape_ConnectedFaceSet, StepShape_HArray1OfFace

    model = reader.StepModel()
    changes = []
    omitted = 0
    for index in range(1, model.NbEntities() + 1):
        shell = model.Value(index)
        if not isinstance(shell, StepShape_ConnectedFaceSet):
            continue
        kept = []
        dropped = 0
        for face_index in range(1, shell.NbCfsFaces() + 1):
            face = shell.CfsFacesValue(face_index)
            surface = face.FaceGeometry() if hasattr(face, "FaceGeometry") else None
            if not isinstance(surface, StepGeom_BSplineSurface):
                kept.append(face)
                continue
            if surface.NbControlPointsListI() * surface.NbControlPointsListJ() < MIN_SURFACE_POLES:
                kept.append(face)
                continue
            edge_count = 0
            unsupported = False
            has_surface_curve = False
            for bound_index in range(1, face.NbBounds() + 1):
                loop = face.BoundsValue(bound_index).Bound()
                if not hasattr(loop, "NbEdgeList"):
                    unsupported = True
                    break
                for edge_index in range(1, loop.NbEdgeList() + 1):
                    oriented = loop.EdgeListValue(edge_index)
                    edge = oriented.EdgeElement() if hasattr(oriented, "EdgeElement") else oriented
                    if not hasattr(edge, "EdgeGeometry"):
                        unsupported = True
                        break
                    edge_count += 1
                    curve = edge.EdgeGeometry()
                    if isinstance(curve, StepGeom_SurfaceCurve) and curve.NbAssociatedGeometry() > 0:
                        has_surface_curve = True
                        break
                if unsupported or has_surface_curve:
                    break
            if not unsupported and not has_surface_curve and edge_count >= MIN_BOUNDARY_EDGES:
                dropped += 1
            else:
                kept.append(face)
        if dropped and kept:
            faces = StepShape_HArray1OfFace(1, len(kept))
            for face_index, face in enumerate(kept, 1):
                faces.SetValue(face_index, face)
            changes.append((shell, faces))
            omitted += dropped

    for shell, faces in changes:
        shell.SetCfsFaces(faces)
    if changes and not reader.WS().ComputeGraph(True):
        raise RuntimeError("Не удалось подготовить структуру STEP для ускоренного импорта.")
    return omitted
