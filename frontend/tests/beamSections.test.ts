import assert from "node:assert/strict";
import test from "node:test";

import {
    beamSectionOptions,
    CUSTOM_SECTION_ID,
    DEFAULT_BEAM_SECTIONS,
    normalizeBeamSections,
    sectionPresetForDimensions,
    validateBeamSectionInput,
} from "../src/beamSections.ts";

test("normalizeBeamSections falls back to defaults for non-array input and deduplicates valid items", () => {
    assert.deepEqual(normalizeBeamSections(undefined), DEFAULT_BEAM_SECTIONS);
    assert.deepEqual(
        normalizeBeamSections([
            { height: 50, width: 150 },
            { height: 50, width: 150 },
            { height: 0, width: 100 },
            { height: -10, width: 50 },
            { height: 80, width: 80 },
        ]),
        [
            { height: 50, width: 150 },
            { height: 80, width: 80 },
        ],
    );
    assert.deepEqual(normalizeBeamSections([]), []);
});

test("beamSectionOptions always appends custom and sectionPresetForDimensions resolves matches", () => {
    const sections = [
        { height: 50, width: 150 },
        { height: 70, width: 50 },
    ];
    assert.deepEqual(beamSectionOptions(sections), [
        { value: "50x150", label: "50 × 150 мм" },
        { value: "70x50", label: "70 × 50 мм" },
        { value: CUSTOM_SECTION_ID, label: "Свой размер" },
    ]);
    assert.equal(sectionPresetForDimensions(50, 150, sections), "50x150");
    assert.equal(sectionPresetForDimensions(100, 100, sections), CUSTOM_SECTION_ID);
});

test("validateBeamSectionInput validates bounds, decimals and duplicates", () => {
    const existing = [
        { height: 70, width: 50 },
        { height: 25, width: 100 },
    ];
    assert.deepEqual(validateBeamSectionInput("40,5", "120", existing), {
        ok: true,
        section: { height: 40.5, width: 120 },
    });
    assert.equal(validateBeamSectionInput("0", "50", existing).ok, false);
    assert.equal(validateBeamSectionInput("70", "50", existing).ok, false);
    assert.deepEqual(validateBeamSectionInput("70", "50", existing, 0), {
        ok: true,
        section: { height: 70, width: 50 },
    });
});
