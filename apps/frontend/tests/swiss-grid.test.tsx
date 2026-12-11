import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { SwissGrid } from '@/components/home/swiss-grid';

vi.mock('@/components/dashboard/resume-page-thumbnails', () => ({
  ResumePageThumbnails: () => <a href="mailto:jane@example.com">jane@example.com</a>,
}));

vi.mock('@/lib/i18n', () => ({
  useTranslations: () => ({ t: (key: string) => key }),
}));

vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn() }),
}));

describe('SwissGrid', () => {
  it('shows the CVKA brand in the compact dashboard header', () => {
    render(<SwissGrid>{null}</SwissGrid>);

    const mobileBrand = screen
      .getAllByRole('img', { name: 'CVKA' })
      .find((brand) => brand.classList.contains('md:hidden'));
    expect(mobileBrand).toBeDefined();
  });

  it('names the tile region with its own heading, not a repeat of the page subtitle', () => {
    render(<SwissGrid>{null}</SwissGrid>);

    const heading = screen.getByRole('heading', { level: 3, name: 'dashboard.modulesHeading' });
    expect(heading).toHaveClass('sr-only');
    expect(screen.getByRole('region', { name: 'dashboard.selectModule' })).toContainElement(
      screen.getByRole('link', { name: /dashboard\.tailorResume/ })
    );
  });

  it('keeps resume preview links out of the surrounding resume link', () => {
    const { container } = render(
      <SwissGrid
        masterResumeId="resume-1"
        masterResumeData={{ personalInfo: { name: 'Jane Doe', email: 'jane@example.com' } }}
      >
        {null}
      </SwissGrid>
    );

    const viewLinks = screen.getAllByRole('link', { name: 'dashboard.viewResume' });
    expect(viewLinks).toHaveLength(2);
    for (const viewLink of viewLinks) {
      expect(viewLink).toHaveAttribute('href', '/resumes/resume-1');
      expect(viewLink.querySelector('a')).toBeNull();
    }
    expect(container.querySelector('a a')).toBeNull();
    expect(viewLinks.find((link) => link.classList.contains('md:hidden'))).toBeDefined();
    expect(viewLinks.find((link) => link.classList.contains('hidden'))!).toHaveClass(
      'static',
      'after:absolute',
      'after:inset-0'
    );
  });

  it('shows every dashboard destination in the responsive navigation', () => {
    render(<SwissGrid>{null}</SwissGrid>);

    const navigation = screen.getByRole('navigation', { name: 'nav.dashboard' });
    expect(navigation).toHaveClass('grid-cols-2');
    for (const [label, href] of [
      ['nav.dashboard', '/dashboard'],
      ['nav.tailor', '/tailor'],
      ['nav.queue', '/queue'],
      ['nav.settings', '/settings'],
    ]) {
      expect(screen.getByRole('link', { name: label })).toHaveAttribute('href', href);
    }
  });

  it('keeps the previous resume preview visible while the next master is loading', () => {
    const { container } = render(
      <SwissGrid
        masterResumeId="resume-2"
        masterResumeData={{ personalInfo: { name: 'Jane Doe', email: 'jane@example.com' } }}
        masterResumeProcessingStatus="loading"
      >
        {null}
      </SwissGrid>
    );

    expect(screen.getByRole('status')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'jane@example.com' })).toBeVisible();
    expect(container.querySelector('[aria-busy="true"]')).toBeInTheDocument();
  });

  it('keeps the community links in the desktop sidebar strip', () => {
    render(<SwissGrid>{null}</SwissGrid>);

    const strip = screen.getByRole('link', { name: 'community.repository' }).closest('div');
    for (const name of ['community.repository', 'community.studio']) {
      expect(strip).toContainElement(screen.getByRole('link', { name }));
    }
    expect(strip).toHaveClass('border-t', 'border-line', 'p-4');
    expect(
      screen.getByRole('navigation', { name: 'nav.dashboard' }).parentElement
    ).toContainElement(strip);
  });
});
