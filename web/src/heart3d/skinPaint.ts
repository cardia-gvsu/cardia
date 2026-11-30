// The colour a real model's texture paints at each vertex (r, g, b per vertex, 0–255), so the cut-open
// heart's labelling (realSkin.ts) can tell its blue vessels and white valves from the muscle. Needs a
// 2D canvas; returns null where there is none (tests, a texture that failed to load).

import type * as THREE from 'three';

export function vertexPaint(geometry: THREE.BufferGeometry, material: THREE.Material | THREE.Material[]): Uint8Array | null {
  try {
    const map = ((Array.isArray(material) ? material[0] : material) as THREE.MeshStandardMaterial).map;
    const uv = geometry.getAttribute('uv');
    const img = map?.image as CanvasImageSource & { width: number; height: number } | undefined;
    if (!map || !uv || !img?.width || typeof document === 'undefined') return null;
    const canvas = document.createElement('canvas');
    canvas.width = img.width;
    canvas.height = img.height;
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    if (!ctx) return null;
    ctx.drawImage(img, 0, 0);
    const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    const out = new Uint8Array(uv.count * 3);
    for (let i = 0; i < uv.count; i++) {
      let u = uv.getX(i) % 1;
      let v = uv.getY(i) % 1;
      if (u < 0) u += 1;
      if (v < 0) v += 1;
      const x = Math.min(canvas.width - 1, Math.floor(u * canvas.width));
      const y = Math.min(canvas.height - 1, Math.floor((map.flipY ? 1 - v : v) * canvas.height));
      const k = (y * canvas.width + x) * 4;
      out[i * 3] = data[k];
      out[i * 3 + 1] = data[k + 1];
      out[i * 3 + 2] = data[k + 2];
    }
    return out;
  } catch {
    return null;
  }
}
