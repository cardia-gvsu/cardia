// What the reports say about a slice or a heart, worked out from the engine's numbers (PLAN.md §1c, §1d):
// confidence and its reasons, the one-line summary, composition per method, and quality checks.

import type { HeartSlice, HeartSummary, SliceResult } from '../api/types.gen';
import { METHODS, METHOD_SHORT, type MethodKey, methodOrder, pct, plural, range } from './format';

export type Confidence = 'high' | 'medium' | 'low';

export interface Reason {
  key: string;
  text: string;
}

/**
 * The gap between a slice's highest and lowest dead % at which Cardia warns, in percentage points (PLAN.md
 * §2g). The methods differ a little on every slice, so this marks only the bad cases. None of the 30 study
 * slices reaches it (the widest gap is 14 points), so a slice that does is unlike the ones Cardia learned from.
 */
export const DISAGREE_PP = 30;

/** How far apart the methods are on a slice, in percentage points; null with fewer than two values. */
export function methodGap(values: (number | null | undefined)[]): number | null {
  const known = values.filter((v): v is number => typeof v === 'number' && !Number.isNaN(v));
  return known.length < 2 ? null : Math.max(...known) - Math.min(...known);
}

/** Whether the methods disagree badly on a slice of a heart. */
export function disagrees(s: HeartSlice): boolean {
  return (methodGap(METHODS.map((m) => slicePct(s, m))) ?? 0) >= DISAGREE_PP;
}

type Dead = { dead_pct: number | null } | null | undefined;

/** Why a slice's result is less certain (PLAN.md §1c). */
export function sliceReasons(
  r: Pick<SliceResult, 'qc_flags'> & { method_a?: Dead; method_b?: Dead; method_c?: Dead },
  weightMg: number | null,
): Reason[] {
  const out: Reason[] = [];
  const gap = methodGap([r.method_a?.dead_pct, r.method_b?.dead_pct, r.method_c?.dead_pct]);
  if (gap !== null && gap >= DISAGREE_PP)
    out.push({ key: 'methods_disagree', text: `The methods are ${gap.toFixed(0)} points apart on this slice: check it by eye before using any of its numbers` });
  if (r.qc_flags.includes('many_unsure'))
    out.push({ key: 'many_unsure', text: 'Method A is unsure about more than 15% of the muscle' });
  if (r.qc_flags.includes('uncertain_holes'))
    out.push({ key: 'uncertain_holes', text: 'Some dark areas may be holes; they were kept as tissue' });
  if (r.qc_flags.includes('unvalidated_input'))
    out.push({ key: 'unvalidated_input', text: 'Unlike the scans Cardia was checked on (not a TIFF, or a very large image)' });
  if (weightMg === null) out.push({ key: 'no_weight', text: 'No slice weight, so no dead mass' });
  return out;
}

/**
 * Confidence from the reasons (◇ proposal until the team agrees the rule): none → high, one → medium,
 * two or more → low.
 */
export function confidenceOf(reasons: Reason[]): Confidence {
  return reasons.length === 0 ? 'high' : reasons.length === 1 ? 'medium' : 'low';
}

export const CONFIDENCE_LABEL: Record<Confidence, string> = { high: 'High', medium: 'Medium', low: 'Low' };

/** One method's slice result; null for a method the result was stored without (an earlier pipeline). */
export function methodResult(r: SliceResult, m: MethodKey) {
  return m === 'a' ? r.method_a : m === 'b' ? (r.method_b ?? null) : (r.method_c ?? null);
}

/** One method's heart numbers; null when a slice was stored without that method (an earlier pipeline). */
export function heartMethod(s: HeartSummary, m: MethodKey) {
  return m === 'a' ? s.method_a : m === 'b' ? (s.method_b ?? null) : (s.method_c ?? null);
}

/** One method's dead % of a slice, as the heart lists it. */
export function slicePct(s: HeartSlice, m: MethodKey): number | null {
  return m === 'a' ? s.method_a_dead_pct : m === 'b' ? (s.method_b_dead_pct ?? null) : (s.method_c_dead_pct ?? null);
}

/** The methods a slice result lacks because an earlier pipeline stored it. */
export function sliceMissing(r: SliceResult): MethodKey[] {
  return (['b', 'c'] as MethodKey[]).filter((m) => methodResult(r, m) == null);
}

/** The methods a slice result carries, headline first. */
export function sliceOrder(r: SliceResult, headline: MethodKey): MethodKey[] {
  return methodOrder(headline, (m) => methodResult(r, m) != null);
}

/** "30.2% of the muscle is dead by Method A (Method B: 28.0%; Method C: 24.1%, range 21.0–27.3%)." */
export function sliceSummary(r: SliceResult, headline: MethodKey): string {
  const [first, ...others] = sliceOrder(r, headline);
  const withRange = (m: MethodKey) => {
    const x = methodResult(r, m);
    return x?.range.shown ? `, range ${range(x.range.low_pct, x.range.high_pct)}` : '';
  };
  const h = methodResult(r, first);
  if (!h || h.dead_pct === null) return 'No tissue was found in this scan.';
  const rest = others.map((m) => `${METHOD_SHORT[m]}: ${pct(methodResult(r, m)?.dead_pct ?? null)}${withRange(m)}`).join('; ');
  let s = `${pct(h.dead_pct)} of the muscle is dead by ${METHOD_SHORT[first]}${withRange(first)}${rest ? ` (${rest})` : ''}.`;
  const holes = r.tissue.holes_removed_px > 0;
  if (holes) s += ' Holes were removed.';
  if (r.tissue.holes_uncertain_px > 0) s += ' Some possible holes were kept as tissue.';
  return s;
}

export interface CompositionRow {
  label: string;
  px: number | null;
  mm2: number | null;
  /** Share of the method's muscle. */
  pctOfTissue: number | null;
}

const mm2 = (px: number | null, perPx: number | null) => (px === null || perPx === null ? null : px * perPx);

/**
 * What the slice is made of, for one method. Each method finds its own muscle; results stored before pipeline
 * 2.0.0 shared one tissue area (`muscle_px` is null), and marked no border.
 */
export function composition(r: SliceResult, m: MethodKey): CompositionRow[] {
  const x = methodResult(r, m);
  if (!x) return [];
  const per = r.mm2_per_px;
  const muscle = x.muscle_px ?? r.tissue.tissue_px;
  const row = (label: string, px: number | null, share: number | null): CompositionRow => ({
    label,
    px,
    mm2: mm2(px, per),
    pctOfTissue: muscle === 0 ? null : share,
  });
  const border = 'border_px' in x ? x.border_px : null;
  const alive = Math.max(0, muscle - x.dead_px - (border ?? 0));
  const rows = [
    row(WHOLE, muscle, 100),
    row('Dead', x.dead_px, x.dead_pct),
    row('Alive', alive, (100 * alive) / muscle),
  ];
  if ('border_px' in x && border !== null) rows.splice(2, 0, row('Border', border, x.border_pct));
  if ('unsure_pct' in x) {
    const unsure = x.unsure_pct === null ? null : Math.round((x.unsure_pct / 100) * muscle);
    rows.push(row('Unsure (inside the above)', unsure, x.unsure_pct));
  } else if (x.borderline_pct !== null) rows.push(row('Borderline (40–60% of the stain)', x.borderline_px, x.borderline_pct));
  return rows;
}

/** The row the other rows are parts of. */
export const WHOLE = 'Muscle';

/** Parts of the slice that are not counted, as Method A finds them. The last two exist only in older results. */
export function sharedParts(r: SliceResult): CompositionRow[] {
  const per = r.mm2_per_px;
  const t = r.tissue;
  const row = (label: string, px: number): CompositionRow => ({
    label,
    px,
    mm2: mm2(px, per),
    pctOfTissue: t.tissue_px ? (100 * px) / t.tissue_px : null,
  });
  const rows = [row('Holes removed', t.holes_removed_px)];
  if (t.non_muscle_px > 0) rows.push(row('Not muscle (fat, valves, vessels)', t.non_muscle_px));
  if (t.holes_uncertain_px > 0) rows.push(row('Possible holes kept as tissue', t.holes_uncertain_px));
  if (t.filled_px > 0) rows.push(row('Gaps filled in as tissue', t.filled_px));
  return rows;
}

/** Pearson correlation; null with fewer than three pairs or no spread. */
export function correlation(xs: number[], ys: number[]): number | null {
  const n = Math.min(xs.length, ys.length);
  if (n < 3) return null;
  const mx = xs.reduce((a, b) => a + b, 0) / n;
  const my = ys.reduce((a, b) => a + b, 0) / n;
  let sxy = 0;
  let sxx = 0;
  let syy = 0;
  for (let i = 0; i < n; i++) {
    sxy += (xs[i] - mx) * (ys[i] - my);
    sxx += (xs[i] - mx) ** 2;
    syy += (ys[i] - my) ** 2;
  }
  return sxx === 0 || syy === 0 ? null : sxy / Math.sqrt(sxx * syy);
}

/** The bar for r of slice area against weight within a heart (PLAN.md §8). The study hearts average 0.94. */
export const AREA_WEIGHT_R = 0.95;

export interface HeartQuality {
  reasons: Reason[];
  areaWeightR: number | null;
  flaggedSlices: number;
}

/** A heart's quality summary from its slices and their results (PLAN.md §1d). */
export function heartQuality(slices: HeartSlice[], results: (SliceResult | undefined)[]): HeartQuality {
  const reasons: Reason[] = [];
  const missing = slices.filter((s) => s.weight_mg === null).length;
  if (missing) reasons.push({ key: 'weights_missing', text: `${plural(missing, 'slice')} without a weight: slices are weighted by tissue area` });
  const count = (flag: string) => slices.filter((s) => s.qc_flags.includes(flag as HeartSlice['qc_flags'][number])).length;
  const apart = slices.filter(disagrees).length;
  if (apart) reasons.push({ key: 'methods_disagree', text: `${plural(apart, 'slice')} where the methods are ${DISAGREE_PP} points or more apart: check ${apart === 1 ? 'it' : 'them'} by eye` });
  const unsure = count('many_unsure');
  const notTiff = count('unvalidated_input');
  const holes = count('uncertain_holes');
  if (unsure) reasons.push({ key: 'many_unsure', text: `${plural(unsure, 'slice')} where Method A is unsure about more than 15% of the muscle` });
  if (notTiff) reasons.push({ key: 'unvalidated_input', text: `${plural(notTiff, 'slice')} unlike the scans Cardia was checked on (not a TIFF, or a very large image)` });
  if (holes) reasons.push({ key: 'uncertain_holes', text: `${plural(holes, 'slice')} with possible holes kept as tissue` });
  const flagged = slices.filter((s) => disagrees(s) || s.qc_flags.some((f) => f !== 'holes_removed')).length;

  const pairs = slices
    .map((s, i) => ({ w: s.weight_mg, area: results[i]?.tissue.tissue_mm2 ?? results[i]?.tissue.tissue_px ?? null }))
    .filter((p): p is { w: number; area: number } => p.w !== null && p.area !== null);
  const r = correlation(
    pairs.map((p) => p.area),
    pairs.map((p) => p.w),
  );
  if (r !== null && r < AREA_WEIGHT_R)
    reasons.push({ key: 'area_weight', text: `Slice areas and weights don't agree well (r = ${r.toFixed(2)}): check the weights and the scans` });
  return { reasons, areaWeightR: r, flaggedSlices: flagged };
}
