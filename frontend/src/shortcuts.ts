export const COMMANDS = [
    { id: "open", group: "Проект", name: "Открыть проект", shortcut: "Ctrl+KeyO" },
    { id: "save", group: "Проект", name: "Сохранить проект", shortcut: "Ctrl+KeyS" },
    { id: "saveAs", group: "Проект", name: "Сохранить как", shortcut: "Ctrl+Shift+KeyS" },
    { id: "import", group: "Проект", name: "Импорт модели", shortcut: "Ctrl+KeyI" },
    { id: "export", group: "Проект", name: "Экспорт", shortcut: "Ctrl+KeyE" },
    { id: "settings", group: "Проект", name: "Настройки", shortcut: "KeyI" },
    { id: "reset", group: "Проект", name: "Сбросить конфигуратор", shortcut: "Ctrl+KeyR" },
    { id: "back", group: "Редактирование", name: "Действие: Назад", shortcut: "Ctrl+KeyZ" },
    { id: "forward", group: "Редактирование", name: "Действие: Вперёд", shortcut: "Ctrl+KeyY" },
    { id: "addBeam", group: "Редактирование", name: "Добавить брус", shortcut: "KeyA" },
    { id: "arrayBeam", group: "Редактирование", name: "Массив брусьев", shortcut: "KeyM" },
    { id: "deleteBeam", group: "Редактирование", name: "Удалить брус", shortcut: "KeyD" },
    { id: "sectionBeam", group: "Редактирование", name: "Изменить сечение бруса", shortcut: "KeyC" },
    { id: "dimension", group: "Редактирование", name: "Изменить расстояние", shortcut: "KeyR" },
    { id: "addLayer", group: "Редактирование", name: "Добавить новый слой", shortcut: "KeyL" },
    { id: "fit", group: "Вид и навигация", name: "Вписать поддон", shortcut: "KeyQ" },
    { id: "fullscreen", group: "Вид и навигация", name: "Полноэкранный режим / Выход из полноэкранного режима", shortcut: "KeyF" },
    { id: "isometric", group: "Вид и навигация", name: "Вид: Изометрия", shortcut: "Digit1" },
    { id: "top", group: "Вид и навигация", name: "Вид: Сверху", shortcut: "Digit2" },
    { id: "front", group: "Вид и навигация", name: "Вид: Спереди", shortcut: "Digit3" },
    { id: "side", group: "Вид и навигация", name: "Вид: Сбоку", shortcut: "Digit4" },
] as const;
export type CommandId = typeof COMMANDS[number]["id"];
export type Shortcuts = Record<CommandId, string>;
export const DEFAULT_SHORTCUTS = Object.fromEntries(COMMANDS.map(c => [c.id, c.shortcut])) as Shortcuts;

export function shortcutFromEvent(event: Pick<KeyboardEvent, "code" | "ctrlKey" | "shiftKey" | "altKey" | "metaKey">): string | null {
    if (event.metaKey || !/^(Key[A-Z]|Digit[0-9]|Numpad[0-9]|Arrow(Left|Right|Up|Down)|F([1-9]|1[0-2]))$/.test(event.code)) return null;
    return [event.ctrlKey && "Ctrl", event.altKey && "Alt", event.shiftKey && "Shift", event.code].filter(Boolean).join("+");
}
export function formatShortcut(value: string): string {
    return value.split("+").map(part => part.replace(/^Key/, "").replace(/^Digit/, "").replace(/^Numpad/, "Num ").replace("ArrowLeft", "←").replace("ArrowRight", "→").replace("ArrowUp", "↑").replace("ArrowDown", "↓")).join(" + ");
}
export function normalizeShortcuts(value: unknown): Shortcuts {
    const input = value && typeof value === "object" ? { ...value as Record<string, unknown> } : {};
    // Migrate the old three-command layout without discarding custom bindings.
    if ("undo" in input) {
        if (input.back === "ArrowLeft") input.back = input.undo;
        if (input.forward === "ArrowRight" && !Object.entries(input).some(([id, shortcut]) => id !== "forward" && id !== "undo" && shortcut === "Ctrl+KeyY")) input.forward = "Ctrl+KeyY";
    }
    // Update only the former defaults. Preserve custom bindings and avoid
    // stealing a digit already assigned to another command.
    for (const [id, oldValue, newValue] of [
        ["isometric", "Numpad0", "Digit1"],
        ["top", "Numpad1", "Digit2"],
        ["front", "Numpad2", "Digit3"],
        ["side", "Numpad3", "Digit4"],
    ] as const) {
        if (input[id] === oldValue && !Object.entries(input).some(
            ([other, shortcut]) => other !== id && shortcut === newValue,
        )) input[id] = newValue;
    }
    const result = { ...DEFAULT_SHORTCUTS };
    for (const command of COMMANDS) {
        const candidate = input[command.id];
        if (typeof candidate === "string" && /^(Ctrl\+)?(Alt\+)?(Shift\+)?(Key[A-Z]|Digit[0-9]|Numpad[0-9]|Arrow(Left|Right|Up|Down)|F([1-9]|1[0-2]))$/.test(candidate)) result[command.id] = candidate;
    }
    // Invalid or conflicting persisted data falls back to the complete default set.
    return new Set(Object.values(result)).size === COMMANDS.length ? result : { ...DEFAULT_SHORTCUTS };
}
