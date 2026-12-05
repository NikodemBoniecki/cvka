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
import { CaretDown, CaretUp, ArrowCounterClockwise } from '@phosphor-icons/react';
import {
  type TemplateSettings,
  type TemplateType,
  type PageSize,
  type SpacingLevel,
  type HeaderFontFamily,
  type BodyFontFamily,
  type AccentColor,
  type ResumePhotoPosition,
  type ResumePhotoSize,
  type ResumeGdprConsent,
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
  BACKGROUND_THEMES,
  TEMPLATE_BACKGROUNDS,
  type BackgroundTheme,
  PAGE_SIZE_INFO,
  ACCENT_COLOR_MAP,
} from '@/lib/types/template-settings';
import { ResumeBackdrop } from '@/components/resume/resume-backdrop';
import { TemplateThumbnail } from './template-selector';
import { useTranslations } from '@/lib/i18n';

const MAX_PHOTO_INPUT_BYTES = 10_000_000;
const MAX_PHOTO_OUTPUT_BYTES = 1_500_000;
const MAX_PHOTO_DIMENSION = 1200;

async function convertPhotoToWebp(file: File): Promise<Blob> {
  const bitmap = await createImageBitmap(file);
  try {
    const canvas = document.createElement('canvas');
    const context = canvas.getContext('2d');
    if (!context) throw new Error('Canvas is unavailable');

    let scale = Math.min(1, MAX_PHOTO_DIMENSION / Math.max(bitmap.width, bitmap.height));
    let quality = 0.82;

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

      if (quality > 0.52) {
        quality = Math.max(0.5, quality - 0.12);
      } else {
        scale *= 0.82;
        quality = 0.78;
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
export const FormattingControls: React.FC<FormattingControlsProps> = ({ settings, onChange }) => {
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
    // Single-typeface templates (latex/clean) seed their signature fonts on selection
    // so they match their reference look by default; both font controls stay live.
    onChange({
      ...applyTemplatePreset(settings, template),
      backgroundTheme:
        settings.backgroundTheme == null ||
        settings.backgroundTheme === TEMPLATE_BACKGROUNDS[settings.template]
          ? TEMPLATE_BACKGROUNDS[template]
          : settings.backgroundTheme,
    });
  };

  const handlePageSizeChange = (pageSize: PageSize) => {
    onChange({ ...settings, pageSize });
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

  const handleCompactModeToggle = (compactMode: boolean) => {
    onChange({ ...settings, compactMode });
  };

  const handleShowContactIconsToggle = (showContactIcons: boolean) => {
    onChange({ ...settings, showContactIcons });
  };

  const handleAccentColorChange = (accentColor: AccentColor) => {
    onChange({ ...settings, accentColor, customAccentColor: null });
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
          position: settings.photo?.position ?? 'right',
          size: settings.photo?.size ?? 'medium',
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

  const updateGdpr = (gdprConsent: ResumeGdprConsent) => onChange({ ...settings, gdprConsent });

  const handleReset = () => {
    onChange(DEFAULT_TEMPLATE_SETTINGS);
  };

  const templateLabels = React.useMemo(
    () => ({
      'swiss-single': {
        name: t('builder.formatting.templates.swissSingle.name'),
        description: t('builder.formatting.templates.swissSingle.description'),
      },
      'swiss-two-column': {
        name: t('builder.formatting.templates.swissTwoColumn.name'),
        description: t('builder.formatting.templates.swissTwoColumn.description'),
      },
      modern: {
        name: t('builder.formatting.templates.modern.name'),
        description: t('builder.formatting.templates.modern.description'),
      },
      'modern-two-column': {
        name: t('builder.formatting.templates.modernTwoColumn.name'),
        description: t('builder.formatting.templates.modernTwoColumn.description'),
      },
      latex: {
        name: t('builder.formatting.templates.latex.name'),
        description: t('builder.formatting.templates.latex.description'),
      },
      clean: {
        name: t('builder.formatting.templates.clean.name'),
        description: t('builder.formatting.templates.clean.description'),
      },
      vivid: {
        name: t('builder.formatting.templates.vivid.name'),
        description: t('builder.formatting.templates.vivid.description'),
      },
      'vivid-single': {
        name: t('builder.formatting.templates.vividSingle.name'),
        description: t('builder.formatting.templates.vividSingle.description'),
      },
      'modern-deedy': {
        name: t('builder.formatting.templates.modernDeedy.name'),
        description: t('builder.formatting.templates.modernDeedy.description'),
      },
      deedy: {
        name: t('builder.formatting.templates.deedy.name'),
        description: t('builder.formatting.templates.deedy.description'),
      },
    }),
    [t]
  );

  const getFontLabel = (font: HeaderFontFamily | BodyFontFamily) => {
    if (font === 'sans-serif') return t('builder.formatting.fontNames.sans');
    if (font === 'serif') return t('builder.formatting.fontNames.serif');
    return t('builder.formatting.fontNames.mono');
  };

  return (
    <div className="border border-line bg-white shadow-sw-nested">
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
        {isExpanded ? (
          <CaretUp aria-hidden="true" className="size-4 text-steel" />
        ) : (
          <CaretDown aria-hidden="true" className="size-4 text-steel" />
        )}
      </button>

      {/* Expandable Content */}
      {isExpanded && (
        <div id={contentId} className="border-t border-line p-4 space-y-6">
          {/* Template Selection */}
          <div>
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
              items={TEMPLATE_OPTIONS.map((template) => ({
                value: template.id,
                title: templateLabels[template.id].description,
                label: (
                  // Fixed-width tile (owner F3): every tile matches the thumbnail and
                  // the name wraps onto at most two balanced lines.
                  <span className="flex w-24 flex-col items-center gap-2">
                    <TemplateThumbnail
                      type={template.id}
                      isActive={settings.template === template.id}
                    />
                    <span className="flex min-h-8 items-center justify-center whitespace-normal text-balance text-center font-bold leading-tight">
                      {templateLabels[template.id].name}
                    </span>
                  </span>
                ),
              }))}
            />
          </div>

          <fieldset>
            <legend
              id={`${contentId}-background`}
              className="mb-3 font-mono text-xs font-bold uppercase tracking-wider text-ink-soft"
            >
              {t('builder.formatting.backgroundTitle')}
            </legend>
            <SegmentedControl
              size="sm"
              variant="outline"
              aria-labelledby={`${contentId}-background`}
              className="gap-2"
              value={settings.backgroundTheme ?? 'plain'}
              onChange={(backgroundTheme: BackgroundTheme) =>
                onChange({ ...settings, backgroundTheme })
              }
              items={BACKGROUND_THEMES.map((theme) => ({
                value: theme,
                label: (
                  <span className="flex items-center gap-2">
                    <span
                      aria-hidden="true"
                      className="relative block size-6 shrink-0 border border-steel bg-white"
                    >
                      <ResumeBackdrop theme={theme} />
                    </span>
                    {t(`builder.formatting.backgroundThemes.${theme}`)}
                  </span>
                ),
              }))}
            />
          </fieldset>

          {/* Accent Color Selection - Visible for Modern templates */}
          {(settings.template === 'modern' ||
            settings.template === 'modern-two-column' ||
            settings.template === 'vivid' ||
            settings.template === 'vivid-single') && (
            <div>
              <h4
                id={`${contentId}-accent`}
                className="font-mono text-xs font-bold uppercase tracking-wider mb-3 text-ink-soft"
              >
                {t('builder.formatting.accentColor')}
              </h4>
              <SegmentedControl
                size="sm"
                aria-labelledby={`${contentId}-accent`}
                value={settings.accentColor}
                onChange={handleAccentColorChange}
                items={(Object.keys(ACCENT_COLOR_MAP) as AccentColor[]).map((color) => ({
                  value: color,
                  label: (
                    <span className="flex items-center gap-2">
                      <span
                        aria-hidden="true"
                        className="size-4 border border-steel"
                        style={{ backgroundColor: ACCENT_COLOR_MAP[color].primary }}
                      />
                      {t(`builder.formatting.accentColors.${color}`)}
                    </span>
                  ),
                }))}
              />
            </div>
          )}

          <div className="flex flex-wrap gap-4">
            {(['customAccentColor', 'customTextColor'] as const).map((field) => (
              <div key={field} className="flex flex-wrap items-end gap-2">
                <label className="grid gap-2 text-sm font-bold">
                  {t(`builder.formatting.${field}`)}
                  <input
                    type="color"
                    className="h-9 w-16 cursor-pointer border border-line bg-canvas p-1"
                    value={
                      settings[field] ??
                      (field === 'customAccentColor'
                        ? ACCENT_COLOR_MAP[settings.accentColor].primary
                        : '#1f2937')
                    }
                    onChange={(event) =>
                      onChange({ ...settings, [field]: event.currentTarget.value })
                    }
                  />
                </label>
                {settings[field] && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    aria-label={`${t('common.reset')} · ${t(`builder.formatting.${field}`)}`}
                    onClick={() => onChange({ ...settings, [field]: null })}
                  >
                    {t('common.reset')}
                  </Button>
                )}
              </div>
            ))}
          </div>

          {/* Resume photo */}
          <section className="space-y-4 border-t border-paper pt-4">
            <div>
              <h4 className="font-mono text-xs font-bold uppercase tracking-wider mb-3 text-ink-soft">
                {t('builder.formatting.photo.title')}
              </h4>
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
                    style={{
                      aspectRatio: `${RESUME_PHOTO_DIMENSIONS[settings.photo.size].width} / ${RESUME_PHOTO_DIMENSIONS[settings.photo.size].height}`,
                    }}
                  >
                    <Image
                      src={settings.photo.dataUrl}
                      alt={t('builder.formatting.photo.previewAlt')}
                      width={Math.round(
                        (72 * RESUME_PHOTO_DIMENSIONS[settings.photo.size].width) /
                          RESUME_PHOTO_DIMENSIONS[settings.photo.size].height
                      )}
                      height={72}
                      unoptimized
                      draggable={false}
                      className="pointer-events-none h-full w-full object-cover"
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
                  <Button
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
                <div className="mt-4 space-y-3">
                  <div>
                    <p
                      id={`${contentId}-photo-position`}
                      className="font-mono text-xs uppercase text-ink-soft"
                    >
                      {t('builder.formatting.photo.position')}
                    </p>
                    <SegmentedControl
                      size="sm"
                      className="mt-2 grid grid-cols-2"
                      aria-labelledby={`${contentId}-photo-position`}
                      value={settings.photo.position}
                      onChange={(position: ResumePhotoPosition) => updatePhoto({ position })}
                      items={(['left', 'right'] as ResumePhotoPosition[]).map((position) => ({
                        value: position,
                        label: t(`builder.formatting.photo.positions.${position}`),
                      }))}
                    />
                  </div>
                  <div>
                    <p
                      id={`${contentId}-photo-size`}
                      className="font-mono text-xs uppercase text-ink-soft"
                    >
                      {t('builder.formatting.photo.size')}
                    </p>
                    <SegmentedControl
                      size="sm"
                      className="mt-2 grid grid-cols-3"
                      aria-labelledby={`${contentId}-photo-size`}
                      value={settings.photo.size}
                      onChange={(size: ResumePhotoSize) => updatePhoto({ size })}
                      items={(['small', 'medium', 'large'] as ResumePhotoSize[]).map((size) => ({
                        value: size,
                        label: t(`builder.formatting.photo.sizes.${size}`),
                      }))}
                    />
                  </div>
                </div>
              )}
            </div>
          </section>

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
              <SpacingSelector
                label={t('builder.formatting.baseFontSize')}
                value={settings.fontSize.base}
                onChange={(v) => handleFontChange('base', v)}
              />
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
                  items={(['serif', 'sans-serif', 'mono'] as HeaderFontFamily[]).map((font) => ({
                    value: font,
                    label: (
                      <span style={{ fontFamily: FONT_PREVIEW[font] }}>{getFontLabel(font)}</span>
                    ),
                  }))}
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
                  items={(['serif', 'sans-serif', 'mono'] as BodyFontFamily[]).map((font) => ({
                    value: font,
                    label: (
                      <span style={{ fontFamily: FONT_PREVIEW[font] }}>{getFontLabel(font)}</span>
                    ),
                  }))}
                />
              </div>
            </div>
          </div>

          <section className="space-y-3 border-t border-paper pt-4">
            <h4 className="font-mono text-xs font-bold uppercase tracking-wider text-ink-soft">
              {t('builder.formatting.gdpr.title')}
            </h4>
            <label className="flex items-center gap-2 text-sm text-ink">
              <input
                type="checkbox"
                checked={(settings.gdprConsent ?? 'current') !== 'none'}
                onChange={(event) => updateGdpr(event.target.checked ? 'current' : 'none')}
                className="size-4 accent-ink"
              />
              {t('builder.formatting.gdpr.enable')}
            </label>
            {(settings.gdprConsent ?? 'current') !== 'none' && (
              <div className="space-y-2">
                <Label htmlFor={`${contentId}-gdpr-scope`}>
                  {t('builder.formatting.gdpr.scope')}
                </Label>
                <select
                  id={`${contentId}-gdpr-scope`}
                  className="w-full border border-line bg-white px-3 py-2 text-sm"
                  value={settings.gdprConsent ?? 'current'}
                  onChange={(event) => updateGdpr(event.target.value as ResumeGdprConsent)}
                >
                  <option value="current">{t('builder.formatting.gdpr.current')}</option>
                  <option value="current_future">
                    {t('builder.formatting.gdpr.currentFuture')}
                  </option>
                </select>
              </div>
            )}
          </section>

          {/* Options Section */}
          <div>
            <h4 className="font-mono text-xs font-bold uppercase tracking-wider mb-3 text-ink-soft">
              {t('builder.formatting.options')}
            </h4>
            <div className="space-y-3">
              <ToggleSwitch
                variant="inline"
                label={t('builder.formatting.compactMode')}
                checked={settings.compactMode}
                onCheckedChange={handleCompactModeToggle}
              />
              <ToggleSwitch
                variant="inline"
                label={t('builder.formatting.contactIcons')}
                checked={settings.showContactIcons}
                onCheckedChange={handleShowContactIconsToggle}
              />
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
  const cropFrameWidth = Math.round((350 * cropDimensions.width) / cropDimensions.height);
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
                aspectRatio: `${cropDimensions.width} / ${cropDimensions.height}`,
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
                setCrop((current) => ({ ...current, zoom: Number(event.target.value) }))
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

/** Font stacks for the font-family option labels, so each option previews its face. */
const FONT_PREVIEW: Record<HeaderFontFamily, string> = {
  serif: 'Georgia, serif',
  'sans-serif': 'system-ui, sans-serif',
  mono: 'monospace',
};

/**
 * Margin Slider Component
 *
 * Range input for margin values (5-25mm)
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
        min={5}
        max={25}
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
