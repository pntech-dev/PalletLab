/** The application uses XYZ with Z up; the renderer uses X, Z, -Y. */
export type ScenePoint = [number, number, number];

/** Reflect the legacy X,Z,Y scene coordinate into the right-handed viewport. */
export function reflectScenePoint([x, y, z]: ScenePoint): ScenePoint {
    return [x, y, -z];
}

export function reflectSceneBounds<T extends {
    center: ScenePoint;
    min: ScenePoint;
    max: ScenePoint;
}>(bounds: T): T {
    return {
        ...bounds,
        center: reflectScenePoint(bounds.center),
        min: [bounds.min[0], bounds.min[1], -bounds.max[2]],
        max: [bounds.max[0], bounds.max[1], -bounds.min[2]],
    };
}
