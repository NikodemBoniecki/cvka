import type { ResumeData } from '@/components/dashboard/resume-component';

export type JobOfferMatch = {
  matchedTerms: string[];
  totalTerms: number;
  coverage: number;
};

const STOP_WORDS = new Set(
  `a an and are as at be by for from in is it of on or that the their this to we with will you your
  a aby albo ale ani as at be need useful experience required require i w o z być dla do gdy ich im jest jego jej lub na nad nie od oraz po pod przez przy się są ta tak ten to tych tym we za ze stanowisko pracy doświadczenie umiejętności umiejętność znajomość znajomości zakres obowiązki wymagania oferujemy`.split(
    /\s+/
  )
);

function collectResumeText(resume: ResumeData): string {
  const sections = [
    resume.summary,
    ...(resume.workExperience ?? []).flatMap((entry) => [
      entry.title,
      ...(entry.description ?? []),
    ]),
    ...(resume.personalProjects ?? []).flatMap((project) => [
      project.name,
      project.role,
      ...(project.description ?? []),
    ]),
    ...(resume.education ?? []).flatMap((education) => [education.degree, education.description]),
    ...(resume.additional?.technicalSkills ?? []),
    ...(resume.additional?.softSkills ?? []),
    ...(resume.additional?.languages ?? []),
    ...(resume.additional?.certificationsTraining ?? []),
    ...Object.values(resume.customSections ?? {}).flatMap((section) => [
      section.text,
      ...(section.strings ?? []),
      ...(section.items ?? []).flatMap((item) => [
        item.title,
        item.subtitle,
        ...(item.description ?? []),
      ]),
    ]),
  ];
  return sections.filter((value): value is string => typeof value === 'string').join(' ');
}

function termsIn(text: string): Set<string> {
  return new Set(
    (text.toLocaleLowerCase().match(/[\p{L}\p{N}+#.]+/gu) ?? []).filter(
      (term) => (term.length >= 2 || term === 'c' || term === 'r') && !STOP_WORDS.has(term)
    )
  );
}

/** Scores literal meaningful-word coverage without inferring synonyms or qualifications. */
export function scoreJobOfferMatch(resume: ResumeData, offerText: string): JobOfferMatch {
  const offerTerms = termsIn(offerText);
  const resumeTerms = termsIn(collectResumeText(resume));
  const matchedTerms = [...offerTerms].filter((term) => resumeTerms.has(term)).sort();
  return {
    matchedTerms,
    totalTerms: offerTerms.size,
    coverage: offerTerms.size ? Math.round((matchedTerms.length / offerTerms.size) * 1000) / 10 : 0,
  };
}
