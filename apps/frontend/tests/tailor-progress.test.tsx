import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { TailorProgress } from '@/components/tailor/tailor-progress';

vi.mock('@/lib/i18n', () => ({
  useTranslations: () => ({ t: (key: string) => key }),
}));

describe('TailorProgress Heavy stages', () => {
  it('shows Heavy generation and fact checking instead of the generic rewrite step', () => {
    const { rerender } = render(
      <TailorProgress
        stage="heavy_generate"
        elapsed={1}
        isHeavy
        withSelection={false}
        withRewrite={false}
      />
    );

    expect(screen.getByRole('listitem', { current: 'step' })).toHaveTextContent(
      'tailor.progress.heavySteps.heavyGenerate'
    );
    expect(screen.queryByText('tailor.progress.steps.rewrite')).toBeNull();

    rerender(
      <TailorProgress
        stage="heavy_fact_check"
        elapsed={2}
        isHeavy
        withSelection={false}
        withRewrite={false}
      />
    );
    expect(screen.getByRole('listitem', { current: 'step' })).toHaveTextContent(
      'tailor.progress.heavySteps.heavyFactCheck'
    );
  });
});
