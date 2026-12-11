'use client';

import React, { useId, useState } from 'react';
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
  DialogClose,
} from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { SegmentedControl } from '@/components/ui/segmented-control';
import { Plus } from '@phosphor-icons/react';
import type { SectionType } from '@/components/dashboard/resume-component';
import { useTranslations } from '@/lib/i18n';

type SelectableSectionType = Exclude<SectionType, 'personalInfo'>;
type PresetGroup = 'basic' | 'additional';

interface SectionPreset {
  id: string;
  group: PresetGroup;
  type: SelectableSectionType;
  labelKey?: string;
}

const SECTION_PRESETS: SectionPreset[] = [
  {
    id: 'default:personalInfo',
    group: 'basic',
    type: 'text',
    labelKey: 'resume.sections.personalInfo',
  },
  { id: 'default:summary', group: 'basic', type: 'text', labelKey: 'resume.sections.summary' },
  {
    id: 'default:workExperience',
    group: 'basic',
    type: 'itemList',
    labelKey: 'resume.sections.experience',
  },
  {
    id: 'default:education',
    group: 'basic',
    type: 'itemList',
    labelKey: 'resume.sections.education',
  },
  {
    id: 'default:personalProjects',
    group: 'basic',
    type: 'itemList',
    labelKey: 'resume.sections.projects',
  },
  {
    id: 'default:additional',
    group: 'basic',
    type: 'stringList',
    labelKey: 'resume.sections.skills',
  },
  { id: 'languages', group: 'basic', type: 'stringList' },
  { id: 'courses', group: 'additional', type: 'itemList' },
  { id: 'certificates', group: 'additional', type: 'itemList' },
  { id: 'projects', group: 'additional', type: 'itemList' },
  { id: 'achievements', group: 'additional', type: 'stringList' },
  { id: 'internships', group: 'additional', type: 'itemList' },
  { id: 'volunteering', group: 'additional', type: 'itemList' },
  { id: 'publications', group: 'additional', type: 'itemList' },
  { id: 'conferences', group: 'additional', type: 'itemList' },
  { id: 'awards', group: 'additional', type: 'stringList' },
  { id: 'studentActivities', group: 'additional', type: 'itemList' },
  { id: 'organizations', group: 'additional', type: 'stringList' },
  { id: 'references', group: 'additional', type: 'itemList' },
  { id: 'interests', group: 'additional', type: 'stringList' },
  { id: 'availability', group: 'additional', type: 'text' },
];

interface AddSectionDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onAdd: (displayName: string, sectionType: SelectableSectionType, presetId?: string) => void;
  existingSectionKeys: string[];
}

export const AddSectionDialog: React.FC<AddSectionDialogProps> = ({
  open,
  onOpenChange,
  onAdd,
  existingSectionKeys,
}) => {
  const { t } = useTranslations();
  const [displayName, setDisplayName] = useState('');
  const [sectionType, setSectionType] = useState<SelectableSectionType>('text');
  const fieldId = useId();

  const handleSubmit = () => {
    if (!displayName.trim()) return;
    onAdd(displayName.trim(), sectionType);
    setDisplayName('');
    setSectionType('text');
    onOpenChange(false);
  };

  const sectionTypes: { type: SelectableSectionType; label: string; description: string }[] = [
    {
      type: 'text',
      label: t('builder.customSections.sectionTypes.textBlockLabel'),
      description: t('builder.customSections.sectionTypes.textBlockDescription'),
    },
    {
      type: 'itemList',
      label: t('builder.customSections.sectionTypes.itemListLabel'),
      description: t('builder.customSections.sectionTypes.itemListDescription'),
    },
    {
      type: 'stringList',
      label: t('builder.customSections.sectionTypes.stringListLabel'),
      description: t('builder.customSections.sectionTypes.stringListDescription'),
    },
  ];

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="md">
        <DialogHeader>
          <DialogTitle>{t('builder.customSections.dialogTitle')}</DialogTitle>
          <DialogDescription className="font-mono text-xs text-ink-soft">
            {t('builder.customSections.dialogDescription')}
          </DialogDescription>
        </DialogHeader>

        <DialogBody className="max-h-[70vh] space-y-6 overflow-y-auto">
          <section className="space-y-3">
            <h3 className="font-mono text-xs font-bold uppercase tracking-wider text-ink-soft">
              {t('builder.customSections.catalog.basic')}
            </h3>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {SECTION_PRESETS.filter((preset) => preset.group === 'basic').map((preset) => (
                <PresetButton
                  key={preset.id}
                  preset={preset}
                  existing={
                    existingSectionKeys.includes(sectionKey(preset)) ||
                    (preset.id.endsWith(':personalProjects') &&
                      existingSectionKeys.includes('personalProjects'))
                  }
                  onAdd={onAdd}
                />
              ))}
            </div>
          </section>

          <section className="space-y-3">
            <h3 className="font-mono text-xs font-bold uppercase tracking-wider text-ink-soft">
              {t('builder.customSections.catalog.additional')}
            </h3>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {SECTION_PRESETS.filter((preset) => preset.group === 'additional').map((preset) => (
                <PresetButton
                  key={preset.id}
                  preset={preset}
                  existing={
                    existingSectionKeys.includes(sectionKey(preset)) ||
                    (preset.id === 'projects' && existingSectionKeys.includes('personalProjects'))
                  }
                  onAdd={onAdd}
                />
              ))}
            </div>
          </section>

          <details className="group border-t border-line pt-4">
            <summary className="cursor-pointer font-mono text-xs font-bold uppercase tracking-wider text-ink-soft">
              {t('builder.customSections.catalog.custom')}
            </summary>
            <div className="mt-4 space-y-5">
              <div className="space-y-2">
                <Label htmlFor={`${fieldId}-name`} className="block">
                  {t('builder.customSections.sectionNameLabel')}
                </Label>
                <Input
                  id={`${fieldId}-name`}
                  value={displayName}
                  onChange={(event) => setDisplayName(event.target.value)}
                  placeholder={t('builder.customSections.sectionNamePlaceholder')}
                />
              </div>
              <div className="space-y-3">
                <Label id={`${fieldId}-type`} className="block">
                  {t('builder.customSections.sectionTypeLabel')}
                </Label>
                <SegmentedControl
                  variant="outline"
                  aria-labelledby={`${fieldId}-type`}
                  className="grid grid-cols-1 gap-2"
                  value={sectionType}
                  onChange={setSectionType}
                  items={sectionTypes.map((item) => ({
                    value: item.type,
                    label: (
                      <span className="flex flex-col items-start gap-1 text-left normal-case tracking-normal">
                        <span className="font-sans text-sm font-medium">{item.label}</span>
                        <span className="font-mono text-xs text-ink-soft">{item.description}</span>
                      </span>
                    ),
                  }))}
                />
              </div>
              <Button onClick={handleSubmit} disabled={!displayName.trim()}>
                <Plus aria-hidden="true" />
                {t('builder.customSections.catalog.addCustom')}
              </Button>
            </div>
          </details>
        </DialogBody>

        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">{t('common.cancel')}</Button>
          </DialogClose>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );

  function PresetButton({
    preset,
    existing,
    onAdd: add,
  }: {
    preset: SectionPreset;
    existing: boolean;
    onAdd: AddSectionDialogProps['onAdd'];
  }) {
    return (
      <Button
        type="button"
        variant="outline"
        size="sm"
        className="h-auto min-h-11 w-full min-w-0 justify-between gap-2 overflow-hidden py-2 text-left"
        disabled={existing}
        onClick={() =>
          add(
            t(preset.labelKey ?? `builder.customSections.catalog.sections.${preset.id}`),
            preset.type,
            preset.id
          )
        }
      >
        <span className="min-w-0 flex-1 whitespace-normal break-words">
          {t(preset.labelKey ?? `builder.customSections.catalog.sections.${preset.id}`)}
        </span>
        {existing ? (
          <span className="text-xs">{t('builder.customSections.catalog.added')}</span>
        ) : (
          <Plus aria-hidden="true" className="shrink-0" />
        )}
      </Button>
    );
  }
};

function sectionKey(preset: SectionPreset): string {
  return preset.id.startsWith('default:')
    ? preset.id.slice('default:'.length)
    : `preset:${preset.id}`;
}

interface AddSectionButtonProps {
  onAdd: AddSectionDialogProps['onAdd'];
  existingSectionKeys: string[];
  mobileCreate?: boolean;
}

export const AddSectionButton: React.FC<AddSectionButtonProps> = ({
  onAdd,
  existingSectionKeys,
  mobileCreate = false,
}) => {
  const { t } = useTranslations();
  const [open, setOpen] = useState(false);

  return (
    <>
      <Button
        data-manual-add-section={mobileCreate ? 'true' : undefined}
        variant="outline"
        onClick={() => setOpen(true)}
        className="w-full border-2 py-6"
      >
        <Plus aria-hidden="true" className="size-5" />
        {t('builder.customSections.addCustomSectionButton')}
      </Button>
      <AddSectionDialog
        open={open}
        onOpenChange={setOpen}
        onAdd={onAdd}
        existingSectionKeys={existingSectionKeys}
      />
    </>
  );
};
