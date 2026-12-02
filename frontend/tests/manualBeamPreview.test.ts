import { strict as assert } from "node:assert";
import { test } from "node:test";
import { manualBeamBaseCenter } from "../src/manualBeamPreview.ts";

test("zero-point preview follows the entered edge distance on both sides", () => {
    assert.equal(manualBeamBaseCenter(100, 50), 125);
    assert.equal(manualBeamBaseCenter(0, 50), 25);
    assert.equal(manualBeamBaseCenter(-100, 50), -125);
    assert.equal(manualBeamBaseCenter(100, 80), 140);
});
