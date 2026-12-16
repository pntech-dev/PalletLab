/** Format millimetres for editable support distances without floating-point noise. */
export function formatSupportDistances(distances: readonly number[]): string {
    return distances.map(value => String(Number(value.toFixed(2)))).join(" ");
}
