import React from 'react';
import { CaretDown } from '@phosphor-icons/react';

interface DisclosureCaretProps {
  expanded?: boolean;
  /** Use when the icon is inside a native <details className="group"> element. */
  detailsGroup?: boolean;
  className?: string;
}

/** One direction and animation for all expand/collapse indicators. */
export const DisclosureCaret: React.FC<DisclosureCaretProps> = ({
  expanded = false,
  detailsGroup = false,
  className = '',
}) => (
  <CaretDown
    aria-hidden="true"
    className={`size-4 transition-transform duration-200 ease-in-out ${
      detailsGroup ? '-rotate-90 group-open:rotate-0' : expanded ? 'rotate-0' : '-rotate-90'
    } ${className}`}
  />
);
