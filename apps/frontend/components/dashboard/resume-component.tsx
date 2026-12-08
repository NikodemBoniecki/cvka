import React from 'react';
import Image from 'next/image';
import { ResumeA4Collection } from '@/components/resume/resume-a4-collection';
import {
  type TemplateSettings,
  type TemplateType,
  normalizeTemplateType,
  DEFAULT_TEMPLATE_SETTINGS,
  RESUME_PHOTO_DIMENSIONS,
  TEMPLATE_PHOTO_POSITIONS,
  TEMPLATE_PHOTO_SIDEBAR_DESIGNS,
  settingsToCssVars,
} from '@/lib/types/template-settings';
import baseStyles from '@/components/resume/styles/_base.module.css';
import { protectResumeText } from '@/lib/utils/resume-typography';
// The Serif, Sans and Mono faces (lib/types/template-settings.ts), one file per weight
// the templates use. The preview renders in the reader's browser and the PDF in the
// server's Chromium, which have different local fonts, so both load these files to
// wrap lines and break pages the same way. Static on purpose: Chromium writes variable
// fonts into PDFs as Type 3 fonts, which space letters unevenly ("RESUM EN") in the
// page and in the extracted text an ATS reads. next/font/google only serves these
// families as variable fonts.
import '@fontsource/noto-sans/300.css';
import '@fontsource/noto-sans/400.css';
import '@fontsource/noto-sans/600.css';
import '@fontsource/noto-sans/700.css';
import '@fontsource/noto-sans/800.css';
import '@fontsource/noto-sans/400-italic.css';
import '@fontsource/noto-sans/700-italic.css';
import '@fontsource/noto-serif/300.css';
import '@fontsource/noto-serif/400.css';
import '@fontsource/noto-serif/600.css';
import '@fontsource/noto-serif/700.css';
import '@fontsource/noto-serif/800.css';
import '@fontsource/noto-serif/400-italic.css';
import '@fontsource/noto-serif/700-italic.css';
import '@fontsource/noto-sans-mono/300.css';
import '@fontsource/noto-sans-mono/400.css';
import '@fontsource/noto-sans-mono/600.css';
import '@fontsource/noto-sans-mono/700.css';
import '@fontsource/noto-sans-mono/800.css';

export interface PersonalInfo {
  name?: string;
  title?: string;
  email?: string;
  phone?: string;
  location?: string;
  website?: string;
  linkedin?: string;
  github?: string;
  dateOfBirth?: string;
  gitlab?: string;
  behance?: string;
  dribbble?: string;
  instagram?: string;
  tiktok?: string;
  youtube?: string;
  x?: string;
  orcid?: string;
  googleScholar?: string;
  researchGate?: string;
  whatsapp?: string;
  telegram?: string;
  customFields?: Array<{ id: string; label: string; value: string }>;
}

export interface Experience {
  condensed?: boolean;
  id: number;
  title?: string;
  company?: string;
  location?: string;
  years?: string;
  workMode?: 'onsite' | 'hybrid' | 'remote';
  employmentType?: 'full_time' | 'part_time' | 'internship' | 'volunteer' | 'b2b' | 'freelance';
  description?: string[];
  descriptionStyles?: ('bullet' | 'plain')[];
}

export interface Education {
  id: number;
  institution?: string;
  degree?: string;
  years?: string;
  description?: string;
}

export interface Project {
  id: number;
  name?: string;
  role?: string;
  years?: string;
  github?: string;
  website?: string;
  description?: string[];
  descriptionStyles?: ('bullet' | 'plain')[];
  condensed?: boolean;
}

export interface AdditionalInfo {
  technicalSkills?: string[];
  softSkills?: string[];
  languages?: string[];
  certificationsTraining?: string[];
  awards?: string[];
}

export interface AdditionalSectionLabels {
  technicalSkills: string;
  softSkills?: string;
  languages: string;
  certifications: string;
  awards: string;
}

export type ExperienceWorkMode = 'onsite' | 'hybrid' | 'remote';
export type ExperienceEmploymentType =
  | 'full_time'
  | 'part_time'
  | 'internship'
  | 'volunteer'
  | 'b2b'
  | 'freelance';

export interface ExperienceMetadataLabels {
  workModes: Record<ExperienceWorkMode, string>;
  employmentTypes: Record<ExperienceEmploymentType, string>;
}

export interface ResumeSectionHeadings {
  summary: string;
  experience: string;
  education: string;
  projects: string;
  certifications: string;
  skills: string;
  languages: string;
  awards: string;
  links: string;
  earlierExperience?: string;
  experienceMetadata?: ExperienceMetadataLabels;
}

export interface ResumeFallbackLabels {
  name: string;
}

// Section Type for dynamic sections
export type SectionType = 'personalInfo' | 'text' | 'itemList' | 'stringList';

// Section Metadata for dynamic section management
export interface SectionMeta {
  id: string; // Unique identifier (e.g., "summary", "custom_1")
  key: string; // Data key (matches ResumeData field or customSections key)
  displayName: string; // User-visible name
  sectionType: SectionType; // Type of section
  isDefault: boolean; // True for built-in sections
  isVisible: boolean; // Whether to show in resume
  isDeleted?: boolean; // Tombstone: user removed this built-in section
  order: number; // Display order (0 = first after personalInfo)
}

// Generic item for custom item-based sections
export interface CustomSectionItem {
  id: number;
  condensed?: boolean;
  title?: string; // Primary title
  url?: string; // Optional link attached to the title
  subtitle?: string; // Secondary info (company, institution, etc.)
  location?: string;
  years?: string;
  description?: string[];
  descriptionStyles?: ('bullet' | 'plain')[];
}

// Custom section data container
export interface CustomSection {
  sectionType: SectionType;
  items?: CustomSectionItem[]; // For itemList type
  strings?: string[]; // For stringList type
  text?: string; // For text type
}

export interface ResumeData {
  personalInfo?: PersonalInfo;
  summary?: string;
  workExperience?: Experience[];
  education?: Education[];
  personalProjects?: Project[];
  additional?: AdditionalInfo;
  // NEW: Section metadata and custom sections
  sectionMeta?: SectionMeta[];
  customSections?: Record<string, CustomSection>;
}

interface ResumeProps {
  resumeData: ResumeData;
  template?: TemplateType;
  settings?: TemplateSettings;
  additionalSectionLabels?: Partial<AdditionalSectionLabels>;
  sectionHeadings?: Partial<ResumeSectionHeadings>;
  fallbackLabels?: Partial<ResumeFallbackLabels>;
  /**
   * Content locale ("zh" | "ja" | "ko" | ...). Orders the CJK font fallback
   * stack so a shared codepoint resolves to the right regional face.
   */
  locale?: string;
}

/**
 * Resume Component
 *
 * Main wrapper component that delegates rendering to template-specific components.
 * Applies CSS custom properties from settings for consistent styling.
 *
 * Current templates are rendered by the A4 collection component.
 */
const Resume: React.FC<ResumeProps> = ({
  resumeData,
  template = 'harvard-classic',
  settings,
  additionalSectionLabels,
  sectionHeadings,
  fallbackLabels: _fallbackLabels,
  locale,
}) => {
  // Merge provided settings with defaults
  const mergedSettings: TemplateSettings = {
    ...DEFAULT_TEMPLATE_SETTINGS,
    ...settings,
    backgroundTheme: 'plain',
    margins: { ...DEFAULT_TEMPLATE_SETTINGS.margins, ...settings?.margins },
    spacing: { ...DEFAULT_TEMPLATE_SETTINGS.spacing, ...settings?.spacing },
    fontSize: { ...DEFAULT_TEMPLATE_SETTINGS.fontSize, ...settings?.fontSize },
  };

  // Map historical template IDs to the closest current design before rendering.
  mergedSettings.template = normalizeTemplateType(settings?.template ?? template);

  // Convert settings to CSS variables
  const cssVars = settingsToCssVars(mergedSettings, locale);
  const displayData = protectResumeText(resumeData) as ResumeData;
  const gdprText =
    mergedSettings.gdprConsent === 'current'
      ? 'Wyrażam zgodę na przetwarzanie moich danych osobowych dla potrzeb niezbędnych do realizacji procesu rekrutacji zgodnie z Rozporządzeniem Parlamentu Europejskiego i Rady (UE) 2016/679 z dnia 27 kwietnia 2016 r. w sprawie ochrony osób fizycznych w związku z przetwarzaniem danych osobowych i w sprawie swobodnego przepływu takich danych oraz uchylenia dyrektywy 95/46/WE (RODO).'
      : mergedSettings.gdprConsent === 'current_future'
        ? 'Wyrażam zgodę na przetwarzanie moich danych osobowych dla potrzeb niezbędnych do realizacji procesu tej oraz przyszłych rekrutacji (zgodnie z ustawą z dnia 10 maja 2018 roku o ochronie danych osobowych (Dz. Ustaw z 2018, poz. 1000) oraz zgodnie z Rozporządzeniem Parlamentu Europejskiego i Rady (UE) 2016/679 z dnia 27 kwietnia 2016 r. w sprawie ochrony osób fizycznych w związku z przetwarzaniem danych osobowych i w sprawie swobodnego przepływu takich danych oraz uchylenia dyrektywy 95/46/WE (RODO)).'
        : null;
  const visiblePhoto = mergedSettings.hidePhoto ? null : mergedSettings.photo;
  const photoInsideSidebar = TEMPLATE_PHOTO_SIDEBAR_DESIGNS.has(mergedSettings.template);
  const photoPosition = TEMPLATE_PHOTO_POSITIONS[mergedSettings.template];
  const photoDimensions = visiblePhoto ? RESUME_PHOTO_DIMENSIONS[visiblePhoto.size] : undefined;
  const photoHeight = photoDimensions?.height;
  const photoWidth = photoDimensions?.width;

  return (
    <div
      className={`${baseStyles['resume-body']} relative bg-resume-page text-black w-full mx-auto resume-template-${mergedSettings.template}`}
      data-photo-position={!photoInsideSidebar && visiblePhoto ? photoPosition : undefined}
      style={
        {
          ...cssVars,
          ...(photoWidth ? { '--resume-photo-width': `${photoWidth}px` } : {}),
          ...(photoHeight ? { '--resume-photo-height': `${photoHeight}px` } : {}),
        } as React.CSSProperties
      }
    >
      {visiblePhoto?.dataUrl && photoWidth && photoHeight && !photoInsideSidebar && (
        <div
          className="absolute z-10 overflow-hidden"
          data-resume-photo
          data-photo-shape={visiblePhoto.shape ?? (visiblePhoto.position ? 'original' : 'template')}
          style={{
            top: 'var(--margin-top)',
            [photoPosition]:
              photoPosition === 'left' ? 'var(--margin-left)' : 'var(--margin-right)',
            width: photoWidth,
          }}
        >
          <Image
            src={visiblePhoto.dataUrl}
            alt={displayData.personalInfo?.name || 'Zdjęcie'}
            width={photoWidth}
            height={photoHeight}
            unoptimized
            draggable={false}
            className="block h-auto w-full object-contain"
            onLoad={(event) => {
              const { naturalWidth, naturalHeight } = event.currentTarget;
              if (!naturalWidth || !naturalHeight) return;
              event.currentTarget
                .closest<HTMLElement>('[class*="resume-body"]')
                ?.style.setProperty(
                  '--resume-photo-height',
                  `${Math.round((photoWidth * naturalHeight) / naturalWidth)}px`
                );
            }}
            style={{
              transform: `scale(${visiblePhoto.zoom ?? 1}) translate(${-(visiblePhoto.cropX ?? 0)}%, ${-(visiblePhoto.cropY ?? 0)}%)`,
              transformOrigin: 'center',
            }}
          />
        </div>
      )}
      <ResumeA4Collection
        template={mergedSettings.template}
        theme={mergedSettings.theme}
        photo={visiblePhoto}
        data={displayData}
        showContactIcons={mergedSettings.showContactIcons}
        additionalSectionLabels={additionalSectionLabels}
        sectionHeadings={sectionHeadings}
        experienceMetadataLabels={sectionHeadings?.experienceMetadata}
        earlierExperienceLabel={sectionHeadings?.earlierExperience}
      />
      {gdprText && (
        <footer
          data-no-break
          className="mt-5 min-h-[12mm] break-inside-avoid border-t border-[#666] pt-2 text-[9.5px] leading-[1.25] text-[#666]"
        >
          {gdprText}
        </footer>
      )}
    </div>
  );
};

export default Resume;
