/**
 * Resume Template Settings
 *
 * Defines the structure for template selection and formatting controls.
 * These settings affect both the live preview and PDF generation.
 */

export type TemplateType =
  | 'swiss-single'
  | 'swiss-two-column'
  | 'modern'
  | 'modern-two-column'
  | 'latex'
  | 'clean'
  | 'vivid'
  | 'vivid-single'
  | 'modern-deedy'
  | 'deedy'
  | 'harvard-classic'
  | 'ats-pure-minimal'
  | 'warsaw-corporate-navy'
  | 'academic-medical'
  | 'public-europass-modern'
  | 'scandi-warm-minimal'
  | 'tech-data-slate'
  | 'engineering-logistics'
  | 'startup-product'
  | 'executive-c-level'
  | 'studio-editorial'
  | 'ux-ui-dark-accent'
  | 'beauty-fashion-pastel'
  | 'architect-mono'
  | 'bold-creative-split'
  | 'junior-student-fresh'
  | 'career-switcher'
  | 'horeca-retail-friendly'
  | 'fachowiec-techniczny'
  | 'compact-1-page-express';

export const BACKGROUND_THEMES = [
  'plain',
  'grid',
  'linen',
  'contour',
  'ink',
  'sage',
  'lagoon',
  'lavender',
  'peach',
  'rose',
  'palm',
] as const;
export type BackgroundTheme = (typeof BACKGROUND_THEMES)[number];

export const TEMPLATE_BACKGROUNDS: Record<TemplateType, BackgroundTheme> = {
  'swiss-single': 'plain',
  'swiss-two-column': 'plain',
  modern: 'plain',
  'modern-two-column': 'plain',
  latex: 'plain',
  clean: 'plain',
  vivid: 'plain',
  'vivid-single': 'plain',
  'modern-deedy': 'plain',
  deedy: 'plain',
  'harvard-classic': 'plain',
  'ats-pure-minimal': 'plain',
  'warsaw-corporate-navy': 'plain',
  'academic-medical': 'plain',
  'public-europass-modern': 'plain',
  'scandi-warm-minimal': 'plain',
  'tech-data-slate': 'plain',
  'engineering-logistics': 'plain',
  'startup-product': 'plain',
  'executive-c-level': 'plain',
  'studio-editorial': 'plain',
  'ux-ui-dark-accent': 'plain',
  'beauty-fashion-pastel': 'plain',
  'architect-mono': 'plain',
  'bold-creative-split': 'plain',
  'junior-student-fresh': 'plain',
  'career-switcher': 'plain',
  'horeca-retail-friendly': 'plain',
  'fachowiec-techniczny': 'plain',
  'compact-1-page-express': 'plain',
};

export function parseBackgroundTheme(
  value: string | null | undefined
): BackgroundTheme | undefined {
  return BACKGROUND_THEMES.find((theme) => theme === value);
}

const TWO_COLUMN_TEMPLATES: ReadonlySet<TemplateType> = new Set([
  'swiss-two-column',
  'modern-two-column',
  'vivid',
  'deedy',
  'warsaw-corporate-navy',
  'tech-data-slate',
  'startup-product',
  'architect-mono',
  'junior-student-fresh',
  'horeca-retail-friendly',
  'public-europass-modern',
  'scandi-warm-minimal',
  'ux-ui-dark-accent',
  'beauty-fashion-pastel',
  'bold-creative-split',
  'compact-1-page-express',
]);

export const A4_COLLECTION_TEMPLATES: ReadonlySet<TemplateType> = new Set([
  'harvard-classic',
  'ats-pure-minimal',
  'warsaw-corporate-navy',
  'academic-medical',
  'public-europass-modern',
  'scandi-warm-minimal',
  'tech-data-slate',
  'engineering-logistics',
  'startup-product',
  'executive-c-level',
  'studio-editorial',
  'ux-ui-dark-accent',
  'beauty-fashion-pastel',
  'architect-mono',
  'bold-creative-split',
  'junior-student-fresh',
  'career-switcher',
  'horeca-retail-friendly',
  'fachowiec-techniczny',
  'compact-1-page-express',
]);

const LEGACY_TEMPLATE_MIGRATIONS: Partial<Record<TemplateType, TemplateType>> = {
  'swiss-single': 'harvard-classic',
  'swiss-two-column': 'warsaw-corporate-navy',
  modern: 'startup-product',
  'modern-two-column': 'startup-product',
  latex: 'harvard-classic',
  clean: 'ats-pure-minimal',
  vivid: 'bold-creative-split',
  'vivid-single': 'studio-editorial',
  'modern-deedy': 'compact-1-page-express',
  deedy: 'compact-1-page-express',
};

export function normalizeTemplateType(value: unknown): TemplateType {
  if (typeof value !== 'string') return 'harvard-classic';
  if (A4_COLLECTION_TEMPLATES.has(value as TemplateType)) return value as TemplateType;
  return LEGACY_TEMPLATE_MIGRATIONS[value as TemplateType] ?? 'harvard-classic';
}

export type ResumePhotoCropKey = 'square' | 'portrait';
export type ResumePhotoMask = 'square' | 'portrait' | 'circle' | 'rounded';

export interface ResumePhotoLayout {
  placement: 'header' | 'sidebar' | 'hidden';
  position?: ResumePhotoPosition;
  width: number;
  height: number;
  mask: ResumePhotoMask;
  cropKey: ResumePhotoCropKey;
}

const headerPhoto = (
  position: ResumePhotoPosition,
  width: number,
  height: number,
  mask: ResumePhotoMask = 'portrait'
): ResumePhotoLayout => ({
  placement: 'header',
  position,
  width,
  height,
  mask,
  cropKey: width === height ? 'square' : 'portrait',
});

const sidebarPhoto = (
  width: number,
  height: number,
  mask: ResumePhotoMask = 'portrait'
): ResumePhotoLayout => ({
  placement: 'sidebar',
  width,
  height,
  mask,
  cropKey: width === height ? 'square' : 'portrait',
});

/** Fixed photo slots keep every template's header geometry predictable. */
export const TEMPLATE_PHOTO_LAYOUTS: Record<TemplateType, ResumePhotoLayout> = {
  'swiss-single': headerPhoto('right', 104, 130),
  'swiss-two-column': sidebarPhoto(128, 160),
  modern: sidebarPhoto(116, 145, 'rounded'),
  'modern-two-column': sidebarPhoto(116, 145, 'rounded'),
  latex: headerPhoto('right', 100, 125),
  clean: {
    placement: 'hidden',
    width: 104,
    height: 130,
    mask: 'portrait',
    cropKey: 'portrait',
  },
  vivid: headerPhoto('left', 116, 116, 'square'),
  'vivid-single': headerPhoto('left', 96, 120),
  'modern-deedy': headerPhoto('left', 88, 110),
  deedy: sidebarPhoto(96, 120),
  'harvard-classic': headerPhoto('right', 104, 130),
  'ats-pure-minimal': {
    placement: 'hidden',
    width: 104,
    height: 130,
    mask: 'portrait',
    cropKey: 'portrait',
  },
  'warsaw-corporate-navy': sidebarPhoto(128, 160),
  'academic-medical': headerPhoto('right', 92, 115),
  'public-europass-modern': sidebarPhoto(112, 140),
  'scandi-warm-minimal': sidebarPhoto(112, 112, 'circle'),
  'tech-data-slate': headerPhoto('right', 100, 100, 'square'),
  'engineering-logistics': headerPhoto('right', 100, 125),
  'startup-product': sidebarPhoto(116, 145, 'rounded'),
  'executive-c-level': headerPhoto('right', 112, 140),
  'studio-editorial': headerPhoto('left', 96, 120),
  'ux-ui-dark-accent': sidebarPhoto(116, 116, 'square'),
  'beauty-fashion-pastel': sidebarPhoto(116, 116, 'circle'),
  'architect-mono': headerPhoto('right', 92, 115, 'square'),
  'bold-creative-split': headerPhoto('left', 112, 112, 'square'),
  'junior-student-fresh': sidebarPhoto(104, 104, 'square'),
  'career-switcher': headerPhoto('right', 92, 115),
  'horeca-retail-friendly': sidebarPhoto(100, 100, 'circle'),
  'fachowiec-techniczny': headerPhoto('right', 100, 125),
  'compact-1-page-express': headerPhoto('left', 80, 80, 'square'),
};

export const TEMPLATE_PHOTO_POSITIONS: Record<TemplateType, ResumePhotoPosition> =
  Object.fromEntries(
    Object.entries(TEMPLATE_PHOTO_LAYOUTS).map(([template, layout]) => [
      template,
      layout.position ?? 'right',
    ])
  ) as Record<TemplateType, ResumePhotoPosition>;

export const TEMPLATE_PHOTO_SIDEBAR_DESIGNS: ReadonlySet<TemplateType> = new Set(
  Object.entries(TEMPLATE_PHOTO_LAYOUTS)
    .filter(([, layout]) => layout.placement === 'sidebar')
    .map(([template]) => template as TemplateType)
);

export const TEMPLATE_PHOTO_FULL_BLEED_DESIGNS: ReadonlySet<TemplateType> = new Set([
  'warsaw-corporate-navy',
  'public-europass-modern',
  'scandi-warm-minimal',
  'ux-ui-dark-accent',
  'beauty-fashion-pastel',
]);

export const TEMPLATE_DEFAULT_HIDE_PHOTO: ReadonlySet<TemplateType> = new Set(
  Object.entries(TEMPLATE_PHOTO_LAYOUTS)
    .filter(([, layout]) => layout.placement === 'hidden')
    .map(([template]) => template as TemplateType)
);

export const TEMPLATE_THEMES = ['default', 'navy', 'sage', 'charcoal', 'blue', 'ochre'] as const;
export type TemplateTheme = (typeof TEMPLATE_THEMES)[number];

export const TEMPLATE_THEME_COLORS: Record<
  Exclude<TemplateTheme, 'default'>,
  { accent: string; panel: string; sidebar: string }
> = {
  navy: { accent: '#1B2A4A', panel: '#EBF2F7', sidebar: '#1B2A4A' },
  sage: { accent: '#1E4D3B', panel: '#E8F0EC', sidebar: '#1E4D3B' },
  charcoal: { accent: '#212529', panel: '#F3F4F6', sidebar: '#212529' },
  blue: { accent: '#1D4ED8', panel: '#E0F2FE', sidebar: '#1E40AF' },
  ochre: { accent: '#D97706', panel: '#FEF3C7', sidebar: '#B45309' },
};

/** Two-column layouts can be read out of order by ATS parsers. */
export function isTwoColumnTemplate(template: TemplateType): boolean {
  return TWO_COLUMN_TEMPLATES.has(template);
}

export type PageSize = 'A4' | 'LETTER';

export type AccentColor = 'blue' | 'green' | 'orange' | 'red';

export type SpacingLevel = 1 | 2 | 3 | 4 | 5;

export type HeaderFontFamily = 'serif' | 'sans-serif' | 'mono';
export type BodyFontFamily = 'serif' | 'sans-serif' | 'mono';
export type ResumePhotoPosition = 'left' | 'right';
export type ResumePhotoSize = 'compact' | 'small' | 'medium' | 'large' | 'portrait';
export type ResumeGdprConsent = 'none' | 'current' | 'current_future';

/** CV photo output dimensions at 96 DPI: 4×4, 5×5.5 and 6×7 cm. */
export const RESUME_PHOTO_DIMENSIONS: Record<ResumePhotoSize, { width: number; height: number }> = {
  compact: { width: 98, height: 98 },
  small: { width: 106, height: 106 },
  medium: { width: 121, height: 121 },
  large: { width: 132, height: 132 },
  portrait: { width: 144, height: 167 },
};

export interface ResumePhotoSettings {
  dataUrl: string;
  /** Legacy sizing fields are retained when loading saved resumes. */
  size: ResumePhotoSize;
  /** Preserve an image's source shape instead of applying the template's photo mask. */
  shape?: 'original' | 'template';
  zoom: number;
  cropX: number;
  cropY: number;
  /** A crop is shared by templates with the same frame ratio. */
  crops?: Partial<Record<ResumePhotoCropKey, ResumePhotoCrop>>;
}

export interface ResumePhotoCrop {
  zoom: number;
  cropX: number;
  cropY: number;
}

/** Use one consistent photo box for rendering and header space reservation. */
export function getResumePhotoDimensions(
  photo: Pick<ResumePhotoSettings, 'size' | 'shape'> | null | undefined,
  template?: TemplateType
): { width: number; height: number } | undefined {
  if (!photo) return undefined;
  if (template) {
    const layout = TEMPLATE_PHOTO_LAYOUTS[template];
    if (layout.placement === 'hidden') return undefined;
    return { width: layout.width, height: layout.height };
  }
  const size = photo.shape === 'original' ? 'portrait' : photo.size;
  return RESUME_PHOTO_DIMENSIONS[size];
}

export function getResumePhotoCrop(
  photo: ResumePhotoSettings | null | undefined,
  template: TemplateType
): ResumePhotoCrop {
  const layout = TEMPLATE_PHOTO_LAYOUTS[template];
  return (
    photo?.crops?.[layout.cropKey] ?? {
      zoom: photo?.zoom ?? 1,
      cropX: photo?.cropX ?? 0,
      cropY: photo?.cropY ?? 0,
    }
  );
}

export function updateResumePhotoCrop(
  photo: ResumePhotoSettings,
  template: TemplateType,
  crop: ResumePhotoCrop
): ResumePhotoSettings {
  const activeKey = TEMPLATE_PHOTO_LAYOUTS[template].cropKey;
  const legacyCrop = { zoom: photo.zoom ?? 1, cropX: photo.cropX ?? 0, cropY: photo.cropY ?? 0 };
  return {
    ...photo,
    ...crop,
    crops: {
      square: photo.crops?.square ?? legacyCrop,
      portrait: photo.crops?.portrait ?? legacyCrop,
      [activeKey]: crop,
    },
  };
}

export interface MarginSettings {
  top: number; // UI range: 10-22mm
  bottom: number;
  left: number;
  right: number;
}

export function normalizeMarginSettings(margins?: Partial<MarginSettings>): MarginSettings {
  const clamp = (value: number | undefined, fallback: number) =>
    Math.max(10, Math.min(22, value ?? fallback));
  return {
    top: clamp(margins?.top, 15),
    bottom: clamp(margins?.bottom, 15),
    left: clamp(margins?.left, 15),
    right: clamp(margins?.right, 15),
  };
}

export interface SpacingSettings {
  section: SpacingLevel; // Gap between major sections
  item: SpacingLevel; // Gap between items within sections
  lineHeight: SpacingLevel; // Text line height
}

export interface FontSizeSettings {
  base: SpacingLevel; // Overall text scale
  headerScale: SpacingLevel; // Header size multiplier
  headerFont: HeaderFontFamily; // Header font family
  bodyFont: BodyFontFamily; // Body text font family
}

export interface TemplateSettings {
  template: TemplateType;
  theme?: TemplateTheme;
  pageSize: PageSize;
  margins: MarginSettings;
  spacing: SpacingSettings;
  fontSize: FontSizeSettings;
  compactMode: boolean; // Apply tighter spacing across the board
  showContactIcons: boolean; // Show icons next to contact info
  accentColor: AccentColor;
  backgroundTheme?: BackgroundTheme | null;
  photo?: ResumePhotoSettings | null;
  hidePhoto?: boolean;
  gdprConsent?: ResumeGdprConsent;
  // On saved settings: which builder session saved them, and its save number.
  session?: string | null;
  revision?: number;
}

/**
 * Default template settings
 */
export const DEFAULT_TEMPLATE_SETTINGS: TemplateSettings = {
  template: 'harvard-classic',
  theme: 'default',
  pageSize: 'A4',
  margins: { top: 15, bottom: 15, left: 15, right: 15 },
  spacing: { section: 3, item: 3, lineHeight: 3 },
  fontSize: {
    base: 3,
    headerScale: 3,
    headerFont: 'serif',
    bodyFont: 'sans-serif',
  },
  compactMode: false,
  showContactIcons: false,
  accentColor: 'orange',
  backgroundTheme: 'plain',
  photo: null,
  hidePhoto: false,
  gdprConsent: 'current',
};

/**
 * Page size dimensions for display
 */
export const PAGE_SIZE_INFO: Record<PageSize, { name: string; dimensions: string }> = {
  A4: { name: 'A4', dimensions: '210 × 297 mm' },
  LETTER: { name: 'US Letter', dimensions: '8.5 × 11 in' },
};

/**
 * CSS Variable mappings for spacing levels
 */
export const SECTION_SPACING_MAP: Record<SpacingLevel, string> = {
  1: '0.375rem', // 6px
  2: '0.625rem', // 10px
  3: '1rem', // 16px - default
  4: '1.25rem', // 20px
  5: '1.5rem', // 24px
};

export const ITEM_SPACING_MAP: Record<SpacingLevel, string> = {
  1: '0.25rem', // 4px
  2: '0.5rem', // 8px
  3: '0.8125rem', // 13px - default
  4: '1rem', // 16px
  5: '1.25rem', // 20px
};

export const LINE_HEIGHT_MAP: Record<SpacingLevel, number> = {
  1: 1.15, // tight
  2: 1.25,
  3: 1.35, // default
  4: 1.45,
  5: 1.55, // loose
};

export const FONT_SIZE_MAP: Record<SpacingLevel, string> = {
  1: '12px', // 9pt
  2: '12.667px', // 9.5pt
  3: '13.333px', // 10pt - default
  4: '14px', // 10.5pt
  5: '14.667px', // 11pt
};

export const HEADER_SCALE_MAP: Record<SpacingLevel, number> = {
  1: 1.5,
  2: 1.75,
  3: 2, // default
  4: 2.25,
  5: 2.5,
};

// Section header scale (SUMMARY, EXPERIENCE, etc.) - slightly smaller than name
export const SECTION_HEADER_SCALE_MAP: Record<SpacingLevel, number> = {
  1: 1.0,
  2: 1.1,
  3: 1.2, // default
  4: 1.3,
  5: 1.4,
};

/**
 * CJK fallback ordering, per content locale.
 *
 * Noto Sans SC, KR and JP all cover Han ideographs, and SC additionally covers
 * ~93% of kana — so whichever face is listed first wins for any shared
 * codepoint. A single static order cannot be right for every locale:
 *
 *   - SC first  → correct Chinese, but Japanese kana renders in SC forms
 *   - JP first  → correct Japanese, but Chinese Han renders in JP forms
 *   - Hangul    → only KR covers it meaningfully (SC covers 0.7%, i.e. tofu)
 *
 * so the stack is ordered by the locale the document is actually rendered in.
 */
const CJK_FONT_STACKS: Record<string, string[]> = {
  zh: ['--font-noto-sans-sc', '--font-noto-sans-jp', '--font-noto-sans-kr'],
  ja: ['--font-noto-sans-jp', '--font-noto-sans-kr', '--font-noto-sans-sc'],
  ko: ['--font-noto-sans-kr', '--font-noto-sans-jp', '--font-noto-sans-sc'],
};

const DEFAULT_CJK_STACK = CJK_FONT_STACKS.zh;

const cjkVars = (locale?: string): string => {
  const key = (locale ?? '').toLowerCase().split('-')[0];
  const stack = CJK_FONT_STACKS[key] ?? DEFAULT_CJK_STACK;
  return stack.map((v) => `var(${v})`).join(', ');
};

// Header font family mapping. Exported as functions of the locale; the eager
// maps below preserve the previous default-ordering API for existing callers.
// Each stack starts with a face the app ships (loaded by components/dashboard/
// resume-component.tsx), so the preview and the PDF renderer use the same font file
// whatever fonts their machines have.
export const buildHeaderFontMap = (locale?: string): Record<HeaderFontFamily, string> => ({
  serif: `"Noto Serif", ui-serif, Georgia, Cambria, "Times New Roman", ${cjkVars(locale)}, Times, serif`,
  'sans-serif': `"Noto Sans", ui-sans-serif, system-ui, ${cjkVars(locale)}, sans-serif, "Apple Color Emoji", "Segoe UI Emoji"`,
  mono: `"Noto Sans Mono", ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, ${cjkVars(locale)}, monospace`,
});

export const buildBodyFontMap = (locale?: string): Record<BodyFontFamily, string> =>
  buildHeaderFontMap(locale);

export const HEADER_FONT_MAP: Record<HeaderFontFamily, string> = buildHeaderFontMap();
export const BODY_FONT_MAP: Record<BodyFontFamily, string> = buildBodyFontMap();

/**
 * Accent color mapping for Modern template
 */
export const ACCENT_COLOR_MAP: Record<
  AccentColor,
  { primary: string; light: string; name: string }
> = {
  blue: { primary: '#1D4ED8', light: '#DBEAFE', name: 'Blue' },
  green: { primary: '#15803D', light: '#DCFCE7', name: 'Green' },
  orange: { primary: '#A83F00', light: '#F2E7D7', name: 'Orange' },
  red: { primary: '#DC2626', light: '#FEE2E2', name: 'Red' },
};

// Compact mode multiplier (applied to spacing values only, NOT line-height)
export const COMPACT_MULTIPLIER = 0.6;

// Line height gets a gentler reduction in compact mode
export const COMPACT_LINE_HEIGHT_MULTIPLIER = 0.92;

/**
 * Convert TemplateSettings to CSS custom properties
 */
export function settingsToCssVars(
  settings?: TemplateSettings,
  locale?: string
): React.CSSProperties {
  const s = settings || DEFAULT_TEMPLATE_SETTINGS;
  const compact = s.compactMode ? COMPACT_MULTIPLIER : 1;

  // Margins remain literal; compact mode only affects spacing/line-height.
  const marginTop = s.margins.top;
  const marginBottom = s.margins.bottom;
  const marginLeft = s.margins.left;
  const marginRight = s.margins.right;

  // Get accent colors for Modern template
  const accentColors = ACCENT_COLOR_MAP[s.accentColor];
  return {
    '--section-gap': s.compactMode
      ? `calc(${SECTION_SPACING_MAP[s.spacing.section]} * ${compact})`
      : SECTION_SPACING_MAP[s.spacing.section],
    '--item-gap': s.compactMode
      ? `calc(${ITEM_SPACING_MAP[s.spacing.item]} * ${compact})`
      : ITEM_SPACING_MAP[s.spacing.item],
    // Line-height uses a gentler multiplier to avoid text overlap
    '--line-height': s.compactMode
      ? LINE_HEIGHT_MAP[s.spacing.lineHeight] * COMPACT_LINE_HEIGHT_MULTIPLIER
      : LINE_HEIGHT_MAP[s.spacing.lineHeight],
    '--font-size-base': FONT_SIZE_MAP[s.fontSize.base],
    '--header-scale': HEADER_SCALE_MAP[s.fontSize.headerScale],
    '--section-header-scale': SECTION_HEADER_SCALE_MAP[s.fontSize.headerScale],
    '--header-font': buildHeaderFontMap(locale)[s.fontSize.headerFont],
    '--body-font': buildBodyFontMap(locale)[s.fontSize.bodyFont],
    '--margin-top': `${marginTop}mm`,
    '--margin-bottom': `${marginBottom}mm`,
    '--margin-left': `${marginLeft}mm`,
    '--margin-right': `${marginRight}mm`,
    // Accent colors for Modern template
    '--resume-accent-primary': accentColors.primary,
    '--resume-accent-light': accentColors.light,
  } as React.CSSProperties;
}

/**
 * Template metadata for UI display
 */
export interface TemplateInfo {
  id: TemplateType;
  name: string;
  description: string;
  category?: 'classic' | 'business' | 'creative' | 'entry';
  atsFriendly?: boolean;
}

export const TEMPLATE_OPTIONS: TemplateInfo[] = [
  {
    id: 'harvard-classic',
    name: 'Harvard Classic',
    description: 'Single-column serif CV with fine rules and strong ATS readability.',
    category: 'classic',
    atsFriendly: true,
  },
  {
    id: 'ats-pure-minimal',
    name: 'ATS Pure Minimal',
    description: 'One column, generous line spacing, no icons or visual skill meters.',
    category: 'classic',
    atsFriendly: true,
  },
  {
    id: 'warsaw-corporate-navy',
    name: 'Warsaw Corporate Navy',
    description: 'Two-column navy sidebar for contact details and a white experience area.',
    category: 'classic',
    atsFriendly: false,
  },
  {
    id: 'academic-medical',
    name: 'Academic & Medical',
    description: 'Multi-page scholarly CV for publications, placements, certificates and PWZ.',
    category: 'classic',
    atsFriendly: true,
  },
  {
    id: 'public-europass-modern',
    name: 'Public & Europass Modern',
    description: 'Structured public-sector CV with clear language and qualification sections.',
    category: 'classic',
    atsFriendly: false,
  },
  {
    id: 'scandi-warm-minimal',
    name: 'Scandi Warm Minimal',
    description: 'Soft warm two-column layout for people-focused and office roles.',
    category: 'business',
    atsFriendly: false,
  },
  {
    id: 'tech-data-slate',
    name: 'Tech & Data Slate',
    description: 'Geometric header with readable technology and tools tags.',
    category: 'business',
    atsFriendly: true,
  },
  {
    id: 'engineering-logistics',
    name: 'Engineering & Logistics',
    description: 'Technical blocks for standards, ERP systems and projects.',
    category: 'business',
    atsFriendly: true,
  },
  {
    id: 'startup-product',
    name: 'Startup & Product',
    description: 'Sage accent layout focused on outcomes, product work and KPIs.',
    category: 'business',
    atsFriendly: true,
  },
  {
    id: 'executive-c-level',
    name: 'Executive C-Level',
    description: 'Spacious executive profile with a dark masthead and leadership summary.',
    category: 'business',
    atsFriendly: true,
  },
  {
    id: 'studio-editorial',
    name: 'Studio Editorial',
    description: 'Asymmetric editorial typography for communication and media portfolios.',
    category: 'creative',
    atsFriendly: true,
  },
  {
    id: 'ux-ui-dark-accent',
    name: 'UX/UI Dark Accent',
    description: 'Dark sidebar with strong accent for portfolio and product design links.',
    category: 'creative',
    atsFriendly: false,
  },
  {
    id: 'beauty-fashion-pastel',
    name: 'Beauty & Fashion Pastel',
    description: 'Soft pastel sidebar and understated dividers.',
    category: 'creative',
    atsFriendly: false,
  },
  {
    id: 'architect-mono',
    name: 'Architect & Mono',
    description: 'Fine grid lines and restrained monochrome typography.',
    category: 'creative',
    atsFriendly: true,
  },
  {
    id: 'bold-creative-split',
    name: 'Bold Creative Split',
    description: 'Expressive split composition with a strong color panel.',
    category: 'creative',
    atsFriendly: false,
  },
  {
    id: 'junior-student-fresh',
    name: 'Junior / Student Fresh',
    description: 'Education, projects and volunteering lead the page.',
    category: 'entry',
    atsFriendly: true,
  },
  {
    id: 'career-switcher',
    name: 'Career Switcher (Functional)',
    description: 'Competencies and courses lead before a concise work history.',
    category: 'entry',
    atsFriendly: true,
  },
  {
    id: 'horeca-retail-friendly',
    name: 'HoReCa & Retail Friendly',
    description: 'Friendly layout with visible availability, languages and qualifications.',
    category: 'entry',
    atsFriendly: true,
  },
  {
    id: 'fachowiec-techniczny',
    name: 'Fachowiec & Techniczny',
    description: 'Licenses and practical qualifications appear before experience.',
    category: 'entry',
    atsFriendly: true,
  },
  {
    id: 'compact-1-page-express',
    name: 'Compact 1-Page Express',
    description: 'Dense A4 two-column format for quick recruitment.',
    category: 'entry',
    atsFriendly: false,
  },
];

/**
 * Broad font-family defaults for the advanced controls. Each current layout also sets
 * its own specific face through TEMPLATE_TYPEFACES; the family selectors remain useful
 * as defaults and are carried forward when users change templates.
 */
export const TEMPLATE_TYPEFACES: Partial<
  Record<TemplateType, { header: string; body: string; mono?: string }>
> = {
  'harvard-classic': { header: 'var(--font-merriweather)', body: 'var(--font-source-sans-3)' },
  'ats-pure-minimal': { header: 'var(--font-inter)', body: 'var(--font-inter)' },
  'warsaw-corporate-navy': { header: 'var(--font-lato)', body: 'var(--font-open-sans)' },
  'academic-medical': { header: 'var(--font-lora)', body: 'var(--font-work-sans)' },
  'public-europass-modern': { header: 'var(--font-fira-sans)', body: 'var(--font-fira-sans)' },
  'scandi-warm-minimal': { header: 'var(--font-plus-jakarta-sans)', body: 'var(--font-dm-sans)' },
  'tech-data-slate': {
    header: 'var(--font-ibm-plex-sans)',
    body: 'var(--font-ibm-plex-sans)',
    mono: 'var(--font-jetbrains-mono)',
  },
  'engineering-logistics': { header: 'var(--font-montserrat)', body: 'var(--font-roboto)' },
  'startup-product': { header: 'var(--font-outfit)', body: 'var(--font-inter)' },
  'executive-c-level': { header: 'var(--font-playfair-display)', body: 'var(--font-lato)' },
  'studio-editorial': { header: 'var(--font-fraunces)', body: 'var(--font-plus-jakarta-sans)' },
  'ux-ui-dark-accent': { header: 'var(--font-syne)', body: 'var(--font-inter)' },
  'beauty-fashion-pastel': {
    header: 'var(--font-cormorant-garamond)',
    body: 'var(--font-montserrat)',
  },
  'architect-mono': { header: 'var(--font-archivo)', body: 'var(--font-ibm-plex-sans)' },
  'bold-creative-split': { header: 'var(--font-bricolage-grotesque)', body: 'var(--font-inter)' },
  'junior-student-fresh': { header: 'var(--font-nunito-sans)', body: 'var(--font-open-sans)' },
  'career-switcher': { header: 'var(--font-manrope)', body: 'var(--font-inter)' },
  'horeca-retail-friendly': { header: 'var(--font-quicksand)', body: 'var(--font-lato)' },
  'fachowiec-techniczny': { header: 'var(--font-barlow)', body: 'var(--font-roboto)' },
  'compact-1-page-express': { header: 'var(--font-roboto-condensed)', body: 'var(--font-inter)' },
};

export const TEMPLATE_FONT_PRESETS: Partial<
  Record<TemplateType, { headerFont: HeaderFontFamily; bodyFont: BodyFontFamily }>
> = {
  'harvard-classic': { headerFont: 'serif', bodyFont: 'sans-serif' },
  'ats-pure-minimal': { headerFont: 'sans-serif', bodyFont: 'sans-serif' },
  'warsaw-corporate-navy': { headerFont: 'sans-serif', bodyFont: 'sans-serif' },
  'academic-medical': { headerFont: 'serif', bodyFont: 'sans-serif' },
  'public-europass-modern': { headerFont: 'sans-serif', bodyFont: 'sans-serif' },
  'scandi-warm-minimal': { headerFont: 'sans-serif', bodyFont: 'sans-serif' },
  'tech-data-slate': { headerFont: 'sans-serif', bodyFont: 'sans-serif' },
  'engineering-logistics': { headerFont: 'sans-serif', bodyFont: 'sans-serif' },
  'startup-product': { headerFont: 'sans-serif', bodyFont: 'sans-serif' },
  'executive-c-level': { headerFont: 'serif', bodyFont: 'sans-serif' },
  'studio-editorial': { headerFont: 'serif', bodyFont: 'sans-serif' },
  'ux-ui-dark-accent': { headerFont: 'sans-serif', bodyFont: 'sans-serif' },
  'beauty-fashion-pastel': { headerFont: 'serif', bodyFont: 'sans-serif' },
  'architect-mono': { headerFont: 'sans-serif', bodyFont: 'sans-serif' },
  'bold-creative-split': { headerFont: 'sans-serif', bodyFont: 'sans-serif' },
  'junior-student-fresh': { headerFont: 'sans-serif', bodyFont: 'sans-serif' },
  'career-switcher': { headerFont: 'sans-serif', bodyFont: 'sans-serif' },
  'horeca-retail-friendly': { headerFont: 'sans-serif', bodyFont: 'sans-serif' },
  'fachowiec-techniczny': { headerFont: 'sans-serif', bodyFont: 'sans-serif' },
  'compact-1-page-express': { headerFont: 'sans-serif', bodyFont: 'sans-serif' },
};

/**
 * Return settings with the given template applied, seeding the template's signature
 * fonts when it has a preset. Use this at every template-change entry point so the
 * single-typeface templates render their reference look by default.
 */
export function applyTemplatePreset(
  settings: TemplateSettings,
  template: TemplateType
): TemplateSettings {
  const preset = TEMPLATE_FONT_PRESETS[template];
  if (!preset) return { ...settings, template };
  return {
    ...settings,
    template,
    fontSize: {
      ...settings.fontSize,
      headerFont: preset.headerFont,
      bodyFont: preset.bodyFont,
    },
  };
}
