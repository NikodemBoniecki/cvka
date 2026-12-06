import { describe, expect, it } from 'vitest';
import {
  TEMPLATE_OPTIONS,
  applyTemplatePreset,
  DEFAULT_TEMPLATE_SETTINGS,
  type TemplateSettings,
  normalizeTemplateType,
} from '@/lib/types/template-settings';

describe('template registration', () => {
  it('includes only the twenty current templates with non-empty metadata', () => {
    const ids = TEMPLATE_OPTIONS.map((t) => t.id);
    expect(ids).toEqual([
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

    for (const opt of TEMPLATE_OPTIONS) {
      expect(opt.name.length).toBeGreaterThan(0);
      expect(opt.description.length).toBeGreaterThan(0);
    }
  });

  it('has unique template ids', () => {
    const ids = TEMPLATE_OPTIONS.map((t) => t.id);
    expect(new Set(ids).size).toBe(ids.length);
  });
});

describe('applyTemplatePreset', () => {
  it('seeds signature fonts for current templates', () => {
    const minimal = applyTemplatePreset(DEFAULT_TEMPLATE_SETTINGS, 'ats-pure-minimal');
    expect(minimal.template).toBe('ats-pure-minimal');
    expect(minimal.fontSize.headerFont).toBe('sans-serif');
    expect(minimal.fontSize.bodyFont).toBe('sans-serif');

    const harvard = applyTemplatePreset(DEFAULT_TEMPLATE_SETTINGS, 'harvard-classic');
    expect(harvard.template).toBe('harvard-classic');
    expect(harvard.fontSize.headerFont).toBe('serif');
    expect(harvard.fontSize.bodyFont).toBe('serif');

    const editorial = applyTemplatePreset(DEFAULT_TEMPLATE_SETTINGS, 'studio-editorial');
    expect(editorial.template).toBe('studio-editorial');
    expect(editorial.fontSize.headerFont).toBe('serif');
    expect(editorial.fontSize.bodyFont).toBe('sans-serif');
  });

  it('leaves fonts untouched for templates without a preset', () => {
    const custom: TemplateSettings = {
      ...DEFAULT_TEMPLATE_SETTINGS,
      fontSize: {
        ...DEFAULT_TEMPLATE_SETTINGS.fontSize,
        headerFont: 'mono',
        bodyFont: 'mono',
      },
    };
    const startup = applyTemplatePreset(custom, 'startup-product');
    expect(startup.template).toBe('startup-product');
    expect(startup.fontSize.headerFont).toBe('mono');
    expect(startup.fontSize.bodyFont).toBe('mono');
  });

  it('preserves unrelated settings when applying a preset', () => {
    const custom: TemplateSettings = {
      ...DEFAULT_TEMPLATE_SETTINGS,
      pageSize: 'LETTER',
      compactMode: true,
    };
    const minimal = applyTemplatePreset(custom, 'ats-pure-minimal');
    expect(minimal.pageSize).toBe('LETTER');
    expect(minimal.compactMode).toBe(true);
    expect(minimal.margins).toEqual(custom.margins);
  });
});

describe('legacy template migration', () => {
  it('maps saved template IDs to the closest current design', async () => {
    expect(normalizeTemplateType('swiss-single')).toBe('harvard-classic');
    expect(normalizeTemplateType('vivid')).toBe('bold-creative-split');
    expect(normalizeTemplateType('modern-deedy')).toBe('compact-1-page-express');
    expect(normalizeTemplateType('not-a-template')).toBe('harvard-classic');
  });
});
