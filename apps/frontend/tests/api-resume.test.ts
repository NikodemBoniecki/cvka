import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  addJobToQueue,
  generateInterviewPrep,
  getResumePdfUrl,
  prepareQueueHeavy,
  ResumeCreationQuotaError,
} from '@/lib/api/resume';

const interviewPrep = {
  role_fit_analysis: ['Backend API experience fits the role.'],
  resume_questions: [
    {
      question: 'How did you build the API?',
      focus_area: 'Backend architecture',
      suggested_answer_points: ['Discuss resume-grounded API work.'],
    },
  ],
  project_follow_ups: [],
  skill_gaps: [
    {
      skill: 'Kubernetes',
      why_it_matters: 'The JD mentions deployments.',
      preparation_suggestion: 'Review basics without claiming experience.',
    },
  ],
  talking_points: ['Connect API work to the role.'],
};

describe('resume API', () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);
  });

  it('includes the selected accent color in the PDF export URL', () => {
    const url = getResumePdfUrl('resume-1', {
      template: 'vivid-single',
      pageSize: 'A4',
      margins: { top: 15, bottom: 15, left: 15, right: 15 },
      spacing: { section: 3, item: 3, lineHeight: 3 },
      fontSize: { base: 3, headerScale: 3, headerFont: 'serif', bodyFont: 'sans-serif' },
      compactMode: false,
      showContactIcons: false,
      accentColor: 'green',
    });

    expect(new URL(url, 'http://localhost').searchParams.get('accentColor')).toBe('green');
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('generates interview prep and parses the structured payload', async () => {
    fetchMock.mockResolvedValue(
      new Response(
        JSON.stringify({
          interview_prep: interviewPrep,
          message: 'Interview preparation generated successfully',
        }),
        { status: 200 }
      )
    );

    await expect(generateInterviewPrep('res 123')).resolves.toEqual(interviewPrep);

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/v1/resumes/res%20123/generate-interview-prep');
    expect(init.method).toBe('POST');
  });

  it('throws a useful error when interview prep generation fails', async () => {
    fetchMock.mockResolvedValue(new Response('server boom', { status: 500 }));

    await expect(generateInterviewPrep('res-123')).rejects.toThrow(
      'Failed to generate interview preparation'
    );
  });

  it('queues Heavy without a strength setting', async () => {
    fetchMock.mockResolvedValue(new Response('{}', { status: 200 }));
    await addJobToQueue('master', 'Offer', 5, undefined, undefined, undefined, 'heavy');
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/v1/jobs/queue');
    expect(JSON.parse(init.body)).toMatchObject({
      resume_id: 'master',
      prompt_id: 'heavy',
    });
    expect(JSON.parse(init.body)).not.toHaveProperty('heavy_strength');
  });

  it('surfaces the OpenRouter resume cap as a typed queue error', async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ code: 'openrouter_resume_limit', detail: 'limit reached' }), {
        status: 429,
      })
    );

    await expect(addJobToQueue('master', 'Offer')).rejects.toBeInstanceOf(ResumeCreationQuotaError);
  });

  it('prepares queue questions for the unsaved offer', async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ fingerprint: 'f'.repeat(64), questions: [] }), { status: 200 })
    );
    await expect(prepareQueueHeavy('master', 'Offer')).resolves.toMatchObject({ questions: [] });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/v1/resumes/improve/heavy/prepare-text');
    expect(JSON.parse(init.body)).toEqual({
      resume_id: 'master',
      job_description: 'Offer',
      prompt_id: 'heavy',
    });
  });

  it('posts selected Heavy answers and their fingerprint with the queued job', async () => {
    fetchMock.mockResolvedValue(new Response('{}', { status: 200 }));
    const answers = [{ id: 'q1', keyword: 'Jira', level: 'used' as const, context: '' }];
    await addJobToQueue(
      'master',
      'Jira role',
      5,
      undefined,
      undefined,
      undefined,
      'heavy',
      undefined,
      answers,
      'f'.repeat(64)
    );
    const [, init] = fetchMock.mock.calls[0];
    expect(JSON.parse(init.body)).toMatchObject({
      heavy_answers: answers,
      heavy_source_fingerprint: 'f'.repeat(64),
    });
  });
});
