'use client';

import React, { useEffect, useId, useRef, useState } from 'react';
import Image from 'next/image';
import { Button } from '@/components/ui/button';
import { SegmentedControl } from '@/components/ui/segmented-control';
import { ToggleSwitch } from '@/components/ui/toggle-switch';
import { Label } from '@/components/ui/label';
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { ArrowCounterClockwise } from '@phosphor-icons/react';
import {
  type TemplateSettings,
  type TemplateType,
  type PageSize,
  type SpacingLevel,
  type HeaderFontFamily,
  type BodyFontFamily,
  type ResumePhotoSize,
  DEFAULT_TEMPLATE_SETTINGS,
  RESUME_PHOTO_DIMENSIONS,
  applyTemplatePreset,
  SECTION_SPACING_MAP,
  ITEM_SPACING_MAP,
  LINE_HEIGHT_MAP,
  FONT_SIZE_MAP,
  HEADER_SCALE_MAP,
  COMPACT_MULTIPLIER,
  COMPACT_LINE_HEIGHT_MULTIPLIER,
  TEMPLATE_OPTIONS,
  A4_COLLECTION_TEMPLATES,
  TEMPLATE_THEMES,
  TEMPLATE_THEME_COLORS,
  TEMPLATE_PHOTO_DEFAULTS,
  PAGE_SIZE_INFO,
} from '@/lib/types/template-settings';
import { TemplateThumbnail } from './template-selector';
import { MobileTemplateGallery } from './mobile-template-gallery';
import { useTranslations } from '@/lib/i18n';
import { DisclosureCaret } from '@/components/ui/disclosure-caret';

const MAX_PHOTO_INPUT_BYTES = 10_000_000;
const MAX_PHOTO_OUTPUT_BYTES = 350_000;
const MAX_PHOTO_DIMENSION = 900;

async function convertPhotoToWebp(file: File): Promise<Blob> {
  const bitmap = await createImageBitmap(file);
  try {
    const canvas = document.createElement('canvas');
    const context = canvas.getContext('2d');
    if (!context) throw new Error('Canvas is unavailable');

    let scale = Math.min(1, MAX_PHOTO_DIMENSION / Math.max(bitmap.width, bitmap.height));
    let quality = 0.9;

    for (let attempt = 0; attempt < 10; attempt += 1) {
      canvas.width = Math.max(1, Math.round(bitmap.width * scale));
      canvas.height = Math.max(1, Math.round(bitmap.height * scale));
      context.clearRect(0, 0, canvas.width, canvas.height);
      context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);

      const blob = await new Promise<Blob>((resolve, reject) => {
        canvas.toBlob(
          (result) => (result ? resolve(result) : reject(new Error('WebP conversion failed'))),
          'image/webp',
          quality
        );
      });
      if (blob.type !== 'image/webp') throw new Error('WebP is not supported');
      if (blob.size <= MAX_PHOTO_OUTPUT_BYTES) return blob;

      if (quality > 0.78) {
        quality = Math.max(0.76, quality - 0.04);
      } else {
        scale *= 0.88;
        quality = 0.86;
      }
    }

    throw new Error('Could not reduce the photo enough');
  } finally {
    bitmap.close();
  }
}

function blobToDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () =>
      typeof reader.result === 'string'
        ? resolve(reader.result)
        : reject(new Error('Invalid image'));
    reader.onerror = () => reject(reader.error ?? new Error('Image read failed'));
    reader.readAsDataURL(blob);
  });
}

interface FormattingControlsProps {
  settings: TemplateSettings;
  onChange: (settings: TemplateSettings) => void;
  pageCount?: number;
  isPageCountCalculating?: boolean;
  photoOnly?: boolean;
  hidePhotoOnMobile?: boolean;
  layoutControlsOnly?: boolean;
}

type LayoutDensity = 'compact' | 'standard' | 'spacious';

const DENSITY_PRESETS: Record<LayoutDensity, { margin: number; spacing: SpacingLevel }> = {
  compact: { margin: 11, spacing: 2 },
  standard: { margin: 15, spacing: 3 },
  spacious: { margin: 17, spacing: 4 },
};

export function createTemplateSelection(settings: TemplateSettings, template: TemplateType) {
  return {
    ...applyTemplatePreset(settings, template),
    backgroundTheme: 'plain' as const,
    theme: A4_COLLECTION_TEMPLATES.has(template) ? (settings.theme ?? 'default') : 'default',
    margins: DEFAULT_TEMPLATE_SETTINGS.margins,
    photo:
      settings.photo && TEMPLATE_PHOTO_DEFAULTS[template]
        ? { ...settings.photo, size: TEMPLATE_PHOTO_DEFAULTS[template] }
        : settings.photo,
    hidePhoto: template === 'ats-pure-minimal',
  };
}

/**
 * Formatting Controls Panel
 *
 * Provides user controls for adjusting resume layout:
 * - Template selection with visual thumbnails
 * - Page size (A4 / US Letter)
 * - Margins (top, bottom, left, right)
 * - Section/item spacing
 * - Line height
 * - Font sizes
 *
 * Swiss design: Square buttons, monospace labels, high contrast
 */
export const FormattingControls: React.FC<FormattingControlsProps> = ({
  settings,
  onChange,
  pageCount = 1,
  isPageCountCalculating = true,
  photoOnly = false,
  hidePhotoOnMobile = false,
  layoutControlsOnly = false,
}) => {
  const { t } = useTranslations();
  const [isExpanded, setIsExpanded] = useState(true);
  const [photoError, setPhotoError] = useState<string | null>(null);
  const [isPhotoProcessing, setIsPhotoProcessing] = useState(false);
  const [cropOpen, setCropOpen] = useState(false);
  const photoInputRef = useRef<HTMLInputElement>(null);
  const latestSettings = useRef(settings);
  const photoRequest = useRef<symbol | null>(null);
  React.useEffect(
    () => () => {
      photoRequest.current = null;
    },
    []
  );
  React.useEffect(() => {
    latestSettings.current = settings;
  }, [settings]);
  const contentId = useId();
  const compactMultiplier = settings.compactMode ? COMPACT_MULTIPLIER : 1;
  const sectionGapRem =
    Number.parseFloat(SECTION_SPACING_MAP[settings.spacing.section]) * compactMultiplier;
  const itemGapRem = Number.parseFloat(ITEM_SPACING_MAP[settings.spacing.item]) * compactMultiplier;
  const lineHeightValue = settings.compactMode
    ? LINE_HEIGHT_MAP[settings.spacing.lineHeight] * COMPACT_LINE_HEIGHT_MULTIPLIER
    : LINE_HEIGHT_MAP[settings.spacing.lineHeight];

  const formatRem = (value: number) =>
    `${value.toFixed(2).replace(/\.00$/, '').replace(/0$/, '')}rem`;

  const handleTemplateChange = (template: TemplateType) => {
    onChange(createTemplateSelection(settings, template));
  };

  const handlePageSizeChange = (pageSize: PageSize) => {
    onChange({ ...settings, pageSize });
  };

  const handleDensityChange = (density: LayoutDensity) => {
    const preset = DENSITY_PRESETS[density];
    onChange({
      ...settings,
      margins: {
        top: preset.margin,
        bottom: preset.margin,
        left: preset.margin,
        right: preset.margin,
      },
      spacing: {
        section: preset.spacing,
        item: preset.spacing,
        lineHeight: density === 'spacious' ? 4 : 3,
      },
      compactMode: false,
    });
  };

  const handleFitToOnePage = () => {
    if (pageCount <= 1 || isPageCountCalculating) return;
    if (
      settings.margins.top <= 11 &&
      settings.margins.bottom <= 11 &&
      settings.margins.left <= 11 &&
      settings.margins.right <= 11 &&
      settings.spacing.section <= 2 &&
      settings.spacing.item <= 2
    ) {
      onChange({
        ...settings,
        margins: { top: 10, bottom: 10, left: 10, right: 10 },
        spacing: { section: 1, item: 1, lineHeight: 2 },
        fontSize: {
          ...settings.fontSize,
          base: Math.max(1, settings.fontSize.base - 1) as SpacingLevel,
        },
        compactMode: false,
      });
      return;
    }
    handleDensityChange('compact');
  };

  const handleMarginChange = (key: keyof TemplateSettings['margins'], value: number) => {
    onChange({
      ...settings,
      margins: { ...settings.margins, [key]: value },
    });
  };

  const handleSpacingChange = (key: keyof TemplateSettings['spacing'], value: SpacingLevel) => {
    onChange({
      ...settings,
      spacing: { ...settings.spacing, [key]: value },
    });
  };

  const handleFontChange = (key: keyof TemplateSettings['fontSize'], value: SpacingLevel) => {
    onChange({
      ...settings,
      fontSize: { ...settings.fontSize, [key]: value },
    });
  };

  const handleHeaderFontChange = (headerFont: HeaderFontFamily) => {
    onChange({
      ...settings,
      fontSize: { ...settings.fontSize, headerFont },
    });
  };

  const handleBodyFontChange = (bodyFont: BodyFontFamily) => {
    onChange({
      ...settings,
      fontSize: { ...settings.fontSize, bodyFont },
    });
  };

  const handleShowContactIconsToggle = (showContactIcons: boolean) => {
    onChange({ ...settings, showContactIcons });
  };

  const handlePhotoUpload = async (file?: File) => {
    if (!file) return;
    setPhotoError(null);
    if (
      !['image/jpeg', 'image/png', 'image/webp'].includes(file.type) ||
      file.size > MAX_PHOTO_INPUT_BYTES
    ) {
      setPhotoError(t('builder.formatting.photo.invalidFile'));
      if (photoInputRef.current) photoInputRef.current.value = '';
      return;
    }
    const request = Symbol();
    photoRequest.current = request;
    setIsPhotoProcessing(true);
    try {
      const webp = await convertPhotoToWebp(file);
      const dataUrl = await blobToDataUrl(webp);
      if (photoRequest.current !== request) return;
      const settings = latestSettings.current;
      onChange({
        ...settings,
        photo: {
          dataUrl,
          size:
            settings.photo?.size ??
            TEMPLATE_PHOTO_DEFAULTS[latestSettings.current.template] ??
            'medium',
          zoom: settings.photo?.zoom ?? 1,
          cropX: settings.photo?.cropX ?? 0,
          cropY: settings.photo?.cropY ?? 0,
        },
      });
    } catch (error) {
      if (photoRequest.current !== request) return;
      console.error('Failed to convert resume photo to WebP:', error);
      setPhotoError(t('builder.formatting.photo.processingFailed'));
    } finally {
      if (photoRequest.current === request) {
        photoRequest.current = null;
        setIsPhotoProcessing(false);
        if (photoInputRef.current) photoInputRef.current.value = '';
      }
    }
  };

  const updatePhoto = (patch: Partial<NonNullable<TemplateSettings['photo']>>) => {
    if (settings.photo) onChange({ ...settings, photo: { ...settings.photo, ...patch } });
  };

  const handleReset = () => {
    onChange(DEFAULT_TEMPLATE_SETTINGS);
  };

  const getFontLabel = (font: HeaderFontFamily | BodyFontFamily) => {
    if (font === 'sans-serif') return t('builder.formatting.fontNames.sans');
    if (font === 'serif') return t('builder.formatting.fontNames.serif');
    return t('builder.formatting.fontNames.mono');
  };

  return (
    <>
      {hidePhotoOnMobile && !photoOnly && !layoutControlsOnly && (
        <MobileTemplateGallery
          settings={settings}
          onTemplateChange={handleTemplateChange}
          onChange={onChange}
        />
      )}
      <div
        data-manual-photo-only={photoOnly ? 'true' : undefined}
        data-hide-photo-mobile={hidePhotoOnMobile ? 'true' : undefined}
        className="border border-line bg-white shadow-sw-nested"
      >
        {/* Header - Always Visible */}
        <button
          type="button"
          onClick={() => setIsExpanded(!isExpanded)}
          aria-expanded={isExpanded}
          aria-controls={contentId}
          className="w-full flex items-center justify-between p-3 hover:bg-panel transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary"
        >
          <span className="flex items-center gap-2">
            <span aria-hidden="true" className="size-3 bg-primary" />
            <span className="font-mono text-xs font-bold uppercase tracking-wider">
              {t('builder.formatting.panelTitle')}
            </span>
          </span>
          <DisclosureCaret expanded={isExpanded} className="text-steel" />
        </button>

        {/* Expandable Content */}
        {isExpanded && (
          <div
            id={contentId}
            data-manual-photo-body="true"
            className="border-t border-line p-4 space-y-5"
          >
            <div data-manual-photo-main="true" className="space-y-5">
              {/* Template Selection */}
              {!layoutControlsOnly && (
                <div data-manual-photo-template="true">
                  <h4
                    id={`${contentId}-template`}
                    className="font-mono text-xs font-bold uppercase tracking-wider mb-3 text-ink-soft"
                  >
                    {t('builder.formatting.template')}
                  </h4>
                  <SegmentedControl
                    variant="outline"
                    size="sm"
                    aria-labelledby={`${contentId}-template`}
                    className="gap-3"
                    value={settings.template}
                    onChange={handleTemplateChange}
                    items={TEMPLATE_OPTIONS.map((template) => {
                      return {
                        value: template.id,
                        title: template.description,
                        label: (
                          // Fixed-width tile (owner F3): every tile matches the thumbnail and
                          // the name wraps onto at most two balanced lines.
                          <span className="flex w-24 flex-col items-center gap-2">
                            <TemplateThumbnail
                              type={template.id}
                              isActive={settings.template === template.id}
                            />
                            <span className="flex min-h-8 flex-col items-center justify-center whitespace-normal text-balance text-center font-bold leading-tight">
                              {template.category && (
                                <span className="text-[8px] font-normal uppercase tracking-wide text-ink-soft">
                                  {template.category === 'classic'
                                    ? 'Klasyczne / ATS'
                                    : template.category === 'business'
                                      ? 'Biznesowe'
                                      : template.category === 'creative'
                                        ? 'Kreatywne'
                                        : 'Pierwsza praca / usługi'}
                                </span>
                              )}
                              <span>
                                {template.name}
                                {template.atsFriendly && (
                                  <span className="ml-1 rounded-sm border border-line px-1 text-[8px] uppercase tracking-wide text-ink-soft">
                                    ATS
                                  </span>
                                )}
                              </span>
                            </span>
                          </span>
                        ),
                      };
                    })}
                  />
                </div>
              )}

              {!layoutControlsOnly && A4_COLLECTION_TEMPLATES.has(settings.template) && (
                <div data-manual-photo-theme="true">
                  <h4 className="font-mono text-xs font-bold uppercase tracking-wider mb-3 text-ink-soft">
                    Motyw kolorystyczny
                  </h4>
                  <SegmentedControl
                    size="sm"
                    aria-label="Motyw kolorystyczny"
                    value={settings.theme ?? 'default'}
                    onChange={(theme) => onChange({ ...settings, theme })}
                    items={TEMPLATE_THEMES.map((theme) => ({
                      value: theme,
                      label: (
                        <span className="flex items-center gap-2">
                          <span
                            aria-hidden="true"
                            className="size-4 border border-steel"
                            style={{
                              backgroundColor:
                                theme === 'default' ? '#fff' : TEMPLATE_THEME_COLORS[theme].accent,
                            }}
                          />
                          {theme === 'default'
                            ? 'Domyślny'
                            : theme === 'navy'
                              ? 'Granatowy'
                              : theme === 'sage'
                                ? 'Szałwiowy'
                                : theme === 'charcoal'
                                  ? 'Antracytowy'
                                  : theme === 'blue'
                                    ? 'Niebieski'
                                    : 'Ochra'}
                        </span>
                      ),
                    }))}
                  />
                </div>
              )}

              {/* Resume photo */}
              <section data-manual-photo="true" className="space-y-4 border-t border-paper pt-4">
                <div className={photoOnly ? 'space-y-3' : ''}>
                  <div className={photoOnly ? 'flex items-center justify-between gap-3' : ''}>
                    <h4
                      className={`font-mono text-xs font-bold uppercase tracking-wider text-ink-soft ${photoOnly ? '' : 'mb-3'}`}
                    >
                      {t('builder.formatting.photo.title')}
                    </h4>
                    {photoOnly && (
                      <Button
                        data-manual-photo-upload="true"
                        variant="default"
                        size="default"
                        disabled={isPhotoProcessing}
                        onClick={() => photoInputRef.current?.click()}
                      >
                        {t(
                          isPhotoProcessing
                            ? 'builder.formatting.photo.processing'
                            : settings.photo
                              ? 'builder.formatting.photo.change'
                              : 'builder.formatting.photo.upload'
                        )}
                      </Button>
                    )}
                  </div>
                  <input
                    ref={photoInputRef}
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    className="sr-only"
                    aria-label={t('builder.formatting.photo.upload')}
                    disabled={isPhotoProcessing}
                    onChange={(event) => void handlePhotoUpload(event.target.files?.[0])}
                  />
                  <div className="flex items-center gap-3">
                    {settings.photo?.dataUrl && (
                      <button
                        type="button"
                        aria-label={t('builder.formatting.photo.crop')}
                        onClick={() => setCropOpen(true)}
                        className="group relative w-[72px] shrink-0 overflow-hidden border border-line"
                      >
                        <Image
                          src={settings.photo.dataUrl}
                          alt={t('builder.formatting.photo.previewAlt')}
                          width={72}
                          height={72}
                          unoptimized
                          draggable={false}
                          className="pointer-events-none block h-auto w-full object-contain"
                          style={{
                            transform: `scale(${settings.photo.zoom ?? 1}) translate(${-(settings.photo.cropX ?? 0)}%, ${-(settings.photo.cropY ?? 0)}%)`,
                          }}
                        />
                        <span className="absolute inset-x-0 bottom-0 bg-ink/80 px-1 py-0.5 text-center text-[10px] text-paper opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100">
                          {t('builder.formatting.photo.crop')}
                        </span>
                      </button>
                    )}
                    <div className="flex flex-wrap gap-2">
                      {!photoOnly && (
                        <Button
                          data-manual-add-field="true"
                          variant="outline"
                          size="sm"
                          disabled={isPhotoProcessing}
                          onClick={() => photoInputRef.current?.click()}
                        >
                          {t(
                            isPhotoProcessing
                              ? 'builder.formatting.photo.processing'
                              : settings.photo
                                ? 'builder.formatting.photo.change'
                                : 'builder.formatting.photo.upload'
                          )}
                        </Button>
                      )}
                      {settings.photo && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => onChange({ ...settings, photo: null })}
                        >
                          {t('builder.formatting.photo.remove')}
                        </Button>
                      )}
                    </div>
                  </div>
                  <p className="mt-2 text-xs text-ink-soft">{t('builder.formatting.photo.help')}</p>
                  {photoError && <p className="mt-2 text-sm text-destructive">{photoError}</p>}
                  {settings.photo && (
                    <div className="mt-3">
                      <ToggleSwitch
                        variant="inline"
                        label={t('builder.formatting.photo.hide')}
                        checked={Boolean(settings.hidePhoto)}
                        onCheckedChange={(hidePhoto) => onChange({ ...settings, hidePhoto })}
                      />
                    </div>
                  )}
                  {settings.photo && (
                    <div className="mt-4 space-y-3">
                      <div>
                        <p
                          id={`${contentId}-photo-size`}
                          className="font-mono text-xs uppercase text-ink-soft"
                        >
                          {t('builder.formatting.photo.size')}
                        </p>
                        <SegmentedControl
                          size="sm"
                          className="mt-2 grid grid-cols-5"
                          aria-labelledby={`${contentId}-photo-size`}
                          value={settings.photo.size}
                          onChange={(size: ResumePhotoSize) => updatePhoto({ size })}
                          items={(
                            ['compact', 'small', 'medium', 'large', 'portrait'] as ResumePhotoSize[]
                          ).map((size) => ({
                            value: size,
                            label: t(`builder.formatting.photo.sizes.${size}`),
                          }))}
                        />
                      </div>
                    </div>
                  )}
                </div>
              </section>

              <div data-manual-photo-contact="true" className="border-t border-paper pt-4">
                <ToggleSwitch
                  variant="inline"
                  label={t('builder.formatting.contactIcons')}
                  checked={settings.showContactIcons}
                  onCheckedChange={handleShowContactIconsToggle}
                />
              </div>
            </div>

            <section
              data-manual-photo-density="true"
              aria-label={t('builder.formatting.densityTitle')}
              className="space-y-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h4 className="font-mono text-xs font-bold uppercase tracking-wider text-ink-soft">
                  {t('builder.formatting.densityTitle')}
                </h4>
                <span className="font-mono text-xs text-ink-soft tabular-nums" aria-live="polite">
                  {isPageCountCalculating
                    ? t('preview.calculating')
                    : t(pageCount === 1 ? 'preview.pageCountSingular' : 'preview.pageCountPlural', {
                        count: pageCount,
                      })}
                </span>
              </div>
              <SegmentedControl
                size="sm"
                className="grid grid-cols-3"
                aria-label={t('builder.formatting.densityTitle')}
                value={getCurrentDensity(settings)}
                onChange={handleDensityChange}
                items={(
                  [
                    ['compact', t('builder.formatting.density.compact')],
                    ['standard', t('builder.formatting.density.standard')],
                    ['spacious', t('builder.formatting.density.spacious')],
                  ] as [LayoutDensity, string][]
                ).map(([value, label]) => ({ value, label }))}
              />
              <Button
                variant="default"
                size="sm"
                className="w-full"
                onClick={handleFitToOnePage}
                disabled={isPageCountCalculating || pageCount <= 1}
                title={
                  pageCount <= 1
                    ? t('builder.formatting.alreadyOnePage')
                    : t('builder.formatting.fitOnePageHelp')
                }
              >
                {pageCount <= 1 && !isPageCountCalculating
                  ? t('builder.formatting.alreadyOnePage')
                  : t('builder.formatting.fitOnePage')}
              </Button>
            </section>

            <details data-manual-photo-advanced="true" className="group border-t border-line pt-4">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-3 font-mono text-xs font-bold uppercase tracking-wider text-ink-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary">
                <span>{t('builder.formatting.advancedLayout')}</span>
                <DisclosureCaret detailsGroup />
              </summary>
              <div className="mt-5 space-y-6">
                {/* Page Size Selection */}
                <div>
                  <h4
                    id={`${contentId}-page-size`}
                    className="font-mono text-xs font-bold uppercase tracking-wider mb-3 text-ink-soft"
                  >
                    {t('builder.formatting.pageSize')}
                  </h4>
                  <SegmentedControl
                    size="sm"
                    aria-labelledby={`${contentId}-page-size`}
                    className="grid grid-cols-2"
                    value={settings.pageSize}
                    onChange={handlePageSizeChange}
                    items={(Object.keys(PAGE_SIZE_INFO) as PageSize[]).map((size) => ({
                      value: size,
                      label: (
                        <span className="flex flex-col items-center py-1">
                          <span className="font-bold">
                            {size === 'A4' ? 'A4' : t('builder.pageSize.usLetter')}
                          </span>
                          <span className="normal-case tracking-normal tabular-nums">
                            {PAGE_SIZE_INFO[size].dimensions}
                          </span>
                        </span>
                      ),
                    }))}
                  />
                </div>

                {/* Margins Section */}
                <div>
                  <h4 className="font-mono text-xs font-bold uppercase tracking-wider mb-3 text-ink-soft">
                    {t('builder.formatting.margins')}
                  </h4>
                  <div className="grid grid-cols-2 gap-4">
                    <MarginSlider
                      label={t('builder.formatting.margin.top')}
                      value={settings.margins.top}
                      onChange={(v) => handleMarginChange('top', v)}
                    />
                    <MarginSlider
                      label={t('builder.formatting.margin.bottom')}
                      value={settings.margins.bottom}
                      onChange={(v) => handleMarginChange('bottom', v)}
                    />
                    <MarginSlider
                      label={t('builder.formatting.margin.left')}
                      value={settings.margins.left}
                      onChange={(v) => handleMarginChange('left', v)}
                    />
                    <MarginSlider
                      label={t('builder.formatting.margin.right')}
                      value={settings.margins.right}
                      onChange={(v) => handleMarginChange('right', v)}
                    />
                  </div>
                </div>

                {/* Spacing Section */}
                <div>
                  <h4 className="font-mono text-xs font-bold uppercase tracking-wider mb-3 text-ink-soft">
                    {t('builder.formatting.spacing')}
                  </h4>
                  <div className="space-y-3">
                    <SpacingSelector
                      label={t('builder.formatting.spacingSection')}
                      value={settings.spacing.section}
                      onChange={(v) => handleSpacingChange('section', v)}
                    />
                    <SpacingSelector
                      label={t('builder.formatting.spacingItems')}
                      value={settings.spacing.item}
                      onChange={(v) => handleSpacingChange('item', v)}
                    />
                    <SpacingSelector
                      label={t('builder.formatting.spacingLines')}
                      value={settings.spacing.lineHeight}
                      onChange={(v) => handleSpacingChange('lineHeight', v)}
                    />
                  </div>
                </div>

                {/* Font Size Section */}
                <div>
                  <h4 className="font-mono text-xs font-bold uppercase tracking-wider mb-3 text-ink-soft">
                    {t('builder.formatting.fontSize')}
                  </h4>
                  <div className="space-y-3">
                    <div data-manual-photo-base-size={hidePhotoOnMobile ? 'true' : undefined}>
                      <SpacingSelector
                        label={t('builder.formatting.baseFontSize')}
                        value={settings.fontSize.base}
                        onChange={(v) => handleFontChange('base', v)}
                      />
                    </div>
                    <SpacingSelector
                      label={t('builder.formatting.headerScale')}
                      value={settings.fontSize.headerScale}
                      onChange={(v) => handleFontChange('headerScale', v)}
                    />
                    {/* Header Font Family */}
                    <div className="flex items-center gap-2">
                      <span
                        id={`${contentId}-header-font`}
                        className="font-mono text-xs w-16 text-ink-soft"
                      >
                        {t('builder.formatting.headerFontFamily')}:
                      </span>
                      <SegmentedControl
                        size="sm"
                        className="gap-1"
                        aria-labelledby={`${contentId}-header-font`}
                        value={settings.fontSize.headerFont}
                        onChange={handleHeaderFontChange}
                        items={(['serif', 'sans-serif', 'mono'] as HeaderFontFamily[]).map(
                          (font) => ({
                            value: font,
                            label: (
                              <span style={{ fontFamily: FONT_PREVIEW[font] }}>
                                {getFontLabel(font)}
                              </span>
                            ),
                          })
                        )}
                      />
                    </div>
                    {/* Body Font Family */}
                    <div className="flex items-center gap-2">
                      <span
                        id={`${contentId}-body-font`}
                        className="font-mono text-xs w-16 text-ink-soft"
                      >
                        {t('builder.formatting.bodyFontFamily')}:
                      </span>
                      <SegmentedControl
                        size="sm"
                        className="gap-1"
                        aria-labelledby={`${contentId}-body-font`}
                        value={settings.fontSize.bodyFont}
                        onChange={handleBodyFontChange}
                        items={(['sans-serif', 'serif'] as BodyFontFamily[]).map((font) => ({
                          value: font,
                          label: (
                            <span style={{ fontFamily: FONT_PREVIEW[font] }}>
                              {getFontLabel(font)}
                            </span>
                          ),
                        }))}
                      />
                    </div>
                  </div>
                </div>

                {/* Reset Button */}
                <div className="pt-2 border-t border-paper space-y-3">
                  <div>
                    <h4 className="font-mono text-xs font-bold uppercase tracking-wider text-ink-soft mb-2">
                      {t('builder.formatting.effectiveOutput')}
                    </h4>
                    <div className="font-mono text-xs text-ink-soft space-y-1 tabular-nums">
                      <div title={t('builder.formatting.margins')}>
                        {t('builder.formatting.effectiveMargins', {
                          top: settings.margins.top,
                          bottom: settings.margins.bottom,
                          left: settings.margins.left,
                          right: settings.margins.right,
                        })}
                      </div>
                      <div>
                        {t('builder.formatting.effectiveSectionGap')}: {formatRem(sectionGapRem)}
                      </div>
                      <div>
                        {t('builder.formatting.effectiveItemGap')}: {formatRem(itemGapRem)}
                      </div>
                      <div>
                        {t('builder.formatting.effectiveLineHeight')}: {lineHeightValue.toFixed(2)}
                      </div>
                      <div>
                        {t('builder.formatting.effectiveBaseFont')}:{' '}
                        {FONT_SIZE_MAP[settings.fontSize.base]}
                      </div>
                      <div>
                        {t('builder.formatting.effectiveHeaderScale')}:{' '}
                        {HEADER_SCALE_MAP[settings.fontSize.headerScale]}x
                      </div>
                      <div>
                        {t('builder.formatting.effectiveHeaderFont')}:{' '}
                        {getFontLabel(settings.fontSize.headerFont)}
                      </div>
                      <div>
                        {t('builder.formatting.effectiveBodyFont')}:{' '}
                        {getFontLabel(settings.fontSize.bodyFont)}
                      </div>
                    </div>
                    {settings.compactMode && (
                      <div className="font-mono text-xs text-steel mt-2">
                        {t('builder.formatting.compactHint')}
                      </div>
                    )}
                  </div>
                  <Button variant="outline" size="sm" onClick={handleReset} className="w-full">
                    <ArrowCounterClockwise aria-hidden="true" />
                    {t('builder.formatting.resetDefaults')}
                  </Button>
                </div>
              </div>
            </details>
          </div>
        )}
        <PhotoCropDialog
          open={cropOpen}
          dataUrl={settings.photo?.dataUrl ?? null}
          size={settings.photo?.size ?? 'medium'}
          initial={{
            zoom: settings.photo?.zoom ?? 1,
            cropX: settings.photo?.cropX ?? 0,
            cropY: settings.photo?.cropY ?? 0,
          }}
          onClose={() => setCropOpen(false)}
          onSave={(crop) => {
            updatePhoto(crop);
            setCropOpen(false);
          }}
        />
      </div>
    </>
  );
};

interface PhotoCropDialogProps {
  open: boolean;
  dataUrl: string | null;
  size: ResumePhotoSize;
  initial: { zoom: number; cropX: number; cropY: number };
  onClose: () => void;
  onSave: (crop: { zoom: number; cropX: number; cropY: number }) => void;
}

function PhotoCropDialog({ open, dataUrl, size, initial, onClose, onSave }: PhotoCropDialogProps) {
  const { t } = useTranslations();
  const zoomId = useId();
  const { zoom: initialZoom, cropX: initialCropX, cropY: initialCropY } = initial;
  const cropDimensions = RESUME_PHOTO_DIMENSIONS[size];
  const [sourceAspectRatio, setSourceAspectRatio] = useState<number | null>(null);
  const cropAspectRatio = sourceAspectRatio ?? cropDimensions.width / cropDimensions.height;
  const cropFrameWidth = Math.round(350 * cropAspectRatio);
  const [crop, setCrop] = useState(initial);
  const dragRef = useRef<{
    pointerId: number;
    x: number;
    y: number;
    cropX: number;
    cropY: number;
  } | null>(null);

  useEffect(() => {
    if (open) setCrop({ zoom: initialZoom, cropX: initialCropX, cropY: initialCropY });
  }, [open, initialZoom, initialCropX, initialCropY]);

  useEffect(() => {
    setSourceAspectRatio(null);
    if (!dataUrl) return;
    const image = new window.Image();
    image.onload = () => {
      if (image.naturalWidth && image.naturalHeight) {
        setSourceAspectRatio(image.naturalWidth / image.naturalHeight);
      }
    };
    image.src = dataUrl;
    return () => {
      image.onload = null;
    };
  }, [dataUrl]);

  const startDrag = (event: React.PointerEvent<HTMLDivElement>) => {
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = {
      pointerId: event.pointerId,
      x: event.clientX,
      y: event.clientY,
      cropX: crop.cropX,
      cropY: crop.cropY,
    };
  };

  const moveDrag = (event: React.PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    const bounds = event.currentTarget.getBoundingClientRect();
    setCrop((current) => ({
      ...current,
      cropX: Math.max(
        -50,
        Math.min(50, drag.cropX - ((event.clientX - drag.x) / bounds.width) * (100 / current.zoom))
      ),
      cropY: Math.max(
        -50,
        Math.min(50, drag.cropY - ((event.clientY - drag.y) / bounds.height) * (100 / current.zoom))
      ),
    }));
  };

  const finishDrag = (event: React.PointerEvent<HTMLDivElement>) => {
    if (dragRef.current?.pointerId === event.pointerId) dragRef.current = null;
  };

  return (
    <Dialog open={open && Boolean(dataUrl)} onOpenChange={(visible) => !visible && onClose()}>
      <DialogContent size="md">
        <DialogHeader>
          <DialogTitle>{t('builder.formatting.photo.crop')}</DialogTitle>
        </DialogHeader>
        <DialogBody className="flex flex-col items-center gap-4">
          {dataUrl && (
            <div
              aria-label={t('builder.formatting.photo.cropHelp')}
              className="relative max-w-full touch-none cursor-grab overflow-hidden border border-line active:cursor-grabbing"
              style={{
                width: cropFrameWidth,
                aspectRatio: `${cropAspectRatio}`,
              }}
              onPointerDown={startDrag}
              onPointerMove={moveDrag}
              onPointerUp={finishDrag}
              onPointerCancel={finishDrag}
            >
              <Image
                src={dataUrl}
                alt=""
                fill
                unoptimized
                draggable={false}
                className="pointer-events-none object-cover"
                style={{
                  transform: `scale(${crop.zoom}) translate(${-crop.cropX}%, ${-crop.cropY}%)`,
                }}
              />
              <div className="pointer-events-none absolute inset-0 border-[20px] border-black/20" />
              <div className="pointer-events-none absolute inset-5 border border-white/80" />
            </div>
          )}
          <p className="text-center text-sm text-ink-soft">
            {t('builder.formatting.photo.cropHelp')}
          </p>
          <div className="w-full space-y-2">
            <Label htmlFor={zoomId}>{t('builder.formatting.photo.zoom')}</Label>
            <input
              id={zoomId}
              type="range"
              min="1"
              max="4"
              step="0.05"
              value={crop.zoom}
              onChange={(event) =>
                setCrop((current) => ({
                  ...current,
                  zoom: Number(event.target.value),
                }))
              }
              className="w-full accent-ink"
            />
          </div>
        </DialogBody>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button onClick={() => onSave(crop)}>{t('common.save')}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function getCurrentDensity(settings: TemplateSettings): LayoutDensity {
  if (settings.compactMode) return 'compact';
  const values = [
    settings.margins.top,
    settings.margins.bottom,
    settings.margins.left,
    settings.margins.right,
  ];
  if (
    values.every((value) => value <= 12) &&
    settings.spacing.section <= 2 &&
    settings.spacing.item <= 2
  ) {
    return 'compact';
  }
  if (
    values.every((value) => value >= 17) &&
    settings.spacing.section >= 4 &&
    settings.spacing.item >= 4
  ) {
    return 'spacious';
  }
  return 'standard';
}

/** Font stacks for the font-family option labels, so each option previews its face. */
const FONT_PREVIEW: Record<HeaderFontFamily, string> = {
  serif: 'Georgia, serif',
  'sans-serif': 'system-ui, sans-serif',
  mono: 'monospace',
};

/**
 * Margin Slider Component
 *
 * Range input for margin values (10-22mm)
 */
interface MarginSliderProps {
  label: string;
  value: number;
  onChange: (value: number) => void;
}

const MarginSlider: React.FC<MarginSliderProps> = ({ label, value, onChange }) => {
  const inputId = useId();
  return (
    <div className="flex items-center gap-2">
      <label htmlFor={inputId} className="font-mono text-xs w-12 text-ink-soft">
        {label}:
      </label>
      <input
        id={inputId}
        type="range"
        min={10}
        max={22}
        value={value}
        onChange={(e) => onChange(Number.parseInt(e.target.value, 10))}
        className="w-full accent-ink"
      />
      <span className="font-mono text-xs w-6 text-right text-ink-soft tabular-nums">{value}</span>
    </div>
  );
};

/**
 * Spacing Selector Component
 *
 * Segmented control for selecting spacing levels (1-5)
 */
interface SpacingSelectorProps {
  label: string;
  value: SpacingLevel;
  onChange: (value: SpacingLevel) => void;
}

const SPACING_LEVELS: SpacingLevel[] = [1, 2, 3, 4, 5];

const SpacingSelector: React.FC<SpacingSelectorProps> = ({ label, value, onChange }) => {
  const labelId = useId();
  return (
    <div className="flex items-center gap-2">
      <span id={labelId} className="font-mono text-xs w-16 text-ink-soft">
        {label}:
      </span>
      <SegmentedControl
        size="sm"
        className="gap-1"
        aria-labelledby={labelId}
        value={String(value)}
        onChange={(level) => onChange(Number(level) as SpacingLevel)}
        items={SPACING_LEVELS.map((level) => ({
          value: String(level),
          label: <span className="tabular-nums">{level}</span>,
        }))}
      />
    </div>
  );
};

export default FormattingControls;
