import { afterEach, describe, expect, it, vi } from 'vitest';
import { SETTINGS } from '../test/fakeApp';
import { isPublicSite, onWhere, saveVisitorSettings, withVisitorSettings } from './site';

afterEach(() => {
  vi.unstubAllEnvs();
  localStorage.clear();
});

describe('the public site', () => {
  it('says where scans are analysed', () => {
    expect(isPublicSite()).toBe(false);
    expect(onWhere()).toBe('on this computer');
    vi.stubEnv('VITE_CARDIA_PUBLIC', '1');
    expect(onWhere()).toBe('on the Cardia server');
  });

  it('keeps a visitor’s settings in their browser, and only the ones that are theirs', () => {
    expect(withVisitorSettings(SETTINGS)).toEqual(SETTINGS);
    saveVisitorSettings({ ...SETTINGS, headline_method: 'b', theme: 'dark', watch_folder: '/scans', watch_enabled: true });
    saveVisitorSettings({ ...SETTINGS, headline_method: 'b', theme: 'dark', watch_folder: '/scans', watch_enabled: true });
    expect(withVisitorSettings(SETTINGS)).toEqual({ ...SETTINGS, headline_method: 'b', theme: 'dark' });
    expect(withVisitorSettings(SETTINGS)).toEqual({ ...SETTINGS, headline_method: 'b', theme: 'dark' });
  });

  it('ignores stored values it does not know', () => {
    localStorage.setItem('cardia.visitor.settings', '{"headline_method":"z","theme":3}');
    expect(withVisitorSettings(SETTINGS)).toEqual(SETTINGS);
    localStorage.setItem('cardia.visitor.settings', 'not json');
    expect(withVisitorSettings(SETTINGS)).toEqual(SETTINGS);
  });
});
