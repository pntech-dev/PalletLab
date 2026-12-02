import { strict as assert } from "node:assert";
import { test } from "node:test";
import { availableBeamPlacementModes } from "../src/beamPlacementModes.ts";

test("the equipment-support mode only appears with a model", () => {
    assert.deepEqual(availableBeamPlacementModes(false).map(mode => mode.value), ["base", "face", "between"]);
    assert.deepEqual(availableBeamPlacementModes(true).map(mode => mode.value), ["base", "face", "between", "under-support"]);
});
