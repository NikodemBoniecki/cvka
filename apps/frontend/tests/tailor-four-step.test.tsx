import React from 'react';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import TailorPage from '@/app/(default)/tailor/page';
import type { ResumeListItem } from '@/lib/api/resume';

const api = vi.hoisted(() => ({
  list: vi.fn(),
  importUrl: vi.fn(),
  enqueue: vi.fn(),
  prepare: vi.fn(),
  startOperation: vi.fn(),
  fetchOperation: vi.fn(),
  push: vi.fn(),
  llmConfigured: true,
  tones: 0,
}));

class TestAudioContext {
  currentTime = 0;
  destination = {};
  state: AudioContextState = 'running';

  createOscillator() {
    return {
      type: 'sine',
      frequency: { value: 0 },
      connect: vi.fn(),
      start: () => (api.tones += 1),
      stop: vi.fn(),
    };
  }

  createGain() {
    return {
      gain: { setValueAtTime: vi.fn(), exponentialRampToValueAtTime: vi.fn() },
      connect: vi.fn(),
    };
  }

  resume() {
    return Promise.resolve();
  }
}
const router = { push: api.push, back: vi.fn() };
const t = (key: string) => key;

vi.mock('next/navigation', () => ({ useRouter: () => router }));
vi.mock('@/lib/i18n', () => ({ useTranslations: () => ({ t, locale: 'pl' }) }));
vi.mock('@/lib/api/resume', () => ({
  fetchResumeList: api.list,
  fetchResumeCreationQuota: async () => ({ enabled: false, limit: null, remaining: null }),
  importJobOfferUrl: api.importUrl,
  addJobToQueue: api.enqueue,
  prepareQueueHeavy: api.prepare,
  startTailoringOperation: api.startOperation,
  fetchTailoringOperation: api.fetchOperation,
  ResumeCreationQuotaError: class ResumeCreationQuotaError extends Error {},
}));
vi.mock('@/lib/api/config', () => ({
  fetchPromptConfig: async () => ({ prompt_options: [], default_prompt_id: 'keywords' }),
}));
vi.mock('@/lib/api/progress', () => ({
  newProgressId: () => 'progress-id',
  subscribeToProgress: () => () => {},
}));
vi.mock('@/lib/context/status-cache', () => ({
  useStatusCache: () => ({
    status: { llm_configured: api.llmConfigured },
    isLoading: false,
    incrementJobs: vi.fn(),
    incrementImprovements: vi.fn(),
    incrementResumes: vi.fn(),
  }),
}));

function master(id: string, isDefault: boolean, title: string): ResumeListItem {
  return {
    resume_id: id,
    filename: null,
    is_master: true,
    is_default_master: isDefault,
    parent_id: null,
    processing_status: 'ready',
    created_at: '',
    updated_at: '',
    title,
  };
}

const importedDescription =
  'Junior technical specialist supporting integrations, troubleshooting customer systems, and documenting issues.';

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  api.tones = 0;
  vi.stubGlobal('AudioContext', TestAudioContext as unknown as typeof AudioContext);
  api.llmConfigured = true;
  api.list.mockResolvedValue([master('m1', true, 'Główne CV')]);
  api.importUrl.mockResolvedValue({
    source_url: 'https://example.com/job/123',
    job_description: importedDescription,
  });
  api.enqueue.mockResolvedValue({ item_id: 'queued-1', status: 'pending' });
  api.prepare.mockResolvedValue({ fingerprint: 'f'.repeat(64), questions: [] });
});

async function renderPage() {
  const view = render(<TailorPage />);
  await act(async () => {});
  return view;
}

async function goToReview() {
  await renderPage();
  fireEvent.click(screen.getByRole('button', { name: 'common.next' }));
  fireEvent.change(screen.getByRole('textbox', { name: 'queue.form.jobUrlLabel' }), {
    target: { value: 'https://example.com/job/123' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'queue.form.importUrl' }));
  await screen.findByText('tailor.offerImported');
  expect(screen.queryByRole('textbox', { name: 'tailor.pasteJobDescription' })).toBeNull();
  expect(screen.queryByRole('textbox', { name: 'queue.form.jobUrlLabel' })).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'common.next' }));
  fireEvent.click(screen.getByRole('button', { name: 'common.next' }));
}

describe('tailor page four-step flow', () => {
  it('announces new answer questions once and keeps them readable after rerender', async () => {
    api.prepare.mockResolvedValue({
      fingerprint: 'f'.repeat(64),
      questions: [
        {
          id: 'q1',
          keyword: 'Python',
          question: 'How have you used Python?',
          answer_mode: 'options',
          options: { a: 'Used professionally', b: 'Used basically', c: 'Not used' },
        },
      ],
    });
    const view = await renderPage();
    await screen.findByText('Główne CV');
    fireEvent.click(screen.getByRole('button', { name: 'common.next' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'queue.form.jobUrlLabel' }), {
      target: { value: 'https://example.com/job/123' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'common.next' }));
    await screen.findByRole('heading', { name: 'tailor.steps.settings' });
    fireEvent.click(screen.getByRole('button', { name: 'common.next' }));
    fireEvent.click(screen.getByRole('button', { name: 'tailor.generateTailored' }));

    expect(await screen.findByText('tailor.waitingForAnswers')).toHaveClass('text-ink');
    expect(screen.getByText('How have you used Python?')).toBeInTheDocument();
    expect(api.tones).toBe(2);
    view.rerender(<TailorPage />);
    expect(api.tones).toBe(2);
  });

  it('restores an already waiting question after refresh without replaying the sound', async () => {
    localStorage.setItem(
      'active_tailor_draft',
      JSON.stringify({
        step: 4,
        masterResumeId: 'm1',
        jobDescription: importedDescription,
        selectedPromptId: 'keywords',
        heavyPreparation: {
          fingerprint: 'f'.repeat(64),
          resumeId: 'm1',
          jobDescription: importedDescription,
          questions: [{ id: 'q1', keyword: 'Python', question: 'How have you used Python?' }],
        },
      })
    );

    await renderPage();

    expect(await screen.findByText('tailor.waitingForAnswers')).toBeInTheDocument();
    expect(screen.getByText('How have you used Python?')).toBeInTheDocument();
    expect(api.tones).toBe(0);
  });

  it('auto-selects a single master and keeps generation actions until the review step', async () => {
    await renderPage();
    expect(screen.getByText('Główne CV')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^tailor\.selectResume/ })).toBeNull();
    expect(screen.queryByRole('button', { name: 'tailor.generateTailored' })).toBeNull();
    expect(screen.getByRole('link', { name: 'common.back' })).toHaveAttribute('href', '/dashboard');
    expect(screen.getByRole('link', { name: 'nav.queue' })).toHaveAttribute('href', '/queue');
  });

  it('shows a picker for multiple master resumes and starts on the default one', async () => {
    api.list.mockResolvedValue([master('m1', false, 'CV A'), master('m2', true, 'CV B')]);
    await renderPage();
    expect(screen.getByRole('button', { name: /^tailor\.selectResume/ })).toHaveTextContent('CV B');
  });

  it('imports the offer, advances to review, then queues with the selected CV and returns to the queue', async () => {
    await goToReview();
    expect(screen.getByRole('heading', { name: 'tailor.steps.review' })).toBeInTheDocument();
    expect(screen.getByText('Główne CV')).toBeInTheDocument();
    expect(screen.getByText('tailor.promptOptions.keywords.label')).toBeInTheDocument();
    const descriptionDetails = screen
      .getByText('tailor.steps.descriptionReview')
      .closest('details') as HTMLDetailsElement;
    expect(descriptionDetails.open).toBe(false);
    fireEvent.click(screen.getByText('tailor.steps.descriptionReview'));
    expect(descriptionDetails.open).toBe(true);
    expect(within(descriptionDetails).getByText(importedDescription)).toBeInTheDocument();

    const stepNav = screen.getByRole('navigation', { name: 'tailor.steps.label' });
    expect(within(stepNav).getAllByRole('listitem')).toHaveLength(4);
    fireEvent.click(screen.getByRole('button', { name: 'queue.form.submit' }));
    await waitFor(() => expect(api.enqueue).toHaveBeenCalled());
    expect(api.enqueue).toHaveBeenCalledWith(
      'm1',
      importedDescription,
      0,
      undefined,
      undefined,
      undefined,
      'keywords',
      'https://example.com/job/123',
      undefined,
      undefined,
      2
    );
    expect(api.push).toHaveBeenCalledWith('/queue');
  });

  it('opens the generated resume automatically after direct tailoring completes', async () => {
    api.startOperation.mockResolvedValue({
      item_id: 'operation-1',
      resume_id: 'm1',
      job_description_snippet: 'Junior technical specialist',
      role: 'Junior Technical Specialist',
      company: 'Example',
      job_req_id: '',
      status: 'pending',
      tailored_resume_id: null,
      title: 'Junior Technical Specialist @ Example',
      job_id: 'job-1',
      error: null,
      rate_limit_seconds: 0,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    });
    api.fetchOperation.mockResolvedValue({
      item_id: 'operation-1',
      resume_id: 'm1',
      job_description_snippet: 'Junior technical specialist',
      role: 'Junior Technical Specialist',
      company: 'Example',
      job_req_id: '',
      status: 'completed',
      tailored_resume_id: 'tailored-1',
      title: 'Junior Technical Specialist @ Example',
      job_id: 'job-1',
      error: null,
      rate_limit_seconds: 0,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    });

    await goToReview();
    expect(screen.queryByRole('link', { name: 'queue.monitor.viewResume' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'tailor.generateTailored' }));

    await waitFor(() => expect(api.push).toHaveBeenCalledWith('/resumes/tailored-1'), {
      timeout: 4000,
    });
    expect(api.startOperation).toHaveBeenCalled();
    expect(api.enqueue).not.toHaveBeenCalled();
    expect(localStorage.getItem('active_tailor_operation_id')).toBeNull();
    expect(screen.queryByRole('link', { name: 'queue.monitor.viewResume' })).toBeNull();
  });
});
