import type { ViewportBeam } from "./PalletViewport";

/** Match by geometry because inserting into a layer renumbers its beams. */
export function addedArrayBeams(before: ViewportBeam[], after: ViewportBeam[]): ViewportBeam[] {
    const key = (beam: ViewportBeam) => JSON.stringify([beam.center, beam.size, beam.orientation]);
    const counts = new Map<string, number>();
    for (const beam of before) counts.set(key(beam), (counts.get(key(beam)) ?? 0) + 1);
    return after.filter(beam => {
        const id = key(beam);
        const remaining = counts.get(id) ?? 0;
        if (remaining === 0) return true;
        counts.set(id, remaining - 1);
        return false;
    });
}
