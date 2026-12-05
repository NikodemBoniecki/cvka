import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ResumeData } from '@/components/dashboard/resume-component';
import { WritingPanel } from '@/components/builder/writing-panel';
import { checkWriting, improveWriting, type WritingReport } from '@/lib/api/writing';

vi.mock('@/lib/api/writing', () => ({
  checkWriting: vi.fn(),
  improveWriting: vi.fn(),
}));

vi.mock('@/lib/api/progress', () => ({
  newProgressId: () => 'writing-progress',
  subscribeToProgress: () => () => undefined,
}));

vi.mock('@/lib/i18n', () => ({
  useTranslations: () => ({
    t: (key: string) => key,
  }),
}));

const resume: ResumeData = {
  personalInfo: { name: 'Nikodem', phone: '123' },
  summary: 'A resume summary long enough for an analysis request.',
  workExperience: [],
  education: [],
  personalProjects: [],
  additional: { technicalSkills: [] },
};

const report: WritingReport = {
  score: 100,
  before_score: null,
  findings: [],
  critic_notes: [],
  rewritten_paths: [],
  rejected_rewrites: 0,
};

const props = {
  jobKeywords: null,
  onApply: vi.fn(),
  agentMode: false,
  onAgentPrompt: vi.fn(),
};

describe('WritingPanel', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('checks only scored fields and aborts a stale request', async () => {
    const signals: AbortSignal[] = [];
    vi.mocked(checkWriting).mockImplementation((_data, options) => {
      signals.push(options?.signal as AbortSignal);
      return new Promise<WritingReport>(() => undefined);
    });
    const view = render(<WritingPanel {...props} resumeData={resume} />);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(800);
    });
    expect(checkWriting).toHaveBeenCalledTimes(1);

    view.rerender(
      <WritingPanel
        {...props}
        resumeData={{ ...resume, personalInfo: { ...resume.personalInfo, phone: '456' } }}
      />
    );
    await act(async () => {
      await vi.advanceTimersByTimeAsync(800);
    });
    expect(checkWriting).toHaveBeenCalledTimes(1);

    view.rerender(
      <WritingPanel {...props} resumeData={{ ...resume, summary: 'Updated summary.' }} />
    );
    expect(signals[0].aborted).toBe(true);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(800);
    });
    expect(checkWriting).toHaveBeenCalledTimes(2);
    expect(signals[1].aborted).toBe(false);
  });

  it('uses the improvement report after apply without another check request', async () => {
    vi.mocked(checkWriting).mockResolvedValue(report);
    const improvedData = { ...resume, summary: 'A rewritten summary with clear outcomes.' };
    vi.mocked(improveWriting).mockResolvedValue({
      improved_data: improvedData,
      writing: { ...report, score: 95 },
      changes: [
        {
          path: 'summary',
          before: resume.summary ?? '',
          after: improvedData.summary ?? '',
        },
      ],
    });
    const view = render(<WritingPanel {...props} resumeData={resume} />);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(800);
    });
    fireEvent.click(screen.getByRole('button', { name: 'builder.writing.improve' }));
    await act(async () => {
      await Promise.resolve();
    });
    fireEvent.click(screen.getByRole('button', { name: 'builder.writing.applyChanges' }));
    expect(props.onApply).toHaveBeenCalledWith(improvedData);

    view.rerender(<WritingPanel {...props} resumeData={improvedData} />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(800);
    });
    expect(checkWriting).toHaveBeenCalledTimes(1);
  });
});
