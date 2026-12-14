import React from 'react';
import type {
  ResumeData,
  AdditionalSectionLabels,
  ExperienceMetadataLabels,
  ResumeSectionHeadings,
} from '@/components/dashboard/resume-component';
import {
  TEMPLATE_PHOTO_SIDEBAR_DESIGNS,
  TEMPLATE_PHOTO_FULL_BLEED_DESIGNS,
  TEMPLATE_THEME_COLORS,
  TEMPLATE_TYPEFACES,
  type ResumePhotoLayout,
  type ResumePhotoSettings,
  type TemplateTheme,
  type TemplateType,
} from '@/lib/types/template-settings';
import { ResumeSingleColumn } from './resume-single-column';
import { ResumeTwoColumn } from './resume-two-column';
import styles from './styles/a4-collection.module.css';

const TWO_COLUMN_DESIGNS: ReadonlySet<TemplateType> = new Set([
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

const MAIN_COLUMN_RIGHT_DESIGNS: ReadonlySet<TemplateType> = new Set([
  'warsaw-corporate-navy',
  'startup-product',
  'architect-mono',
  'junior-student-fresh',
  'horeca-retail-friendly',
  'compact-1-page-express',
]);

interface ResumeA4CollectionProps {
  template: TemplateType;
  theme?: TemplateTheme;
  photo?: ResumePhotoSettings | null;
  photoLayout: ResumePhotoLayout;
  data: ResumeData;
  showContactIcons?: boolean;
  additionalSectionLabels?: Partial<AdditionalSectionLabels>;
  sectionHeadings?: Partial<ResumeSectionHeadings>;
  experienceMetadataLabels?: ExperienceMetadataLabels;
  earlierExperienceLabel?: string;
}

/** Additional print-first designs adapted from open template references. */
export const ResumeA4Collection: React.FC<ResumeA4CollectionProps> = ({
  template,
  theme = 'default',
  photo,
  photoLayout,
  data,
  showContactIcons,
  additionalSectionLabels,
  sectionHeadings,
  experienceMetadataLabels,
  earlierExperienceLabel,
}) => {
  const className = `${styles.template} ${styles[template]}`;
  const colors = theme === 'default' ? undefined : TEMPLATE_THEME_COLORS[theme];
  const typeface = TEMPLATE_TYPEFACES[template];
  const style = {
    ...(colors
      ? {
          '--design-accent': colors.accent,
          '--design-panel': colors.panel,
          '--design-sidebar': colors.sidebar,
        }
      : {}),
    ...(typeface
      ? {
          '--header-font': typeface.header,
          '--body-font': typeface.body,
          ...(typeface.mono ? { '--resume-font-mono': typeface.mono } : {}),
        }
      : {}),
  } as React.CSSProperties;

  return (
    <div
      className={className}
      style={style}
      data-template-style={template}
      data-template-theme={theme}
      data-photo-bleed={TEMPLATE_PHOTO_FULL_BLEED_DESIGNS.has(template) ? 'true' : undefined}
      data-main-column={MAIN_COLUMN_RIGHT_DESIGNS.has(template) ? 'right' : 'left'}
    >
      {TWO_COLUMN_DESIGNS.has(template) ? (
        <ResumeTwoColumn
          template={template}
          data={data}
          showContactIcons={showContactIcons}
          additionalSectionLabels={additionalSectionLabels}
          sectionHeadings={sectionHeadings}
          experienceMetadataLabels={experienceMetadataLabels}
          earlierExperienceLabel={earlierExperienceLabel}
          photo={TEMPLATE_PHOTO_SIDEBAR_DESIGNS.has(template) ? photo : null}
          photoLayout={photoLayout}
        />
      ) : (
        <ResumeSingleColumn
          data={data}
          showContactIcons={showContactIcons}
          additionalSectionLabels={additionalSectionLabels}
          experienceMetadataLabels={experienceMetadataLabels}
          earlierExperienceLabel={earlierExperienceLabel}
          sectionOrder={
            template === 'junior-student-fresh'
              ? ['education', 'personalProjects', 'additional', 'summary', 'workExperience']
              : template === 'career-switcher'
                ? ['additional', 'summary', 'personalProjects', 'workExperience', 'education']
                : undefined
          }
        />
      )}
    </div>
  );
};
