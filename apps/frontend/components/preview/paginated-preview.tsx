'use client';

import React, { useRef, useState, useCallback, useEffect } from 'react';
import {
  MagnifyingGlassPlus,
  MagnifyingGlassMinus,
  Eye,
  EyeSlash,
  FileText,
} from '@phosphor-icons/react';
import { Button } from '@/components/ui/button';
import Resume, { type ResumeData } from '@/components/dashboard/resume-component';
import { type TemplateSettings } from '@/lib/types/template-settings';
import { PageContainer } from './page-container';
import { usePagination } from './use-pagination';
import { PAGE_DIMENSIONS, mmToPx, getContentAreaPx } from '@/lib/constants/page-dimensions';
import { useTranslations } from '@/lib/i18n';
import { useLanguage } from '@/lib/context/language-context';

interface PaginatedPreviewProps {
  resumeData: ResumeData;
  settings: TemplateSettings;
  showControls?: boolean;
  onPageCountChange?: (pageCount: number, isCalculating: boolean) => void;
  fitToAvailableWidth?: boolean;
  fitToAvailableHeight?: boolean;
  hideMarginsOnMobile?: boolean;
  hideMargins?: boolean;
  mobilePageLimit?: number;
  pageLayout?: 'vertical' | 'horizontal' | 'grid';
  fitPagesToWidth?: boolean;
  pagesPerRow?: number;
  transparentCanvas?: boolean;
}

const MIN_ZOOM = 0.4;
const MOBILE_MIN_ZOOM = 0.25;
const MAX_ZOOM = 1.5;
// Opening zoom, and the ceiling for automatic fitting in the preview panel.
const DEFAULT_ZOOM = 0.85;
const FIT_MIN_ZOOM = 0.2;
const ZOOM_STEP = 0.1;

/**
 * PaginatedPreview shows a WYSIWYG preview of the resume with actual page dimensions,
 * margin guides, and automatic pagination.
 */
export function PaginatedPreview({
  resumeData,
  settings,
  showControls = true,
  onPageCountChange,
  fitToAvailableWidth = false,
  fitToAvailableHeight = false,
  hideMarginsOnMobile = false,
  hideMargins = false,
  mobilePageLimit,
  pageLayout = 'vertical',
  fitPagesToWidth = false,
  pagesPerRow,
  transparentCanvas = false,
}: PaginatedPreviewProps) {
  const { t } = useTranslations();
  // Orders the CJK font fallback so the preview matches the generated PDF.
  const { contentLanguage } = useLanguage();
  const measurementRef = useRef<HTMLDivElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState(DEFAULT_ZOOM);
  const [isMobileViewport, setIsMobileViewport] = useState(false);
  const [showMargins, setShowMargins] = useState(false);
  const [autoZoom, setAutoZoom] = useState(true);
  const shouldFitToAvailableWidth = fitToAvailableWidth && isMobileViewport;
  const minZoom = shouldFitToAvailableWidth
    ? MOBILE_MIN_ZOOM
    : fitToAvailableHeight
      ? FIT_MIN_ZOOM
      : MIN_ZOOM;
  const resumeSettings: TemplateSettings = {
    ...settings,
    margins: { top: 0, bottom: 0, left: 0, right: 0 },
  };

  const additionalSectionLabels = React.useMemo(
    () => ({
      technicalSkills: t('resume.additionalLabels.technicalSkills'),
      softSkills: t('resume.additionalLabels.softSkills'),
      languages: t('resume.additionalLabels.languages'),
      certifications: t('resume.additionalLabels.certifications'),
      awards: t('resume.additionalLabels.awards'),
    }),
    [t]
  );
  const sectionHeadings = React.useMemo(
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
      experienceMetadata: {
        workModes: {
          onsite: t('resume.experienceMetadata.workModes.onsite'),
          hybrid: t('resume.experienceMetadata.workModes.hybrid'),
          remote: t('resume.experienceMetadata.workModes.remote'),
        },
        employmentTypes: {
          full_time: t('resume.experienceMetadata.employmentTypes.fullTime'),
          part_time: t('resume.experienceMetadata.employmentTypes.partTime'),
          internship: t('resume.experienceMetadata.employmentTypes.internship'),
          volunteer: t('resume.experienceMetadata.employmentTypes.volunteer'),
          b2b: t('resume.experienceMetadata.employmentTypes.b2b'),
          freelance: t('resume.experienceMetadata.employmentTypes.freelance'),
        },
      },
    }),
    [t]
  );
  const fallbackLabels = React.useMemo(
    () => ({
      name: t('resume.defaults.name'),
    }),
    [t]
  );

  const { pages, isCalculating } = usePagination({
    pageSize: settings.pageSize,
    margins: settings.margins,
    measurementRef,
  });
  const visiblePages =
    isMobileViewport && mobilePageLimit != null ? pages.slice(0, mobilePageLimit) : pages;
  const horizontalFit = pageLayout !== 'vertical' && fitPagesToWidth;

  useEffect(() => {
    const mediaQuery = window.matchMedia('(max-width: 767px)');
    const updateViewport = () => setIsMobileViewport(mediaQuery.matches);
    updateViewport();
    mediaQuery.addEventListener('change', updateViewport);
    return () => mediaQuery.removeEventListener('change', updateViewport);
  }, []);

  // Calculate auto-zoom to fit container width
  const calculateAutoZoom = useCallback(() => {
    if (!containerRef.current || !autoZoom) return;

    const horizontalPadding = shouldFitToAvailableWidth ? 0 : 48;
    const containerWidth = containerRef.current.clientWidth - horizontalPadding;
    const verticalPadding = shouldFitToAvailableWidth ? 0 : 48;
    const containerHeight = containerRef.current.clientHeight - verticalPadding - 16;
    const pageWidthPx = mmToPx(PAGE_DIMENSIONS[settings.pageSize].width);
    const pageHeightPx = mmToPx(PAGE_DIMENSIONS[settings.pageSize].height);
    const pageCount = horizontalFit
      ? Math.max(1, Math.min(visiblePages.length, pagesPerRow ?? visiblePages.length))
      : 1;
    const gaps = pageLayout !== 'vertical' ? 16 * Math.max(pageCount - 1, 0) : 0;
    const widthZoom = (containerWidth - gaps) / (pageWidthPx * pageCount);
    const heightZoom = fitToAvailableHeight ? containerHeight / pageHeightPx : MAX_ZOOM;
    const optimalZoom = Math.min(widthZoom, heightZoom, MAX_ZOOM);
    // Fit the requested panel dimensions, but never open larger than the default zoom.
    setZoom(Math.max(horizontalFit ? 0.18 : minZoom, Math.min(optimalZoom, DEFAULT_ZOOM)));
  }, [
    settings.pageSize,
    fitToAvailableHeight,
    autoZoom,
    minZoom,
    shouldFitToAvailableWidth,
    horizontalFit,
    pageLayout,
    pagesPerRow,
    visiblePages.length,
  ]);

  // Auto-zoom on mount and when page size changes
  useEffect(() => {
    calculateAutoZoom();
    const handleResize = () => calculateAutoZoom();
    window.addEventListener('resize', handleResize);
    const observer =
      typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(calculateAutoZoom);
    if (containerRef.current) observer?.observe(containerRef.current);
    return () => {
      window.removeEventListener('resize', handleResize);
      observer?.disconnect();
    };
  }, [calculateAutoZoom]);

  const handleZoomIn = () => {
    setAutoZoom(false);
    setZoom((z) => Math.min(z + ZOOM_STEP, MAX_ZOOM));
  };

  const handleZoomOut = () => {
    setAutoZoom(false);
    setZoom((z) => Math.max(z - ZOOM_STEP, minZoom));
  };

  const toggleMargins = () => setShowMargins((s) => !s);

  // Get content area dimensions for the hidden measurement container
  const contentArea = getContentAreaPx(settings.pageSize, settings.margins);

  useEffect(() => {
    onPageCountChange?.(pages.length, isCalculating);
  }, [isCalculating, onPageCountChange, pages.length]);

  return (
    <div className="flex h-full w-full min-w-0 flex-col overflow-hidden">
      {/* Controls bar */}
      {showControls && (
        <div className="flex items-center justify-between px-4 py-2 border-b border-steel bg-panel shrink-0">
          <div className="flex items-center gap-2">
            {/* Zoom controls */}
            <Button
              variant="ghost"
              size="icon-sm"
              onClick={handleZoomOut}
              disabled={zoom <= minZoom}
              className="hover:bg-panel-hover"
              aria-label={t('preview.zoomOut')}
              title={t('preview.zoomOut')}
            >
              <MagnifyingGlassMinus aria-hidden="true" />
            </Button>
            <span className="font-mono text-xs w-12 text-center text-ink-soft tabular-nums">
              {Math.round(zoom * 100)}%
            </span>
            <Button
              variant="ghost"
              size="icon-sm"
              onClick={handleZoomIn}
              disabled={zoom >= MAX_ZOOM}
              className="hover:bg-panel-hover"
              aria-label={t('preview.zoomIn')}
              title={t('preview.zoomIn')}
            >
              <MagnifyingGlassPlus aria-hidden="true" />
            </Button>

            <div
              aria-hidden="true"
              className={`w-px h-4 bg-steel mx-2 ${
                hideMargins ? 'hidden' : hideMarginsOnMobile ? 'hidden md:block' : ''
              }`}
            />

            {/* Margin toggle */}
            <Button
              variant={showMargins ? 'secondary' : 'ghost'}
              size="sm"
              onClick={toggleMargins}
              aria-pressed={showMargins}
              className={`hover:bg-panel-hover ${
                hideMargins ? 'hidden' : hideMarginsOnMobile ? 'hidden md:flex' : ''
              }`}
            >
              {showMargins ? <Eye aria-hidden="true" /> : <EyeSlash aria-hidden="true" />}
              <span className="font-mono text-xs uppercase">{t('preview.margins')}</span>
            </Button>
          </div>

          {/* Page count */}
          <div className="flex items-center gap-2 text-ink-soft">
            <FileText aria-hidden="true" className="size-4" />
            <span className="font-mono text-xs uppercase tabular-nums">
              {isCalculating
                ? t('preview.calculating')
                : pages.length === 1
                  ? t('preview.pageCountSingular', { count: pages.length })
                  : t('preview.pageCountPlural', { count: pages.length })}
            </span>
          </div>
        </div>
      )}

      {/* Scrollable preview area */}
      <div
        ref={containerRef}
        className={`min-h-0 min-w-0 w-full flex-1 overflow-auto ${transparentCanvas ? 'bg-transparent' : 'bg-panel-hover'} ${shouldFitToAvailableWidth ? 'p-0' : 'p-6'}`}
      >
        {/* Hidden measurement container - renders content at actual size */}
        <div
          ref={measurementRef}
          className="absolute opacity-0 pointer-events-none"
          style={{
            width: contentArea.width,
            left: -9999,
            top: 0,
          }}
          aria-hidden="true"
          // aria-hidden alone leaves the template's links tabbable; inert removes
          // them from the tab order without changing layout, so measuring is unaffected.
          inert
        >
          <Resume
            resumeData={resumeData}
            template={settings.template}
            settings={resumeSettings}
            locale={contentLanguage}
            additionalSectionLabels={additionalSectionLabels}
            sectionHeadings={sectionHeadings}
            fallbackLabels={fallbackLabels}
          />
        </div>

        {/* Visible pages */}
        <div
          className={
            pageLayout === 'grid'
              ? 'grid w-full min-w-0 items-start justify-center gap-4'
              : `flex ${pageLayout === 'horizontal' ? `${shouldFitToAvailableWidth ? 'w-full min-w-0 justify-start' : 'w-max min-w-full justify-center'} flex-row items-start gap-4` : 'flex-col items-center gap-4'}`
          }
          style={
            pageLayout === 'grid'
              ? {
                  gridTemplateColumns: `repeat(${Math.max(1, Math.min(visiblePages.length, pagesPerRow ?? visiblePages.length))}, max-content)`,
                }
              : undefined
          }
        >
          {visiblePages.map((page, index) => (
            <React.Fragment key={page.pageNumber}>
              {pageLayout === 'vertical' && index > 0 && (
                <div className="flex items-center gap-2 py-2">
                  <div aria-hidden="true" className="h-px w-8 bg-steel" />
                  <span className="font-mono text-xs text-ink-soft uppercase tracking-wider">
                    {t('preview.pageBreak')}
                  </span>
                  <div aria-hidden="true" className="h-px w-8 bg-steel" />
                </div>
              )}
              <PageContainer
                pageSize={settings.pageSize}
                margins={settings.margins}
                pageNumber={page.pageNumber}
                totalPages={pages.length}
                scale={zoom}
                showMarginGuides={showMargins}
                layout={pageLayout === 'vertical' ? 'vertical' : 'horizontal'}
                contentOffset={page.contentOffset}
                contentEnd={page.contentEnd}
              >
                <Resume
                  resumeData={resumeData}
                  template={settings.template}
                  settings={resumeSettings}
                  locale={contentLanguage}
                  additionalSectionLabels={additionalSectionLabels}
                  sectionHeadings={sectionHeadings}
                  fallbackLabels={fallbackLabels}
                />
              </PageContainer>
            </React.Fragment>
          ))}
        </div>
      </div>
    </div>
  );
}
