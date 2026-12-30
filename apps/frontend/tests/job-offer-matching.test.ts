import { describe, expect, it } from 'vitest';
import { scoreJobOfferMatch } from '@/lib/utils/job-offer-matching';
import type { ResumeData } from '@/components/dashboard/resume-component';

describe('job offer matching', () => {
  it('counts literal words from skills and work experience, including one word in a longer requirement', () => {
    const resume: ResumeData = {
      summary: 'Backend developer',
      workExperience: [{ id: 1, title: 'Analyst', description: ['Built reports in Excel'] }],
      additional: { technicalSkills: ['Python'] },
    };

    expect(
      scoreJobOfferMatch(resume, 'We need Microsoft Excel and pivot tables. Python is useful.')
    ).toEqual({
      matchedTerms: ['excel', 'python'],
      totalTerms: 6,
      coverage: 33.3,
    });
  });

  it('does not infer synonyms or skills that are absent from the resume', () => {
    const resume: ResumeData = { additional: { technicalSkills: ['JavaScript'] } };

    expect(scoreJobOfferMatch(resume, 'Python and React experience required')).toEqual({
      matchedTerms: [],
      totalTerms: 2,
      coverage: 0,
    });
  });

  it('returns no coverage for empty or boilerplate-only offers and empty resumes', () => {
    expect(scoreJobOfferMatch({}, 'and or with')).toEqual({
      matchedTerms: [],
      totalTerms: 0,
      coverage: 0,
    });
    expect(scoreJobOfferMatch({}, 'Python developer')).toEqual({
      matchedTerms: [],
      totalTerms: 2,
      coverage: 0,
    });
  });

  it('keeps short literal technology names such as C and Go', () => {
    expect(
      scoreJobOfferMatch({ additional: { technicalSkills: ['C', 'Go'] } }, 'C and Go')
    ).toEqual({ matchedTerms: ['c', 'go'], totalTerms: 2, coverage: 100 });
  });
});
