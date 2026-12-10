import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { RetroTabs } from '@/components/ui/retro-tabs';

describe('RetroTabs', () => {
  it('keeps every preview tab at its natural width inside a horizontal scroll area', () => {
    render(
      <RetroTabs
        aria-label="Resume preview"
        tabs={[
          { id: 'resume', label: 'Resume' },
          { id: 'cover-letter', label: 'Cover letter' },
          { id: 'interview-prep', label: 'Interview preparation' },
        ]}
        activeTab="resume"
        onTabChange={vi.fn()}
      />
    );

    expect(screen.getByRole('tablist', { name: 'Resume preview' })).toHaveClass('overflow-x-auto');
    for (const tab of screen.getAllByRole('tab')) expect(tab).toHaveClass('shrink-0');
  });

  it('brings the next tab into keyboard focus when navigating the tablist', () => {
    const onTabChange = vi.fn();
    render(
      <RetroTabs
        aria-label="Resume preview"
        tabs={[
          { id: 'resume', label: 'Resume' },
          { id: 'cover-letter', label: 'Cover letter' },
        ]}
        activeTab="resume"
        onTabChange={onTabChange}
      />
    );

    fireEvent.keyDown(screen.getByRole('tab', { name: 'Resume' }), { key: 'ArrowRight' });
    expect(onTabChange).toHaveBeenCalledWith('cover-letter');
    expect(screen.getByRole('tab', { name: 'Cover letter' })).toHaveFocus();
  });
});
