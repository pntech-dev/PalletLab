import { strict as assert } from "node:assert";
import { test } from "node:test";
import { arrayDirectionPlanes } from "../src/arrayDirectionPlanes.ts";
import type { ViewportBeam } from "../src/PalletViewport";

const beam = (orientation: string): ViewportBeam => ({
    index: 0, layerId: "layer", physicalLayerId: "layer", layerIndex: 0,
    orientation, center: [500, 300, 50], size: [1000, 600, 100],
});

test("planes span opposite X sides for beams oriented along Y", () => {
    const source = beam("width");
    const [negative, positive] = arrayDirectionPlanes([source], source);
    assert.equal(negative.side, "negative");
    assert.equal(positive.side, "positive");
    assert.ok(negative.horizontal.position[0] < 0);
    assert.ok(positive.horizontal.position[0] > 1);
    assert.equal(positive.horizontal.size[1], 0.6);
    assert.equal(positive.vertical.rotationY, Math.PI / 2);
    assert.deepEqual(negative.arrow.direction, [-1, 0, 0]);
    assert.deepEqual(positive.arrow.direction, [1, 0, 0]);
    assert.equal(negative.arrow.rotationY, Math.PI);
    assert.equal(positive.arrow.rotationY, 0);
});

test("planes span opposite Y sides for beams oriented along X", () => {
    const source = beam("length");
    const [negative, positive] = arrayDirectionPlanes([source], source);
    assert.ok(negative.horizontal.position[2] < 0);
    assert.ok(positive.horizontal.position[2] > 0.6);
    assert.equal(positive.horizontal.size[0], 1);
    assert.equal(positive.vertical.rotationY, 0);
    assert.deepEqual(negative.arrow.direction, [0, 0, -1]);
    assert.deepEqual(positive.arrow.direction, [0, 0, 1]);
    assert.equal(negative.arrow.rotationY, Math.PI / 2);
    assert.equal(positive.arrow.rotationY, -Math.PI / 2);
});
