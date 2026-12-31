'use client';

import { useEffect, useMemo, useState, type FormEvent } from 'react';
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
  fetchResume,
  fetchResumeList,
  fetchSavedJobOffers,
  importJobOfferUrl,
  JobOfferImportError,
  saveJobOfferToQueue,
  type ResumeListItem,
} from '@/lib/api/resume';
import type { ResumeData } from '@/components/dashboard/resume-component';
import { scoreJobOfferMatch, type JobOfferMatch } from '@/lib/utils/job-offer-matching';

const ENGLISH_JOB_TERMS =
  /\b(?:the|and|you|your|will|with|for|from|are|responsibilities|experience|software|engineer|developer|manager|designer|analyst|specialist|product|customer|business|team|work|build|support|skills|about|join)\b/i;

function isLikelyEnglish(value: string): boolean {
  return ENGLISH_JOB_TERMS.test(value);
}

function firstSentence(value: string): string {
  return value.trim().split(/(?<=[.!?])\s+/u, 1)[0] ?? '';
}

export default function OffersPage() {
  const { t, locale } = useTranslations();
  const [url, setUrl] = useState('');
  const [offers, setOffers] = useState<JobSearchOffer[]>([]);
  const [hasLoadedSearch, setHasLoadedSearch] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState(false);
  const [partialImport, setPartialImport] = useState<{
    total: number;
    page: number;
    status: number;
  } | null>(null);
  const [savedOfferIds, setSavedOfferIds] = useState<Record<string, string>>({});
  const [savingToQueue, setSavingToQueue] = useState<Record<string, boolean>>({});
  const [saveErrors, setSaveErrors] = useState<Record<string, boolean>>({});
  const [masters, setMasters] = useState<ResumeListItem[]>([]);
  const [selectedResumeId, setSelectedResumeId] = useState('');
  const [resumeData, setResumeData] = useState<ResumeData | null>(null);
  const [resumeLoading, setResumeLoading] = useState(true);
  const [resumeError, setResumeError] = useState(false);
  const [matches, setMatches] = useState<Record<string, JobOfferMatch | null>>({});
  const [analyzing, setAnalyzing] = useState(false);
  const [addingAll, setAddingAll] = useState(false);
  const [bulkFailures, setBulkFailures] = useState<string[]>([]);
  const [bulkCompleteCount, setBulkCompleteCount] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    void fetchResumeList(true)
      .then((list) => {
        if (cancelled) return;
        const ready = list.filter((item) => item.is_master && item.processing_status === 'ready');
        setMasters(ready);
        const stored = localStorage.getItem('queue_resume_id');
        const initial =
          ready.find((item) => item.resume_id === stored) ??
          ready.find((item) => item.is_default_master) ??
          ready[0];
        if (initial) setSelectedResumeId(initial.resume_id);
      })
      .catch((loadError) => {
        console.error('Failed to load master resumes for job matching', loadError);
        if (!cancelled) setResumeError(true);
      })
      .finally(() => {
        if (!cancelled) setResumeLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!selectedResumeId) {
      setResumeData(null);
      return;
    }
    let cancelled = false;
    setResumeLoading(true);
    setResumeError(false);
    setResumeData(null);
    setMatches({});
    void fetchResume(selectedResumeId)
      .then((record) => {
        if (cancelled) return;
        if (!record.processed_resume) {
          setResumeError(true);
          return;
        }
        setResumeData(record.processed_resume as ResumeData);
      })
      .catch((loadError) => {
        console.error('Failed to load selected master resume for job matching', loadError);
        if (!cancelled) setResumeError(true);
      })
      .finally(() => {
        if (!cancelled) setResumeLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedResumeId]);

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
    setPartialImport(null);
    setHasLoadedSearch(false);
    setOffers([]);
    setMatches({});
    setBulkFailures([]);
    setBulkCompleteCount(null);
    try {
      const result = await importJobSearch(url.trim());
      setOffers(result.offers);
      setPartialImport(
        result.partial && result.blocked_page && result.http_status
          ? {
              total: result.total_count,
              page: result.blocked_page,
              status: result.http_status,
            }
          : null
      );
      setMatches({});
      setBulkFailures([]);
      setBulkCompleteCount(null);
      setHasLoadedSearch(true);
    } catch (loadError) {
      console.error('Failed to load job search offers', loadError);
      setError(true);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (!offers.length || !resumeData) return;
    let cancelled = false;
    setAnalyzing(true);
    void (async () => {
      const results: Array<readonly [string, JobOfferMatch | null]> = [];
      for (let start = 0; start < offers.length; start += 4) {
        const batch = await Promise.all(
          offers.slice(start, start + 4).map(async (offer) => {
            try {
              const imported = await importJobOfferUrl(offer.source_url);
              return [
                offer.source_url,
                scoreJobOfferMatch(resumeData, imported.job_description),
              ] as const;
            } catch (loadError) {
              if (!(loadError instanceof JobOfferImportError)) {
                console.error('Failed to analyze job offer text', loadError);
              }
              return [offer.source_url, null] as const;
            }
          })
        );
        results.push(...batch);
        if (cancelled) return;
      }
      setMatches(Object.fromEntries(results));
      setAnalyzing(false);
    })().catch((loadError: unknown) => {
      console.error('Failed to analyze job search results', loadError);
      if (!cancelled) {
        setMatches(Object.fromEntries(offers.map((offer) => [offer.source_url, null])));
        setAnalyzing(false);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [offers, resumeData]);

  const rankedOffers = useMemo(
    () =>
      offers
        .map((offer, index) => ({ offer, index, match: matches[offer.source_url] }))
        .sort((left, right) => {
          if (left.match && right.match && left.match.coverage !== right.match.coverage) {
            return right.match.coverage - left.match.coverage;
          }
          if (left.match && !right.match) return -1;
          if (!left.match && right.match) return 1;
          return left.index - right.index;
        }),
    [matches, offers]
  );
  const bestMatchCount = Math.ceil(rankedOffers.length / 3);
  const analysisComplete =
    Boolean(resumeData) &&
    offers.length > 0 &&
    offers.every((offer) => offer.source_url in matches);

  const addAllOffersToQueue = async () => {
    if (addingAll) return;
    const seenUrls = new Set<string>();
    const pending = offers.filter((offer) => {
      if (
        offer.already_in_cvka ||
        savedOfferIds[offer.source_url] ||
        savingToQueue[offer.source_url] ||
        seenUrls.has(offer.source_url)
      ) {
        return false;
      }
      seenUrls.add(offer.source_url);
      return true;
    });
    setAddingAll(true);
    setBulkFailures([]);
    setBulkCompleteCount(null);
    let added = 0;
    const failed: string[] = [];
    for (const offer of pending) {
      try {
        const saved = await saveJobOfferToQueue(offer.source_url, offer.summary);
        setSavedOfferIds((current) => ({ ...current, [offer.source_url]: saved.job_id }));
        setSaveErrors((current) => ({ ...current, [offer.source_url]: false }));
        added += 1;
      } catch (saveError) {
        console.error('Failed to add search result to queue', saveError);
        setSaveErrors((current) => ({ ...current, [offer.source_url]: true }));
        failed.push(offer.role || offer.source_url);
      }
    }
    setBulkFailures(failed);
    setBulkCompleteCount(added);
    setAddingAll(false);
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

        {partialImport && (
          <Alert tone="warning" className="mb-6">
            {t('jobSearch.partialImportWarning', {
              count: offers.length,
              total: partialImport.total,
              page: partialImport.page,
              status: partialImport.status,
            })}
          </Alert>
        )}

        {offers.length > 0 && (
          <div className="mb-6 flex flex-wrap items-baseline justify-between gap-3 border-b border-line pb-3">
            <h2 className="font-serif text-2xl font-bold text-ink">
              {offers.length} {t('jobSearch.resultCount')}
            </h2>
            <div className="flex flex-wrap items-end gap-3">
              <div>
                <Label htmlFor="job-match-resume">{t('jobSearch.selectResume')}</Label>
                <select
                  id="job-match-resume"
                  value={selectedResumeId}
                  onChange={(event) => {
                    setSelectedResumeId(event.target.value);
                    localStorage.setItem('queue_resume_id', event.target.value);
                  }}
                  disabled={resumeLoading || masters.length === 0}
                  className="mt-2 h-10 min-w-56 border border-line bg-canvas px-3 font-sans text-sm text-ink focus-visible:border-primary focus-visible:ring-1 focus-visible:ring-primary"
                >
                  {masters.map((master) => (
                    <option key={master.resume_id} value={master.resume_id}>
                      {master.title || master.filename || master.resume_id}
                    </option>
                  ))}
                </select>
              </div>
              <Button
                type="button"
                disabled={
                  addingAll ||
                  offers.every((offer) => offer.already_in_cvka || savedOfferIds[offer.source_url])
                }
                onClick={() => void addAllOffersToQueue()}
              >
                {addingAll ? (
                  <SpinnerGap className="animate-spin" aria-hidden="true" />
                ) : (
                  <Plus aria-hidden="true" />
                )}
                {addingAll ? t('jobSearch.addingAll') : t('jobSearch.addAllToQueue')}
              </Button>
            </div>
          </div>
        )}

        {resumeError && (
          <Alert tone="error" className="mb-4">
            {t('jobSearch.resumeError')}
          </Alert>
        )}
        {!resumeLoading && !resumeError && masters.length === 0 && offers.length > 0 && (
          <Alert tone="error" className="mb-4">
            {t('jobSearch.noResume')}
          </Alert>
        )}
        {bulkCompleteCount !== null && (
          <Alert tone={bulkFailures.length ? 'error' : 'success'} className="mb-4">
            {t('jobSearch.bulkComplete', { count: bulkCompleteCount })}
            {bulkFailures.length > 0 && (
              <ul className="mt-2 list-disc pl-4">
                {bulkFailures.map((failure, index) => (
                  <li key={`${failure}-${index}`}>{failure}</li>
                ))}
              </ul>
            )}
          </Alert>
        )}

        {!isLoading && !error && offers.length === 0 && (
          <p className="border border-dashed border-line p-6 font-mono text-sm text-ink-soft">
            {hasLoadedSearch ? t('jobSearch.noResults') : t('jobSearch.empty')}
          </p>
        )}

        {rankedOffers.length > 0 && (
          <ol className="grid list-none gap-4 p-0">
            {rankedOffers.map(({ offer }, index) => {
              const role =
                offer.role && !isLikelyEnglish(offer.role)
                  ? offer.role
                  : t('jobSearch.roleFallback');
              const rawSummary = firstSentence(offer.summary);
              const summary = rawSummary
                ? isLikelyEnglish(rawSummary)
                  ? t('jobSearch.summaryFallback')
                  : rawSummary
                : t('jobSearch.summaryFallback');
              const match = matches[offer.source_url];
              return (
                <li key={offer.source_url}>
                  {analysisComplete && index === 0 && (
                    <h2 className="mb-2 mt-4 font-mono text-sm font-bold uppercase tracking-wide text-primary">
                      {t('jobSearch.bestMatches')}
                    </h2>
                  )}
                  {analysisComplete && index === bestMatchCount && (
                    <h2 className="mb-2 mt-4 border-t border-line pt-4 font-mono text-sm font-bold uppercase tracking-wide text-ink-soft">
                      {t('jobSearch.otherMatches')}
                    </h2>
                  )}
                  <article className="grid gap-4 border border-line bg-panel p-4 shadow-sw-nested sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
                    <div className="min-w-0">
                      {offer.company && (
                        <p className="mb-3 inline-flex max-w-full border-l-2 border-primary pl-3 font-mono text-xs font-bold uppercase tracking-wide text-ink">
                          <span className="truncate">{offer.company}</span>
                        </p>
                      )}
                      <h3 className="break-words font-serif text-xl font-bold text-ink">{role}</h3>
                      <p className="mt-2 max-w-[60ch] text-sm leading-6 text-ink-soft">{summary}</p>
                      {resumeData && (
                        <p className="mt-3 font-mono text-xs font-bold uppercase tracking-wide text-steel">
                          {analyzing && !match
                            ? t('jobSearch.analyzing')
                            : match
                              ? t('jobSearch.matchCoverage', {
                                  score: new Intl.NumberFormat(locale, {
                                    maximumFractionDigits: 1,
                                  }).format(match.coverage),
                                  count: match.matchedTerms.length,
                                  total: match.totalTerms,
                                })
                              : t('jobSearch.unscored')}
                        </p>
                      )}
                      {match && match.matchedTerms.length > 0 && (
                        <p className="mt-2 text-sm text-ink-soft">
                          {t('jobSearch.matchedTerms')}: {match.matchedTerms.join(', ')}
                        </p>
                      )}
                    </div>
                    <div className="flex flex-wrap gap-3 sm:max-w-[26rem] sm:justify-end">
                      <Button
                        type="button"
                        size="sm"
                        variant={savedOfferIds[offer.source_url] ? 'secondary' : 'default'}
                        disabled={
                          savingToQueue[offer.source_url] ||
                          addingAll ||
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
                    {saveErrors[offer.source_url] && (
                      <Alert tone="error" className="mt-4">
                        {t('jobSearch.savedError')}
                      </Alert>
                    )}
                  </article>
                </li>
              );
            })}
          </ol>
        )}
      </section>
    </PageFrame>
  );
}
