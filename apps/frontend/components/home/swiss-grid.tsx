'use client';

import React, { useEffect, useState } from 'react';
import Image from 'next/image';
import Link from 'next/link';
import {
  ArrowRight,
  Bell,
  FilePlus,
  Gear,
  House,
  ListNumbers,
  PencilSimpleLine,
  SquaresFour,
  UserCircle,
} from '@phosphor-icons/react';
import { CommunityLinks } from '@/components/common/community-links';
import { CvkaWordmark } from '@/components/common/cvka-wordmark';
import { buttonClass } from '@/components/ui/button';
import { PageFrame } from '@/components/ui/page-frame';
import { useTranslations } from '@/lib/i18n';
import { cn } from '@/lib/utils';
import { listApplications } from '@/lib/api/tracker';

type SwissGridProps = {
  /** Page-level alerts, shown above the dashboard content. */
  banner?: React.ReactNode;
  children: React.ReactNode;
  masterResumeId?: string | null;
  masterResumeTitle?: string | null;
  masterResumeStatus?: string;
  onCreateResume?: () => void;
};

export const SwissGrid = ({
  banner,
  children,
  masterResumeId,
  masterResumeTitle,
  masterResumeStatus,
  onCreateResume,
}: SwissGridProps) => {
  const { t } = useTranslations();
  const [applicationCount, setApplicationCount] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    void listApplications()
      .then(({ columns }) => {
        if (active) {
          setApplicationCount(
            Object.values(columns).reduce((total, applications) => total + applications.length, 0)
          );
        }
      })
      .catch(() => {
        if (active) setApplicationCount(null);
      });
    return () => {
      active = false;
    };
  }, []);

  const navItems = [
    { href: '/dashboard', label: t('nav.dashboard'), Icon: House, current: true },
    { href: '/tailor', label: t('nav.tailor'), Icon: PencilSimpleLine },
    { href: '/tracker', label: t('nav.applicationTracker'), Icon: SquaresFour },
    { href: '/queue', label: t('nav.queue'), Icon: ListNumbers },
    { href: '/settings', label: t('nav.settings'), Icon: Gear },
  ];

  return (
    <PageFrame height="screen" width="wide" className="md:flex-row">
      <aside className="z-30 flex shrink-0 flex-col border-b border-ink bg-canvas md:w-64 md:border-r md:border-b-0">
        <Link href="/dashboard" className="flex items-center gap-3 border-b border-ink p-4">
          <Image src="/logo.svg" alt="221 Studio" width={42} height={20} className="h-5 w-auto" />
          <CvkaWordmark />
        </Link>

        <div className="relative flex items-center gap-3 border-b border-ink p-4 md:flex-col md:py-8 md:text-center">
          <UserCircle aria-hidden="true" className="size-12 shrink-0 text-primary md:size-16" />
          <div className="min-w-0 flex-1 md:flex-none">
            <p className="font-serif text-base font-bold">{t('dashboard.masterResume')}</p>
            <Link
              href={masterResumeId ? `/resumes/${masterResumeId}` : '/builder'}
              className="mt-1 block truncate text-sm text-steel underline-offset-4 hover:text-primary hover:underline"
            >
              {masterResumeTitle || t('dashboard.noResumes')}
            </Link>
            {masterResumeStatus && (
              <p className="mt-1 font-mono text-xs uppercase text-primary">{masterResumeStatus}</p>
            )}
          </div>
          <Link
            href="/builder"
            aria-label={t('dashboard.editResume')}
            title={t('dashboard.editResume')}
            className="flex size-9 shrink-0 items-center justify-center border border-ink text-primary hover:bg-primary hover:text-on-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary md:absolute md:right-4 md:top-4"
          >
            <PencilSimpleLine aria-hidden="true" size={18} />
          </Link>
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
                'flex shrink-0 items-center gap-3 border border-transparent px-3 py-3 font-mono text-xs uppercase transition-colors hover:border-ink hover:bg-panel-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary',
                current && 'border-ink bg-panel text-primary'
              )}
            >
              <Icon aria-hidden="true" size={18} />
              {label}
            </Link>
          ))}
        </nav>

        <div className="hidden border-t border-ink p-4 md:block">
          <CommunityLinks variant="strip" />
        </div>
      </aside>

      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <div className="flex-1 overflow-y-auto overflow-x-hidden">
          {banner && <div className="space-y-4 px-4 pt-4 md:px-8">{banner}</div>}
          <main className="mx-auto w-full max-w-7xl p-4 md:p-8">
            <header className="mb-8">
              <h1 className="font-serif text-3xl font-bold tracking-tight md:text-4xl">
                {t('dashboard.welcome')}!
              </h1>
              <p className="mt-2 text-base text-steel">{t('dashboard.subtitle')}</p>
            </header>

            <section
              aria-label={t('dashboard.selectModule')}
              className="mb-6 grid gap-4 lg:grid-cols-[1fr_1fr_1.55fr]"
            >
              <Link
                href="/tailor"
                className="group flex min-h-44 flex-col justify-between border border-ink bg-panel p-6 shadow-sw-nested transition-colors hover:bg-primary hover:text-on-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
              >
                <span className="flex size-11 items-center justify-center border border-primary text-primary group-hover:border-on-accent group-hover:text-on-accent">
                  <PencilSimpleLine aria-hidden="true" size={22} />
                </span>
                <span>
                  <span className="block font-serif text-lg font-bold">
                    {t('dashboard.tailorResume')}
                  </span>
                  <span className="mt-1 block text-sm text-steel group-hover:text-on-accent">
                    {t('tailor.subtitle')}
                  </span>
                </span>
              </Link>

              <Link
                href="/tracker"
                className="group flex min-h-44 flex-col justify-between border border-ink bg-panel p-6 shadow-sw-nested transition-colors hover:bg-primary hover:text-on-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
              >
                <span className="flex size-11 items-center justify-center border border-primary text-primary group-hover:border-on-accent group-hover:text-on-accent">
                  <SquaresFour aria-hidden="true" size={22} />
                </span>
                <span>
                  <span className="block font-serif text-lg font-bold">
                    {t('nav.applicationTracker')}
                  </span>
                  <span className="mt-1 block text-sm text-steel group-hover:text-on-accent">
                    {t('tracker.subtitle')}
                  </span>
                </span>
              </Link>

              <section className="flex min-h-44 flex-col justify-between gap-4 border border-primary bg-primary p-6 text-on-accent shadow-sw-nested sm:flex-row sm:items-center">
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
                      className:
                        'mt-4 border-primary bg-canvas text-primary shadow-none transition-none hover:translate-x-0 hover:translate-y-0 hover:bg-canvas hover:text-primary hover:shadow-none active:translate-x-0 active:translate-y-0 active:shadow-none focus-visible:ring-primary',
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

            <section
              aria-label={t('dashboard.myResumes')}
              className="mb-6 grid gap-4 lg:grid-cols-[1.25fr_1fr]"
            >
              <article className="flex min-h-64 flex-col border border-ink bg-panel p-6 shadow-sw-nested md:p-6">
                <h2 className="font-serif text-xl font-bold">{t('dashboard.myResumes')}</h2>
                <div className="flex flex-1 flex-col items-center justify-center py-6 text-center">
                  {masterResumeId ? (
                    <>
                      <FilePlus aria-hidden="true" className="mb-4 size-12 text-primary" />
                      <Link
                        href={`/resumes/${masterResumeId}`}
                        className="font-serif text-lg font-bold underline-offset-4 hover:text-primary hover:underline"
                      >
                        {masterResumeTitle || t('dashboard.masterResume')}
                      </Link>
                      {masterResumeStatus && (
                        <p className="mt-2 font-mono text-xs uppercase text-steel">
                          {masterResumeStatus}
                        </p>
                      )}
                    </>
                  ) : (
                    <>
                      <FilePlus aria-hidden="true" className="mb-4 size-12 text-primary" />
                      <p className="font-serif text-lg font-bold">{t('dashboard.noResumes')}</p>
                      <p className="mt-2 max-w-md text-sm text-steel">
                        {t('dashboard.noResumesDescription')}
                      </p>
                    </>
                  )}
                  {masterResumeId ? (
                    <Link
                      href={`/resumes/${masterResumeId}`}
                      className={buttonClass({ variant: 'default', size: 'sm', className: 'mt-6' })}
                    >
                      {t('dashboard.viewResume')}
                      <ArrowRight aria-hidden="true" />
                    </Link>
                  ) : (
                    <button
                      type="button"
                      className={buttonClass({ variant: 'default', size: 'sm', className: 'mt-6' })}
                      onClick={onCreateResume}
                    >
                      {t('dashboard.createNew')}
                      <ArrowRight aria-hidden="true" />
                    </button>
                  )}
                </div>
              </article>

              <article className="flex min-h-64 flex-col border border-ink bg-panel p-6 shadow-sw-nested md:p-6">
                <div className="flex items-center justify-between gap-3">
                  <h2 className="font-serif text-xl font-bold">{t('nav.applicationTracker')}</h2>
                  <Link
                    href="/tracker"
                    aria-label={t('nav.applicationTracker')}
                    className="text-primary hover:text-ink"
                  >
                    <ArrowRight aria-hidden="true" size={20} />
                  </Link>
                </div>
                <div className="flex flex-1 flex-col items-center justify-center py-6 text-center">
                  <Bell aria-hidden="true" className="mb-4 size-12 text-primary" />
                  {applicationCount === null ? (
                    <p className="font-serif text-lg font-bold">{t('tracker.subtitle')}</p>
                  ) : applicationCount === 0 ? (
                    <p className="font-serif text-lg font-bold">{t('tracker.empty.title')}</p>
                  ) : (
                    <>
                      <p className="font-serif text-3xl font-bold tabular-nums">
                        {applicationCount}
                      </p>
                      <p className="mt-1 font-serif text-lg font-bold">{t('tracker.title')}</p>
                    </>
                  )}
                  <p className="mt-2 max-w-sm text-sm text-steel">
                    {applicationCount === 0
                      ? t('tracker.empty.description')
                      : t('tracker.subtitle')}
                  </p>
                  <Link
                    href="/tracker"
                    className={buttonClass({ variant: 'outline', size: 'sm', className: 'mt-6' })}
                  >
                    {t('nav.applicationTracker')}
                    <ArrowRight aria-hidden="true" />
                  </Link>
                </div>
              </article>
            </section>

            <section
              id="resume-library"
              aria-labelledby="dashboard-library-heading"
              className="border border-ink bg-canvas"
            >
              <div className="flex items-center justify-between gap-4 border-b border-ink px-6 py-4">
                <h2 id="dashboard-library-heading" className="font-serif text-xl font-bold">
                  {t('dashboard.myResumes')}
                </h2>
                <Link
                  href="/resume-wizard"
                  className={buttonClass({ variant: 'warning', size: 'sm' })}
                >
                  <FilePlus aria-hidden="true" />
                  {t('dashboard.createNew')}
                </Link>
              </div>
              <h3 className="sr-only">{t('dashboard.modulesHeading')}</h3>
              <div className="@container">
                <div className="grid grid-cols-1 gap-px bg-ink sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
                  {children}
                </div>
              </div>
            </section>
          </main>
        </div>

        <footer className="z-30 flex shrink-0 flex-wrap items-center justify-between gap-3 border-t border-ink bg-canvas p-3 font-mono text-xs">
          <CommunityLinks variant="strip" />
          <div className="flex flex-wrap gap-2">
            <Link href="/queue" className={buttonClass({ variant: 'outline', size: 'sm' })}>
              <ListNumbers aria-hidden="true" />
              {t('nav.queue')}
            </Link>
            <Link href="/tracker" className={buttonClass({ variant: 'outline', size: 'sm' })}>
              <SquaresFour aria-hidden="true" />
              {t('nav.applicationTracker')}
            </Link>
            <Link href="/settings" className={buttonClass({ variant: 'warning', size: 'sm' })}>
              <Gear aria-hidden="true" />
              {t('nav.settings')}
            </Link>
          </div>
        </footer>
      </div>
    </PageFrame>
  );
};
