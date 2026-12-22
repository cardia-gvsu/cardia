// Whether this build is the public site (deploy/README.md: built with VITE_CARDIA_PUBLIC=1) or the app
// on someone's own computer. It decides what the app may truthfully say about where scans go, and where
// settings are kept: on the public site one engine serves every visitor, so each browser keeps its own.

import type { AppSettings } from '../api/types.gen';

export const isPublicSite = (): boolean => import.meta.env.VITE_CARDIA_PUBLIC === '1';

/** Where the analysis runs and the results are kept, to follow a verb: "analysed on this computer". */
export const onWhere = (): string => (isPublicSite() ? 'on the Cardia server' : 'on this computer');

/** What a visitor must know before adding a scan to the public site. */
export const PUBLIC_UPLOAD_NOTICE =
  'Scans you add here are uploaded to the Cardia server and join one library shared by every visitor. Anyone who opens this site can see, download, change or delete them, and moving a heart to the trash does not erase its scans from the server. Don’t add anything you need to keep private.';

const KEY = 'cardia.visitor.settings';
/** The settings a visitor chooses for themselves; the rest (the watch folder) belong to the engine. */
type Own = Pick<AppSettings, 'headline_method' | 'theme' | 'reduced_motion'>;

/** The site's settings with this visitor's own choices over them. */
export function withVisitorSettings(site: AppSettings): AppSettings {
  let own: Partial<Own> = {};
  try {
    own = (JSON.parse(localStorage.getItem(KEY) ?? 'null') as Partial<Own> | null) ?? {};
  } catch {
    // storage blocked, or not ours to read: the site's settings
  }
  return {
    ...site,
    ...(['a', 'b', 'c'].includes(own.headline_method ?? '') ? { headline_method: own.headline_method } : {}),
    ...(['system', 'light', 'dark'].includes(own.theme ?? '') ? { theme: own.theme } : {}),
    ...(typeof own.reduced_motion === 'boolean' ? { reduced_motion: own.reduced_motion } : {}),
  };
}

export function saveVisitorSettings({ headline_method, theme, reduced_motion }: AppSettings): void {
  try {
    localStorage.setItem(KEY, JSON.stringify({ headline_method, theme, reduced_motion }));
  } catch {
    // storage blocked (private window): the choice lasts until the page reloads
  }
}
