import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import ResumeViewerPage from '@/app/(default)/resumes/[id]/page';
import { fetchResume } from '@/lib/api/resume';

const translate = (key: string) => key;
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn() }),
  useParams: () => ({ id: 'tailored' }),
}));
vi.mock('@/lib/i18n', () => ({ useTranslations: () => ({ t: translate }) }));
vi.mock('@/lib/context/status-cache', () => ({
  useStatusCache: () => ({ decrementResumes: vi.fn(), setHasMasterResume: vi.fn() }),
}));
vi.mock('@/lib/context/language-context', () => ({ useLanguage: () => ({ uiLanguage: 'en' }) }));
vi.mock('@/components/enrichment/enrichment-modal', () => ({ EnrichmentModal: () => null }));
vi.mock('@/components/dashboard/resume-component', () => ({
  default: ({ resumeData }: { resumeData: SyntheticResume }) => (
    <div>
      {resumeData.pages.map((page) => (
        <section
          key={page.number}
          data-testid={`synthetic-section-${page.number}`}
          style={{ height: '1000px' }}
        >
          {page.lines.map((line) => (
            <p key={line.id} data-testid={line.id}>
              {line.text}
            </p>
          ))}
        </section>
      ))}
    </div>
  ),
}));
vi.mock('@/components/preview/use-pagination', () => ({
  usePagination: () => ({
    pages: [
      { pageNumber: 1, contentOffset: 0, contentEnd: 1000 },
      { pageNumber: 2, contentOffset: 1000, contentEnd: 2000 },
      { pageNumber: 3, contentOffset: 2000, contentEnd: 3000 },
    ],
    totalContentHeight: 3000,
    isCalculating: false,
  }),
}));
vi.mock('@/lib/api/resume', () => ({
  fetchResume: vi.fn(),
  deleteResume: vi.fn(),
  retryProcessing: vi.fn(),
  renameResume: vi.fn(),
  setDefaultMasterResume: vi.fn(),
  duplicateResume: vi.fn(),
  downloadResumePdf: vi.fn(),
  getResumePdfUrl: vi.fn(() => 'https://example.invalid/pdf'),
  fetchJobDescription: vi.fn(async () => null),
}));

interface SyntheticResume {
  pages: Array<{ number: number; lines: Array<{ id: string; text: string }> }>;
}

const original: SyntheticResume = {
  pages: [
    {
      number: 1,
      lines: [
        { id: 'title', text: 'Senior Engineer' },
        {
          id: 'unchanged-short-word',
          text: 'Ready for review with care, od analizy dla zespołu z klientem',
        },
      ],
    },
    { number: 2, lines: [{ id: 'page-two', text: 'Built for clients with focus' }] },
    { number: 3, lines: [{ id: 'last-page', text: 'Maintained APIs with care' }] },
  ],
};
const tailored: SyntheticResume = {
  pages: [
    {
      number: 1,
      lines: [
        { id: 'title', text: 'Senior Engineer' },
        {
          id: 'unchanged-short-word',
          text: 'Ready for review with care, od analizy dla zespołu z klientem',
        },
        { id: 'page-one-addition', text: 'Added engineer detail' },
      ],
    },
    { number: 2, lines: [{ id: 'page-two', text: 'Built clients with focus' }] },
    { number: 3, lines: [{ id: 'last-page', text: 'Maintained APIs with impact' }] },
  ],
};

const mockedFetch = vi.mocked(fetchResume);

beforeEach(() => {
  vi.resetAllMocks();
  localStorage.clear();
  mockedFetch.mockImplementation(
    async (id) =>
      (id === 'master'
        ? { processed_resume: original, raw_resume: { processing_status: 'ready' } }
        : {
            processed_resume: tailored,
            parent_id: 'master',
            title: 'Synthetic CV',
            raw_resume: { processing_status: 'ready' },
          }) as never
  );
});

describe('resume viewer change comparison across rendered pages', () => {
  it('marks page-local changes without marking unchanged titles or short words', async () => {
    render(<ResumeViewerPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'resumeViewer.showChanges' }));

    const originalPreview = screen.getByRole('region', { name: 'resumeViewer.originalResume' });
    const tailoredPreview = screen.getByRole('region', { name: 'resumeViewer.tailoredResume' });
    await waitFor(() => {
      expect(
        tailoredPreview.querySelector(
          '[data-resume-page="1"] [data-testid="page-one-addition"] mark'
        )
      ).not.toBeNull();
    });

    expect(originalPreview.querySelectorAll('[data-resume-page]')).toHaveLength(3);
    expect(tailoredPreview.querySelectorAll('[data-resume-page]')).toHaveLength(3);
    expect(
      Array.from(tailoredPreview.querySelectorAll('[data-resume-page-content]')).map(
        (content) => (content as HTMLElement).style.top
      )
    ).toEqual(['0px', '-1000px', '-2000px']);
    const pageOne = tailoredPreview.querySelector('[data-resume-page="1"]') as HTMLElement;
    const pageTwo = originalPreview.querySelector('[data-resume-page="2"]') as HTMLElement;
    const lastPageBefore = originalPreview.querySelector('[data-resume-page="3"]') as HTMLElement;
    const lastPageAfter = tailoredPreview.querySelector('[data-resume-page="3"]') as HTMLElement;
    expect(pageOne.querySelector('[data-testid="title"] mark')).toBeNull();
    expect(pageOne.querySelector('[data-testid="unchanged-short-word"] mark')).toBeNull();
    expect(
      Array.from(pageOne.querySelectorAll('[data-testid="page-one-addition"] mark')).map(
        (mark) => mark.textContent
      )
    ).toEqual(['Added', 'engineer', 'detail']);
    expect(pageTwo.querySelector('[data-testid="page-two"] mark')?.textContent).toBe('for');
    expect(lastPageBefore.querySelector('[data-testid="last-page"] mark')?.textContent).toBe(
      'care'
    );
    expect(lastPageAfter.querySelector('[data-testid="last-page"] mark')?.textContent).toBe(
      'impact'
    );
  });
});
