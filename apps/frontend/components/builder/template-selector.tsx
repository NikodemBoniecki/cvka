'use client';

import React from 'react';
import {
  type TemplateType,
  TEMPLATE_OPTIONS,
  A4_COLLECTION_TEMPLATES,
  isTwoColumnTemplate,
} from '@/lib/types/template-settings';

interface TemplateSelectorProps {
  value: TemplateType;
  onChange: (template: TemplateType) => void;
}

/**
 * Template Selector Component
 *
 * Visual thumbnail buttons for selecting resume templates.
 * Swiss design: Square corners, high contrast, monospace labels.
 */
export const TemplateSelector: React.FC<TemplateSelectorProps> = ({ value, onChange }) => {
  return (
    <div className="flex flex-wrap gap-3">
      {TEMPLATE_OPTIONS.map((template) => (
        <button
          key={template.id}
          type="button"
          onClick={() => onChange(template.id)}
          aria-pressed={value === template.id}
          className={`group flex flex-col items-center p-3 border border-line bg-white transition-colors focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-4 focus-visible:ring-offset-canvas ${
            value === template.id
              ? 'outline-2 outline-offset-2 outline-ink'
              : 'hover:bg-canvas focus-visible:outline-none'
          }`}
          title={template.description}
        >
          {/* Template Thumbnail */}
          <div className="mb-2">
            <TemplateThumbnail type={template.id} isActive={value === template.id} />
          </div>

          {/* Template Name */}
          <span
            className={`font-mono text-xs uppercase tracking-wider font-bold ${
              value === template.id ? 'text-ink' : 'text-ink-soft'
            }`}
          >
            {template.name}
          </span>
        </button>
      ))}
    </div>
  );
};

/**
 * Template Thumbnail
 *
 * Visual representation of each template layout
 * Exported for use in FormattingControls
 */
interface TemplateThumbnailProps {
  type: TemplateType;
  isActive: boolean;
}

export const TemplateThumbnail: React.FC<TemplateThumbnailProps> = ({ type, isActive }) => {
  const lineColor = isActive ? 'bg-primary' : 'bg-canvas';
  const borderColor = isActive ? 'border-primary' : 'border-canvas';
  const accentColor = isActive ? 'bg-primary/70' : 'bg-primary/50';

  if (A4_COLLECTION_TEMPLATES.has(type)) {
    const isTwoColumn = isTwoColumnTemplate(type);
    const isBanner = [
      'executive-c-level',
      'bold-creative-split',
      'warsaw-corporate-navy',
      'tech-data-slate',
      'junior-student-fresh',
      'horeca-retail-friendly',
      'fachowiec-techniczny',
    ].includes(type);
    const isCentered = type === 'harvard-classic' || type === 'academic-medical';
    return (
      <div
        className={`w-16 h-20 border ${borderColor} bg-resume-page p-2 flex flex-col gap-1`}
        aria-hidden="true"
      >
        <div
          className={`flex flex-col gap-1 ${isCentered ? 'items-center' : 'items-start'} ${isBanner ? 'bg-primary/10 -mx-1 -mt-1 px-1 pt-1 pb-1' : ''}`}
        >
          <div className={`h-1.5 ${lineColor} ${isCentered ? 'w-2/3' : 'w-3/4'}`} />
          <div className={`h-0.5 ${accentColor} ${isCentered ? 'w-1/2' : 'w-2/3'}`} />
        </div>
        <div className={`flex-1 flex gap-1 mt-1 ${isTwoColumn ? '' : 'flex-col'}`}>
          <div className={`${isTwoColumn ? 'w-2/3' : 'w-full'} space-y-1`}>
            <div className={`h-0.5 ${accentColor} w-2/5`} />
            <div className={`h-0.5 ${lineColor} w-full opacity-70`} />
            <div className={`h-0.5 ${lineColor} w-5/6 opacity-50`} />
            <div className={`h-0.5 ${lineColor} w-4/6 opacity-50`} />
            <div className="h-0.5" />
            <div className={`h-0.5 ${accentColor} w-1/3`} />
            <div className={`h-0.5 ${lineColor} w-5/6 opacity-50`} />
          </div>
          {isTwoColumn && (
            <div className="w-1/3 border-l border-primary/30 pl-1 space-y-1">
              <div className={`h-0.5 ${accentColor} w-full`} />
              <div className={`h-0.5 ${lineColor} w-4/5 opacity-60`} />
              <div className={`h-0.5 ${lineColor} w-3/5 opacity-50`} />
              <div className="h-1" />
              <div className={`h-0.5 ${accentColor} w-4/5`} />
              <div className={`h-0.5 ${lineColor} w-full opacity-50`} />
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <div
      className={`w-16 h-20 border ${borderColor} bg-resume-page p-2 flex flex-col gap-1`}
      aria-hidden="true"
    >
      <div className={`h-1.5 ${lineColor} w-3/4`} />
      <div className={`h-0.5 ${accentColor} w-1/2`} />
      <div className="flex-1 space-y-1 mt-1">
        <div className={`h-0.5 ${lineColor} w-full opacity-70`} />
        <div className={`h-0.5 ${lineColor} w-5/6 opacity-50`} />
        <div className={`h-0.5 ${lineColor} w-4/6 opacity-50`} />
      </div>
    </div>
  );
};

export default TemplateSelector;
