import React from 'react';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import QueuePage from '@/app/(default)/queue/page';
import { QueueItemInProgressError, type QueueBatch, type QueueItem } from '@/lib/api/resume';

const listResumes = vi.fn();
const fetchQueue = vi.fn();
const addJob = vi.fn();
const removeItem = vi.fn();
const clearItems = vi.fn();
const parseMetadata = vi.fn();
const prepareQueueHeavy = vi.fn();
const promptConfig = vi.fn();
const importOffer = vi.fn();
const fetchResume = vi.fn();
const fetchSavedOffers = vi.fn();
const deleteSavedOffer = vi.fn();
const listBatches = vi.fn();
const getBatch = vi.fn();
const createBatch = vi.fn();
const answerBatch = vi.fn();
const retryBatch = vi.fn();
const tone = vi.hoisted(() => ({ starts: 0 }));

class TestAudioContext {
  currentTime = 0;
  destination = {};
  state: AudioContextState = 'running';

  createOscillator() {
    return {
      type: 'sine',
      frequency: { value: 0 },
      connect: vi.fn(),
      start: () => (tone.starts += 1),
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

const translate = (key: string, params?: Record<string, string | number>) =>
  params ? `${key}:${Object.values(params).join(',')}` : key;

vi.mock('@/lib/i18n', () => ({ useTranslations: () => ({ t: translate, locale: 'en' }) }));
const systemStatus = vi.hoisted(() => ({ loading: false }));
vi.mock('@/lib/context/status-cache', () => ({
  useStatusCache: () => ({
    status: systemStatus.loading ? null : { llm_configured: true },
    isLoading: systemStatus.loading,
    incrementJobs: vi.fn(),
  }),
}));
vi.mock('@/lib/api/config', () => ({
  fetchPromptConfig: (...args: unknown[]) => promptConfig(...args),
}));
vi.mock('@/lib/api/resume', () => ({
  fetchResumeList: (...args: unknown[]) => listResumes(...args),
  fetchResume: (...args: unknown[]) => fetchResume(...args),
  fetchJobQueue: (...args: unknown[]) => fetchQueue(...args),
  fetchQueueBatches: (...args: unknown[]) => listBatches(...args),
  fetchQueueBatch: (...args: unknown[]) => getBatch(...args),
  createQueueBatch: (...args: unknown[]) => createBatch(...args),
  submitQueueBatchAnswers: (...args: unknown[]) => answerBatch(...args),
  retryQueueBatchOffer: (...args: unknown[]) => retryBatch(...args),
  addJobToQueue: (...args: unknown[]) => addJob(...args),
  deleteQueueItem: (...args: unknown[]) => removeItem(...args),
  clearQueueItems: (...args: unknown[]) => clearItems(...args),
  parseJobMetadata: (...args: unknown[]) => parseMetadata(...args),
  importJobOfferUrl: (...args: unknown[]) => importOffer(...args),
  JobOfferImportError: class JobOfferImportError extends Error {
    code: string;
    constructor(code: string) {
      super(code);
      this.code = code;
    }
  },
  fetchSavedJobOffers: (...args: unknown[]) => fetchSavedOffers(...args),
  deleteSavedJobOffer: (...args: unknown[]) => deleteSavedOffer(...args),
  prepareQueueHeavy: (...args: unknown[]) => prepareQueueHeavy(...args),
  QueueItemInProgressError: class QueueItemInProgressError extends Error {},
}));

const JOB_DESCRIPTION =
  'Job Title: Staff Engineer\nCompany: Acme\nBuild payment systems with Python and Postgres.';

const item = (id: string, status: QueueItem['status'], extra: Partial<QueueItem> = {}) =>
  ({
    item_id: id,
    resume_id: 'm1',
    job_description_snippet: `${id} snippet`,
    role: `${id} role`,
    company: 'Acme',
    job_req_id: '',
    status,
    tailored_resume_id: null,
    title: null,
    job_id: null,
    error: null,
    rate_limit_seconds: 5,
    created_at: '2026-10-01T10:00:00Z',
    updated_at: '2026-10-01T10:00:00Z',
    ...extra,
  }) satisfies QueueItem;

const batch = (overrides: Record<string, unknown> = {}) => ({
  batch_id: 'batch-1',
  resume_id: 'm1',
  status: 'processing',
  active_index: 0,
  prompt_id: 'ronaldinho',
  max_pages: null,
  rate_limit_seconds: 5,
  heavy_strength: 'safe',
  offers: [
    {
      job_description: JOB_DESCRIPTION,
      role: 'Platform Engineer',
      company: 'Acme',
      job_req_id: '',
      source_url: 'https://example.com/job/platform',
      status: 'processing',
      questions: [],
      contexts: [],
      answers: [],
      analysis: null,
      fingerprint: null,
      queue_item_id: null,
      error: null,
    },
  ],
  error: null,
  created_at: '2026-01-01T10:00:00Z',
  updated_at: '2026-01-01T10:00:00Z',
  ...overrides,
});

const waitingBatch = (
  promptId: string,
  questions: QueueBatch['offers'][number]['questions'],
  offerOverrides: Partial<QueueBatch['offers'][number]> = {}
) =>
  batch({
    status: 'waiting_for_answers',
    prompt_id: promptId,
    offers: [
      {
        ...batch().offers[0],
        status: 'waiting_for_answers',
        questions,
        fingerprint: 'f'.repeat(64),
        ...offerOverrides,
      },
    ],
  });

const restoreBatch = (snapshot: ReturnType<typeof batch>) => {
  listBatches.mockResolvedValue([snapshot]);
  getBatch.mockResolvedValue(snapshot);
};

const beginBatchWithImportedOffer = async () => {
  render(<QueuePage />);
  await screen.findByText('Backend track');
  await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.next' })));
  fireEvent.change(screen.getByLabelText('queue.form.jobUrlLabel'), {
    target: { value: 'https://pracuj.pl/oferta/platform-engineer' },
  });
  await screen.findByText('Platform Engineer');
  await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.next' })));
  await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.next' })));
  await act(async () =>
    fireEvent.click(screen.getByRole('button', { name: 'queue.wizard.start' }))
  );
};

const HEAVY_PLUS_ANALYSIS = {
  hard_must_have: ['Critical requirement'],
  hard_nice_to_have: [],
  soft_skills: [],
  responsibilities_and_business_goal: [],
  ats_keywords: [],
  company_profile: [],
  company_culture_and_tone: [],
  company_relevant_challenges: [],
  resume_strengths: [],
  generic_or_weak_copy: [],
  irrelevant_or_outdated_content: [],
  overlap_points: [],
  gaps: [],
  company_sources: [],
};

beforeEach(() => {
  vi.clearAllMocks();
  // Drop queued one-off results a failed test may leave behind.
  for (const fn of [
    listResumes,
    fetchQueue,
    addJob,
    removeItem,
    clearItems,
    parseMetadata,
    prepareQueueHeavy,
    importOffer,
    fetchResume,
    fetchSavedOffers,
    deleteSavedOffer,
    listBatches,
    getBatch,
    createBatch,
    answerBatch,
    retryBatch,
  ]) {
    fn.mockReset();
  }
  promptConfig.mockReset();
  promptConfig.mockResolvedValue({
    default_prompt_id: 'keywords',
    prompt_options: [{ id: 'keywords' }, { id: 'nudge' }],
  });
  localStorage.clear();
  tone.starts = 0;
  vi.stubGlobal('AudioContext', TestAudioContext as unknown as typeof AudioContext);
  systemStatus.loading = false;
  listResumes.mockResolvedValue([
    {
      resume_id: 'm1',
      title: 'Backend track',
      filename: 'cv.pdf',
      is_master: true,
      is_default_master: true,
      processing_status: 'ready',
      created_at: '2026-01-01',
      updated_at: '2026-01-01',
      parent_id: null,
    },
  ]);
  fetchQueue.mockResolvedValue([]);
  listBatches.mockResolvedValue([]);
  createBatch.mockImplementation(async (payload: Record<string, unknown>) =>
    batch({
      status: 'processing',
      offers: (payload.offers as Array<Record<string, unknown>>).map((offer) => ({
        ...offer,
        status: 'processing',
        questions: [],
        contexts: [],
        answers: [],
        analysis: null,
        fingerprint: null,
        queue_item_id: null,
        error: null,
      })),
    })
  );
  answerBatch.mockResolvedValue(
    batch({ status: 'pending', offers: [{ ...batch().offers[0], status: 'ready' }] })
  );
  retryBatch.mockResolvedValue(batch({ status: 'pending' }));
  getBatch.mockImplementation(async (id: string) => batch({ batch_id: id }));
  fetchSavedOffers.mockResolvedValue([]);
  deleteSavedOffer.mockResolvedValue(undefined);
  fetchResume.mockResolvedValue({ processed_resume: null, raw_resume: null });
  importOffer.mockResolvedValue({
    role: 'Platform Engineer',
    company: 'Acme',
    job_req_id: '',
    source_url: 'https://pracuj.pl/oferta/platform-engineer',
    job_description: JOB_DESCRIPTION,
  });
  parseMetadata.mockResolvedValue({ role: '', company: '', job_req_id: '' });
  prepareQueueHeavy.mockResolvedValue({ fingerprint: 'f'.repeat(64), questions: [] });
});

describe('queue page', () => {
  it('restores waiting questions, selected contexts, and persisted answers from the batch snapshot', async () => {
    const snapshot = batch({
      status: 'waiting_for_answers',
      offers: [
        {
          ...batch().offers[0],
          status: 'waiting_for_answers',
          questions: [
            {
              id: 'q1',
              keyword: 'Kubernetes',
              question: 'Which Kubernetes work have you done?',
              answer_mode: 'activities',
              fact_kind: 'experience',
              activities: ['Configured clusters'],
            },
          ],
          contexts: [
            {
              id: 'workExperience:0',
              label: 'Platform Engineer · Acme',
              section: 'workExperience',
              entry_index: 0,
            },
          ],
          answers: [
            {
              id: 'q1',
              activities: ['Configured clusters'],
              context_ids: ['workExperience:0'],
              none: false,
            },
          ],
          fingerprint: 'f'.repeat(64),
        },
      ],
    });
    listBatches.mockResolvedValue([snapshot]);
    getBatch.mockResolvedValue(snapshot);

    render(<QueuePage />);

    expect(await screen.findByText('Which Kubernetes work have you done?')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Configured clusters' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    expect(screen.getByRole('button', { name: 'Platform Engineer · Acme' })).toHaveAttribute(
      'aria-pressed',
      'true'
    );
    expect(screen.getByRole('button', { name: 'tailor.heavyContinue' })).not.toBeDisabled();
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyContinue' }))
    );
    expect(answerBatch).toHaveBeenCalledWith('batch-1', 0, [
      {
        id: 'q1',
        keyword: 'Kubernetes',
        answer_mode: 'activities',
        fact_kind: 'experience',
        activities: ['Configured clusters'],
        context_ids: ['workExperience:0'],
        none: false,
      },
    ]);
    expect(addJob).not.toHaveBeenCalled();
    expect(tone.starts).toBeGreaterThan(0);
    expect(createBatch).not.toHaveBeenCalled();
    expect(prepareQueueHeavy).not.toHaveBeenCalled();
  });

  it('restores a running batch and polls its durable snapshot without creating another batch', async () => {
    const snapshot = batch({
      offers: [
        { ...batch().offers[0], queue_item_id: 'q-item-1' },
        { ...batch().offers[0], role: 'Next Platform', status: 'pending' },
      ],
    });
    listBatches.mockResolvedValue([snapshot]);
    getBatch.mockResolvedValue(snapshot);
    fetchQueue.mockResolvedValue([item('q-item-1', 'processing')]);

    render(<QueuePage />);

    expect(await screen.findByText('Platform Engineer')).toBeInTheDocument();
    expect(await screen.findByText('common.processing')).toBeInTheDocument();
    await waitFor(() => expect(getBatch).toHaveBeenCalledWith('batch-1'));
    const advanced = batch({
      status: 'processing',
      active_index: 1,
      offers: [
        { ...batch().offers[0], status: 'failed', error: 'failed' },
        { ...batch().offers[0], role: 'Next Platform', status: 'processing' },
      ],
    });
    getBatch.mockResolvedValue(advanced);
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'queue.monitor.refresh' }))
    );
    expect(await screen.findByText('Next Platform')).toBeInTheDocument();
    expect(createBatch).not.toHaveBeenCalled();
    expect(addJob).not.toHaveBeenCalled();
  });

  it('polls the restored batch until backend reports completion', async () => {
    vi.useFakeTimers();
    const running = batch({
      offers: [
        { ...batch().offers[0], queue_item_id: 'q-item-1' },
        { ...batch().offers[0], role: 'Second Offer', status: 'pending' },
      ],
    });
    const completed = batch({
      status: 'completed',
      active_index: 2,
      offers: [
        { ...batch().offers[0], status: 'completed' },
        { ...batch().offers[0], role: 'Second Offer', status: 'completed' },
      ],
    });
    listBatches.mockResolvedValue([running]);
    getBatch.mockResolvedValueOnce(running).mockResolvedValueOnce(completed);
    const view = render(<QueuePage />);

    await act(async () => {});
    expect(getBatch).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2500);
    });
    expect(getBatch).toHaveBeenCalledTimes(2);
    expect(screen.getByText('queue.wizard.finished')).toBeInTheDocument();
    expect(createBatch).not.toHaveBeenCalled();
    view.unmount();
    vi.useRealTimers();
  });

  it('restores completed batches without creating a duplicate batch', async () => {
    const snapshot = batch({
      status: 'completed',
      active_index: 1,
      offers: [{ ...batch().offers[0], status: 'completed' }],
    });
    listBatches.mockResolvedValue([snapshot]);
    getBatch.mockResolvedValue(snapshot);

    render(<QueuePage />);

    expect(await screen.findByText('queue.wizard.finished')).toBeInTheDocument();
    expect(createBatch).not.toHaveBeenCalled();
  });

  it('creates exactly one persistent batch when Start is clicked', async () => {
    await beginBatchWithImportedOffer();
    await waitFor(() => expect(createBatch).toHaveBeenCalledTimes(1));
    expect(createBatch.mock.calls[0]?.[0]).toMatchObject({
      resume_id: 'm1',
      prompt_id: 'ronaldinho',
      rate_limit_seconds: 5,
      offers: [{ role: 'Platform Engineer', company: 'Acme', job_description: JOB_DESCRIPTION }],
    });
    expect(addJob).not.toHaveBeenCalled();
  });

  it('reflects backend failed-to-next advancement without starting another batch', async () => {
    const first = {
      ...batch().offers[0],
      role: 'Failed Platform',
      status: 'failed',
      error: 'failed',
    };
    const second = { ...batch().offers[0], role: 'Next Platform', status: 'processing' };
    const advancing = batch({ status: 'processing', active_index: 1, offers: [first, second] });
    listBatches.mockResolvedValue([advancing]);
    getBatch.mockResolvedValue(advancing);

    render(<QueuePage />);

    expect(await screen.findByText('Failed Platform')).toBeInTheDocument();
    expect(screen.getByText('Next Platform')).toBeInTheDocument();
    expect(screen.getByText('queue.wizard.status.failed')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'common.retry' })).toBeDisabled();
    expect(createBatch).not.toHaveBeenCalled();
  });

  it('manually retries a failed offer in a completed durable batch', async () => {
    const failed = {
      ...batch().offers[0],
      role: 'Failed Platform',
      status: 'failed',
      error: 'failed',
    };
    const completed = batch({ status: 'completed', active_index: 1, offers: [failed] });
    listBatches.mockResolvedValue([completed]);
    getBatch.mockResolvedValue(completed);
    render(<QueuePage />);
    const retryButton = await screen.findByRole('button', { name: 'common.retry' });
    retryBatch.mockResolvedValue(
      batch({
        status: 'pending',
        active_index: 0,
        offers: [{ ...failed, status: 'pending', error: null }],
      })
    );
    await act(async () => fireEvent.click(retryButton));

    expect(retryBatch).toHaveBeenCalledWith('batch-1', 0);
    expect(createBatch).not.toHaveBeenCalled();
    expect(await screen.findByText('queue.wizard.status.pending')).toBeInTheDocument();
  });

  it('loads saved offer drafts into the preparation step and can discard one', async () => {
    fetchSavedOffers.mockResolvedValue([
      {
        job_id: 'saved-1',
        source_url: 'https://www.pracuj.pl/praca/platform-engineer,oferta,123',
        job_description: JOB_DESCRIPTION,
        role: 'Saved Platform Engineer',
        company: 'Acme',
        job_req_id: '',
        summary: 'Budowanie platformy dla zespołów.',
        created_at: '2026-01-01T10:00:00Z',
      },
    ]);

    render(<QueuePage />);

    expect(await screen.findByText('Saved Platform Engineer')).toBeInTheDocument();
    expect(screen.getByLabelText('queue.wizard.listLabel')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /queue\.wizard\.removeOffer/ }));

    await waitFor(() => expect(deleteSavedOffer).toHaveBeenCalledWith('saved-1'));
    await waitFor(() => expect(screen.queryByText('Saved Platform Engineer')).toBeNull());
  });

  it('opens the processing step when a queue is already active', async () => {
    fetchQueue.mockResolvedValue([item('running', 'processing')]);

    render(<QueuePage />);

    const processingStep = await screen.findByRole('button', {
      name: /queue\.wizard\.steps\.processing/,
    });
    await waitFor(() => expect(fetchQueue).toHaveBeenCalledWith('m1'));
    await waitFor(() => expect(processingStep).toHaveAttribute('aria-current', 'step'));
    expect(screen.getByText('queue.monitor.title')).toBeTruthy();
    expect(screen.getByText('running role')).toBeTruthy();
    expect(screen.getByRole('button', { name: /queue\.wizard\.steps\.resume/ })).toBeDisabled();
  });

  it('reopens the queue monitor when the latest queue item has finished', async () => {
    fetchQueue.mockResolvedValue([item('finished', 'completed')]);

    render(<QueuePage />);

    const processingStep = screen.getByRole('button', {
      name: /queue\.wizard\.steps\.processing/,
    });
    await waitFor(() => expect(processingStep).toHaveAttribute('aria-current', 'step'));
    expect(screen.getByText('finished role')).toBeTruthy();
    expect(screen.getByRole('button', { name: /queue\.wizard\.steps\.resume/ })).not.toBeDisabled();
  });

  it('uses the active offer checkpoint from the durable batch and stores Heavy answers there', async () => {
    const snapshot = waitingBatch('heavy', [
      { id: 'q1', keyword: 'Python', question: 'How have you used Python?' },
    ]);
    restoreBatch(snapshot);
    render(<QueuePage />);

    expect(await screen.findByText('How have you used Python?')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyChoiceUsed' }));
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyContinue' }))
    );

    expect(answerBatch).toHaveBeenCalledWith('batch-1', 0, [
      {
        id: 'q1',
        keyword: 'Python',
        answer_mode: 'options',
        fact_kind: 'technical_skill',
        level: 'used',
        context: '',
      },
    ]);
    expect(addJob).not.toHaveBeenCalled();
  });

  it('submits completed Heavy answers with the preparation fingerprint', async () => {
    const snapshot = waitingBatch(
      'heavy_plus',
      [
        ...Array.from({ length: 5 }, (_, index) => ({
          id: `q${index + 1}`,
          keyword: `Skill ${index + 1}`,
          question: `Question ${index + 1}`,
          answer_mode: 'options' as const,
          options: {
            a: `Used answer ${index + 1}`,
            b: `Basic answer ${index + 1}`,
            c: `None answer ${index + 1}`,
          },
        })),
      ],
      { analysis: HEAVY_PLUS_ANALYSIS }
    );
    restoreBatch(snapshot);
    render(<QueuePage />);

    await screen.findByText('Question 1');
    const analysisSummary = screen.getByText('tailor.heavyPlus.analysisTitle').closest('summary')!;
    expect(analysisSummary.closest('details')).not.toHaveAttribute('open');
    fireEvent.click(analysisSummary);
    expect(analysisSummary.closest('details')).toHaveAttribute('open');
    fireEvent.click(analysisSummary);
    expect(analysisSummary.closest('details')).not.toHaveAttribute('open');
    for (let index = 1; index <= 5; index++) {
      fireEvent.click(screen.getByRole('button', { name: `aUsed answer ${index}` }));
    }
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyContinue' }))
    );

    expect(answerBatch).toHaveBeenCalledWith(
      'batch-1',
      0,
      expect.arrayContaining([
        expect.objectContaining({ id: 'q1', level: 'used', context: 'Used answer 1' }),
        expect.objectContaining({ id: 'q5', level: 'used', context: 'Used answer 5' }),
      ])
    );
    expect(answerBatch.mock.calls[0]?.[2]).toHaveLength(5);
    expect(addJob).not.toHaveBeenCalled();
  });

  it('submits every Heavy+ option and the prepared analysis', async () => {
    const snapshot = waitingBatch(
      'heavy_plus',
      Array.from({ length: 5 }, (_, index) => ({
        id: `q${index + 1}`,
        keyword: `Skill ${index + 1}`,
        question: `Question ${index + 1}`,
        answer_mode: 'options' as const,
        options: {
          a: `Used answer ${index + 1}`,
          b: `Basic answer ${index + 1}`,
          c: `None answer ${index + 1}`,
        },
      })),
      { analysis: HEAVY_PLUS_ANALYSIS }
    );
    restoreBatch(snapshot);
    render(<QueuePage />);
    await screen.findByText('Question 1');
    const analysisSummary = screen.getByText('tailor.heavyPlus.analysisTitle').closest('summary')!;
    expect(analysisSummary.closest('details')).not.toHaveAttribute('open');
    fireEvent.click(analysisSummary);
    expect(analysisSummary.closest('details')).toHaveAttribute('open');
    fireEvent.click(analysisSummary);
    expect(analysisSummary.closest('details')).not.toHaveAttribute('open');

    for (let index = 1; index <= 5; index++) {
      fireEvent.click(screen.getByRole('button', { name: `aUsed answer ${index}` }));
    }
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyContinue' }))
    );

    expect(answerBatch.mock.calls[0]?.[2]).toHaveLength(5);
    expect(answerBatch.mock.calls[0]?.[2]).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ id: 'q1', level: 'used', context: 'Used answer 1' }),
        expect.objectContaining({ id: 'q5', level: 'used', context: 'Used answer 5' }),
      ])
    );
    expect(addJob).not.toHaveBeenCalled();
  });

  it('submits Ronaldinho interview answers in the format required by the queue API', async () => {
    promptConfig.mockResolvedValue({
      default_prompt_id: 'ronaldinho',
      prompt_options: [{ id: 'ronaldinho' }],
    });
    const snapshot = waitingBatch(
      'ronaldinho',
      [
        {
          id: 'q1',
          keyword: 'Kubernetes',
          question: 'Which Kubernetes work have you done?',
          answer_mode: 'activities',
          activities: ['Configured clusters'],
        },
      ],
      {
        contexts: [
          {
            id: 'workExperience:0',
            label: 'Platform Engineer · Acme',
            section: 'workExperience',
            entry_index: 0,
          },
        ],
        analysis: HEAVY_PLUS_ANALYSIS,
      }
    );
    restoreBatch(snapshot);
    render(<QueuePage />);
    await screen.findByText('Which Kubernetes work have you done?');

    const continueButton = screen.getByRole('button', { name: 'tailor.heavyContinue' });
    expect(continueButton).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Configured clusters' }));
    expect(continueButton).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Platform Engineer · Acme' }));
    expect(continueButton).not.toBeDisabled();
    await act(async () => fireEvent.click(continueButton));

    expect(answerBatch.mock.calls[0]?.[2]).toEqual([
      {
        id: 'q1',
        keyword: 'Kubernetes',
        answer_mode: 'activities',
        fact_kind: 'experience',
        activities: ['Configured clusters'],
        context_ids: ['workExperience:0'],
        none: false,
      },
    ]);
    expect(addJob).not.toHaveBeenCalled();
  });

  it('shows each item with a translated status, its failure and a link to the result', async () => {
    fetchQueue.mockResolvedValue([
      item('done', 'completed', { tailored_resume_id: 't1', title: 'Staff @ Acme' }),
      item('broken', 'failed', { error: 'timeout' }),
      item('odd', 'failed', { error: 'something unexpected' }),
    ]);
    render(<QueuePage />);

    const done = (await screen.findByText('Staff @ Acme')).closest('li')!;
    expect(within(done).getByText('queue.status.completed')).toBeTruthy();
    expect(
      within(done).getByRole('link', { name: 'queue.monitor.viewResume' }).getAttribute('href')
    ).toBe('/resumes/t1');
    const broken = screen.getByText('broken role').closest('li')!;
    expect(within(broken).getByText('queue.errors.item.timeout')).toBeTruthy();
    const odd = screen.getByText('odd role').closest('li')!;
    expect(within(odd).getByText('queue.errors.item.failed')).toBeTruthy();
  });

  it('creates a durable Heavy batch with selected settings and no strength prompt', async () => {
    promptConfig.mockResolvedValue({
      default_prompt_id: 'heavy',
      prompt_options: [{ id: 'heavy' }],
    });
    await beginBatchWithImportedOffer();

    await waitFor(() => expect(createBatch).toHaveBeenCalledTimes(1));
    expect(createBatch.mock.calls[0]?.[0]).toMatchObject({
      resume_id: 'm1',
      prompt_id: 'heavy',
      rate_limit_seconds: 5,
      offers: [
        {
          role: 'Platform Engineer',
          company: 'Acme',
          source_url: 'https://pracuj.pl/oferta/platform-engineer',
        },
      ],
    });
    expect(createBatch.mock.calls[0]?.[0]).not.toHaveProperty('heavy_strength');
    expect(addJob).not.toHaveBeenCalled();
  });

  it('requires answers to durable Heavy questions and has no skip button', async () => {
    const snapshot = waitingBatch('heavy', [
      { id: 'q1', keyword: 'Jira', question: 'Have you used Jira?' },
    ]);
    restoreBatch(snapshot);
    render(<QueuePage />);

    expect(await screen.findByText('Have you used Jira?')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'tailor.heavyContinue' })).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'tailor.heavySkip' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyChoiceNone' }));
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyContinue' }))
    );

    expect(answerBatch).toHaveBeenCalledWith('batch-1', 0, [
      {
        id: 'q1',
        keyword: 'Jira',
        answer_mode: 'options',
        fact_kind: 'technical_skill',
        level: 'none',
        context: '',
      },
    ]);
    expect(addJob).not.toHaveBeenCalled();
  });

  it('shows and checkpoints questions in the default keyword mode', async () => {
    const snapshot = waitingBatch('keywords', [
      { id: 'q1', keyword: 'Jira', question: 'Have you used Jira?' },
    ]);
    restoreBatch(snapshot);
    render(<QueuePage />);

    expect(await screen.findByText('Have you used Jira?')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyChoiceBasic' }));
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyContinue' }))
    );
    expect(answerBatch).toHaveBeenCalledWith('batch-1', 0, [
      { id: 'q1', keyword: 'Jira', level: 'basic', context: '' },
    ]);
  });

  it('rejects an imported offer that is too short before creating a batch', async () => {
    importOffer.mockResolvedValue({
      role: '',
      company: '',
      job_req_id: '',
      source_url: 'https://example.com/job/short',
      job_description: 'Too short',
    });
    render(<QueuePage />);
    await screen.findByText('Backend track');
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.next' })));
    fireEvent.change(screen.getByLabelText('queue.form.jobUrlLabel'), {
      target: { value: 'https://example.com/job/short' },
    });

    expect(await screen.findByText('tailor.errors.jobDescriptionTooShort')).toBeInTheDocument();
    expect(createBatch).not.toHaveBeenCalled();
  });
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe('queue reads', () => {
  it('waits for the master resume before the first read', async () => {
    const masters = deferred<unknown[]>();
    listResumes.mockReturnValue(masters.promise);
    render(<QueuePage />);
    await act(async () => {});
    expect(fetchQueue).not.toHaveBeenCalled();

    await act(async () =>
      masters.resolve([
        {
          resume_id: 'm1',
          title: 'Backend track',
          is_master: true,
          is_default_master: true,
          processing_status: 'ready',
        },
      ])
    );
    await waitFor(() => expect(fetchQueue).toHaveBeenCalled());
    expect(fetchQueue.mock.calls.every(([resumeId]) => resumeId === 'm1')).toBe(true);
  });

  it('ignores a read that a newer read superseded', async () => {
    const slow = deferred<QueueItem[]>();
    fetchQueue
      .mockReturnValueOnce(slow.promise)
      .mockResolvedValueOnce([item('fresh', 'completed')]);
    render(<QueuePage />);
    await waitFor(() => expect(fetchQueue).toHaveBeenCalledTimes(1));

    openQueueMonitor();
    fireEvent.click(screen.getByRole('button', { name: 'queue.monitor.refresh' }));
    expect(await screen.findByText('fresh role')).toBeTruthy();
    await act(async () => slow.resolve([item('stale', 'completed')]));

    expect(screen.queryByText('stale role')).toBeNull();
    expect(screen.getByText('fresh role')).toBeTruthy();
  });

  it('does not restore an item deleted while an older read was in flight', async () => {
    fetchQueue.mockResolvedValueOnce([item('a', 'completed'), item('b', 'completed')]);
    render(<QueuePage />);
    const row = (await screen.findByText('a role')).closest('li')!;

    const inFlight = deferred<QueueItem[]>();
    fetchQueue.mockReturnValueOnce(inFlight.promise);
    fireEvent.click(screen.getByRole('button', { name: 'queue.monitor.refresh' }));
    removeItem.mockResolvedValue(undefined);
    await act(async () => {
      fireEvent.click(within(row).getByRole('button', { name: 'queue.monitor.remove' }));
    });
    expect(screen.queryByText('a role')).toBeNull();

    await act(async () => inFlight.resolve([item('a', 'completed'), item('b', 'completed')]));
    expect(screen.queryByText('a role')).toBeNull();
    expect(screen.getByText('b role')).toBeTruthy();
  });
});

const masterRow = (id: string, title: string, isDefault = false) => ({
  resume_id: id,
  title,
  filename: `${id}.pdf`,
  is_master: true,
  is_default_master: isDefault,
  processing_status: 'ready',
  created_at: '2026-01-01',
  updated_at: '2026-01-01',
  parent_id: null,
});

const chooseMaster = (title: string) => {
  fireEvent.click(screen.getByRole('button', { name: /queue\.wizard\.steps\.resume/ }));
  fireEvent.click(screen.getByRole('button', { name: /Backend track/ }));
  fireEvent.click(screen.getByRole('option', { name: new RegExp(title) }));
};

const openQueueMonitor = () =>
  fireEvent.click(screen.getByRole('button', { name: /queue\.wizard\.steps\.processing/ }));

describe('without a master resume', () => {
  it.each([
    ['has none', () => listResumes.mockResolvedValue([])],
    ['cannot be loaded', () => listResumes.mockRejectedValue(new Error('offline'))],
  ])('never reads or clears the unfiltered queue when the resume list %s', async (_, setup) => {
    setup();
    vi.spyOn(console, 'error').mockImplementation(() => {});
    render(<QueuePage />);

    openQueueMonitor();
    expect(await screen.findByText('queue.monitor.emptyTitle')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'queue.monitor.refresh' }));
    await act(async () => {});

    expect(fetchQueue).not.toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: 'queue.monitor.clearAll' })).toBeNull();
    expect(clearItems).not.toHaveBeenCalled();
  });
});

describe('switching master resumes', () => {
  beforeEach(() => {
    listResumes.mockResolvedValue([
      masterRow('m1', 'Backend track', true),
      masterRow('m2', 'Design track'),
    ]);
  });

  it('restores the master resume used for the last queue', async () => {
    localStorage.setItem('queue_resume_id', 'm2');
    fetchQueue.mockImplementation((id: string) =>
      Promise.resolve(id === 'm2' ? [item('running', 'processing', { resume_id: 'm2' })] : [])
    );

    render(<QueuePage />);

    const processingStep = screen.getByRole('button', {
      name: /queue\.wizard\.steps\.processing/,
    });
    await waitFor(() => expect(fetchQueue).toHaveBeenCalledWith('m2'));
    await waitFor(() => expect(processingStep).toHaveAttribute('aria-current', 'step'));
    expect(screen.getByText('running role')).toBeTruthy();
  });

  it('drops the previous master rows at once instead of leaving them actionable', async () => {
    const second = deferred<QueueItem[]>();
    fetchQueue.mockImplementation((id: string) =>
      id === 'm1' ? Promise.resolve([item('first', 'completed')]) : second.promise
    );
    render(<QueuePage />);
    await screen.findByText('first role');

    chooseMaster('Design track');

    expect(screen.queryByText('first role')).toBeNull();
    expect(screen.queryByRole('button', { name: 'queue.monitor.clearAll' })).toBeNull();
    expect(screen.getByText('common.loading')).toBeTruthy();
    expect(fetchQueue).toHaveBeenLastCalledWith('m2');
    await act(async () => second.resolve([item('second', 'completed')]));
    expect(screen.getByText('second role')).toBeTruthy();
  });

  it('ignores a read for the previous master that lands after the switch', async () => {
    const slow = deferred<QueueItem[]>();
    fetchQueue.mockImplementation((id: string) =>
      id === 'm1' ? slow.promise : Promise.resolve([item('second', 'completed')])
    );
    render(<QueuePage />);
    await waitFor(() => expect(fetchQueue).toHaveBeenCalledWith('m1'));

    chooseMaster('Design track');
    expect(await screen.findByText('second role')).toBeTruthy();
    await act(async () => slow.resolve([item('stale', 'completed')]));

    expect(screen.queryByText('stale role')).toBeNull();
    expect(screen.getByText('second role')).toBeTruthy();
  });

  it('keeps the new master rows when a clear for the previous one finishes late', async () => {
    const cleared = deferred<void>();
    clearItems.mockReturnValue(cleared.promise);
    fetchQueue.mockImplementation((id: string) =>
      Promise.resolve([item(id === 'm1' ? 'first' : 'second', 'completed')])
    );
    render(<QueuePage />);
    await screen.findByText('first role');

    fireEvent.click(screen.getByRole('button', { name: 'queue.monitor.clearAll' }));
    chooseMaster('Design track');
    expect(await screen.findByText('second role')).toBeTruthy();
    await act(async () => cleared.resolve());

    expect(clearItems).toHaveBeenCalledWith('m1');
    expect(screen.getByText('second role')).toBeTruthy();
  });
});

describe('queue list states', () => {
  it('shows loading, not "empty", while the first read is pending', async () => {
    const first = deferred<QueueItem[]>();
    fetchQueue.mockReturnValueOnce(first.promise);
    render(<QueuePage />);
    openQueueMonitor();
    await waitFor(() => expect(fetchQueue).toHaveBeenCalled());
    expect(screen.getByText('common.loading')).toBeTruthy();
    expect(screen.queryByText('queue.monitor.emptyTitle')).toBeNull();

    await act(async () => first.resolve([]));
    expect(screen.getByText('queue.monitor.emptyTitle')).toBeTruthy();
  });

  it('reports a failed read instead of an empty queue, and retries', async () => {
    fetchQueue
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce([item('back', 'completed')]);
    render(<QueuePage />);
    openQueueMonitor();

    expect(await screen.findByText('queue.errors.loadFailed')).toBeTruthy();
    expect(screen.queryByText('queue.monitor.emptyTitle')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'common.retry' }));
    expect(await screen.findByText('back role')).toBeTruthy();
    expect(screen.queryByText('queue.errors.loadFailed')).toBeNull();
  });
});

describe('queue polling', () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  const flush = () => act(async () => {});
  const advance = (ms: number) =>
    act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });

  it('polls on one steady interval while items are active and stops when none are', async () => {
    vi.useFakeTimers();
    // Reads that take a second: re-creating the interval per snapshot would delay each tick.
    const slowRead = (items: QueueItem[]) => () =>
      new Promise<QueueItem[]>((resolve) => setTimeout(() => resolve(items), 1000));
    fetchQueue
      .mockResolvedValueOnce([item('a', 'pending')])
      .mockImplementationOnce(slowRead([item('a', 'processing')]))
      .mockImplementationOnce(slowRead([item('a', 'processing')]))
      .mockImplementation(slowRead([item('a', 'completed')]));
    render(<QueuePage />);
    await flush();
    await flush();
    expect(fetchQueue).toHaveBeenCalledTimes(1);

    // Each read lands a second after its tick; the next tick stays 2.5s after the last.
    await advance(2500);
    expect(fetchQueue).toHaveBeenCalledTimes(2);
    await advance(1000);
    await advance(1500);
    expect(fetchQueue).toHaveBeenCalledTimes(3);
    await advance(1000);
    await advance(1500);
    expect(fetchQueue).toHaveBeenCalledTimes(4);
    await advance(1000); // the completed snapshot lands
    await advance(25_000);
    expect(fetchQueue).toHaveBeenCalledTimes(4);
  });

  it('keeps polling after a transient failed read and recovers automatically', async () => {
    vi.useFakeTimers();
    fetchQueue
      .mockResolvedValueOnce([item('a', 'processing')])
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce([item('a', 'completed')]);
    render(<QueuePage />);
    openQueueMonitor();
    await flush();
    await flush();
    await advance(2500);
    expect(fetchQueue).toHaveBeenCalledTimes(2);
    expect(screen.getByText('queue.errors.loadFailed')).toBeTruthy();

    await advance(2500);
    expect(fetchQueue).toHaveBeenCalledTimes(3);
    expect(screen.getByText('queue.status.completed')).toBeTruthy();
    expect(screen.queryByText('queue.errors.loadFailed')).toBeNull();
    await advance(60_000);
    expect(fetchQueue).toHaveBeenCalledTimes(3);
  });
});

describe('queue actions', () => {
  it('explains a failed delete and keeps the item', async () => {
    fetchQueue.mockResolvedValue([item('a', 'failed')]);
    removeItem.mockRejectedValue(new Error('Failed to delete queue item (500)'));
    render(<QueuePage />);
    const row = (await screen.findByText('a role')).closest('li')!;
    await act(async () => {
      fireEvent.click(within(row).getByRole('button', { name: 'queue.monitor.remove' }));
    });
    expect(screen.getByText('queue.errors.deleteFailed')).toBeTruthy();
    expect(screen.getByText('a role')).toBeTruthy();
  });

  it('says when the job started tailoring and refreshes its row', async () => {
    fetchQueue
      .mockResolvedValueOnce([item('a', 'pending')])
      .mockResolvedValue([item('a', 'processing')]);
    removeItem.mockRejectedValue(new QueueItemInProgressError('busy'));
    render(<QueuePage />);
    const row = (await screen.findByText('a role')).closest('li')!;
    await act(async () => {
      fireEvent.click(within(row).getByRole('button', { name: 'queue.monitor.remove' }));
    });
    expect(screen.getByText('queue.errors.deleteInProgress')).toBeTruthy();
    expect(await screen.findByText('queue.status.processing')).toBeTruthy();
  });

  it('explains a failed clear and keeps the list', async () => {
    fetchQueue.mockResolvedValue([item('a', 'completed')]);
    clearItems.mockRejectedValue(new Error('Failed to clear queue (500)'));
    render(<QueuePage />);
    await screen.findByText('a role');
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'queue.monitor.clearCompleted' }));
    });
    expect(screen.getByText('queue.errors.clearFailed')).toBeTruthy();
    expect(screen.getByText('a role')).toBeTruthy();
  });
});

describe('detected job details', () => {
  it('keeps separately imported offer details for each URL in the review step', async () => {
    importOffer
      .mockResolvedValueOnce({
        role: 'Staff Engineer',
        company: 'Acme',
        job_req_id: 'R1',
        source_url: 'https://example.com/1',
        job_description: `${JOB_DESCRIPTION}\nFirst role detail`,
      })
      .mockResolvedValueOnce({
        role: 'Designer',
        company: 'Studio',
        job_req_id: 'R2',
        source_url: 'https://example.com/2',
        job_description: `Product Designer\n${'Second role detail '.repeat(4)}`,
      });
    render(<QueuePage />);
    await screen.findByText('Backend track');
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.next' })));
    const urlInput = screen.getByLabelText('queue.form.jobUrlLabel');
    fireEvent.change(urlInput, { target: { value: 'https://example.com/1' } });
    await waitFor(() => expect(importOffer).toHaveBeenCalledTimes(1));
    fireEvent.change(urlInput, { target: { value: 'https://example.com/2' } });
    await waitFor(() => expect(importOffer).toHaveBeenCalledTimes(2));
    await screen.findByText('Designer');
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.next' })));
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.next' })));

    expect(screen.getByText('Staff Engineer')).toBeInTheDocument();
    expect(screen.getByText('Designer')).toBeInTheDocument();
    expect(screen.getByText(/First role detail/)).toBeInTheDocument();
    expect(screen.getByText(/Second role detail/)).toBeInTheDocument();
  });
});

describe('cooldown', () => {
  it('sends the supported fixed cooldown as part of batch creation', async () => {
    await beginBatchWithImportedOffer();
    await waitFor(() => expect(createBatch).toHaveBeenCalledTimes(1));
    expect(createBatch.mock.calls[0]?.[0]).toMatchObject({ rate_limit_seconds: 5 });
  });
});

describe('clearing', () => {
  it("clears only the selected master resume's jobs", async () => {
    fetchQueue.mockResolvedValue([item('a', 'completed'), item('b', 'failed')]);
    clearItems.mockResolvedValue(undefined);
    render(<QueuePage />);
    await screen.findByText('a role');
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'queue.monitor.clearCompleted' }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'queue.monitor.clearAll' }));
    });
    expect(clearItems.mock.calls).toEqual([['m1', 'completed'], ['m1']]);
  });
});

describe('provider status', () => {
  it('keeps Start disabled without showing a missing-key alert while status loads', async () => {
    systemStatus.loading = true;
    fetchSavedOffers.mockResolvedValue([
      {
        job_id: 'saved-1',
        source_url: 'https://example.com/job/platform',
        job_description: JOB_DESCRIPTION,
        role: 'Platform Engineer',
        company: 'Acme',
        job_req_id: '',
        summary: '',
        created_at: '2026-01-01T10:00:00Z',
      },
    ]);
    render(<QueuePage />);
    await screen.findByText('Platform Engineer');
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.next' })));
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.next' })));
    const start = screen.getByRole('button', { name: 'queue.wizard.start' });
    expect(start).toBeDisabled();
    expect(screen.queryByText('tailor.configureApiKeyFirst')).toBeNull();
  });
});
