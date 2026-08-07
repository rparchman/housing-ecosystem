import React from 'react';
import type { LucideIcon } from 'lucide-react';

/**
 * Shared label + leading-icon wrapper for filter inputs/selects
 * (docs/modern-ui-specification.md section 5: ZIP -> MapPin, cost ->
 * DollarSign, description/program -> Tag). Wraps whatever control is
 * passed as children rather than owning the input itself, so it works
 * for both <Input> and <select>.
 */
export const IconField: React.FC<{ label: string; icon: LucideIcon; children: React.ReactNode }> = ({
  label,
  icon: Icon,
  children,
}) => (
  <div>
    <label className="block text-xs font-medium text-ink-muted mb-1">{label}</label>
    <div className="relative">
      <Icon size={14} className="absolute left-2 top-1/2 -translate-y-1/2 text-ink-subtle pointer-events-none" aria-hidden="true" />
      <div className="[&>input]:pl-7 [&>select]:pl-7">{children}</div>
    </div>
  </div>
);
