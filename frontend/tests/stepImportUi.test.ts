import { strict as assert } from "node:assert";
import { test } from "node:test";
import { remainingImportFeedback, startStepImportInNewProject, stepImportPhase } from "../src/stepImportUi.ts";

test("the import dialog remains open while cached or imported geometry is prepared", () => {
  assert.equal(stepImportPhase("running", false, false), "importing");
  assert.equal(stepImportPhase("cancelling", false, false), "importing");
  assert.equal(stepImportPhase("completed", false, false), "preparing");
  assert.equal(stepImportPhase("completed", true, false), null);
  assert.equal(stepImportPhase("completed", false, true), null);
  assert.equal(stepImportPhase("failed", false, false), null);
});

test("fast preparation shows feedback briefly without delaying long imports", () => {
  assert.equal(remainingImportFeedback(1000, 1100), 300);
  assert.equal(remainingImportFeedback(1000, 1500), 0);
});

test("starting an import creates a fresh project only after a model is selected", async () => {
  const calls: string[] = [];
  const result = await startStepImportInNewProject(
    async () => { calls.push("select"); return { ok: true, operationId: "import-1" }; },
    async () => { calls.push("new project"); return true; },
    async () => { calls.push("cancel"); },
  );
  assert.equal(result.operationId, "import-1");
  assert.deepEqual(calls, ["select", "new project"]);
});

test("cancelling or failing model selection keeps the existing project", async () => {
  for (const response of [{ ok: false, cancelled: true }, { ok: false, cancelled: false }]) {
    let created = false;
    assert.equal(await startStepImportInNewProject(
      async () => response,
      async () => { created = true; return true; },
      async () => { throw new Error("must not cancel"); },
    ), response);
    assert.equal(created, false);
  }
});

test("failure to create a project cancels the import without hiding the error", async () => {
  const cancelled: string[] = [];
  await assert.rejects(startStepImportInNewProject(
    async () => ({ ok: true, operationId: "import-1" }),
    async () => false,
    async id => { cancelled.push(id); },
  ), /Не удалось создать проект/);
  assert.deepEqual(cancelled, ["import-1"]);
});
