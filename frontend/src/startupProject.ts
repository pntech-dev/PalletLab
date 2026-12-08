/** Prepare the initial project without replacing a successfully recovered project. */
export async function prepareStartupProject<T>(
    showStartupWindow: boolean,
    recovered: boolean,
    calculate: () => Promise<T>,
    isRecoveryValid: (result: T) => boolean,
    createNew: () => Promise<{ ok: boolean }>,
): Promise<T> {
    const result = await calculate();
    if (!showStartupWindow && (!recovered || !isRecoveryValid(result))) {
        if (!(await createNew()).ok) throw new Error("Не удалось создать проект.");
    }
    return result;
}
