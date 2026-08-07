import React from 'react';

/**
 * Sticky card wrapper for the filter bar (docs/modern-ui-specification.md
 * section 5 / GROUP 4.1 acceptance criteria: "Filter bar visually matches
 * spec" + "Stays visible while scrolling"). `top-0` assumes it sits directly
 * under the slim in-app Topbar, which is not itself sticky, so this is the
 * thing that stays put — z-10 keeps it above table rows/map tiles as the
 * page scrolls beneath it.
 */
export const FilterCard: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <div className="sticky top-0 z-10 bg-card border border-surface-200 rounded-xl shadow-sm p-3 mb-4">
    {children}
  </div>
);
