type Vec3 = [number, number, number];

type FaceDef = {
    indices: [number, number, number, number];
    shade: string;
};

const CUBE_VERTICES: readonly Vec3[] = [
    [-0.5, -0.5, -0.5],
    [0.5, -0.5, -0.5],
    [0.5, 0.5, -0.5],
    [-0.5, 0.5, -0.5],
    [-0.5, -0.5, 0.5],
    [0.5, -0.5, 0.5],
    [0.5, 0.5, 0.5],
    [-0.5, 0.5, 0.5],
];

const CUBE_FACES: readonly FaceDef[] = [
    { indices: [3, 7, 6, 2], shade: "#c6cfd7" }, // +Y (top)
    { indices: [0, 1, 5, 4], shade: "#8f9ba6" }, // -Y (bottom)
    { indices: [4, 5, 6, 7], shade: "#b8c2cc" }, // +Z (front)
    { indices: [1, 0, 3, 2], shade: "#9aa6b2" }, // -Z (back)
    { indices: [1, 2, 6, 5], shade: "#aab5c0" }, // +X (right)
    { indices: [0, 4, 7, 3], shade: "#a0acb8" }, // -X (left)
];

const CUBE_EDGES: readonly [number, number][] = [
    [0, 1],
    [1, 2],
    [2, 3],
    [3, 0],
    [4, 5],
    [5, 6],
    [6, 7],
    [7, 4],
    [0, 4],
    [1, 5],
    [2, 6],
    [3, 7],
];

const PREVIEW_YAW = -0.68;
const PREVIEW_PITCH = 0.44;

function rotatePoint([x, y, z]: Vec3, yaw: number, pitch: number): Vec3 {
    const cy = Math.cos(yaw);
    const sy = Math.sin(yaw);
    const x1 = x * cy + z * sy;
    const z1 = -x * sy + z * cy;
    const cp = Math.cos(pitch);
    const sp = Math.sin(pitch);
    const y2 = y * cp - z1 * sp;
    const z2 = y * sp + z1 * cp;
    return [x1, y2, z2];
}

function projectPoint(
    p: Vec3,
    cx: number,
    cy: number,
    scale: number,
): [number, number, number] {
    const persp = 5.4 / (5.4 - p[2]);
    return [cx + p[0] * scale * persp, cy - p[1] * scale * persp, p[2]];
}

function buildFaces(
    vertices: readonly Vec3[],
    faces: readonly FaceDef[],
    yaw: number,
    pitch: number,
    cx: number,
    cy: number,
    scale: number,
) {
    const rotated = vertices.map((v) => rotatePoint(v, yaw, pitch));
    const projected = rotated.map((v) => projectPoint(v, cx, cy, scale));
    const ordered = faces
        .map((face) => {
            const pts = face.indices.map((i) => projected[i]);
            const depth = pts.reduce((sum, p) => sum + p[2], 0) / pts.length;
            const ax = pts[1][0] - pts[0][0];
            const ay = pts[1][1] - pts[0][1];
            const bx = pts[2][0] - pts[0][0];
            const by = pts[2][1] - pts[0][1];
            const cross = ax * by - ay * bx;
            return { face, pts, depth, front: cross < 0 };
        })
        .sort((a, b) => a.depth - b.depth);
    return { projected, ordered };
}

/** Static isometric 3D cube preview showing STEP model transparency over the scene grid. */
export function ModelTransparencyPreview({
    transparency,
}: {
    transparency: number;
}) {
    const opacity = Math.max(0, Math.min(1, 1 - transparency / 100));
    const edgeOpacity = Math.min(1, opacity * 5);

    const width = 280;
    const height = 118;
    const cx = width / 2;
    const cy = 62;
    const scale = 54;

    const cube = buildFaces(
        CUBE_VERTICES,
        CUBE_FACES,
        PREVIEW_YAW,
        PREVIEW_PITCH,
        cx,
        cy,
        scale,
    );

    const gridLines: string[] = [];
    for (let i = -2; i <= 2; i += 1) {
        const a1 = projectPoint(
            rotatePoint([i * 0.65, -0.5, -1.4], PREVIEW_YAW, PREVIEW_PITCH),
            cx,
            cy,
            scale,
        );
        const a2 = projectPoint(
            rotatePoint([i * 0.65, -0.5, 1.4], PREVIEW_YAW, PREVIEW_PITCH),
            cx,
            cy,
            scale,
        );
        gridLines.push(
            `M${a1[0].toFixed(1)},${a1[1].toFixed(1)} L${a2[0].toFixed(1)},${a2[1].toFixed(1)}`,
        );

        const b1 = projectPoint(
            rotatePoint([-1.4, -0.5, i * 0.65], PREVIEW_YAW, PREVIEW_PITCH),
            cx,
            cy,
            scale,
        );
        const b2 = projectPoint(
            rotatePoint([1.4, -0.5, i * 0.65], PREVIEW_YAW, PREVIEW_PITCH),
            cx,
            cy,
            scale,
        );
        gridLines.push(
            `M${b1[0].toFixed(1)},${b1[1].toFixed(1)} L${b2[0].toFixed(1)},${b2[1].toFixed(1)}`,
        );
    }

    const frontVertexSet = new Set<number>();
    for (const item of cube.ordered) {
        if (item.front) {
            for (const idx of item.face.indices) frontVertexSet.add(idx);
        }
    }

    return (
        <div className="settings-model-preview" aria-hidden="true">
            <svg viewBox={`0 0 ${width} ${height}`} role="presentation">
                <path
                    d={gridLines.join(" ")}
                    fill="none"
                    stroke="#cfd8dd"
                    strokeWidth="1"
                />
                {opacity > 0 ? (
                    <>
                        {cube.ordered
                            .filter((item) => !item.front)
                            .map((item, idx) => (
                                <polygon
                                    key={`back-${idx}`}
                                    points={item.pts
                                        .map(
                                            (p) =>
                                                `${p[0].toFixed(2)},${p[1].toFixed(2)}`,
                                        )
                                        .join(" ")}
                                    fill={item.face.shade}
                                    fillOpacity={opacity * 0.65}
                                />
                            ))}
                        {CUBE_EDGES.filter(
                            ([a, b]) =>
                                !(frontVertexSet.has(a) && frontVertexSet.has(b)),
                        ).map(([a, b], idx) => {
                            const p1 = cube.projected[a];
                            const p2 = cube.projected[b];
                            return (
                                <line
                                    key={`back-edge-${idx}`}
                                    x1={p1[0]}
                                    y1={p1[1]}
                                    x2={p2[0]}
                                    y2={p2[1]}
                                    stroke="#31414d"
                                    strokeOpacity={edgeOpacity * 0.3}
                                    strokeWidth="1"
                                    strokeDasharray="3 2"
                                />
                            );
                        })}
                        {cube.ordered
                            .filter((item) => item.front)
                            .map((item, idx) => (
                                <polygon
                                    key={`front-${idx}`}
                                    points={item.pts
                                        .map(
                                            (p) =>
                                                `${p[0].toFixed(2)},${p[1].toFixed(2)}`,
                                        )
                                        .join(" ")}
                                    fill={item.face.shade}
                                    fillOpacity={opacity}
                                />
                            ))}
                        {CUBE_EDGES.filter(
                            ([a, b]) =>
                                frontVertexSet.has(a) && frontVertexSet.has(b),
                        ).map(([a, b], idx) => {
                            const p1 = cube.projected[a];
                            const p2 = cube.projected[b];
                            return (
                                <line
                                    key={`front-edge-${idx}`}
                                    x1={p1[0]}
                                    y1={p1[1]}
                                    x2={p2[0]}
                                    y2={p2[1]}
                                    stroke="#31414d"
                                    strokeOpacity={edgeOpacity}
                                    strokeWidth="1.25"
                                    strokeLinecap="round"
                                />
                            );
                        })}
                    </>
                ) : null}
            </svg>
        </div>
    );
}
