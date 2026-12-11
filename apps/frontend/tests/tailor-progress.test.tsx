import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { TailorProgress } from '@/components/tailor/tailor-progress';

vi.mock('@/lib/i18n', () => ({
  useTranslations: () => ({
    t: (key: string, params?: Record<string, string | number>) =>
      key === 'tailor.progress.elapsed' ? `${params?.seconds ?? ''} s` : key,
  }),
}));

describe('TailorProgress Heavy stages', () => {
  it('uses backend-measured durations for finished and active stages', () => {
    render(
      <TailorProgress
        stage="heavy_plan"
        timing={{
          elapsedMs: 1800,
          receivedAt: 0,
          completedStages: [
            { stage: 'load_job_keywords', durationMs: 6500 },
            { stage: 'load_resume', durationMs: 2400 },
          ],
        }}
        elapsed={10}
        isHeavy
        withSelection={false}
        withRewrite={false}
      />
    );

    expect(
      screen.getByLabelText('tailor.progress.heavySteps.loadKeywords: 6 s')
    ).toBeInTheDocument();
    expect(screen.getByLabelText('tailor.progress.heavySteps.loadResume: 2 s')).toBeInTheDocument();
    expect(screen.getByLabelText('tailor.progress.heavySteps.heavyPlan: 1 s')).toBeInTheDocument();
  });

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
