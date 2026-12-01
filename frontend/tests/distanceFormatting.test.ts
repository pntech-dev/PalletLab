import { strict as assert } from "node:assert";
import { test } from "node:test";
import { formatSupportDistances } from "../src/distanceFormatting.ts";

test("support distances hide floating point noise and retain decimal values", () => {
    assert.equal(formatSupportDistances([1479.9999999999984, 125.25, 30.126]), "1480 125.25 30.13");
    assert.equal(formatSupportDistances([]), "");
});
