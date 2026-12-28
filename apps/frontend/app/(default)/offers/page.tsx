'use client';

import { useEffect, useState, type FormEvent } from 'react';
import { ArrowSquareOut, Briefcase, Plus, SpinnerGap, Trash } from '@phosphor-icons/react';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { PageFrame } from '@/components/ui/page-frame';
import { PageHeader } from '@/components/ui/page-header';
import { useTranslations } from '@/lib/i18n';
import { importJobSearch, type JobSearchOffer } from '@/lib/api/job-search';
import {
  fetchSavedJobOffers,
  importJobOfferUrl,
  JobOfferImportError,
  saveJobOfferToQueue,
} from '@/lib/api/resume';

export default function OffersPage() {
  const { t } = useTranslations();
  const [url, setUrl] = useState('');
  const [offers, setOffers] = useState<JobSearchOffer[]>([]);
  const [hasLoadedSearch, setHasLoadedSearch] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState(false);
  const [loadedContent, setLoadedContent] = useState<Record<string, string>>({});
  const [loadingContent, setLoadingContent] = useState<Record<string, boolean>>({});
  const [contentErrors, setContentErrors] = useState<Record<string, boolean>>({});
  const [savedOfferIds, setSavedOfferIds] = useState<Record<string, string>>({});
  const [savingToQueue, setSavingToQueue] = useState<Record<string, boolean>>({});
  const [saveErrors, setSaveErrors] = useState<Record<string, boolean>>({});

  useEffect(() => {
    let cancelled = false;
    void fetchSavedJobOffers()
      .then((savedOffers) => {
        if (cancelled) return;
        setSavedOfferIds(
          Object.fromEntries(savedOffers.map((offer) => [offer.source_url, offer.job_id]))
        );
      })
      .catch((loadError) => {
        console.error('Failed to load queued offers', loadError);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const loadOffers = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isLoading || !url.trim()) return;
    setIsLoading(true);
    setError(false);
    setHasLoadedSearch(false);
    setOffers([]);
    setLoadedContent({});
    setContentErrors({});
    try {
      const result = await importJobSearch(url.trim());
      setOffers(result.offers);
      setHasLoadedSearch(true);
    } catch (loadError) {
      console.error('Failed to load job search offers', loadError);
      setError(true);
    } finally {
      setIsLoading(false);
    }
  };

  const loadOfferContent = async (offer: JobSearchOffer) => {
    if (loadingContent[offer.source_url] || loadedContent[offer.source_url]) return;
    setLoadingContent((current) => ({ ...current, [offer.source_url]: true }));
    setContentErrors((current) => ({ ...current, [offer.source_url]: false }));
    try {
      const imported = await importJobOfferUrl(offer.source_url);
      setLoadedContent((current) => ({
        ...current,
        [offer.source_url]: imported.job_description,
      }));
    } catch (loadError) {
      if (!(loadError instanceof JobOfferImportError)) {
        console.error('Failed to fetch job offer content', loadError);
      }
      setContentErrors((current) => ({ ...current, [offer.source_url]: true }));
    } finally {
      setLoadingContent((current) => ({ ...current, [offer.source_url]: false }));
    }
  };

  const addOfferToQueue = async (offer: JobSearchOffer) => {
    if (savingToQueue[offer.source_url] || savedOfferIds[offer.source_url] || offer.already_in_cvka)
      return;
    setSavingToQueue((current) => ({ ...current, [offer.source_url]: true }));
    setSaveErrors((current) => ({ ...current, [offer.source_url]: false }));
    try {
      const saved = await saveJobOfferToQueue(offer.source_url, offer.summary);
      setSavedOfferIds((current) => ({ ...current, [offer.source_url]: saved.job_id }));
    } catch (saveError) {
      console.error('Failed to add offer to queue', saveError);
      setSaveErrors((current) => ({ ...current, [offer.source_url]: true }));
    } finally {
      setSavingToQueue((current) => ({ ...current, [offer.source_url]: false }));
    }
  };

  const removeOfferFromList = (sourceUrl: string) => {
    setOffers((current) => current.filter((offer) => offer.source_url !== sourceUrl));
    setLoadedContent((current) => {
      const next = { ...current };
      delete next[sourceUrl];
      return next;
    });
  };

  return (
    <PageFrame width="wide">
      <PageHeader>
        <PageHeader.Title>{t('jobSearch.title')}</PageHeader.Title>
        <PageHeader.Subtitle>{t('jobSearch.subtitle')}</PageHeader.Subtitle>
      </PageHeader>

      <section className="mx-auto w-full max-w-[104rem] px-8 pb-12 md:px-12">
        <form
          onSubmit={(event) => void loadOffers(event)}
          className="mb-8 grid gap-4 border border-line bg-panel p-6 shadow-sw-nested md:grid-cols-[minmax(0,1fr)_auto] md:items-end"
        >
          <div className="min-w-0">
            <Label htmlFor="job-search-url">{t('jobSearch.inputLabel')}</Label>
            <Input
              id="job-search-url"
              type="url"
              inputMode="url"
              autoComplete="url"
              placeholder={t('jobSearch.inputPlaceholder')}
              value={url}
              onChange={(event) => setUrl(event.target.value)}
              className="mt-2"
              required
            />
          </div>
          <Button type="submit" disabled={isLoading || !url.trim()}>
            {isLoading ? (
              <SpinnerGap className="animate-spin" aria-hidden="true" />
            ) : (
              <Briefcase aria-hidden="true" />
            )}
            {isLoading ? t('jobSearch.loading') : t('jobSearch.loadOffers')}
          </Button>
        </form>

        {error && (
          <Alert tone="error" className="mb-6">
            {t('jobSearch.importError')}
          </Alert>
        )}

        {offers.length > 0 && (
          <div className="mb-6 flex flex-wrap items-baseline justify-between gap-3 border-b border-line pb-3">
            <h2 className="font-serif text-2xl font-bold text-ink">
              {offers.length} {t('jobSearch.resultCount')}
            </h2>
          </div>
        )}

        {!isLoading && !error && offers.length === 0 && (
          <p className="border border-dashed border-line p-6 font-mono text-sm text-ink-soft">
            {hasLoadedSearch ? t('jobSearch.noResults') : t('jobSearch.empty')}
          </p>
        )}

        <ol className="grid list-none gap-4 p-0">
          {offers.map((offer) => {
            const content = loadedContent[offer.source_url];
            const isContentLoading = loadingContent[offer.source_url] ?? false;
            return (
              <li key={offer.source_url}>
                <article className="border border-line bg-panel p-6 shadow-sw-nested">
                  <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
                    <div className="min-w-0 flex-1">
                      <h3 className="font-serif text-xl font-bold text-ink">{offer.role}</h3>
                      {(offer.company || offer.location) && (
                        <p className="mt-2 font-mono text-xs font-bold uppercase tracking-wide text-steel">
                          {[offer.company, offer.location].filter(Boolean).join(' · ')}
                        </p>
                      )}
                      {offer.summary && (
                        <p className="mt-4 max-w-[90ch] text-sm leading-6 text-ink-soft">
                          {offer.summary}
                        </p>
                      )}
                      {offer.already_in_cvka && (
                        <p className="mt-3 inline-flex border border-line px-2 py-1 font-mono text-xs font-bold uppercase tracking-wide text-ink-soft">
                          {t(`jobSearch.previous.${offer.cvka_status || 'used'}`)}
                        </p>
                      )}
                    </div>
                    <div className="flex shrink-0 flex-wrap gap-3">
                      <Button
                        type="button"
                        size="sm"
                        variant={savedOfferIds[offer.source_url] ? 'secondary' : 'default'}
                        disabled={
                          savingToQueue[offer.source_url] ||
                          Boolean(savedOfferIds[offer.source_url]) ||
                          offer.already_in_cvka
                        }
                        onClick={() => void addOfferToQueue(offer)}
                      >
                        {savingToQueue[offer.source_url] ? (
                          <SpinnerGap className="animate-spin" aria-hidden="true" />
                        ) : (
                          <Plus aria-hidden="true" />
                        )}
                        {savingToQueue[offer.source_url]
                          ? t('jobSearch.addingToQueue')
                          : savedOfferIds[offer.source_url]
                            ? t('jobSearch.queued')
                            : offer.already_in_cvka
                              ? t('jobSearch.alreadyAdded')
                              : t('jobSearch.addToQueue')}
                      </Button>
                      {!content && (
                        <Button
                          type="button"
                          size="sm"
                          variant="secondary"
                          disabled={isContentLoading}
                          onClick={() => void loadOfferContent(offer)}
                        >
                          {isContentLoading && (
                            <SpinnerGap className="animate-spin" aria-hidden="true" />
                          )}
                          {isContentLoading
                            ? t('jobSearch.loadingContent')
                            : t('jobSearch.fetchContent')}
                        </Button>
                      )}
                      <a
                        href={offer.source_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex h-8 items-center gap-2 border border-line bg-canvas px-4 font-mono text-xs font-bold text-ink hover:bg-panel-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                      >
                        <ArrowSquareOut aria-hidden="true" />
                        {t('jobSearch.openOffer')}
                      </a>
                      <Button
                        type="button"
                        size="icon-sm"
                        variant="ghost"
                        aria-label={t('jobSearch.removeFromList')}
                        title={t('jobSearch.removeFromList')}
                        onClick={() => removeOfferFromList(offer.source_url)}
                      >
                        <Trash aria-hidden="true" />
                      </Button>
                    </div>
                  </div>
                  {saveErrors[offer.source_url] && (
                    <Alert tone="error" className="mt-4">
                      {t('jobSearch.savedError')}
                    </Alert>
                  )}
                  {content && (
                    <section
                      className="mt-6 border-t border-line pt-4"
                      aria-label={t('jobSearch.contentLabel')}
                    >
                      <h4 className="mb-2 font-mono text-xs font-bold uppercase tracking-wide text-ink">
                        {t('jobSearch.contentLabel')}
                      </h4>
                      <p className="whitespace-pre-wrap text-sm leading-6 text-ink-soft">
                        {content}
                      </p>
                    </section>
                  )}
                  {contentErrors[offer.source_url] && (
                    <Alert tone="error" className="mt-4">
                      {t('jobSearch.contentError')}
                    </Alert>
                  )}
                </article>
              </li>
            );
          })}
        </ol>
      </section>
    </PageFrame>
  );
}
