'use client';

import React from 'react';
import { Button } from '@/components/ui/button';
import { DisclosureCaret } from '@/components/ui/disclosure-caret';
import { useTranslations } from '@/lib/i18n';

interface SectionCollapseToggleProps {
  isCollapsed: boolean;
  onToggle: () => void;
  controlsId: string;
}

/** Shared collapse control for every resume editor section. */
export const SectionCollapseToggle: React.FC<SectionCollapseToggleProps> = ({
  isCollapsed,
  onToggle,
  controlsId,
}) => {
  const { t } = useTranslations();
  const label = t(
    isCollapsed ? 'builder.sectionHeader.expandSection' : 'builder.sectionHeader.collapseSection'
  );

  return (
    <Button
      variant="ghost"
      size="icon-sm"
      className="text-steel hover:text-ink-soft"
      onClick={onToggle}
      aria-expanded={!isCollapsed}
      aria-controls={controlsId}
      aria-label={label}
      title={label}
    >
      <DisclosureCaret expanded={!isCollapsed} />
    </Button>
  );
};
