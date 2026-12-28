'use client';

import Image from 'next/image';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import {
  CaretDown,
  Briefcase,
  FileText,
  GlobeHemisphereWest,
  House,
  ListNumbers,
  PencilSimpleLine,
  SignOut,
  Moon,
  Sun,
  UserCircle,
} from '@phosphor-icons/react';
import { useEffect, useRef, useState, type MouseEvent } from 'react';
import { CvkaWordmark } from '@/components/common/cvka-wordmark';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { apiFetch } from '@/lib/api/client';
import { fetchResume } from '@/lib/api/resume';
import { useLanguage } from '@/lib/context/language-context';
import { useTranslations } from '@/lib/i18n';
import { clearAttachmentDraft } from '@/lib/utils/attachment-draft-storage';
import { getResumeDraftStorageKey, safeStorage } from '@/lib/utils/resume-draft-storage';
import type { Locale } from '@/i18n/config';
import styles from './app-navigation.module.css';

type AccountProfile = {
  display_name?: string;
  email?: string;
  profile_picture_url?: string;
  profile_photo_data_url?: string;
};

const LOCAL_PROFILE_PHOTO_KEY = 'cvka.profilePhoto';
const LANGUAGE_CODES: Record<Locale, string> = {
  pl: 'PL',
  en: 'EN',
  es: 'ES',
  zh: 'ZH',
  ja: 'JA',
  pt: 'PT',
  fr: 'FR',
  ko: 'KO',
};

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

export function AppNavigation() {
  const pathname = usePathname();
  const router = useRouter();
  const { t } = useTranslations();
  const { uiLanguage, setUiLanguage, supportedLanguages, languageNames } = useLanguage();
  const [account, setAccount] = useState<AccountProfile | null>(null);
  const [masterResumeId, setMasterResumeId] = useState<string | null>(null);
  const [masterResumeName, setMasterResumeName] = useState('');
  const [profileOpen, setProfileOpen] = useState(false);
  const [pendingExitHref, setPendingExitHref] = useState<string | null>(null);
  const [languageOpen, setLanguageOpen] = useState(false);
  const [themeOpen, setThemeOpen] = useState(false);
  const [theme, setTheme] = useState<'dark' | 'light'>('dark');
  const [themeReady, setThemeReady] = useState(false);
  const profileRef = useRef<HTMLDivElement>(null);
  const languageRef = useRef<HTMLDivElement>(null);
  const themeRef = useRef<HTMLDivElement>(null);
  const photoInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let active = true;
    void apiFetch('/auth/me', { cache: 'no-store' }, 15_000)
      .then(async (response) => {
        if (response.ok && active) {
          const current = (await response.json()) as AccountProfile;
          setAccount(current);
          const photo = current.profile_photo_data_url ?? '';
          if (photo) localStorage.setItem(LOCAL_PROFILE_PHOTO_KEY, photo);
          else localStorage.removeItem(LOCAL_PROFILE_PHOTO_KEY);
        }
      })
      .catch(() => {
        if (!active) return;
        const photo = localStorage.getItem(LOCAL_PROFILE_PHOTO_KEY) ?? '';
        if (photo) setAccount({ profile_photo_data_url: photo });
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const syncMasterResume = () => {
      try {
        setMasterResumeId(localStorage.getItem('master_resume_id'));
      } catch {
        setMasterResumeId(null);
      }
    };
    syncMasterResume();
    window.addEventListener('storage', syncMasterResume);
    window.addEventListener('focus', syncMasterResume);
    return () => {
      window.removeEventListener('storage', syncMasterResume);
      window.removeEventListener('focus', syncMasterResume);
    };
  }, []);

  useEffect(() => {
    const accountName = account?.display_name?.trim();
    const nameIsEmail =
      accountName &&
      account?.email &&
      accountName.toLocaleLowerCase() === account.email.toLocaleLowerCase();
    if (!masterResumeId || (accountName && !nameIsEmail)) {
      setMasterResumeName('');
      return;
    }

    let active = true;
    void fetchResume(masterResumeId)
      .then((resume) => {
        if (active) setMasterResumeName(resume.processed_resume?.personalInfo?.name?.trim() ?? '');
      })
      .catch(() => {
        if (active) setMasterResumeName('');
      });
    return () => {
      active = false;
    };
  }, [account?.display_name, account?.email, masterResumeId]);

  useEffect(() => {
    try {
      const savedTheme = localStorage.getItem('cvka.theme');
      const initialTheme = savedTheme === 'light' ? 'light' : 'dark';
      setTheme(initialTheme);
    } catch {
      setTheme('dark');
    }
    setThemeReady(true);
  }, []);

  useEffect(() => {
    if (!themeReady) return;
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem('cvka.theme', theme);
    } catch {
      // The selected theme still applies for this session when storage is unavailable.
    }
  }, [theme, themeReady]);

  useEffect(() => {
    if (!profileOpen && !languageOpen && !themeOpen) return;
    const closeOnOutsideClick = (event: PointerEvent) => {
      if (event.target instanceof Node) {
        if (!profileRef.current?.contains(event.target)) setProfileOpen(false);
        if (!languageRef.current?.contains(event.target)) setLanguageOpen(false);
        if (!themeRef.current?.contains(event.target)) setThemeOpen(false);
      }
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setProfileOpen(false);
        setLanguageOpen(false);
        setThemeOpen(false);
      }
    };
    document.addEventListener('pointerdown', closeOnOutsideClick);
    document.addEventListener('keydown', closeOnEscape);
    return () => {
      document.removeEventListener('pointerdown', closeOnOutsideClick);
      document.removeEventListener('keydown', closeOnEscape);
    };
  }, [profileOpen, languageOpen, themeOpen]);

  if (pathname === '/' || pathname === '/login') return null;

  const desktopItems = [
    { href: '/dashboard', label: t('nav.dashboard') },
    { href: '/tailor', label: t('nav.tailor') },
    { href: '/offers', label: t('nav.offers') },
    { href: '/queue', label: t('nav.queue') },
    { href: '/settings', label: t('nav.settings') },
  ];
  const mobileItems = [
    {
      href: '/dashboard',
      label: t('nav.mobileDashboard'),
      Icon: House,
      active: pathname === '/dashboard',
    },
    {
      href: masterResumeId ? `/resumes/${encodeURIComponent(masterResumeId)}` : '/dashboard',
      label: t('nav.mobileMyCv'),
      Icon: FileText,
      active: pathname.startsWith('/resumes/'),
    },
    { href: '/tailor', label: t('nav.mobileTailor'), Icon: PencilSimpleLine },
    { href: '/offers', label: t('nav.mobileOffers'), Icon: Briefcase },
    { href: '/queue', label: t('nav.mobileQueue'), Icon: ListNumbers },
    { href: '/settings', label: t('nav.mobileSettings'), Icon: UserCircle },
  ];
  const isActive = (href: string) => {
    if (href === '/dashboard') return pathname === href || pathname.startsWith('/resumes/');
    if (href === '/resume-wizard') {
      return pathname === href || pathname.startsWith('/builder');
    }
    return pathname === href;
  };
  const photo = account?.profile_photo_data_url || account?.profile_picture_url;
  const selectTheme = (nextTheme: 'dark' | 'light') => {
    setTheme(nextTheme);
    setThemeOpen(false);
  };
  const accountName = account?.display_name?.trim();
  const accountNameIsEmail =
    accountName &&
    account?.email &&
    accountName.toLocaleLowerCase() === account.email.toLocaleLowerCase();
  const displayName =
    (accountName && !accountNameIsEmail ? accountName : '') ||
    masterResumeName ||
    account?.email ||
    t('dashboard.profileNamePlaceholder');
  const isManualCreateMode = () => {
    if (typeof window === 'undefined') return false;
    const searchParams = new URLSearchParams(window.location.search);
    return (
      window.location.pathname === '/builder' &&
      searchParams.get('mode') === 'create' &&
      !searchParams.get('id')
    );
  };

  const isResumeEditMode = () => {
    if (typeof window === 'undefined' || window.location.pathname !== '/builder') return false;
    const searchParams = new URLSearchParams(window.location.search);
    return Boolean(searchParams.get('id'));
  };

  const handleNavigation = (event: MouseEvent<HTMLAnchorElement>, href: string) => {
    const isBuilderWorkflow = isManualCreateMode() || isResumeEditMode();
    if (!isBuilderWorkflow || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }
    event.preventDefault();
    setProfileOpen(false);
    setPendingExitHref(href);
  };

  const signOut = async () => {
    await apiFetch('/auth/logout', { method: 'POST' }, 15_000);
    router.replace('/');
  };

  const confirmExit = () => {
    const destination = pendingExitHref;
    setPendingExitHref(null);
    if (isManualCreateMode()) {
      safeStorage.remove(getResumeDraftStorageKey('__manual_create__'));
      clearAttachmentDraft('__manual_create__');
    }
    if (destination === '/') {
      void signOut();
      return;
    }
    if (destination) router.push(destination);
  };

  const updateProfilePhoto = async (file?: File) => {
    if (!file) return;
    try {
      const photoDataUrl = await prepareProfilePhoto(file);
      setAccount((current) => ({ ...current, profile_photo_data_url: photoDataUrl }));
      localStorage.setItem(LOCAL_PROFILE_PHOTO_KEY, photoDataUrl);
      const response = await apiFetch(
        '/auth/me/photo',
        {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ photo_data_url: photoDataUrl }),
        },
        15_000
      );
      if (response.ok) localStorage.removeItem(LOCAL_PROFILE_PHOTO_KEY);
    } catch (error) {
      console.error('Could not save profile photo:', error);
    } finally {
      if (photoInputRef.current) photoInputRef.current.value = '';
    }
  };

  return (
    <>
      <header className={styles.header}>
        <Link
          href="/dashboard"
          className={styles.brand}
          aria-label="CVKA — panel główny"
          onClick={(event) => handleNavigation(event, '/dashboard')}
        >
          <Image src="/logo.svg" alt="221 Studio" width={68} height={32} className="h-8 w-auto" />
          <CvkaWordmark className="brand-wordmark size-8" />
        </Link>

        <div className={styles.languagePicker} ref={languageRef}>
          <button
            type="button"
            className={styles.language}
            aria-haspopup="listbox"
            aria-expanded={languageOpen}
            aria-label={t('settings.uiLanguage')}
            onClick={() => setLanguageOpen((open) => !open)}
          >
            <GlobeHemisphereWest aria-hidden="true" size={17} />
            <span>{languageNames[uiLanguage]}</span>
            <CaretDown aria-hidden="true" size={14} />
          </button>
          {languageOpen && (
            <div
              className={styles.languageOptions}
              role="listbox"
              aria-label={t('settings.uiLanguage')}
            >
              {supportedLanguages.map((language) => (
                <button
                  key={language}
                  type="button"
                  role="option"
                  aria-selected={uiLanguage === language}
                  className={styles.languageOption}
                  onClick={() => {
                    setUiLanguage(language as Locale);
                    setLanguageOpen(false);
                  }}
                >
                  <span aria-hidden="true" className={styles.languageCode}>
                    {LANGUAGE_CODES[language]}
                  </span>
                  <span>{languageNames[language]}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className={styles.themePicker} ref={themeRef}>
          <button
            type="button"
            className={styles.theme}
            aria-haspopup="listbox"
            aria-expanded={themeOpen}
            aria-label={t('nav.theme')}
            onClick={() => setThemeOpen((open) => !open)}
          >
            {theme === 'dark' ? (
              <Moon aria-hidden="true" size={17} />
            ) : (
              <Sun aria-hidden="true" size={17} />
            )}
            <span>{t('nav.theme')}</span>
            <CaretDown aria-hidden="true" size={14} />
          </button>
          {themeOpen && (
            <div className={styles.themeOptions} role="listbox" aria-label={t('nav.theme')}>
              {(['light', 'dark'] as const).map((option) => {
                const Icon = option === 'light' ? Sun : Moon;
                return (
                  <button
                    key={option}
                    type="button"
                    role="option"
                    aria-selected={theme === option}
                    className={styles.themeOption}
                    onClick={() => selectTheme(option)}
                  >
                    <Icon aria-hidden="true" size={17} />
                    {t(option === 'light' ? 'nav.lightTheme' : 'nav.darkTheme')}
                  </button>
                );
              })}
            </div>
          )}
        </div>

        <nav className={styles.links} aria-label={t('nav.dashboard')}>
          {desktopItems.map(({ href, label }) => (
            <Link
              key={href}
              href={href}
              onClick={(event) => handleNavigation(event, href)}
              aria-current={isActive(href) ? 'page' : undefined}
              className={`${styles.link}${isActive(href) ? ` ${styles.selected}` : ''}`}
            >
              {label}
            </Link>
          ))}
        </nav>

        <div className={styles.profile} ref={profileRef}>
          <button
            type="button"
            className={styles.profileButton}
            aria-expanded={profileOpen}
            aria-haspopup="menu"
            aria-label={displayName}
            onClick={() => setProfileOpen((open) => !open)}
          >
            {photo ? (
              <Image
                src={photo}
                alt=""
                width={36}
                height={36}
                unoptimized
                referrerPolicy="no-referrer"
                className="size-9 rounded-full object-cover"
              />
            ) : (
              <UserCircle aria-hidden="true" size={36} />
            )}
            <span className={styles.profileName}>{displayName}</span>
            <CaretDown aria-hidden="true" size={14} className="hidden md:block" />
          </button>
          {profileOpen && (
            <div className={styles.profileMenu} role="menu">
              {account?.email && <p className={styles.menuLabel}>{account.email}</p>}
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
                role="menuitem"
                className={styles.menuButton}
                onClick={() => photoInputRef.current?.click()}
              >
                {t('dashboard.profilePhoto.upload')}
              </button>
              <Link
                href="/settings"
                role="menuitem"
                className={styles.menuButton}
                onClick={(event) => handleNavigation(event, '/settings')}
              >
                {t('nav.settings')}
              </Link>
              <button
                type="button"
                role="menuitem"
                className={styles.menuButton}
                onClick={() => {
                  setProfileOpen(false);
                  if (isManualCreateMode() || isResumeEditMode()) setPendingExitHref('/');
                  else void signOut();
                }}
              >
                <span className="inline-flex items-center gap-2">
                  <SignOut aria-hidden="true" size={16} />
                  {t('nav.signOut')}
                </span>
              </button>
            </div>
          )}
        </div>
      </header>

      <nav className={styles.bottomBar} aria-label={t('nav.dashboard')}>
        {mobileItems.map(({ href, label, Icon, active }) => (
          <Link
            key={label}
            href={href}
            onClick={(event) => handleNavigation(event, href)}
            aria-current={(active ?? isActive(href)) ? 'page' : undefined}
            className={`${styles.bottomLink}${(active ?? isActive(href)) ? ` ${styles.bottomSelected}` : ''}`}
          >
            <Icon aria-hidden="true" size={19} />
            <span>{label}</span>
          </Link>
        ))}
      </nav>
      <ConfirmDialog
        open={pendingExitHref !== null}
        onOpenChange={(open) => {
          if (!open) setPendingExitHref(null);
        }}
        title={t(isResumeEditMode() ? 'builder.leaveEditTitle' : 'builder.manualCreate.leaveTitle')}
        description={t('builder.manualCreate.leaveDescription')}
        confirmLabel={t('builder.manualCreate.leave')}
        cancelLabel={t('common.cancel')}
        cancelVariant="secondary"
        confirmVariant="danger"
        variant="danger"
        onConfirm={confirmExit}
      />
    </>
  );
}
