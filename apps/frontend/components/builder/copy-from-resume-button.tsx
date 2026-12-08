'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Copy, SpinnerGap } from '@phosphor-icons/react';
import type { ResumeData, SectionMeta } from '@/components/dashboard/resume-component';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { fetchResume, fetchResumeList, type ResumeListItem } from '@/lib/api/resume';
import { useTranslations } from '@/lib/i18n';
import { isLikelySoftSkill } from '@/lib/utils/skill-classifier';

interface CopyOption {
  id: string;
  label: string;
  detail?: string;
  value: unknown;
  group: string;
}

interface CopyFromResumeButtonProps {
  section: SectionMeta;
  currentResumeId: string | null;
  onImport: (selected: CopyOption[]) => void;
}

const PERSONAL_FIELDS = [
  'name',
  'title',
  'email',
  'phone',
  'location',
  'website',
  'linkedin',
  'github',
  'dateOfBirth',
  'gitlab',
  'behance',
  'dribbble',
  'instagram',
  'tiktok',
  'youtube',
  'x',
  'orcid',
  'googleScholar',
  'researchGate',
  'whatsapp',
  'telegram',
] as const;

const getOptions = (section: SectionMeta, data: ResumeData, t: (key: string) => string) => {
  const options: CopyOption[] = [];
  const addEntries = <T,>(group: string, entries: T[], getLabel: (value: T) => string) => {
    entries.forEach((value, index) => {
      options.push({ id: `${group}:${index}`, group, label: getLabel(value), value });
    });
  };

  if (section.key === 'personalInfo') {
    PERSONAL_FIELDS.forEach((field) => {
      const value = data.personalInfo?.[field];
      if (typeof value === 'string' && value.trim()) {
        options.push({ id: `personalInfo:${field}`, group: field, label: field, value });
      }
    });
    data.personalInfo?.customFields?.forEach((value, index) => {
      options.push({
        id: `personalInfo:custom:${index}`,
        group: 'customFields',
        label: value.label || value.id,
        detail: value.value,
        value,
      });
    });
  } else if (section.key === 'summary') {
    if (data.summary?.trim()) {
      options.push({ id: 'summary', group: 'summary', label: data.summary, value: data.summary });
    }
  } else if (section.key === 'workExperience') {
    (data.workExperience ?? []).forEach((entry, index) => {
      const heading =
        [entry.title, entry.company].filter(Boolean).join(' · ') ||
        t('builder.copyFromResume.untitled');
      if (entry.description?.length) {
        entry.description.forEach((point, pointIndex) => {
          if (!point.trim()) return;
          options.push({
            id: `experience-point:${index}:${pointIndex}`,
            group: `experience-points:${index}`,
            label: point,
            detail: heading,
            value: { entry, point, pointIndex },
          });
        });
      } else {
        options.push({
          id: `workExperience:${index}`,
          group: 'workExperience',
          label: heading,
          value: entry,
        });
      }
    });
  } else if (section.key === 'education') {
    addEntries(
      'education',
      data.education ?? [],
      (entry) =>
        [entry.degree, entry.institution].filter(Boolean).join(' · ') ||
        t('builder.copyFromResume.untitled')
    );
  } else if (section.key === 'personalProjects' || section.key === 'preset:projects') {
    addEntries(
      'personalProjects',
      data.personalProjects ?? [],
      (entry) => entry.name || t('builder.copyFromResume.untitled')
    );
  } else if (section.key === 'additional') {
    const technicalSkills = data.additional?.technicalSkills ?? [];
    const inferredSoftSkills = technicalSkills.filter(isLikelySoftSkill);
    const hardSkills = technicalSkills.filter((skill) => !isLikelySoftSkill(skill));
    addEntries(
      'technicalSkills',
      hardSkills,
      (entry) => `${t('resume.additional.technicalSkills')}: ${entry}`
    );
    addEntries(
      'softSkills',
      [...(data.additional?.softSkills ?? []), ...inferredSoftSkills],
      (entry) => `${t('resume.additional.softSkills')}: ${entry}`
    );

    const groups = [
      ['languages', 'resume.sections.languages'],
      ['certificationsTraining', 'resume.sections.certifications'],
      ['awards', 'resume.sections.awards'],
    ] as const;
    groups.forEach(([group, labelKey]) => {
      addEntries(group, data.additional?.[group] ?? [], (entry) => `${t(labelKey)}: ${entry}`);
    });
  } else if (section.key.startsWith('preset:')) {
    const preset = section.key.slice('preset:'.length);
    if (preset === 'certificates') {
      addEntries('certificationsTraining', data.additional?.certificationsTraining ?? [], String);
    } else if (preset === 'languages' || preset === 'awards') {
      addEntries(preset, data.additional?.[preset] ?? [], String);
    }
  }

  const sourceSection =
    data.sectionMeta?.find((candidate) => candidate.key === section.key) ??
    data.sectionMeta?.find((candidate) => candidate.id === section.id) ??
    data.sectionMeta?.find(
      (candidate) =>
        candidate.displayName === section.displayName &&
        candidate.sectionType === section.sectionType
    );
  const customKey = [sourceSection?.key, sourceSection?.id, section.key, section.id].find(
    (key) => key && data.customSections?.[key]
  );
  const custom = customKey ? data.customSections?.[customKey] : undefined;
  if (custom) {
    if (custom.text?.trim()) {
      options.push({
        id: 'custom:text',
        group: 'customText',
        label: custom.text,
        value: custom.text,
      });
    }
    custom.strings?.forEach((value, index) => {
      options.push({ id: `custom:string:${index}`, group: 'customStrings', label: value, value });
    });
    custom.items?.forEach((value, index) => {
      options.push({
        id: `custom:item:${index}`,
        group: 'customItems',
        label: value.title || t('builder.copyFromResume.untitled'),
        detail: [value.subtitle, value.url].filter(Boolean).join(' · ') || undefined,
        value,
      });
    });
  }

  return options;
};

export const CopyFromResumeButton: React.FC<CopyFromResumeButtonProps> = ({
  section,
  currentResumeId,
  onImport,
}) => {
  const { t } = useTranslations();
  const [open, setOpen] = useState(false);
  const [resumes, setResumes] = useState<ResumeListItem[]>([]);
  const [sourceId, setSourceId] = useState('');
  const [sourceData, setSourceData] = useState<ResumeData | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [loadingList, setLoadingList] = useState(false);
  const [loadingResume, setLoadingResume] = useState(false);
  const [error, setError] = useState('');
  const lastSelectedIndex = useRef<number | null>(null);
  const availableResumes = useMemo(
    () => resumes.filter((resume) => resume.resume_id !== currentResumeId),
    [currentResumeId, resumes]
  );
  const options = useMemo(
    () => (sourceData ? getOptions(section, sourceData, t) : []),
    [section, sourceData, t]
  );

  useEffect(() => {
    if (!open) return;
    let active = true;
    setLoadingList(true);
    setError('');
    fetchResumeList(true)
      .then((items) => {
        if (!active) return;
        setResumes(items);
        const firstId = items.find((item) => item.resume_id !== currentResumeId)?.resume_id ?? '';
        setSourceId(firstId);
      })
      .catch(() => {
        if (active) setError(t('builder.copyFromResume.loadFailed'));
      })
      .finally(() => {
        if (active) setLoadingList(false);
      });
    return () => {
      active = false;
    };
  }, [currentResumeId, open, t]);

  useEffect(() => {
    if (!open || !sourceId) {
      setSourceData(null);
      setSelectedIds([]);
      lastSelectedIndex.current = null;
      return;
    }
    let active = true;
    setLoadingResume(true);
    setError('');
    fetchResume(sourceId)
      .then((record) => {
        if (active) {
          setSourceData((record.processed_resume ?? record.raw_resume) as ResumeData);
          setSelectedIds([]);
          lastSelectedIndex.current = null;
        }
      })
      .catch(() => {
        if (active) setError(t('builder.copyFromResume.loadFailed'));
      })
      .finally(() => {
        if (active) setLoadingResume(false);
      });
    return () => {
      active = false;
    };
  }, [open, sourceId, t]);

  const toggleOptionAt = (option: CopyOption, index: number, shiftKey: boolean) => {
    const anchor = lastSelectedIndex.current;
    setSelectedIds((current) => {
      const shouldSelect = !current.includes(option.id);
      if (!shiftKey || anchor === null) {
        return shouldSelect
          ? [...current, option.id]
          : current.filter((value) => value !== option.id);
      }

      const start = Math.min(anchor, index);
      const end = Math.max(anchor, index);
      const rangeIds = new Set(options.slice(start, end + 1).map((item) => item.id));
      const next = shouldSelect
        ? [...current, ...rangeIds]
        : current.filter((value) => !rangeIds.has(value));
      return [...new Set(next)];
    });
    lastSelectedIndex.current = index;
  };

  const handleImport = () => {
    if (!sourceData) return;
    onImport(options.filter((option) => selectedIds.includes(option.id)));
    lastSelectedIndex.current = null;
    setOpen(false);
  };

  return (
    <>
      <Button
        variant="ghost"
        size="sm"
        className="text-steel hover:text-ink-soft"
        onClick={() => setOpen(true)}
      >
        <Copy aria-hidden="true" />
        {t('builder.copyFromResume.button')}
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent size="lg">
          <DialogHeader>
            <DialogTitle>
              {t('builder.copyFromResume.title', { section: section.displayName })}
            </DialogTitle>
          </DialogHeader>
          <DialogBody className="space-y-4">
            <label className="block space-y-2">
              <span className="font-mono text-xs uppercase tracking-wider text-steel">
                {t('builder.copyFromResume.sourceLabel')}
              </span>
              <select
                className="w-full border border-ink bg-canvas px-3 py-2 text-ink focus-visible:border-primary focus-visible:ring-1 focus-visible:ring-primary"
                value={sourceId}
                onChange={(event) => setSourceId(event.target.value)}
                disabled={loadingList || availableResumes.length === 0}
              >
                <option value="">{t('builder.copyFromResume.chooseSource')}</option>
                {availableResumes.map((resume) => (
                  <option key={resume.resume_id} value={resume.resume_id}>
                    {resume.title || resume.filename || resume.resume_id}
                  </option>
                ))}
              </select>
            </label>
            {error && (
              <p role="alert" className="text-sm text-warning">
                {error}
              </p>
            )}
            {loadingList || loadingResume ? (
              <div className="flex items-center gap-2 text-sm text-steel">
                <SpinnerGap className="animate-spin" aria-hidden="true" />
                {t('common.loading')}
              </div>
            ) : availableResumes.length === 0 ? (
              <p className="text-sm text-steel">{t('builder.copyFromResume.noSources')}</p>
            ) : sourceData && options.length === 0 ? (
              <p className="text-sm text-steel">{t('builder.copyFromResume.noContent')}</p>
            ) : (
              <div className="max-h-80 space-y-2 overflow-y-auto border border-ink p-3">
                <p className="mb-2 font-mono text-xs text-steel">
                  {t('builder.copyFromResume.shiftSelectHint')}
                </p>
                {options.map((option, index) => (
                  <label
                    key={option.id}
                    className="flex cursor-pointer gap-3 border-b border-line py-2 last:border-0"
                  >
                    <input
                      type="checkbox"
                      className="mt-1 accent-primary"
                      checked={selectedIds.includes(option.id)}
                      onChange={(event) =>
                        toggleOptionAt(
                          option,
                          index,
                          event.nativeEvent instanceof MouseEvent && event.nativeEvent.shiftKey
                        )
                      }
                    />
                    <span className="min-w-0 text-sm">
                      <span className="block break-words">{option.label}</span>
                      {option.detail && (
                        <span className="block text-xs text-steel">{option.detail}</span>
                      )}
                    </span>
                  </label>
                ))}
              </div>
            )}
            <div className="flex justify-end gap-3">
              <Button variant="outline" onClick={() => setOpen(false)}>
                {t('common.cancel')}
              </Button>
              <Button
                onClick={handleImport}
                disabled={!sourceData || selectedIds.length === 0 || loadingResume}
              >
                {t('builder.copyFromResume.copySelected', { count: selectedIds.length })}
              </Button>
            </div>
          </DialogBody>
        </DialogContent>
      </Dialog>
    </>
  );
};

export type { CopyOption };
