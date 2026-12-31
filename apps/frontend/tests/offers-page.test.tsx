import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import OffersPage from '@/app/(default)/offers/page';
import { getMessages } from '@/lib/i18n/messages';
import { getNestedValue } from '@/lib/i18n/utils';

const api = vi.hoisted(() => ({
  search: vi.fn(),
  offer: vi.fn(),
  saved: vi.fn(),
  save: vi.fn(),
  resumes: vi.fn(),
  resume: vi.fn(),
}));
const messages = getMessages('pl') as unknown as Record<string, unknown>;
const translate = (key: string, params?: Record<string, string | number>) => {
  const value = getNestedValue(messages, key);
  return typeof value === 'string'
    ? value.replace(/\{(\w+)\}/g, (_, name: string) => String(params?.[name] ?? `{${name}}`))
    : value;
};

vi.mock('@/lib/i18n', () => ({ useTranslations: () => ({ t: translate, locale: 'pl' }) }));
vi.mock('@/lib/api/job-search', () => ({ importJobSearch: api.search }));
vi.mock('@/lib/api/resume', () => ({
  fetchResumeList: api.resumes,
  fetchResume: api.resume,
  importJobOfferUrl: api.offer,
  JobOfferImportError: class JobOfferImportError extends Error {},
  fetchSavedJobOffers: api.saved,
  saveJobOfferToQueue: api.save,
}));

beforeEach(() => {
  vi.clearAllMocks();
  api.saved.mockResolvedValue([]);
  api.resumes.mockResolvedValue([
    {
      resume_id: 'master-1',
      filename: 'master.pdf',
      title: 'Główne CV',
      is_master: true,
      is_default_master: true,
      parent_id: null,
      processing_status: 'ready',
      created_at: '',
      updated_at: '',
    },
  ]);
  api.resume.mockResolvedValue({
    processed_resume: { additional: { technicalSkills: ['Excel'] } },
  });
  api.offer.mockImplementation(async (sourceUrl: string) => ({
    job_description: sourceUrl.includes('excel') ? 'Excel Python analyst' : 'Java developer',
  }));
});

describe('job offers search page', () => {
  it('loads offers with a localized role and source-language summary', async () => {
    api.search.mockResolvedValue({
      total_count: 1,
      offers: [
        {
          source_url: 'https://www.pracuj.pl/praca/software-engineer,oferta,123',
          role: 'Software Engineer',
          company: 'Acme',
          location: 'Poznań',
          summary: 'Tworzenie i rozwój oprogramowania.',
        },
      ],
    });
    render(<OffersPage />);
    fireEvent.change(screen.getByLabelText('Link do wyszukiwania'), {
      target: { value: 'https://www.pracuj.pl/praca?wp=Poznan' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Pobierz oferty' }));

    expect(await screen.findByText('Oferta pracy')).toBeInTheDocument();
    expect(screen.getByText('Tworzenie i rozwój oprogramowania.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Otwórz ofertę' })).toHaveAttribute(
      'href',
      'https://www.pracuj.pl/praca/software-engineer,oferta,123'
    );
  });

  it('shows an explicit warning when OLX pagination is blocked after partial results', async () => {
    api.search.mockResolvedValue({
      offers: Array.from({ length: 52 }, (_, index) => ({
        source_url: `https://www.olx.pl/oferta/praca/role-${index}-CID4-ID${index}.html`,
        role: `Rola ${index}`,
        company: 'Firma',
        location: 'Poznań',
        summary: 'Opis oferty.',
      })),
      total_count: 570,
      partial: true,
      warning: 'Partial OLX import: 52 of 570 offers loaded; OLX blocked page 2 with HTTP 403.',
      blocked_page: 2,
      http_status: 403,
    });
    render(<OffersPage />);
    fireEvent.change(screen.getByLabelText('Link do wyszukiwania'), {
      target: {
        value:
          'https://www.olx.pl/praca/poznan/?search%5Bdist%5D=50&search%5Border%5D=created_at:desc',
      },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Pobierz oferty' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Zaimportowano częściowo: 52 z 570 ofert. OLX zablokował stronę 2 (HTTP 403).'
    );
  });

  it('saves an offer to the queue and removes a result from the offers list', async () => {
    api.search.mockResolvedValue({
      total_count: 1,
      offers: [
        {
          source_url: 'https://www.olx.pl/oferta/praca/it-support.html',
          role: 'IT Support',
          company: 'Acme',
          location: 'Poznań',
          summary: 'Wsparcie użytkowników.',
        },
      ],
    });
    api.save.mockResolvedValue({ job_id: 'saved-1' });

    render(<OffersPage />);
    fireEvent.change(screen.getByLabelText('Link do wyszukiwania'), {
      target: { value: 'https://www.olx.pl/praca/informatyka/poznan/' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Pobierz oferty' }));
    await screen.findByText('Oferta pracy');

    fireEvent.click(screen.getByRole('button', { name: 'Dodaj do kolejki' }));
    expect(await screen.findByRole('button', { name: 'Dodano do kolejki' })).toBeDisabled();
    expect(api.save).toHaveBeenCalledWith(
      'https://www.olx.pl/oferta/praca/it-support.html',
      'Wsparcie użytkowników.'
    );

    fireEvent.click(screen.getByRole('button', { name: 'Usuń z listy ofert' }));
    expect(screen.queryByText('Oferta pracy')).toBeNull();
  });

  it('marks a previously used offer and prevents adding a duplicate', async () => {
    api.search.mockResolvedValue({
      total_count: 1,
      offers: [
        {
          source_url: 'https://www.olx.pl/oferta/praca/it-support.html',
          role: 'IT Support',
          company: 'Acme',
          location: 'Poznań',
          summary: 'Wsparcie użytkowników.',
          already_in_cvka: true,
          cvka_status: 'completed',
        },
      ],
    });

    render(<OffersPage />);
    fireEvent.change(screen.getByLabelText('Link do wyszukiwania'), {
      target: { value: 'https://www.olx.pl/praca/informatyka/poznan/' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Pobierz oferty' }));

    expect(await screen.findByRole('heading', { name: 'Oferta pracy' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Jest już w CVKA' })).toBeDisabled();
    expect(api.save).not.toHaveBeenCalled();
  });
});

describe('job offer cards', () => {
  it('uses a Polish fallback for English source text and shows one sentence without metadata', async () => {
    api.search.mockResolvedValue({
      total_count: 1,
      offers: [
        {
          source_url: 'https://www.pracuj.pl/praca/software-engineer,oferta,123',
          role: 'Software Engineer',
          company: 'Acme',
          location: 'London',
          summary: 'You will build software. You will work with product teams.',
        },
      ],
    });

    render(<OffersPage />);
    fireEvent.change(screen.getByLabelText('Link do wyszukiwania'), {
      target: { value: 'https://www.pracuj.pl/praca?wp=Poznan' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Pobierz oferty' }));

    const card = await screen.findByRole('article');
    expect(screen.getByRole('heading', { name: 'Oferta pracy' })).toBeInTheDocument();
    expect(screen.getByText('Szczegóły pracy znajdziesz w pełnej ofercie.')).toBeInTheDocument();
    expect(screen.getByText('Acme')).toBeInTheDocument();
    expect(screen.queryByText('Software Engineer')).not.toBeInTheDocument();
    expect(screen.queryByText('London')).not.toBeInTheDocument();
    expect(card).toHaveTextContent('Oferta pracy');
    expect(card).not.toHaveTextContent('You will work with product teams');
  });

  it('keeps only the first sentence from a Polish summary', async () => {
    api.search.mockResolvedValue({
      total_count: 1,
      offers: [
        {
          source_url: 'https://www.olx.pl/oferta/praca/it-support.html',
          role: 'Specjalista IT',
          company: 'Acme',
          location: 'Poznań',
          summary: 'Pomagasz użytkownikom. Naprawiasz też komputery.',
        },
      ],
    });

    render(<OffersPage />);
    fireEvent.change(screen.getByLabelText('Link do wyszukiwania'), {
      target: { value: 'https://www.olx.pl/praca/informatyka/poznan/' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Pobierz oferty' }));

    expect(await screen.findByText('Pomagasz użytkownikom.')).toBeInTheDocument();
    expect(screen.queryByText('Naprawiasz też komputery.')).not.toBeInTheDocument();
  });
});

describe('job offer search ranking and bulk queueing', () => {
  it('recalculates the current offers when the selected resume changes', async () => {
    api.resumes.mockResolvedValue([
      {
        resume_id: 'master-1',
        filename: 'one.pdf',
        title: 'Excel CV',
        is_master: true,
        is_default_master: true,
        parent_id: null,
        processing_status: 'ready',
        created_at: '',
        updated_at: '',
      },
      {
        resume_id: 'master-2',
        filename: 'two.pdf',
        title: 'Python CV',
        is_master: true,
        parent_id: null,
        processing_status: 'ready',
        created_at: '',
        updated_at: '',
      },
    ]);
    api.resume.mockImplementation(async (id: string) => ({
      processed_resume: {
        additional: { technicalSkills: [id === 'master-1' ? 'Excel' : 'Python'] },
      },
    }));
    api.offer.mockResolvedValue({ job_description: 'Excel Python analyst' });
    api.search.mockResolvedValue({
      total_count: 1,
      offers: [{ source_url: 'https://example.com/role', role: 'Analityk', summary: 'Opis' }],
    });

    render(<OffersPage />);
    fireEvent.change(screen.getByLabelText('Link do wyszukiwania'), {
      target: { value: 'https://www.pracuj.pl/praca?wp=Poznan' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Pobierz oferty' }));
    expect(await screen.findByText('Pokryte słowa: excel')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Dopasuj do CV'), { target: { value: 'master-2' } });
    expect(await screen.findByText('Pokryte słowa: python')).toBeInTheDocument();
    expect(api.resume).toHaveBeenLastCalledWith('master-2');
  });

  it('ranks offers by literal CV word coverage and separates the best third', async () => {
    api.search.mockResolvedValue({
      total_count: 3,
      offers: [
        { source_url: 'https://example.com/java', role: 'Java', summary: 'Java' },
        { source_url: 'https://example.com/excel', role: 'Excel', summary: 'Excel' },
        { source_url: 'https://example.com/python', role: 'Python', summary: 'Python' },
      ],
    });

    render(<OffersPage />);
    fireEvent.change(screen.getByLabelText('Link do wyszukiwania'), {
      target: { value: 'https://www.pracuj.pl/praca?wp=Poznan' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Pobierz oferty' }));

    await screen.findAllByRole('article');
    await screen.findByText('Pokryte słowa: excel');
    expect(
      await screen.findByRole('heading', { name: 'Najlepsze dopasowania' })
    ).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Pozostałe oferty' })).toBeInTheDocument();
    const articles = screen.getAllByRole('article');
    expect(articles[0]).toHaveTextContent('Excel');
    expect(articles[0]).toHaveTextContent('33,3% pokrycia słów');
  });

  it('continues bulk queueing after a failure and skips existing offers', async () => {
    api.search.mockResolvedValue({
      total_count: 3,
      offers: [
        { source_url: 'https://example.com/one', role: 'Pierwsza', summary: 'Opis' },
        { source_url: 'https://example.com/two', role: 'Druga', summary: 'Opis' },
        {
          source_url: 'https://example.com/used',
          role: 'Użyta',
          summary: 'Opis',
          already_in_cvka: true,
        },
      ],
    });
    api.save
      .mockRejectedValueOnce(new Error('network error'))
      .mockResolvedValueOnce({ job_id: 'saved-2' });

    render(<OffersPage />);
    fireEvent.change(screen.getByLabelText('Link do wyszukiwania'), {
      target: { value: 'https://www.pracuj.pl/praca?wp=Poznan' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Pobierz oferty' }));
    await screen.findAllByRole('article');
    fireEvent.click(screen.getByRole('button', { name: 'Dodaj wszystkie do kolejki' }));

    expect(
      await screen.findByText('Dodano ofert: 1. Nieudane pozycje są poniżej.')
    ).toBeInTheDocument();
    expect(screen.getAllByText('Pierwsza')).toHaveLength(2);
    expect(api.save).toHaveBeenCalledTimes(2);
    expect(api.save).toHaveBeenNthCalledWith(2, 'https://example.com/two', 'Opis');
  });

  it('only queues one copy when search results repeat the same URL', async () => {
    api.search.mockResolvedValue({
      total_count: 2,
      offers: [
        { source_url: 'https://example.com/duplicate', role: 'Rola', summary: 'Opis' },
        { source_url: 'https://example.com/duplicate', role: 'Rola', summary: 'Opis' },
      ],
    });
    api.save.mockResolvedValue({ job_id: 'saved-1' });

    render(<OffersPage />);
    fireEvent.change(screen.getByLabelText('Link do wyszukiwania'), {
      target: { value: 'https://www.pracuj.pl/praca?wp=Poznan' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Pobierz oferty' }));
    await screen.findAllByRole('article');
    fireEvent.click(screen.getByRole('button', { name: 'Dodaj wszystkie do kolejki' }));

    await screen.findByText('Dodano ofert: 1. Nieudane pozycje są poniżej.');
    expect(api.save).toHaveBeenCalledTimes(1);
  });

  it('keeps an offer visible but unscored when its full description cannot be fetched', async () => {
    api.search.mockResolvedValue({
      total_count: 1,
      offers: [{ source_url: 'https://example.com/unavailable', role: 'Rola', summary: 'Opis' }],
    });
    api.offer.mockRejectedValue(new Error('Offer unavailable'));
    const errorSpy = vi.spyOn(console, 'error').mockImplementation(() => {});

    render(<OffersPage />);
    fireEvent.change(screen.getByLabelText('Link do wyszukiwania'), {
      target: { value: 'https://www.pracuj.pl/praca?wp=Poznan' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Pobierz oferty' }));

    expect(await screen.findByText('Brak wyniku dopasowania')).toBeInTheDocument();
    expect(screen.getByRole('article')).toHaveTextContent('Rola');
    errorSpy.mockRestore();
  });
});
