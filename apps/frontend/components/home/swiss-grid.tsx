'use client';

import React from 'react';
import Link from 'next/link';
import {
  ArrowRight,
  CopySimple,
  FilePlus,
  PencilSimpleLine,
  SpinnerGap,
  UploadSimple,
} from '@phosphor-icons/react';
import { ResumePageThumbnails } from '@/components/dashboard/resume-page-thumbnails';
import type { ResumeData } from '@/components/dashboard/resume-component';
import { buttonClass } from '@/components/ui/button';
import { PageFrame } from '@/components/ui/page-frame';
import { useTranslations } from '@/lib/i18n';
import type { TemplateSettings } from '@/lib/types/template-settings';
import { cn } from '@/lib/utils';

type MasterResumeOption = { resumeId: string; title: string };

type SwissGridProps = {
  /** Page-level alerts, shown above the dashboard content. */
  banner?: React.ReactNode;
  children: React.ReactNode;
  masterResumeId?: string | null;
  masterResumeStatus?: string;
  masterResumeProcessingStatus?: 'pending' | 'processing' | 'ready' | 'failed' | 'loading';
  masterResumeData?: ResumeData | null;
  masterTemplateSettings?: TemplateSettings | null;
  masterResumeOptions?: MasterResumeOption[];
  switchingMasterId?: string | null;
  onSelectMaster?: (resumeId: string) => void;
  onRetryMaster?: () => void;
  onDeleteMaster?: () => void;
  onDuplicateMaster?: (resumeId: string) => void;
  isRetryingMaster?: boolean;
  isDuplicatingMaster?: boolean;
  onCreateResume?: () => void;
  onUploadResume?: () => void;
  onTailorNewOffer?: () => void;
};

export const SwissGrid = ({
  banner,
  children,
  masterResumeId,
  masterResumeStatus,
  masterResumeProcessingStatus,
  masterResumeData,
  masterTemplateSettings,
  masterResumeOptions = [],
  switchingMasterId = null,
  onSelectMaster,
  onRetryMaster,
  onDeleteMaster,
  onDuplicateMaster,
  isRetryingMaster = false,
  isDuplicatingMaster = false,
  onCreateResume,
  onUploadResume,
  onTailorNewOffer,
}: SwissGridProps) => {
  const { t } = useTranslations();

  return (
    <PageFrame width="wide">
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <div className="flex-1 overflow-x-clip">
          {banner && <div className="space-y-4 px-4 pt-4 md:px-8">{banner}</div>}
          <main className="w-full p-4 md:p-8">
            <header className="mb-8 flex items-start justify-between gap-4">
              <div>
                <h1 className="font-serif text-3xl font-bold tracking-tight md:text-4xl">
                  {t('dashboard.welcome')}!
                </h1>
                <p className="mt-2 text-base text-steel">{t('dashboard.subtitle')}</p>
              </div>
            </header>

            <section
              aria-label={t('dashboard.selectModule')}
              className="mb-6 grid gap-4 lg:grid-cols-[1.55fr_1fr]"
            >
              <section className="flex min-h-44 flex-col justify-between gap-4 rounded-xl border border-primary bg-primary p-6 text-on-accent shadow-sw-nested sm:flex-row sm:items-center">
                <div>
                  <h2 className="max-w-sm font-serif text-2xl font-bold leading-tight">
                    {t('dashboard.addMainResume')}
                  </h2>
                  <p className="mt-2 max-w-sm text-sm">{t('dashboard.initializeSequence')}</p>
                  <div className="mt-4 flex flex-wrap gap-3">
                    <button
                      type="button"
                      className={buttonClass({
                        variant: 'outline',
                        size: 'default',
                        className:
                          'border-primary bg-canvas text-primary hover:bg-panel max-sm:min-h-12 max-sm:min-w-32 max-sm:px-4 max-sm:text-sm',
                      })}
                      onClick={onCreateResume}
                    >
                      <FilePlus aria-hidden="true" />
                      {t('dashboard.createNew')}
                    </button>
                    <button
                      type="button"
                      className={buttonClass({
                        variant: 'outline',
                        size: 'default',
                        className:
                          'border-primary bg-canvas text-primary hover:bg-panel max-sm:min-h-12 max-sm:min-w-32 max-sm:px-4 max-sm:text-sm',
                      })}
                      onClick={onUploadResume}
                    >
                      <UploadSimple aria-hidden="true" />
                      {t('dashboard.uploadResume')}
                    </button>
                  </div>
                </div>
                <FilePlus aria-hidden="true" className="hidden size-24 shrink-0 sm:block" />
              </section>

              <Link
                href="/tailor"
                className="group flex min-h-44 flex-col justify-between rounded-xl border border-primary bg-primary p-6 text-on-accent shadow-sw-nested transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
              >
                <span className="flex size-11 items-center justify-center rounded-none border border-on-accent text-on-accent">
                  <PencilSimpleLine aria-hidden="true" size={22} />
                </span>
                <span>
                  <span className="block font-serif text-lg font-bold">
                    {t('dashboard.tailorResume')}
                  </span>
                  <span className="mt-1 block text-sm text-on-accent">{t('tailor.subtitle')}</span>
                </span>
              </Link>
            </section>

            <section aria-label={t('dashboard.myResumes')} className="mb-6 grid gap-4">
              <article className="flex min-h-64 flex-col rounded-xl border border-line bg-panel p-6 shadow-sw-nested md:min-h-[32rem] md:p-6 max-sm:-mx-1 max-sm:p-2">
                <div className="flex flex-wrap items-center justify-between gap-3 md:block">
                  <h2 className="font-serif text-xl font-bold max-sm:text-3xl">
                    {t('dashboard.mainResumesHeading')}
                  </h2>
                  {masterResumeId && (
                    <Link
                      href={`/resumes/${masterResumeId}`}
                      className={buttonClass({
                        variant: 'default',
                        size: 'default',
                        className:
                          'max-sm:min-h-12 max-sm:min-w-32 max-sm:px-4 max-sm:text-sm md:hidden',
                      })}
                      aria-label={t('dashboard.viewResume')}
                    >
                      {t('dashboard.viewResume')}
                      <ArrowRight aria-hidden="true" />
                    </Link>
                  )}
                </div>
                <div className="grid flex-1 grid-cols-[minmax(0,3fr)_minmax(0,2fr)] gap-4 py-4 max-sm:grid-cols-1 md:min-h-0">
                  {masterResumeId ? (
                    <div className="group relative flex h-full w-full min-w-0 flex-col items-center justify-center gap-4 rounded-none">
                      {masterResumeData ? (
                        <div
                          className="relative w-full"
                          aria-busy={masterResumeProcessingStatus === 'loading'}
                        >
                          <ResumePageThumbnails
                            resumeData={masterResumeData}
                            settings={masterTemplateSettings}
                          />
                          {masterResumeProcessingStatus === 'loading' && (
                            <div
                              className="absolute inset-0 z-10 grid place-items-center bg-canvas/55"
                              role="status"
                            >
                              <SpinnerGap
                                aria-hidden="true"
                                className="size-8 animate-spin text-primary"
                              />
                              <span className="sr-only">{t('common.loading')}</span>
                            </div>
                          )}
                        </div>
                      ) : (
                        <div className="flex h-[188px] w-full items-center justify-center">
                          <p className="font-mono text-sm uppercase text-steel">
                            {masterResumeStatus}
                          </p>
                        </div>
                      )}
                      <Link
                        href={`/resumes/${masterResumeId}`}
                        className={buttonClass({
                          variant: 'default',
                          size: 'default',
                          className: 'hidden md:inline-flex static after:absolute after:inset-0',
                        })}
                        aria-label={t('dashboard.viewResume')}
                      >
                        {t('dashboard.viewResume')}
                        <ArrowRight aria-hidden="true" />
                      </Link>
                    </div>
                  ) : (
                    <div className="flex min-w-0 flex-col items-center justify-center gap-4">
                      <div className="flex min-h-[188px] flex-col items-center justify-center text-center">
                        <FilePlus aria-hidden="true" className="mb-4 size-12 text-primary" />
                        <p className="font-serif text-lg font-bold">{t('dashboard.noResumes')}</p>
                        <p className="mt-2 max-w-md text-sm text-steel">
                          {t('dashboard.noResumesDescription')}
                        </p>
                      </div>
                      <button
                        type="button"
                        className={buttonClass({ variant: 'default', size: 'default' })}
                        onClick={onCreateResume}
                      >
                        {t('dashboard.createNew')}
                        <ArrowRight aria-hidden="true" />
                      </button>
                    </div>
                  )}

                  <div
                    className="flex min-w-0 flex-col gap-2 md:h-full"
                    role="group"
                    aria-label={t('dashboard.myResumes')}
                  >
                    <div className="flex min-w-0 flex-col gap-2 max-sm:flex-row max-sm:justify-center max-sm:gap-2 md:min-h-0 md:flex-1">
                      {Array.from({ length: 5 }, (_, index) => {
                        const option = masterResumeOptions[index];
                        const selected = option?.resumeId === masterResumeId;
                        return (
                          <div
                            key={index}
                            className="flex min-w-0 gap-1 max-sm:flex-none md:flex-1"
                          >
                            <button
                              type="button"
                              disabled={!option || switchingMasterId !== null || !onSelectMaster}
                              aria-pressed={selected}
                              aria-label={option ? `${index + 1}. ${option.title}` : `${index + 1}`}
                              title={option?.title}
                              onClick={() => option && onSelectMaster?.(option.resumeId)}
                              className={cn(
                                'flex min-h-12 min-w-0 flex-1 items-center gap-3 rounded-none border px-3 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:opacity-40 max-sm:size-10 max-sm:min-h-10 max-sm:min-w-10 max-sm:flex-none max-sm:justify-center max-sm:gap-0 max-sm:p-0',
                                selected
                                  ? 'border-primary bg-primary text-on-accent'
                                  : 'border-line bg-canvas text-ink hover:bg-panel-hover'
                              )}
                            >
                              <span className="flex size-7 shrink-0 items-center justify-center rounded-none border border-current font-mono text-xs font-bold">
                                {index + 1}
                              </span>
                              <span className="min-w-0 truncate font-mono text-xs max-sm:hidden">
                                {option?.title ?? '—'}
                              </span>
                            </button>
                            {option && onDuplicateMaster && (
                              <button
                                type="button"
                                disabled={isDuplicatingMaster}
                                aria-label={`${t('dashboard.duplicate')}: ${option.title}`}
                                title={t('dashboard.duplicate')}
                                onClick={() => onDuplicateMaster(option.resumeId)}
                                className="flex size-9 shrink-0 items-center justify-center rounded-none border border-line bg-canvas text-ink transition-colors hover:bg-panel-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:opacity-40 max-sm:hidden"
                              >
                                <CopySimple aria-hidden="true" size={16} />
                              </button>
                            )}
                          </div>
                        );
                      })}
                    </div>
                    {(masterResumeProcessingStatus === 'failed' ||
                      masterResumeProcessingStatus === 'processing') && (
                      <div className="mt-1 flex flex-col gap-2">
                        <button
                          type="button"
                          className={buttonClass({ variant: 'outline', size: 'sm' })}
                          onClick={onRetryMaster}
                          disabled={isRetryingMaster}
                        >
                          {isRetryingMaster
                            ? t('dashboard.retryingProcessing')
                            : t('dashboard.retryProcessing')}
                        </button>
                        <button
                          type="button"
                          className={buttonClass({ variant: 'outline-destructive', size: 'sm' })}
                          onClick={onDeleteMaster}
                        >
                          {t('dashboard.deleteAndReupload')}
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              </article>
            </section>

            <section
              id="resume-library"
              aria-labelledby="dashboard-library-heading"
              className="bg-canvas"
            >
              <div className="flex items-center justify-between gap-4 px-6 py-4 max-sm:flex-col max-sm:justify-center max-sm:gap-3 max-sm:px-3">
                <h2
                  id="dashboard-library-heading"
                  className="whitespace-nowrap font-serif text-xl font-bold max-sm:order-2 max-sm:text-3xl"
                >
                  {t('dashboard.tailoredResumesHeading')}
                </h2>
                <button
                  type="button"
                  className={buttonClass({
                    variant: 'warning',
                    size: 'default',
                    className:
                      'max-sm:min-h-12 max-sm:order-1 max-sm:w-fit max-sm:px-4 max-sm:text-sm',
                  })}
                  onClick={onTailorNewOffer}
                >
                  <PencilSimpleLine aria-hidden="true" />
                  {t('dashboard.tailorNewOffer')}
                </button>
              </div>
              <h3 className="sr-only">{t('dashboard.modulesHeading')}</h3>
              <div className="@container">
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
                  {children}
                </div>
              </div>
            </section>
          </main>
        </div>
      </div>
    </PageFrame>
  );
};
