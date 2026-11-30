// Dividing a real model's surface into regions that follow its own shape: seed points for each region,
// grown over the surface (shortest paths along its triangles), where crossing a concave crease (a groove
// or the fold where a vessel leaves the heart) costs much more than moving over a smooth stretch. Two
// regions grown from either side of a groove therefore meet in it. Pure geometry: no three.js scene.

/** The model's surface as a graph: vertices welded where the file split them (UV seams). */
export interface Surface {
  /** Each vertex of the geometry → its welded node. */
  nodeOf: Int32Array;
  /** Node positions (x, y, z), in whatever frame the positions were given. */
  pos: Float32Array;
  /** Per node: how concave the surface is there, 0 (flat or convex) to about 1 (a sharp valley). */
  concavity: Float32Array;
  /** Adjacency in CSR form: neighbours of node i are adj[start[i] .. start[i + 1]). */
  start: Int32Array;
  adj: Int32Array;
  /** Cost of each adjacency entry (length, raised where the edge crosses a concave crease). */
  cost: Float32Array;
  /** Length of each adjacency entry. */
  len: Float32Array;
}

/** Build the surface graph from positions (x, y, z per vertex) and triangle indices. `crease` is how
 *  much a fully concave edge costs on top of its length (as a multiple of it). */
export function buildSurface(positions: ArrayLike<number>, index: ArrayLike<number>, crease = 40): Surface {
  const n = positions.length / 3;
  // Weld: the same position (to about a hundred-thousandth of the model's size) is the same node.
  let span = 0;
  for (let i = 0; i < positions.length; i++) span = Math.max(span, Math.abs(positions[i]));
  const q = (span || 1) * 1e-5;
  const nodeOf = new Int32Array(n);
  const seen = new Map<string, number>();
  const pts: number[] = [];
  for (let i = 0; i < n; i++) {
    const k = `${Math.round(positions[i * 3] / q)},${Math.round(positions[i * 3 + 1] / q)},${Math.round(positions[i * 3 + 2] / q)}`;
    let node = seen.get(k);
    if (node === undefined) {
      node = pts.length / 3;
      seen.set(k, node);
      pts.push(positions[i * 3], positions[i * 3 + 1], positions[i * 3 + 2]);
    }
    nodeOf[i] = node;
  }
  const m = pts.length / 3;
  const pos = new Float32Array(pts);
  const P = (a: number, k: number) => pos[a * 3 + k];

  // Faces on welded nodes, their normals and centroids.
  const tri: number[] = [];
  for (let t = 0; t + 2 < index.length; t += 3) {
    const a = nodeOf[index[t]];
    const b = nodeOf[index[t + 1]];
    const c = nodeOf[index[t + 2]];
    if (a !== b && b !== c && a !== c) tri.push(a, b, c);
  }
  const f = tri.length / 3;
  const fn = new Float32Array(f * 3);
  const fc = new Float32Array(f * 3);
  for (let t = 0; t < f; t++) {
    const [a, b, c] = [tri[t * 3], tri[t * 3 + 1], tri[t * 3 + 2]];
    const ux = P(b, 0) - P(a, 0), uy = P(b, 1) - P(a, 1), uz = P(b, 2) - P(a, 2);
    const vx = P(c, 0) - P(a, 0), vy = P(c, 1) - P(a, 1), vz = P(c, 2) - P(a, 2);
    let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
    const l = Math.hypot(nx, ny, nz) || 1;
    nx /= l; ny /= l; nz /= l;
    fn.set([nx, ny, nz], t * 3);
    for (let k = 0; k < 3; k++) fc[t * 3 + k] = (P(a, k) + P(b, k) + P(c, k)) / 3;
  }

  // Edges and the faces on each side.
  const edgeFaces = new Map<number, number[]>();
  const key = (a: number, b: number) => (a < b ? a * m + b : b * m + a);
  for (let t = 0; t < f; t++) {
    for (let e = 0; e < 3; e++) {
      const a = tri[t * 3 + e];
      const b = tri[t * 3 + ((e + 1) % 3)];
      const k = key(a, b);
      const list = edgeFaces.get(k);
      if (list) list.push(t);
      else edgeFaces.set(k, [t]);
    }
  }
  // An edge's concavity: the bend between its two faces, counted only where it folds inwards.
  const edges: [number, number, number][] = [];
  const nodeConc = new Float32Array(m);
  const nodeDeg = new Float32Array(m);
  for (const [k, faces] of edgeFaces) {
    const a = Math.floor(k / m);
    const b = k % m;
    let conc = 0;
    if (faces.length === 2) {
      const [t1, t2] = faces;
      const dot = fn[t1 * 3] * fn[t2 * 3] + fn[t1 * 3 + 1] * fn[t2 * 3 + 1] + fn[t1 * 3 + 2] * fn[t2 * 3 + 2];
      // Valley when face 2's centre lies on the side face 1's normal points to.
      const side =
        (fc[t2 * 3] - fc[t1 * 3]) * fn[t1 * 3] + (fc[t2 * 3 + 1] - fc[t1 * 3 + 1]) * fn[t1 * 3 + 1] + (fc[t2 * 3 + 2] - fc[t1 * 3 + 2]) * fn[t1 * 3 + 2];
      if (side > 0) conc = Math.min(1, (1 - dot) * 4);
    }
    edges.push([a, b, conc]);
    nodeConc[a] += conc;
    nodeConc[b] += conc;
    nodeDeg[a]++;
    nodeDeg[b]++;
  }
  const concavity = new Float32Array(m);
  for (let i = 0; i < m; i++) concavity[i] = nodeDeg[i] ? nodeConc[i] / nodeDeg[i] : 0;
  // The toll for passing through a node: the sharpest valley among its edges. The concave edges run
  // along a groove, so a path across it pays on the edges into and out of the groove's nodes.
  const toll = new Float32Array(m);
  for (const [a, b, conc] of edges) {
    toll[a] = Math.max(toll[a], conc);
    toll[b] = Math.max(toll[b], conc);
  }

  const startArr = new Int32Array(m + 1);
  for (const [a, b] of edges) {
    startArr[a + 1]++;
    startArr[b + 1]++;
  }
  for (let i = 0; i < m; i++) startArr[i + 1] += startArr[i];
  const fill = startArr.slice(0, m);
  const adj = new Int32Array(edges.length * 2);
  const cost = new Float32Array(edges.length * 2);
  const len = new Float32Array(edges.length * 2);
  for (const [a, b, conc] of edges) {
    const l = Math.hypot(P(a, 0) - P(b, 0), P(a, 1) - P(b, 1), P(a, 2) - P(b, 2));
    // The edge's own bend, or the toll of the groove it steps into or out of.
    const c = Math.max(conc, (toll[a] + toll[b]) / 2);
    const w = l * (1 + crease * c * c);
    for (const [from, to] of [
      [a, b],
      [b, a],
    ]) {
      const s = fill[from]++;
      adj[s] = to;
      cost[s] = w;
      len[s] = l;
    }
  }
  return { nodeOf, pos, concavity, start: startArr, adj, cost, len };
}

/** A binary min-heap of (key, node), for the shortest paths below. */
class Heap {
  private keys: number[] = [];
  private items: number[] = [];
  get size() {
    return this.items.length;
  }
  push(k: number, v: number) {
    this.keys.push(k);
    this.items.push(v);
    let i = this.items.length - 1;
    while (i > 0) {
      const p = (i - 1) >> 1;
      if (this.keys[p] <= this.keys[i]) break;
      [this.keys[p], this.keys[i]] = [this.keys[i], this.keys[p]];
      [this.items[p], this.items[i]] = [this.items[i], this.items[p]];
      i = p;
    }
  }
  pop(): [number, number] {
    const top: [number, number] = [this.keys[0], this.items[0]];
    const k = this.keys.pop() as number;
    const v = this.items.pop() as number;
    if (this.items.length) {
      this.keys[0] = k;
      this.items[0] = v;
      let i = 0;
      for (;;) {
        const l = i * 2 + 1;
        const r = l + 1;
        let s = i;
        if (l < this.items.length && this.keys[l] < this.keys[s]) s = l;
        if (r < this.items.length && this.keys[r] < this.keys[s]) s = r;
        if (s === i) break;
        [this.keys[s], this.keys[i]] = [this.keys[i], this.keys[s]];
        [this.items[s], this.items[i]] = [this.items[i], this.items[s]];
        i = s;
      }
    }
    return top;
  }
}

/** The node nearest a point. */
export function nearestNode(s: Surface, x: number, y: number, z: number): number {
  let best = 0;
  let bestD = Infinity;
  for (let i = 0; i < s.pos.length / 3; i++) {
    const d = (s.pos[i * 3] - x) ** 2 + (s.pos[i * 3 + 1] - y) ** 2 + (s.pos[i * 3 + 2] - z) ** 2;
    if (d < bestD) {
      bestD = d;
      best = i;
    }
  }
  return best;
}

/** Grow regions from seed nodes: every node takes the label of the seed it is cheapest to reach.
 *  `allowed(node, label)` can keep a label out of some nodes. Returns the label per node (-1: none)
 *  and the cost of reaching it. `useLength` measures plain distance along the surface instead. */
export function grow(
  s: Surface,
  seeds: { node: number; label: number }[],
  { allowed, useLength = false, limit = Infinity }: { allowed?: (node: number, label: number) => boolean; useLength?: boolean; limit?: number } = {},
): { label: Int32Array; dist: Float64Array } {
  const m = s.pos.length / 3;
  const label = new Int32Array(m).fill(-1);
  // Float64, like the heap's keys: a Float32 copy could round below the key and the node would then
  // look stale when popped and never be expanded.
  const dist = new Float64Array(m).fill(Infinity);
  const heap = new Heap();
  for (const { node, label: l } of seeds) {
    if (dist[node] > 0) {
      dist[node] = 0;
      label[node] = l;
      heap.push(0, node);
    }
  }
  const w = useLength ? s.len : s.cost;
  while (heap.size) {
    const [d, i] = heap.pop();
    if (d > dist[i]) continue;
    for (let e = s.start[i]; e < s.start[i + 1]; e++) {
      const j = s.adj[e];
      const nd = d + w[e];
      if (nd < dist[j] && nd <= limit && (!allowed || allowed(j, label[i]))) {
        dist[j] = nd;
        label[j] = label[i];
        heap.push(nd, j);
      }
    }
  }
  return { label, dist };
}
