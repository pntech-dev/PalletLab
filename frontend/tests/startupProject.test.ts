import assert from "node:assert/strict";
import test from "node:test";
import { prepareStartupProject } from "../src/startupProject.ts";

test("startup creates a project only when the welcome window is disabled and recovery failed or is absent", async () => {
    for (const [showWindow, recovered, valid, expectedCreates] of [
        [false, false, false, 1],
        [false, true, true, 0],
        [false, true, false, 1],
        [true, false, false, 0],
        [true, true, true, 0],
    ] as const) {
        const calls: string[] = [];
        const result = await prepareStartupProject(showWindow, recovered,
            async () => { calls.push("calculate"); return { valid }; },
            (calculation) => calculation.valid,
            async () => { calls.push("new"); return { ok: true }; },
        );
        assert.equal(result.valid, valid);
        assert.deepEqual(calls, expectedCreates ? ["calculate", "new"] : ["calculate"]);
    }
});

test("startup reports a failure to create a project", async () => {
    await assert.rejects(() => prepareStartupProject(false, false,
        async () => true, () => true, async () => ({ ok: false }),
    ));
});
