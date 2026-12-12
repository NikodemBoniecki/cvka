'use client';

import Link from 'next/link';
import { PageFrame } from '@/components/ui/page-frame';
import { PageHeader } from '@/components/ui/page-header';
import { buttonClass } from '@/components/ui/button';
import { useTranslations } from '@/lib/i18n';

export default function Page() {
  const { t } = useTranslations();

  return (
    <PageFrame width="narrow">
      <PageHeader>
        <PageHeader.Title>{t('resumeWizard.entry.wizard.title')}</PageHeader.Title>
      </PageHeader>
      <section className="mx-auto w-full max-w-3xl space-y-6 p-6 sm:p-8">
        <p className="text-lg text-ink-soft">{t('resumeWizard.entry.wizard.inProgress')}</p>
        <Link href="/dashboard" className={buttonClass({ variant: 'secondary' })}>
          {t('nav.backToDashboard')}
        </Link>
      </section>
    </PageFrame>
  );
}
