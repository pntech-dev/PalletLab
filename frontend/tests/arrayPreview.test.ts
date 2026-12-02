import { strict as assert } from "node:assert";
import { test } from "node:test";
import { addedArrayBeams } from "../src/arrayPreview.ts";
import type { ViewportBeam } from "../src/PalletViewport";

const beam = (x: number, index: number) => ({
    index, layerId: "layer", physicalLayerId: "layer", layerIndex: index,
    orientation: "width", center: [x, 0, 0], size: [50, 1000, 70],
}) as ViewportBeam;

test("preview identifies new geometry even when insertion renumbers the existing beams", () => {
    const before = [beam(0, 0), beam(300, 1)];
    const after = [beam(0, 0), beam(100, 1), beam(200, 2), beam(300, 3)];
    assert.deepEqual(addedArrayBeams(before, after).map(item => item.center[0]), [100, 200]);
});

test("preview uses geometry multiplicity when beams share a shape", () => {
    assert.equal(addedArrayBeams([beam(0, 0)], [beam(0, 0), beam(0, 1)]).length, 1);
});
