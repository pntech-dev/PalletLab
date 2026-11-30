import type { Camera } from "three";

export type CameraPreset = "isometric" | "top" | "front" | "side";

const ENTER_VIEW_COSINE = Math.cos(25 * Math.PI / 180);
const LEAVE_VIEW_COSINE = Math.cos(32 * Math.PI / 180);

/** Classify the camera-to-target direction, keeping a small hysteresis at view boundaries. */
export function classifyCameraView(
    direction: { x: number; y: number; z: number },
    previous: CameraPreset = "isometric",
): CameraPreset {
    const length = Math.hypot(direction.x, direction.y, direction.z);
    if (!Number.isFinite(length) || length < 1e-9) return "isometric";
    const scores = {
        top: direction.y / length,
        front: Math.abs(direction.z) / length,
        side: Math.abs(direction.x) / length,
    };
    if (previous !== "isometric" && scores[previous] >= LEAVE_VIEW_COSINE) return previous;
    const candidates = ["top", "front", "side"] as const;
    const closest = candidates.reduce((best, next) => scores[next] > scores[best] ? next : best);
    return scores[closest] >= ENTER_VIEW_COSINE ? closest : "isometric";
}

/** Keep the world's vertical axis unchanged so orbiting never rolls the ground. */
export function applyCameraPreset(
    camera: Camera,
    preset: CameraPreset,
    center: [number, number, number],
    span: number,
) {
    const [x, y, z] = center;
    const distance = Math.max(3, span * 1.45);
    const positions: Record<CameraPreset, [number, number, number]> = {
        isometric: [x + distance * 0.9, y + distance * 0.675, z + distance * 0.9],
        // A small offset avoids the orbit singularity while retaining a top view.
        top: [x, y + distance * 1.35, z + distance * 0.08],
        front: [x, y, z + distance],
        side: [x + distance, y, z],
    };
    camera.up.set(0, 1, 0);
    camera.position.set(...positions[preset]);
    camera.lookAt(x, y, z);
}
