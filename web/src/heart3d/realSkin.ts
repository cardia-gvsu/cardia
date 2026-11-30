// The parts of the realistic heart (realHeart.ts, "Realistic Human Heart" by neshallads), from its own
// shape. Seed points on each part, picked on the model (in the heart frame of model.ts, via
// skinAlign.ts), are grown over its surface (surfaceRegions.ts): a vessel's region stops at the fold
// where it leaves the heart, and the chambers meet in the grooves between them. The model's surface
// is smooth where the ventricles meet, so the two grooves there (front and back), traced on its texture
// where the fat and the coronary arteries run, are drawn in as walls.
//
// The coronary arteries then lie where the anatomy puts them: the left anterior descending (LAD) in the
// front groove, the right coronary artery (RCA) between the right atrium and ventricle and on down the
// back groove, the circumflex (LCx) between the left atrium and ventricle. The territories each supplies
// are the stretches of ventricle nearest each artery; the base is the band round the groove between the
// atria and the ventricles; the apex is the tip.
//
// The model has no inferior vena cava, so nothing is labelled as one.

import { type Surface, buildSurface, grow, nearestNode } from './surfaceRegions';

type Pt = readonly [number, number, number];

/** Seed points per part (heart frame). Chosen on the model's views; see the file header. */
const SEEDS: Record<string, Pt[]> = {
  svc: [[-0.2, 3.48, 0.44], [-0.2, 3.2, 0.27], [-0.22, 2.97, 0.26]],
  aorta: [
    [0.19, 3.15, 0.25], [0.52, 3.2, 0.15], [0.89, 3.06, -0.25], [1.1, 2.8, -0.6], [0.65, 3.44, -0.11], [0.93, 3.35, -0.4], [1.09, 3.21, -0.68],
    [0.01, 2.8, 0.59], [-0.05, 2.55, 0.65], [0.8, 2.97, -0.84], [1.08, 2.8, -0.96], [1.08, 3.24, -0.81], [0.91, 3.39, -0.5], [0.66, 3.43, -0.24],
  ],
  // The trunk, its left branch to the cut end, and the right branch passing under the arch.
  'pulmonary-trunk': [[0.33, 2.36, 0.77], [0.61, 2.58, 0.61], [0.99, 2.54, 0.41], [1.34, 2.4, 0.19], [1.31, 2.4, -0.14], [0.52, 2.82, -0.42], [0.29, 3, -0.51], [0.09, 3.15, -0.46]],
  rv: [[0.05, 1.88, 0.9], [-0.16, 1.84, 0.91], [-0.6, 1.47, 0.81], [-0.46, 1.01, 0.79], [-0.23, 0.63, 0.65], [-0.79, 1.1, 0.65], [-0.69, 1.29, -0.79], [-0.94, 0.87, 0], [-0.74, 0.63, 0.23]],
  ra: [[-0.69, 2.5, 0.41], [-0.88, 2.13, 0.56], [-0.46, 2.4, 0.66], [-0.83, 2.36, -0.63], [-0.77, 2.59, 0.14], [-0.88, 2.36, 0.33], [-0.87, 2.5, -0.23]],
  lv: [[0.71, 1.01, 0.53], [0.86, 1.47, 0.47], [0.61, 0.45, 0.27], [0.19, 0.14, 0.34], [0.66, 1.1, -0.79], [0.43, 0.63, -0.69], [0.91, 0.87, 0], [0.64, 0.54, 0.33], [0.77, 0.54, -0.33]],
  la: [
    [0.8, 1.94, 0.49], [0.9, 1.66, 0.43], [0.24, 2.5, -0.82], [0.43, 2.36, -0.86], [-0.04, 2.57, -0.78], [0.9, 2.02, -0.75], [0.46, 2.5, -0.79],
    [-0.55, 2.52, -0.72], [-0.13, 2.07, -0.9], [-0.6, 2.07, -0.86], [1.07, 2.13, -0.51], [1.02, 2.03, 0.14],
  ],
  'pulmonary-veins': [[0.68, 2.27, -0.99], [-0.34, 2.36, -0.99], [-0.5, 2.29, -0.91]],
};

/** The groove between the ventricles on the front: the LAD's course, from the left main to the apex,
 *  traced on the model's texture (the artery's dark line down through the fat) and put on its surface. */
export const FRONT_GROOVE: Pt[] = [
  [0.385, 1.84, 0.72], [0.4, 1.8, 0.748], [0.44, 1.7, 0.784], [0.43, 1.6, 0.818], [0.41, 1.48, 0.823], [0.38, 1.34, 0.8], [0.32, 1.25, 0.803], [0.27, 1.2, 0.812],
  [0.19, 1.09, 0.817], [0.1, 0.96, 0.814], [0.03, 0.88, 0.8], [-0.03, 0.77, 0.758], [-0.09, 0.67, 0.706], [-0.1, 0.51, 0.616], [-0.1, 0.4, 0.547],
  [-0.07, 0.22, 0.418], [0.01, 0.04, 0.223],
];
/** The groove between the ventricles on the back. The RCA's descending branch runs most of its way. */
const BACK_GROOVE: Pt[] = [[-0.13, 1.89, -0.88], [-0.09, 1.57, -0.94], [-0.02, 1.19, -0.9], [0.05, 0.82, -0.79], [0.1, 0.35, -0.55], [0.12, 0.04, -0.3]];
const BACK_ARTERY_POINTS = 4;

const CREASE = 40; // a fully concave edge costs this many times its length on top
const WALL = 0.045; // the grooves' walls: this close to a groove line
const WALL_COST = 25;
const ARTERY = 0.06; // an artery's half-width
const AV_BAND = 0.05; // the RCA and LCx: this far either side of the groove between atrium and ventricle
const BASE_BAND = 0.14;
const APEX = 0.36;
const LEFT_MAIN = 0.11;
/** The right ventricle is the RCA's, but for this strip beside the LAD. */
const LAD_ON_RV = 0.16;

export const REAL_PARTS = ['lv', 'rv', 'ra', 'la', 'aorta', 'pulmonary-trunk', 'svc', 'pulmonary-veins', 'lad', 'lcx', 'rca', 'left-main'] as const;
export type RealPart = (typeof REAL_PARTS)[number];
export const REAL_FLAGS = ['lad-territory', 'lcx-territory', 'rca-territory', 'base', 'apex'] as const;
export type RealFlag = (typeof REAL_FLAGS)[number];

export interface RealLabels {
  /** Per vertex: index into REAL_PARTS, or -1. */
  part: Int8Array;
  /** Per vertex: bit k set for REAL_FLAGS[k]. */
  flags: Uint8Array;
  /** Per vertex: how far inside the LAD's territory, smoothly: 0.5 on its edge, 1 well inside, 0 well
   *  outside. Lets a blocked LAD's starved muscle have a soft edge however coarse the mesh. */
  ladWeight?: Float32Array;
}

/** How far either side of the LAD territory's edge its weight ramps (see RealLabels.ladWeight). */
const LAD_EDGE = 0.16;

function lineDistance(x: number, y: number, z: number, line: readonly Pt[]): number {
  let best = Infinity;
  for (let k = 0; k + 1 < line.length; k++) {
    const [a, b] = [line[k], line[k + 1]];
    const abx = b[0] - a[0], aby = b[1] - a[1], abz = b[2] - a[2];
    const apx = x - a[0], apy = y - a[1], apz = z - a[2];
    const t = Math.max(0, Math.min(1, (apx * abx + apy * aby + apz * abz) / (abx * abx + aby * aby + abz * abz || 1)));
    best = Math.min(best, Math.hypot(apx - t * abx, apy - t * aby, apz - t * abz));
  }
  return best;
}

function nearLine(s: Surface, line: readonly Pt[], r: number): Uint8Array {
  const m = s.pos.length / 3;
  const out = new Uint8Array(m);
  for (let i = 0; i < m; i++) out[i] = lineDistance(s.pos[i * 3], s.pos[i * 3 + 1], s.pos[i * 3 + 2], line) < r ? 1 : 0;
  return out;
}

/** Each node takes the label most of its neighbours have (twice), so borders lose their specks. */
function smooth(s: Surface, label: Int32Array, passes = 2): Int32Array {
  let cur = label;
  const m = s.pos.length / 3;
  for (let p = 0; p < passes; p++) {
    const next = cur.slice();
    for (let i = 0; i < m; i++) {
      const votes = new Map<number, number>([[cur[i], 1]]);
      for (let e = s.start[i]; e < s.start[i + 1]; e++) votes.set(cur[s.adj[e]], (votes.get(cur[s.adj[e]]) ?? 0) + 1);
      let best = cur[i];
      let bestN = 0;
      for (const [l, n] of votes) if (n > bestN || (n === bestN && l === cur[i])) [best, bestN] = [l, n];
      next[i] = best;
    }
    cur = next;
  }
  return cur;
}

/** Label every vertex of the realistic heart. `hp`: its positions in the heart frame (x, y, z per
 *  vertex); `index`: its triangles. Deterministic, and about a tenth of a second. */
export function labelRealHeart(hp: Float32Array, index: ArrayLike<number>): RealLabels {
  const s = buildSurface(hp, index, CREASE);
  const m = s.pos.length / 3;
  const P = (name: RealPart) => REAL_PARTS.indexOf(name);

  // The chambers and vessels, grown from their seeds; the grooves between the ventricles are walls.
  const wall = nearLine(s, FRONT_GROOVE, WALL);
  const wall2 = nearLine(s, BACK_GROOVE, WALL);
  const cost = s.cost.slice();
  for (let i = 0; i < m; i++)
    for (let e = s.start[i]; e < s.start[i + 1]; e++) if (wall[i] || wall2[i] || wall[s.adj[e]] || wall2[s.adj[e]]) cost[e] *= WALL_COST;
  const seeds: { node: number; label: number }[] = [];
  for (const [name, points] of Object.entries(SEEDS)) for (const p of points) seeds.push({ node: nearestNode(s, p[0], p[1], p[2]), label: P(name as RealPart) });
  const region = smooth(s, grow({ ...s, cost }, seeds).label);

  // The coronary arteries.
  const part = region.slice();
  const ventricle = (i: number) => region[i] === P('lv') || region[i] === P('rv');
  const front = nearLine(s, FRONT_GROOVE, ARTERY);
  const back = nearLine(s, BACK_GROOVE.slice(0, BACK_ARTERY_POINTS), ARTERY);
  for (let i = 0; i < m; i++) {
    if (!ventricle(i)) continue;
    if (front[i]) part[i] = P('lad');
    else if (back[i]) part[i] = P('rca');
  }
  // Either side of the groove between an atrium and its ventricle.
  const groove = (a: RealPart, b: RealPart, width: number): Uint8Array => {
    const [A, B] = [P(a), P(b)];
    const edge: { node: number; label: number }[] = [];
    for (let i = 0; i < m; i++) {
      if (region[i] !== A && region[i] !== B) continue;
      for (let e = s.start[i]; e < s.start[i + 1]; e++) {
        const j = s.adj[e];
        if (region[j] !== region[i] && (region[j] === A || region[j] === B)) {
          edge.push({ node: i, label: 0 });
          break;
        }
      }
    }
    const { dist } = grow(s, edge, { useLength: true, limit: width, allowed: (j) => region[j] === A || region[j] === B });
    const out = new Uint8Array(m);
    for (let i = 0; i < m; i++) out[i] = dist[i] <= width ? 1 : 0;
    return out;
  };
  const rca = groove('ra', 'rv', AV_BAND);
  const lcx = groove('la', 'lv', AV_BAND);
  for (let i = 0; i < m; i++) {
    if (rca[i]) part[i] = P('rca');
    else if (lcx[i]) part[i] = P('lcx');
  }
  // The left main: the short trunk where the LAD and LCx part, at the top of the front groove.
  const [lx, ly, lz] = FRONT_GROOVE[0];
  for (let i = 0; i < m; i++) {
    const d = Math.hypot(s.pos[i * 3] - lx, s.pos[i * 3 + 1] - ly, s.pos[i * 3 + 2] - lz);
    if (d < LEFT_MAIN && (ventricle(i) || region[i] === P('la'))) part[i] = P('left-main');
  }

  // Territories: each stretch of ventricle goes to the artery nearest it along the surface.
  const sources: { node: number; label: number }[] = [];
  for (let i = 0; i < m; i++) {
    if (part[i] === P('lad') || part[i] === P('left-main')) sources.push({ node: i, label: 0 });
    else if (part[i] === P('lcx') && region[i] === P('lv')) sources.push({ node: i, label: 1 });
    else if (part[i] === P('rca') && ventricle(i)) sources.push({ node: i, label: 2 });
  }
  const territory = grow(s, sources, { useLength: true, allowed: (j) => ventricle(j) }).label;
  // The right ventricle's free wall is the RCA's, except the strip along the LAD.
  for (let i = 0; i < m; i++)
    if (region[i] === P('rv') && territory[i] !== 2 && lineDistance(s.pos[i * 3], s.pos[i * 3 + 1], s.pos[i * 3 + 2], FRONT_GROOVE) > LAD_ON_RV) territory[i] = 2;
  // The base: round the top of the ventricles, where the atria and the great arteries join them.
  const avEdge: { node: number; label: number }[] = [];
  const atrium = (i: number) => region[i] === P('ra') || region[i] === P('la');
  const artery = (i: number) => region[i] === P('aorta') || region[i] === P('pulmonary-trunk');
  for (let i = 0; i < m; i++) {
    if (!ventricle(i)) continue;
    for (let e = s.start[i]; e < s.start[i + 1]; e++) {
      const j = s.adj[e];
      if (atrium(j) || artery(j)) {
        avEdge.push({ node: i, label: 0 });
        break;
      }
    }
  }
  const base = grow(s, avEdge, { useLength: true, limit: BASE_BAND, allowed: (j) => ventricle(j) || atrium(j) || artery(j) }).dist;
  let low = 0;
  for (let i = 1; i < m; i++) if (s.pos[i * 3 + 1] < s.pos[low * 3 + 1]) low = i;

  // The LAD territory's weight: distance from its edge along the surface, either side.
  const inLad = (i: number) => ventricle(i) && territory[i] === 0;
  const ladEdge: { node: number; label: number }[] = [];
  for (let i = 0; i < m; i++)
    for (let e = s.start[i]; e < s.start[i + 1]; e++)
      if (inLad(i) !== inLad(s.adj[e])) {
        ladEdge.push({ node: i, label: 0 });
        break;
      }
  const fromEdge = grow(s, ladEdge, { useLength: true, limit: LAD_EDGE }).dist;

  // Per vertex.
  const n = s.nodeOf.length;
  const out: RealLabels = { part: new Int8Array(n), flags: new Uint8Array(n), ladWeight: new Float32Array(n) };
  for (let v = 0; v < n; v++) {
    const i = s.nodeOf[v];
    out.part[v] = part[i];
    let f = 0;
    if (ventricle(i) && territory[i] >= 0) f |= 1 << territory[i];
    if (base[i] <= BASE_BAND) f |= 1 << 3;
    if (Math.hypot(s.pos[i * 3] - s.pos[low * 3], s.pos[i * 3 + 1] - s.pos[low * 3 + 1], s.pos[i * 3 + 2] - s.pos[low * 3 + 2]) < APEX) f |= 1 << 4;
    out.flags[v] = f;
    const k = Math.min(1, fromEdge[i] / LAD_EDGE);
    (out.ladWeight as Float32Array)[v] = inLad(i) ? 0.5 + 0.5 * k : 0.5 - 0.5 * k;
  }
  return out;
}

// ---------------------------------------------------------------------------------------------
// The cut-open heart ("Human Heart Internal Structure 3D Model" by Haiqa Arif), opened from the front.
// It is painted by kind: veins and the pulmonary arteries blue, the valves and their cords grey-white.
// Its parts grow from seeds as above, and its paint keeps them apart: the venae cavae and the pulmonary
// trunk stay on blue, the valves on grey, and nothing else takes either.

const INTERIOR_SEEDS: Record<string, Pt[]> = {
  svc: [[-0.45, 2.71, -0.66], [-0.45, 2.3, -0.63], [-0.82, 2.33, -1.06]],
  ivc: [[-0.64, 0.54, -0.56], [-0.64, 0.17, -0.52]],
  // The ascending aorta, the arch and its branches, and the descending aorta behind the heart.
  aorta: [[0.27, 3.02, -0.54], [0.43, 2.95, -0.57], [-0.11, 2.52, -0.38], [0.41, 2.67, -0.43], [-0.26, 2.26, -0.4], [0.04, 2.75, -0.4], [0.12, 0.28, 0.48], [0.12, 0.06, 0.49]],
  'pulmonary-trunk': [[0, 2.22, -0.19], [0.3, 2.37, -0.05], [0.6, 2.46, 0.13], [0.81, 2.46, 0], [0, 1.89, -0.48], [0.07, 1.74, -0.53]],
  'pulmonary-veins': [[-1.06, 2, -0.38], [-1.11, 1.7, -0.39], [1.01, 2.15, -0.28], [1.11, 1.92, -0.22], [1.11, 1.77, -0.16]],
  // Inside, and on the outer back wall (painted blue, like the venae cavae it joins).
  ra: [[-0.64, 1.74, -0.85], [-0.82, 1.48, -0.79], [-0.45, 1.89, -0.88], [-0.93, 1.59, -0.62], [-0.32, 1.44, -0.39], [-0.93, 1.48, -0.74], [-0.86, 1.74, -0.7], [-0.78, 1.25, -0.85]],
  la: [[0.64, 1.89, -0.7], [0.86, 1.74, -0.66], [0.41, 2, -0.33], [0.82, 1.66, -0.75], [0.82, 1.89, -0.67], [0.56, 1.74, -0.8]],
  rv: [[-0.11, 1.14, 0], [-0.19, 0.88, -0.09], [-0.04, 0.77, 0.49], [-0.24, 1.29, -0.3], [-0.34, 0.8, -0.07], [-0.26, 0.62, 0.35]],
  septum: [[0.19, 1.14, 0.62], [0.28, 0.84, 1.04], [0.12, 1.29, 0.37]],
  lv: [[0.86, 1.14, 0.6], [0.75, 0.62, 1.13], [0.56, 0.51, 1.25], [1.01, 1.29, 0.4], [0.93, 0.84, 0.91], [0.93, 0.8, 0.18], [0.75, 0.51, 0.63], [1.01, 1.14, -0.48]],
  tricuspid: [[-0.56, 1.06, 0.03], [-0.41, 0.92, 0.4], [-0.73, 1.1, -0.05]],
  mitral: [[0.52, 1.29, 0.09], [0.54, 1.06, 0.55], [0.56, 1.38, -0.62]],
  'aortic-valve': [[0.02, 1.57, -0.4]],
  'pulmonary-valve': [[0.33, 1.56, -0.47]],
};

export const INTERIOR_PARTS = ['lv', 'rv', 'septum', 'ra', 'la', 'aorta', 'pulmonary-trunk', 'svc', 'ivc', 'pulmonary-veins', 'tricuspid', 'mitral', 'aortic-valve', 'pulmonary-valve'] as const;
const BLUE_PARTS = new Set(['svc', 'ivc', 'pulmonary-trunk']);
const VALVES = new Set(['tricuspid', 'mitral', 'aortic-valve', 'pulmonary-valve']);

/** Paint classes per vertex from its colour (r, g, b per vertex, 0–255): 1 blue, 2 grey-white, 0 other. */
export function paintClasses(rgb: ArrayLike<number>): Uint8Array {
  const n = rgb.length / 3;
  const out = new Uint8Array(n);
  for (let i = 0; i < n; i++) {
    const r = rgb[i * 3], g = rgb[i * 3 + 1], b = rgb[i * 3 + 2];
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
    const sat = mx ? (mx - mn) / mx : 0;
    if (b === mx && sat > 0.3 && b - r > 30) out[i] = 1;
    else if (sat < 0.25 && mx > 140) out[i] = 2;
  }
  return out;
}

/** Label every vertex of the cut-open heart: index into INTERIOR_PARTS per vertex, and the base and
 *  apex bits (REAL_FLAGS 3 and 4). `paint` (paintClasses) keeps vessels and valves apart; without it the
 *  seeds and creases alone decide. */
export function labelInteriorHeart(hp: Float32Array, index: ArrayLike<number>, paint?: Uint8Array): RealLabels {
  const s = buildSurface(hp, index, CREASE);
  const m = s.pos.length / 3;
  const P = (name: string) => INTERIOR_PARTS.indexOf(name as (typeof INTERIOR_PARTS)[number]);
  const cls = new Uint8Array(m);
  if (paint) for (let v = 0; v < s.nodeOf.length; v++) cls[s.nodeOf[v]] = paint[v];
  // Which paint a part may take: the blue vessels blue, the valves grey, the right atrium blue or plain
  // (its outer back wall is blue), everything else plain.
  const takes = (label: number, paint: number) => {
    const name = INTERIOR_PARTS[label];
    if (BLUE_PARTS.has(name)) return paint === 1;
    if (VALVES.has(name)) return paint === 2;
    if (name === 'ra') return paint !== 2;
    return paint === 0;
  };
  const seeds: { node: number; label: number }[] = [];
  for (const [name, points] of Object.entries(INTERIOR_SEEDS)) for (const p of points) seeds.push({ node: nearestNode(s, p[0], p[1], p[2]), label: P(name) });
  let region = grow(s, seeds, { allowed: paint ? (j, label) => takes(label, cls[j]) : undefined }).label;
  // Paint no seed reached (a stray grey patch, say) goes to the part beside it.
  const reached: { node: number; label: number }[] = [];
  for (let i = 0; i < m; i++) if (region[i] >= 0) reached.push({ node: i, label: region[i] });
  if (reached.length < m) region = grow(s, reached, { useLength: true }).label;
  region = smooth(s, region, 1);

  // The base (round the top of the ventricles) and the apex (the lowest point of the ventricles).
  const ventricle = (i: number) => region[i] === P('lv') || region[i] === P('rv') || region[i] === P('septum');
  const above = (i: number) => region[i] === P('ra') || region[i] === P('la') || region[i] === P('aorta') || region[i] === P('pulmonary-trunk');
  const edge: { node: number; label: number }[] = [];
  for (let i = 0; i < m; i++) {
    if (!ventricle(i)) continue;
    for (let e = s.start[i]; e < s.start[i + 1]; e++)
      if (above(s.adj[e])) {
        edge.push({ node: i, label: 0 });
        break;
      }
  }
  const base = grow(s, edge, { useLength: true, limit: BASE_BAND, allowed: (j) => ventricle(j) || above(j) }).dist;
  let low = -1;
  for (let i = 0; i < m; i++) if (ventricle(i) && (low < 0 || s.pos[i * 3 + 1] < s.pos[low * 3 + 1])) low = i;

  const n = s.nodeOf.length;
  const out: RealLabels = { part: new Int8Array(n), flags: new Uint8Array(n) };
  for (let v = 0; v < n; v++) {
    const i = s.nodeOf[v];
    out.part[v] = region[i];
    let f = 0;
    if (base[i] <= BASE_BAND) f |= 1 << 3;
    if (low >= 0 && ventricle(i) && Math.hypot(s.pos[i * 3] - s.pos[low * 3], s.pos[i * 3 + 1] - s.pos[low * 3 + 1], s.pos[i * 3 + 2] - s.pos[low * 3 + 2]) < APEX) f |= 1 << 4;
    out.flags[v] = f;
  }
  return out;
}
