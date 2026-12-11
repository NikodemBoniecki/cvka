'use client';

import Image from 'next/image';
import type { CSSProperties, ReactNode } from 'react';
import { Check } from '@phosphor-icons/react';
import { useTranslations } from '@/lib/i18n';
import {
  A4_COLLECTION_TEMPLATES,
  isTwoColumnTemplate,
  TEMPLATE_OPTIONS,
  TEMPLATE_THEMES,
  TEMPLATE_THEME_COLORS,
  type AccentColor,
  type SpacingLevel,
  type TemplateSettings,
  type TemplateTheme,
  type TemplateType,
} from '@/lib/types/template-settings';

interface MobileTemplateGalleryProps {
  settings: TemplateSettings;
  onTemplateChange: (template: TemplateType) => void;
  onChange: (settings: TemplateSettings) => void;
}

const ACCENT_SWATCHES: Record<AccentColor, string> = {
  blue: '#DCEBFA',
  green: '#E1F0E6',
  orange: '#FCE8D8',
  red: '#F8E1E2',
};

const THEME_SWATCHES: Record<TemplateTheme, string> = {
  default: '#F2ECE3',
  navy: TEMPLATE_THEME_COLORS.navy.panel,
  sage: TEMPLATE_THEME_COLORS.sage.panel,
  charcoal: TEMPLATE_THEME_COLORS.charcoal.panel,
  blue: TEMPLATE_THEME_COLORS.blue.panel,
  ochre: TEMPLATE_THEME_COLORS.ochre.panel,
};

const FONT_SIZE_OPTIONS: { label: 'small' | 'medium' | 'large'; value: SpacingLevel }[] = [
  { label: 'small', value: 1 },
  { label: 'medium', value: 3 },
  { label: 'large', value: 5 },
];

const ACCENT_VALUES: AccentColor[] = ['blue', 'green', 'orange', 'red'];

function templateAccent(settings: TemplateSettings, template: TemplateType): string {
  if (A4_COLLECTION_TEMPLATES.has(template) && settings.theme && settings.theme !== 'default') {
    return TEMPLATE_THEME_COLORS[settings.theme].accent;
  }
  return {
    blue: '#1D4ED8',
    green: '#198754',
    orange: '#D97706',
    red: '#DC2626',
  }[settings.accentColor];
}

function ResumePageMock({
  template,
  settings,
  selected,
}: {
  template: TemplateType;
  settings: TemplateSettings;
  selected: boolean;
}) {
  const { t } = useTranslations();
  const accent = templateAccent(settings, template);
  const twoColumns = isTwoColumnTemplate(template);
  const photo = settings.photo?.dataUrl || '/manual-cv-preview-avatar.png';
  const showPhoto = selected && !settings.hidePhoto;

  return (
    <div
      className="relative flex aspect-[210/297] w-full flex-col overflow-hidden bg-white p-[5%] text-[#202020]"
      style={{ '--mock-accent': accent } as CSSProperties}
      aria-hidden="true"
    >
      <header className="flex min-h-[15%] items-start justify-between gap-[4%] border-b border-[#d8d8d8] pb-[3%]">
        <div className="min-w-0 flex-1">
          <div className="truncate text-[clamp(8px,2.7vw,15px)] font-bold leading-tight">
            Anna Kowalska
          </div>
          <div className="mt-1 truncate text-[clamp(4px,1.35vw,7px)] uppercase tracking-[0.12em] text-[#666]">
            Specjalistka ds. komunikacji
          </div>
          <div className="mt-[4%] space-y-0.5 text-[clamp(3px,1.2vw,6px)] text-[#555]">
            <div>anna.kowalska@example.com · +48 500 600 700</div>
            <div>Warszawa · portfolio.example</div>
          </div>
        </div>
        {showPhoto ? (
          <Image
            src={photo}
            alt=""
            width={128}
            height={128}
            unoptimized
            draggable={false}
            className="size-[19%] shrink-0 rounded-full object-cover"
          />
        ) : (
          <div className="size-[19%] shrink-0 bg-[#e6e2de]" />
        )}
      </header>

      <MockSection title={t('resume.sections.summary')} accent={accent}>
        <p className="text-[clamp(3px,1.25vw,6px)] leading-[1.45] text-[#454545]">
          Specjalistka komunikacji z doświadczeniem w prowadzeniu projektów, tworzeniu treści i
          współpracy z zespołami. Łączę dbałość o szczegóły z praktycznym podejściem do realizacji
          celów.
        </p>
      </MockSection>

      <div className={`mt-[4%] flex min-h-0 flex-1 gap-[5%] ${twoColumns ? '' : 'flex-col'}`}>
        <div className={twoColumns ? 'w-[67%]' : 'w-full'}>
          <MockSection title={t('resume.sections.experience')} accent={accent}>
            <MockEntry title="Specjalistka ds. komunikacji" detail="Studio Wizerunku · 2022–2025" />
            <MockEntry title="Asystentka marketingu" detail="North Media · 2020–2022" />
          </MockSection>
          <MockSection title={t('resume.sections.education')} accent={accent}>
            <MockEntry title="Komunikacja społeczna" detail="Uniwersytet Warszawski · 2017–2020" />
          </MockSection>
          {!twoColumns && (
            <MockSection title={t('resume.sections.projects')} accent={accent}>
              <MockEntry title="Kampania edukacyjna" detail="Planowanie treści i analiza wyników" />
            </MockSection>
          )}
        </div>

        <aside
          className={twoColumns ? 'min-w-0 flex-1 border-l border-[#dddddd] pl-[4%]' : 'w-full'}
        >
          <MockSection title={t('resume.sections.skillsOnly')} accent={accent}>
            <MockBullets items={['Planowanie komunikacji', 'Social media', 'Analiza danych']} />
          </MockSection>
          <MockSection title={t('resume.sections.languages')} accent={accent}>
            <MockBullets items={['Polski · ojczysty', 'Angielski · B2']} />
          </MockSection>
          {twoColumns && (
            <MockSection title={t('resume.sections.projects')} accent={accent}>
              <MockBullets items={['Kampania edukacyjna', 'Newsletter marki']} />
            </MockSection>
          )}
        </aside>
      </div>
    </div>
  );
}

function MockSection({
  title,
  accent,
  children,
}: {
  title: string;
  accent: string;
  children: ReactNode;
}) {
  return (
    <section className="mb-[4%] min-w-0">
      <h3
        className="mb-[2%] border-b border-[#dedede] pb-[1%] text-[clamp(4px,1.5vw,7px)] font-bold uppercase tracking-[0.04em]"
        style={{ color: accent }}
      >
        {title}
      </h3>
      {children}
    </section>
  );
}

function MockEntry({ title, detail }: { title: string; detail: string }) {
  return (
    <div className="mb-[3%] text-[clamp(3px,1.2vw,6px)] leading-[1.35]">
      <div className="font-bold">{title}</div>
      <div className="mt-[1%] text-[#666]">{detail}</div>
      <div className="mt-[2%] h-[2px] w-full bg-[#dddddd]" />
      <div className="mt-[1%] h-[2px] w-[82%] bg-[#e7e7e7]" />
    </div>
  );
}

function MockBullets({ items }: { items: string[] }) {
  return (
    <ul className="space-y-[3%] text-[clamp(3px,1.1vw,5px)] leading-[1.3] text-[#444]">
      {items.map((item) => (
        <li key={item} className="flex gap-[3%]">
          <span className="text-[var(--mock-accent)]">•</span>
          <span>{item}</span>
        </li>
      ))}
    </ul>
  );
}

export function MobileTemplateGallery({
  settings,
  onTemplateChange,
  onChange,
}: MobileTemplateGalleryProps) {
  const { t } = useTranslations();
  const supportsThemes = A4_COLLECTION_TEMPLATES.has(settings.template);
  const selectedTemplate = settings.template;
  const selectedTheme = settings.theme ?? 'default';

  return (
    <section
      data-mobile-template-gallery="true"
      className="space-y-7 bg-canvas px-4 py-5 text-ink md:hidden"
    >
      <div>
        <h2 className="mb-4 font-serif text-xl font-bold">{t('builder.mobileManual.template')}</h2>
        <div
          className="-mx-4 flex snap-x snap-mandatory gap-3 overflow-x-auto overscroll-x-contain px-4 pb-2 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
          aria-label={t('builder.mobileManual.templateGallery')}
        >
          {TEMPLATE_OPTIONS.map((template) => {
            const selected = template.id === selectedTemplate;
            return (
              <button
                key={template.id}
                type="button"
                aria-pressed={selected}
                aria-label={template.name}
                onClick={() => onTemplateChange(template.id)}
                className={`relative w-[calc(100vw-2rem)] max-w-[430px] shrink-0 snap-center overflow-hidden border-2 bg-paper text-left shadow-sw-nested transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${
                  selected ? 'border-primary' : 'border-line'
                }`}
              >
                <ResumePageMock template={template.id} settings={settings} selected={selected} />
                <span className="block border-t border-line bg-panel px-3 py-2 text-center text-xs font-semibold text-ink">
                  {template.name}
                </span>
                {selected && (
                  <span className="absolute right-3 top-3 inline-flex size-8 items-center justify-center rounded-full bg-primary text-on-accent shadow-sw-sm">
                    <Check aria-hidden="true" size={18} weight="bold" />
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>

      <div className="space-y-3">
        <h3 className="font-serif text-lg font-bold">{t('builder.mobileManual.color')}</h3>
        <div
          className="flex flex-wrap items-center gap-4"
          role="group"
          aria-label={t('builder.mobileManual.color')}
        >
          {supportsThemes
            ? TEMPLATE_THEMES.map((theme) => {
                const selected = selectedTheme === theme;
                return (
                  <button
                    key={theme}
                    type="button"
                    aria-label={t(`builder.mobileManual.colorNames.${theme}`)}
                    aria-pressed={selected}
                    onClick={() => onChange({ ...settings, theme })}
                    className={`inline-flex size-10 items-center justify-center rounded-full border border-steel/50 transition-shadow focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${
                      selected ? 'ring-2 ring-primary ring-offset-2 ring-offset-canvas' : ''
                    }`}
                    style={{ backgroundColor: THEME_SWATCHES[theme] }}
                  >
                    {selected && <Check aria-hidden="true" size={17} weight="bold" />}
                  </button>
                );
              })
            : ACCENT_VALUES.map((color) => {
                const selected = settings.accentColor === color;
                return (
                  <button
                    key={color}
                    type="button"
                    aria-label={t(`builder.formatting.accentColors.${color}`)}
                    aria-pressed={selected}
                    onClick={() => onChange({ ...settings, accentColor: color })}
                    className={`inline-flex size-10 items-center justify-center rounded-full border border-steel/50 transition-shadow focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${
                      selected ? 'ring-2 ring-primary ring-offset-2 ring-offset-canvas' : ''
                    }`}
                    style={{ backgroundColor: ACCENT_SWATCHES[color] }}
                  >
                    {selected && <Check aria-hidden="true" size={17} weight="bold" />}
                  </button>
                );
              })}
        </div>
      </div>

      <div className="space-y-3">
        <h3 className="font-serif text-lg font-bold">{t('builder.mobileManual.font')}</h3>
        <div
          className="grid grid-cols-3 gap-3"
          role="group"
          aria-label={t('builder.mobileManual.font')}
        >
          {FONT_SIZE_OPTIONS.map(({ label, value }) => {
            const selected = settings.fontSize.base === value;
            return (
              <button
                key={label}
                type="button"
                aria-pressed={selected}
                onClick={() =>
                  onChange({ ...settings, fontSize: { ...settings.fontSize, base: value } })
                }
                className={`min-h-12 border px-2 text-sm font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${
                  selected
                    ? 'border-primary bg-primary/10 text-ink'
                    : 'border-line bg-panel text-ink-soft hover:border-primary'
                }`}
              >
                {t(`builder.mobileManual.fontSizes.${label}`)}
              </button>
            );
          })}
        </div>
      </div>
    </section>
  );
}
