// A connected app around a screen, with a fake engine client, for screen tests.

import { render } from '@testing-library/react';
import type { ReactNode } from 'react';
import { vi } from 'vitest';
import type { EngineClient } from '../api/client';
import type { AppSettings, EngineInfo, Heart, HeartSummary } from '../api/types.gen';
import { AppContext, type AppState } from '../state';

export const INFO: EngineInfo = {
  api_version: '0.2.0',
  pipeline_version: 'mock',
  mock: true,
  models_manifest_sha256: null,
  models: [],
  methods: [
    { key: 'a', name: 'Method A: U-Net', kind: 'machine_learning', dead_rule: 'dead is the most likely class', unsure_rule: 'unsure: under 0.6', range_shown: true },
    { key: 'b', name: 'Method B: boosted trees', kind: 'machine_learning', dead_rule: 'dead is the most likely class', unsure_rule: 'unsure: under 0.6', range_shown: true },
    { key: 'c', name: 'Method C: colour rule', kind: 'colour_rule', dead_rule: 'little stain, leaning cream', unsure_rule: 'marks no border', range_shown: false },
  ],
  layers: [],
  accepted_extensions: ['.tif', '.tiff', '.png', '.jpg', '.jpeg'],
  max_upload_mb: 200,
  workers: 2,
};

export const SETTINGS: AppSettings = {
  headline_method: 'a',
  theme: 'system',
  language: 'en',
  report_language: 'en',
  reduced_motion: false,
  watch_folder: null,
  watch_enabled: false,
};

/** Heart numbers with Method A at `a`, Method B at `b` and Method C at `c` (C marks no border, so it has no range). */
export function summary(a: number, b: number, extra: Partial<HeartSummary> = {}, c = 10): HeartSummary {
  return {
    heart_id: '206',
    slice_ids: [],
    weighting: 'slice_weight',
    total_weight_mg: 300,
    flags: [],
    pipeline_version: 'mock',
    models_manifest_sha256: null,
    mock: true,
    method_a: { dead_pct: a, dead_mg: a * 3, border_pct: 2, unsure_pct: 1, range: { low_pct: a, high_pct: a + 2, shown: true } },
    method_b: { dead_pct: b, dead_mg: b * 3, border_pct: 3, unsure_pct: 2, range: { low_pct: b, high_pct: b + 3, shown: true } },
    method_c: { dead_pct: c, dead_mg: c * 3, borderline_pct: null, range: { low_pct: null, high_pct: null, shown: false } },
    ...extra,
  };
}

export function heart(label: string, extra: Partial<Heart> = {}): Heart {
  return {
    label,
    group: null,
    ischemia_min: null,
    reperfusion_min: null,
    experiment_date: null,
    operator: null,
    heart_weight_mg: null,
    notes: null,
    tags: [],
    favourite: false,
    heart_key: `key-${label}`,
    created_at: '2026-11-23T10:00:00Z',
    updated_at: '2026-11-23T10:00:00Z',
    deleted_at: null,
    purge_after: null,
    slices: [],
    summary: summary(30, 20),
    ...extra,
  };
}

/** A fake client: every method is a mock; pass the ones a test needs. */
export function fakeClient(methods: Partial<Record<keyof EngineClient, unknown>> = {}): EngineClient {
  return {
    connection: { url: 'http://127.0.0.1:8765', token: 't' },
    listHearts: vi.fn().mockResolvedValue([]),
    listJobs: vi.fn().mockResolvedValue([]),
    watchStatus: vi.fn().mockResolvedValue({ state: 'off', folder: null, last_scan_at: null, files_imported: 0, last_job_id: null }),
    ...methods,
  } as unknown as EngineClient;
}

export function renderInApp(ui: ReactNode, client: EngineClient, settings: Partial<AppSettings> = {}) {
  const state: AppState = {
    client,
    info: INFO,
    settings: { ...SETTINGS, ...settings },
    saveSettings: vi.fn().mockResolvedValue(undefined),
    disconnect: vi.fn(),
  };
  return render(<AppContext.Provider value={state}>{ui}</AppContext.Provider>);
}
