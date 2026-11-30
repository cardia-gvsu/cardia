import { describe, expect, it } from 'vitest';
import { buildSurface, grow, nearestNode } from './surfaceRegions';

/** A grid of quads over (u, v) in [0, 1]², placed by `at`, as positions and triangle indices. */
function sheet(n: number, at: (u: number, v: number) => [number, number, number], into: { pos: number[]; index: number[] }) {
  const first = into.pos.length / 3;
  for (let j = 0; j <= n; j++) for (let i = 0; i <= n; i++) into.pos.push(...at(i / n, j / n));
  const id = (i: number, j: number) => first + j * (n + 1) + i;
  for (let j = 0; j < n; j++)
    for (let i = 0; i < n; i++) into.index.push(id(i, j), id(i + 1, j), id(i + 1, j + 1), id(i, j), id(i + 1, j + 1), id(i, j + 1));
}

/** An L folded inwards: a floor (z = 0, facing +z) and a wall (x = 0, facing +x) meeting in a valley. */
function valley(n = 20) {
  const mesh = { pos: [] as number[], index: [] as number[] };
  sheet(n, (u, v) => [u, v, 0], mesh);
  sheet(n, (u, v) => [0, u, v], mesh);
  return mesh;
}

describe('dividing a surface by its shape', () => {
  it('welds the two sheets where they meet and finds the valley between them', () => {
    const { pos, index } = valley();
    const s = buildSurface(pos, index);
    expect(s.pos.length / 3).toBe(2 * 21 * 21 - 21);
    const fold = nearestNode(s, 0, 0.5, 0);
    const flat = nearestNode(s, 0.5, 0.5, 0);
    expect(s.concavity[fold]).toBeGreaterThan(0.3);
    expect(s.concavity[flat]).toBe(0);
  });

  it('lets two regions meet in the valley, not halfway between their seeds', () => {
    const { pos, index } = valley();
    // The floor's seed is far from the fold, the wall's close to it.
    const run = (crease: number) => {
      const s = buildSurface(pos, index, crease);
      const { label } = grow(s, [
        { node: nearestNode(s, 0.9, 0.5, 0), label: 0 },
        { node: nearestNode(s, 0, 0.5, 0.15), label: 1 },
      ]);
      let floorTakenByWall = 0;
      for (let i = 0; i < s.pos.length / 3; i++) if (s.pos[i * 3] > 0.06 && s.pos[i * 3 + 2] === 0 && label[i] === 1) floorTakenByWall++;
      return floorTakenByWall;
    };
    expect(run(0)).toBeGreaterThan(20); // by distance alone, the wall's region spills onto the floor
    expect(run(40)).toBe(0); // with the valley costing more, it stops at the fold
  });

  it('reaches every point of a connected surface, whatever its edge lengths', () => {
    // Uneven spacing: path lengths that do not round-trip through 32-bit floats.
    const mesh = { pos: [] as number[], index: [] as number[] };
    let seed = 7;
    const jitter = () => ((seed = (seed * 16807) % 2147483647) / 2147483647 - 0.5) * 0.004;
    sheet(80, (u, v) => [u + jitter(), v + jitter(), Math.sin(u * 7) * 0.05], mesh);
    const s = buildSurface(mesh.pos, mesh.index);
    const { label } = grow(s, [{ node: 0, label: 3 }]);
    expect(Array.from(label).every((l) => l === 3)).toBe(true);
  });
});
