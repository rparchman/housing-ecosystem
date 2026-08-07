import { create } from 'zustand';

const STORAGE_KEY = 'housing_ecosystem_theme';

/**
 * Three states, not two. 'system' is a real, persistable choice rather
 * than "hasn't picked yet": someone who follows their OS wants the app to
 * flip when their machine flips at sunset, and collapsing that to a
 * boolean silently opts them out of it forever.
 */
export type ThemePreference = 'light' | 'dark' | 'system';

/** What is actually painted, after resolving 'system'. */
export type ResolvedTheme = 'light' | 'dark';

const prefersDark = (): boolean =>
  typeof window !== 'undefined' &&
  window.matchMedia?.('(prefers-color-scheme: dark)').matches === true;

export const resolveTheme = (preference: ThemePreference): ResolvedTheme =>
  preference === 'system' ? (prefersDark() ? 'dark' : 'light') : preference;

const readStoredPreference = (): ThemePreference => {
  if (typeof window === 'undefined') return 'system';
  const stored = window.localStorage.getItem(STORAGE_KEY);
  return stored === 'light' || stored === 'dark' || stored === 'system' ? stored : 'system';
};

/**
 * Writes the class the CSS variables key off. Kept as a standalone
 * function because index.html runs the same logic inline before React
 * mounts - see the no-flash script there.
 */
export const applyTheme = (resolved: ResolvedTheme, animate = false): void => {
  if (typeof document === 'undefined') return;
  const root = document.documentElement;

  if (animate) {
    // Only transition during a deliberate switch. Leaving the transition
    // class on permanently would make every hover state fade, and would
    // animate the very first paint.
    root.classList.add('theme-transition');
    window.setTimeout(() => root.classList.remove('theme-transition'), 250);
  }

  root.classList.toggle('dark', resolved === 'dark');
  // Keeps the mobile browser chrome (address bar) in step with the page.
  document
    .querySelector('meta[name="theme-color"]')
    ?.setAttribute('content', resolved === 'dark' ? '#0B1220' : '#2563eb');
};

interface ThemeState {
  preference: ThemePreference;
  resolved: ResolvedTheme;
  setPreference: (preference: ThemePreference) => void;
  /** Light <-> dark. From 'system', flips away from whatever is showing. */
  toggle: () => void;
  /** Re-resolves after an OS change; no-op unless preference is 'system'. */
  syncWithSystem: () => void;
}

const initialPreference = readStoredPreference();

export const useThemeStore = create<ThemeState>((set, get) => ({
  preference: initialPreference,
  resolved: resolveTheme(initialPreference),

  setPreference: (preference) => {
    const resolved = resolveTheme(preference);
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(STORAGE_KEY, preference);
    }
    applyTheme(resolved, true);
    set({ preference, resolved });
  },

  toggle: () => {
    get().setPreference(get().resolved === 'dark' ? 'light' : 'dark');
  },

  syncWithSystem: () => {
    if (get().preference !== 'system') return;
    const resolved = resolveTheme('system');
    if (resolved === get().resolved) return;
    applyTheme(resolved, true);
    set({ resolved });
  },
}));

/**
 * Subscribes to OS theme changes for the lifetime of the tab. Called once
 * from main.tsx. Not a hook: the listener is global and outlives any
 * component, and a hook would re-register on every mount.
 */
export const initThemeListener = (): void => {
  if (typeof window === 'undefined' || !window.matchMedia) return;
  const query = window.matchMedia('(prefers-color-scheme: dark)');
  const handler = () => useThemeStore.getState().syncWithSystem();
  // addEventListener over the deprecated addListener, with a fallback for
  // Safari < 14 which still ships only the old API.
  if (query.addEventListener) query.addEventListener('change', handler);
  else query.addListener(handler);
};
