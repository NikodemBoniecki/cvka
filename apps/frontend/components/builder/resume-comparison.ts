import type { ResumeData } from '@/components/dashboard/resume-component';
import type { ResumeJobDescription } from '@/lib/api/resume';

export interface ResumeChange {
  section: string;
  item: string;
  field: string;
  before: string;
  after: string;
  kind: 'changed' | 'added' | 'removed';
}

const SECTION_LABELS: Record<string, string> = {
  personalInfo: 'Dane kontaktowe',
  summary: 'Podsumowanie',
  workExperience: 'Doświadczenie',
  education: 'Edukacja',
  personalProjects: 'Projekty',
  additional: 'Umiejętności i pozostałe',
  customSections: 'Sekcje dodatkowe',
};

const FIELD_LABELS: Record<string, string> = {
  name: 'Imię i nazwisko',
  title: 'Stanowisko',
  email: 'E-mail',
  phone: 'Telefon',
  location: 'Lokalizacja',
  website: 'Strona WWW',
  linkedin: 'LinkedIn',
  github: 'GitHub',
  description: 'Podpunkt',
  years: 'Daty',
  company: 'Firma',
  institution: 'Uczelnia',
  degree: 'Stopień / kierunek',
  role: 'Rola',
  technicalSkills: 'Umiejętności techniczne',
  languages: 'Języki',
  certificationsTraining: 'Certyfikaty i szkolenia',
  awards: 'Nagrody',
};

function display(value: unknown): string {
  if (typeof value === 'string') return value.trim();
  if (typeof value === 'number') return String(value);
  if (Array.isArray(value)) return value.map(display).filter(Boolean).join('\n');
  if (value && typeof value === 'object') {
    return Object.entries(value)
      .filter(([key]) => key !== 'id' && key !== 'descriptionStyles')
      .map(([key, child]) => `${FIELD_LABELS[key] ?? key}: ${display(child)}`)
      .filter((line) => !line.endsWith(': '))
      .join('\n');
  }
  return '';
}

function compareValue(
  changes: ResumeChange[],
  section: string,
  item: string,
  field: string,
  beforeValue: unknown,
  afterValue: unknown
) {
  const before = display(beforeValue);
  const after = display(afterValue);
  if (before === after) return;
  changes.push({
    section: SECTION_LABELS[section] ?? section,
    item,
    field,
    before,
    after,
    kind: before ? (after ? 'changed' : 'removed') : 'added',
  });
}

function compareSequence(
  changes: ResumeChange[],
  section: string,
  item: string,
  field: string,
  beforeItems: unknown[],
  afterItems: unknown[]
) {
  const before = beforeItems.map(display);
  const after = afterItems.map(display);
  const rows = Array.from({ length: before.length + 1 }, () =>
    Array<number>(after.length + 1).fill(0)
  );
  for (let oldIndex = before.length - 1; oldIndex >= 0; oldIndex -= 1) {
    for (let newIndex = after.length - 1; newIndex >= 0; newIndex -= 1) {
      rows[oldIndex][newIndex] =
        before[oldIndex] === after[newIndex]
          ? rows[oldIndex + 1][newIndex + 1] + 1
          : Math.max(rows[oldIndex + 1][newIndex], rows[oldIndex][newIndex + 1]);
    }
  }

  const anchors: Array<[number, number]> = [];
  let oldIndex = 0;
  let newIndex = 0;
  while (oldIndex < before.length && newIndex < after.length) {
    if (before[oldIndex] === after[newIndex]) {
      anchors.push([oldIndex++, newIndex++]);
    } else if (rows[oldIndex + 1][newIndex] >= rows[oldIndex][newIndex + 1]) {
      oldIndex += 1;
    } else {
      newIndex += 1;
    }
  }

  const emitBlock = (oldEnd: number, newEnd: number) => {
    const paired = Math.min(oldEnd - oldIndex, newEnd - newIndex);
    for (let offset = 0; offset < paired; offset += 1) {
      compareValue(
        changes,
        section,
        item,
        `${field} · podpunkt ${oldIndex + offset + 1}`,
        beforeItems[oldIndex + offset],
        afterItems[newIndex + offset]
      );
    }
    for (let index = oldIndex + paired; index < oldEnd; index += 1) {
      compareValue(
        changes,
        section,
        item,
        `${field} · podpunkt ${index + 1}`,
        beforeItems[index],
        undefined
      );
    }
    for (let index = newIndex + paired; index < newEnd; index += 1) {
      compareValue(
        changes,
        section,
        item,
        `${field} · podpunkt ${index + 1}`,
        undefined,
        afterItems[index]
      );
    }
  };

  for (const [anchorOld, anchorNew] of anchors) {
    emitBlock(anchorOld, anchorNew);
    oldIndex = anchorOld + 1;
    newIndex = anchorNew + 1;
  }
  emitBlock(before.length, after.length);
}

function compareObject(
  changes: ResumeChange[],
  section: string,
  item: string,
  before: Record<string, unknown>,
  after: Record<string, unknown>,
  ignored: string[] = []
) {
  const keys = new Set([...Object.keys(before), ...Object.keys(after)]);
  for (const key of keys) {
    if (ignored.includes(key) || key === 'descriptionStyles') continue;
    const oldValue = before[key];
    const newValue = after[key];
    if (Array.isArray(oldValue) || Array.isArray(newValue)) {
      const oldItems = Array.isArray(oldValue) ? oldValue : [];
      const newItems = Array.isArray(newValue) ? newValue : [];
      compareSequence(changes, section, item, FIELD_LABELS[key] ?? key, oldItems, newItems);
    } else {
      compareValue(changes, section, item, FIELD_LABELS[key] ?? key, oldValue, newValue);
    }
  }
}

function compareEntries(
  changes: ResumeChange[],
  section: 'workExperience' | 'education' | 'personalProjects',
  before: Array<Record<string, unknown>>,
  after: Array<Record<string, unknown>>,
  titleKey: string
) {
  const currentById = new Map(after.map((entry, index) => [String(entry.id ?? index), entry]));
  const oldIds = new Set<string>();
  before.forEach((entry, index) => {
    const id = String(entry.id ?? index);
    oldIds.add(id);
    const current = currentById.get(id);
    const item = display(entry[titleKey]) || `${SECTION_LABELS[section]} ${index + 1}`;
    if (current) compareObject(changes, section, item, entry, current, ['id']);
    else compareValue(changes, section, item, 'Cały wpis', entry, undefined);
  });
  after.forEach((entry, index) => {
    const id = String(entry.id ?? index);
    if (!oldIds.has(id)) {
      const item = display(entry[titleKey]) || `${SECTION_LABELS[section]} ${index + 1}`;
      compareValue(changes, section, item, 'Cały wpis', undefined, entry);
    }
  });
}

export function getResumeChanges(before: ResumeData, after: ResumeData): ResumeChange[] {
  const changes: ResumeChange[] = [];
  compareObject(
    changes,
    'personalInfo',
    'Dane osobowe',
    (before.personalInfo ?? {}) as Record<string, unknown>,
    (after.personalInfo ?? {}) as Record<string, unknown>
  );
  compareValue(changes, 'summary', 'Podsumowanie', 'Treść', before.summary, after.summary);
  compareEntries(
    changes,
    'workExperience',
    (before.workExperience ?? []) as unknown as Array<Record<string, unknown>>,
    (after.workExperience ?? []) as unknown as Array<Record<string, unknown>>,
    'title'
  );
  compareEntries(
    changes,
    'education',
    (before.education ?? []) as unknown as Array<Record<string, unknown>>,
    (after.education ?? []) as unknown as Array<Record<string, unknown>>,
    'institution'
  );
  compareEntries(
    changes,
    'personalProjects',
    (before.personalProjects ?? []) as unknown as Array<Record<string, unknown>>,
    (after.personalProjects ?? []) as unknown as Array<Record<string, unknown>>,
    'name'
  );
  const beforeAdditional = (before.additional ?? {}) as Record<string, unknown>;
  const afterAdditional = (after.additional ?? {}) as Record<string, unknown>;
  compareObject(changes, 'additional', 'Dodatkowe informacje', beforeAdditional, afterAdditional);
  const beforeCustom = before.customSections ?? {};
  const afterCustom = after.customSections ?? {};
  for (const key of new Set([...Object.keys(beforeCustom), ...Object.keys(afterCustom)])) {
    compareValue(
      changes,
      'customSections',
      key,
      'Treść sekcji',
      beforeCustom[key],
      afterCustom[key]
    );
  }
  return changes;
}

const RESPONSIBILITY_HEADINGS =
  /^(?:tw[oó]j\s+zakres\s+obowi[aą]zk[oó]w|zakres\s+obowi[aą]zk[oó]w|your\s+responsibilities|responsibilities)$/i;
const REQUIREMENT_HEADINGS =
  /^(?:wymagania|nasze\s+wymagania|oczekujemy|requirements|qualifications|what\s+you\s+bring)$/i;
const EXPERIENCE_HEADINGS = /^(?:doświadczenie|experience|experience\s+requirements)$/i;
const INLINE_SECTION =
  /(?:^|[\n,;])\s*(twój\s+zakres\s+obowiązków|zakres\s+obowiązków|doświadczenie|wymagania|nasze\s+wymagania|your\s+responsibilities|responsibilities|experience|requirements)\s*:\s*/gim;

function offerSectionTitle(label: string): string {
  if (RESPONSIBILITY_HEADINGS.test(label)) return 'Zakres obowiązków';
  if (EXPERIENCE_HEADINGS.test(label)) return 'Doświadczenie';
  return 'Wymagania';
}

function splitInlineSections(content: string): Array<{ title: string; content: string }> | null {
  const matches = [...content.matchAll(INLINE_SECTION)];
  if (!matches.length) return null;
  return matches.map((match, index) => {
    const start = match.index! + match[0].length;
    const end = matches[index + 1]?.index ?? content.length;
    return { title: offerSectionTitle(match[1]), content: content.slice(start, end).trim() };
  });
}

export function formatOfferPoints(content: string): string[] {
  return content.split(/\n+/).flatMap((line) => {
    const cleanLine = line.replace(/^\s*(?:[-*•]|\d+[.)])\s*/, '').trim();
    if (!cleanLine) return [];
    return cleanLine
      .split(/,\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ])|;\s+|(?<=\.)\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ])/)
      .map((point) => point.trim().replace(/^[,;\s]+|[,;\s]+$/g, ''))
      .filter(Boolean);
  });
}

export function getOfferSections(
  offer: ResumeJobDescription
): Array<{ title: string; points: string[] }> {
  let hostname = '';
  try {
    hostname = new URL(offer.source_url || 'https://unknown.invalid').hostname;
  } catch {
    // Older manually saved links can be malformed; render their text as-is.
  }
  const isPracuj = /(^|\.)pracuj\.pl$/i.test(hostname);
  if (!isPracuj) {
    return [{ title: 'Pełny opis oferty', points: formatOfferPoints(offer.content) }];
  }

  const headings = [...offer.content.matchAll(/^#{1,6}\s+(.+?)\s*$/gm)];
  const sections = headings.map((heading, index) => {
    const title = heading[1].trim();
    const contentStart = heading.index! + heading[0].length;
    const contentEnd = headings[index + 1]?.index ?? offer.content.length;
    return { title, content: offer.content.slice(contentStart, contentEnd).trim() };
  });
  const relevantSections = sections.filter(
    ({ title }) =>
      RESPONSIBILITY_HEADINGS.test(title) ||
      REQUIREMENT_HEADINGS.test(title) ||
      EXPERIENCE_HEADINGS.test(title)
  );
  if (relevantSections.length) {
    return relevantSections.flatMap(({ title, content }) => {
      const inlineSections = splitInlineSections(content);
      return (inlineSections ?? [{ title: offerSectionTitle(title), content }]).map((section) => ({
        title: section.title,
        points: formatOfferPoints(section.content),
      }));
    });
  }

  const inlineSections = splitInlineSections(offer.content);
  if (inlineSections && inlineSections.length > 1) {
    return inlineSections.map(({ title, content }) => ({
      title,
      points: formatOfferPoints(content),
    }));
  }
  return [{ title: 'Pełny opis oferty', points: formatOfferPoints(offer.content) }];
}
