import * as React from 'react';
import {
  BackgroundEffect,
  type BackgroundEffectKind,
} from '@/components/effects/background-effect';
import type { EffectIntensity } from '@/components/effects/gl-canvas';
import { cn } from '@/lib/utils';

export type PageFrameWidth = 'narrow' | 'default' | 'wide';
export type PageFrameHeight = 'auto' | 'screen';

/**
 * Full-viewport page shell. `width` remains as a compatibility hint for callers;
 * the layout now always uses the available screen width.
 */
export function PageFrame({
  width = 'default',
  height = 'auto',
  effect = 'none',
  effectIntensity = 'idle',
  className,
  children,
}: {
  width?: PageFrameWidth;
  height?: PageFrameHeight;
  effect?: BackgroundEffectKind;
  effectIntensity?: EffectIntensity;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <div
      data-width={width}
      className={cn(
        'relative isolate flex w-full bg-canvas',
        height === 'screen' ? 'h-dvh overflow-hidden' : 'min-h-screen'
      )}
    >
      <BackgroundEffect effect={effect} intensity={effectIntensity} />
      <div
        className={cn(
          'relative z-10 flex min-h-0 w-full flex-col bg-canvas',
          height === 'screen' && 'max-h-full overflow-hidden',
          className
        )}
      >
        {children}
      </div>
    </div>
  );
}
