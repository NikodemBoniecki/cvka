import React from 'react';
import Image from 'next/image';
import { Github, ExternalLink } from 'lucide-react';
import type {
  ResumePhotoLayout,
  ResumePhotoSettings,
  TemplateType,
} from '@/lib/types/template-settings';
import { getResumePhotoCrop, TEMPLATE_PHOTO_LAYOUTS } from '@/lib/types/template-settings';
import type {
  Experience,
  ExperienceMetadataLabels,
  AdditionalSectionLabels,
  ResumeData,
  ResumeSectionHeadings,
} from '@/components/dashboard/resume-component';
import { getSortedSections, getSectionMeta } from '@/lib/utils/section-helpers';
import { formatDateRange } from '@/lib/utils';
import { groupSkills, isPlainSkillList } from '@/lib/utils/skill-groups';
import { DynamicResumeSection } from './dynamic-resume-section';
import { DescriptionList } from './description-list';
import { TagList } from './tag-list';
import { EarlierExperience, splitCondensed } from './earlier-experience';
import { ResumeContactDetails } from './resume-contact-details';
import { RESUME_SECTION, RESUME_SECTION_TITLE, resumeItem } from './page-break-attrs';
import baseStyles from './styles/_base.module.css';
import styles from './styles/swiss-two-column.module.css';

interface ResumeTwoColumnProps {
  earlierExperienceLabel?: string;
  template?: TemplateType;
  data: ResumeData;
  showContactIcons?: boolean;
  additionalSectionLabels?: Partial<AdditionalSectionLabels>;
  sectionHeadings?: Partial<ResumeSectionHeadings>;
  experienceMetadataLabels?: ExperienceMetadataLabels;
  photo?: ResumePhotoSettings | null;
  photoLayout?: ResumePhotoLayout;
}

/**
 * Swiss Two-Column Resume Template
 *
 * Two-column layout with experience-focused main column (left) and
 * supporting information sidebar (right).
 *
 * Main Column (62%): Summary, Experience, Projects, Certifications/Training, Custom Sections
 * Sidebar (38%): Education, Skills, Languages, Awards
 *
 * Best for technical roles with many projects, optimized for one-page resumes.
 */
export const ResumeTwoColumn: React.FC<ResumeTwoColumnProps> = ({
  template,
  data,
  showContactIcons = false,
  additionalSectionLabels,
  sectionHeadings,
  experienceMetadataLabels,
  earlierExperienceLabel,
  photo,
  photoLayout,
}) => {
  const { personalInfo, summary, workExperience, education, personalProjects, additional } = data;
  const activeTemplate = template ?? 'harvard-classic';
  const activePhotoLayout = photoLayout ?? TEMPLATE_PHOTO_LAYOUTS[activeTemplate];
  const photoCrop = getResumePhotoCrop(photo, activeTemplate);

  // Drop blank/whitespace-only entries so empty lines (e.g. from editing in the
  // builder) never render in the resume or PDF (issue #763).
  // "Label: a, b" lines and "---" breaks lay the skills out in rows (see groupSkills).
  const skillRows = groupSkills(additional?.technicalSkills ?? []);
  const softSkills =
    additional?.softSkills?.filter(
      (item): item is string => typeof item === 'string' && item.trim() !== ''
    ) ?? [];
  const softSkillRows = groupSkills(softSkills);
  const experienceMetadataText = (experience: Experience) =>
    [
      experience.workMode && experienceMetadataLabels?.workModes[experience.workMode],
      experience.employmentType &&
        experienceMetadataLabels?.employmentTypes[experience.employmentType],
    ]
      .filter(Boolean)
      .join(' · ');

  // Get sorted visible sections
  const sortedSections = getSortedSections(data);

  // Get all sections (including hidden) for visibility checks
  const allSections = getSectionMeta(data);

  const headingFallbacks: ResumeSectionHeadings = {
    summary: sectionHeadings?.summary ?? 'Summary',
    experience: sectionHeadings?.experience ?? 'Experience',
    education: sectionHeadings?.education ?? 'Education',
    projects: sectionHeadings?.projects ?? 'Projects',
    certifications: sectionHeadings?.certifications ?? 'Training & Certifications',
    skills: sectionHeadings?.skills ?? 'Skills',
    languages: sectionHeadings?.languages ?? 'Languages',
    awards: sectionHeadings?.awards ?? 'Awards',
    links: sectionHeadings?.links ?? 'Links',
  };

  // Get section display name from metadata
  const getSectionDisplayName = (sectionKey: string, fallback: string): string => {
    const section = sortedSections.find((s) => s.key === sectionKey);
    return section?.displayName || fallback;
  };

  // Check if a section is visible (use allSections, not sortedSections)
  const isSectionVisible = (sectionKey: string): boolean => {
    const section = allSections.find((s) => s.key === sectionKey);
    return section?.isVisible ?? false;
  };

  // Get custom sections (non-default)
  const customSections = sortedSections.filter((s) => !s.isDefault);

  return (
    <>
      {/* Header Section - Centered Layout */}
      {personalInfo && (
        <header
          data-resume-header
          className={`text-center ${baseStyles['resume-header']} border-b`}
          style={{ borderColor: 'var(--resume-border-primary)' }}
        >
          {/* Name - Centered */}
          {personalInfo.name && (
            <h1 className={`${baseStyles['resume-name']} tracking-tight uppercase mb-1`}>
              {personalInfo.name}
            </h1>
          )}

          {/* Title - Centered, below name */}
          {personalInfo.title && (
            <h2
              className={`${baseStyles['resume-title']} ${baseStyles['resume-meta']} tracking-wide uppercase mb-3`}
            >
              {personalInfo.title}
            </h2>
          )}

          <ResumeContactDetails personalInfo={personalInfo} showIcons={showContactIcons} />
        </header>
      )}

      {/* Sidebar floats beside main sections and releases their width when it ends. */}
      <div className={styles.grid}>
        {/* Sidebar content ends naturally before the main content does. */}
        <div className={styles.sidebarColumn}>
          {photo?.dataUrl && (
            <div
              data-resume-photo
              data-photo-mask={activePhotoLayout.mask}
              className="overflow-hidden"
              style={{
                width: '100%',
                maxWidth: activePhotoLayout.width,
                aspectRatio: `${activePhotoLayout.width} / ${activePhotoLayout.height}`,
              }}
            >
              <Image
                src={photo.dataUrl}
                alt={data.personalInfo?.name || 'Zdjęcie'}
                width={activePhotoLayout.width}
                height={activePhotoLayout.height}
                unoptimized
                draggable={false}
                className="block h-full w-full object-cover"
                style={{
                  transform: `scale(${photoCrop.zoom}) translate(${-photoCrop.cropX}%, ${-photoCrop.cropY}%)`,
                }}
              />
            </div>
          )}
          {/* Education Section */}
          {isSectionVisible('education') && education && education.length > 0 && (
            <div {...RESUME_SECTION} className={baseStyles['resume-section']}>
              <h3 {...RESUME_SECTION_TITLE} className={baseStyles['resume-section-title-sm']}>
                {getSectionDisplayName('education', headingFallbacks.education)}
              </h3>
              <div className={baseStyles['resume-stack']}>
                {education.map((edu) => (
                  <div key={edu.id} {...resumeItem()}>
                    <h4
                      className={`${baseStyles['resume-item-title-sm']} ${baseStyles['sidebar-text-wrap']}`}
                    >
                      {edu.institution}
                      {edu.years && (
                        <span
                          className={`font-normal ${baseStyles['resume-date']} ${baseStyles['text-muted']}`}
                        >
                          {' '}
                          | {formatDateRange(edu.years)}
                        </span>
                      )}
                    </h4>
                    <p className={baseStyles['resume-item-subtitle-sm']}>{edu.degree}</p>
                    {edu.description && (
                      <p className={`${baseStyles['resume-text-xs']} ${baseStyles['resume-meta']}`}>
                        {edu.description}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Skills Section */}
          {isSectionVisible('additional') && (skillRows.length > 0 || softSkills.length > 0) && (
            <div {...RESUME_SECTION} data-resume-skills className={baseStyles['resume-section']}>
              <h3 {...RESUME_SECTION_TITLE} className={baseStyles['resume-section-title-sm']}>
                {headingFallbacks.skills}
              </h3>
              {isPlainSkillList(skillRows) ? (
                <TagList items={skillRows[0].items} />
              ) : (
                <div className="flex flex-col gap-1.5">
                  {skillRows.map((row, rowIndex) => (
                    <div key={rowIndex} {...resumeItem()}>
                      {row.label && (
                        <p className={`${baseStyles['resume-text-xs']} font-bold mb-0.5`}>
                          {row.label}:
                        </p>
                      )}
                      <TagList items={row.items} />
                    </div>
                  ))}
                </div>
              )}
              {softSkillRows.length > 0 && (
                <div className="mt-2">
                  <p className={`${baseStyles['resume-text-xs']} mb-0.5 font-bold`}>
                    {additionalSectionLabels?.softSkills ?? 'Soft skills'}
                  </p>
                  {isPlainSkillList(softSkillRows) ? (
                    <TagList items={softSkillRows[0].items} />
                  ) : (
                    <div className="flex flex-col gap-1.5">
                      {softSkillRows.map((row, index) => (
                        <div key={index} {...resumeItem()}>
                          {row.label && (
                            <p className={`${baseStyles['resume-text-xs']} font-bold mb-0.5`}>
                              {row.label}:
                            </p>
                          )}
                          <TagList items={row.items} />
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Main content follows the floating sidebar. */}
        <div className={styles.mainColumn}>
          {/* Summary Section */}
          {isSectionVisible('summary') && summary && (
            <div {...RESUME_SECTION} className={baseStyles['resume-section']}>
              <h3 {...RESUME_SECTION_TITLE} className={baseStyles['resume-section-title']}>
                {getSectionDisplayName('summary', headingFallbacks.summary)}
              </h3>
              <p className={`text-justify ${baseStyles['resume-text-sm']}`}>{summary}</p>
            </div>
          )}

          {/* Experience Section */}
          {isSectionVisible('workExperience') && workExperience && workExperience.length > 0 && (
            <div {...RESUME_SECTION} className={baseStyles['resume-section']}>
              <h3 {...RESUME_SECTION_TITLE} className={baseStyles['resume-section-title']}>
                {getSectionDisplayName('workExperience', headingFallbacks.experience)}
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
                      <h4 className={baseStyles['resume-item-title-sm']}>{exp.title}</h4>
                      {exp.years && (
                        <span className={`${baseStyles['resume-date']} ml-2`}>
                          {formatDateRange(exp.years)}
                        </span>
                      )}
                    </div>

                    <div
                      className={`flex justify-between items-center ${baseStyles['resume-row-tight']} ${baseStyles['resume-item-subtitle-sm']}`}
                    >
                      <span>
                        {exp.company}
                        {exp.location && <> • {exp.location}</>}
                        {experienceMetadataText(exp) && <> • {experienceMetadataText(exp)}</>}
                      </span>
                    </div>

                    <DescriptionList
                      items={exp.description}
                      styles={exp.descriptionStyles}
                      textClassName={baseStyles['resume-text-xs']}
                    />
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
          )}

          {/* Projects Section */}
          {isSectionVisible('personalProjects') &&
            personalProjects &&
            personalProjects.length > 0 && (
              <div {...RESUME_SECTION} className={baseStyles['resume-section']}>
                <h3 {...RESUME_SECTION_TITLE} className={baseStyles['resume-section-title']}>
                  {getSectionDisplayName('personalProjects', headingFallbacks.projects)}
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
                        <div className="flex items-baseline gap-1.5">
                          <h4 className={baseStyles['resume-item-title-sm']}>{project.name}</h4>
                          {(project.github || project.website) && (
                            <span className="flex gap-1">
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
                                  <Github size={9} />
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
                                  <ExternalLink size={9} />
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
                          <span className={`${baseStyles['resume-date']} ml-2`}>
                            {formatDateRange(project.years)}
                          </span>
                        )}
                      </div>
                      {project.role && (
                        <div
                          className={`${baseStyles['resume-row-tight']} ${baseStyles['resume-item-subtitle-sm']}`}
                        >
                          <span>{project.role}</span>
                        </div>
                      )}
                      {!project.condensed && (
                        <DescriptionList
                          items={project.description}
                          styles={project.descriptionStyles}
                          textClassName={baseStyles['resume-text-xs']}
                        />
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}

          {/* Custom Sections - Main column */}
          {customSections.map((section) => (
            <DynamicResumeSection key={section.id} sectionMeta={section} resumeData={data} />
          ))}
        </div>
      </div>
    </>
  );
};

export default ResumeTwoColumn;
