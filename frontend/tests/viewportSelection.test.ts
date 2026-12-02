import { strict as assert } from "node:assert";
import { test } from "node:test";
import { canUndoViewportSelection, isRightSelectionClick } from "../src/viewportSelection.ts";

const base = { selectingModelFace: false, insertionMode: false, supportCount: 0,
    referenceMode: "base" as const, beamTool: "none" as const, dimensionEditing: false };

test("right-click undo is available for beam, dimension and insertion-support selection", () => {
    assert.equal(canUndoViewportSelection({ ...base, beamTool: "delete" }), true);
    assert.equal(canUndoViewportSelection({ ...base, beamTool: "section" }), true);
    assert.equal(canUndoViewportSelection({ ...base, dimensionEditing: true }), true);
    assert.equal(canUndoViewportSelection({ ...base, insertionMode: true, supportCount: 1 }), true);
    assert.equal(canUndoViewportSelection({ ...base, insertionMode: true, supportCount: 2 }), true);
    assert.equal(canUndoViewportSelection(base), false);
});

test("right-click does not clear a model support or reference face", () => {
    assert.equal(canUndoViewportSelection({ ...base, selectingModelFace: true }), false);
    for (const referenceMode of ["face", "between", "under-support"] as const) {
        assert.equal(canUndoViewportSelection({ ...base, insertionMode: true, supportCount: 2, referenceMode }), false);
    }
});

test("right-button dragging does not undo selection, even after returning to the start", () => {
    assert.equal(isRightSelectionClick({ x: 10, y: 20, moved: false }, 12, 22), true);
    assert.equal(isRightSelectionClick({ x: 10, y: 20, moved: false }, 30, 20), false);
    assert.equal(isRightSelectionClick({ x: 10, y: 20, moved: true }, 10, 20), false);
});
