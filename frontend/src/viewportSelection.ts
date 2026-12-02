export type ReferenceMode = "base" | "face" | "between" | "under-support";
export type RightPointerStart = { x: number; y: number; moved: boolean };

/** A right-button pan must not be interpreted as a selection undo. */
export function isRightSelectionClick(start: RightPointerStart | null, x: number, y: number): boolean {
    return !start || (!start.moved && Math.hypot(x - start.x, y - start.y) <= 4);
}

/** Right-click clears beam/dimension selections, but never a selected face. */
export function canUndoViewportSelection(options: {
    selectingModelFace: boolean;
    insertionMode: boolean;
    supportCount: number;
    referenceMode: ReferenceMode;
    beamTool: "none" | "delete" | "section" | "array";
    dimensionEditing: boolean;
}): boolean {
    if (options.selectingModelFace) return false;
    if (options.insertionMode) {
        return options.supportCount < 2 || options.referenceMode === "base";
    }
    return options.beamTool !== "none" || options.dimensionEditing;
}
