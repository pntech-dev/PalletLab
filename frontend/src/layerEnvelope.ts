import type { Direction } from "./App";

export function rawPalletSize(direction: Direction): number {
    return direction.margin_start + direction.first_edge_to_support +
        direction.support_distances.reduce((total, distance) => total + distance, 0) +
        direction.last_support_to_edge + direction.margin_end;
}
