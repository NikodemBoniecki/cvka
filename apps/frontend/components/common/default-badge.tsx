import * as React from 'react';
import { cn } from '@/lib/utils';

/**
 * The "DEFAULT" marker for the default master resume (dashboard + viewer).
 * Reproduces the badge as it rendered on the dashboard tile (`border-black` → `border-line`).
 * `className` lets a host recolour it (the dashboard tile turns its frame white on orange).
 */
export function DefaultBadge({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        'shrink-0 rounded-full border border-line px-2 py-0.5 font-mono text-xs uppercase',
        className
      )}
    >
      {children}
    </span>
  );
}
