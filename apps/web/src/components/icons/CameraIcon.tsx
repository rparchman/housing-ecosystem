import React from 'react';

/**
 * Small camera glyph used next to "View photos" links, so it's visually
 * clear the link leads to photos on the land bank's own site rather than
 * an embedded image on ours (we deliberately don't hotlink/embed their
 * photos directly — see PropertyDetail.tsx and Parcels.tsx for context).
 */
export const CameraIcon: React.FC<{ className?: string }> = ({ className = 'w-4 h-4' }) => (
  <svg
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth={2}
    strokeLinecap="round"
    strokeLinejoin="round"
    className={className}
    aria-hidden="true"
  >
    <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z" />
    <circle cx="12" cy="13" r="4" />
  </svg>
);
