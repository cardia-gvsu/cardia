import { describe, expect, it } from 'vitest';
import { fileNameOf } from '../api/client';
import type { HeartSlice, SliceResult } from '../api/types.gen';
import { composition, confidenceOf, correlation, heartQuality, sharedParts, disagrees, methodGap, sliceMissing, sliceReasons, sliceSummary } from './report';

function slice(extra: Partial<SliceResult> = {}): SliceResult {
  return {
    slice_id: 's1',
    file_name: '206IS89mg.tif',
    heart_id: '206',
    weight_mg: 89,
    image_sha256: 'f'.repeat(64),
    width_px: 100,
    height_px: 100,
    dpi: [600, 600],
    mm2_per_px: 0.01,
    analysed_at: '2026-11-23T10:00:00Z',
    pipeline_version: '2.0.0',
    models_manifest_sha256: null,
    models: [],
    mock: false,
    tissue: { tissue_px: 1000, tissue_mm2: 10, holes_removed_px: 50, non_muscle_px: 30, holes_uncertain_px: 0, filled_px: 0 },
    method_a: { dead_pct: 25, dead_px: 250, dead_mg: 22.25, border_pct: 5, border_px: 50, muscle_px: 1000, unsure_pct: 5, many_unsure: false, range: { low_pct: 25, high_pct: 30, shown: true } },
    method_b: { dead_pct: 22, dead_px: 198, dead_mg: 19.58, border_pct: 4, border_px: 36, muscle_px: 900, unsure_pct: 4, many_unsure: false, range: { low_pct: 22, high_pct: 26, shown: true } },
    method_c: { dead_pct: 20, dead_px: 200, dead_mg: 17.8, muscle_px: 1000, borderline_pct: null, borderline_px: null, range: { low_pct: null, high_pct: null, shown: false } },
    qc_flags: ['holes_removed'],
    layers: ['original', 'corrected'],
    ...extra,
  };
}

const hs = (weight: number | null, flags: HeartSlice['qc_flags'] = []): HeartSlice => ({
  slice_id: `s${weight}`,
  position: 0,
  file_name: 'x.tif',
  weight_mg: weight,
  weight_source: weight === null ? null : 'file_name',
  method_a_dead_pct: 20,
  method_b_dead_pct: 18,
  method_c_dead_pct: 15,
  qc_flags: flags,
});

describe('slice report', () => {
  it('explains what lowers confidence, and rates it', () => {
    expect(sliceReasons(slice(), 89)).toEqual([]);
    expect(confidenceOf([])).toBe('high');
    const reasons = sliceReasons(slice({ qc_flags: ['many_unsure', 'unvalidated_input', 'holes_removed'] }), null);
    expect(reasons.map((r) => r.key)).toEqual(['many_unsure', 'unvalidated_input', 'no_weight']);
    expect(confidenceOf(reasons)).toBe('low');
    expect(confidenceOf(reasons.slice(0, 1))).toBe('medium');
  });

  it('says it in one line, headline method first, ranges only where shown', () => {
    expect(sliceSummary(slice(), 'a')).toBe(
      '25.0% of the muscle is dead by Method A, range 25.0–30.0% (Method B: 22.0%, range 22.0–26.0%; Method C: 20.0%). Holes were removed.',
    );
    expect(sliceSummary(slice(), 'b')).toBe(
      '22.0% of the muscle is dead by Method B, range 22.0–26.0% (Method A: 25.0%, range 25.0–30.0%; Method C: 20.0%). Holes were removed.',
    );
    expect(sliceSummary(slice({ method_a: { ...slice().method_a, dead_pct: null } }), 'a')).toBe('No tissue was found in this scan.');
  });

  it('leaves out the methods an earlier pipeline did not store', () => {
    const v05 = slice({ method_b: null });
    expect(sliceMissing(v05)).toEqual(['b']);
    expect(sliceSummary(v05, 'b')).toBe('25.0% of the muscle is dead by Method A, range 25.0–30.0% (Method C: 20.0%). Holes were removed.');
    expect(composition(v05, 'b')).toEqual([]);
    const v04 = slice({ method_b: null, method_c: null });
    expect(sliceMissing(v04)).toEqual(['b', 'c']);
    expect(sliceSummary(v04, 'c')).toBe('25.0% of the muscle is dead by Method A, range 25.0–30.0%. Holes were removed.');
  });

  it('breaks the slice down per method, in mm² when the scan has a DPI', () => {
    const a = composition(slice(), 'a');
    expect(a.map((r) => [r.label, r.px, r.mm2, r.pctOfTissue])).toEqual([
      ['Muscle', 1000, 10, 100],
      ['Dead', 250, 2.5, 25],
      ['Border', 50, 0.5, 5],
      ['Alive', 700, 7, 70],
      ['Unsure (inside the above)', 50, 0.5, 5],
    ]);
    const b = composition(slice(), 'b');
    expect(b.map((r) => [r.label, r.px, r.pctOfTissue])).toEqual([
      ['Muscle', 900, 100],
      ['Dead', 198, 22],
      ['Border', 36, 4],
      ['Alive', 666, 74],
      ['Unsure (inside the above)', 36, 4],
    ]);
    const c = composition(slice(), 'c');
    expect(c.map((r) => [r.label, r.px, r.pctOfTissue])).toEqual([
      ['Muscle', 1000, 100],
      ['Dead', 200, 20],
      ['Alive', 800, 80],
    ]);
    expect(sharedParts(slice({ mm2_per_px: null }))).toEqual([
      { label: 'Holes removed', px: 50, mm2: null, pctOfTissue: 5 },
      { label: 'Not muscle (fat, valves, vessels)', px: 30, mm2: null, pctOfTissue: 3 },
    ]);
  });

  it('still reads a result Cardia v1 measured: one tissue area, no border, Method C with its borderline', () => {
    const v1 = slice({
      pipeline_version: '0.6.0',
      tissue: { tissue_px: 1000, tissue_mm2: 10, holes_removed_px: 50, non_muscle_px: 0, holes_uncertain_px: 10, filled_px: 20 },
      method_a: { ...slice().method_a, border_pct: null, border_px: null, muscle_px: null },
      method_c: { ...slice().method_c!, muscle_px: null, borderline_pct: 10, borderline_px: 100 },
    });
    expect(composition(v1, 'a').map((r) => [r.label, r.px])).toEqual([
      ['Muscle', 1000],
      ['Dead', 250],
      ['Alive', 750],
      ['Unsure (inside the above)', 50],
    ]);
    expect(composition(v1, 'c').at(-1)).toMatchObject({ label: 'Borderline (40–60% of the stain)', px: 100 });
    expect(sharedParts(v1).map((r) => r.label)).toEqual(['Holes removed', 'Possible holes kept as tissue', 'Gaps filled in as tissue']);
  });
});

describe('methods that disagree badly', () => {
  // What Cardia v1 did on control heart 119, slice IS80: a heart that was never starved, read as 80% dead.
  const bad = { method_a: { ...slice().method_a, dead_pct: 80.2 }, method_b: { ...slice().method_b!, dead_pct: 82.8 }, method_c: { ...slice().method_c!, dead_pct: 18.5 } };

  it('measures the gap over the methods a slice has', () => {
    expect(methodGap([80.2, 82.8, 18.5])).toBeCloseTo(64.3);
    expect(methodGap([80.2, null, undefined])).toBeNull();
    expect(methodGap([])).toBeNull();
  });

  it('warns on the slice, and lowers its confidence', () => {
    const reasons = sliceReasons(slice(bad), 80);
    expect(reasons.map((r) => r.key)).toEqual(['methods_disagree']);
    expect(reasons[0].text).toContain('64 points apart');
    expect(confidenceOf(reasons)).toBe('medium');
  });

  it('warns from 30 points, not below', () => {
    const at = (a: number, c: number) => disagrees({ ...hs(80), method_a_dead_pct: a, method_b_dead_pct: a, method_c_dead_pct: c });
    expect(at(50, 20)).toBe(true);
    expect(at(49.9, 20)).toBe(false);
    expect(heartQuality([{ ...hs(80), method_a_dead_pct: 60 }, hs(90)], []).reasons.map((r) => r.key)).toEqual(['methods_disagree']);
  });
});

describe('heart quality', () => {
  it('correlates slice areas with weights', () => {
    expect(correlation([1, 2, 3], [2, 4, 6])).toBeCloseTo(1);
    expect(correlation([1, 2], [1, 2])).toBeNull();
    expect(correlation([1, 1, 1], [1, 2, 3])).toBeNull();
  });

  it('lists missing weights, flagged slices and poor area–weight agreement', () => {
    const slices = [hs(80), hs(90, ['many_unsure']), hs(null), hs(100)];
    const results = [10, 2, 9, 8].map((mm2) => slice({ tissue: { ...slice().tissue, tissue_mm2: mm2 } }));
    const q = heartQuality(slices, results);
    expect(q.reasons.map((r) => r.key)).toEqual(['weights_missing', 'many_unsure', 'area_weight']);
    expect(q.flaggedSlices).toBe(1);
    expect(q.areaWeightR).toBeLessThan(0.95);
  });
});

describe('downloads', () => {
  it('reads the file name the engine sends', () => {
    expect(fileNameOf('attachment; filename="cardia-heart-206.zip"')).toBe('cardia-heart-206.zip');
    expect(fileNameOf("attachment; filename*=UTF-8''heart%20206.csv")).toBe('heart 206.csv');
    expect(fileNameOf(null)).toBeNull();
  });
});
