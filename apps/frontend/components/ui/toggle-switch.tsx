'use client';

import * as React from 'react';
import { cn } from '@/lib/utils';

/**
 * Rounded Terrene-inspired switch with a warm neutral selected state.
 */

export interface ToggleSwitchProps {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  label: string;
  description?: string;
  disabled?: boolean;
  variant?: 'card' | 'inline';
  className?: string;
}

export const ToggleSwitch: React.FC<ToggleSwitchProps> = ({
  checked,
  onCheckedChange,
  label,
  description,
  disabled = false,
  variant = 'card',
  className,
}) => {
  const switchId = React.useId();
  return (
    <div
      className={cn(
        'flex items-center justify-between gap-4',
        variant === 'card' && 'rounded-xl border border-line/30 bg-panel p-4 shadow-sw-nested',
        disabled && 'cursor-not-allowed opacity-50',
        className
      )}
    >
      <label htmlFor={switchId} className={cn('min-w-0 flex-1', !disabled && 'cursor-pointer')}>
        <span className="block font-mono text-sm font-medium tracking-normal text-ink">
          {label}
        </span>
        {description && (
          <span className="mt-1 block font-sans text-xs text-steel">{description}</span>
        )}
      </label>
      <button
        id={switchId}
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => !disabled && onCheckedChange(!checked)}
        className={cn(
          'relative inline-flex h-6 w-12 shrink-0 items-center rounded-full border border-line transition-colors',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-canvas',
          'disabled:cursor-not-allowed',
          checked ? 'bg-primary' : 'bg-canvas'
        )}
      >
        <span
          aria-hidden="true"
          className={cn(
            'pointer-events-none block h-4 w-4 rounded-full bg-brand-white transition-transform',
            checked ? 'translate-x-6' : 'translate-x-1'
          )}
        />
      </button>
    </div>
  );
};
