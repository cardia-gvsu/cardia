// Where each real heart (realHeart.ts) sits in the heart frame of model.ts (apex at y = 0, base at
// y = H, front towards +z). Tuned by eye against model.ts. Kept apart so the skin's labelling
// (skinParts.ts, realSkin.ts) and the 3D view (Heart3D.tsx) share one placement.

import * as THREE from 'three';

export const SKIN_ALIGN: Record<'realistic' | 'interior', THREE.Matrix4> = {
  realistic: new THREE.Matrix4().compose(
    new THREE.Vector3(0.15, 1.76, -0.12),
    new THREE.Quaternion().setFromEuler(new THREE.Euler(0, 0, THREE.MathUtils.degToRad(-12))),
    new THREE.Vector3(2.25, 2.25, 2.25),
  ),
  interior: new THREE.Matrix4().compose(
    new THREE.Vector3(0, 1.55, 0),
    new THREE.Quaternion().setFromEuler(new THREE.Euler(0, -Math.PI / 2, 0, 'ZYX')),
    new THREE.Vector3(3.2, 3.2, 3.2),
  ),
};
