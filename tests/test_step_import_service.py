import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from palletlab.application.step_import_service import (
    StepImportService,
    _cached_web_asset,
    _asset_diagnostics,
    _model_bearing_height,
    _model_pallet_layers,
    _viewport_transform,
    _write_model_asset,
)
from palletlab.core.models import DirectionInput
from palletlab.core.project_state import ProjectState


def test_step_import_rejects_non_step_files_without_starting_a_worker(tmp_path):
    source = tmp_path / "model.txt"
    source.write_text("not a STEP file", encoding="utf-8")

    response = StepImportService().start(source)

    assert response == {
        "ok": False,
        "error": "Выберите модель STEP, SolidWorks или КОМПАС-3D.",
    }


def test_step_import_uses_existing_web_asset_without_starting_a_worker(tmp_path, monkeypatch):
    source = tmp_path / "model.step"
    source.write_text("STEP", encoding="utf-8")
    asset = tmp_path / "model.bin"
    asset.write_bytes(b"PLSTEP01")
    monkeypatch.setattr("palletlab.application.step_import_service._cached_web_asset", lambda _path: asset)
    monkeypatch.setattr("palletlab.importers.step_model.cached_face_counts", lambda _path: (3, 2))

    response = StepImportService().start(source)

    assert response["state"] == "completed"
    assert "3" in response["warnings"][0]
    assert "2" in response["warnings"][0]
    assert response["progress"] == 100
    assert response["label"] == "Модель загружена из кэша."


def test_native_web_asset_is_invalid_when_geometry_cache_is_newer(tmp_path, monkeypatch):
    import os
    from palletlab.application import step_import_service as service
    from palletlab.importers import step_model

    source = tmp_path / "assembly.SLDASM"
    source.write_bytes(b"assembly")
    geometry = tmp_path / "geometry.npz"
    geometry.write_bytes(b"geometry")
    asset = tmp_path / "asset.bin"
    header = json.dumps({"version": 1}).encode()
    asset.write_bytes(b"PLSTEP01" + len(header).to_bytes(4, "little") + header)
    monkeypatch.setattr(step_model, "native_cache_configuration", lambda _path: "Default")
    monkeypatch.setattr(step_model, "_cache_path", lambda _path: geometry)
    monkeypatch.setattr(service, "_web_asset_path", lambda _path: asset)
    os.utime(geometry, ns=(2_000_000_000, 2_000_000_000))
    os.utime(asset, ns=(1_000_000_000, 1_000_000_000))
    assert _cached_web_asset(source) is None
    os.utime(asset, ns=(3_000_000_000, 3_000_000_000))
    assert _cached_web_asset(source) == asset


def test_first_step_import_prepares_web_asset_in_worker(tmp_path, monkeypatch):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    import palletlab.importers.step_model as step_model

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    source = tmp_path / "model.step"
    writer = STEPControl_Writer()
    writer.Transfer(BRepPrimAPI_MakeBox(100, 80, 60).Shape(), STEPControl_AsIs)
    assert writer.Write(str(source)) == IFSelect_RetDone
    service = StepImportService()
    service._operations["operation"] = {"ok": True, "state": "running", "path": str(source)}
    service._run("operation", source)
    assert service.status("operation")["state"] == "completed", service.status("operation")
    assert _cached_web_asset(source) is not None
    worker_log = next((tmp_path / "PalletLab" / "logs").glob("*/*-step-*.log")).read_text(encoding="utf-8")
    assert '"faceCount": 6' in worker_log
    assert '"triangleCount":' in worker_log
    assert '"vertexCount":' in worker_log
    assert "operation=operation" in worker_log

    def fail_reload(_path):
        raise AssertionError("The main process must not reload the large STEP cache")

    monkeypatch.setattr(step_model, "load_cached_step_model", fail_reload)
    response = service.model_snapshot("operation")
    assert response["ok"], response
    assert Path(response["assetPath"]).is_file()


def test_step_import_status_and_cancel_reject_unknown_operation_ids():
    service = StepImportService()

    assert service.status("missing") == {
        "ok": False,
        "error": "Импорт STEP-модели не найден.",
    }
    assert service.cancel("missing") == {
        "ok": False,
        "error": "Импорт STEP-модели не найден.",
    }


def test_worker_warning_is_exposed_with_completed_import(tmp_path, monkeypatch):
    from io import StringIO
    from palletlab.importers.step_import_protocol import encode_message

    source = tmp_path / "assembly.sldasm"
    source.write_bytes(b"assembly")
    stdout = StringIO(encode_message("warning", message="missing linked file") + encode_message("done"))
    process = SimpleNamespace(stdout=stdout, stderr=StringIO(), wait=lambda: 0)
    monkeypatch.setattr("palletlab.application.step_import_service.subprocess.Popen", lambda *a, **k: process)
    service = StepImportService()
    service._operations["operation"] = {"ok": True, "state": "running", "path": str(source)}
    service._run("operation", source)
    assert service.status("operation")["state"] == "completed"
    assert service.status("operation")["warnings"] == ["missing linked file"]


def _support_placement_fixture(tmp_path, monkeypatch):
    from palletlab.application.service import ApplicationService
    source = tmp_path / "model.step"
    source.write_text("STEP", encoding="utf-8")
    project = ApplicationService().default_project()
    project["step_model"] = {
        "source": str(source), "transform": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1],
        "starts": [100, 100], "bearing_height": 210,
        "placement_matrix": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]],
    }
    face = SimpleNamespace(point=np.array([500., 500., 210.]), normal=np.array([0., 0., 1.]))
    model = SimpleNamespace(faces=[face], plane_tolerance=1e-6)
    monkeypatch.setattr("palletlab.importers.step_model.load_cached_step_model", lambda _path: model)
    service = StepImportService()
    service._operations["operation"] = {"ok": True, "state": "completed", "path": str(source)}
    return service, project, model


def test_add_under_support_places_beams_on_each_layer(tmp_path, monkeypatch):
    service, project, _model = _support_placement_fixture(tmp_path, monkeypatch)
    layers = [layer["id"] for layer in project["pallet"]["layers"]]
    response = service.add_beams_under_support("operation", project, 0, layers)
    assert response["ok"], response
    beams = response["snapshot"]["pallet"]["beams"]
    for layer in project["pallet"]["layers"]:
        axis = 0 if layer["axis"] == "length" else 1
        assert any(beam["layerId"] == layer["id"] and abs(beam["center"][axis] - 500) < 1e-6 for beam in beams)
    restored = response["snapshot"]["project"]
    from palletlab.application.service import ApplicationService
    application = ApplicationService()
    path = tmp_path / "saved.palletlab.json"
    assert application.save(restored, str(path))["ok"]
    loaded = application.load(str(path))
    assert loaded["ok"]
    assert application.calculate(loaded["project"])["ok"]


def test_add_under_support_honours_active_layer_and_changed_margins(tmp_path, monkeypatch):
    service, project, _model = _support_placement_fixture(tmp_path, monkeypatch)
    project["pallet"]["pallet_margins"] = [150, 100, 100, 100]
    response = service.add_beams_under_support("operation", project, 0, ["length"])
    assert response["ok"], response
    beams = response["snapshot"]["pallet"]["beams"]
    assert any(beam["layerId"] == "length" and abs(beam["center"][0] - 550) < 1e-6 for beam in beams)
    assert not any(beam["layerId"] == "layer-1" and abs(beam["center"][0] - 550) < 1e-6 for beam in beams)


def test_add_under_support_uses_rotated_step_placement(tmp_path, monkeypatch):
    service, project, model = _support_placement_fixture(tmp_path, monkeypatch)
    project["step_model"]["placement_matrix"] = [[0, -1, 0, 1000], [1, 0, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
    model.faces[0].point = np.array([600., 300., 210.])
    result = service.add_beams_under_support("operation", project, 0, ["length", "width"])
    assert result["ok"], result
    beams = result["snapshot"]["pallet"]["beams"]
    assert any(beam["layerId"] == "length" and abs(beam["center"][0] - 700) < 1e-6 for beam in beams)
    assert any(beam["layerId"] == "width" and abs(beam["center"][1] - 600) < 1e-6 for beam in beams)


def test_add_under_support_rejects_unavailable_or_occupied_layer_without_partial_change(tmp_path, monkeypatch):
    service, project, model = _support_placement_fixture(tmp_path, monkeypatch)
    original = deepcopy(project)
    for field in ("locked_layer_ids", "hidden_layer_ids"):
        project["view"][field] = ["width"]
        result = service.add_beams_under_support("operation", project, 0, ["length", "width"])
        assert not result["ok"] and "недоступен" in result["error"]
        project["view"][field] = []
    model.faces[0].point[1] = 390
    result = service.add_beams_under_support("operation", project, 0, ["length", "width"])
    assert not result["ok"] and "места" in result["error"]
    assert project == original


def test_add_under_support_keeps_existing_centered_beam_and_fills_other_layers(tmp_path, monkeypatch):
    service, project, model = _support_placement_fixture(tmp_path, monkeypatch)
    model.faces[0].point = np.array([223., 500., 210.])
    response = service.add_beams_under_support("operation", project, 0, ["length", "width", "layer-1"])
    assert response["ok"], response
    assert response["alreadyCoveredLayers"] == ["length", "layer-1"]
    assert response["addedLayers"] == ["width"]
    beams = response["snapshot"]["pallet"]["beams"]
    assert sum(beam["layerId"] == "length" and abs(beam["center"][0] - 223) < 1e-5 for beam in beams) == 1
    assert any(beam["layerId"] == "width" and abs(beam["center"][1] - 500) < 1e-5 for beam in beams)


def test_add_under_support_reports_when_every_selected_layer_already_has_a_beam(tmp_path, monkeypatch):
    service, project, model = _support_placement_fixture(tmp_path, monkeypatch)
    model.faces[0].point = np.array([223., 377., 210.])
    response = service.add_beams_under_support("operation", project, 0, ["length", "width"])
    assert not response["ok"] and "уже находятся" in response["error"]


@pytest.mark.parametrize("height", [160.0, 260.0])
def test_add_under_support_accepts_support_at_a_different_height(tmp_path, monkeypatch, height):
    service, project, model = _support_placement_fixture(tmp_path, monkeypatch)
    model.faces[0].point[2] = height
    result = service.add_beams_under_support("operation", project, 0, ["length", "width"])
    assert result["ok"], result
    beams = result["snapshot"]["pallet"]["beams"]
    assert any(beam["layerId"] == "length" and abs(beam["center"][0] - 500) < 1e-6 for beam in beams)
    assert any(beam["layerId"] == "width" and abs(beam["center"][1] - 500) < 1e-6 for beam in beams)


def test_add_under_support_rejects_nonparallel_face(tmp_path, monkeypatch):
    service, project, model = _support_placement_fixture(tmp_path, monkeypatch)
    model.faces[0].normal = np.array([1., 0., 0.])
    result = service.add_beams_under_support("operation", project, 0, ["length"])
    assert not result["ok"] and "параллельную" in result["error"]


def test_add_under_support_rejects_changed_source_model(tmp_path, monkeypatch):
    service, project, _model = _support_placement_fixture(tmp_path, monkeypatch)
    source = Path(project["step_model"]["source"])
    stat = source.stat()
    service._operations["operation"].update(sourceSize=stat.st_size, sourceModifiedNs=stat.st_mtime_ns)
    source.write_text("Changed STEP model", encoding="utf-8")
    result = service.add_beams_under_support("operation", project, 0, ["length"])
    assert not result["ok"] and "изменилась" in result["error"]


def test_step_face_progress_is_separate_from_unmeasurable_stages():
    service = StepImportService()
    service._operations["operation"] = {"ok": True, "state": "running"}

    service._update("operation", progress=10, label="Преобразуем грани")
    service._set_phase("operation", "faces", 0)
    assert service.status("operation")["phaseProgress"] == 0
    service._set_phase("operation", "faces", 100)
    assert service.status("operation")["phaseProgress"] == 100
    service._set_phase("operation", "indeterminate")
    status = service.status("operation")
    assert status["phase"] == "indeterminate"
    assert status["phaseProgress"] is None
    assert status["progress"] == 10

    service.cancel("operation")
    service._set_phase("operation", "faces", 20)
    assert service.status("operation")["phase"] == "indeterminate"


def test_step_asset_keeps_triangle_to_cad_face_mapping(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    class Mesh:
        faces = [3, 0, 1, 2]
        points = [(0, 0, 0), (100, 0, 0), (0, 200, 300)]
        cell_data = {"step_face_index": [7]}
        bounds = (0, 100, 0, 200, 0, 300)

    class Face:
        index = 7
        point = object()
        normal = object()

    class Edges:
        lines = [3, 0, 1, 2]
        points = [(0, 0, 0), (100, 0, 0), (0, 200, 300)]

    class Model:
        mesh, edges, faces = Mesh(), Edges(), (Face(),)
        source_path = tmp_path / "model.step"

    Model.source_path.write_text("STEP", encoding="utf-8")
    monkeypatch.setattr("palletlab.importers.step_model._cache_path", lambda _path: Model.source_path)
    asset = _write_model_asset(Model())
    raw = Path(asset["path"]).read_bytes()
    header_length = int.from_bytes(raw[8:12], "little")
    header = json.loads(raw[12:12 + header_length])
    data_start = 12 + header_length + ((4 - (header_length % 4)) % 4)

    def values(name, dtype):
        item = header["buffers"][name]
        return np.frombuffer(raw, dtype=dtype, count=item["byteLength"] // 4, offset=data_start + item["offset"]).tolist()

    assert raw[:8] == b"PLSTEP01"
    assert values("positions", "<f4") == [
        0.0, 0.0, 0.0, 100.0, 0.0, 0.0, 0.0, 200.0, 300.0,
    ]
    assert values("indices", "<u4") == [0, 1, 2]
    assert values("triangleFaceIds", "<i4") == [7]
    assert values("selectableFaceIds", "<i4") == [7]
    assert values("edgePoints", "<f4") == [
        0.0, 0.0, 0.0, 100.0, 0.0, 0.0, 0.0, 200.0, 300.0,
    ]
    assert values("edgeCells", "<u4") == [3, 0, 1, 2]
    assert header["bounds"] == [0.0, 100.0, 0.0, 200.0, 0.0, 300.0]
    metrics = _asset_diagnostics(Path(asset["path"]))
    assert metrics["triangleCount"] == 1
    assert metrics["vertexCount"] == 3
    assert metrics["selectableFaceCount"] == 1
    assert _cached_web_asset(Model.source_path) == Path(asset["path"])


def test_step_pallet_layers_keep_every_machine_support_on_one_bearing_plane():
    length = DirectionInput(70, 50, (1000,), 200, 200, 100, 100)
    width = DirectionInput(70, 50, (500,), 200, 200, 100, 100)

    layers, sections = _model_pallet_layers(length, width)

    assert [layer.layer_id for layer in layers] == ["length", "width", "layer-1"]
    assert [layer.axis for layer in layers] == ["length", "width", "length"]
    assert sections == {}


def test_build_step_pallet_returns_the_raw_cad_placement_matrix(monkeypatch):
    from types import SimpleNamespace

    import palletlab.application.snapshots as snapshots
    import palletlab.importers.step_model as step_model
    import palletlab.application.service as service_module
    import palletlab.application.step_import_service as import_service_module

    state = ProjectState(
        length_input=DirectionInput(70, 50, (1000,), 200, 200, 100, 100),
        width_input=DirectionInput(70, 50, (500,), 200, 200, 100, 100),
    )
    placement = np.eye(4)
    placement[:3, 3] = (10, 20, 30)

    class Controller:
        def calculate_layers(self, _layers, show_error):
            assert show_error is False
            return SimpleNamespace(beams_3d=())

    service = StepImportService()
    service.status = lambda _operation_id: {"ok": True, "state": "completed", "path": "cached"}
    monkeypatch.setattr(import_service_module, "project_from_dict", lambda _project: state)
    monkeypatch.setattr(import_service_module, "geometry_footprint", lambda *_args: {})
    monkeypatch.setattr(import_service_module, "_model_pallet_layers", lambda *_args: ([], {}))
    monkeypatch.setattr(import_service_module, "_model_bearing_height", lambda _result: 210)
    monkeypatch.setattr(import_service_module, "write_step_performance", lambda *_args: None)
    monkeypatch.setattr(snapshots, "project_snapshot", lambda _state: {"project": "snapshot"})
    monkeypatch.setattr(step_model, "load_cached_step_model", lambda _path: SimpleNamespace(mesh=None, edges=None))
    monkeypatch.setattr(step_model, "coplanar_supports", lambda _model, _face: [object()])
    monkeypatch.setattr(
        step_model,
        "pallet_inputs_from_supports",
        lambda *_args, **_kwargs: (
            state.length_input,
            state.width_input,
            placement.copy(),
        ),
    )
    monkeypatch.setattr(
        service_module.ApplicationService,
        "_controller_for",
        staticmethod(lambda _state: (Controller(), [])),
    )

    response = service.build_pallet("operation", {}, 0)

    assert response["ok"] is True
    assert response["placementMatrix"] == placement.tolist()


def test_model_bearing_height_rejects_an_uneven_support_layer():
    class Beam:
        def __init__(self, z, height):
            self.layer_id = "layer-1"
            self.z = z
            self.size_z = height

    class Result:
        beams_3d = (Beam(175, 70), Beam(152.5, 25))

    with np.testing.assert_raises_regex(Exception, "разной высоте"):
        _model_bearing_height(Result())


def test_model_bearing_height_uses_the_calculated_top_of_support_beams():
    class Beam:
        layer_id = "layer-1"
        z = 175
        size_z = 70

    class Result:
        beams_3d = (Beam(), Beam())

    assert _model_bearing_height(Result()) == 210


def test_viewport_transform_preserves_the_existing_xzy_axis_mapping():
    placement = np.eye(4)
    placement[:3, 3] = (10, 20, 30)

    transform = _viewport_transform(placement)

    assert transform[12:] == [0.01, 0.03, 0.02, 1.0]
