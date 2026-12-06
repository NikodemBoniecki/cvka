import { apiFetch, apiPost, DEFAULT_TIMEOUT_MS } from './client';
import type { ResumeData } from '@/components/dashboard/resume-component';

export type WritingRule =
  | 'em_dash'
  | 'weak_opener'
  | 'no_outcome'
  | 'first_person'
  | 'ai_phrase'
  | 'repeated_opener'
  | 'duplicate_opener'
  | 'unsupported_summary_claim'
  | 'unclear_ownership'
  | 'split_recommended'
  | 'contextual_fluff'
  | 'long_bullet'
  | 'summary_length'
  | 'summary_sentences'
  | 'mixed_voice';

export type RewriteRejectionReason =
  | 'invalid_change'
  | 'not_targeted'
  | 'duplicate'
  | 'invalid_text'
  | 'fact_check'
  | 'hard_rule'
  | 'apply_refused';

/** One problem in one line; `path` is e.g. `workExperience[0].description[2]` or `summary`. */
export interface WritingFinding {
  path: string;
  rule: WritingRule;
  severity: 'hard' | 'soft';
  excerpt: string;
}

export interface CriticNote {
  path: string;
  note: string;
}

export interface RewriteRejection {
  path: string;
  reason: RewriteRejectionReason;
}

export interface WritingScoreDimensions {
  style: number | null;
  specificity: number | null;
  concision: number | null;
}

export interface KeywordCoverage {
  score: number;
  matched_keywords: string[];
  missing_keywords: string[];
}

/** Writing quality from deterministic rules, plus any findings confirmed by the AI critic. */
export interface WritingReport {
  score: number | null;
  before_score: number | null;
  findings: WritingFinding[];
  critic_notes: CriticNote[];
  rewritten_paths: string[];
  rejected_rewrites: number;
  rejection_reasons?: RewriteRejection[];
  score_dimensions?: WritingScoreDimensions;
  keyword_coverage?: KeywordCoverage | null;
}

export interface WritingChange {
  path: string;
  before: string;
  after: string;
}

export interface WritingImproveResult {
  improved_data: ResumeData;
  writing: WritingReport;
  changes: WritingChange[];
}

async function readError(res: Response, fallback: string): Promise<Error> {
  const data = (await res.json().catch(() => ({}))) as { detail?: unknown };
  return new Error(typeof data.detail === 'string' ? data.detail : fallback);
}

/** Scores a resume's writing with the code rules (no AI call). */
export async function checkWriting(
  resumeData: ResumeData,
  options: { signal?: AbortSignal; jobKeywords?: string[] | null } = {}
): Promise<WritingReport> {
  const res = await apiFetch('/writing/check', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      resume_data: resumeData,
      ...(options.jobKeywords?.length ? { job_keywords: options.jobKeywords } : {}),
    }),
    signal: options.signal,
  });
  if (!res.ok) throw await readError(res, `Writing check failed (status ${res.status}).`);
  return res.json() as Promise<WritingReport>;
}

/** Critiques the resume and rewrites weak lines without adding facts. Saves nothing. */
export async function improveWriting(
  resumeData: ResumeData,
  progressId?: string,
  jobKeywords?: string[] | null
): Promise<WritingImproveResult> {
  const res = await apiPost(
    '/writing/improve',
    {
      resume_data: resumeData,
      ...(progressId ? { progress_id: progressId } : {}),
      ...(jobKeywords?.length ? { job_keywords: jobKeywords } : {}),
    },
    DEFAULT_TIMEOUT_MS
  );
  if (!res.ok) throw await readError(res, `Improve writing failed (status ${res.status}).`);
  return res.json() as Promise<WritingImproveResult>;
}
