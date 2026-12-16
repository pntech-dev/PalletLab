/** Keep the import dialog open through geometry preparation, including cache hits. */
export function stepImportPhase(
    state: string | undefined,
    hasModel: boolean,
    hasError: boolean,
): "importing" | "preparing" | null {
    if (state === "running" || state === "cancelling") return "importing";
    if (state === "completed" && !hasModel && !hasError) return "preparing";
    return null;
}

/** A fast cache hit should still give the user visible feedback. */
export function remainingImportFeedback(
    startedAt: number,
    now: number,
): number {
    return Math.max(0, 400 - (now - startedAt));
}

/** A selected STEP starts a separate project; cancelling selection preserves the current one. */
export async function startStepImportInNewProject<T extends { ok: boolean; cancelled?: boolean; operationId?: string }>(
    startImport: () => Promise<T>,
    createProject: () => Promise<boolean>,
    cancelImport: (operationId: string) => Promise<unknown>,
): Promise<T> {
    const response = await startImport();
    if (!response.ok || response.cancelled) return response;
    try {
        if (!await createProject()) throw new Error("Не удалось создать проект для импортированной модели.");
    } catch (error) {
        if (response.operationId) {
            try { await cancelImport(response.operationId); } catch { /* Preserve the original failure. */ }
        }
        throw error;
    }
    return response;
}
