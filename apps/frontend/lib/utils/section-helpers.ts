/**
 * Section helpers for dynamic resume section management.
 *
 * These utilities handle section metadata operations including
 * getting default sections, sorting, and managing custom sections.
 */

import type { ResumeData, SectionMeta, SectionType } from '@/components/dashboard/resume-component';

export type TranslationFunction = (key: string, params?: Record<string, string | number>) => string;

/**
 * Default section metadata for backward compatibility.
 * Used when a resume doesn't have sectionMeta defined.
 */
export const DEFAULT_SECTION_META: SectionMeta[] = [
  {
    id: 'personalInfo',
    key: 'personalInfo',
    displayName: 'Personal Info',
    sectionType: 'personalInfo',
    isDefault: true,
    isVisible: true,
    order: 0,
  },
  {
    id: 'summary',
    key: 'summary',
    displayName: 'Summary',
    sectionType: 'text',
    isDefault: true,
    isVisible: true,
    order: 1,
  },
  {
    id: 'workExperience',
    key: 'workExperience',
    displayName: 'Experience',
    sectionType: 'itemList',
    isDefault: true,
    isVisible: true,
    order: 2,
  },
  {
    id: 'education',
    key: 'education',
    displayName: 'Education',
    sectionType: 'itemList',
    isDefault: true,
    isVisible: true,
    order: 3,
  },
  {
    id: 'personalProjects',
    key: 'personalProjects',
    displayName: 'Projects',
    sectionType: 'itemList',
    isDefault: true,
    isVisible: true,
    order: 4,
  },
  {
    id: 'additional',
    key: 'additional',
    displayName: 'Skills',
    sectionType: 'stringList',
    isDefault: true,
    isVisible: true,
    order: 5,
  },
];

const DEFAULT_SECTION_NAMES_BY_ID: Readonly<Record<string, readonly string[]>> = Object.freeze({
  personalInfo: ['Personal Info'],
  summary: ['Summary'],
  workExperience: ['Experience'],
  education: ['Education'],
  personalProjects: ['Projects'],
  additional: ['Skills', 'Skills & Awards'],
});

const DEFAULT_SECTION_I18N_KEY_BY_ID: Readonly<Record<string, string>> = Object.freeze({
  personalInfo: 'resume.sections.personalInfo',
  summary: 'resume.sections.summary',
  workExperience: 'resume.sections.experience',
  education: 'resume.sections.education',
  personalProjects: 'resume.sections.projects',
  additional: 'resume.sections.skills',
});

const LEGACY_PRESET_NAMES: Readonly<Record<string, string>> = Object.freeze({
  languages: 'Languages',
  certificates: 'Certificates and licenses',
  awards: 'Awards and honors',
  projects: 'Projects / portfolio',
});

const PRESET_SECTION_NAMES: Readonly<Record<string, readonly string[]>> = Object.freeze({
  languages: ['Languages'],
  certificates: ['Certificates and licenses', 'Certificates & licenses'],
  awards: ['Awards and honors', 'Awards & honors'],
  projects: ['Projects / portfolio'],
});

const normalizeSectionName = (name: string) =>
  name
    .trim()
    .replace(/&/g, 'and')
    .replace(/\s+/g, ' ')
    .replace(/\s*:\s*$/, '')
    .toLowerCase();

const matchesDefaultName = (name: string, defaults: readonly string[]) => {
  const normalizedName = normalizeSectionName(name);
  return defaults.some((candidate) => normalizeSectionName(candidate) === normalizedName);
};

const getPresetId = (section: SectionMeta): string | undefined => {
  const keyedPreset = section.key.startsWith('preset:')
    ? section.key.slice('preset:'.length)
    : undefined;
  const idPreset = section.id.startsWith('preset_')
    ? section.id.slice('preset_'.length)
    : undefined;
  const rawPreset = [section.key, section.id].find((id) => id in PRESET_SECTION_NAMES);
  const candidate = keyedPreset ?? idPreset ?? rawPreset;
  return candidate && candidate in PRESET_SECTION_NAMES ? candidate : undefined;
};

/** Optional catalog presets are non-default sections, but they are not user-created. */
export function isCustomSection(section: SectionMeta): boolean {
  return !section.isDefault && !getPresetId(section);
}

/**
 * Localize recognized built-in section names without overwriting custom titles.
 *
 * Rules:
 * - Uses a stable built-in section id/key plus a known English default name
 * - Leaves custom names and already-localized names untouched
 */
export function localizeDefaultSectionMeta(
  sections: SectionMeta[],
  t: TranslationFunction
): SectionMeta[] {
  return sections.map((section) => {
    const presetId = getPresetId(section);
    if (presetId && matchesDefaultName(section.displayName, PRESET_SECTION_NAMES[presetId])) {
      return {
        ...section,
        displayName: t(`builder.customSections.catalog.sections.${presetId}`),
      };
    }

    const defaultSectionId = [section.id, section.key].find(
      (id) => id in DEFAULT_SECTION_I18N_KEY_BY_ID
    );
    if (!defaultSectionId) return section;

    const defaultNames = DEFAULT_SECTION_NAMES_BY_ID[defaultSectionId];
    if (!defaultNames || !matchesDefaultName(section.displayName, defaultNames)) return section;

    return {
      ...section,
      displayName: t(DEFAULT_SECTION_I18N_KEY_BY_ID[defaultSectionId]),
    };
  });
}

/**
 * Return a ResumeData object with localized default sectionMeta.
 *
 * - If resumeData.sectionMeta is missing, it generates it from DEFAULT_SECTION_META.
 * - If sectionMeta exists, it only localizes untouched default English section names.
 */
export function withLocalizedDefaultSections(
  resumeData: ResumeData,
  t: TranslationFunction
): ResumeData {
  const baseMeta = resumeData.sectionMeta?.length ? resumeData.sectionMeta : DEFAULT_SECTION_META;
  const localizedMeta = localizeDefaultSectionMeta(baseMeta, t);
  return { ...resumeData, sectionMeta: localizedMeta };
}

/**
 * Get section metadata from resume data, falling back to defaults.
 */
export function getSectionMeta(resumeData: ResumeData): SectionMeta[] {
  const sections = (resumeData.sectionMeta?.length ? resumeData.sectionMeta : DEFAULT_SECTION_META)
    .filter((section) => !section.isDeleted)
    .map((section) =>
      section.key === 'preset:certificates' && section.sectionType === 'stringList'
        ? { ...section, sectionType: 'itemList' as const }
        : section
    );
  const existingKeys = new Set(sections.map((section) => section.key));
  const legacyPresets: Array<{
    id: string;
    name: string;
    sectionType: Exclude<SectionType, 'personalInfo'>;
    hasContent: boolean;
  }> = [
    {
      id: 'languages',
      name: LEGACY_PRESET_NAMES.languages,
      sectionType: 'stringList',
      hasContent: Boolean(
        resumeData.additional?.languages?.some((item) => typeof item === 'string' && item.trim())
      ),
    },
    {
      id: 'certificates',
      name: LEGACY_PRESET_NAMES.certificates,
      sectionType: 'itemList',
      hasContent: Boolean(
        resumeData.additional?.certificationsTraining?.some(
          (item) => typeof item === 'string' && item.trim()
        )
      ),
    },
    {
      id: 'awards',
      name: LEGACY_PRESET_NAMES.awards,
      sectionType: 'stringList',
      hasContent: Boolean(
        resumeData.additional?.awards?.some((item) => typeof item === 'string' && item.trim())
      ),
    },
    {
      id: 'projects',
      name: LEGACY_PRESET_NAMES.projects,
      sectionType: 'itemList',
      hasContent: Boolean(resumeData.personalProjects?.length),
    },
  ];
  let order = Math.max(...sections.map((section) => section.order), -1) + 1;
  const migratedSections = legacyPresets
    .filter((preset) => preset.hasContent && !existingKeys.has(`preset:${preset.id}`))
    .filter((preset) => !(preset.id === 'projects' && existingKeys.has('personalProjects')))
    .map((preset) => ({
      id: `preset_${preset.id}`,
      key: `preset:${preset.id}`,
      displayName: preset.name,
      sectionType: preset.sectionType,
      isDefault: false,
      isVisible: true,
      order: order++,
    }));
  return [...sections, ...migratedSections];
}

/**
 * Get sorted sections (visible only) for rendering.
 */
export function getSortedSections(resumeData: ResumeData): SectionMeta[] {
  return [...getSectionMeta(resumeData)]
    .filter((s) => s.isVisible)
    .sort((a, b) => a.order - b.order);
}

/**
 * Get all sections (including hidden) for management UI.
 */
export function getAllSections(resumeData: ResumeData): SectionMeta[] {
  return [...getSectionMeta(resumeData)].sort((a, b) => a.order - b.order);
}

/**
 * Generate a unique ID for a new custom section.
 */
export function generateCustomSectionId(existingSections: SectionMeta[]): string {
  const customSections = existingSections.filter((s) => s.id.startsWith('custom_'));
  const maxId = customSections.reduce((max, s) => {
    const num = Number.parseInt(s.id.replace('custom_', ''), 10);
    return Number.isNaN(num) ? max : Math.max(max, num);
  }, 0);
  return `custom_${maxId + 1}`;
}

/**
 * Create a new custom section with metadata.
 */
export function createCustomSection(
  existingSections: SectionMeta[],
  displayName: string,
  sectionType: SectionType
): SectionMeta {
  const id = generateCustomSectionId(existingSections);
  const maxOrder = Math.max(...existingSections.map((s) => s.order), 0);

  return {
    id,
    key: id,
    displayName,
    sectionType,
    isDefault: false,
    isVisible: true,
    order: maxOrder + 1,
  };
}

/** Create a recommended section with a stable key so the same preset cannot be added twice. */
export function createPresetSection(
  existingSections: SectionMeta[],
  presetId: string,
  displayName: string,
  sectionType: Exclude<SectionType, 'personalInfo'>
): SectionMeta | null {
  const key = `preset:${presetId}`;
  if (existingSections.some((section) => section.key === key)) return null;
  return {
    ...createCustomSection(existingSections, displayName, sectionType),
    key,
  };
}

/**
 * Duplicate a custom section, placing the copy directly below the source.
 *
 * Only custom sections can be duplicated whole. A built-in or unknown section
 * returns `resumeData` itself, so callers can tell nothing happened by
 * reference. The copy is deep-cloned, and later sections shift down by one so
 * `order` stays unique. The input is never mutated.
 */
export function duplicateCustomSection(
  resumeData: ResumeData,
  sectionId: string,
  copySuffix: string
): ResumeData {
  const sections = getSectionMeta(resumeData);
  const source = sections.find((s) => s.id === sectionId);
  if (!source || source.isDefault) return resumeData;

  const id = generateCustomSectionId(sections);
  const copy: SectionMeta = {
    ...source,
    id,
    key: id,
    displayName: `${source.displayName} ${copySuffix}`,
    isDefault: false,
    order: source.order + 1,
  };

  const shifted = sections.map((s) => (s.order > source.order ? { ...s, order: s.order + 1 } : s));
  const sourceIndex = shifted.findIndex((s) => s.id === source.id);
  const sectionMeta = [
    ...shifted.slice(0, sourceIndex + 1),
    copy,
    ...shifted.slice(sourceIndex + 1),
    ...(resumeData.sectionMeta?.filter((section) => section.isDeleted) ?? []),
  ];

  const sourceData = resumeData.customSections?.[source.key];
  const customSections = sourceData
    ? { ...resumeData.customSections, [id]: structuredClone(sourceData) }
    : resumeData.customSections;

  return { ...resumeData, sectionMeta, customSections };
}
