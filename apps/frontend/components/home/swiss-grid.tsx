'use client';

import React, { useEffect, useState } from 'react';
import Image from 'next/image';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  ArrowRight,
  CopySimple,
  FilePlus,
  Gear,
  House,
  ListNumbers,
  PencilSimpleLine,
  UserCircle,
} from '@phosphor-icons/react';
import { CommunityLinks } from '@/components/common/community-links';
import { CvkaWordmark } from '@/components/common/cvka-wordmark';
import { ResumePageThumbnails } from '@/components/dashboard/resume-page-thumbnails';
import type { ResumeData } from '@/components/dashboard/resume-component';
import { buttonClass } from '@/components/ui/button';
import { PageFrame } from '@/components/ui/page-frame';
import { useTranslations } from '@/lib/i18n';
import { apiFetch } from '@/lib/api/client';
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
  onTailorNewOffer,
}: SwissGridProps) => {
  const { t } = useTranslations();
  const router = useRouter();
  const [accountEmail, setAccountEmail] = useState('');

  useEffect(() => {
    let active = true;
    void apiFetch('/auth/me', { cache: 'no-store' }, 15_000)
      .then(async (response) => {
        if (response.ok && active) {
          const account = (await response.json()) as { email?: string };
          setAccountEmail(account.email ?? '');
        }
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  const signOut = async () => {
    await apiFetch('/auth/logout', { method: 'POST' }, 15_000);
    router.replace('/');
  };

  const navItems = [
    { href: '/dashboard', label: t('nav.dashboard'), Icon: House, current: true },
    { href: '/tailor', label: t('nav.tailor'), Icon: PencilSimpleLine },
    { href: '/queue', label: t('nav.queue'), Icon: ListNumbers },
    { href: '/settings', label: t('nav.settings'), Icon: Gear },
  ];

  return (
    <PageFrame height="screen" width="wide" className="md:flex-row">
      <aside className="z-30 flex shrink-0 flex-col border-b border-line bg-paper md:w-64 md:border-r md:border-b-0">
        <Link href="/dashboard" className="flex items-center gap-3 border-b border-line p-4">
          <Image src="/logo.svg" alt="221 Studio" width={42} height={20} className="h-5 w-auto" />
          <CvkaWordmark />
        </Link>

        <div className="relative flex items-center gap-3 border-b border-line p-4 md:flex-col md:py-8 md:text-center">
          <div className="relative shrink-0">
            <UserCircle aria-hidden="true" className="size-12 text-primary md:size-16" />
          </div>
          <div className="min-w-0 flex-1 md:flex-none">
            <p className="truncate font-serif text-base font-bold">
              {masterResumeData?.personalInfo?.name || t('dashboard.profileNamePlaceholder')}
            </p>
          </div>
        </div>

        <nav
          aria-label={t('nav.dashboard')}
          className="flex gap-1 overflow-x-auto p-3 md:flex-1 md:flex-col"
        >
          {navItems.map(({ href, label, Icon, current }) => (
            <Link
              key={href}
              href={href}
              aria-current={current ? 'page' : undefined}
              className={cn(
                'flex shrink-0 items-center gap-3 rounded-none border border-transparent px-3 py-3 font-mono text-xs transition-colors hover:bg-panel-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary',
                current && 'bg-panel text-primary'
              )}
            >
              <Icon aria-hidden="true" size={18} />
              {label}
            </Link>
          ))}
        </nav>

        {accountEmail && (
          <div className="border-t border-line p-4">
            <p className="truncate font-mono text-xs text-steel">{accountEmail}</p>
            <button
              type="button"
              onClick={() => void signOut()}
              className="mt-3 w-full text-left font-mono text-xs uppercase text-ink underline underline-offset-4 hover:text-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
            >
              {t('nav.signOut')}
            </button>
          </div>
        )}

        <div className="hidden border-t border-line p-4 md:block">
          <CommunityLinks variant="strip" />
        </div>
      </aside>

      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <div className="flex-1 overflow-y-auto overflow-x-hidden">
          {banner && <div className="space-y-4 px-4 pt-4 md:px-8">{banner}</div>}
          <main className="w-full p-4 md:p-8">
            <header className="mb-8">
              <h1 className="font-serif text-3xl font-bold tracking-tight md:text-4xl">
                {t('dashboard.welcome')}!
              </h1>
              <p className="mt-2 text-base text-steel">{t('dashboard.subtitle')}</p>
            </header>

            <section
              aria-label={t('dashboard.selectModule')}
              className="mb-6 grid gap-4 lg:grid-cols-[1fr_1.55fr]"
            >
              <Link
                href="/tailor"
                className="group flex min-h-44 flex-col justify-between rounded-none border border-primary bg-primary p-6 text-on-accent shadow-sw-nested transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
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

              <section className="flex min-h-44 flex-col justify-between gap-4 rounded-none border border-primary bg-primary p-6 text-on-accent shadow-sw-nested sm:flex-row sm:items-center">
                <div>
                  <h2 className="max-w-sm font-serif text-2xl font-bold leading-tight">
                    {t('dashboard.initializeMasterResume')}
                  </h2>
                  <p className="mt-2 max-w-sm text-sm">{t('dashboard.initializeSequence')}</p>
                  <button
                    type="button"
                    className={buttonClass({
                      variant: 'outline',
                      size: 'sm',
                      className: 'mt-4 border-primary bg-canvas text-primary hover:bg-panel',
                    })}
                    onClick={onCreateResume}
                  >
                    <FilePlus aria-hidden="true" />
                    {t('dashboard.createNew')}
                  </button>
                </div>
                <FilePlus aria-hidden="true" className="hidden size-24 shrink-0 sm:block" />
              </section>
            </section>

            <section aria-label={t('dashboard.myResumes')} className="mb-6 grid gap-4">
              <article className="flex min-h-64 flex-col rounded-none border border-line bg-panel p-6 shadow-sw-nested md:p-6">
                <h2 className="font-serif text-xl font-bold">{t('dashboard.myResumes')}</h2>
                <div className="grid flex-1 grid-cols-[minmax(0,3fr)_minmax(0,2fr)] gap-4 py-4">
                  {masterResumeId ? (
                    <Link
                      href={`/resumes/${masterResumeId}`}
                      className="group flex h-full w-full min-w-0 flex-col items-center justify-center gap-4 rounded-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
                      aria-label={t('dashboard.viewResume')}
                    >
                      {masterResumeData ? (
                        <ResumePageThumbnails
                          resumeData={masterResumeData}
                          settings={masterTemplateSettings}
                        />
                      ) : (
                        <div className="flex h-[188px] w-full items-center justify-center">
                          <p className="font-mono text-sm uppercase text-steel">
                            {masterResumeStatus}
                          </p>
                        </div>
                      )}
                      <span className={buttonClass({ variant: 'default', size: 'sm' })}>
                        {t('dashboard.viewResume')}
                        <ArrowRight aria-hidden="true" />
                      </span>
                    </Link>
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
                        className={buttonClass({ variant: 'default', size: 'sm' })}
                        onClick={onCreateResume}
                      >
                        {t('dashboard.createNew')}
                        <ArrowRight aria-hidden="true" />
                      </button>
                    </div>
                  )}

                  <div
                    className="flex min-w-0 flex-col gap-2"
                    role="group"
                    aria-label={t('dashboard.myResumes')}
                  >
                    {Array.from({ length: 5 }, (_, index) => {
                      const option = masterResumeOptions[index];
                      const selected = option?.resumeId === masterResumeId;
                      return (
                        <div key={index} className="flex min-w-0 gap-1">
                          <button
                            type="button"
                            disabled={!option || switchingMasterId !== null || !onSelectMaster}
                            aria-pressed={selected}
                            aria-label={option ? `${index + 1}. ${option.title}` : `${index + 1}`}
                            title={option?.title}
                            onClick={() => option && onSelectMaster?.(option.resumeId)}
                            className={cn(
                              'flex min-h-9 min-w-0 flex-1 items-center gap-3 rounded-none border px-3 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:opacity-40',
                              selected
                                ? 'border-primary bg-primary text-on-accent'
                                : 'border-line bg-canvas text-ink hover:bg-panel-hover'
                            )}
                          >
                            <span className="flex size-7 shrink-0 items-center justify-center rounded-none border border-current font-mono text-xs font-bold">
                              {index + 1}
                            </span>
                            <span className="min-w-0 truncate font-mono text-xs">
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
                              className="flex size-9 shrink-0 items-center justify-center rounded-none border border-line bg-canvas text-ink transition-colors hover:bg-panel-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:opacity-40"
                            >
                              <CopySimple aria-hidden="true" size={16} />
                            </button>
                          )}
                        </div>
                      );
                    })}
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
              <div className="flex items-center justify-between gap-4 px-6 py-4">
                <h2 id="dashboard-library-heading" className="font-serif text-xl font-bold">
                  {t('dashboard.tailoredResume')}
                </h2>
                <button
                  type="button"
                  className={buttonClass({ variant: 'warning', size: 'sm' })}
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
