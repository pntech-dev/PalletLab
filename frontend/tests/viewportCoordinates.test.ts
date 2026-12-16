import assert from "node:assert/strict";
import test from "node:test";
import { DoubleSide, BoxGeometry, Group, Mesh, MeshBasicMaterial, Raycaster, Vector3 } from "three";
import { acceleratedRaycast, MeshBVH } from "three-mesh-bvh";
import { reflectSceneBounds, reflectScenePoint } from "../src/viewportCoordinates.ts";

test("STEP coordinates retain handedness in the displayed viewport", () => {
    // The STEP importer maps XYZ to XZY; the scene maps XZY to XZ(-Y).
    const toViewport = ([x, y, z]: [number, number, number]) =>
        new Vector3(...reflectScenePoint([x, z, y]));
    const x = toViewport([1, 0, 0]);
    const y = toViewport([0, 1, 0]);
    const z = toViewport([0, 0, 1]);
    assert.equal(x.clone().cross(y).dot(z), 1);
});

test("reflected scene bounds and pointer coordinates remain aligned", () => {
    const bounds = reflectSceneBounds({ center: [2, 3, 5], min: [0, 1, 2], max: [4, 5, 8], span: 6 });
    assert.deepEqual(bounds.center, [2, 3, -5]);
    assert.deepEqual(bounds.min, [0, 1, -8]);
    assert.deepEqual(bounds.max, [4, 5, -2]);
    assert.deepEqual(reflectScenePoint(reflectScenePoint([2, 3, 5])), [2, 3, 5]);
});

test("raycasting a reflected beam reaches the original selectable face", () => {
    const scene = new Group();
    scene.scale.set(1, 1, -1);
    const beam = new Mesh(new BoxGeometry(1, 1, 1), new MeshBasicMaterial({ side: DoubleSide }));
    beam.position.set(0, 0, 2);
    scene.add(beam);
    scene.updateMatrixWorld(true);
    const ray = new Raycaster(new Vector3(0, 0, -5), new Vector3(0, 0, 1));
    const hit = ray.intersectObject(beam)[0];
    assert.ok(hit);
    assert.deepEqual(reflectScenePoint(hit.point.toArray()), [0, 0, 2.5]);
    assert.equal(hit.face?.normal.z, 1);
    beam.geometry.dispose();
    beam.material.dispose();
});

test("accelerated STEP picking retains the triangle index under the scene transform", () => {
    const scene = new Group();
    scene.scale.set(1, 1, -1);
    const geometry = new BoxGeometry(1, 1, 1);
    geometry.boundsTree = new MeshBVH(geometry, { indirect: true });
    const model = new Mesh(geometry, new MeshBasicMaterial({ side: DoubleSide }));
    model.raycast = acceleratedRaycast;
    model.position.z = 2;
    scene.add(model);
    scene.updateMatrixWorld(true);
    const ray = new Raycaster(new Vector3(0.1, 0.1, -5), new Vector3(0, 0, 1));
    const hit = ray.intersectObject(model)[0];
    assert.ok(hit);
    assert.ok(hit.faceIndex !== undefined && hit.faceIndex !== null);
    assert.ok(hit.faceIndex >= 8 && hit.faceIndex <= 9); // local +Z face
    geometry.dispose();
    model.material.dispose();
});
