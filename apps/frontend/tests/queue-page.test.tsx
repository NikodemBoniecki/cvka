import React from 'react';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import QueuePage from '@/app/(default)/queue/page';
import { QueueItemInProgressError, type QueueItem } from '@/lib/api/resume';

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
  addJobToQueue: (...args: unknown[]) => addJob(...args),
  deleteQueueItem: (...args: unknown[]) => removeItem(...args),
  clearQueueItems: (...args: unknown[]) => clearItems(...args),
  parseJobMetadata: (...args: unknown[]) => parseMetadata(...args),
  importJobOfferUrl: (...args: unknown[]) => importOffer(...args),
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

const beginBatchWithImportedOffer = async () => {
  render(<QueuePage />);
  await screen.findByText('Backend track');
  await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.next' })));
  fireEvent.change(screen.getByLabelText('queue.form.jobUrlLabel'), {
    target: { value: 'https://pracuj.pl/oferta/platform-engineer' },
  });
  await act(async () =>
    fireEvent.click(screen.getByRole('button', { name: 'queue.form.importUrl' }))
  );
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
  ]) {
    fn.mockReset();
  }
  promptConfig.mockReset();
  promptConfig.mockResolvedValue({
    default_prompt_id: 'keywords',
    prompt_options: [{ id: 'keywords' }, { id: 'nudge' }],
  });
  localStorage.clear();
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

  it('prepares and submits each imported offer in order through completion', async () => {
    const firstOffer = {
      role: 'Backend Engineer',
      company: 'First Co',
      job_req_id: '',
      source_url: 'https://pracuj.pl/oferta/backend-engineer',
      job_description: `${JOB_DESCRIPTION}\nBackend Engineer`,
    };
    const secondOffer = {
      role: 'Platform Engineer',
      company: 'Second Co',
      job_req_id: '',
      source_url: 'https://pracuj.pl/oferta/platform-engineer',
      job_description: `${JOB_DESCRIPTION}\nPlatform Engineer`,
    };
    importOffer.mockResolvedValueOnce(firstOffer).mockResolvedValueOnce(secondOffer);
    promptConfig.mockResolvedValue({
      default_prompt_id: 'heavy',
      prompt_options: [{ id: 'heavy' }],
    });
    prepareQueueHeavy
      .mockResolvedValueOnce({
        fingerprint: '1'.repeat(64),
        questions: [{ id: 'q1', keyword: 'Python', question: 'Question for offer one?' }],
      })
      .mockResolvedValueOnce({
        fingerprint: '2'.repeat(64),
        questions: [{ id: 'q1', keyword: 'Docker', question: 'Question for offer two?' }],
      });
    addJob
      .mockResolvedValueOnce(item('first', 'pending', { role: firstOffer.role }))
      .mockResolvedValueOnce(item('second', 'pending', { role: secondOffer.role }));
    fetchQueue
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([item('first', 'completed', { role: firstOffer.role })])
      .mockResolvedValueOnce([item('second', 'completed', { role: secondOffer.role })]);

    render(<QueuePage />);
    await screen.findByText('Backend track');
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.next' })));
    const urlInput = screen.getByLabelText('queue.form.jobUrlLabel');
    for (let index = 0; index < 2; index++) {
      fireEvent.change(urlInput, {
        target: { value: `https://pracuj.pl/oferta/${index + 1}` },
      });
      await act(async () =>
        fireEvent.click(screen.getByRole('button', { name: 'queue.form.importUrl' }))
      );
    }
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.next' })));
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.next' })));
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'queue.wizard.start' }))
    );

    await screen.findByText('Question for offer one?');
    fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyChoiceUsed' }));
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyContinue' }))
    );
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'queue.monitor.refresh' }))
    );
    await screen.findByText('Question for offer two?');
    expect(prepareQueueHeavy).toHaveBeenNthCalledWith(
      2,
      'm1',
      secondOffer.job_description,
      'heavy',
      undefined,
      secondOffer.company,
      secondOffer.role
    );

    fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyChoiceUsed' }));
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyContinue' }))
    );
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'queue.monitor.refresh' }))
    );
    expect(await screen.findByText('queue.wizard.finished')).toBeTruthy();
    expect(addJob).toHaveBeenCalledTimes(2);
  });

  it('submits completed Heavy answers with the preparation fingerprint', async () => {
    promptConfig.mockResolvedValue({
      default_prompt_id: 'heavy',
      prompt_options: [{ id: 'heavy' }],
    });
    prepareQueueHeavy.mockResolvedValue({
      fingerprint: 'f'.repeat(64),
      questions: [{ id: 'q1', keyword: 'Python', question: 'How have you used Python?' }],
    });
    addJob.mockResolvedValue(item('queued', 'pending', { prompt_id: 'heavy' }));

    await beginBatchWithImportedOffer();
    await screen.findByText('How have you used Python?');
    fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyChoiceUsed' }));
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyContinue' }))
    );

    expect(addJob.mock.calls[0]?.[6]).toBe('heavy');
    expect(addJob.mock.calls[0]?.[8]).toEqual([
      { id: 'q1', keyword: 'Python', level: 'used', context: '' },
    ]);
    expect(addJob.mock.calls[0]?.[9]).toBe('f'.repeat(64));
  });

  it('submits every Heavy+ option and the prepared analysis', async () => {
    promptConfig.mockResolvedValue({
      default_prompt_id: 'heavy_plus',
      prompt_options: [{ id: 'heavy_plus' }],
    });
    prepareQueueHeavy.mockResolvedValue({
      fingerprint: 'f'.repeat(64),
      questions: Array.from({ length: 5 }, (_, index) => ({
        id: `q${index + 1}`,
        keyword: `Skill ${index + 1}`,
        question: `Question ${index + 1}`,
        options: {
          a: `Used answer ${index + 1}`,
          b: `Basic answer ${index + 1}`,
          c: `None answer ${index + 1}`,
        },
      })),
      analysis: HEAVY_PLUS_ANALYSIS,
    });
    addJob.mockResolvedValue(item('queued', 'pending', { prompt_id: 'heavy_plus' }));

    await beginBatchWithImportedOffer();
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

    expect(addJob.mock.calls[0]?.[6]).toBe('heavy_plus');
    expect(addJob.mock.calls[0]?.[8]).toHaveLength(5);
    expect(addJob.mock.calls[0]?.[9]).toBe('f'.repeat(64));
    expect(addJob.mock.calls[0]?.[11]).toEqual(HEAVY_PLUS_ANALYSIS);
  });

  it('submits Ronaldinho interview answers in the format required by the queue API', async () => {
    promptConfig.mockResolvedValue({
      default_prompt_id: 'ronaldinho',
      prompt_options: [{ id: 'ronaldinho' }],
    });
    prepareQueueHeavy.mockResolvedValue({
      fingerprint: 'f'.repeat(64),
      questions: [
        {
          id: 'q1',
          keyword: 'Kubernetes',
          question: 'Which Kubernetes work have you done?',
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
      analysis: HEAVY_PLUS_ANALYSIS,
    });
    addJob.mockResolvedValue(item('queued', 'pending', { prompt_id: 'ronaldinho' }));
    render(<QueuePage />);

    await screen.findByText('Backend track');
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.next' })));
    fireEvent.change(screen.getByLabelText('queue.form.jobUrlLabel'), {
      target: { value: 'https://pracuj.pl/oferta/platform-engineer' },
    });
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'queue.form.importUrl' }))
    );
    await screen.findByText('Platform Engineer');
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.next' })));
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'common.next' })));
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'queue.wizard.start' }))
    );
    await screen.findByText('Which Kubernetes work have you done?');

    const continueButton = screen.getByRole('button', { name: 'tailor.heavyContinue' });
    expect(continueButton).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Configured clusters' }));
    expect(continueButton).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Platform Engineer · Acme' }));
    expect(continueButton).not.toBeDisabled();
    await act(async () => fireEvent.click(continueButton));

    expect(addJob.mock.calls[0]?.[8]).toEqual([
      {
        id: 'q1',
        keyword: 'Kubernetes',
        activities: ['Configured clusters'],
        context_ids: ['workExperience:0'],
        none: false,
      },
    ]);
    expect(addJob.mock.calls[0]?.[11]).toEqual(HEAVY_PLUS_ANALYSIS);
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

  it('fills detected details and queues the job with the chosen settings', async () => {
    parseMetadata.mockResolvedValue({ role: 'Staff Engineer', company: 'Acme', job_req_id: '' });
    addJob.mockResolvedValue(item('new', 'pending'));
    render(<QueuePage />);
    await screen.findByText('Backend track');

    fireEvent.change(screen.getByLabelText('queue.form.jobDescriptionLabel'), {
      target: { value: JOB_DESCRIPTION },
    });
    await waitFor(() =>
      expect((screen.getByLabelText('queue.form.roleLabel') as HTMLInputElement).value).toBe(
        'Staff Engineer'
      )
    );
    expect(parseMetadata).toHaveBeenCalledWith(JOB_DESCRIPTION);
    fireEvent.change(screen.getByLabelText('queue.form.jobReqIdLabel'), {
      target: { value: 'REQ-1' },
    });
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'queue.form.submit' }));
    });

    expect(addJob).toHaveBeenCalledWith(
      'm1',
      JOB_DESCRIPTION,
      5,
      'Staff Engineer',
      'Acme',
      'REQ-1',
      'keywords',
      undefined,
      undefined,
      undefined
    );
    expect(await screen.findByText('queue.form.added')).toBeTruthy();
    expect(screen.getByText('new role')).toBeTruthy();
    expect(
      (screen.getByLabelText('queue.form.jobDescriptionLabel') as HTMLTextAreaElement).value
    ).toBe('');
  });

  it('queues Heavy without a strength choice', async () => {
    promptConfig.mockResolvedValue({
      default_prompt_id: 'keywords',
      prompt_options: [{ id: 'keywords' }, { id: 'heavy' }],
    });
    addJob.mockResolvedValue(
      item('strong', 'pending', {
        prompt_id: 'heavy',
        heavy_strength: 'strong',
      })
    );
    render(<QueuePage />);
    await screen.findByText('Backend track');
    expect(screen.queryByText('tailor.heavyStrengthLabel')).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: /tailor\.promptLabel/ }));
    fireEvent.click(screen.getByRole('option', { name: /tailor\.promptOptions\.heavy\.label/ }));
    expect(screen.queryByText('tailor.heavyStrengthLabel')).toBeNull();
    fireEvent.change(screen.getByLabelText('queue.form.jobDescriptionLabel'), {
      target: { value: JOB_DESCRIPTION },
    });
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'queue.form.submit' }))
    );
    expect(addJob).toHaveBeenCalledWith(
      'm1',
      JOB_DESCRIPTION,
      5,
      undefined,
      undefined,
      undefined,
      'heavy',
      undefined,
      undefined,
      undefined
    );
    const queued = screen.getByText('strong role').closest('li')!;
    expect(within(queued).getByText('tailor.promptOptions.heavy.label')).toBeTruthy();
    expect(within(queued).queryByText(/tailor\.heavyStrong/)).toBeNull();
  });

  it('requires answers to Heavy questions before adding the job to the queue', async () => {
    promptConfig.mockResolvedValue({
      default_prompt_id: 'heavy',
      prompt_options: [{ id: 'heavy' }],
    });
    prepareQueueHeavy.mockResolvedValue({
      fingerprint: 'f'.repeat(64),
      questions: [{ id: 'q1', keyword: 'Jira', question: 'Have you used Jira?' }],
    });
    addJob.mockResolvedValue(item('queued', 'pending', { prompt_id: 'heavy' }));
    render(<QueuePage />);
    await screen.findByText('Backend track');
    fireEvent.change(screen.getByLabelText('queue.form.jobDescriptionLabel'), {
      target: { value: JOB_DESCRIPTION },
    });
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'queue.form.submit' }))
    );
    expect(prepareQueueHeavy).toHaveBeenCalledWith('m1', JOB_DESCRIPTION, 'heavy');
    expect(addJob).not.toHaveBeenCalled();
    expect(screen.getByText('Have you used Jira?')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'tailor.heavyContinue' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyChoiceNone' }));
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyContinue' }))
    );
    expect(addJob).toHaveBeenCalledTimes(1);
    expect(addJob).toHaveBeenCalledWith(
      'm1',
      JOB_DESCRIPTION,
      5,
      undefined,
      undefined,
      undefined,
      'heavy',
      undefined,
      [expect.objectContaining({ keyword: 'Jira', level: 'none' })],
      'f'.repeat(64)
    );
  });

  it('asks skill questions in the default keyword mode before queueing', async () => {
    prepareQueueHeavy.mockResolvedValue({
      fingerprint: 'f'.repeat(64),
      questions: [{ id: 'q1', keyword: 'Jira', question: 'Have you used Jira?' }],
    });
    addJob.mockResolvedValue(item('queued', 'pending', { prompt_id: 'keywords' }));
    render(<QueuePage />);
    await screen.findByText('Backend track');
    fireEvent.change(screen.getByLabelText('queue.form.jobDescriptionLabel'), {
      target: { value: JOB_DESCRIPTION },
    });
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'queue.form.submit' }))
    );

    expect(prepareQueueHeavy).toHaveBeenCalledWith('m1', JOB_DESCRIPTION, 'keywords');
    expect(addJob).not.toHaveBeenCalled();
    expect(screen.getByText('Have you used Jira?')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyChoiceBasic' }));
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyContinue' }))
    );
    expect(addJob).toHaveBeenCalledWith(
      'm1',
      JOB_DESCRIPTION,
      5,
      undefined,
      undefined,
      undefined,
      'keywords',
      undefined,
      [expect.objectContaining({ keyword: 'Jira', level: 'basic' })],
      'f'.repeat(64)
    );
  });

  it('does not offer a bypass for preparing Heavy questions', async () => {
    promptConfig.mockResolvedValue({
      default_prompt_id: 'heavy',
      prompt_options: [{ id: 'heavy' }],
    });
    prepareQueueHeavy.mockResolvedValue({
      fingerprint: 'f'.repeat(64),
      questions: [{ id: 'q1', keyword: 'Jira', question: 'Have you used Jira?' }],
    });
    addJob.mockResolvedValue(item('queued', 'pending', { prompt_id: 'heavy' }));
    render(<QueuePage />);
    await screen.findByText('Backend track');
    fireEvent.change(screen.getByLabelText('queue.form.jobDescriptionLabel'), {
      target: { value: JOB_DESCRIPTION },
    });
    expect(screen.queryByRole('button', { name: 'tailor.heavySkip' })).toBeNull();
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'queue.form.submit' }))
    );
    expect(prepareQueueHeavy).toHaveBeenCalledWith('m1', JOB_DESCRIPTION, 'heavy');
    expect(addJob).not.toHaveBeenCalled();
  });

  it('sends confirmed Heavy answers with the preparation fingerprint', async () => {
    promptConfig.mockResolvedValue({
      default_prompt_id: 'heavy',
      prompt_options: [{ id: 'heavy' }],
    });
    prepareQueueHeavy.mockResolvedValue({
      fingerprint: 'f'.repeat(64),
      questions: [{ id: 'q1', keyword: 'Python', question: 'Have you used Python?' }],
    });
    addJob.mockResolvedValue(item('queued', 'pending', { prompt_id: 'heavy' }));
    render(<QueuePage />);
    await screen.findByText('Backend track');
    fireEvent.change(screen.getByLabelText('queue.form.jobDescriptionLabel'), {
      target: { value: JOB_DESCRIPTION },
    });
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'queue.form.submit' }))
    );
    fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyChoiceUsed' }));
    fireEvent.change(screen.getByLabelText('tailor.heavyContext'), {
      target: { value: 'Daily scripts' },
    });
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: 'tailor.heavyContinue' }))
    );
    expect(addJob).toHaveBeenCalledWith(
      'm1',
      JOB_DESCRIPTION,
      5,
      undefined,
      undefined,
      undefined,
      'heavy',
      undefined,
      [{ id: 'q1', keyword: 'Python', level: 'used', context: 'Daily scripts' }],
      'f'.repeat(64)
    );
  });

  it('refuses a description too short to tailor without calling the API', async () => {
    render(<QueuePage />);
    await screen.findByText('Backend track');
    fireEvent.change(screen.getByLabelText('queue.form.jobDescriptionLabel'), {
      target: { value: 'Too short' },
    });
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'queue.form.submit' }));
    });
    expect(screen.getByText('tailor.errors.jobDescriptionTooShort')).toBeTruthy();
    expect(addJob).not.toHaveBeenCalled();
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
  fireEvent.click(screen.getByRole('button', { name: /tailor\.selectResume/ }));
  fireEvent.click(screen.getByRole('option', { name: new RegExp(title) }));
};

describe('without a master resume', () => {
  it.each([
    ['has none', () => listResumes.mockResolvedValue([])],
    ['cannot be loaded', () => listResumes.mockRejectedValue(new Error('offline'))],
  ])('never reads or clears the unfiltered queue when the resume list %s', async (_, setup) => {
    setup();
    vi.spyOn(console, 'error').mockImplementation(() => {});
    render(<QueuePage />);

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

  it('stops polling after a failed read until the user retries', async () => {
    vi.useFakeTimers();
    fetchQueue
      .mockResolvedValueOnce([item('a', 'processing')])
      .mockRejectedValueOnce(new TypeError('Failed to fetch'));
    render(<QueuePage />);
    await flush();
    await flush();
    await advance(2500);
    expect(fetchQueue).toHaveBeenCalledTimes(2);
    expect(screen.getByText('queue.errors.loadFailed')).toBeTruthy();

    await advance(60_000);
    expect(fetchQueue).toHaveBeenCalledTimes(2);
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
  const field = (label: string) => screen.getByLabelText(label) as HTMLInputElement;
  const describeJob = (text: string) =>
    fireEvent.change(screen.getByLabelText('queue.form.jobDescriptionLabel'), {
      target: { value: text },
    });

  it("replaces the previous job's details but keeps what the user typed", async () => {
    parseMetadata
      .mockResolvedValueOnce({ role: 'Staff Engineer', company: 'Acme', job_req_id: 'R1' })
      .mockResolvedValueOnce({ role: 'Designer', company: '', job_req_id: '' });
    render(<QueuePage />);
    await screen.findByText('Backend track');

    describeJob(JOB_DESCRIPTION);
    await waitFor(() => expect(field('queue.form.companyLabel').value).toBe('Acme'));
    fireEvent.change(field('queue.form.roleLabel'), { target: { value: 'My title' } });

    describeJob('Product Designer\nWe are a small studio hiring a designer to join us.');
    await waitFor(() => expect(parseMetadata).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(field('queue.form.companyLabel').value).toBe(''));
    expect(field('queue.form.jobReqIdLabel').value).toBe('');
    expect(field('queue.form.roleLabel').value).toBe('My title');
  });
});

describe('cooldown', () => {
  it.each([
    ['300', 60],
    ['-5', 0],
    ['', 0],
    ['12.5', 12.5],
  ])('keeps %s within the 0-60 seconds the backend accepts', async (typed, expected) => {
    addJob.mockResolvedValue(item('new', 'pending'));
    render(<QueuePage />);
    await screen.findByText('Backend track');
    fireEvent.change(screen.getByLabelText('queue.form.cooldownLabel'), {
      target: { value: typed },
    });
    expect((screen.getByLabelText('queue.form.cooldownLabel') as HTMLInputElement).value).toBe(
      String(expected)
    );
    fireEvent.change(screen.getByLabelText('queue.form.jobDescriptionLabel'), {
      target: { value: JOB_DESCRIPTION },
    });
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'queue.form.submit' }));
    });
    expect(addJob.mock.calls[0][2]).toBe(expected);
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
  it('says it is checking, not that a key is missing, while the status loads', async () => {
    systemStatus.loading = true;
    render(<QueuePage />);
    await screen.findByText('Backend track');
    const add = screen.getByRole('button', { name: 'common.checking' });
    expect(add).toBeDisabled();
    expect(screen.queryByText('tailor.configureApiKeyFirst')).toBeNull();
  });
});
