import { test } from "node:test";
import assert from "node:assert/strict";
import { editorChanges, editorProjectState } from "../src/editorDiagnostics.ts";

test("records layer, rounding, margins, lock and visibility changes without STEP source", () => {
    const project = {
        pallet: { layers: [{ id: "one", direction: { beam_width: 50 } }], rounding_step: 5, pallet_margins: [10, 20] },
        view: { hidden_layer_ids: [] as string[], locked_layer_ids: [] as string[] },
        step_model: { source: "private-machine.step" },
    };
    const next = {
        ...project,
        pallet: { layers: [{ id: "one", direction: { beam_width: 70 } }, { id: "two" }], rounding_step: 50, pallet_margins: [15, 20] },
        view: { hidden_layer_ids: ["two"], locked_layer_ids: ["one"] },
    };
    const before = editorProjectState(project);
    const changes = editorChanges(before, editorProjectState(next));
    assert.deepEqual(changes["pallet.rounding_step"], { before: 5, after: 50 });
    assert.deepEqual(changes["pallet.pallet_margins"], { before: [10, 20], after: [15, 20] });
    assert.ok(changes["pallet.layers"]);
    assert.deepEqual(changes.hidden_layer_ids.after, ["two"]);
    assert.deepEqual(changes.locked_layer_ids.after, ["one"]);
    assert.doesNotMatch(JSON.stringify(before), /private-machine/);
    assert.deepEqual(editorChanges(before, before), {});
});
