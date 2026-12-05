'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ResumeBackdrop } from '@/components/resume/resume-backdrop';
import Resume, { type ResumeData } from '@/components/dashboard/resume-component';
import { useLanguage } from '@/lib/context/language-context';
import { PAGE_DIMENSIONS, getContentAreaPx, mmToPx } from '@/lib/constants/page-dimensions';
import { usePagination } from '@/components/preview/use-pagination';
import { DEFAULT_TEMPLATE_SETTINGS, type TemplateSettings } from '@/lib/types/template-settings';
import { useTranslations } from '@/lib/i18n';

type ResumePageThumbnailsProps = {
  resumeData: ResumeData;
  settings?: TemplateSettings | null;
};

export function ResumePageThumbnails({ resumeData, settings }: ResumePageThumbnailsProps) {
  const { t } = useTranslations();
  const { contentLanguage } = useLanguage();
  const measurementRef = useRef<HTMLDivElement>(null);
  const stripRef = useRef<HTMLDivElement>(null);
  const [stripSize, setStripSize] = useState({ width: 0, height: 0 });
  const pageSettings = useMemo(() => ({ ...DEFAULT_TEMPLATE_SETTINGS, ...settings }), [settings]);
  const measure = useCallback(() => {
    if (stripRef.current) {
      setStripSize({
        width: stripRef.current.clientWidth,
        height: stripRef.current.clientHeight,
      });
    }
  }, []);
  const { pages } = usePagination({
    pageSize: pageSettings.pageSize,
    margins: pageSettings.margins,
    measurementRef,
  });
  const pageDimensions = PAGE_DIMENSIONS[pageSettings.pageSize];
  const pageWidth = mmToPx(pageDimensions.width);
  const pageHeight = mmToPx(pageDimensions.height);
  const contentArea = getContentAreaPx(pageSettings.pageSize, pageSettings.margins);
  const visibleSettings = useMemo(
    () => ({ ...pageSettings, margins: { top: 0, bottom: 0, left: 0, right: 0 } }),
    [pageSettings]
  );
  const scale = Math.min(
    stripSize.height > 0 ? (stripSize.height - 12) / pageHeight : 0.2,
    stripSize.width > 0
      ? (stripSize.width - 12 * (pages.length - 1)) / pages.length / pageWidth
      : 0.2
  );
  const additionalSectionLabels = useMemo(
    () => ({
      technicalSkills: t('resume.additionalLabels.technicalSkills'),
      languages: t('resume.additionalLabels.languages'),
      certifications: t('resume.additionalLabels.certifications'),
      awards: t('resume.additionalLabels.awards'),
    }),
    [t]
  );
  const sectionHeadings = useMemo(
    () => ({
      summary: t('resume.sections.summary'),
      experience: t('resume.sections.experience'),
      education: t('resume.sections.education'),
      projects: t('resume.sections.projects'),
      certifications: t('resume.sections.certifications'),
      skills: t('resume.sections.skillsOnly'),
      languages: t('resume.sections.languages'),
      awards: t('resume.sections.awards'),
      links: t('resume.sections.links'),
      earlierExperience: t('resume.sections.earlierExperience'),
    }),
    [t]
  );
  const fallbackLabels = useMemo(() => ({ name: t('resume.defaults.name') }), [t]);

  useEffect(() => {
    measure();
    if (!stripRef.current) return;
    const observer = new ResizeObserver(measure);
    observer.observe(stripRef.current);
    return () => observer.disconnect();
  }, [measure]);

  return (
    <div className="relative h-[260px] w-full min-w-0">
      <div
        ref={measurementRef}
        className="pointer-events-none absolute -left-[10000px] top-0 opacity-0"
        style={{ width: contentArea.width }}
        aria-hidden="true"
        inert
      >
        <Resume
          resumeData={resumeData}
          settings={visibleSettings}
          locale={contentLanguage}
          additionalSectionLabels={additionalSectionLabels}
          sectionHeadings={sectionHeadings}
          fallbackLabels={fallbackLabels}
        />
      </div>

      <div
        ref={stripRef}
        className="flex h-full w-full items-center justify-center gap-3 overflow-hidden"
        aria-label={t('dashboard.myResumes')}
      >
        {pages.map((page) => (
          <div
            key={page.pageNumber}
            className="relative shrink-0 overflow-hidden border border-line bg-resume-page shadow-sw-card"
            style={{ width: pageWidth * scale, height: pageHeight * scale }}
            aria-hidden="true"
            inert
          >
            <div
              className="absolute left-0 top-0 origin-top-left"
              style={{ width: pageWidth, height: pageHeight, transform: `scale(${scale})` }}
            >
              <ResumeBackdrop theme={pageSettings.backgroundTheme} />
              <div
                className="absolute overflow-hidden"
                style={{
                  top: mmToPx(pageSettings.margins.top),
                  left: mmToPx(pageSettings.margins.left),
                  width: contentArea.width,
                  height:
                    mmToPx(pageDimensions.height) -
                    mmToPx(pageSettings.margins.top) -
                    mmToPx(pageSettings.margins.bottom),
                }}
              >
                <div
                  className="absolute left-0 right-0"
                  style={{ top: -page.contentOffset, width: contentArea.width }}
                >
                  <Resume
                    resumeData={resumeData}
                    settings={visibleSettings}
                    locale={contentLanguage}
                    additionalSectionLabels={additionalSectionLabels}
                    sectionHeadings={sectionHeadings}
                    fallbackLabels={fallbackLabels}
                  />
                </div>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
