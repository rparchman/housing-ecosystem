import React, { useEffect, useRef, useState } from 'react';
import { Monitor, Moon, Sun } from 'lucide-react';
import { useThemeStore, type ThemePreference } from '../../state/themeStore';

const OPTIONS: { value: ThemePreference; label: string; Icon: typeof Sun }[] = [
  { value: 'light', label: 'Light', Icon: Sun },
  { value: 'dark', label: 'Dark', Icon: Moon },
  { value: 'system', label: 'System', Icon: Monitor },
];

/**
 * Theme switcher.
 *
 * A menu rather than a two-state toggle button, because 'system' has to be
 * reachable - and because a bare toggle can't show which mode you're in
 * when it's following the OS. The trigger icon shows what's currently
 * PAINTED; the checkmark in the menu shows what's been CHOSEN. Those
 * differ whenever the preference is 'system', and conflating them is the
 * usual bug in these controls.
 */
export const ThemeToggle: React.FC<{ className?: string }> = ({ className = '' }) => {
  const preference = useThemeStore((s) => s.preference);
  const resolved = useThemeStore((s) => s.resolved);
  const setPreference = useThemeStore((s) => s.setPreference);
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!containerRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  const TriggerIcon = resolved === 'dark' ? Moon : Sun;
  const current = OPTIONS.find((o) => o.value === preference);

  return (
    <div className={`relative ${className}`} ref={containerRef}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="p-1.5 rounded-lg text-ink-muted hover:text-ink hover:bg-muted transition-colors duration-150"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Theme: ${current?.label ?? 'System'}. Change theme`}
        title={`Theme: ${current?.label ?? 'System'}`}
      >
        <TriggerIcon size={18} aria-hidden="true" />
      </button>

      {open && (
        <div
          role="menu"
          aria-label="Theme"
          className="absolute right-0 mt-2 w-40 bg-card border border-line rounded-xl shadow-lg py-1 z-30"
        >
          {OPTIONS.map(({ value, label, Icon }) => {
            const active = preference === value;
            return (
              <button
                key={value}
                role="menuitemradio"
                aria-checked={active}
                onClick={() => {
                  setPreference(value);
                  setOpen(false);
                }}
                className={`w-full flex items-center gap-2.5 px-3 py-2 text-sm text-left transition-colors duration-150 hover:bg-muted ${
                  active ? 'text-brand-500 font-medium' : 'text-ink'
                }`}
              >
                <Icon size={16} aria-hidden="true" />
                <span className="flex-1">{label}</span>
                {active && <span aria-hidden="true">✓</span>}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
};
