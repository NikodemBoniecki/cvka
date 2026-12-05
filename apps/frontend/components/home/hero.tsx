'use client';

import Image from 'next/image';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { BrandIcon } from '@/components/ui/brand-icon';
import { CvkaWordmark } from '@/components/common/cvka-wordmark';
import { buttonClass } from '@/components/ui/button';
import { apiFetch } from '@/lib/api/client';
import { useTranslations } from '@/lib/i18n';
import { cn } from '@/lib/utils';

type Providers = { auth_required: boolean; google: boolean; linkedin: boolean };

export default function Hero() {
  const { t } = useTranslations();
  const router = useRouter();
  const [providers, setProviders] = useState<Providers>({
    auth_required: true,
    google: false,
    linkedin: false,
  });
  const [ready, setReady] = useState(false);
  const [error, setError] = useState(false);

  useEffect(() => {
    let active = true;
    void Promise.all([
      apiFetch('/auth/providers', { cache: 'no-store' }, 15_000),
      apiFetch('/auth/me', { cache: 'no-store' }, 15_000),
    ])
      .then(async ([providerResponse, userResponse]) => {
        if (!active) return;
        if (userResponse.ok) {
          router.replace('/dashboard');
          return;
        }
        if (providerResponse.ok) {
          const providerConfig = (await providerResponse.json()) as Providers;
          if (!providerConfig.auth_required) {
            router.replace('/dashboard');
            return;
          }
          setProviders(providerConfig);
        }
        const params = new URLSearchParams(window.location.search);
        setError(params.has('auth_error'));
        setReady(true);
      })
      .catch(() => {
        if (active) {
          setError(true);
          setReady(true);
        }
      });
    return () => {
      active = false;
    };
  }, [router]);

  const startLogin = (provider: 'google' | 'linkedin') => {
    window.location.assign(`/api/v1/auth/${provider}/start`);
  };

  return (
    <section className="relative flex min-h-screen w-full items-center justify-center bg-canvas px-6 py-12">
      <div className="w-full max-w-md border border-ink bg-paper p-8 text-ink shadow-sw-lg md:p-12">
        <div className="mb-8 flex flex-col items-center text-center">
          <CvkaWordmark size="small" className="mb-6 size-16" />
          <div className="mb-3 flex items-center gap-1" role="img" aria-label="221Studio">
            <Image src="/logo.svg" alt="" width={42} height={20} className="h-5 w-auto" />
            <span className="font-sans text-sm font-semibold text-primary">Studio</span>
          </div>
          <h1 className="text-3xl font-bold uppercase tracking-tight md:text-4xl">
            {t('home.loginTitle')}
          </h1>
        </div>

        <div className="flex flex-col gap-4">
          <button
            type="button"
            onClick={() => startLogin('google')}
            disabled={!ready || !providers.google}
            className={cn(
              buttonClass({ variant: 'outline', size: 'lg' }),
              'w-full justify-center gap-3'
            )}
            aria-label={t('home.googleLogin')}
          >
            <BrandIcon name="google" className="size-5" />
            <span>{t('home.googleLogin')}</span>
          </button>
          <button
            type="button"
            onClick={() => startLogin('linkedin')}
            disabled={!ready || !providers.linkedin}
            className={cn(
              buttonClass({ variant: 'outline', size: 'lg' }),
              'w-full justify-center gap-3'
            )}
            aria-label={t('home.linkedinLogin')}
          >
            <BrandIcon name="linkedin" className="size-5" />
            <span>{t('home.linkedinLogin')}</span>
          </button>
        </div>

        {error && (
          <p
            role="alert"
            className="mt-6 border border-destructive p-3 text-center text-sm text-ink"
          >
            {t('home.loginError')}
          </p>
        )}
      </div>
    </section>
  );
}
