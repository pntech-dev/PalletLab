import { test } from "node:test";
import assert from "node:assert/strict";
import { updateGridReferences } from "../src/layerGrid.ts";

const direction = {
    beam_height: 70, beam_width: 50, support_distances: [100, 200, 300, 400],
    first_edge_to_support: 100, last_support_to_edge: 100, margin_start: 100, margin_end: 100,
    round_pallet_size: false, rounding_step: 5 as const, hidden_beam_indices: [0, 6],
};

test("changing a grid keeps both edge identities and drops removed sections", () => {
    const sections = [0, 2, 5, 6].map((index) => ({ layer_id: "top", index, height: 70, width: 50 }));
    const result = updateGridReferences("top", direction, [], sections, []);
    assert.deepEqual(result.hidden, [0, 2]);
    assert.deepEqual(result.sections?.map((section) => section.index), [0, 2]);
    assert.equal(result.blocked, false);
});

test("changing grid size is blocked when a manual beam references the layer", () => {
    const manual = [{ first: ["top", 4] as [string, number], second: ["top", 5] as [string, number] }];
    assert.equal(updateGridReferences("top", direction, [], [], manual).blocked, true);
    assert.equal(updateGridReferences("top", direction, [50, 100, 200, 300], [], manual).blocked, false);
});
