import assert from "node:assert/strict";
import test from "node:test";
import { PerspectiveCamera, Vector3 } from "three";
import { OrbitControls } from "three-stdlib";
import { applyCameraPreset, classifyCameraView } from "../src/viewportCamera.ts";

test("orbiting after top view and fit keeps the ground level", () => {
    const camera = new PerspectiveCamera(42, 1.5, 0.1, 100);
    const center: [number, number, number] = [2, 0.5, -1];
    applyCameraPreset(camera, "top", center, 4);
    const controls = new OrbitControls(camera);
    controls.target.set(...center);
    controls.minPolarAngle = 0.03;
    controls.maxPolarAngle = Math.PI - 0.03;
    controls.update();

    // Fit moves the camera along its current viewing direction, then orbits
    // must still use the world's vertical axis rather than a tilted one.
    const direction = camera.getWorldDirection(new Vector3());
    camera.position.copy(new Vector3(...center).addScaledVector(direction, -8));
    camera.lookAt(...center);
    controls.update();
    controls.setPolarAngle(0.8);
    controls.setAzimuthalAngle(1.1);
    camera.updateMatrixWorld();

    assert.deepEqual(camera.up.toArray(), [0, 1, 0]);
    assert.ok(Math.abs(new Vector3().setFromMatrixColumn(camera.matrixWorld, 0).y) < 1e-10);
    assert.ok(Math.abs(camera.position.x - center[0]) > 1);
    assert.ok(Math.abs(camera.position.z - center[2]) > 1);
});

test("each camera preset restores the same vertical axis", () => {
    const camera = new PerspectiveCamera();
    for (const preset of ["top", "front", "side", "isometric"] as const) {
        camera.up.set(0, 0, -1);
        applyCameraPreset(camera, preset, [1, 2, 3], 4);
        assert.deepEqual(camera.up.toArray(), [0, 1, 0]);
        assert.ok(camera.position.distanceTo(new Vector3(1, 2, 3)) > 0);
    }
});

test("recognizes top and both opposing sides without treating the bottom as top", () => {
    assert.equal(classifyCameraView({ x: 0.1, y: 1, z: 0.1 }), "top");
    assert.equal(classifyCameraView({ x: 0, y: -1, z: 0 }), "isometric");
    assert.equal(classifyCameraView({ x: 0.1, y: 0.1, z: 1 }), "front");
    assert.equal(classifyCameraView({ x: 0.1, y: 0.1, z: -1 }), "front");
    assert.equal(classifyCameraView({ x: 1, y: 0.1, z: 0.1 }), "side");
    assert.equal(classifyCameraView({ x: -1, y: 0.1, z: 0.1 }), "side");
    assert.equal(classifyCameraView({ x: 1, y: 1, z: 1 }), "isometric");
});

test("view hysteresis prevents flicker at the boundary", () => {
    const direction = (degrees: number) => ({
        x: Math.sin(degrees * Math.PI / 180), y: Math.cos(degrees * Math.PI / 180), z: 0,
    });
    assert.equal(classifyCameraView(direction(24), "isometric"), "top");
    assert.equal(classifyCameraView(direction(28), "top"), "top");
    assert.equal(classifyCameraView(direction(28), "isometric"), "isometric");
    assert.equal(classifyCameraView(direction(33), "top"), "isometric");
});

test("orbit control changes identify views without moving the camera", () => {
    const camera = new PerspectiveCamera();
    applyCameraPreset(camera, "isometric", [0, 0, 0], 4);
    const controls = new OrbitControls(camera);
    let detected = classifyCameraView(camera.position);
    controls.addEventListener("change", () => {
        detected = classifyCameraView(camera.position.clone().sub(controls.target), detected);
    });
    controls.setPolarAngle(0.1);
    assert.equal(detected, "top");
    controls.setPolarAngle(Math.PI / 2);
    controls.setAzimuthalAngle(Math.PI / 2);
    assert.equal(detected, "side");
    controls.setAzimuthalAngle(Math.PI);
    assert.equal(detected, "front");
    controls.setPolarAngle(Math.PI - 0.1);
    assert.equal(detected, "isometric");
});

test("selecting a preset again restores its position after a free orbit", () => {
    const camera = new PerspectiveCamera();
    const center: [number, number, number] = [0, 0, 0];
    applyCameraPreset(camera, "front", center, 4);
    const expected = camera.position.clone();
    const controls = new OrbitControls(camera);
    controls.setAzimuthalAngle(0.3);
    assert.notDeepEqual(camera.position.toArray(), expected.toArray());
    applyCameraPreset(camera, "front", center, 4);
    assert.deepEqual(camera.position.toArray(), expected.toArray());
});
