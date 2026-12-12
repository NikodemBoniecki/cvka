'use client';

import React, { useState } from 'react';
import {
  DndContext,
  closestCenter,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  DragEndEvent,
} from '@dnd-kit/core';
import {
  SortableContext,
  sortableKeyboardCoordinates,
  verticalListSortingStrategy,
} from '@dnd-kit/sortable';
import { Trash } from '@phosphor-icons/react';
import {
  ResumeData,
  PersonalInfo,
  SectionMeta,
  SectionType,
  CustomSection,
  CustomSectionItem,
} from '@/components/dashboard/resume-component';
import { PersonalInfoForm } from './forms/personal-info-form';
import { SummaryForm } from './forms/summary-form';
import { ExperienceForm } from './forms/experience-form';
import { EducationForm } from './forms/education-form';
import { ProjectsForm } from './forms/projects-form';
import { AdditionalForm } from './forms/additional-form';
import { SectionHeader } from './section-header';
import { GenericTextForm } from './forms/generic-text-form';
import { GenericItemForm } from './forms/generic-item-form';
import { GenericListForm } from './forms/generic-list-form';
import {
  formatCertificationEntry,
  parseCertificationEntry,
} from '@/components/resume/certification-link';
import { CopyFromResumeButton, type CopyOption } from './copy-from-resume-button';
import { AddSectionButton } from './add-section-dialog';
import { DraggableSectionWrapper } from './draggable-section-wrapper';
import {
  getSectionMeta,
  createCustomSection,
  createPresetSection,
  duplicateCustomSection,
  DEFAULT_SECTION_META,
  localizeDefaultSectionMeta,
} from '@/lib/utils/section-helpers';
import { useTranslations } from '@/lib/i18n';
import { Button } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { isLikelySoftSkill } from '@/lib/utils/skill-classifier';
import type { ResumeGdprConsent } from '@/lib/types/template-settings';

interface ResumeFormProps {
  resumeData: ResumeData;
  currentResumeId?: string | null;
  onUpdate: (data: ResumeData) => void;
  mobileCreate?: boolean;
  photoControl?: React.ReactNode;
  gdprConsent?: ResumeGdprConsent;
  onGdprConsentChange?: (value: ResumeGdprConsent) => void;
}

export const ResumeForm: React.FC<ResumeFormProps> = ({
  resumeData,
  currentResumeId = null,
  onUpdate,
  mobileCreate = false,
  photoControl,
  gdprConsent = 'current',
  onGdprConsentChange = () => undefined,
}) => {
  const { t } = useTranslations();
  const [confirmDeletePersonalInfo, setConfirmDeletePersonalInfo] = useState(false);

  // Get section metadata, falling back to defaults
  const allSections = getSectionMeta(resumeData);
  // Use getAllSections for form - shows ALL sections including hidden ones
  // (Hidden sections are editable but marked with visual indicator)
  const sortedAllSections = localizeDefaultSectionMeta(allSections, t).sort(
    (a, b) => a.order - b.order
  );

  // Handle section metadata updates
  const handleSectionMetaUpdate = (sections: SectionMeta[]) => {
    onUpdate({
      ...resumeData,
      sectionMeta: [
        ...sections,
        ...(resumeData.sectionMeta?.filter((section) => section.isDeleted) ?? []),
      ],
    });
  };

  const importSection = (section: SectionMeta, selected: CopyOption[]) => {
    if (!selected.length) return;
    const updated: ResumeData = { ...resumeData };
    const selectedFor = (group: string) => selected.filter((item) => item.group === group);
    const nextId = <T extends { id: number }>(items: T[]) =>
      Math.max(0, ...items.map((item) => item.id)) + 1;

    if (section.key === 'personalInfo') {
      const personalInfo = {
        ...resumeData.personalInfo,
        customFields: [...(resumeData.personalInfo?.customFields ?? [])],
      };
      selected.forEach((item) => {
        if (item.group === 'customFields') {
          const field = item.value as NonNullable<
            NonNullable<ResumeData['personalInfo']>['customFields']
          >[number];
          personalInfo.customFields?.push({
            ...field,
            id: `custom-${Date.now()}-${personalInfo.customFields.length}`,
          });
        } else {
          (personalInfo as Record<string, unknown>)[item.group] = item.value;
        }
      });
      updated.personalInfo = personalInfo;
    } else if (section.key === 'summary') {
      updated.summary = String(selected[0].value);
    } else if (section.key === 'workExperience') {
      const items = [...(resumeData.workExperience ?? [])];
      selectedFor('workExperience').forEach((item) => {
        items.push({
          ...(item.value as NonNullable<ResumeData['workExperience']>[number]),
          id: nextId(items),
        });
      });
      const pointGroups = new Map<
        string,
        {
          entry: NonNullable<ResumeData['workExperience']>[number];
          points: string[];
          styles: ('bullet' | 'plain')[];
        }
      >();
      selected
        .filter((item) => item.group.startsWith('experience-points:'))
        .forEach((item) => {
          const { entry, point, pointIndex } = item.value as {
            entry: NonNullable<ResumeData['workExperience']>[number];
            point: string;
            pointIndex: number;
          };
          const group = item.group;
          const value = pointGroups.get(group) ?? { entry, points: [], styles: [] };
          value.points.push(point);
          value.styles.push(entry.descriptionStyles?.[pointIndex] ?? 'bullet');
          pointGroups.set(group, value);
        });
      pointGroups.forEach(({ entry, points, styles }) => {
        items.push({ ...entry, id: nextId(items), description: points, descriptionStyles: styles });
      });
      updated.workExperience = items;
    } else if (section.key === 'education') {
      const items = [...(resumeData.education ?? [])];
      selectedFor('education').forEach((item) => {
        items.push({
          ...(item.value as NonNullable<ResumeData['education']>[number]),
          id: nextId(items),
        });
      });
      updated.education = items;
    } else if (section.key === 'personalProjects') {
      const items = [...(resumeData.personalProjects ?? [])];
      selectedFor('personalProjects').forEach((item) => {
        items.push({
          ...(item.value as NonNullable<ResumeData['personalProjects']>[number]),
          id: nextId(items),
        });
      });
      updated.personalProjects = items;
    } else if (section.key === 'additional') {
      const additional = { ...resumeData.additional };
      const uniqueSkills = (skills: string[]) => {
        const seen = new Set<string>();
        return skills.flatMap((skill) => {
          const value = skill.trim();
          const key = value.toLocaleLowerCase();
          if (!value || seen.has(key)) return [];
          seen.add(key);
          return [value];
        });
      };
      const existingTechnicalSkills = additional.technicalSkills ?? [];
      const existingSoftSkills = additional.softSkills ?? [];
      const copiedTechnicalSkills = selectedFor('technicalSkills').map((item) =>
        String(item.value)
      );
      const copiedSoftSkills = selectedFor('softSkills').map((item) => String(item.value));
      const softSkills = uniqueSkills([
        ...existingSoftSkills,
        ...existingTechnicalSkills.filter(isLikelySoftSkill),
        ...copiedSoftSkills,
        ...copiedTechnicalSkills.filter(isLikelySoftSkill),
      ]);
      const softSkillKeys = new Set(softSkills.map((skill) => skill.toLocaleLowerCase()));
      additional.technicalSkills = uniqueSkills([
        ...existingTechnicalSkills.filter((skill) => !isLikelySoftSkill(skill)),
        ...copiedTechnicalSkills.filter((skill) => !isLikelySoftSkill(skill)),
      ]).filter((skill) => !softSkillKeys.has(skill.toLocaleLowerCase()));
      additional.softSkills = softSkills;

      (['languages', 'certificationsTraining', 'awards'] as const).forEach((group) => {
        const incoming = selectedFor(group).map((item) => String(item.value));
        if (incoming.length) additional[group] = [...(additional[group] ?? []), ...incoming];
      });
      updated.additional = additional;
    } else if (
      section.key === 'preset:languages' ||
      section.key === 'preset:awards' ||
      section.key === 'preset:certificates' ||
      section.key === 'preset:projects'
    ) {
      const preset = section.key.slice('preset:'.length);
      const customSection = resumeData.customSections?.[section.key];

      if (customSection?.sectionType === 'stringList') {
        const sourceGroup = preset === 'languages' ? 'languages' : 'awards';
        const incoming = selected
          .filter((item) => item.group === sourceGroup || item.group === 'customStrings')
          .map((item) => String(item.value));
        updated.customSections = {
          ...resumeData.customSections,
          [section.key]: {
            ...customSection,
            strings: [...(customSection.strings ?? []), ...incoming],
          },
        };
      } else if (customSection?.sectionType === 'itemList') {
        const items = [...(customSection.items ?? [])];
        selected.forEach((item) => {
          if (item.group === 'customItems') {
            items.push({
              ...(item.value as NonNullable<CustomSection['items']>[number]),
              id: nextId(items),
            });
          } else if (preset === 'certificates' && item.group === 'certificationsTraining') {
            const parsed = parseCertificationEntry(String(item.value));
            items.push({
              id: nextId(items),
              title: parsed.name,
              url: parsed.url || undefined,
              description: [],
            });
          } else if (preset === 'projects' && item.group === 'personalProjects') {
            const project = item.value as NonNullable<ResumeData['personalProjects']>[number];
            items.push({
              id: nextId(items),
              title: project.name ?? '',
              subtitle: project.role || undefined,
              years: project.years,
              description: project.description ?? [],
              descriptionStyles: project.descriptionStyles,
            });
          }
        });
        updated.customSections = {
          ...resumeData.customSections,
          [section.key]: { ...customSection, items },
        };
      } else if (preset === 'projects') {
        const projects = [...(resumeData.personalProjects ?? [])];
        selected.forEach((item) => {
          if (item.group === 'personalProjects') {
            projects.push({
              ...(item.value as NonNullable<ResumeData['personalProjects']>[number]),
              id: nextId(projects),
            });
          }
        });
        updated.personalProjects = projects;
      } else {
        const group =
          preset === 'languages'
            ? 'languages'
            : preset === 'awards'
              ? 'awards'
              : 'certificationsTraining';
        const incoming = selected.flatMap((item) => {
          if (item.group === group || item.group === 'customStrings') return [String(item.value)];
          if (preset === 'certificates' && item.group === 'customItems') {
            const value = item.value as CustomSectionItem;
            return [formatCertificationEntry(value.title ?? '', value.url ?? '')];
          }
          return [];
        });
        const additional = { ...resumeData.additional };
        additional[group] = [...(additional[group] ?? []), ...incoming];
        updated.additional = additional;
      }
    } else {
      const existing = resumeData.customSections?.[section.key] ?? {
        sectionType: section.sectionType,
      };
      const custom = { ...existing };
      selected.forEach((item) => {
        if (item.group === 'customText') custom.text = String(item.value);
        if (item.group === 'customStrings')
          custom.strings = [...(custom.strings ?? []), String(item.value)];
        if (item.group === 'customItems') {
          const entries = [...(custom.items ?? [])];
          const value = item.value as NonNullable<typeof custom.items>[number];
          entries.push({ ...value, id: nextId(entries) });
          custom.items = entries;
        }
      });
      updated.customSections = { ...resumeData.customSections, [section.key]: custom };
    }

    onUpdate(updated);
  };

  // Handle adding a new custom section
  const handleAddSection = (
    displayName: string,
    sectionType: Exclude<SectionType, 'personalInfo'>,
    presetId?: string
  ) => {
    const defaultSectionId = presetId?.startsWith('default:')
      ? presetId.slice('default:'.length)
      : undefined;

    if (defaultSectionId) {
      const defaultSection = DEFAULT_SECTION_META.find(
        (section) => section.id === defaultSectionId
      );
      if (!defaultSection || allSections.some((section) => section.id === defaultSectionId)) return;

      const currentMeta = resumeData.sectionMeta?.length
        ? resumeData.sectionMeta
        : DEFAULT_SECTION_META;
      const nextOrder = Math.max(-1, ...allSections.map((section) => section.order)) + 1;
      onUpdate({
        ...resumeData,
        sectionMeta: [
          ...currentMeta.filter(
            (section) => !(section.id === defaultSectionId && section.isDeleted)
          ),
          { ...defaultSection, order: nextOrder, isVisible: true, isDeleted: false },
        ],
      });
      return;
    }

    const newSection = presetId
      ? createPresetSection(allSections, presetId, displayName, sectionType)
      : createCustomSection(allSections, displayName, sectionType);
    if (!newSection) return;

    // Initialize section metadata if not present
    const currentMeta = resumeData.sectionMeta?.length
      ? resumeData.sectionMeta
      : DEFAULT_SECTION_META;

    // Initialize custom section data
    const newCustomSection: CustomSection = {
      sectionType,
      text: sectionType === 'text' ? '' : undefined,
      items: sectionType === 'itemList' ? [] : undefined,
      strings: sectionType === 'stringList' ? [] : undefined,
    };

    let updatedAdditional = resumeData.additional;
    if (presetId) {
      const additional = { ...resumeData.additional };
      if (presetId === 'languages') {
        newCustomSection.strings = [...(additional.languages ?? [])];
        additional.languages = [];
        updatedAdditional = additional;
      } else if (presetId === 'certificates') {
        const existingEntries = additional.certificationsTraining ?? [];
        newCustomSection.items = existingEntries.map((entry, index) => {
          const parsed = parseCertificationEntry(entry);
          return {
            id: index + 1,
            title: parsed.name,
            url: parsed.url || undefined,
            description: [],
          };
        });
        additional.certificationsTraining = [];
        updatedAdditional = additional;
      } else if (presetId === 'awards') {
        newCustomSection.strings = [...(additional.awards ?? [])];
        additional.awards = [];
        updatedAdditional = additional;
      } else if (presetId === 'projects') {
        newCustomSection.items = (resumeData.personalProjects ?? []).map((project) => ({
          id: project.id,
          title: project.name,
          subtitle: project.role,
          years: project.years,
          description: project.description ?? [],
          descriptionStyles: project.descriptionStyles,
        }));
      }
    }

    onUpdate({
      ...resumeData,
      additional: updatedAdditional,
      sectionMeta: [...currentMeta, newSection],
      customSections: {
        ...resumeData.customSections,
        [newSection.key]: newCustomSection,
      },
    });
  };

  // Handler for section rename
  const handleRename = (sectionId: string, newName: string) => {
    const updatedSections = allSections.map((s) =>
      s.id === sectionId ? { ...s, displayName: newName } : s
    );
    handleSectionMetaUpdate(updatedSections);
  };

  // Handler for section delete
  const handleDelete = (sectionId: string) => {
    const section = allSections.find((s) => s.id === sectionId);
    if (!section) return;

    const deletedSectionMeta = resumeData.sectionMeta?.filter((item) => item.isDeleted) ?? [];

    if (section.isDefault) {
      const updatedSections = allSections.map((item) =>
        item.id === sectionId ? { ...item, isVisible: false, isDeleted: true } : item
      );
      const nextResumeData: ResumeData = {
        ...resumeData,
        sectionMeta: [...updatedSections, ...deletedSectionMeta],
      };

      switch (section.key) {
        case 'personalInfo':
          nextResumeData.personalInfo = undefined;
          break;
        case 'summary':
          nextResumeData.summary = '';
          break;
        case 'workExperience':
          nextResumeData.workExperience = [];
          break;
        case 'education':
          nextResumeData.education = [];
          break;
        case 'personalProjects':
          nextResumeData.personalProjects = [];
          break;
        case 'additional':
          nextResumeData.additional = {
            technicalSkills: [],
            softSkills: [],
            languages: [],
            certificationsTraining: [],
            awards: [],
          };
          break;
      }

      onUpdate(nextResumeData);
    } else {
      // For custom sections, remove from both sectionMeta and customSections
      const updatedSections = allSections.filter((s) => s.id !== sectionId);
      const updatedCustomSections = { ...resumeData.customSections };
      delete updatedCustomSections[section.key];

      const nextResumeData: ResumeData = {
        ...resumeData,
        sectionMeta: [...updatedSections, ...deletedSectionMeta],
        customSections: updatedCustomSections,
      };
      if (!resumeData.customSections?.[section.key]) {
        const additional = { ...resumeData.additional };
        if (section.key === 'preset:languages') additional.languages = [];
        if (section.key === 'preset:certificates') additional.certificationsTraining = [];
        if (section.key === 'preset:awards') additional.awards = [];
        if (section.key === 'preset:projects') nextResumeData.personalProjects = [];
        nextResumeData.additional = additional;
      }
      onUpdate(nextResumeData);
    }
  };

  // Handler for section visibility toggle
  const handleToggleVisibility = (sectionId: string) => {
    const updatedSections = allSections.map((s) =>
      s.id === sectionId ? { ...s, isVisible: !s.isVisible } : s
    );
    handleSectionMetaUpdate(updatedSections);
  };

  // Handler for moving section up
  const handleMoveUp = (sectionId: string) => {
    const sorted = [...allSections].sort((a, b) => a.order - b.order);
    const index = sorted.findIndex((s) => s.id === sectionId);
    if (index <= 0 || sorted[index - 1].id === 'personalInfo') return;

    const current = sorted[index];
    const above = sorted[index - 1];
    const updatedSections = allSections.map((s) => {
      if (s.id === current.id) return { ...s, order: above.order };
      if (s.id === above.id) return { ...s, order: current.order };
      return s;
    });
    handleSectionMetaUpdate(updatedSections);
  };

  // Handler for moving section down
  const handleMoveDown = (sectionId: string) => {
    const sorted = [...allSections].sort((a, b) => a.order - b.order);
    const index = sorted.findIndex((s) => s.id === sectionId);
    if (index < 0 || index >= sorted.length - 1) return;

    const current = sorted[index];
    const below = sorted[index + 1];
    const updatedSections = allSections.map((s) => {
      if (s.id === current.id) return { ...s, order: below.order };
      if (s.id === below.id) return { ...s, order: current.order };
      return s;
    });
    handleSectionMetaUpdate(updatedSections);
  };

  // Configure drag-and-drop sensors
  const sensors = useSensors(
    useSensor(PointerSensor),
    useSensor(KeyboardSensor, {
      coordinateGetter: sortableKeyboardCoordinates,
    })
  );

  // Handler for drag end event
  const handleDragEnd = (event: DragEndEvent) => {
    const { active, over } = event;

    if (!over || active.id === over.id) return;

    const sorted = [...allSections].sort((a, b) => a.order - b.order);
    const oldIndex = sorted.findIndex((s) => s.id === active.id);
    const newIndex = sorted.findIndex((s) => s.id === over.id);

    if (oldIndex === -1 || newIndex === -1) return;

    // Prevent moving above personalInfo
    if (sorted[newIndex].id === 'personalInfo') return;

    // Create new order by swapping the order values
    const updatedSections = allSections.map((section) => {
      if (section.id === active.id) {
        return { ...section, order: sorted[newIndex].order };
      }
      if (oldIndex < newIndex) {
        // Moving down: shift items up
        if (section.order > sorted[oldIndex].order && section.order <= sorted[newIndex].order) {
          return { ...section, order: section.order - 1 };
        }
      } else {
        // Moving up: shift items down
        if (section.order >= sorted[newIndex].order && section.order < sorted[oldIndex].order) {
          return { ...section, order: section.order + 1 };
        }
      }
      return section;
    });

    handleSectionMetaUpdate(updatedSections);
  };

  // Render default section forms
  const renderDefaultSection = (section: SectionMeta, isFirst: boolean, isLast: boolean) => {
    const isPersonalInfo = section.id === 'personalInfo';

    // Render content based on section key
    const renderContent = () => {
      switch (section.key) {
        case 'personalInfo':
          return (
            <PersonalInfoForm
              data={resumeData.personalInfo || ({} as PersonalInfo)}
              onChange={(data) => onUpdate({ ...resumeData, personalInfo: data })}
              mobileCreate={mobileCreate}
            />
          );

        case 'summary':
          return (
            <SummaryForm
              value={resumeData.summary || ''}
              onChange={(value) => onUpdate({ ...resumeData, summary: value })}
            />
          );

        case 'workExperience':
          return (
            <ExperienceForm
              data={resumeData.workExperience || []}
              onChange={(data) => onUpdate({ ...resumeData, workExperience: data })}
            />
          );

        case 'education':
          return (
            <EducationForm
              data={resumeData.education || []}
              onChange={(data) => onUpdate({ ...resumeData, education: data })}
            />
          );

        case 'personalProjects':
          return (
            <ProjectsForm
              data={resumeData.personalProjects || []}
              onChange={(data) => onUpdate({ ...resumeData, personalProjects: data })}
            />
          );

        case 'additional':
          return (
            <AdditionalForm
              data={
                resumeData.additional || {
                  technicalSkills: [],
                  softSkills: [],
                  languages: [],
                  certificationsTraining: [],
                  awards: [],
                }
              }
              onChange={(data) => onUpdate({ ...resumeData, additional: data })}
            />
          );

        default:
          return null;
      }
    };

    // PersonalInfo is special - render without wrapper
    if (isPersonalInfo) {
      return (
        <div className="space-y-4">
          <div className="flex justify-end gap-2">
            <CopyFromResumeButton
              section={section}
              currentResumeId={currentResumeId}
              onImport={(selected) => importSection(section, selected)}
            />
            <Button
              variant="ghost"
              size="icon-sm"
              className="text-destructive hover:text-destructive hover:bg-destructive-tint"
              onClick={() => setConfirmDeletePersonalInfo(true)}
              aria-label={t('builder.sectionHeader.deleteSection')}
              title={t('builder.sectionHeader.deleteSection')}
            >
              <Trash aria-hidden="true" />
            </Button>
          </div>
          {renderContent()}
          {mobileCreate && photoControl}
          <ConfirmDialog
            open={confirmDeletePersonalInfo}
            onOpenChange={setConfirmDeletePersonalInfo}
            title={t('builder.sectionHeader.deleteTitle')}
            description={t('builder.sectionHeader.deleteDescription', {
              name: section.displayName,
            })}
            confirmLabel={t('common.delete')}
            cancelLabel={t('common.cancel')}
            variant="danger"
            onConfirm={() => handleDelete(section.id)}
          />
        </div>
      );
    }

    // Other default sections get SectionHeader with visibility/reorder controls
    // The form components provide their own container styling
    return (
      <SectionHeader
        mobileCreate={mobileCreate}
        section={section}
        copyFromResume={
          <CopyFromResumeButton
            section={section}
            currentResumeId={currentResumeId}
            onImport={(selected) => importSection(section, selected)}
          />
        }
        onRename={(name) =>
          handleRename(
            section.id,
            name === section.displayName
              ? (allSections.find((item) => item.id === section.id)?.displayName ?? name)
              : name
          )
        }
        onDelete={() => handleDelete(section.id)}
        onMoveUp={() => handleMoveUp(section.id)}
        onMoveDown={() => handleMoveDown(section.id)}
        onToggleVisibility={() => handleToggleVisibility(section.id)}
        isFirst={isFirst}
        isLast={isLast}
        canDelete={true}
      >
        {renderContent()}
      </SectionHeader>
    );
  };

  // Render custom section forms
  const renderCustomSection = (section: SectionMeta, isFirst: boolean, isLast: boolean) => {
    const customSection = resumeData.customSections?.[section.key];
    const isLegacyPreset = section.key.startsWith('preset:') && !customSection;

    const updateCustomSection = (updates: Partial<CustomSection>) => {
      onUpdate({
        ...resumeData,
        customSections: {
          ...resumeData.customSections,
          [section.key]: {
            ...customSection,
            sectionType: section.sectionType,
            ...updates,
          } as CustomSection,
        },
      });
    };

    const renderContent = () => {
      if (isLegacyPreset && section.key === 'preset:projects') {
        return (
          <ProjectsForm
            data={resumeData.personalProjects ?? []}
            onChange={(personalProjects) =>
              onUpdate({
                ...resumeData,
                sectionMeta: resumeData.sectionMeta?.length ? resumeData.sectionMeta : allSections,
                personalProjects,
              })
            }
          />
        );
      }

      if (isLegacyPreset && section.key === 'preset:certificates') {
        const items = (resumeData.additional?.certificationsTraining ?? []).map((entry, index) => {
          const parsed = parseCertificationEntry(entry);
          return {
            id: index + 1,
            title: parsed.name,
            url: parsed.url || undefined,
            description: [],
          };
        });
        return (
          <GenericItemForm
            sectionKey={section.key}
            items={items}
            onChange={(updatedItems) =>
              onUpdate({
                ...resumeData,
                sectionMeta: [
                  ...allSections,
                  ...(resumeData.sectionMeta?.filter((item) => item.isDeleted) ?? []),
                ],
                additional: {
                  ...resumeData.additional,
                  certificationsTraining: [],
                },
                customSections: {
                  ...resumeData.customSections,
                  [section.key]: { sectionType: 'itemList', items: updatedItems },
                },
              })
            }
            itemLabel={t('builder.customSections.entryLabel')}
            addLabel={t('builder.customSections.addEntryLabel')}
          />
        );
      }

      if (
        isLegacyPreset &&
        (section.key === 'preset:languages' || section.key === 'preset:awards')
      ) {
        const field = section.key === 'preset:languages' ? 'languages' : 'awards';
        return (
          <GenericListForm
            items={resumeData.additional?.[field] ?? []}
            onChange={(strings) =>
              onUpdate({
                ...resumeData,
                sectionMeta: resumeData.sectionMeta?.length ? resumeData.sectionMeta : allSections,
                additional: { ...resumeData.additional, [field]: strings },
              })
            }
            label={t('builder.customSections.itemsLabel')}
            placeholder={t('builder.customSections.itemsPlaceholder')}
          />
        );
      }

      switch (section.sectionType) {
        case 'text':
          return (
            <GenericTextForm
              value={customSection?.text || ''}
              onChange={(value) => updateCustomSection({ text: value })}
              label={t('builder.customSections.contentLabel')}
              placeholder={t('builder.customSections.contentPlaceholder', {
                name: section.displayName,
              })}
            />
          );

        case 'itemList':
          return (
            <GenericItemForm
              // Scopes the item-level DndContext id to this section. Several
              // custom item-list sections can be on the page at once and each
              // needs its own id.
              sectionKey={section.key}
              items={customSection?.items || []}
              onChange={(items) => updateCustomSection({ items })}
              itemLabel={t('builder.customSections.entryLabel')}
              addLabel={t('builder.customSections.addEntryLabel')}
            />
          );

        case 'stringList':
          return (
            <GenericListForm
              items={customSection?.strings || []}
              onChange={(strings) => updateCustomSection({ strings })}
              label={t('builder.customSections.itemsLabel')}
              placeholder={t('builder.customSections.itemsPlaceholder')}
            />
          );

        default:
          return (
            <div className="text-steel">
              {t('builder.customSections.unknownSectionType', { type: section.sectionType })}
            </div>
          );
      }
    };

    return (
      <SectionHeader
        mobileCreate={mobileCreate}
        section={section}
        copyFromResume={
          <CopyFromResumeButton
            section={section}
            currentResumeId={currentResumeId}
            onImport={(selected) => importSection(section, selected)}
          />
        }
        onRename={(name) => handleRename(section.id, name)}
        onDelete={() => handleDelete(section.id)}
        onMoveUp={() => handleMoveUp(section.id)}
        onMoveDown={() => handleMoveDown(section.id)}
        onToggleVisibility={() => handleToggleVisibility(section.id)}
        // Only custom sections are duplicated whole; built-in sections keep
        // no Copy button (their entries can still be duplicated one by one).
        onDuplicate={() =>
          onUpdate(duplicateCustomSection(resumeData, section.id, t('builder.copySuffix')))
        }
        isFirst={isFirst}
        isLast={isLast}
        canDelete={true}
      >
        {renderContent()}
      </SectionHeader>
    );
  };

  return (
    <DndContext
      id="resume-sections"
      sensors={sensors}
      collisionDetection={closestCenter}
      onDragEnd={handleDragEnd}
    >
      <SortableContext
        items={sortedAllSections.map((s) => s.id)}
        strategy={verticalListSortingStrategy}
      >
        <div
          className="space-y-6 pb-20"
          data-manual-create-form={mobileCreate ? 'true' : undefined}
        >
          {sortedAllSections.map((section, index) => {
            const isFirst = index === 0 || section.id === 'personalInfo';
            const isLast = index === sortedAllSections.length - 1;
            const isPersonalInfo = section.id === 'personalInfo';

            const sectionContent = section.isDefault
              ? renderDefaultSection(section, isFirst, isLast)
              : renderCustomSection(section, isFirst, isLast);

            return (
              <DraggableSectionWrapper
                key={section.id}
                id={section.id}
                disabled={isPersonalInfo}
                hideHandleOnMobile={mobileCreate}
              >
                {sectionContent}
              </DraggableSectionWrapper>
            );
          })}

          <section
            data-manual-gdpr-section={mobileCreate ? 'true' : undefined}
            className="space-y-3 border border-line bg-white p-4 shadow-sw-nested"
          >
            <h3 className="font-mono text-xs font-bold uppercase tracking-wider text-ink-soft">
              {t('builder.formatting.gdpr.title')}
            </h3>
            <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
              <input
                type="checkbox"
                checked={gdprConsent !== 'none'}
                onChange={(event) => onGdprConsentChange(event.target.checked ? 'current' : 'none')}
                className="size-4 accent-ink"
              />
              {t('builder.formatting.gdpr.enable')}
            </label>
            {gdprConsent !== 'none' && (
              <div className="space-y-2">
                <label
                  htmlFor="resume-content-gdpr-scope"
                  className="block text-sm font-medium text-ink"
                >
                  {t('builder.formatting.gdpr.scope')}
                </label>
                <select
                  id="resume-content-gdpr-scope"
                  className="min-h-11 w-full border border-line bg-white px-3 py-2 text-sm"
                  value={gdprConsent}
                  onChange={(event) => onGdprConsentChange(event.target.value as ResumeGdprConsent)}
                >
                  <option value="current">{t('builder.formatting.gdpr.current')}</option>
                  <option value="current_future">
                    {t('builder.formatting.gdpr.currentFuture')}
                  </option>
                </select>
              </div>
            )}
          </section>

          {/* Add Section Button */}
          <AddSectionButton
            onAdd={handleAddSection}
            existingSectionKeys={allSections.map((section) => section.key)}
            mobileCreate={mobileCreate}
          />
        </div>
      </SortableContext>
    </DndContext>
  );
};
