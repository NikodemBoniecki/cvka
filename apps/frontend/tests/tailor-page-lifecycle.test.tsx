import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import TailorPage from '@/app/(default)/tailor/page';

const api = vi.hoisted(() => ({
  upload: vi.fn(),
  preview: vi.fn(),
  prepare: vi.fn(),
  prompt: 'keywords',
  confirm: vi.fn(),
  list: vi.fn(),
  push: vi.fn(),
  back: vi.fn(),
  setPreview: vi.fn(),
  jobs: vi.fn(),
  improvements: vi.fn(),
  resumes: vi.fn(),
}));
const router = { push: api.push, back: api.back };
const t = (key: string) => key;
vi.mock('next/navigation', () => ({ useRouter: () => router }));
vi.mock('@/lib/i18n', () => ({ useTranslations: () => ({ t }) }));
vi.mock('@/lib/api/resume', () => ({
  uploadJobDescriptions: api.upload,
  previewImproveResume: api.preview,
  prepareHeavy: api.prepare,
  confirmImproveResume: api.confirm,
  fetchResumeList: api.list,
  fetchResumeCreationQuota: async () => ({
    provider: 'test',
    enabled: false,
    limit: null,
    used: 0,
    remaining: null,
  }),
  toPageFitSettings: () => ({}),
}));
vi.mock('@/lib/api/config', () => ({
  fetchPromptConfig: async () => ({ prompt_options: [], default_prompt_id: api.prompt }),
}));
vi.mock('@/components/common/resume_previewer_context', () => ({
  useResumePreview: () => ({ setImprovedData: api.setPreview }),
}));
vi.mock('@/lib/context/status-cache', () => ({
  useStatusCache: () => ({
    status: { llm_configured: true },
    isLoading: false,
    incrementJobs: api.jobs,
    incrementImprovements: api.improvements,
    incrementResumes: api.resumes,
  }),
}));
vi.mock('@/components/tailor/diff-preview-modal', () => ({
  DiffPreviewModal: ({
    onConfirm,
    onReject,
    onClose,
    isConfirming,
    errorMessage,
  }: {
    onConfirm: () => void;
    onReject: () => void;
    onClose: () => void;
    isConfirming: boolean;
    errorMessage?: string;
  }) => (
    <div role="dialog">
      <button onClick={onConfirm} disabled={isConfirming}>
        Confirm preview
      </button>
      <button onClick={onReject}>Reject preview</button>
      <button onClick={onClose}>Close preview</button>
      {errorMessage && <span>{errorMessage}</span>}
    </div>
  ),
}));

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((yes) => {
    resolve = yes;
  });
  return { promise, resolve };
}

const preview = {
  request_id: 'preview-request',
  data: {
    job_id: 'job',
    preview_id: 'preview',
    resume_id: null,
    resume_preview: { personalInfo: { name: 'Ada' } },
    improvements: [],
    diff_summary: { total_changes: 1 },
    detailed_changes: [],
  },
};
const confirmed = {
  request_id: 'confirmed-request',
  data: { job_id: 'job', resume_id: 'tailored' },
};

beforeEach(() => {
  vi.resetAllMocks();
  localStorage.clear();
  localStorage.setItem('master_resume_id', 'master');
  api.list.mockResolvedValue([
    {
      resume_id: 'master',
      is_master: true,
      is_default_master: true,
      processing_status: 'ready',
      title: 'M',
      filename: null,
      parent_id: null,
      created_at: '',
      updated_at: '',
    },
  ]);
  api.upload.mockResolvedValue('job');
  api.prompt = 'keywords';
  api.prepare.mockResolvedValue({ fingerprint: 'x'.repeat(64), questions: [] });
  api.preview.mockResolvedValue(preview);
  api.confirm.mockResolvedValue(confirmed);
});

async function generate(
  description = 'A software engineer role building useful tools with Python and SQL.'
) {
  fireEvent.change(screen.getByRole('textbox', { name: 'tailor.pasteJobDescription' }), {
    target: { value: description },
  });
  await act(async () => screen.getByRole('button', { name: 'tailor.generateTailored' }).click());
}

describe('actual tailor page transaction boundaries', () => {
  it('Ronaldinho requires a response and sends a none answer explicitly', async () => {
    api.prompt = 'ronaldinho';
    api.prepare.mockResolvedValue({
      fingerprint: 'x'.repeat(64),
      questions: [{ id: 'skill_0', keyword: 'SAP', question: 'Have you used SAP?' }],
    });
    render(<TailorPage />);
    await act(async () => {});
    await generate();
    expect(api.preview).not.toHaveBeenCalled();
    expect(screen.getByText('Have you used SAP?')).toBeVisible();
    expect(screen.getByRole('button', { name: 'tailor.heavyContinue' })).toBeDisabled();
    await act(async () => screen.getByRole('button', { name: 'tailor.heavyChoiceNone' }).click());
    await act(async () => screen.getByRole('button', { name: 'tailor.heavyContinue' }).click());
    expect(api.preview).toHaveBeenCalledWith(
      'master',
      'job',
      'ronaldinho',
      expect.objectContaining({
        heavyAnswers: [expect.objectContaining({ keyword: 'SAP', level: 'none' })],
        heavySourceFingerprint: 'x'.repeat(64),
      })
    );
  });

  it('asks Ronaldinho questions before tailoring', async () => {
    api.prepare.mockResolvedValue({
      fingerprint: 'x'.repeat(64),
      questions: [{ id: 'q1', keyword: 'SAP', question: 'Have you used SAP?' }],
    });
    render(<TailorPage />);
    await act(async () => {});
    await generate();
    expect(api.prepare).toHaveBeenCalledWith('master', 'job', 'ronaldinho', undefined);
    expect(api.preview).not.toHaveBeenCalled();
    expect(screen.getByText('Have you used SAP?')).toBeVisible();
    await act(async () => screen.getByRole('button', { name: 'tailor.heavyChoiceBasic' }).click());
    await act(async () => screen.getByRole('button', { name: 'tailor.heavyContinue' }).click());
    expect(api.preview).toHaveBeenCalledWith(
      'master',
      'job',
      'ronaldinho',
      expect.objectContaining({
        heavyAnswers: [expect.objectContaining({ keyword: 'SAP', level: 'basic' })],
      })
    );
  });

  it('passes a quick basic-knowledge confirmation to the Ronaldinho preview', async () => {
    api.prompt = 'ronaldinho';
    api.prepare.mockResolvedValue({
      fingerprint: 'x'.repeat(64),
      questions: [{ id: 'q1', keyword: 'SAP', question: 'Have you used SAP?' }],
    });
    render(<TailorPage />);
    await act(async () => {});
    await generate('An IT specialist role using SAP to manage enterprise systems and workflows.');
    await act(async () => screen.getByRole('button', { name: 'tailor.heavyChoiceBasic' }).click());
    await act(async () => screen.getByRole('button', { name: 'tailor.heavyContinue' }).click());
    expect(api.preview).toHaveBeenCalledWith(
      'master',
      'job',
      'ronaldinho',
      expect.objectContaining({
        heavyAnswers: [expect.objectContaining({ keyword: 'SAP', level: 'basic' })],
      })
    );
  });

  it('does not offer a skip action for Ronaldinho questions', async () => {
    api.prompt = 'ronaldinho';
    api.prepare.mockResolvedValue({
      fingerprint: 'x'.repeat(64),
      questions: [{ id: 'q1', keyword: 'SAP', question: 'Have you used SAP?' }],
    });
    render(<TailorPage />);
    await act(async () => {});
    await generate('An IT specialist role using SAP to manage enterprise systems and workflows.');
    expect(screen.queryByRole('button', { name: 'tailor.heavySkip' })).toBeNull();
    expect(api.preview).not.toHaveBeenCalled();
  });

  it('clears the missing-diff confirmation state after successful save', async () => {
    api.preview.mockResolvedValue({ ...preview, data: { ...preview.data, diff_summary: null } });
    render(<TailorPage />);
    await act(async () => {});
    await generate();
    await act(async () =>
      screen.getByRole('button', { name: 'tailor.missingDiffDialog.confirmLabel' }).click()
    );
    expect(api.confirm).toHaveBeenCalledTimes(1);
    expect(api.push).toHaveBeenLastCalledWith('/builder?id=tailored');
    expect(screen.queryByText('tailor.missingDiffDialog.description')).toBeNull();
    expect(screen.getByRole('button', { name: 'tailor.generateTailored' })).toBeEnabled();
  });

  it('keeps a failed preview retry distinct from confirmation and records the created job', async () => {
    api.preview.mockRejectedValueOnce(new Error('Preview offline')).mockResolvedValue(preview);
    render(<TailorPage />);
    await act(async () => {});
    await generate();
    expect(api.jobs).toHaveBeenCalledTimes(1);
    expect(api.confirm).not.toHaveBeenCalled();
    await generate();
    expect(api.upload).toHaveBeenCalledTimes(2);
    expect(api.preview).toHaveBeenCalledTimes(2);
    expect(screen.getByRole('button', { name: 'Confirm preview' })).toBeVisible();
  });

  it('retries confirmation with the same preview and no new job or preview call', async () => {
    api.confirm.mockRejectedValueOnce(new Error('Lost response')).mockResolvedValue(confirmed);
    render(<TailorPage />);
    await act(async () => {});
    await generate();
    await act(async () => screen.getByRole('button', { name: 'Confirm preview' }).click());
    await act(async () => screen.getByRole('button', { name: 'Confirm preview' }).click());
    expect(api.upload).toHaveBeenCalledTimes(1);
    expect(api.preview).toHaveBeenCalledTimes(1);
    expect(api.confirm).toHaveBeenCalledTimes(2);
    expect(api.confirm.mock.calls[0]).toEqual(api.confirm.mock.calls[1]);
    expect(api.confirm.mock.calls[0][0].preview_id).toBe('preview');
    expect(api.resumes).toHaveBeenCalledTimes(1);
    expect(api.push).toHaveBeenLastCalledWith('/builder?id=tailored');
  });

  it('requires explicit regeneration after rejecting a preview', async () => {
    render(<TailorPage />);
    await act(async () => {});
    await generate();
    fireEvent.click(screen.getByRole('button', { name: 'Reject preview' }));
    expect(api.preview).toHaveBeenCalledTimes(1);
    await act(async () =>
      screen.getByRole('button', { name: 'tailor.regenerateDialog.confirmLabel' }).click()
    );
    expect(api.preview).toHaveBeenCalledTimes(2);
    expect(api.confirm).not.toHaveBeenCalled();
  });

  it('lets the user decline a preview with missing diff data without saving', async () => {
    api.preview.mockResolvedValue({ ...preview, data: { ...preview.data, diff_summary: null } });
    render(<TailorPage />);
    await act(async () => {});
    await generate();
    expect(screen.getByText('tailor.missingDiffDialog.description')).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: 'common.cancel' }));
    expect(api.confirm).not.toHaveBeenCalled();
  });

  it('ignores confirmation completion after leaving the page', async () => {
    const pending = deferred<typeof confirmed>();
    api.confirm.mockReturnValue(pending.promise);
    const view = render(<TailorPage />);
    await act(async () => {});
    await generate();
    fireEvent.click(screen.getByRole('button', { name: 'Confirm preview' }));
    view.unmount();
    await act(async () => pending.resolve(confirmed));
    expect(api.push).not.toHaveBeenCalled();
    expect(api.setPreview).not.toHaveBeenCalled();
    expect(api.resumes).not.toHaveBeenCalled();
  });

  it('retries navigation after an acknowledged confirmation without another save or counter increment', async () => {
    api.push.mockImplementationOnce(() => {
      throw new Error('Navigation unavailable');
    });
    render(<TailorPage />);
    await act(async () => {});
    await generate();
    await act(async () => screen.getByRole('button', { name: 'Confirm preview' }).click());
    await act(async () => screen.getByRole('button', { name: 'Confirm preview' }).click());
    expect(api.confirm).toHaveBeenCalledTimes(1);
    expect(api.resumes).toHaveBeenCalledTimes(1);
    expect(api.improvements).toHaveBeenCalledTimes(1);
    expect(api.push).toHaveBeenLastCalledWith('/builder?id=tailored');
  });
});

it.each(['Close preview', 'Reject preview'])(
  'keeps the ATS score card visible after the diff modal is dismissed (%s)',
  async (dismiss) => {
    api.preview.mockResolvedValue({
      ...preview,
      data: {
        ...preview.data,
        ats_score: {
          overall_score: 72.5,
          sub_scores: { keyword_match: 70, skills_coverage: 80, section_completeness: 65 },
          missing_keywords: ['Kubernetes'],
          injectable_keywords: ['SQL'],
          recommendations: ['Mention SQL in your summary.'],
        },
      },
    });
    render(<TailorPage />);
    await act(async () => {});
    await generate();
    expect(screen.getByRole('heading', { name: 'tailor.atsScore.title' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: dismiss }));
    expect(screen.queryByRole('button', { name: 'Confirm preview' })).toBeNull();
    expect(screen.getByRole('heading', { name: 'tailor.atsScore.title' })).toBeInTheDocument();
  }
);

it('clears the previous ATS score card when a new tailoring run starts', async () => {
  const next = deferred<typeof preview>();
  api.preview
    .mockResolvedValueOnce({
      ...preview,
      data: {
        ...preview.data,
        ats_score: {
          overall_score: 72.5,
          sub_scores: { keyword_match: 70, skills_coverage: 80, section_completeness: 65 },
          missing_keywords: [],
          injectable_keywords: [],
          recommendations: [],
        },
      },
    })
    .mockReturnValueOnce(next.promise);
  render(<TailorPage />);
  await act(async () => {});
  await generate();
  fireEvent.click(screen.getByRole('button', { name: 'Close preview' }));
  expect(screen.getByRole('heading', { name: 'tailor.atsScore.title' })).toBeInTheDocument();
  // h2 under the page h1, and the card is a named region (no skipped heading level).
  expect(
    screen.getByRole('heading', { name: 'tailor.atsScore.title', level: 2 })
  ).toBeInTheDocument();
  expect(screen.getByRole('region', { name: 'tailor.atsScore.title' })).toBeInTheDocument();
  await generate();
  expect(screen.queryByRole('heading', { name: 'tailor.atsScore.title' })).toBeNull();
  await act(async () => next.resolve(preview));
});

it('keeps missing-diff confirmation open while its durable request is pending', async () => {
  const pending = deferred<typeof confirmed>();
  api.confirm.mockReturnValueOnce(pending.promise);
  api.preview.mockResolvedValue({ ...preview, data: { ...preview.data, diff_summary: null } });
  render(<TailorPage />);
  await act(async () => {});
  await generate();
  fireEvent.click(screen.getByRole('button', { name: 'tailor.missingDiffDialog.confirmLabel' }));
  const cancel = screen.getByRole('button', { name: 'common.cancel' });
  expect(cancel).toBeDisabled();
  fireEvent.click(cancel);
  await act(async () => pending.resolve(confirmed));
  expect(api.resumes).toHaveBeenCalledTimes(1);
  expect(api.push).toHaveBeenLastCalledWith('/builder?id=tailored');
});

it.each(['expired locally', 'rejected by server'])(
  'offers a fresh preview when confirmation is %s',
  async (mode) => {
    api.preview.mockResolvedValue({
      ...preview,
      data: {
        ...preview.data,
        preview_expires_at: mode === 'expired locally' ? '2000-01-01T00:00:00Z' : null,
      },
    });
    if (mode === 'rejected by server')
      api.confirm.mockRejectedValueOnce(
        new Error('Improve failed with status 409: Preview expired')
      );
    render(<TailorPage />);
    await act(async () => {});
    await generate();
    await act(async () => screen.getByRole('button', { name: 'Confirm preview' }).click());
    expect(screen.getByText('tailor.errors.previewUnavailable')).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: 'tailor.regenerateDialog.confirmLabel' })
    ).toBeVisible();
    if (mode === 'expired locally') expect(api.confirm).not.toHaveBeenCalled();
    api.preview.mockResolvedValue(preview);
    await act(async () =>
      screen.getByRole('button', { name: 'tailor.regenerateDialog.confirmLabel' }).click()
    );
    expect(api.preview).toHaveBeenCalledTimes(2);
    expect(screen.getByRole('button', { name: 'Confirm preview' })).toBeEnabled();
  }
);

it('names the job description field with a visible label and keeps the counter off the text', async () => {
  render(<TailorPage />);
  await act(async () => {});
  const field = screen.getByRole('textbox', { name: 'tailor.pasteJobDescription' });
  const label = document.querySelector(`label[for="${field.id}"]`);
  expect(field.id).not.toBe('');
  expect(label).toHaveTextContent('tailor.pasteJobDescription');
  // A visible label, not a hidden aria-label.
  expect(field).not.toHaveAttribute('aria-label');
  // Room under the last line for the absolutely positioned character counter.
  expect(field.className).toMatch(/(^|\s)pb-8(\s|$)/);
});
