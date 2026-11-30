import assert from "node:assert/strict";
import test from "node:test";
import { matchLayerEnvelope, rawPalletSize } from "../src/layerEnvelope.ts";
import type { Direction } from "../src/App";

const direction: Direction = {
    beam_height: 70, beam_width: 50, support_distances: [500],
    first_edge_to_support: 100, last_support_to_edge: 552,
    margin_start: 100, margin_end: 100, round_pallet_size: false, rounding_step: 5,
};

test("keeps external margins when a parallel layer envelope shrinks or grows", () => {
    for (const delta of [-252, 300]) {
        const changed = matchLayerEnvelope(direction, rawPalletSize(direction) + delta)!;
        assert.equal(changed.margin_start, 100);
        assert.equal(changed.margin_end, 100);
        assert.equal(changed.last_support_to_edge, 552 + delta);
        assert.equal(rawPalletSize(changed), rawPalletSize(direction) + delta);
    }
});

test("rejects an envelope that would place another layer's support outside it", () => {
    assert.equal(matchLayerEnvelope(direction, rawPalletSize(direction) - 553), null);
});
