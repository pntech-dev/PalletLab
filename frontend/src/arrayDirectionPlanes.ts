import type { ViewportBeam } from "./PalletViewport";

export type ArrayDirectionPlane = {
    side: "negative" | "positive";
    horizontal: { position: [number, number, number]; size: [number, number] };
    vertical: { position: [number, number, number]; size: [number, number]; rotationY: number };
};

/** Plane coordinates use the unreflected Three.js scene basis, in metres. */
export function arrayDirectionPlanes(beams: ViewportBeam[], source: ViewportBeam): ArrayDirectionPlane[] {
    if (!beams.length) return [];
    const min = [0, 1, 2].map(axis => Math.min(...beams.map(beam => beam.center[axis] - beam.size[axis] / 2)));
    const max = [0, 1, 2].map(axis => Math.max(...beams.map(beam => beam.center[axis] + beam.size[axis] / 2)));
    const alongX = source.orientation === "width";
    const axis = alongX ? 0 : 1;
    const cross = alongX ? 1 : 0;
    const crossSpan = (max[cross] - min[cross]) / 1000;
    const crossCentre = (max[cross] + min[cross]) / 2000;
    const band = Math.max(0.12, Math.min(0.4, (max[axis] - min[axis]) / 10000));
    const height = Math.max(0.12, (max[2] - min[2]) / 1000);
    const heightCentre = (max[2] + min[2]) / 2000;
    const top = (source.center[2] + source.size[2] / 2) / 1000 + 0.01;
    return ([-1, 1] as const).map(sign => {
        const edge = (sign < 0 ? min[axis] : max[axis]) / 1000;
        const bandCentre = edge + sign * (band / 2 + 0.01);
        const wall = edge + sign * 0.01;
        return {
            side: sign < 0 ? "negative" : "positive",
            horizontal: {
                position: alongX ? [bandCentre, top, crossCentre] : [crossCentre, top, bandCentre],
                size: alongX ? [band, crossSpan] : [crossSpan, band],
            },
            vertical: {
                position: alongX ? [wall, heightCentre, crossCentre] : [crossCentre, heightCentre, wall],
                size: [crossSpan, height],
                rotationY: alongX ? Math.PI / 2 : 0,
            },
        };
    });
}
