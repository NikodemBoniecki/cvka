'use client';

import React from 'react';
import { CalendarBlank, CaretDown, Globe, LinkSimple, Plus, Trash } from '@phosphor-icons/react';
import { Github, Instagram, Linkedin, Twitter, Youtube } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { PersonalInfo } from '@/components/dashboard/resume-component';
import { useTranslations } from '@/lib/i18n';
import { SectionCollapseToggle } from '../section-collapse-toggle';

type OptionalField = Exclude<
  keyof PersonalInfo,
  'name' | 'title' | 'email' | 'phone' | 'location' | 'customFields'
>;

const QUICK_FIELDS: OptionalField[] = ['linkedin', 'website', 'dateOfBirth'];
const FIELD_GROUPS: { key: string; fields: OptionalField[] }[] = [
  { key: 'professional', fields: ['github', 'gitlab'] },
  { key: 'creative', fields: ['behance', 'dribbble', 'instagram', 'tiktok', 'youtube', 'x'] },
  { key: 'science', fields: ['orcid', 'googleScholar', 'researchGate'] },
  { key: 'contact', fields: ['whatsapp', 'telegram'] },
];

const FIELD_ICONS: Partial<Record<OptionalField, React.ReactNode>> = {
  linkedin: <Linkedin aria-hidden="true" className="size-3.5" />,
  github: <Github aria-hidden="true" className="size-3.5" />,
  instagram: <Instagram aria-hidden="true" className="size-3.5" />,
  youtube: <Youtube aria-hidden="true" className="size-3.5" />,
  x: <Twitter aria-hidden="true" className="size-3.5" />,
  website: <Globe aria-hidden="true" className="size-3.5" />,
  dateOfBirth: <CalendarBlank aria-hidden="true" className="size-3.5" />,
};

interface PersonalInfoFormProps {
  data: PersonalInfo;
  onChange: (data: PersonalInfo) => void;
}

export const PersonalInfoForm: React.FC<PersonalInfoFormProps> = ({ data, onChange }) => {
  const { t } = useTranslations();
  const [isCollapsed, setIsCollapsed] = React.useState(false);
  const customFields = data.customFields ?? [];

  const handleChange = (field: keyof PersonalInfo, value: string) => {
    onChange({ ...data, [field]: value });
  };

  const addField = (field: OptionalField) => {
    onChange({ ...data, [field]: '' });
  };

  const removeField = (field: OptionalField) => {
    const next = { ...data };
    delete next[field];
    onChange(next);
  };

  const addCustomField = () => {
    onChange({
      ...data,
      customFields: [...customFields, { id: crypto.randomUUID(), label: '', value: '' }],
    });
  };

  const updateCustomField = (id: string, key: 'label' | 'value', value: string) => {
    onChange({
      ...data,
      customFields: customFields.map((field) =>
        field.id === id ? { ...field, [key]: value } : field
      ),
    });
  };

  const removeCustomField = (id: string) => {
    onChange({ ...data, customFields: customFields.filter((field) => field.id !== id) });
  };

  const fieldLabel = (field: OptionalField) => t(`builder.personalInfoForm.fields.${field}`);
  const isAdded = (field: OptionalField) => Object.hasOwn(data, field) && data[field] != null;

  const addButton = (field: OptionalField) => (
    <button
      key={field}
      type="button"
      onClick={(event) => {
        addField(field);
        const details = event.currentTarget.closest('details');
        if (details) details.open = false;
      }}
      className="inline-flex min-h-9 items-center gap-2 border border-line bg-white px-3 text-sm text-ink hover:bg-paper-muted"
    >
      {FIELD_ICONS[field] ?? <LinkSimple aria-hidden="true" className="size-3.5" />}
      <span>{fieldLabel(field)}</span>
      <Plus aria-hidden="true" className="size-3.5" />
    </button>
  );

  const renderOptionalField = (field: OptionalField) => {
    if (!isAdded(field)) return null;
    const inputId = `personal-info-${field}`;
    return (
      <div key={field} className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <Label htmlFor={inputId} className="inline-flex items-center gap-2">
            {FIELD_ICONS[field] ?? <LinkSimple aria-hidden="true" className="size-3.5" />}
            {fieldLabel(field)}
          </Label>
          <button
            type="button"
            onClick={() => removeField(field)}
            aria-label={t('builder.personalInfoForm.removeField', { field: fieldLabel(field) })}
            className="inline-flex size-8 items-center justify-center text-steel hover:text-ink"
          >
            <Trash aria-hidden="true" className="size-4" />
          </button>
        </div>
        <Input
          id={inputId}
          type="text"
          inputMode={field === 'dateOfBirth' ? 'text' : 'url'}
          value={data[field] ?? ''}
          onChange={(event) => handleChange(field, event.target.value)}
          placeholder={
            field === 'dateOfBirth'
              ? t('builder.personalInfoForm.placeholders.dateOfBirth')
              : fieldLabel(field)
          }
        />
      </div>
    );
  };

  return (
    <div className="ml-4 space-y-4 border border-line bg-white p-6 shadow-sw-nested">
      <div className="mb-4 flex items-center justify-between border-b border-line pb-2">
        <h3 className="font-serif text-xl font-bold">{t('builder.personalInfo')}</h3>
        <SectionCollapseToggle
          isCollapsed={isCollapsed}
          onToggle={() => setIsCollapsed((collapsed) => !collapsed)}
          controlsId="personal-info-form-content"
        />
      </div>
      <div id="personal-info-form-content" hidden={isCollapsed}>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {(
            [
              ['name', 'name', 'name'],
              ['title', 'title', 'organization-title'],
              ['email', 'email', 'email'],
              ['phone', 'phone', 'tel'],
              ['location', 'location', undefined],
            ] as const
          ).map(([field, labelKey, autoComplete]) => (
            <div key={field} className="space-y-2">
              <Label htmlFor={field}>
                {t(`resume.personalInfo.${labelKey}`)}
                {field === 'title' && (
                  <span className="ml-1 font-normal text-steel">({t('common.optional')})</span>
                )}
              </Label>
              <Input
                id={field}
                autoComplete={autoComplete}
                type={field === 'email' ? 'email' : field === 'phone' ? 'tel' : 'text'}
                value={data[field] ?? ''}
                onChange={(event) => handleChange(field, event.target.value)}
                placeholder={t(`builder.personalInfoForm.placeholders.${field}`)}
              />
            </div>
          ))}
          {([...QUICK_FIELDS, ...FIELD_GROUPS.flatMap((group) => group.fields)] as OptionalField[])
            .filter(isAdded)
            .map(renderOptionalField)}
          {customFields.map((field, index) => (
            <div key={field.id} className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <Label htmlFor={`custom-field-value-${field.id}`}>
                  {t('builder.personalInfoForm.customField')}
                </Label>
                <button
                  type="button"
                  onClick={() => removeCustomField(field.id)}
                  aria-label={t('builder.personalInfoForm.removeField', {
                    field: field.label || t('builder.personalInfoForm.customField'),
                  })}
                  className="inline-flex size-8 items-center justify-center text-steel hover:text-ink"
                >
                  <Trash aria-hidden="true" className="size-4" />
                </button>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <Input
                  aria-label={t('builder.personalInfoForm.customLabel')}
                  value={field.label}
                  onChange={(event) => updateCustomField(field.id, 'label', event.target.value)}
                  placeholder={t('builder.personalInfoForm.customLabel')}
                />
                <Input
                  id={`custom-field-value-${field.id}`}
                  aria-label={t('builder.personalInfoForm.customValue')}
                  value={field.value}
                  onChange={(event) => updateCustomField(field.id, 'value', event.target.value)}
                  placeholder={t('builder.personalInfoForm.customValue')}
                />
              </div>
              <span className="sr-only">{index + 1}</span>
            </div>
          ))}
        </div>

        <div
          className="mt-4 flex flex-wrap gap-2"
          aria-label={t('builder.personalInfoForm.addField')}
        >
          {QUICK_FIELDS.filter((field) => !isAdded(field)).map(addButton)}
          <button
            type="button"
            onClick={addCustomField}
            className="inline-flex min-h-9 items-center gap-2 border border-line bg-white px-3 text-sm text-ink hover:bg-paper-muted"
          >
            <Plus aria-hidden="true" className="size-3.5" />
            {t('builder.personalInfoForm.customField')}
          </button>
          <details className="group relative">
            <summary className="inline-flex min-h-9 cursor-pointer list-none items-center gap-2 border border-line bg-white px-3 text-sm text-ink hover:bg-paper-muted [&::-webkit-details-marker]:hidden">
              <Plus aria-hidden="true" className="size-3.5" />
              {t('builder.personalInfoForm.moreFields')}
              <CaretDown
                aria-hidden="true"
                className="size-3.5 transition-transform group-open:rotate-180"
              />
            </summary>
            <div className="absolute right-0 z-20 mt-2 max-h-80 w-72 space-y-3 overflow-y-auto border border-line bg-white p-3 shadow-sw-nested">
              {FIELD_GROUPS.map((group) => (
                <section key={group.key} className="space-y-1">
                  <h4 className="text-xs font-semibold uppercase tracking-wide text-steel">
                    {t(`builder.personalInfoForm.groups.${group.key}`)}
                  </h4>
                  <div className="flex flex-wrap gap-1.5">
                    {group.fields.filter((field) => !isAdded(field)).map(addButton)}
                    {group.fields.every(isAdded) && (
                      <span className="text-xs text-steel">
                        {t('builder.personalInfoForm.allAdded')}
                      </span>
                    )}
                  </div>
                </section>
              ))}
            </div>
          </details>
        </div>
      </div>
    </div>
  );
};
