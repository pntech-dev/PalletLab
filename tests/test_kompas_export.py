from __future__ import annotations

from pathlib import Path

import pytest

from palletlab.core.calculator import build_pallet, calculate_direction
from palletlab.core.models import Beam3D, DirectionInput
from palletlab.core.materials import get_material
from types import SimpleNamespace

from palletlab.exporters.kompas import (
    _add_assembly_specification,
    _add_assembly_technical_requirements,
    _add_part_technical_requirements,
    _assembly_requirement_text_chunks,
    _apply_material,
    _apply_wood_appearance,
    _create_beam,
    _create_drawing,
    _dimensions_from_model_name,
    _drawing_scale,
    _export,
    _placement,
    create_output_directory,
)
from palletlab.exporters.drawings import SpecificationRow
from palletlab.exporters.naming import beam_display_name


def _result():
    length = DirectionInput(70, 50, (1000,), 100, 100, 100, 100)
    width = DirectionInput(80, 60, (800,), 100, 100, 100, 100)
    return build_pallet(calculate_direction(length), calculate_direction(width))


def test_kompas_export_directory_is_created_inside_chosen_parent_without_overwrite(tmp_path):
    first = create_output_directory(tmp_path, _result())
    second = create_output_directory(tmp_path, _result())

    assert first.parent == tmp_path
    assert first.is_dir()
    assert first.name.startswith("Поддон_")
    assert first.name.endswith("_КОМПАС")
    assert second.name == f"{first.name}_2"


def test_beam_names_use_russian_part_type_and_real_dimensions():
    assert beam_display_name(4500, 50, 70) == "Брус 70x50 L=4500"
    assert beam_display_name(4500, 100, 25) == "Доска 25x100 L=4500"


def test_export_uses_russian_names_for_kompas_part_and_assembly_files(tmp_path, monkeypatch):
    from palletlab.exporters import kompas

    direction = DirectionInput(70, 50, (1000,), 100, 100, 100, 100)
    square_pallet = build_pallet(calculate_direction(direction), calculate_direction(direction))
    created_parts = []
    created_assemblies = []

    def create_beam(_kompas, _constants, _material, length, width, height, name, filename):
        created_parts.append((name, filename, length, width, height))
        filename.touch()

    def create_assembly(_kompas, _constants, _result, _parts, filename):
        created_assemblies.append(filename)
        filename.touch()

    monkeypatch.setattr(kompas, "_create_beam", create_beam)
    monkeypatch.setattr(kompas, "_create_assembly", create_assembly)
    api = {
        "Dispatch": lambda _name: SimpleNamespace(Visible=False),
        "constants3d": object(),
    }

    _export(api, square_pallet, tmp_path, get_material("pine"))

    assert created_parts
    for name, filename, length, width, height in created_parts:
        assert name == beam_display_name(length, width, height)
        filename_base = name.replace(" ", "_")
        assert filename.stem == filename_base or filename.stem.startswith(f"{filename_base}_")
        assert " " not in filename.name
        assert filename.stem.startswith(("Брус_", "Доска_"))
        assert _dimensions_from_model_name(filename) == [length, width, height]
    assert len({filename for _name, filename, *_dimensions in created_parts}) == len(created_parts)
    assert created_assemblies[0].name.startswith("Поддон_")
    assert " " not in created_assemblies[0].name


def test_kompas_packaging_uses_the_separate_directory(tmp_path, monkeypatch):
    from palletlab.exporters import kompas

    pallet = tmp_path / "Поддон"
    package = tmp_path / "УЧ-Поддон"
    pallet.mkdir()
    package.mkdir()
    paths = []
    monkeypatch.setattr(kompas, "_create_beam", lambda *_: None)
    monkeypatch.setattr(kompas, "_create_assembly", lambda *_: None)
    monkeypatch.setattr(kompas, "_write_drawing_metadata", lambda *_: None)
    monkeypatch.setattr(kompas, "_create_export_assembly", lambda *args: paths.append((args[2], args[5])))
    api = {"Dispatch": lambda _: SimpleNamespace(Visible=False), "constants3d": object()}
    _export(api, _result(), pallet, get_material("pine"), True, tmp_path / "model.step", ((1,),), package)
    assert paths[0][0].parent == pallet
    assert paths[0][1] == package / "УЧ-Поддон.a3d"


def test_kompas_export_can_create_parts_without_an_assembly(tmp_path, monkeypatch):
    from palletlab.exporters import kompas

    created_parts = []
    created_assemblies = []
    monkeypatch.setattr(kompas, "_create_beam", lambda *_args: created_parts.append(True))
    monkeypatch.setattr(kompas, "_create_assembly", lambda *_args: created_assemblies.append(True))
    monkeypatch.setattr(kompas, "_write_drawing_metadata", lambda *_args: pytest.fail("unexpected assembly metadata"))
    api = {
        "Dispatch": lambda _name: SimpleNamespace(Visible=False),
        "constants3d": object(),
    }

    output = kompas._export(api, _result(), tmp_path, get_material("pine"), include_assembly=False)

    assert output == tmp_path
    assert created_parts
    assert not created_assemblies


def test_create_beam_sets_the_actual_kompas_part_name_before_saving(tmp_path, monkeypatch):
    class _Sketch2D:
        def ksLineSeg(self, *_args):
            return True

    class _SketchDefinition:
        def SetPlane(self, _plane):
            pass

        def BeginEdit(self):
            return _Sketch2D()

        def EndEdit(self):
            pass

    class _ExtrusionDefinition:
        def SetSketch(self, _sketch):
            pass

        def ExtrusionParam(self):
            return SimpleNamespace()

    class _Entity:
        def __init__(self, definition=None):
            self.definition = definition

        def GetDefinition(self):
            return self.definition

        def Create(self):
            return True

    class _Part:
        name = "Деталь"

        def __init__(self):
            self.updated = 0

        def NewEntity(self, entity_type):
            return _Entity(_SketchDefinition() if entity_type == "sketch" else _ExtrusionDefinition())

        def GetDefaultEntity(self, _entity_type):
            return object()

        def Update(self):
            self.updated += 1
            return True

    class _Document:
        def __init__(self):
            self.part = _Part()
            self.saved_filename = None

        def Create(self, *_args):
            return True

        def GetPart(self, _part_type):
            return self.part

        def SaveAs(self, filename):
            self.saved_filename = filename
            return True

    document = _Document()
    kompas = SimpleNamespace(Document3D=document)
    constants = SimpleNamespace(
        pTop_Part="root",
        o3d_sketch="sketch",
        o3d_planeXOY="plane",
        o3d_baseExtrusion="extrusion",
        dtNormal="normal",
    )
    monkeypatch.setattr("palletlab.exporters.kompas._apply_material", lambda *_args: None)
    monkeypatch.setattr("palletlab.exporters.kompas._apply_wood_appearance", lambda *_args: None)
    filename = tmp_path / "Брус_70x50_L=4500.m3d"

    _create_beam(kompas, constants, get_material("pine"), 4500, 50, 70, "Брус 70x50 L=4500", filename)

    assert document.part.name == "Брус 70x50 L=4500"
    assert document.part.updated == 1
    assert document.saved_filename == str(filename)


def test_drawing_uses_specification_saved_with_export(tmp_path, monkeypatch):
    import json
    from palletlab.exporters import kompas
    from palletlab.exporters.drawings import DrawingScope

    (tmp_path / "Pallet.a3d").touch()
    (tmp_path / "Модель_экспорта.a3d").touch()
    (tmp_path / ".palletlab-drawing.json").write_text(json.dumps({"specification": [
        {"position": 1, "name": "Stored part", "dimensions": "1 × 2 × 3", "quantity": 42},
    ]}), encoding="utf-8")
    captured = []
    pythoncom = SimpleNamespace(CoInitialize=lambda: None, CoUninitialize=lambda: None)
    monkeypatch.setattr(kompas, "_load_kompas_api", lambda: {
        "pythoncom": pythoncom, "Dispatch": lambda _name: SimpleNamespace(Visible=False), "constants": object(),
    })
    monkeypatch.setattr(kompas, "_create_drawing", lambda *args, **kwargs: captured.append((args, kwargs)))

    kompas.create_drawings(tmp_path, DrawingScope.ASSEMBLY_ONLY, None, _result())

    assert captured[0][0][2] == tmp_path / "Pallet.a3d"
    assert captured[0][0][3].parent.name == "Чертежи"
    assert captured[0][1]["specification_rows"][0].name == "Stored part"
    assert captured[0][1]["specification_rows"][0].quantity == 42


def test_packaging_drawing_targets_explicit_assembly_and_specification(tmp_path, monkeypatch):
    from palletlab.exporters import kompas
    from palletlab.exporters.drawings import DrawingScope, SpecificationRow

    assembly = tmp_path / "Модель_экспорта.a3d"
    assembly.touch()
    captured = []
    pythoncom = SimpleNamespace(CoInitialize=lambda: None, CoUninitialize=lambda: None)
    monkeypatch.setattr(kompas, "_load_kompas_api", lambda: {
        "pythoncom": pythoncom, "Dispatch": lambda _name: SimpleNamespace(Visible=False), "constants": object(),
    })
    monkeypatch.setattr(kompas, "_create_drawing", lambda *args, **kwargs: captured.append((args, kwargs)))
    rows = (SpecificationRow(1, "Поддон", "1200×800×210", 1, "Поддон"),)

    kompas.create_drawings(
        tmp_path, DrawingScope.ASSEMBLY_ONLY, model_path=assembly, specification_rows=rows,
    )

    assert captured[0][0][2] == assembly
    assert captured[0][1]["specification_rows"] == rows


def test_export_assembly_inserts_pallet_assembly_and_transformed_step_model(tmp_path):
    from palletlab.exporters.kompas import _create_export_assembly

    result = _result()
    parts = {}
    for index, beam in enumerate(result.beams_3d):
        key = (beam.orientation, beam.size_x, beam.size_y, beam.size_z)
        if key not in parts:
            parts[key] = tmp_path / f"beam_{index}.m3d"
            parts[key].touch()
    step_model = tmp_path / "equipment.step"
    step_model.write_text("step", encoding="utf-8")
    components = []
    imported_files = []

    class _Placement:
        def SetOrigin(self, *origin):
            self.origin = origin
            return True

        def SetAxes(self, *axes):
            self.axes = axes
            return True

    class _ImportParameters:
        def Init(self):
            self.initialized = True

        def SetObjectsOptions(self, _option, _enabled):
            return True

    class _Part:
        def __init__(self):
            self.placement = _Placement()

        def Create(self, *args):
            self.create_arguments = args
            return True

        def AdditionFormatParam(self):
            return _ImportParameters()

        def LoadFromAdditionFormat(self, filename, parameters):
            imported_files.append((Path(filename), parameters.format))
            return True

        def RebuildDocument(self):
            pass

        def GetPart(self, _kind):
            return self

        def BodyCollection(self):
            return SimpleNamespace(GetCount=lambda: 1)

        def SaveAs(self, filename):
            Path(filename).touch()
            return True

        def GetPlacement(self):
            return self.placement

        def UpdatePlacement(self):
            return True

    class _Assembly:
        def Create(self, *_args):
            return True

        def GetPart(self, _part_kind):
            if _part_kind == -1:
                return SimpleNamespace(name="", Update=lambda: True,
                    GetGabarit=lambda *_args: (True, 0., 0., 0., 1000., 800., 600.))
            return _Part()

        def SetPartFromFile(self, filename, part, _keep):
            components.append((Path(filename), part))
            return True

        def RebuildDocument(self):
            pass

        def SaveAs(self, filename):
            Path(filename).touch()
            return True

        def ZoomPrevNextOrAll(self, _value):
            pass

    class _Kompas:
        def __init__(self):
            self.import_part = _Part()
            self.documents = [self.import_part, _Assembly()]

        @property
        def Document3D(self):
            return self.documents.pop(0)

    placement = (
        (0.0, -1.0, 0.0, 100.0),
        (1.0, 0.0, 0.0, 200.0),
        (0.0, 0.0, 1.0, 300.0),
        (0.0, 0.0, 0.0, 1.0),
    )
    filename = tmp_path / "Модель_экспорта.a3d"
    pallet = tmp_path / "Поддон.a3d"
    pallet.touch()
    kompas = _Kompas()
    _create_export_assembly(
        kompas,
        SimpleNamespace(pNew_Part=1, pTop_Part=-1),
        pallet,
        step_model,
        placement,
        filename,
    )

    native_model = tmp_path / "Модель_экспорта" / "equipment.m3d"
    assert imported_files == [(tmp_path / "Модель_экспорта" / "equipment.step", -3)]
    assert kompas.import_part.create_arguments == (False, True)
    assert components[0][0] == pallet
    assert components[0][1].placement.origin == (0.0, 0.0, 0.0)
    assert components[-1][0] == native_model
    assert len(components) == 2
    assert components[-1][1].placement.origin == (100.0, 200.0, 300.0)
    assert components[-1][1].placement.axes == (0.0, 1.0, 0.0, -1.0, 0.0, 0.0)
    assert (tmp_path / "Модель_экспорта" / "equipment.step").is_file()
    assert native_model.is_file()
    assert filename.is_file()


@pytest.mark.parametrize("extension", [".m3d", ".a3d"])
def test_native_equipment_is_inserted_by_reference_without_copy_or_conversion(tmp_path, monkeypatch, extension):
    import palletlab.exporters.kompas as kompas_module

    source = tmp_path / f"equipment{extension}"
    source.write_bytes(b"native model")
    pallet = tmp_path / "pallet.a3d"
    pallet.touch()
    output = tmp_path / "export" / "package.a3d"
    output.parent.mkdir()
    inserted = []
    monkeypatch.setattr(kompas_module, "_insert_component_at", lambda *args: inserted.append(args[2:]))
    monkeypatch.setattr(kompas_module, "_import_step_model", lambda *_args: pytest.fail("unexpected STEP conversion"))
    root = SimpleNamespace(name="", Update=lambda: True,
                           GetGabarit=lambda *_args: (True, 0., 0., 0., 1000., 800., 600.))
    assembly = SimpleNamespace(Create=lambda *_args: True, RebuildDocument=lambda: None,
                               GetPart=lambda _kind: root, SaveAs=lambda _path: True,
                               ZoomPrevNextOrAll=lambda _arg: None)
    kompas = SimpleNamespace(Document3D=assembly)
    matrix = ((0., -1., 0., 100.), (1., 0., 0., 200.), (0., 0., 1., 300.), (0., 0., 0., 1.))

    kompas_module._create_export_assembly(kompas, SimpleNamespace(pTop_Part=-1), pallet, source, matrix, output)

    assert inserted[0][0] == pallet
    assert inserted[1] == (source.resolve(), (100., 200., 300.), (0., 1., 0., -1., 0., 0.))
    assert source.read_bytes() == b"native model"
    assert not (output.parent / "Модель_экспорта").exists()


def test_parts_only_drawing_scope_excludes_assembly(tmp_path, monkeypatch):
    from palletlab.exporters import kompas
    from palletlab.exporters.drawings import DrawingScope

    part = tmp_path / "Part.m3d"
    assembly = tmp_path / "Pallet.a3d"
    part.touch()
    assembly.touch()
    captured = []
    pythoncom = SimpleNamespace(CoInitialize=lambda: None, CoUninitialize=lambda: None)
    monkeypatch.setattr(kompas, "_load_kompas_api", lambda: {
        "pythoncom": pythoncom, "Dispatch": lambda _name: SimpleNamespace(Visible=False), "constants": object(),
    })
    monkeypatch.setattr(kompas, "_create_drawing", lambda _app, _constants, model, *_args, **_kwargs: captured.append(model))

    kompas.create_drawings(tmp_path, DrawingScope.PARTS_ONLY)

    assert captured == [part]


def test_legacy_specification_finds_actual_part_names_by_dimensions(tmp_path):
    import json
    from palletlab.exporters.kompas import _stored_specification_rows

    (tmp_path / "Beam_1_4200x50x70.m3d").touch()
    (tmp_path / "Beam_2_1950x50x70.m3d").touch()
    (tmp_path / ".palletlab-drawing.json").write_text(json.dumps({"specification": [
        {"position": 1, "name": "Брус", "dimensions": "1950×50×70", "quantity": 14},
        {"position": 2, "name": "Брус", "dimensions": "4200×50×70", "quantity": 5},
    ]}), encoding="utf-8")

    rows = _stored_specification_rows(tmp_path)

    assert [row.designation for row in rows] == ["Beam_2_1950x50x70", "Beam_1_4200x50x70"]


def test_exported_specification_records_actual_part_and_quantity(tmp_path):
    from palletlab.exporters.kompas import _stored_specification_rows, _write_drawing_metadata

    beam = Beam3D(0, 0, 0, 4200, 50, 70, "length")
    key = ("length", 4200, 50, 70)
    _write_drawing_metadata(tmp_path, _result(), {key: tmp_path / "Beam_7_4200x50x70.m3d"}, {key: [beam, beam]})
    rows = _stored_specification_rows(tmp_path)

    assert [(row.name, row.designation, row.dimensions, row.quantity) for row in rows] == [
        ("Брус 70x50 L=4200", "Beam_7_4200x50x70", "", 2),
    ]


def test_drawing_dimensions_parse_russian_part_and_assembly_filenames():
    assert _dimensions_from_model_name(Path("Брус_70x50_L=4500.m3d")) == [4500.0, 50.0, 70.0]
    assert _dimensions_from_model_name(Path("Доска_25x100_L=4500_2.m3d")) == [4500.0, 100.0, 25.0]
    assert _dimensions_from_model_name(Path("Поддон_4500x1500.a3d")) == [4500.0, 1500.0]


def test_kompas_placements_share_the_pallet_origin():
    lengthwise = Beam3D(1500, 2000, 105, 3000, 50, 70, "length")
    widthwise = Beam3D(1500, 2000, 35, 50, 3000, 70, "width")

    assert _placement(lengthwise) == (0.0, 1975.0, 70.0, False)
    assert _placement(widthwise) == (1525.0, 0.0, 0.0, True)


def test_kompas_material_is_assigned_to_the_part_in_grams_per_cm3():
    class _Part:
        def __init__(self):
            self.calls = []

        def SetMaterial(self, name, density):
            self.calls.append(("material", name, density))
            return True

        def Update(self):
            self.calls.append(("update",))

    part = _Part()
    _apply_material(part, get_material("pine"))

    assert part.calls == [("material", "Сосна", 0.5), ("update",)]


def test_kompas_beam_gets_a_light_wood_appearance_when_supported():
    class _Part:
        def __init__(self):
            self.calls = []

        def SetAdvancedColor(self, *args):
            self.calls.append(("colour", args))

        def Update(self):
            self.calls.append(("update",))

    part = _Part()
    _apply_wood_appearance(part)

    assert part.useColor == 0
    assert part.calls == [("colour", (0x70ADDE, 0.35, 0.80, 0.15, 0.10, 1.0, 0.0)), ("update",)]


def test_kompas_drawing_uses_api5_methods_for_a_standard_sheet(tmp_path):
    class _SheetParameters:
        def __init__(self):
            self.initialized = False

        def Init(self):
            self.initialized = True

    class _LayoutParameters:
        def __init__(self):
            self.initialized = False
            self.sheet = _SheetParameters()

        def Init(self):
            self.initialized = True

        def GetSheetParam(self):
            return self.sheet

    class _Parameters:
        def __init__(self):
            self.initialized = False
            self.layout = _LayoutParameters()

        def Init(self):
            self.initialized = True

        def GetLayoutParam(self):
            return self.layout

        def GetViewParam(self):
            return self

    class _Document:
        def __init__(self):
            self.calls = []

        def ksCreateDocument(self, parameters):
            self.calls.append(("create", parameters))
            return True

        def ksCreateSheetStandartViews(self, parameters, view_type, x, y):
            self.calls.append(("views", parameters, view_type, x, y))
            return True

        def ksRebuildDocument(self):
            self.calls.append(("rebuild",))
            return True

        def ksOpenView(self, number):
            self.calls.append(("open-view", number))
            return True

        def ksSaveDocument(self, filename):
            self.calls.append(("save", filename))
            return True

    class _Kompas:
        def __init__(self):
            self.Document2D = _Document()
            self.document_parameters = _Parameters()
            self.view_parameters = _Parameters()

        def GetParamStruct(self, parameter_type):
            return self.document_parameters if parameter_type == "document" else self.view_parameters

    kompas = _Kompas()
    constants = SimpleNamespace(
        ko_DocumentParam="document",
        ko_AssociationViewParam="association-view",
        lt_DocSheetStandart=1,
    )
    model = tmp_path / "Pallet.a3d"
    output = tmp_path / "Pallet.cdw"

    _create_drawing(kompas, constants, model, output, None)

    assert kompas.document_parameters.initialized
    assert kompas.document_parameters.type == 1
    assert kompas.document_parameters.layout.initialized
    assert kompas.document_parameters.layout.sheet.initialized
    assert kompas.document_parameters.layout.sheet.format == 3
    assert kompas.document_parameters.layout.sheet.multiply == 1
    assert kompas.document_parameters.layout.sheet.direct == 1
    assert kompas.view_parameters.initialized
    assert kompas.view_parameters.fileName == str(model)
    assert kompas.view_parameters.projectionName == "#Слева"
    assert kompas.view_parameters.projBodies == 1
    assert kompas.view_parameters.projSurfaces == 1
    assert kompas.view_parameters.projectionLink == 1
    assert kompas.view_parameters.x == 75.0
    assert kompas.view_parameters.y == 245.0
    assert kompas.view_parameters.scale_ == 1 / 4
    assert kompas.Document2D.calls == [
        ("create", kompas.document_parameters),
        ("views", kompas.view_parameters, 21, 25.0, 25.0),
        ("rebuild",),
        ("open-view", 0),
        ("save", str(output)),
    ]


def test_kompas_drawing_opens_a_template_with_api5_methods(tmp_path):
    class _Parameters:
        def GetViewParam(self):
            return self

        def Init(self):
            pass

    class _Document:
        def __init__(self):
            self.calls = []

        def ksOpenDocument(self, filename, visible):
            self.calls.append(("open", filename, visible))
            return True

        def ksCreateSheetStandartViews(self, parameters, view_type, x, y):
            self.calls.append(("views", parameters, view_type, x, y))
            return True

        def ksRebuildDocument(self):
            self.calls.append(("rebuild",))
            return True

        def ksOpenView(self, number):
            self.calls.append(("open-view", number))
            return True

        def ksSaveDocument(self, filename):
            self.calls.append(("save", filename))
            return True

    class _Kompas:
        def __init__(self):
            self.Document2D = _Document()

        def GetParamStruct(self, _parameter_type):
            return _Parameters()

    kompas = _Kompas()
    constants = SimpleNamespace(ko_AssociationViewParam="association-view")
    template = tmp_path / "Template.cdt"
    output = tmp_path / "Pallet.cdw"

    _create_drawing(kompas, constants, tmp_path / "Pallet.a3d", output, template)

    assert kompas.Document2D.calls[0] == ("open", str(template), False)
    assert kompas.Document2D.calls[-1] == ("save", str(output))


def test_kompas_assembly_requirements_use_the_fixed_lower_left_esqd_position():
    class _Document:
        def __init__(self):
            self.texts = []

        def ksText(self, *args):
            self.texts.append(args)
            return True

    document = _Document()

    _add_assembly_technical_requirements(document, None, None)

    assert [text[0:2] for text in document.texts] == [
        (25.0, 10.0), (25.0, 15.0), (25.0, 20.0), (25.0, 25.0),
        (25.0, 30.0), (25.0, 35.0), (25.0, 40.0),
    ]
    assert document.texts[-1][-1] == "1. *Размеры для справок."
    assert document.texts[0][-1] == "7. Все сварные швы зачистить Rz40."


def test_kompas_part_requirements_use_assembly_positioning_and_part_text():
    class _Document:
        def __init__(self):
            self.texts = []

        def ksText(self, *args):
            self.texts.append(args)
            return True

    document = _Document()

    _add_part_technical_requirements(document)

    assert [text[0:2] for text in document.texts] == [
        (25.0, 10.0), (25.0, 15.0), (25.0, 20.0), (25.0, 25.0), (25.0, 30.0),
    ]
    assert [text[-1] for text in document.texts] == [
        "5. Остальные ТТ по СТБ 1014-95.",
        "4. Общие допуски формы и расположения - ГОСТ 30893.2-К.",
        "3. Общие допуски по ГОСТ 30893.1: Н14, h14, ±IТ14/2.",
        "2. Острые кромки притупить.",
        "1. *Размеры для справок.",
    ]


def test_kompas_part_drawing_adds_only_part_requirements(monkeypatch, tmp_path):
    from palletlab.exporters import kompas

    class _Parameters:
        def Init(self):
            pass

        def GetViewParam(self):
            return self

    class _Document:
        def ksCreateDocument(self, _parameters):
            return True

        def ksCreateSheetStandartViews(self, *_args):
            return True

        def ksRebuildDocument(self):
            return True

        def ksOpenView(self, _number):
            return True

        def ksSaveDocument(self, _filename):
            return True

    class _Kompas:
        Document2D = _Document()

        def GetParamStruct(self, _parameter_type):
            return _Parameters()

    added = []
    monkeypatch.setattr(kompas, "_configure_standard_sheet", lambda *_args: None)
    monkeypatch.setattr(kompas, "_drawing_scale", lambda _model: 1 / 4)
    monkeypatch.setattr(kompas, "_add_part_technical_requirements", lambda _document: added.append("part"))
    monkeypatch.setattr(kompas, "_add_assembly_technical_requirements", lambda *_args: added.append("assembly"))
    monkeypatch.setattr(kompas, "_add_assembly_specification", lambda *_args: added.append("specification"))
    constants = SimpleNamespace(ko_DocumentParam="document", ko_AssociationViewParam="association-view")

    _create_drawing(_Kompas(), constants, tmp_path / "Part.m3d", tmp_path / "Part.cdw", None)

    assert added == ["part"]


def test_kompas_technical_requirement_chunks_preserve_every_line_break():
    chunks = _assembly_requirement_text_chunks()

    assert len(chunks) > 1
    assert all(len(chunk) <= 100 for chunk in chunks)
    assert "".join(chunks).splitlines()[-1] == "7. Все сварные швы зачистить Rz40."


def test_kompas_assembly_specification_is_drawn_in_the_system_view():
    class _Document:
        def __init__(self):
            self.calls = []

        def ksLineSeg(self, *args):
            self.calls.append(("line", *args))
            return True

        def ksText(self, *args):
            self.calls.append(("text", *args))
            return True

        def ksSetTextAlign(self, *args):
            self.calls.append(("align", *args))
            return True

    document = _Document()
    _add_assembly_specification(document, (SpecificationRow(1, "Брус", "2000×100×70", 4, "Beam_2_2000x100x70"),))

    assert document.calls[0][0] == "line"
    lines = [call for call in document.calls if call[0] == "line"]
    assert ("line", 230.0, 60.0, 415.0, 60.0, 1) in lines
    assert all(call[-1] == 1 for call in lines)
    assert [call[-1] for call in document.calls if call[0] == "text"] == [
        "Формат", "Зона", "Поз.", "Обозначение детали", "Наименование", "Кол.", "Приме-", "чание",
        "Прочие изделия", "1", "Beam_2_2000x100x70", "Брус 2000x100x70", "4",
    ]


def test_kompas_drawing_scale_uses_a_standard_reduction_for_large_models():
    assert _drawing_scale(Path("Pallet_4200x1950.a3d")) == 1 / 20
    assert _drawing_scale(Path("Beam_1_1000x100x70.m3d")) == 1 / 4


def test_step_import_rejects_empty_kompas_geometry(tmp_path):
    from types import SimpleNamespace
    from palletlab.exporters.kompas import KompasExportError, _import_step_model

    parameters = SimpleNamespace(Init=lambda: None, SetObjectsOptions=lambda *_args: True)
    root = SimpleNamespace(BodyCollection=lambda: SimpleNamespace(GetCount=lambda: 0))
    document = SimpleNamespace(
        Create=lambda *_args: True,
        AdditionFormatParam=lambda: parameters,
        LoadFromAdditionFormat=lambda *_args: True,
        RebuildDocument=lambda: None,
        GetPart=lambda _kind: root,
        SaveAs=lambda _path: pytest.fail("An empty model must not be saved"),
    )
    with pytest.raises(KompasExportError, match="без геометрических тел"):
        _import_step_model(SimpleNamespace(Document3D=document), SimpleNamespace(pTop_Part=-1),
                           tmp_path / "model.step", tmp_path / "model.m3d")


def test_step_import_uses_kompas_generated_assembly(tmp_path):
    from types import SimpleNamespace
    from palletlab.exporters.kompas import _import_step_model

    step = tmp_path / "source.step"
    output = step.with_suffix(".a3d")
    parameters = SimpleNamespace(Init=lambda: None, SetObjectsOptions=lambda *_args: True)
    root = SimpleNamespace(BodyCollection=lambda: SimpleNamespace(GetCount=lambda: 0))
    def load(*_args):
        output.touch()
        return True
    document = SimpleNamespace(Create=lambda *_args: True, AdditionFormatParam=lambda: parameters,
        LoadFromAdditionFormat=load, RebuildDocument=lambda: None, GetPart=lambda _kind: root,
        SaveAs=lambda _path: pytest.fail("The empty intermediate part must not be saved"))
    result = _import_step_model(SimpleNamespace(Document3D=document), SimpleNamespace(pTop_Part=-1),
                                step, tmp_path / "source.m3d")
    assert result == output


def test_packaging_scale_uses_full_model_bounds_and_rejects_missing_bounds(tmp_path):
    import json
    from palletlab.exporters.kompas import _drawing_scale
    from palletlab.exporters.drawings import DrawingExportError
    model = tmp_path / "УЧ-Поддон.a3d"
    with pytest.raises(DrawingExportError, match="габариты"):
        _drawing_scale(model)
    (tmp_path / ".palletlab-packaging-bounds.json").write_text(
        json.dumps({"dimensions": [3050, 1600, 2100]}), encoding="utf-8"
    )
    scale = _drawing_scale(model)
    assert (3050 + 1600) * scale <= 275
    assert 2100 * scale <= 147
    assert scale == 1 / 20
    (tmp_path / ".palletlab-packaging-bounds.json").write_text(
        json.dumps({"dimensions": [1600, 3050, 2498.2586219521877]}), encoding="utf-8"
    )
    assert _drawing_scale(model) == 1 / 20
    from palletlab.exporters.kompas import _packaging_origin_y
    origin = _packaging_origin_y(model, 1 / 20)
    assert origin + 2498.2586219521877 / 20 <= 282
    assert origin >= 135
    assert 3050 / 20 <= 222  # plan on its own sheet


def test_packaging_drawing_displays_model_dimensions(tmp_path):
    import json
    import os
    from palletlab.exporters.kompas import _add_packaging_dimensions

    model = tmp_path / "УЧ-Поддон.a3d"
    model.touch()
    stat = model.stat()
    source = tmp_path / "equipment.m3d"
    source.touch()
    source_stat = source.stat()
    pallet = tmp_path / "pallet.a3d"
    pallet.touch()
    pallet_stat = pallet.stat()
    (tmp_path / ".palletlab-packaging-bounds.json").write_text(
        json.dumps({"dimensions": [3050, 1600, 2498.259], "display_dimensions": [3050, 1600, 2466.795],
                    "model_signature": [stat.st_size, stat.st_mtime_ns],
                    "pallet_dependencies": [[str(pallet), pallet_stat.st_size, pallet_stat.st_mtime_ns]],
                    "source_dependencies": [[str(source), source_stat.st_size, source_stat.st_mtime_ns]]}), encoding="utf-8"
    )
    texts = []
    document = SimpleNamespace(ksText=lambda *args: texts.append(args[-1]) or 1)
    _add_packaging_dimensions(document, model)
    assert texts == ["Габаритные размеры (прибл.): 3050 × 1600 × 2466.8 мм*"]
    source.write_bytes(b"changed")
    _add_packaging_dimensions(document, model)
    assert texts[-1] == "Габаритные размеры уточнить по модели*"
    source.write_bytes(b"")
    os.utime(source, ns=(source_stat.st_atime_ns, source_stat.st_mtime_ns))
    pallet.write_bytes(b"changed")
    _add_packaging_dimensions(document, model)
    assert texts[-1] == "Габаритные размеры уточнить по модели*"
    pallet.write_bytes(b"")
    os.utime(pallet, ns=(pallet_stat.st_atime_ns, pallet_stat.st_mtime_ns))
    model.write_bytes(b"changed")
    _add_packaging_dimensions(document, model)
    assert texts[-1] == "Габаритные размеры уточнить по модели*"


def test_packaging_drawing_does_not_display_unverified_legacy_bounds(tmp_path):
    import json
    from palletlab.exporters.kompas import _add_packaging_dimensions

    model = tmp_path / "УЧ-Поддон.a3d"
    (tmp_path / ".palletlab-packaging-bounds.json").write_text(
        json.dumps({"dimensions": [1700, 3050, 2498.259]}), encoding="utf-8"
    )
    texts = []
    _add_packaging_dimensions(SimpleNamespace(ksText=lambda *args: texts.append(args[-1]) or 1), model)
    assert texts == ["Габаритные размеры уточнить по модели*"]


def test_mesh_package_dimensions_include_rotation_translation_and_beams(monkeypatch, tmp_path):
    import numpy as np
    from palletlab.core.models import Beam3D
    from palletlab.exporters.kompas import _mesh_package_dimensions
    from palletlab.importers import step_model

    model = SimpleNamespace(mesh=SimpleNamespace(points=np.array([[0, 0, 0], [2, 3, 4]])),
                            visual_only_components=(), dependencies=())
    monkeypatch.setattr(step_model, "load_cached_step_model", lambda _source: model)
    result = SimpleNamespace(beams_3d=(Beam3D(5, 0, 1, 10, 2, 2, "length"),))
    matrix = ((0, -1, 0, 10), (1, 0, 0, 20), (0, 0, 1, 30), (0, 0, 0, 1))
    source = tmp_path / "model.step"
    source.touch()
    dependencies = []
    assert _mesh_package_dimensions(source, matrix, result, dependencies) == [10, 23, 34]
    assert dependencies == [(str(source.resolve()), source.stat().st_size, source.stat().st_mtime_ns)]
    model.visual_only_components = ("unresolved",)
    assert _mesh_package_dimensions(tmp_path / "model.step", matrix, result) is None
    model.visual_only_components = ()
    model.dependencies = (("missing.m3d", -1, -1),)
    assert _mesh_package_dimensions(tmp_path / "model.step", matrix, result) is None


def test_incomplete_kompas_component_must_be_contained_in_visible_bounds(monkeypatch, tmp_path):
    import numpy as np
    from palletlab.core.models import Beam3D
    from palletlab.exporters.kompas import _mesh_package_dimensions
    from palletlab.importers import kompas_model, step_model

    source = tmp_path / "model.a3d"
    source.touch()
    model = SimpleNamespace(mesh=SimpleNamespace(points=np.array([[0, 0, 0], [100, 100, 100]])),
                            visual_only_components=("partial.m3d",), dependencies=())
    monkeypatch.setattr(step_model, "load_cached_step_model", lambda _source: model)
    result = SimpleNamespace(beams_3d=(Beam3D(5, 0, 1, 10, 2, 2, "length"),))
    matrix = ((0, -1, 0, 100), (1, 0, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1))
    monkeypatch.setattr(kompas_model, "incomplete_component_bounds", lambda *_: (([20, 20, 20], [80, 80, 80]),))
    assert _mesh_package_dimensions(source, matrix, result) == [100, 101, 100]
    monkeypatch.setattr(kompas_model, "incomplete_component_bounds", lambda *_: (([20, 20, 20], [101, 80, 80]),))
    assert _mesh_package_dimensions(source, matrix, result) is None
    monkeypatch.setattr(kompas_model, "incomplete_component_bounds", lambda *_: (([20, 20, 20], [float('nan'), 80, 80]),))
    assert _mesh_package_dimensions(source, matrix, result) is None
    monkeypatch.setattr(kompas_model, "incomplete_component_bounds", lambda *_: None)
    assert _mesh_package_dimensions(source, matrix, result) is None


@pytest.mark.parametrize(
    ("length", "width", "expected_format", "vertical", "sheet_width", "sheet_height"),
    [(1600, 3050, 4, True, 210, 297), (1600, 4000, 4, False, 297, 210),
     (4000, 4000, 3, False, 420, 297)],
)
def test_packaging_plan_sheet_fits_selected_format(
    tmp_path, length, width, expected_format, vertical, sheet_width, sheet_height
):
    import json
    from palletlab.exporters.kompas import _add_packaging_plan_sheet

    model = tmp_path / "УЧ-Поддон.a3d"
    (tmp_path / ".palletlab-packaging-bounds.json").write_text(
        json.dumps({"dimensions": [length, width, 2000]}), encoding="utf-8"
    )
    first = SimpleNamespace(Format=SimpleNamespace(Format=3, VerticalOrientation=False))
    second = SimpleNamespace(Format=SimpleNamespace(), Update=lambda: True)
    sheets = SimpleNamespace(Count=1, Item=lambda _: first, Add=lambda: second)
    kompas = SimpleNamespace(ksGetApplication7=SimpleNamespace(ActiveDocument=SimpleNamespace(LayoutSheets=sheets)))
    calls = []
    document = SimpleNamespace(ksOpenView=lambda _: None,
        ksCreateSheetStandartViews=lambda *args: calls.append(args) or True)
    view = SimpleNamespace()
    _add_packaging_plan_sheet(kompas, document, SimpleNamespace(), view, model, 1 / 20)
    assert second.Format.Format == expected_format
    assert second.Format.VerticalOrientation == vertical
    assert len(calls) == 1
    # KOMPAS builds this view rightwards and downwards from its insertion point.
    assert 20 <= view.x - 420
    assert view.x - 420 + width / 20 <= sheet_width - 10
    assert view.y <= sheet_height - 15
    assert view.y - length / 20 >= 60


def test_kompas_drawing_respects_annotation_settings(monkeypatch, tmp_path):
    from palletlab.exporters import kompas

    class Parameters:
        def Init(self): pass
        def GetViewParam(self): return self
    class Document:
        def __init__(self): self.text = []
        def ksCreateDocument(self, _params): return True
        def ksCreateSheetStandartViews(self, *_args): return True
        def ksRebuildDocument(self): return True
        def ksOpenView(self, _number): return True
        def ksSaveDocument(self, _filename): return True
        def ksText(self, *args):
            self.text.append(args[-1])
            return True
    class Kompas:
        def __init__(self): self.Document2D = Document()
        def GetParamStruct(self, _kind): return Parameters()
    monkeypatch.setattr(kompas, "_configure_standard_sheet", lambda *_args: None)
    monkeypatch.setattr(kompas, "_drawing_scale", lambda _model: 0.25)
    specs = []
    monkeypatch.setattr(kompas, "_add_assembly_specification", lambda *_args: specs.append(True))
    constants = SimpleNamespace(ko_DocumentParam=1, ko_AssociationViewParam=2)
    options = {"drawingSpecification": False, "drawingRequirements": True,
               "partRequirements": "part", "assemblyRequirements": "first\nsecond"}
    instance = Kompas()
    _create_drawing(instance, constants, tmp_path / "pallet.a3d", tmp_path / "out.cdw", None,
                    include_assembly_requirements=True, drawing_settings=options)
    assert instance.Document2D.text == ["second", "first"]
    assert specs == []
    instance = Kompas()
    options["drawingRequirements"] = False
    options["drawingSpecification"] = True
    _create_drawing(instance, constants, tmp_path / "pallet.a3d", tmp_path / "out.cdw", None,
                    include_assembly_requirements=True, drawing_settings=options)
    assert instance.Document2D.text == []
    assert specs == [True]
