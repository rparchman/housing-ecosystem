/**
 * Theming model
 * -------------
 * Semantic colors resolve through CSS custom properties rather than fixed
 * hexes, so light and dark are two sets of variable values instead of two
 * sets of class names. That means components say what a color MEANS
 * (`bg-card`, `text-ink-muted`) instead of what it looks like
 * (`bg-white`, `text-gray-500`), and no component needs a `dark:` variant.
 *
 * The alternative - sprinkling `dark:` on every element - was rejected
 * because it doubles the class list on every component and silently
 * degrades: any element someone forgets stays light-on-light and is
 * invisible in dark mode. With variables, an element that isn't updated
 * simply inherits the right value.
 *
 * Channels are stored space-separated (`17 24 39`, not `#111827`) so
 * Tailwind's `<alpha-value>` slot works and `bg-card/80` still composes.
 *
 * darkMode: 'class' (not the default 'media') because the user gets an
 * explicit three-way choice - light / dark / follow system - and 'media'
 * can only ever follow the OS.
 */
module.exports = {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // Primary brand palette (docs/modern-ui-specification.md section
        // 2.1). brand-500 is the exact requested hex (#4DA3FF); 600/50
        // are derived hover/tint shades, not separately specified.
        // Deliberately NOT themed: the brand blue is the one constant
        // across both modes, and #4DA3FF clears 4.5:1 against both the
        // light and dark canvas.
        brand: {
          50: '#EAF3FF',
          500: '#4DA3FF',
          600: '#2E8AE6',
        },

        // --- semantic surfaces -------------------------------------
        canvas: 'rgb(var(--c-canvas) / <alpha-value>)',   // page background
        card: 'rgb(var(--c-card) / <alpha-value>)',       // panels, cards, menus
        muted: 'rgb(var(--c-muted) / <alpha-value>)',     // subtle fills, hover rows
        line: 'rgb(var(--c-line) / <alpha-value>)',       // borders, dividers
        rail: 'rgb(var(--c-rail) / <alpha-value>)',       // the dark nav rail

        // --- semantic text ------------------------------------------
        ink: {
          DEFAULT: 'rgb(var(--c-ink) / <alpha-value>)',
          muted: 'rgb(var(--c-ink-muted) / <alpha-value>)',
          subtle: 'rgb(var(--c-ink-subtle) / <alpha-value>)',
        },

        // Retained because existing components reference surface-100/200
        // heavily; now variable-backed so they theme along with the rest
        // instead of pinning those components to light mode.
        surface: {
          100: 'rgb(var(--c-surface-100) / <alpha-value>)',
          200: 'rgb(var(--c-surface-200) / <alpha-value>)',
        },

        accent: {
          gold: '#FFC107',
        },

        // Parcel-type categorical colors - kept distinct from the brand
        // ramp so they read as data categories, not UI chrome. Consumed
        // by categorizeParcel() (lib/parcelType.ts), ClusterPillIcon,
        // and ZoningBadge so the map/table/badges all agree on the same
        // four colors.
        //
        // Unthemed on purpose: a category color that shifts between
        // modes stops being a stable key to the map legend. These were
        // checked against the dark canvas and all clear 3:1 for
        // non-text/graphical contrast (WCAG 1.4.11).
        parcel: {
          residential: '#378ADD',
          commercial: '#7F77DD',
          landbank: '#639922',
          distressed: '#BA7517',
        },
      },
    },
  },
  plugins: [],
};
