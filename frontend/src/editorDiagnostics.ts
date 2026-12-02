/** Diagnostic projection excludes STEP paths and model geometry. */
export function editorProjectState(project: {
    pallet: object;
    view: { hidden_layer_ids: string[]; locked_layer_ids: string[] };
}) {
    return {
        pallet: project.pallet,
        hidden_layer_ids: project.view.hidden_layer_ids,
        locked_layer_ids: project.view.locked_layer_ids,
    };
}

/** Record each changed top-level field with its previous and new value. */
export function editorChanges(previous: Record<string, unknown>, next: Record<string, unknown>) {
    const changes: Record<string, { before: unknown; after: unknown }> = {};
    for (const key of new Set([...Object.keys(previous), ...Object.keys(next)])) {
        if (key === "pallet") {
            const before = (previous[key] ?? {}) as Record<string, unknown>;
            const after = (next[key] ?? {}) as Record<string, unknown>;
            for (const field of new Set([...Object.keys(before), ...Object.keys(after)])) {
                if (JSON.stringify(before[field]) !== JSON.stringify(after[field])) {
                    changes[`pallet.${field}`] = { before: before[field] ?? null, after: after[field] ?? null };
                }
            }
        } else if (JSON.stringify(previous[key]) !== JSON.stringify(next[key])) {
            changes[key] = { before: previous[key] ?? null, after: next[key] ?? null };
        }
    }
    return changes;
}
