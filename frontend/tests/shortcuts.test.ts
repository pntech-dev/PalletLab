import test from "node:test";
import assert from "node:assert/strict";
import { COMMANDS, DEFAULT_SHORTCUTS, formatShortcut, normalizeShortcuts, shortcutFromEvent } from "../src/shortcuts.ts";

test("default shortcuts are unique and normalize legacy settings", () => {
    assert.equal(new Set(Object.values(DEFAULT_SHORTCUTS)).size, COMMANDS.length);
    assert.equal(DEFAULT_SHORTCUTS.arrayBeam, "KeyM");
    assert.equal(formatShortcut(DEFAULT_SHORTCUTS.arrayBeam), "M");
    const ids = COMMANDS.map(command => command.id);
    assert.equal(ids[ids.indexOf("addBeam") + 1], "arrayBeam");
    assert.deepEqual(normalizeShortcuts(undefined), DEFAULT_SHORTCUTS);
    assert.deepEqual(normalizeShortcuts({ save: "Ctrl+KeyO" }), DEFAULT_SHORTCUTS);
    assert.equal(normalizeShortcuts({ save: "Alt+KeyS" }).save, "Alt+KeyS");
});
test("capture uses physical keys and distinguishes the numpad", () => {
    const event = { code: "KeyZ", ctrlKey: true, altKey: false, shiftKey: false, metaKey: false };
    assert.equal(shortcutFromEvent(event), "Ctrl+KeyZ");
    assert.equal(shortcutFromEvent({ ...event, code: "Enter" }), null);
    assert.equal(formatShortcut("Numpad1"), "Num 1");
    assert.equal(formatShortcut("Ctrl+Shift+KeyS"), "Ctrl + Shift + S");
});

test("migrates old history shortcuts and preserves custom choices", () => {
    const old = { undo: "Alt+KeyZ", back: "ArrowLeft", forward: "ArrowRight", fit: "KeyB" };
    const migrated = normalizeShortcuts(old);
    assert.equal(migrated.back, "Alt+KeyZ");
    assert.equal(migrated.forward, "Ctrl+KeyY");
    assert.equal(migrated.fit, "KeyB");
    assert.equal(old.back, "ArrowLeft");
    assert.equal(normalizeShortcuts(undefined).back, "Ctrl+KeyZ");
    assert.equal(normalizeShortcuts(undefined).forward, "Ctrl+KeyY");
});

test("camera defaults use digits and migrate only unmodified, non-conflicting bindings", () => {
    assert.deepEqual([DEFAULT_SHORTCUTS.isometric, DEFAULT_SHORTCUTS.top, DEFAULT_SHORTCUTS.front, DEFAULT_SHORTCUTS.side], ["Digit1", "Digit2", "Digit3", "Digit4"]);
    const old = { ...DEFAULT_SHORTCUTS, isometric: "Numpad0", top: "Numpad1", front: "Alt+KeyA", side: "Numpad3", fit: "Digit4" };
    const migrated = normalizeShortcuts(old);
    assert.equal(migrated.isometric, "Digit1");
    assert.equal(migrated.top, "Digit2");
    assert.equal(migrated.front, "Alt+KeyA");
    assert.equal(migrated.side, "Numpad3");
    assert.equal(migrated.fit, "Digit4");
});
