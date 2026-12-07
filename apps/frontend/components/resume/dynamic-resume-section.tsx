import React from 'react';
import type {
  ResumeData,
  SectionMeta,
  CustomSection,
  CustomSectionItem,
} from '@/components/dashboard/resume-component';
import { formatDateRange } from '@/lib/utils';
import { DescriptionList } from './description-list';
import { CertificationLinkList, parseCertificationEntry } from './certification-link';
import { RESUME_SECTION, RESUME_SECTION_TITLE, resumeItem } from './page-break-attrs';
import baseStyles from './styles/_base.module.css';

interface DynamicResumeSectionProps {
  sectionMeta: SectionMeta;
  resumeData: ResumeData;
  titleClassName?: string;
  subtitleClassName?: string;
}

/** Whether a custom section has anything to render for its type. */
export function customSectionHasContent(
  sectionType: SectionMeta['sectionType'],
  customSection: CustomSection
): boolean {
  switch (sectionType) {
    case 'text':
      return Boolean(customSection.text?.trim());
    case 'itemList':
      return Boolean(customSection.items?.length);
    case 'stringList':
      return Boolean(customSection.strings?.length);
    default:
      return false;
  }
}

/**
 * DynamicResumeSection Component
 *
 * Renders custom sections in resume templates based on section type.
 * Uses the same CSS classes as built-in sections for consistent styling.
 */
export const DynamicResumeSection: React.FC<DynamicResumeSectionProps> = ({
  sectionMeta,
  resumeData,
  titleClassName = baseStyles['resume-section-title'],
  subtitleClassName = baseStyles['resume-item-subtitle'],
}) => {
  // Old resumes stored languages, certificates, awards and projects in their
  // shared sections. Treat those values as their own sections until the user
  // edits or removes them, without rewriting the saved resume on read.
  const customSection =
    resumeData.customSections?.[sectionMeta.key] ?? getLegacyPresetSection(sectionMeta, resumeData);

  if (!customSection) return null;

  if (!customSectionHasContent(sectionMeta.sectionType, customSection)) return null;

  return (
    <div {...RESUME_SECTION} className={baseStyles['resume-section']}>
      <h3 {...RESUME_SECTION_TITLE} className={titleClassName}>
        {sectionMeta.displayName}
      </h3>
      {renderContent(sectionMeta, customSection, subtitleClassName)}
    </div>
  );
};

function getLegacyPresetSection(
  sectionMeta: SectionMeta,
  resumeData: ResumeData
): CustomSection | undefined {
  switch (sectionMeta.key) {
    case 'preset:languages':
      return { sectionType: 'stringList', strings: resumeData.additional?.languages ?? [] };
    case 'preset:certificates':
      return {
        sectionType: 'itemList',
        items: (resumeData.additional?.certificationsTraining ?? []).map((entry, index) => {
          const parsed = parseCertificationEntry(entry);
          return {
            id: index + 1,
            title: parsed.name,
            url: parsed.url || undefined,
            description: [],
          };
        }),
      };
    case 'preset:awards':
      return { sectionType: 'stringList', strings: resumeData.additional?.awards ?? [] };
    case 'preset:projects':
      return {
        sectionType: 'itemList',
        items: (resumeData.personalProjects ?? []).map((project) => ({
          id: project.id,
          condensed: project.condensed,
          title: project.name,
          subtitle: project.role,
          years: project.years,
          description: project.description ?? [],
          descriptionStyles: project.descriptionStyles,
        })),
      };
    default:
      return undefined;
  }
}

/**
 * Render section content based on type
 */
function renderContent(
  sectionMeta: SectionMeta,
  customSection: CustomSection,
  subtitleClassName: string
) {
  switch (sectionMeta.sectionType) {
    case 'text':
      return <TextSectionContent text={customSection.text || ''} />;
    case 'itemList':
      return (
        <ItemListSectionContent
          items={customSection.items || []}
          subtitleClassName={subtitleClassName}
        />
      );
    case 'stringList':
      return (
        <StringListSectionContent
          strings={customSection.strings || []}
          certifications={sectionMeta.key === 'preset:certificates'}
        />
      );
    default:
      return null;
  }
}

/**
 * Text Section Content (like Summary)
 */
const TextSectionContent: React.FC<{ text: string }> = ({ text }) => {
  if (!text.trim()) return null;

  return <p className={`text-justify ${baseStyles['resume-text']}`}>{text}</p>;
};

/**
 * Item List Section Content (like Experience)
 */
const ItemListSectionContent: React.FC<{
  items: CustomSectionItem[];
  subtitleClassName: string;
}> = ({ items, subtitleClassName }) => {
  if (items.length === 0) return null;

  return (
    <div className={baseStyles['resume-items']}>
      {items.map((item) => {
        const url = getSafeExternalUrl(item.url);
        return (
          <div
            key={item.id}
            {...resumeItem(item.description)}
            className={baseStyles['resume-item']}
          >
            {/* Title and Years Row */}
            <div
              className={`flex justify-between items-baseline ${baseStyles['resume-row-tight']}`}
            >
              <h4 className={baseStyles['resume-item-title']}>
                {url ? (
                  <a
                    href={url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="underline underline-offset-2 decoration-current/40 hover:decoration-current"
                  >
                    {item.title}
                  </a>
                ) : (
                  item.title
                )}
              </h4>
              {item.years && (
                <span className={`${baseStyles['resume-meta-sm']} shrink-0 ml-4`}>
                  {formatDateRange(item.years)}
                </span>
              )}
            </div>

            {/* Subtitle and Location Row */}
            {(item.subtitle || item.location) && (
              <div
                className={`flex justify-between items-center ${baseStyles['resume-row']} ${subtitleClassName}`}
              >
                {item.subtitle && <span>{item.subtitle}</span>}
                {item.location && <span>{item.location}</span>}
              </div>
            )}

            {/* Description Points */}
            {!item.condensed && (
              <DescriptionList items={item.description} styles={item.descriptionStyles} />
            )}
          </div>
        );
      })}
    </div>
  );
};

function getSafeExternalUrl(value?: string): string | undefined {
  if (!value) return undefined;
  try {
    const url = new URL(value);
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.toString() : undefined;
  } catch {
    return undefined;
  }
}

/**
 * String List Section Content (like Skills)
 */
const StringListSectionContent: React.FC<{ strings: string[]; certifications?: boolean }> = ({
  strings,
  certifications = false,
}) => {
  if (strings.length === 0) return null;

  if (certifications) return <CertificationLinkList items={strings} />;
  return <div className={baseStyles['resume-text-sm']}>{strings.join(', ')}</div>;
};

export default DynamicResumeSection;
