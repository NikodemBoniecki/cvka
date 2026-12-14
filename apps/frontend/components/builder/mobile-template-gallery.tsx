'use client';

import Image from 'next/image';
import { memo, useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { Check, EnvelopeSimple, LinkSimple, MapPin, Phone } from '@phosphor-icons/react';
import { useTranslations } from '@/lib/i18n';
import {
  A4_COLLECTION_TEMPLATES,
  BODY_FONT_MAP,
  DEFAULT_TEMPLATE_SETTINGS,
  FONT_SIZE_MAP,
  HEADER_FONT_MAP,
  HEADER_SCALE_MAP,
  isTwoColumnTemplate,
  LINE_HEIGHT_MAP,
  SECTION_HEADER_SCALE_MAP,
  TEMPLATE_OPTIONS,
  TEMPLATE_PHOTO_LAYOUTS,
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
  desktop?: boolean;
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

const SAMPLE_PREVIEW_SETTINGS = DEFAULT_TEMPLATE_SETTINGS;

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

const ResumePageMock = memo(function ResumePageMock({
  template,
  settings,
}: {
  template: TemplateType;
  settings: TemplateSettings;
}) {
  const { t } = useTranslations();
  const accent = templateAccent(settings, template);
  const twoColumns = isTwoColumnTemplate(template);
  const photo = settings.photo?.dataUrl || '/manual-cv-preview-avatar.png';
  const photoLayout = TEMPLATE_PHOTO_LAYOUTS[template];
  const showPhoto = photoLayout.placement !== 'hidden';
  const pageWidthMm = settings.pageSize === 'LETTER' ? 215.9 : 210;
  const sectionGap = (settings.spacing.section / 3) * 4 * (settings.compactMode ? 0.6 : 1);
  const itemGap = (settings.spacing.item / 3) * 3 * (settings.compactMode ? 0.6 : 1);
  const baseFontScale =
    Number.parseFloat(FONT_SIZE_MAP[settings.fontSize.base]) / Number.parseFloat(FONT_SIZE_MAP[3]);
  const headerScale = HEADER_SCALE_MAP[settings.fontSize.headerScale] / HEADER_SCALE_MAP[3];
  const sectionHeaderScale =
    SECTION_HEADER_SCALE_MAP[settings.fontSize.headerScale] / SECTION_HEADER_SCALE_MAP[3];

  const renderPhoto = (location: 'header' | 'sidebar') => (
    <div
      className={`relative shrink-0 overflow-hidden bg-[#e6e2de] ${
        photoLayout.mask === 'circle'
          ? 'rounded-full'
          : photoLayout.mask === 'rounded'
            ? 'rounded-sm'
            : ''
      } ${location === 'header' ? 'self-start' : 'mb-[var(--mock-item-gap)] w-full'}`}
      style={{
        width: location === 'header' ? `${(photoLayout.width / 595) * 100}%` : undefined,
        aspectRatio: `${photoLayout.width} / ${photoLayout.height}`,
      }}
    >
      <Image
        src={photo}
        alt=""
        fill
        sizes="(max-width: 767px) 25vw, 100px"
        unoptimized
        draggable={false}
        className="object-cover"
      />
    </div>
  );

  return (
    <div
      data-mobile-resume-page="true"
      className="relative flex aspect-[210/297] w-full flex-col overflow-hidden bg-resume-page text-black"
      style={
        {
          aspectRatio: settings.pageSize === 'LETTER' ? '215.9 / 279.4' : '210 / 297',
          '--mock-accent': accent,
          '--mock-base-scale': baseFontScale,
          '--mock-header-scale': headerScale,
          '--mock-section-header-scale': sectionHeaderScale,
          '--mock-line-height': settings.compactMode
            ? LINE_HEIGHT_MAP[settings.spacing.lineHeight] * 0.92
            : LINE_HEIGHT_MAP[settings.spacing.lineHeight],
          '--mock-section-gap': `${sectionGap}%`,
          '--mock-item-gap': `${itemGap}%`,
          fontFamily: BODY_FONT_MAP[settings.fontSize.bodyFont],
          padding: `${(settings.margins.top / pageWidthMm) * 100}% ${(settings.margins.right / pageWidthMm) * 100}% ${(settings.margins.bottom / pageWidthMm) * 100}% ${(settings.margins.left / pageWidthMm) * 100}%`,
        } as CSSProperties
      }
      aria-hidden="true"
    >
      <header className="flex min-h-[15%] items-start justify-between gap-[4%] border-b border-[#d8d8d8] pb-[3%]">
        {showPhoto && photoLayout.placement === 'header' && photoLayout.position === 'left'
          ? renderPhoto('header')
          : null}
        <div className="min-w-0 flex-1">
          <div
            className="truncate text-[calc(clamp(8px,2.7vw,15px)*var(--mock-base-scale)*var(--mock-header-scale))] font-bold leading-tight text-black"
            style={{ fontFamily: HEADER_FONT_MAP[settings.fontSize.headerFont] }}
          >
            Anna Kowalska
          </div>
          <div className="mt-1 truncate text-[calc(clamp(4px,1.35vw,7px)*var(--mock-base-scale))] uppercase tracking-[0.12em] text-black">
            Specjalistka ds. komunikacji
          </div>
          <div className="mt-[4%] space-y-0.5 text-[calc(clamp(3px,1.2vw,6px)*var(--mock-base-scale))] text-black">
            <div className="flex items-center gap-1">
              {settings.showContactIcons && <EnvelopeSimple aria-hidden="true" size={6} />}
              <span>anna.kowalska@example.com</span>
              {settings.showContactIcons && <Phone aria-hidden="true" size={6} />}
              <span>+48 500 600 700</span>
            </div>
            <div className="flex items-center gap-1">
              {settings.showContactIcons && <MapPin aria-hidden="true" size={6} />}
              <span>Warszawa</span>
              {settings.showContactIcons && <LinkSimple aria-hidden="true" size={6} />}
              <span>portfolio.example</span>
            </div>
          </div>
        </div>
        {showPhoto && photoLayout.placement === 'header' && photoLayout.position !== 'left'
          ? renderPhoto('header')
          : null}
      </header>

      <MockSection title={t('resume.sections.summary')} accent={accent} settings={settings}>
        <p className="text-[calc(clamp(3px,1.25vw,6px)*var(--mock-base-scale))] leading-[var(--mock-line-height)] text-black">
          Specjalistka komunikacji z doświadczeniem w prowadzeniu projektów, tworzeniu treści i
          współpracy z zespołami. Łączę dbałość o szczegóły z praktycznym podejściem do realizacji
          celów.
        </p>
      </MockSection>

      <div className={`mt-[4%] flex min-h-0 flex-1 gap-[5%] ${twoColumns ? '' : 'flex-col'}`}>
        <div className={twoColumns ? 'w-[67%]' : 'w-full'}>
          <MockSection title={t('resume.sections.experience')} accent={accent} settings={settings}>
            <MockEntry title="Specjalistka ds. komunikacji" detail="Studio Wizerunku · 2022–2025" />
            <MockEntry title="Asystentka marketingu" detail="North Media · 2020–2022" />
          </MockSection>
          <MockSection title={t('resume.sections.education')} accent={accent} settings={settings}>
            <MockEntry title="Komunikacja społeczna" detail="Uniwersytet Warszawski · 2017–2020" />
          </MockSection>
          {!twoColumns && (
            <MockSection title={t('resume.sections.projects')} accent={accent} settings={settings}>
              <MockEntry title="Kampania edukacyjna" detail="Planowanie treści i analiza wyników" />
            </MockSection>
          )}
        </div>

        <aside
          className={twoColumns ? 'min-w-0 flex-1 border-l border-[#dddddd] pl-[4%]' : 'w-full'}
        >
          {showPhoto && photoLayout.placement === 'sidebar' ? renderPhoto('sidebar') : null}
          <MockSection title={t('resume.sections.skillsOnly')} accent={accent} settings={settings}>
            <MockBullets items={['Planowanie komunikacji', 'Social media', 'Analiza danych']} />
          </MockSection>
          <MockSection title={t('resume.sections.languages')} accent={accent} settings={settings}>
            <MockBullets items={['Polski · ojczysty', 'Angielski · B2']} />
          </MockSection>
          {twoColumns && (
            <MockSection title={t('resume.sections.projects')} accent={accent} settings={settings}>
              <MockBullets items={['Kampania edukacyjna', 'Newsletter marki']} />
            </MockSection>
          )}
        </aside>
      </div>
    </div>
  );
});

function MockSection({
  title,
  accent,
  settings,
  children,
}: {
  title: string;
  accent: string;
  settings: TemplateSettings;
  children: ReactNode;
}) {
  return (
    <section className="mb-[var(--mock-section-gap)] min-w-0">
      <h3
        className="mb-[2%] border-b pb-[1%] text-[calc(clamp(4px,1.5vw,7px)*var(--mock-base-scale)*var(--mock-section-header-scale))] font-bold uppercase tracking-[0.04em] text-black"
        style={{
          borderBottomColor: accent,
          fontFamily: HEADER_FONT_MAP[settings.fontSize.headerFont],
        }}
      >
        {title}
      </h3>
      {children}
    </section>
  );
}

function MockEntry({ title, detail }: { title: string; detail: string }) {
  return (
    <div className="mb-[var(--mock-item-gap)] text-[calc(clamp(3px,1.2vw,6px)*var(--mock-base-scale))] leading-[var(--mock-line-height)]">
      <div className="font-bold">{title}</div>
      <div className="mt-[1%] text-black">{detail}</div>
      <div className="mt-[2%] h-[2px] w-full bg-[#dddddd]" />
      <div className="mt-[1%] h-[2px] w-[82%] bg-[#e7e7e7]" />
    </div>
  );
}

function MockBullets({ items }: { items: string[] }) {
  return (
    <ul className="space-y-[var(--mock-item-gap)] text-[calc(clamp(3px,1.1vw,5px)*var(--mock-base-scale))] leading-[var(--mock-line-height)] text-black">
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
  desktop = false,
}: MobileTemplateGalleryProps) {
  const { t } = useTranslations();
  const carouselDrag = useRef<{
    pointerId: number;
    startX: number;
    startScrollLeft: number;
  } | null>(null);
  const carouselRef = useRef<HTMLDivElement>(null);
  const draggedCarousel = useRef(false);
  const [isDraggingCarousel, setIsDraggingCarousel] = useState(false);
  const supportsThemes = A4_COLLECTION_TEMPLATES.has(settings.template);
  const selectedTemplate = settings.template;
  const selectedTheme = settings.theme ?? 'default';
  const sampleSettings = desktop ? SAMPLE_PREVIEW_SETTINGS : settings;

  useEffect(() => {
    const carousel = carouselRef.current;
    if (!carousel) return;

    const handleWheel = (event: WheelEvent) => {
      const maxScrollLeft = carousel.scrollWidth - carousel.clientWidth;
      if (Math.abs(event.deltaY) <= Math.abs(event.deltaX) || maxScrollLeft <= 0) return;

      const atStart = carousel.scrollLeft <= 0;
      const atEnd = carousel.scrollLeft >= maxScrollLeft - 1;
      if ((event.deltaY < 0 && atStart) || (event.deltaY > 0 && atEnd)) return;

      event.preventDefault();
      carousel.scrollBy({ left: event.deltaY, behavior: 'auto' });
    };

    carousel.addEventListener('wheel', handleWheel, { passive: false });
    return () => carousel.removeEventListener('wheel', handleWheel);
  }, []);

  return (
    <section
      data-mobile-template-gallery="true"
      className={
        desktop
          ? 'space-y-6 bg-canvas px-6 py-6 text-ink'
          : 'space-y-7 bg-canvas px-4 py-5 text-ink md:hidden'
      }
    >
      <div>
        <h2 className="mb-4 font-serif text-xl font-bold">{t('builder.mobileManual.template')}</h2>
        <div
          ref={carouselRef}
          className={`flex snap-x snap-mandatory gap-3 overflow-x-auto overscroll-x-contain pb-2 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden ${
            desktop
              ? `cursor-grab px-1 active:cursor-grabbing ${isDraggingCarousel ? 'select-none snap-none' : ''}`
              : '-mx-4 px-4'
          }`}
          aria-label={t('builder.mobileManual.templateGallery')}
          onPointerDown={(event) => {
            if (event.pointerType !== 'mouse' || event.button !== 0) return;
            carouselDrag.current = {
              pointerId: event.pointerId,
              startX: event.clientX,
              startScrollLeft: event.currentTarget.scrollLeft,
            };
            draggedCarousel.current = false;
            const card = (event.target as HTMLElement).closest<HTMLButtonElement>(
              '[data-template-card]'
            );
            (card ?? event.currentTarget).setPointerCapture(event.pointerId);
          }}
          onPointerMove={(event) => {
            const drag = carouselDrag.current;
            if (!drag || drag.pointerId !== event.pointerId) return;
            const distance = event.clientX - drag.startX;
            if (Math.abs(distance) > 4) {
              draggedCarousel.current = true;
              setIsDraggingCarousel(true);
            }
            if (draggedCarousel.current) {
              event.currentTarget.scrollLeft = drag.startScrollLeft - distance;
              event.preventDefault();
            }
          }}
          onPointerUp={(event) => {
            if (carouselDrag.current?.pointerId !== event.pointerId) return;
            const carousel = event.currentTarget;
            carouselDrag.current = null;
            setIsDraggingCarousel(false);
            if (draggedCarousel.current) {
              const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
              const carouselBounds = carousel.getBoundingClientRect();
              const nearestTarget = [
                ...carousel.querySelectorAll<HTMLButtonElement>(':scope > button'),
              ]
                .map((card) => {
                  const cardBounds = card.getBoundingClientRect();
                  return (
                    carousel.scrollLeft +
                    cardBounds.left -
                    carouselBounds.left -
                    (carousel.clientWidth - card.clientWidth) / 2
                  );
                })
                .reduce<number | null>(
                  (nearest, target) =>
                    nearest === null ||
                    Math.abs(target - carousel.scrollLeft) < Math.abs(nearest - carousel.scrollLeft)
                      ? target
                      : nearest,
                  null
                );
              if (nearestTarget !== null) {
                carousel.scrollTo({
                  left: Math.max(
                    0,
                    Math.min(nearestTarget, carousel.scrollWidth - carousel.clientWidth)
                  ),
                  behavior: reducedMotion ? 'auto' : 'smooth',
                });
              }
              window.setTimeout(() => {
                draggedCarousel.current = false;
              }, 0);
            }
          }}
          onPointerCancel={() => {
            carouselDrag.current = null;
            setIsDraggingCarousel(false);
            draggedCarousel.current = false;
          }}
          onClickCapture={(event) => {
            if (!draggedCarousel.current) return;
            event.preventDefault();
            event.stopPropagation();
            draggedCarousel.current = false;
          }}
        >
          {TEMPLATE_OPTIONS.map((template) => {
            const selected = template.id === selectedTemplate;
            return (
              <button
                key={template.id}
                data-template-card="true"
                type="button"
                aria-pressed={selected}
                aria-label={template.name}
                onClick={() => onTemplateChange(template.id)}
                className={`relative ${
                  desktop
                    ? 'w-[min(300px,48%)] min-w-[220px]'
                    : 'w-[calc(100vw-2rem)] max-w-[430px]'
                } shrink-0 snap-center overflow-hidden border-2 bg-paper text-left shadow-sw-nested transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${
                  selected ? 'border-primary' : 'border-line'
                }`}
              >
                <ResumePageMock template={template.id} settings={sampleSettings} />
                <span className="inline-flex w-full items-center justify-center gap-2 border-t border-line bg-panel px-3 py-2 text-center text-xs font-semibold text-ink">
                  {selected && <Check aria-hidden="true" size={14} weight="bold" />}
                  {template.name}
                </span>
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
