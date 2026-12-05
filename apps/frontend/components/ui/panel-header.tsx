import * as React from 'react';
import { cn } from '@/lib/utils';

export type PanelTone = 'input' | 'output' | 'neutral';

const MARK: Record<PanelTone, string> = {
  input: 'bg-primary',
  output: 'bg-success',
  neutral: 'bg-ink',
};

/** Terrene-inspired panel header with a small role marker and optional actions. */
export function PanelHeader({
  tone = 'neutral',
  title,
  level: Heading = 'h2',
  titleId,
  children,
  className,
}: {
  tone?: PanelTone;
  title: React.ReactNode;
  level?: 'h2' | 'h3';
  /** Id for the heading, so a region it names can point at it with aria-labelledby. */
  titleId?: string;
  children?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        'mb-4 flex items-center justify-between gap-4 border-b-2 border-line pb-2',
        className
      )}
    >
      <div className="flex min-w-0 items-center gap-2">
        <span aria-hidden="true" className={cn('size-2.5 shrink-0 rounded-full', MARK[tone])} />
        <Heading
          id={titleId}
          className="truncate font-mono text-xs font-medium tracking-normal text-ink"
        >
          {title}
        </Heading>
      </div>
      {children != null && children !== false && (
        <div className="flex shrink-0 items-center gap-2">{children}</div>
      )}
    </div>
  );
}
