import pytest

from palletlab.core.beam_array import array_centres
from palletlab.core.validation import CalculationError
from palletlab.application.service import ApplicationService


def test_target_is_excluded_and_count_is_number_of_new_beams():
    assert array_centres(0, 10, 5, target=120) == pytest.approx((20, 40, 60, 80, 100))
    assert array_centres(120, 10, 5, direction=-1, target=0) == pytest.approx((100, 80, 60, 40, 20))


def test_gap_is_clear_distance_and_can_be_applied_to_both_sides():
    assert array_centres(100, 10, 2, gap=5) == (115, 130)
    assert array_centres(100, 10, 2, direction=-1, gap=5) == (85, 70)


@pytest.mark.parametrize("options", [
    {"gap": -1}, {"target": 40, "target_width": 30},
    {"target": -100}, {"gap": float("nan")},
])
def test_invalid_or_overlapping_arrays_are_rejected(options):
    with pytest.raises(CalculationError):
        array_centres(0, 10, 2, **options)


def test_service_inserts_requested_count_between_two_beams():
    service = ApplicationService()
    calculated = service.calculate(service.default_project())
    before = calculated["snapshot"]["pallet"]["beams"]
    source = {"layerId": "length", "layerIndex": 1}
    target = {"layerId": "length", "layerIndex": 2}
    result = service.array_beams(calculated["snapshot"]["project"], source, {
        "direction": "positive", "mode": "target", "count": 5, "targets": [target],
    })
    assert result["ok"], result.get("error")
    after = result["snapshot"]["pallet"]["beams"]
    assert len(after) == len(before) + 5
    positions = sorted(beam["center"][0] for beam in after if beam["layerId"] == "length")
    assert positions[1:8] == pytest.approx([223 + 1070 * i / 6 for i in range(7)])


def test_service_rejects_collision_without_mutating_input():
    service = ApplicationService()
    project = service.calculate(service.default_project())["snapshot"]["project"]
    import copy
    before = copy.deepcopy(project)
    response = service.array_beams(project, {"layerId": "length", "layerIndex": 0}, {
        "direction": "positive", "mode": "gap", "count": 5, "gap": 10,
    })
    assert not response["ok"]
    assert project == before


def test_manual_source_keeps_supports_and_round_trips():
    service = ApplicationService()
    created = service.add_manual_beam(service.default_project(), [
        {"layerId": "length", "layerIndex": 1}, {"layerId": "length", "layerIndex": 2},
    ], {"distance": 100, "section": {"height": 70, "width": 50}})
    assert created["ok"], created
    result = service.array_beams(created["snapshot"]["project"], {"layerId": "manual-1", "layerIndex": 0}, {
        "direction": "positive", "mode": "gap", "count": 2, "gap": 10,
    })
    assert result["ok"], result
    reloaded = service.calculate(result["snapshot"]["project"])
    assert reloaded["ok"], reloaded
    manual = [beam for beam in reloaded["snapshot"]["pallet"]["beams"] if beam["layerId"].startswith("manual-")]
    assert sorted(beam["center"][1] for beam in manual) == pytest.approx([125, 185, 245])


def test_both_directions_create_count_on_each_side():
    service = ApplicationService()
    original = service.calculate(service.default_project())
    response = service.array_beams(original["snapshot"]["project"], {"layerId": "length", "layerIndex": 2}, {
        "direction": "both", "mode": "gap", "count": 1, "gap": 100,
    })
    assert response["ok"], response
    before = original["snapshot"]["pallet"]["beams"]
    after = response["snapshot"]["pallet"]["beams"]
    assert len(after) == len(before) + 2
    positions = [beam["center"][0] for beam in after if beam["layerId"] == "length"]
    assert 1143 in positions and 1443 in positions


def test_both_targets_each_receive_the_requested_number_of_copies():
    service = ApplicationService()
    original = service.calculate(service.default_project())
    response = service.array_beams(original["snapshot"]["project"], {"layerId": "length", "layerIndex": 2}, {
        "direction": "both", "mode": "target", "count": 2,
        "targets": [{"layerId": "length", "layerIndex": 1}, {"layerId": "length", "layerIndex": 3}],
    })
    assert response["ok"], response
    before = original["snapshot"]["pallet"]["beams"]
    after = response["snapshot"]["pallet"]["beams"]
    assert len(after) == len(before) + 4
    positions = [beam["center"][0] for beam in after if beam["layerId"] == "length"]
    assert sorted(position for position in positions if 223 <= position <= 1753) == pytest.approx(
        [223, 223 + 1070 / 3, 223 + 2140 / 3, 1293, 1293 + 460 / 3, 1293 + 920 / 3, 1753]
    )
