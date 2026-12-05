'use client';

import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { useTranslations } from '@/lib/i18n';
import { UploadSimple, Robot } from '@phosphor-icons/react';

interface MasterResumeChoiceDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onChooseUpload: () => void;
  onChooseWizard: () => void;
}

export function MasterResumeChoiceDialog({
  open,
  onOpenChange,
  onChooseUpload,
  onChooseWizard,
}: MasterResumeChoiceDialogProps) {
  const { t } = useTranslations();

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="lg">
        <DialogHeader>
          <DialogTitle>{t('resumeWizard.entry.title')}</DialogTitle>
        </DialogHeader>

        <DialogBody className="grid gap-4 md:grid-cols-2">
          <section className="flex min-h-48 flex-col border border-line bg-white p-5 shadow-sw-nested">
            <div className="mb-4 flex h-12 w-12 items-center justify-center border-2 border-line bg-canvas">
              <UploadSimple className="h-6 w-6 text-ink" aria-hidden="true" />
            </div>
            <h3 className="font-serif text-xl font-bold leading-tight text-balance">
              {t('resumeWizard.entry.upload.title')}
            </h3>
            <Button
              type="button"
              variant="outline"
              className="mt-auto w-full"
              onClick={onChooseUpload}
            >
              {t('resumeWizard.entry.upload.action')}
            </Button>
          </section>

          <section className="flex min-h-48 flex-col border border-line bg-white p-5 shadow-sw-nested">
            <div className="mb-4 flex h-12 w-12 items-center justify-center border-2 border-line bg-primary text-on-accent">
              <Robot className="h-6 w-6" aria-hidden="true" />
            </div>
            <h3 className="font-serif text-xl font-bold leading-tight text-balance">
              {t('resumeWizard.entry.wizard.title')}
            </h3>
            <Button type="button" className="mt-auto w-full" onClick={onChooseWizard}>
              {t('resumeWizard.entry.wizard.action')}
            </Button>
          </section>
        </DialogBody>
      </DialogContent>
    </Dialog>
  );
}
