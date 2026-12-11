'use client';

import React, { useEffect, useRef, useState } from 'react';
import Image from 'next/image';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  ArrowRight,
  Camera,
  CopySimple,
  FilePlus,
  Gear,
  House,
  ListNumbers,
  PencilSimpleLine,
  SpinnerGap,
  UploadSimple,
  UserCircle,
  X,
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

const LOCAL_PROFILE_PHOTO_KEY = 'cvka.profilePhoto';

async function prepareProfilePhoto(file: File): Promise<string> {
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 10_000_000) {
    throw new Error('Unsupported profile photo');
  }
  const image = await createImageBitmap(file);
  const scale = Math.min(1, 256 / Math.max(image.width, image.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(image.width * scale));
  canvas.height = Math.max(1, Math.round(image.height * scale));
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Could not process profile photo');
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  image.close();
  const dataUrl = canvas.toDataURL('image/webp', 0.84);
  if (!dataUrl.startsWith('data:image/webp;base64,')) {
    throw new Error('WebP is not supported by this browser');
  }
  return dataUrl;
}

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
  const router = useRouter();
  const [accountEmail, setAccountEmail] = useState('');
  const [accountPhoto, setAccountPhoto] = useState('');
  const [customAccountPhoto, setCustomAccountPhoto] = useState(false);
  const photoInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let active = true;
    void apiFetch('/auth/me', { cache: 'no-store' }, 15_000)
      .then(async (response) => {
        if (response.ok && active) {
          const account = (await response.json()) as {
            email?: string;
            profile_picture_url?: string;
            profile_photo_data_url?: string;
          };
          setAccountEmail(account.email ?? '');
          const customPhoto = account.profile_photo_data_url ?? '';
          setAccountPhoto(customPhoto || account.profile_picture_url || '');
          setCustomAccountPhoto(Boolean(customPhoto));
          if (customPhoto) localStorage.setItem(LOCAL_PROFILE_PHOTO_KEY, customPhoto);
          else localStorage.removeItem(LOCAL_PROFILE_PHOTO_KEY);
        } else if (active) {
          setAccountPhoto(localStorage.getItem(LOCAL_PROFILE_PHOTO_KEY) ?? '');
          setCustomAccountPhoto(Boolean(localStorage.getItem(LOCAL_PROFILE_PHOTO_KEY)));
        }
      })
      .catch(() => {
        if (active) {
          setAccountPhoto(localStorage.getItem(LOCAL_PROFILE_PHOTO_KEY) ?? '');
          setCustomAccountPhoto(Boolean(localStorage.getItem(LOCAL_PROFILE_PHOTO_KEY)));
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const updateProfilePhoto = async (file?: File) => {
    if (!file) return;
    try {
      const photoDataUrl = await prepareProfilePhoto(file);
      setAccountPhoto(photoDataUrl);
      setCustomAccountPhoto(true);
      localStorage.setItem(LOCAL_PROFILE_PHOTO_KEY, photoDataUrl);
      const response = await apiFetch('/auth/me/photo', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ photo_data_url: photoDataUrl }),
      });
      if (response.ok) localStorage.removeItem(LOCAL_PROFILE_PHOTO_KEY);
    } catch (error) {
      console.error('Could not save profile photo:', error);
    } finally {
      if (photoInputRef.current) photoInputRef.current.value = '';
    }
  };

  const removeProfilePhoto = async () => {
    setCustomAccountPhoto(false);
    localStorage.removeItem(LOCAL_PROFILE_PHOTO_KEY);
    try {
      const response = await apiFetch('/auth/me/photo', { method: 'DELETE' }, 15_000);
      if (response.ok) {
        const account = (await response.json()) as { profile_picture_url?: string };
        setAccountPhoto(account.profile_picture_url ?? '');
      } else {
        setAccountPhoto('');
      }
    } catch {
      setAccountPhoto('');
    }
  };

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
        <Link
          href="/dashboard"
          className="hidden items-center gap-3 border-b border-line p-4 md:flex"
        >
          <Image src="/logo.svg" alt="221 Studio" width={42} height={20} className="h-5 w-auto" />
          <CvkaWordmark />
        </Link>

        <div className="relative flex items-center gap-3 border-b border-line p-4 md:flex-col md:py-8 md:text-center">
          <div className="relative shrink-0">
            <input
              ref={photoInputRef}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              className="sr-only"
              onChange={(event) => void updateProfilePhoto(event.target.files?.[0])}
              aria-label={t('dashboard.profilePhoto.upload')}
            />
            <button
              type="button"
              onClick={() => photoInputRef.current?.click()}
              className="group relative block rounded-full focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
              aria-label={t('dashboard.profilePhoto.upload')}
              title={t('dashboard.profilePhoto.upload')}
            >
              {accountPhoto ? (
                <Image
                  src={accountPhoto}
                  alt=""
                  width={64}
                  height={64}
                  unoptimized
                  referrerPolicy="no-referrer"
                  className="size-12 rounded-full border border-line object-cover md:size-16"
                />
              ) : (
                <UserCircle aria-hidden="true" className="size-12 text-primary md:size-16" />
              )}
              <span className="absolute bottom-0 right-0 grid size-5 place-items-center rounded-full bg-primary text-on-accent">
                <Camera aria-hidden="true" size={12} />
              </span>
            </button>
            {customAccountPhoto && (
              <button
                type="button"
                onClick={() => void removeProfilePhoto()}
                className="absolute -right-2 -top-2 grid size-5 place-items-center rounded-full border border-line bg-paper text-ink hover:bg-panel-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
                aria-label={t('dashboard.profilePhoto.remove')}
                title={t('dashboard.profilePhoto.remove')}
              >
                <X aria-hidden="true" size={12} />
              </button>
            )}
          </div>
          <div className="min-w-0 flex-1 md:flex-none">
            <p className="truncate font-serif text-base font-bold max-sm:text-[19px]">
              {masterResumeData?.personalInfo?.name || t('dashboard.profileNamePlaceholder')}
            </p>
            {accountEmail && (
              <p className="truncate font-mono text-xs text-steel md:hidden">{accountEmail}</p>
            )}
          </div>
          {accountEmail && (
            <button
              type="button"
              onClick={() => void signOut()}
              className="shrink-0 text-right font-mono text-xs uppercase text-ink underline underline-offset-4 hover:text-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary md:hidden"
            >
              {t('nav.signOut')}
            </button>
          )}
        </div>

        <nav
          aria-label={t('nav.dashboard')}
          className="grid grid-cols-2 gap-1 p-3 md:flex md:flex-1 md:flex-col"
        >
          {navItems.map(({ href, label, Icon, current }) => (
            <Link
              key={href}
              href={href}
              aria-current={current ? 'page' : undefined}
              className={cn(
                'flex min-w-0 items-center gap-3 rounded-none border border-transparent px-3 py-3 font-mono text-xs transition-colors hover:bg-panel-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary md:shrink-0 max-sm:text-[15px]',
                current && 'bg-panel text-primary'
              )}
            >
              <Icon aria-hidden="true" size={18} className="shrink-0 max-sm:size-[22px]" />
              {label}
            </Link>
          ))}
        </nav>

        {accountEmail && (
          <div className="hidden border-t border-line p-4 md:block">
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
            <header className="mb-8 flex items-start justify-between gap-4">
              <div>
                <h1 className="font-serif text-3xl font-bold tracking-tight md:text-4xl">
                  {t('dashboard.welcome')}!
                </h1>
                <p className="mt-2 text-base text-steel">{t('dashboard.subtitle')}</p>
              </div>
              <CvkaWordmark className="size-16 shrink-0 md:hidden" />
            </header>

            <section
              aria-label={t('dashboard.selectModule')}
              className="mb-6 grid gap-4 lg:grid-cols-[1.55fr_1fr]"
            >
              <section className="flex min-h-44 flex-col justify-between gap-4 rounded-none border border-primary bg-primary p-6 text-on-accent shadow-sw-nested sm:flex-row sm:items-center">
                <div>
                  <h2 className="max-w-sm font-serif text-2xl font-bold leading-tight">
                    {t('dashboard.masterResume')}
                  </h2>
                  <p className="mt-2 max-w-sm text-sm">{t('dashboard.initializeSequence')}</p>
                  <div className="mt-4 flex flex-wrap gap-3">
                    <button
                      type="button"
                      className={buttonClass({
                        variant: 'outline',
                        size: 'sm',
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
                        size: 'sm',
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
            </section>

            <section aria-label={t('dashboard.myResumes')} className="mb-6 grid gap-4">
              <article className="flex min-h-64 flex-col rounded-none border border-line bg-panel p-6 shadow-sw-nested md:p-6 max-sm:-mx-1 max-sm:p-2">
                <div className="flex flex-wrap items-center justify-between gap-3 md:block">
                  <h2 className="font-serif text-xl font-bold max-sm:text-3xl">
                    {t('dashboard.myResumes')}
                  </h2>
                  {masterResumeId && (
                    <Link
                      href={`/resumes/${masterResumeId}`}
                      className={buttonClass({
                        variant: 'default',
                        size: 'sm',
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
                <div className="grid flex-1 grid-cols-[minmax(0,3fr)_minmax(0,2fr)] gap-4 py-4 max-sm:grid-cols-1">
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
                          size: 'sm',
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
                    <div className="flex min-w-0 flex-col gap-2 max-sm:flex-row max-sm:justify-center max-sm:gap-2">
                      {Array.from({ length: 5 }, (_, index) => {
                        const option = masterResumeOptions[index];
                        const selected = option?.resumeId === masterResumeId;
                        return (
                          <div key={index} className="flex min-w-0 gap-1 max-sm:flex-none">
                            <button
                              type="button"
                              disabled={!option || switchingMasterId !== null || !onSelectMaster}
                              aria-pressed={selected}
                              aria-label={option ? `${index + 1}. ${option.title}` : `${index + 1}`}
                              title={option?.title}
                              onClick={() => option && onSelectMaster?.(option.resumeId)}
                              className={cn(
                                'flex min-h-9 min-w-0 flex-1 items-center gap-3 rounded-none border px-3 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:opacity-40 max-sm:size-10 max-sm:min-h-10 max-sm:min-w-10 max-sm:flex-none max-sm:justify-center max-sm:gap-0 max-sm:p-0',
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
                  className="whitespace-nowrap font-serif text-xl font-bold max-sm:text-3xl"
                >
                  {t('dashboard.tailoredResume')}
                </h2>
                <button
                  type="button"
                  className={buttonClass({
                    variant: 'warning',
                    size: 'sm',
                    className: 'max-sm:min-h-12 max-sm:w-fit max-sm:px-4 max-sm:text-sm',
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
