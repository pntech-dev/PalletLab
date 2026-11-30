import type { Direction } from "./App";

export function rawPalletSize(direction: Direction): number {
    return direction.margin_start + direction.first_edge_to_support +
        direction.support_distances.reduce((total, distance) => total + distance, 0) +
        direction.last_support_to_edge + direction.margin_end;
}

/** Match the common envelope without modifying the shared external margin. */
export function matchLayerEnvelope(direction: Direction, targetSize: number): Direction | null {
    const lastEdge = direction.last_support_to_edge + targetSize - rawPalletSize(direction);
    if (lastEdge < -1e-6) return null;
    return { ...direction, last_support_to_edge: Math.max(0, lastEdge) };
}
