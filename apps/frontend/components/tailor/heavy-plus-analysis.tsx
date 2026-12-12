'use client';

import { CaretDown } from '@phosphor-icons/react';
import { useTranslations } from '@/lib/i18n';
import type { HeavyPlusAnalysis } from '@/lib/api/resume';

type AnalysisListKey = Exclude<keyof HeavyPlusAnalysis, 'company_sources' | 'interview_questions'>;

const SECTIONS: Array<[AnalysisListKey, string]> = [
  ['hard_must_have', 'hardMustHave'],
  ['hard_nice_to_have', 'hardNiceToHave'],
  ['soft_skills', 'softSkills'],
  ['responsibilities_and_business_goal', 'responsibilities'],
  ['ats_keywords', 'atsKeywords'],
  ['company_profile', 'companyProfile'],
  ['company_culture_and_tone', 'companyCulture'],
  ['company_relevant_challenges', 'companyChallenges'],
  ['resume_strengths', 'resumeStrengths'],
  ['generic_or_weak_copy', 'weakCopy'],
  ['irrelevant_or_outdated_content', 'irrelevantContent'],
  ['overlap_points', 'overlapPoints'],
  ['gaps', 'gaps'],
];

export function HeavyPlusAnalysisView({
  analysis,
  collapsible = false,
}: {
  analysis: HeavyPlusAnalysis;
  collapsible?: boolean;
}) {
  const { t } = useTranslations();
  const sections = SECTIONS.filter(([key]) => analysis[key].length > 0);
  const content = (
    <>
      <div className="grid gap-3 md:grid-cols-2">
        {sections.map(([key, label]) => (
          <section key={key} className="space-y-2 border border-line p-3">
            <h4 className="font-mono text-xs font-bold uppercase tracking-wide">
              {t(`tailor.heavyPlus.analysis.${label}`)}
            </h4>
            <ul className="list-disc space-y-2 pl-4 text-sm text-ink-soft">
              {analysis[key].map((item, index) => (
                <li key={`${key}-${index}`}>{item}</li>
              ))}
            </ul>
          </section>
        ))}
      </div>
      {analysis.company_sources.length > 0 && (
        <section className="space-y-2 border border-line p-3">
          <h4 className="font-mono text-xs font-bold uppercase tracking-wide">
            {t('tailor.heavyPlus.sources')}
          </h4>
          <ul className="list-disc space-y-2 pl-4 text-sm">
            {analysis.company_sources.map((source) => (
              <li key={source.url}>
                <a
                  href={source.url}
                  target="_blank"
                  rel="noreferrer"
                  className="underline underline-offset-2"
                >
                  {source.title}
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );

  if (collapsible) {
    return (
      <details className="group border-b border-line pb-4">
        <summary className="flex cursor-pointer list-none items-center justify-between gap-3 [&::-webkit-details-marker]:hidden">
          <span className="font-serif text-lg">{t('tailor.heavyPlus.analysisTitle')}</span>
          <CaretDown
            aria-hidden="true"
            className="size-4 shrink-0 transition-transform group-open:rotate-180"
          />
        </summary>
        <div className="space-y-4 pt-4">{content}</div>
      </details>
    );
  }

  return (
    <div className="space-y-4 border-b border-line pb-4">
      <h3 className="font-serif text-lg">{t('tailor.heavyPlus.analysisTitle')}</h3>
      {content}
    </div>
  );
}
