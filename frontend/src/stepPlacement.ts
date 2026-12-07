/** Historical STEP-built pallets use three standard 70 mm layers. */
export const LEGACY_STEP_BEARING_HEIGHT = 210;

export type StepPlacement = {
    transform: number[];
    starts: [number, number];
    bearingHeight: number;
};

/** Align the model with the current pallet while preserving its original orientation. */
export function stepViewportTransform(
    placement: StepPlacement,
    margins: readonly number[],
    palletHeight: number,
): number[] {
    const transform = [...placement.transform];
    transform[12] += (margins[0] - placement.starts[0]) / 1000;
    transform[13] += (palletHeight - placement.bearingHeight) / 1000;
    transform[14] += (margins[2] - placement.starts[1]) / 1000;
    return transform;
}

/** Return the transformed [min, max] bounds of a STEP model in scene metres. */
export function transformedStepBounds(
    bounds: readonly number[],
    matrix: readonly number[],
): [[number, number, number], [number, number, number]] {
    const [xMin, xMax, yMin, yMax, zMin, zMax] = bounds;
    const minimum: [number, number, number] = [Infinity, Infinity, Infinity];
    const maximum: [number, number, number] = [-Infinity, -Infinity, -Infinity];
    for (const x of [xMin, xMax])
        for (const y of [yMin, yMax])
            for (const z of [zMin, zMax]) {
                const sourceX = x / 1000;
                const sourceY = z / 1000;
                const sourceZ = y / 1000;
                const reciprocalW =
                    1 /
                    (matrix[3] * sourceX +
                        matrix[7] * sourceY +
                        matrix[11] * sourceZ +
                        matrix[15]);
                const point: [number, number, number] = [
                    (matrix[0] * sourceX +
                        matrix[4] * sourceY +
                        matrix[8] * sourceZ +
                        matrix[12]) *
                        reciprocalW,
                    (matrix[1] * sourceX +
                        matrix[5] * sourceY +
                        matrix[9] * sourceZ +
                        matrix[13]) *
                        reciprocalW,
                    (matrix[2] * sourceX +
                        matrix[6] * sourceY +
                        matrix[10] * sourceZ +
                        matrix[14]) *
                        reciprocalW,
                ];
                minimum[0] = Math.min(minimum[0], point[0]);
                minimum[1] = Math.min(minimum[1], point[1]);
                minimum[2] = Math.min(minimum[2], point[2]);
                maximum[0] = Math.max(maximum[0], point[0]);
                maximum[1] = Math.max(maximum[1], point[1]);
                maximum[2] = Math.max(maximum[2], point[2]);
            }
    return [minimum, maximum];
}

/** Return the highest point from the ground (mm) across pallet and placed STEP model. */
export function stepTotalHeightMm(
    bounds: readonly number[],
    matrix: readonly number[],
    palletHeight: number,
): number {
    const [, maximum] = transformedStepBounds(bounds, matrix);
    return Number.isFinite(maximum[1]) ? Math.max(palletHeight, maximum[1] * 1000) : palletHeight;
}
