import React from 'react';
import { Mail, Phone, MapPin, Globe, Linkedin, Github, ExternalLink } from 'lucide-react';
import type {
  ResumeData,
  SectionMeta,
  AdditionalSectionLabels,
  Experience,
  ExperienceMetadataLabels,
} from '@/components/dashboard/resume-component';
import { getSortedSections } from '@/lib/utils/section-helpers';
import { formatDateRange } from '@/lib/utils';
import { groupSkills, isPlainSkillList } from '@/lib/utils/skill-groups';
import { DynamicResumeSection } from './dynamic-resume-section';
import { DescriptionList } from './description-list';
import { TagList } from './tag-list';
import { EarlierExperience, splitCondensed } from './earlier-experience';
import { RESUME_SECTION, RESUME_SECTION_TITLE, resumeItem } from './page-break-attrs';
import baseStyles from './styles/_base.module.css';
import styles from './styles/swiss-single.module.css';
import modernStyles from './styles/modern.module.css';

interface ResumeSingleColumnProps {
  earlierExperienceLabel?: string;
  data: ResumeData;
  showContactIcons?: boolean;
  additionalSectionLabels?: Partial<AdditionalSectionLabels>;
  experienceMetadataLabels?: ExperienceMetadataLabels;
  /** Modern variant: accent-coloured section titles and a name underline. */
  accent?: boolean;
  sectionOrder?: SectionMeta['key'][];
}

/**
 * Swiss Single-Column Resume Template
 *
 * Traditional full-width layout with sections stacked vertically.
 * Best for detailed experience descriptions and maximum content density.
 * With `accent`, renders the Modern template (see resume-modern.tsx).
 *
 * Section order: Determined by sectionMeta ordering
 */
export const ResumeSingleColumn: React.FC<ResumeSingleColumnProps> = ({
  data,
  showContactIcons = false,
  additionalSectionLabels,
  experienceMetadataLabels,
  earlierExperienceLabel,
  accent = false,
  sectionOrder,
}) => {
  const { personalInfo, summary, workExperience, education, personalProjects, additional } = data;
  const sectionTitleClass = accent
    ? modernStyles['section-title-accent']
    : baseStyles['resume-section-title'];

  // Get sorted visible sections
  const sortedSections = getSortedSections(data);
  const experienceMetadataText = (experience: Experience) =>
    [
      experience.workMode && experienceMetadataLabels?.workModes[experience.workMode],
      experience.employmentType &&
        experienceMetadataLabels?.employmentTypes[experience.employmentType],
    ]
      .filter(Boolean)
      .join(' · ');

  // Icon mapping for contact types
  const contactIcons: Record<string, React.ReactNode> = {
    Email: <Mail size={12} />,
    Phone: <Phone size={12} />,
    Location: <MapPin size={12} />,
    Website: <Globe size={12} />,
    LinkedIn: <Linkedin size={12} />,
    GitHub: <Github size={12} />,
  };

  // Helper function to render contact details
  const renderContactDetail = (label: string, value?: string, hrefPrefix: string = '') => {
    if (!value) return null;

    let finalHrefPrefix = hrefPrefix;
    const looksLikeUrl = /^(https?:\/\/|\/\/|www\.)|^[\w.-]+\.[a-z]{2,}(\/|$)/i.test(value);
    if (
      ([
        'Website',
        'LinkedIn',
        'GitHub',
        'Profile',
        'GitLab',
        'Behance',
        'Dribbble',
        'Instagram',
        'TikTok',
        'YouTube',
        'X',
        'ORCID',
        'Google Scholar',
        'ResearchGate',
      ].includes(label) ||
        looksLikeUrl) &&
      !value.startsWith('http') &&
      !value.startsWith('//')
    ) {
      finalHrefPrefix = 'https://';
    }

    const href = finalHrefPrefix + value;
    const isLink =
      finalHrefPrefix.startsWith('http') ||
      value.startsWith('http://') ||
      value.startsWith('https://') ||
      value.startsWith('//') ||
      finalHrefPrefix.startsWith('mailto:') ||
      finalHrefPrefix.startsWith('tel:');

    let displayText = value;
    if (isLink && label !== 'Data urodzenia') {
      displayText = value.replace(/^https?:\/\//, '').replace(/^www\./, '');
    }
    const knownLabels = [
      'Email',
      'Phone',
      'Location',
      'Website',
      'LinkedIn',
      'GitHub',
      'GitLab',
      'Behance',
      'Dribbble',
      'Instagram',
      'TikTok',
      'YouTube',
      'X',
      'ORCID',
      'Google Scholar',
      'ResearchGate',
      'WhatsApp',
      'Telegram',
    ];
    const showLabel =
      label === 'Data urodzenia' || label === 'Profile' || !knownLabels.includes(label);

    return (
      <span className="inline-flex items-center gap-1">
        {showContactIcons && contactIcons[label]}
        {showLabel && <span>{label}: </span>}
        {isLink ? (
          <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className={`${baseStyles['resume-link']} hover:underline`}
          >
            {displayText}
          </a>
        ) : (
          <span>{displayText}</span>
        )}
      </span>
    );
  };

  // Render a section based on its key
  const renderSection = (section: SectionMeta) => {
    switch (section.key) {
      case 'personalInfo':
        // Personal info is the header - handled separately
        return null;

      case 'summary':
        if (!summary) return null;
        return (
          <div key={section.id} {...RESUME_SECTION} className={baseStyles['resume-section']}>
            <h3 {...RESUME_SECTION_TITLE} className={sectionTitleClass}>
              {section.displayName}
            </h3>
            <p className={`text-justify ${baseStyles['resume-text']}`}>{summary}</p>
          </div>
        );

      case 'workExperience':
        if (!workExperience || workExperience.length === 0) return null;
        return (
          <div key={section.id} {...RESUME_SECTION} className={baseStyles['resume-section']}>
            <h3 {...RESUME_SECTION_TITLE} className={sectionTitleClass}>
              {section.displayName}
            </h3>
            <div className={baseStyles['resume-items']}>
              {splitCondensed(workExperience).full.map((exp) => (
                <div
                  key={exp.id}
                  {...resumeItem(exp.description)}
                  className={baseStyles['resume-item']}
                >
                  <div
                    className={`flex justify-between items-baseline ${baseStyles['resume-row-tight']}`}
                  >
                    <h4 className={baseStyles['resume-item-title']}>{exp.title}</h4>
                    <span className={`${baseStyles['resume-date']} ml-4`}>
                      {formatDateRange(exp.years)}
                    </span>
                  </div>
                  <div
                    className={`flex justify-between items-center ${baseStyles['resume-row']} ${baseStyles['resume-item-subtitle']}`}
                  >
                    <span>
                      {exp.company}
                      {experienceMetadataText(exp) && (
                        <span className={baseStyles['text-muted']}>
                          {' · '}
                          {experienceMetadataText(exp)}
                        </span>
                      )}
                    </span>
                    {exp.location && <span>{exp.location}</span>}
                  </div>
                  <DescriptionList items={exp.description} styles={exp.descriptionStyles} />
                </div>
              ))}
              {splitCondensed(workExperience).condensed.length > 0 && (
                <EarlierExperience
                  items={splitCondensed(workExperience).condensed}
                  label={earlierExperienceLabel}
                />
              )}
            </div>
          </div>
        );

      case 'personalProjects':
        if (!personalProjects || personalProjects.length === 0) return null;
        return (
          <div key={section.id} {...RESUME_SECTION} className={baseStyles['resume-section']}>
            <h3 {...RESUME_SECTION_TITLE} className={sectionTitleClass}>
              {section.displayName}
            </h3>
            <div className={baseStyles['resume-items']}>
              {personalProjects.map((project) => (
                <div
                  key={project.id}
                  {...resumeItem(project.description)}
                  className={baseStyles['resume-item']}
                >
                  <div
                    className={`flex justify-between items-baseline ${baseStyles['resume-row-tight']}`}
                  >
                    <div className="flex items-baseline gap-2">
                      <h4 className={baseStyles['resume-item-title']}>{project.name}</h4>
                      {(project.github || project.website) && (
                        <span className="flex gap-1.5">
                          {project.github && (
                            <a
                              href={
                                project.github.startsWith('http')
                                  ? project.github
                                  : `https://${project.github}`
                              }
                              target="_blank"
                              rel="noopener noreferrer"
                              className={baseStyles['resume-link-pill']}
                            >
                              <Github size={10} />
                              {project.github
                                .replace(/^https?:\/\//, '')
                                .replace(/^www\./, '')
                                .replace(/\/$/, '')}
                            </a>
                          )}
                          {project.website && (
                            <a
                              href={
                                project.website.startsWith('http')
                                  ? project.website
                                  : `https://${project.website}`
                              }
                              target="_blank"
                              rel="noopener noreferrer"
                              className={baseStyles['resume-link-pill']}
                            >
                              <ExternalLink size={10} />
                              {project.website
                                .replace(/^https?:\/\//, '')
                                .replace(/^www\./, '')
                                .replace(/\/$/, '')}
                            </a>
                          )}
                        </span>
                      )}
                    </div>
                    {project.years && (
                      <span className={`${baseStyles['resume-date']} ml-4`}>
                        {formatDateRange(project.years)}
                      </span>
                    )}
                  </div>
                  {project.role && (
                    <div
                      className={`${baseStyles['resume-row']} ${baseStyles['resume-item-subtitle']}`}
                    >
                      <span>{project.role}</span>
                    </div>
                  )}
                  {!project.condensed && (
                    <DescriptionList
                      items={project.description}
                      styles={project.descriptionStyles}
                    />
                  )}
                </div>
              ))}
            </div>
          </div>
        );

      case 'education':
        if (!education || education.length === 0) return null;
        return (
          <div key={section.id} {...RESUME_SECTION} className={baseStyles['resume-section']}>
            <h3 {...RESUME_SECTION_TITLE} className={sectionTitleClass}>
              {section.displayName}
            </h3>
            <div className={baseStyles['resume-items']}>
              {education.map((edu) => (
                <div key={edu.id} {...resumeItem()} className={baseStyles['resume-item']}>
                  <div
                    className={`flex justify-between items-baseline ${baseStyles['resume-row-tight']}`}
                  >
                    <h4 className={baseStyles['resume-item-title']}>{edu.institution}</h4>
                    <span className={`${baseStyles['resume-date']} ml-4`}>
                      {formatDateRange(edu.years)}
                    </span>
                  </div>
                  <div
                    className={`flex justify-between ${baseStyles['resume-item-subtitle']} ${baseStyles['resume-row-tight']}`}
                  >
                    <span>{edu.degree}</span>
                  </div>
                  {edu.description && (
                    <p className={baseStyles['resume-text-sm']}>{edu.description}</p>
                  )}
                </div>
              ))}
            </div>
          </div>
        );

      case 'additional':
        if (!additional) return null;
        return (
          <AdditionalSection
            key={section.id}
            additional={additional}
            displayName={section.displayName}
            labels={additionalSectionLabels}
            titleClassName={sectionTitleClass}
          />
        );

      default:
        // Custom section - render using DynamicResumeSection
        if (!section.isDefault) {
          return (
            <DynamicResumeSection
              key={section.id}
              sectionMeta={section}
              resumeData={data}
              titleClassName={sectionTitleClass}
              subtitleClassName={accent ? baseStyles['resume-meta'] : undefined}
            />
          );
        }
        return null;
    }
  };

  return (
    <div className={accent ? modernStyles.container : styles.container}>
      {/* Header Section - Centered Layout (always first) */}
      {personalInfo && (
        <header
          data-resume-header
          className={`text-center ${baseStyles['resume-header']}${accent ? '' : ' border-b'}`}
          style={accent ? undefined : { borderColor: 'var(--resume-border-primary)' }}
        >
          {/* Name - Centered */}
          {personalInfo.name && (
            <h1 className={`${baseStyles['resume-name']} tracking-tight uppercase mb-1`}>
              {personalInfo.name}
            </h1>
          )}

          {/* Decorative accent underline under name */}
          {accent && <div className={modernStyles['name-underline']} aria-hidden="true" />}

          {/* Title - Centered, below name */}
          {personalInfo.title && (
            <h2
              className={`${baseStyles['resume-title']} ${baseStyles['resume-meta']} tracking-wide uppercase ${accent ? 'mt-3 ' : ''}mb-3`}
            >
              {personalInfo.title}
            </h2>
          )}

          {/* Contact - Own line, centered */}
          <div
            className={`flex flex-wrap justify-center gap-x-1 gap-y-1 ${baseStyles['resume-meta']}`}
          >
            {renderContactDetail('Email', personalInfo.email, 'mailto:')}
            {personalInfo.phone && (
              <>
                <span className={baseStyles['text-muted']}>,</span>
                {renderContactDetail('Phone', personalInfo.phone, 'tel:')}
              </>
            )}
            {personalInfo.location && (
              <>
                <span className={baseStyles['text-muted']}>,</span>
                {renderContactDetail('Location', personalInfo.location)}
              </>
            )}
            {personalInfo.website && (
              <>
                <span className={baseStyles['text-muted']}>,</span>
                {renderContactDetail('Website', personalInfo.website)}
              </>
            )}
            {personalInfo.linkedin && (
              <>
                <span className={baseStyles['text-muted']}>,</span>
                {renderContactDetail('LinkedIn', personalInfo.linkedin)}
              </>
            )}
            {personalInfo.github && (
              <>
                <span className={baseStyles['text-muted']}>,</span>
                {renderContactDetail('GitHub', personalInfo.github)}
              </>
            )}
            {[
              ['Data urodzenia', personalInfo.dateOfBirth],
              ['GitLab', personalInfo.gitlab],
              ['Behance', personalInfo.behance],
              ['Dribbble', personalInfo.dribbble],
              ['Instagram', personalInfo.instagram],
              ['TikTok', personalInfo.tiktok],
              ['YouTube', personalInfo.youtube],
              ['X', personalInfo.x],
              ['ORCID', personalInfo.orcid],
              ['Google Scholar', personalInfo.googleScholar],
              ['ResearchGate', personalInfo.researchGate],
              ['WhatsApp', personalInfo.whatsapp],
              ['Telegram', personalInfo.telegram],
              ...(personalInfo.customFields ?? []).map(
                (field) => [field.label, field.value] as [string, string]
              ),
            ]
              .filter(
                (entry): entry is [string, string] =>
                  typeof entry[1] === 'string' && entry[1].trim() !== ''
              )
              .map(([label, value], index) => (
                <React.Fragment key={`${label}-${index}`}>
                  <span className={baseStyles['text-muted']}>,</span>
                  {renderContactDetail(label || 'Profile', value)}
                </React.Fragment>
              ))}
          </div>
        </header>
      )}

      {/* Render sections in order based on sectionMeta */}
      {(sectionOrder
        ? [...sortedSections].sort((a, b) => {
            const orderA = sectionOrder.indexOf(a.key);
            const orderB = sectionOrder.indexOf(b.key);
            return (
              (orderA < 0 ? sectionOrder.length : orderA) -
              (orderB < 0 ? sectionOrder.length : orderB)
            );
          })
        : sortedSections
      )
        .filter((section) => section.key !== 'personalInfo')
        .map((section) => renderSection(section))}
    </div>
  );
};

/**
 * Core skills section (hard and soft skills).
 */
const AdditionalSection: React.FC<{
  additional: ResumeData['additional'];
  displayName?: string;
  labels?: Partial<AdditionalSectionLabels>;
  titleClassName: string;
}> = ({ additional, displayName = 'Skills', labels, titleClassName }) => {
  if (!additional) return null;

  const { technicalSkills: rawTechnicalSkills = [], softSkills: rawSoftSkills = [] } = additional;

  // Drop blank/whitespace-only entries so empty lines (e.g. from editing in the
  // builder) never render in the resume or PDF (issue #763).
  // "Label: a, b" lines and "---" breaks lay the skills out in rows (see groupSkills).
  const skillRows = groupSkills(rawTechnicalSkills);
  const softSkills = rawSoftSkills.filter(
    (item): item is string => typeof item === 'string' && item.trim() !== ''
  );
  const softSkillRows = groupSkills(softSkills);
  const mergedLabels: Partial<AdditionalSectionLabels> = {
    technicalSkills: labels?.technicalSkills ?? 'Technical Skills:',
    softSkills: labels?.softSkills ?? 'Soft Skills:',
  };

  const hasContent = skillRows.length > 0 || softSkillRows.length > 0;

  if (!hasContent) return null;

  return (
    <div {...RESUME_SECTION} className={baseStyles['resume-section']}>
      <h3 {...RESUME_SECTION_TITLE} className={titleClassName}>
        {displayName}
      </h3>
      <div className={`${baseStyles['resume-stack']} ${baseStyles['resume-text-sm']}`}>
        {/* One page-break unit per skill row; only the first carries the label. */}
        {skillRows.map((row, index) => (
          <div key={index} {...resumeItem()} className="flex items-baseline">
            <span className="font-bold w-32 shrink-0">
              {index === 0 ? mergedLabels.technicalSkills : null}
            </span>
            {row.label ? (
              <span className="min-w-0">
                <span className="font-bold">{row.label}: </span>
                <TagList items={row.items} />
              </span>
            ) : (
              <TagList items={row.items} />
            )}
          </div>
        ))}
        {softSkillRows.length > 0 && (
          <div {...resumeItem()} className="flex items-baseline">
            <span className="w-32 shrink-0 font-bold">{mergedLabels.softSkills}</span>
            <span className="min-w-0">
              {isPlainSkillList(softSkillRows) ? (
                <TagList items={softSkillRows[0].items} />
              ) : (
                <span className="flex flex-col gap-1.5">
                  {softSkillRows.map((row, index) => (
                    <span key={index} className="block">
                      {row.label && <span className="font-bold">{row.label}: </span>}
                      <TagList items={row.items} />
                    </span>
                  ))}
                </span>
              )}
            </span>
          </div>
        )}
      </div>
    </div>
  );
};

export default ResumeSingleColumn;
