import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import OffersPage from '@/app/(default)/offers/page';

const api = vi.hoisted(() => ({
  search: vi.fn(),
  offer: vi.fn(),
  saved: vi.fn(),
  save: vi.fn(),
}));
const translate = (key: string) => key;

vi.mock('@/lib/i18n', () => ({ useTranslations: () => ({ t: translate, locale: 'en' }) }));
vi.mock('@/lib/api/job-search', () => ({ importJobSearch: api.search }));
vi.mock('@/lib/api/resume', () => ({
  importJobOfferUrl: api.offer,
  fetchSavedJobOffers: api.saved,
  saveJobOfferToQueue: api.save,
  JobOfferImportError: class JobOfferImportError extends Error {},
}));

beforeEach(() => {
  vi.clearAllMocks();
  api.saved.mockResolvedValue([]);
});

describe('job offers search page', () => {
  it('loads all search results and fetches an offer body on demand', async () => {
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
    api.offer.mockResolvedValue({
      job_description: 'Pełny opis stanowiska i zakres obowiązków.',
    });

    render(<OffersPage />);
    fireEvent.change(screen.getByLabelText('jobSearch.inputLabel'), {
      target: { value: 'https://www.pracuj.pl/praca?wp=Poznan' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'jobSearch.loadOffers' }));

    expect(await screen.findByText('Software Engineer')).toBeInTheDocument();
    expect(screen.getByText('Tworzenie i rozwój oprogramowania.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'jobSearch.fetchContent' }));

    expect(
      await screen.findByText('Pełny opis stanowiska i zakres obowiązków.')
    ).toBeInTheDocument();
    expect(api.offer).toHaveBeenCalledWith(
      'https://www.pracuj.pl/praca/software-engineer,oferta,123'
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
    fireEvent.change(screen.getByLabelText('jobSearch.inputLabel'), {
      target: { value: 'https://www.olx.pl/praca/informatyka/poznan/' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'jobSearch.loadOffers' }));
    await screen.findByText('IT Support');

    fireEvent.click(screen.getByRole('button', { name: 'jobSearch.addToQueue' }));
    expect(await screen.findByRole('button', { name: 'jobSearch.queued' })).toBeDisabled();
    expect(api.save).toHaveBeenCalledWith(
      'https://www.olx.pl/oferta/praca/it-support.html',
      'Wsparcie użytkowników.'
    );

    fireEvent.click(screen.getByRole('button', { name: 'jobSearch.removeFromList' }));
    expect(screen.queryByText('IT Support')).toBeNull();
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
    fireEvent.change(screen.getByLabelText('jobSearch.inputLabel'), {
      target: { value: 'https://www.olx.pl/praca/informatyka/poznan/' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'jobSearch.loadOffers' }));

    expect(await screen.findByText('jobSearch.previous.completed')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'jobSearch.alreadyAdded' })).toBeDisabled();
    expect(api.save).not.toHaveBeenCalled();
  });
});
