import type {
  ATSScore,
  ImprovedResult,
  InterviewPrepData,
} from '@/components/common/resume_previewer_context';
import type { ResumeData } from '@/components/dashboard/resume-component';
import { type TemplateSettings } from '@/lib/types/template-settings';
import { type Locale } from '@/i18n/config';
import { clearResumeWizardCompletion } from '@/lib/utils/resume-wizard-storage';
import {
  API_BASE,
  DEFAULT_TIMEOUT_MS,
  apiPost,
  apiPatch,
  apiDelete,
  apiFetch,
  parseErrorDetail,
} from './client';

// Matches backend schemas/models.py ResumeData
interface ProcessedResume {
  personalInfo?: {
    name?: string;
    title?: string;
    email?: string;
    phone?: string;
    location?: string;
    website?: string | null;
    linkedin?: string | null;
    github?: string | null;
    dateOfBirth?: string | null;
    gitlab?: string | null;
    behance?: string | null;
    dribbble?: string | null;
    instagram?: string | null;
    tiktok?: string | null;
    youtube?: string | null;
    x?: string | null;
    orcid?: string | null;
    googleScholar?: string | null;
    researchGate?: string | null;
    whatsapp?: string | null;
    telegram?: string | null;
    customFields?: Array<{ id: string; label: string; value: string }>;
  };
  summary?: string;
  workExperience?: Array<{
    id: number;
    title?: string;
    company?: string;
    location?: string | null;
    years?: string;
    workMode?: 'onsite' | 'hybrid' | 'remote' | null;
    employmentType?:
      | 'full_time'
      | 'part_time'
      | 'internship'
      | 'volunteer'
      | 'b2b'
      | 'freelance'
      | null;
    description?: string[];
    descriptionStyles?: ('bullet' | 'plain')[];
  }>;
  education?: Array<{
    id: number;
    institution?: string;
    degree?: string;
    years?: string;
    description?: string | null;
  }>;
  personalProjects?: Array<{
    id: number;
    name?: string;
    role?: string;
    years?: string;
    github?: string | null;
    website?: string | null;
    description?: string[];
    descriptionStyles?: ('bullet' | 'plain')[];
  }>;
  additional?: {
    technicalSkills?: string[];
    softSkills?: string[];
    languages?: string[];
    certificationsTraining?: string[];
    awards?: string[];
  };
}

/** Maximum number of master resumes; keep in sync with backend app/database.py. */
export const MAX_MASTER_RESUMES = 5;

/** Template settings sent with a preview so the backend can fit bullets to one page. */
export interface PageFitSettings {
  template: string;
  pageSize: 'A4' | 'LETTER';
  marginTop: number;
  marginBottom: number;
  marginLeft: number;
  marginRight: number;
  sectionSpacing: number;
  itemSpacing: number;
  lineHeight: number;
  fontSize: number;
  headerScale: number;
  headerFont: string;
  bodyFont: string;
  compactMode: boolean;
  showContactIcons: boolean;
  accentColor: string;
  backgroundTheme?: TemplateSettings['backgroundTheme'];
  theme?: TemplateSettings['theme'];
  lang?: string;
}

/** Summary of harness-steered bullet selection returned by improve/preview. */
export interface BulletSelectionSummary {
  /** Null when no per-entry bullet cap was applied. */
  max_per_entry: number | null;
  /** Page limit page fit aimed for; null/absent when page fit was not requested. */
  max_pages?: number | null;
  bullets_before: number;
  bullets_after: number;
  trimmed_for_fit: number;
  condensed_entries: number;
  removed_entries: number;
  scoring: 'llm' | 'keyword_fallback' | 'skipped';
  page_fit: 'fits' | 'trimmed' | 'over' | 'unavailable' | 'skipped';
  final_pages: number | null;
  /** Re-render of the rewritten result: 'skipped' means final_pages predates the rewrite. */
  final_check?: 'ok' | 'skipped' | null;
}

/** Maps builder template settings onto the PDF/page-fit parameter names. */
export function toPageFitSettings(settings: TemplateSettings, locale?: string): PageFitSettings {
  return {
    template: settings.template,
    pageSize: settings.pageSize,
    marginTop: settings.margins.top,
    marginBottom: settings.margins.bottom,
    marginLeft: settings.margins.left,
    marginRight: settings.margins.right,
    sectionSpacing: settings.spacing.section,
    itemSpacing: settings.spacing.item,
    lineHeight: settings.spacing.lineHeight,
    fontSize: settings.fontSize.base,
    headerScale: settings.fontSize.headerScale,
    headerFont: settings.fontSize.headerFont,
    bodyFont: settings.fontSize.bodyFont,
    compactMode: settings.compactMode,
    showContactIcons: settings.showContactIcons,
    accentColor: settings.accentColor,
    ...(settings.backgroundTheme ? { backgroundTheme: settings.backgroundTheme } : {}),
    ...(settings.theme ? { theme: settings.theme } : {}),
    ...(locale ? { lang: locale } : {}),
  };
}

interface ResumeResponse {
  request_id: string;
  data: {
    resume_id: string;
    raw_resume: {
      id: number | null;
      content: string;
      content_type: string;
      created_at: string;
      processing_status: 'pending' | 'processing' | 'ready' | 'failed';
    };
    processed_resume: ProcessedResume | null;
    cover_letter?: string | null;
    outreach_message?: string | null;
    interview_prep?: InterviewPrepData | null;
    parent_id?: string | null; // For determining if resume is tailored
    prompt_id?: string | null;
    title?: string | null;
    is_master?: boolean;
    is_default_master?: boolean;
    // The resume's saved formatting; null until it is formatted in the builder.
    template_settings?: TemplateSettings | null;
  };
}

/** Response from resume upload endpoint */
export interface ResumeUploadResponse {
  message: string;
  request_id: string;
  resume_id: string;
  processing_status: 'pending' | 'processing' | 'ready' | 'failed';
  is_master: boolean;
  is_default_master?: boolean;
}

interface ImproveResumeConfirmRequest {
  resume_id: string;
  job_id: string;
  preview_id?: string | null;
  improved_data: ResumeData;
  improvements: Array<{
    suggestion: string;
    lineNumber?: number | null;
  }>;
  /** Keywords the user forced into this preview (stored; they lead interview prep). */
  forced_keywords?: string[];
  /** Confirmed keywords to add to the master resume's skills. */
  master_skills_to_add?: string[];
}

function normalizeResumeId(resumeId: string): string {
  const normalized = resumeId.trim();
  if (!normalized) {
    throw new Error('Resume ID is required.');
  }
  return normalized;
}

export interface ResumeListItem {
  resume_id: string;
  filename: string | null;
  is_master: boolean;
  is_default_master?: boolean;
  parent_id: string | null;
  prompt_id?: string | null;
  processing_status: 'pending' | 'processing' | 'ready' | 'failed';
  created_at: string;
  updated_at: string;
  title?: string | null;
  template_settings?: TemplateSettings | null;
  // Optional lightweight snippet of associated job description (populated client-side)
  jobSnippet?: string;
}

async function postImprove(
  endpoint: string,
  payload: Record<string, unknown>
): Promise<ImprovedResult> {
  let response: Response;
  try {
    // Use the configurable request timeout so NEXT_PUBLIC_REQUEST_TIMEOUT_MS
    // actually applies to the long-running improve/preview/confirm calls (#776).
    response = await apiPost(endpoint, payload, DEFAULT_TIMEOUT_MS);
  } catch (networkError) {
    console.error(`Network error during ${endpoint}:`, networkError);
    throw networkError;
  }

  const text = await response.text();
  if (!response.ok) {
    console.error('Improve failed response body:', text);
    if (isOpenRouterResumeLimit(text)) throw new ResumeCreationQuotaError();
    throw new Error(`Improve failed with status ${response.status}: ${text}`);
  }

  try {
    return JSON.parse(text) as ImprovedResult;
  } catch (parseError) {
    console.error('Failed to parse improve response:', parseError, 'Raw response:', text);
    throw parseError;
  }
}

/** Provider usage cap reached; surfaced separately so the UI can explain it. */
export class ResumeCreationQuotaError extends Error {
  constructor() {
    super('openrouter_resume_limit');
    this.name = 'ResumeCreationQuotaError';
  }
}

function isOpenRouterResumeLimit(body: string): boolean {
  try {
    return (JSON.parse(body) as { code?: unknown }).code === 'openrouter_resume_limit';
  } catch {
    return false;
  }
}

/** Uploads job descriptions and returns a job_id */
export async function uploadJobDescriptions(
  descriptions: string[],
  resumeId: string
): Promise<string> {
  const res = await apiPost('/jobs/upload', {
    job_descriptions: descriptions,
    resume_id: resumeId,
  });
  if (!res.ok) throw new Error(`Upload failed with status ${res.status}`);
  const data = await res.json();
  return data.job_id[0];
}

/** Improves the resume and returns the full preview object */
export async function improveResume(
  resumeId: string,
  jobId: string,
  promptId?: string
): Promise<ImprovedResult> {
  return postImprove('/resumes/improve', {
    resume_id: resumeId,
    job_id: jobId,
    prompt_id: promptId ?? null,
  });
}

export interface HeavyQuestion {
  id: string;
  keyword: string;
  question: string;
  answer_mode?: 'yes_no' | 'activities' | 'options' | 'skill_level';
  fact_kind?:
    | 'credential'
    | 'technical_skill'
    | 'soft_skill'
    | 'language'
    | 'experience'
    | 'logistics'
    | 'other';
  evidence_scope?: 'candidate' | 'cv_entry';
  cv_label?: string;
  activities?: string[];
  options?: { a: string; b: string; c: string };
}

export interface HeavyQuestionContext {
  id: string;
  label: string;
  section: 'workExperience' | 'education' | 'personalProjects';
  entry_index: number;
}

export interface HeavyPlusAnalysis {
  hard_must_have: string[];
  hard_nice_to_have: string[];
  soft_skills: string[];
  responsibilities_and_business_goal: string[];
  ats_keywords: string[];
  company_profile: string[];
  company_culture_and_tone: string[];
  company_relevant_challenges: string[];
  resume_strengths: string[];
  generic_or_weak_copy: string[];
  irrelevant_or_outdated_content: string[];
  overlap_points: string[];
  gaps: string[];
  company_sources: Array<{ title: string; url: string }>;
  interview_questions?: HeavyQuestion[];
}

export interface HeavyPreparation {
  match_operation_id?: string;
  fingerprint: string;
  questions: HeavyQuestion[];
  contexts?: HeavyQuestionContext[];
  analysis?: HeavyPlusAnalysis | null;
}

export async function prepareHeavy(
  resumeId: string,
  jobId: string,
  promptId: string = 'ronaldinho',
  progressId?: string
): Promise<HeavyPreparation> {
  const response = await apiPost('/resumes/improve/heavy/prepare', {
    resume_id: resumeId,
    job_id: jobId,
    prompt_id: promptId,
    ...(progressId ? { progress_id: progressId } : {}),
  });
  if (!response.ok) throw new Error(`Heavy preparation failed with status ${response.status}`);
  return (await response.json()) as HeavyPreparation;
}

export async function prepareQueueHeavy(
  resumeId: string,
  jobDescription: string,
  promptId: string = 'ronaldinho',
  progressId?: string,
  company?: string,
  role?: string
): Promise<HeavyPreparation> {
  const response = await apiPost('/resumes/improve/heavy/prepare-text', {
    resume_id: resumeId,
    job_description: jobDescription,
    prompt_id: promptId,
    ...(company ? { company } : {}),
    ...(role ? { role } : {}),
    ...(progressId ? { progress_id: progressId } : {}),
  });
  if (!response.ok) {
    const errorText = await response.text();
    if (isOpenRouterResumeLimit(errorText)) throw new ResumeCreationQuotaError();
    throw new Error(`Queue Heavy preparation failed with status ${response.status}`);
  }
  return (await response.json()) as HeavyPreparation;
}

export async function cancelHeavyPreparation(operationId: string): Promise<void> {
  await apiPost(`/resumes/improve/heavy/prepare/${encodeURIComponent(operationId)}/cancel`, {});
}

/** Previews the resume improvement without saving */
export async function previewImproveResume(
  resumeId: string,
  jobId: string,
  promptId?: string,
  options?: {
    maxBulletsPerEntry?: number;
    pageFit?: PageFitSettings;
    maxPages?: number;
    /** Id to follow the live stages with subscribeToProgress. */
    progressId?: string;
    heavyAnswers?: Array<{
      id: string;
      keyword: string;
      answer?: string;
      level?: 'used' | 'basic' | 'none';
      context?: string;
      activities?: string[];
      context_id?: string;
      context_ids?: string[];
      none?: boolean;
    }>;
    heavySourceFingerprint?: string;
  }
): Promise<ImprovedResult> {
  return postImprove('/resumes/improve/preview', {
    resume_id: resumeId,
    job_id: jobId,
    prompt_id: promptId ?? null,
    ...(options?.heavyAnswers ? { heavy_answers: options.heavyAnswers } : {}),
    ...(options?.heavySourceFingerprint
      ? { heavy_source_fingerprint: options.heavySourceFingerprint }
      : {}),
    ...(options?.progressId ? { progress_id: options.progressId } : {}),
    ...(options?.maxBulletsPerEntry !== undefined
      ? { max_bullets_per_entry: options.maxBulletsPerEntry }
      : {}),
    ...(options?.pageFit !== undefined ? { page_fit: options.pageFit } : {}),
    ...(options?.maxPages !== undefined ? { max_pages: options.maxPages } : {}),
  });
}

/** A job keyword to work into a preview; `attested` = the user confirmed "I have this". */
export interface ForcedKeywordInput {
  keyword: string;
  attested: boolean;
}

/**
 * Works chosen job keywords into a preview. The result is a new preview (new
 * preview_id) to review and confirm; nothing is saved yet.
 */
export async function applyKeywords(payload: {
  resume_id: string;
  job_id: string;
  preview_id: string;
  improved_data: ResumeData;
  keywords: ForcedKeywordInput[];
  prompt_id?: string;
}): Promise<ImprovedResult> {
  return postImprove(
    '/resumes/improve/apply-keywords',
    payload as unknown as Record<string, unknown>
  );
}

/** Confirms and saves a tailored resume */
export async function confirmImproveResume(
  payload: ImproveResumeConfirmRequest
): Promise<ImprovedResult> {
  return postImprove('/resumes/improve/confirm', payload as unknown as Record<string, unknown>);
}

/** Fetches a raw resume record for previewing the original upload */
export async function fetchResume(resumeId: string): Promise<ResumeResponse['data']> {
  const res = await apiFetch(`/resumes?resume_id=${encodeURIComponent(resumeId)}`);
  if (!res.ok) {
    throw new Error(`Failed to load resume (status ${res.status}).`);
  }
  const payload = (await res.json()) as ResumeResponse;
  if (payload.data.prompt_id === 'ronaldinho' && payload.data.raw_resume?.content) {
    try {
      return {
        ...payload.data,
        processed_resume: JSON.parse(payload.data.raw_resume.content) as ProcessedResume,
      };
    } catch (error) {
      console.error('Failed to parse RONALDINHO resume JSON:', error);
    }
  }
  // Support both raw_resume content (initial) and processed_resume (if available)
  // The viewer/builder logic should prioritize processed data if present
  return payload.data;
}

export async function fetchResumeList(includeMaster = false): Promise<ResumeListItem[]> {
  const res = await apiFetch(`/resumes/list?include_master=${includeMaster ? 'true' : 'false'}`);
  if (!res.ok) {
    throw new Error(`Failed to load resumes list (status ${res.status}).`);
  }
  const payload = (await res.json()) as { data: ResumeListItem[] };
  return payload.data;
}

export interface ResumeCreationQuota {
  provider: string;
  enabled: boolean;
  limit: number | null;
  used: number;
  remaining: number | null;
}

export async function fetchResumeCreationQuota(): Promise<ResumeCreationQuota> {
  const res = await apiFetch('/resumes/creation-quota', { cache: 'no-store' });
  if (!res.ok) {
    throw new Error(`Failed to load resume creation quota (status ${res.status}).`);
  }
  return (await res.json()) as ResumeCreationQuota;
}

export async function updateResume(
  resumeId: string,
  resumeData: ProcessedResume
): Promise<ResumeResponse['data']> {
  const res = await apiPatch(`/resumes/${encodeURIComponent(resumeId)}`, resumeData);
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`Failed to update resume (status ${res.status}): ${text}`);
  }
  const payload = (await res.json()) as ResumeResponse;
  return payload.data;
}

export function getResumePdfUrl(
  resumeId: string,
  settings?: TemplateSettings,
  locale?: Locale
): string {
  const normalizedId = normalizeResumeId(resumeId);
  const params = new URLSearchParams();

  if (settings) {
    params.set('template', settings.template);
    params.set('pageSize', settings.pageSize);
    params.set('marginTop', String(settings.margins.top));
    params.set('marginBottom', String(settings.margins.bottom));
    params.set('marginLeft', String(settings.margins.left));
    params.set('marginRight', String(settings.margins.right));
    params.set('sectionSpacing', String(settings.spacing.section));
    params.set('itemSpacing', String(settings.spacing.item));
    params.set('lineHeight', String(settings.spacing.lineHeight));
    params.set('fontSize', String(settings.fontSize.base));
    params.set('headerScale', String(settings.fontSize.headerScale));
    params.set('headerFont', settings.fontSize.headerFont);
    params.set('bodyFont', settings.fontSize.bodyFont);
    params.set('compactMode', String(settings.compactMode));
    params.set('showContactIcons', String(settings.showContactIcons));
    params.set('accentColor', settings.accentColor);
  } else {
    params.set('template', 'harvard-classic');
    params.set('pageSize', 'A4');
  }
  if (locale) {
    params.set('lang', locale);
  }

  return `${API_BASE}/resumes/${encodeURIComponent(normalizedId)}/pdf?${params.toString()}`;
}

export async function downloadResumePdf(
  resumeId: string,
  settings?: TemplateSettings,
  locale?: Locale
): Promise<Blob> {
  const url = getResumePdfUrl(resumeId, settings, locale);
  const res = await apiFetch(url);
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    const detail = parseErrorDetail(text);
    throw new Error(detail ?? `Failed to download resume (status ${res.status}): ${text}`);
  }
  return await res.blob();
}

/** Deletes a resume by ID */
export async function deleteResume(resumeId: string): Promise<void> {
  const res = await apiDelete(`/resumes/${encodeURIComponent(resumeId)}`);
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`Failed to delete resume (status ${res.status}): ${text}`);
  }
  clearResumeWizardCompletion(resumeId);
}

/** Updates the cover letter for a resume */
export async function updateCoverLetter(resumeId: string, content: string): Promise<void> {
  const res = await apiPatch(`/resumes/${encodeURIComponent(resumeId)}/cover-letter`, { content });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`Failed to update cover letter (status ${res.status}): ${text}`);
  }
}

/** Updates the outreach message for a resume */
export async function updateOutreachMessage(resumeId: string, content: string): Promise<void> {
  const res = await apiPatch(`/resumes/${encodeURIComponent(resumeId)}/outreach-message`, {
    content,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`Failed to update outreach message (status ${res.status}): ${text}`);
  }
}

/** Renames a resume by updating its title */
export async function renameResume(resumeId: string, title: string): Promise<void> {
  const res = await apiPatch(`/resumes/${encodeURIComponent(resumeId)}/title`, {
    title,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`Failed to rename resume (status ${res.status}): ${text}`);
  }
}

/**
 * Saves the resume's formatting (template, margins, fonts...) chosen in the builder.
 * `session` and `revision` order one builder session's saves: the backend ignores a
 * save older than the one that session already stored.
 */
export async function updateResumeTemplateSettings(
  resumeId: string,
  settings: TemplateSettings,
  order: { session: string; revision: number }
): Promise<void> {
  const currentSettings = Object.fromEntries(
    Object.entries(settings).filter(
      ([key]) => key !== 'customAccentColor' && key !== 'customTextColor'
    )
  );
  const savedPhoto = currentSettings.photo;
  if (savedPhoto) {
    currentSettings.photo = Object.fromEntries(
      Object.entries(savedPhoto).filter(([key]) => key !== 'position')
    );
  }
  const body = JSON.stringify({ ...currentSettings, ...order });
  // Chromium limits keepalive request bodies (including all outstanding
  // keepalive requests) to roughly 64 KiB. A resume photo is stored as a data
  // URL and is commonly much larger, so send those saves as normal requests.
  const keepalive = new Blob([body]).size < 60 * 1024;
  const res = await apiFetch(`/resumes/${encodeURIComponent(resumeId)}/template-settings`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body,
    keepalive,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`Failed to save resume formatting (status ${res.status}): ${text}`);
  }
}

/** Marks a master resume as the default one used for tailoring */
export async function setDefaultMasterResume(
  resumeId: string
): Promise<{ resume_id: string; is_default_master: boolean }> {
  const normalizedId = normalizeResumeId(resumeId);
  const res = await apiPost(`/resumes/${encodeURIComponent(normalizedId)}/default`, {});
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`Failed to set default master resume (status ${res.status}): ${text}`);
  }
  return res.json();
}

/** Result of duplicating a resume: the copy is a new resume with its own id. */
export interface DuplicateResumeResponse {
  resume_id: string;
  title: string;
  is_master: boolean;
  is_default_master: boolean;
  parent_id: string | null;
}

/** A failed duplicate request. `message` is the server's own text for a 409. */
export class DuplicateResumeError extends Error {
  constructor(
    message: string,
    readonly status: number
  ) {
    super(message);
    this.name = 'DuplicateResumeError';
  }
}

/** Copies a whole resume (content, template settings, track title) into a new resume */
export async function duplicateResume(resumeId: string): Promise<DuplicateResumeResponse> {
  const normalizedId = normalizeResumeId(resumeId);
  const res = await apiPost(`/resumes/${encodeURIComponent(normalizedId)}/duplicate`, {});
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    // A 409 (not ready yet, or master limit reached) carries a user-facing reason in `detail`.
    const detail = res.status === 409 ? parseErrorDetail(text) : null;
    throw new DuplicateResumeError(
      detail ?? `Failed to duplicate resume (status ${res.status}): ${text}`,
      res.status
    );
  }
  return res.json();
}

/** Downloads cover letter as PDF */
export function getCoverLetterPdfUrl(
  resumeId: string,
  pageSize: 'A4' | 'LETTER' = 'A4',
  locale?: Locale
): string {
  const normalizedId = normalizeResumeId(resumeId);
  const params = new URLSearchParams({ pageSize });
  if (locale) {
    params.set('lang', locale);
  }
  return `${API_BASE}/resumes/${encodeURIComponent(normalizedId)}/cover-letter/pdf?${params.toString()}`;
}

export async function downloadCoverLetterPdf(
  resumeId: string,
  pageSize: 'A4' | 'LETTER' = 'A4',
  locale?: Locale
): Promise<Blob> {
  const url = getCoverLetterPdfUrl(resumeId, pageSize, locale);
  const res = await apiFetch(url);
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`Failed to download cover letter (status ${res.status}): ${text}`);
  }
  return await res.blob();
}

/** Generates a cover letter on-demand for a tailored resume */
export async function generateCoverLetter(resumeId: string): Promise<string> {
  const res = await apiPost(`/resumes/${encodeURIComponent(resumeId)}/generate-cover-letter`, {});
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`Failed to generate cover letter (status ${res.status}): ${text}`);
  }
  const data = await res.json();
  return data.content;
}

/** Generates an outreach message on-demand for a tailored resume */
export async function generateOutreachMessage(resumeId: string): Promise<string> {
  const res = await apiPost(`/resumes/${encodeURIComponent(resumeId)}/generate-outreach`, {});
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`Failed to generate outreach message (status ${res.status}): ${text}`);
  }
  const data = await res.json();
  return data.content;
}

/** Generates interview preparation on-demand for a tailored resume */
export async function generateInterviewPrep(resumeId: string): Promise<InterviewPrepData> {
  const res = await apiPost(`/resumes/${encodeURIComponent(resumeId)}/generate-interview-prep`, {});
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`Failed to generate interview preparation (status ${res.status}): ${text}`);
  }
  const data = (await res.json()) as { interview_prep: InterviewPrepData };
  return data.interview_prep;
}

/** Retries AI processing for a failed resume */
export async function retryProcessing(
  resumeId: string
): Promise<Pick<ResumeUploadResponse, 'resume_id' | 'processing_status'>> {
  const res = await apiPost(`/resumes/${encodeURIComponent(resumeId)}/retry-processing`, {});
  if (res.status === 409) {
    // Another attempt owns the row. Observe it instead of labeling it failed.
    const current = await fetchResume(resumeId);
    return {
      resume_id: resumeId,
      processing_status: current.raw_resume.processing_status,
    };
  }
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`Failed to retry processing (status ${res.status}): ${text}`);
  }
  return res.json();
}

/** Last calculated ATS score of a saved tailored resume. */
export interface ATSScoreRecord {
  score: ATSScore;
  /** UTC ISO-8601 time of the calculation. */
  calculated_at: string;
}

/** Last calculated ATS score, or null when it was never calculated. */
export async function fetchLastAtsScore(resumeId: string): Promise<ATSScoreRecord | null> {
  const res = await apiFetch(`/resumes/${encodeURIComponent(resumeId)}/ats-score`);
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`Failed to fetch ATS score (status ${res.status}): ${text}`);
  }
  return res.json();
}

/** Recalculates the ATS score from the saved resume and stores it as the last score. */
export async function recalculateAtsScore(resumeId: string): Promise<ATSScoreRecord> {
  const res = await apiPost(`/resumes/${encodeURIComponent(resumeId)}/ats-score`, {});
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`Failed to recalculate ATS score (status ${res.status}): ${text}`);
  }
  return res.json();
}

/** The job description used to tailor a resume */
export interface ResumeJobDescription {
  job_id: string;
  content: string;
  role?: string | null;
  /** Terms the ATS score's keyword match counts; null when the job has no valid saved keywords. */
  keywords: string[] | null;
  company: string | null;
  job_req_id?: string | null;
  source_url?: string | null;
  /** Keywords the user forced in; JD Match highlights them apart. */
  forced_keywords?: string[];
}

/** Fetches the job description used to tailor a resume */
export async function fetchJobDescription(resumeId: string): Promise<ResumeJobDescription> {
  const res = await apiFetch(`/resumes/${encodeURIComponent(resumeId)}/job-description`);
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`Failed to fetch job description (status ${res.status}): ${text}`);
  }
  return res.json();
}

export type QueueItemStatus = 'pending' | 'processing' | 'completed' | 'failed';

export interface QueueItem {
  item_id: string;
  resume_id: string;
  job_description_snippet: string;
  role: string;
  company: string;
  job_req_id: string;
  source_url?: string;
  status: QueueItemStatus;
  tailored_resume_id: string | null;
  title: string | null;
  job_id: string | null;
  /** Failure code when status is 'failed': not_found, too_large, timeout or failed. */
  error: string | null;
  rate_limit_seconds: number;
  max_pages?: number | null;
  prompt_id?: string | null;
  heavy_strength?: 'safe' | 'strong';
  duration_started_at?: string;
  current_stage?: string | null;
  created_at: string;
  updated_at: string;
}

export type QueueBatchOfferStatus =
  | 'pending'
  | 'processing'
  | 'waiting_for_answers'
  | 'ready'
  | 'completed'
  | 'failed';

export interface QueueBatchOffer extends ImportedJobOffer {
  status: QueueBatchOfferStatus;
  questions: HeavyQuestion[];
  contexts: HeavyQuestionContext[];
  answers: Array<Record<string, unknown>>;
  analysis: HeavyPlusAnalysis | null;
  fingerprint: string | null;
  queue_item_id: string | null;
  error: string | null;
}

export interface QueueBatch {
  batch_id: string;
  resume_id: string;
  status: 'pending' | 'processing' | 'waiting_for_answers' | 'completed';
  active_index: number;
  prompt_id: string;
  max_pages: number | null;
  rate_limit_seconds: number;
  heavy_strength: 'safe' | 'strong';
  offers: QueueBatchOffer[];
  error: string | null;
  created_at: string;
  updated_at: string;
}

export async function fetchQueueBatches(resumeId: string): Promise<QueueBatch[]> {
  const res = await apiFetch(`/jobs/queue/batches?resume_id=${encodeURIComponent(resumeId)}`);
  if (!res.ok) throw new Error(`Failed to fetch queue batches (${res.status})`);
  return res.json();
}

export async function fetchQueueBatch(batchId: string): Promise<QueueBatch> {
  const res = await apiFetch(`/jobs/queue/batches/${encodeURIComponent(batchId)}`);
  if (!res.ok) throw new Error(`Failed to fetch queue batch (${res.status})`);
  return res.json();
}

export async function createQueueBatch(payload: {
  resume_id: string;
  prompt_id: string;
  max_pages: number | null;
  rate_limit_seconds: number;
  offers: Array<ImportedJobOffer>;
}): Promise<QueueBatch> {
  const res = await apiPost('/jobs/queue/batches', payload);
  if (!res.ok) throw new Error(`Failed to create queue batch (${res.status})`);
  return res.json();
}

export async function submitQueueBatchAnswers(
  batchId: string,
  offerIndex: number,
  answers: Array<Record<string, unknown>>
): Promise<QueueBatch> {
  const res = await apiFetch(
    `/jobs/queue/batches/${encodeURIComponent(batchId)}/offers/${offerIndex}/answers`,
    {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ answers }),
    }
  );
  if (!res.ok) throw new Error(`Failed to save queue batch answers (${res.status})`);
  return res.json();
}

export async function retryQueueBatchOffer(
  batchId: string,
  offerIndex: number
): Promise<QueueBatch> {
  const res = await apiPost(
    `/jobs/queue/batches/${encodeURIComponent(batchId)}/offers/${offerIndex}/retry`,
    {}
  );
  if (!res.ok) throw new Error(`Failed to retry queue batch offer (${res.status})`);
  return res.json();
}

export interface JobMetadata {
  role: string;
  company: string;
  job_req_id: string;
}

export interface ImportedJobOffer extends JobMetadata {
  source_url: string;
  job_description: string;
}

export type JobOfferImportErrorCode =
  | 'invalidOfferLink'
  | 'unsupportedOfferLink'
  | 'offerUnavailable'
  | 'importFailed';

export class JobOfferImportError extends Error {
  constructor(readonly code: JobOfferImportErrorCode) {
    super(code);
    this.name = 'JobOfferImportError';
  }
}

/** Import a public job offer from a supported portal for the queue form. */
export async function importJobOfferUrl(url: string): Promise<ImportedJobOffer> {
  let res: Response;
  try {
    res = await apiPost('/jobs/import-url', { url });
  } catch {
    throw new JobOfferImportError('importFailed');
  }
  if (!res.ok) {
    let detail = '';
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === 'string') detail = body.detail;
    } catch {
      // Keep the status fallback when the server response is not JSON.
    }
    const normalizedDetail = detail.toLowerCase();
    const code: JobOfferImportErrorCode = normalizedDetail.includes('use a public https offer link')
      ? 'unsupportedOfferLink'
      : normalizedDetail.includes('offer url is invalid')
        ? 'invalidOfferLink'
        : normalizedDetail.includes('unavailable or has expired')
          ? 'offerUnavailable'
          : 'importFailed';
    throw new JobOfferImportError(code);
  }
  return res.json();
}

export type SavedJobOffer = {
  job_id: string;
  source_url: string;
  job_description: string;
  role: string;
  company: string;
  job_req_id: string;
  summary: string;
  created_at: string;
};

/** Persist one offer, including its fetched description, for later queue setup. */
export async function saveJobOfferToQueue(
  sourceUrl: string,
  summary: string
): Promise<SavedJobOffer> {
  const res = await apiPost('/jobs/saved-offers', {
    source_url: sourceUrl,
    summary,
  });
  if (!res.ok) throw new Error(`Failed to add offer to queue (${res.status})`);
  return res.json();
}

/** Read persisted offers that are waiting for tailoring setup. */
export async function fetchSavedJobOffers(): Promise<SavedJobOffer[]> {
  const res = await apiFetch('/jobs/saved-offers');
  if (!res.ok) throw new Error(`Failed to load saved offers (${res.status})`);
  return res.json();
}

/** Remove a saved offer draft after it is queued or explicitly discarded. */
export async function deleteSavedJobOffer(jobId: string): Promise<void> {
  const res = await apiDelete(`/jobs/saved-offers/${encodeURIComponent(jobId)}`);
  if (!res.ok && res.status !== 404) {
    throw new Error(`Failed to delete saved offer (${res.status})`);
  }
}

/** Queue an individual job description for sequential background tailoring */
export async function addJobToQueue(
  resumeId: string,
  jobDescription: string,
  rateLimitSeconds: number = 5,
  role?: string,
  company?: string,
  jobReqId?: string,
  promptId?: string,
  sourceUrl?: string,
  heavyAnswers?: Array<{
    id: string;
    keyword: string;
    level?: 'used' | 'basic' | 'none';
    context?: string;
    activities?: string[];
    context_id?: string;
    context_ids?: string[];
    none?: boolean;
  }>,
  heavySourceFingerprint?: string,
  maxPages?: number | null,
  heavyPlusAnalysis?: HeavyPlusAnalysis
): Promise<QueueItem> {
  const res = await apiPost('/jobs/queue', {
    resume_id: resumeId,
    job_description: jobDescription,
    rate_limit_seconds: rateLimitSeconds,
    ...(maxPages !== undefined ? { max_pages: maxPages } : {}),
    role: role || undefined,
    company: company || undefined,
    job_req_id: jobReqId || undefined,
    source_url: sourceUrl || undefined,
    prompt_id: promptId || undefined,
    ...(heavyAnswers ? { heavy_answers: heavyAnswers } : {}),
    ...(heavyPlusAnalysis ? { heavy_plus_analysis: heavyPlusAnalysis } : {}),
    ...(heavySourceFingerprint ? { heavy_source_fingerprint: heavySourceFingerprint } : {}),
  });
  if (!res.ok) {
    const errorText = await res.text();
    if (isOpenRouterResumeLimit(errorText)) throw new ResumeCreationQuotaError();
    throw new Error(`Failed to queue job (${res.status}): ${errorText}`);
  }
  return res.json();
}

/** Starts a durable Tailor-page operation without listing it in the queue. */
export async function startTailoringOperation(
  operationId: string,
  resumeId: string,
  jobDescription: string,
  promptId: string,
  heavyAnswers: NonNullable<Parameters<typeof addJobToQueue>[8]>,
  heavySourceFingerprint: string,
  maxPages: number | null,
  sourceUrl?: string,
  heavyPlusAnalysis?: HeavyPlusAnalysis
): Promise<QueueItem> {
  const res = await apiPost('/jobs/tailor', {
    operation_id: operationId,
    resume_id: resumeId,
    job_description: jobDescription,
    ...(sourceUrl ? { source_url: sourceUrl } : {}),
    rate_limit_seconds: 0,
    max_pages: maxPages,
    prompt_id: promptId,
    heavy_answers: heavyAnswers,
    ...(heavyPlusAnalysis ? { heavy_plus_analysis: heavyPlusAnalysis } : {}),
    heavy_source_fingerprint: heavySourceFingerprint,
  });
  if (!res.ok) {
    const errorText = await res.text();
    if (isOpenRouterResumeLimit(errorText)) throw new ResumeCreationQuotaError();
    throw new Error(`Failed to start tailoring (${res.status}): ${errorText}`);
  }
  return res.json();
}

/** Reads the durable status of a Tailor-page operation after reload. */
export async function fetchTailoringOperation(itemId: string): Promise<QueueItem> {
  const res = await apiFetch(`/jobs/tailor/${encodeURIComponent(itemId)}`);
  if (!res.ok) throw new Error(`Failed to load tailoring operation (${res.status})`);
  return res.json();
}

/** Fetch all queue items for a resume */
export async function fetchJobQueue(resumeId?: string): Promise<QueueItem[]> {
  const path = resumeId ? `/jobs/queue?resume_id=${encodeURIComponent(resumeId)}` : '/jobs/queue';
  const res = await apiFetch(path);
  if (!res.ok) {
    throw new Error(`Failed to fetch job queue (${res.status})`);
  }
  return res.json();
}

/** Requeue a failed item without losing its tailoring settings or answers. */
export async function retryQueueItem(itemId: string): Promise<QueueItem> {
  const res = await apiPost(`/jobs/queue/${encodeURIComponent(itemId)}/retry`, {});
  if (res.status === 404) throw new Error('Queue item not found');
  if (res.status === 409) throw new Error('Queue item cannot be retried');
  if (!res.ok) throw new Error(`Failed to retry queue item (${res.status})`);
  return res.json();
}

/** The worker is tailoring this item right now; it can be removed once it finishes. */
export class QueueItemInProgressError extends Error {}

/** Delete a specific item from the queue */
export async function deleteQueueItem(itemId: string): Promise<void> {
  const res = await apiDelete(`/jobs/queue/${encodeURIComponent(itemId)}`);
  if (res.status === 409) {
    throw new QueueItemInProgressError('Queue item is being tailored');
  }
  if (!res.ok) {
    throw new Error(`Failed to delete queue item (${res.status})`);
  }
}

/** Clear one master resume's queue items, optionally only those in one status */
export async function clearQueueItems(resumeId: string, status?: QueueItemStatus): Promise<void> {
  const params = new URLSearchParams({ resume_id: resumeId });
  if (status) params.set('status', status);
  const res = await apiDelete(`/jobs/queue?${params}`);
  if (!res.ok) {
    throw new Error(`Failed to clear queue (${res.status})`);
  }
}

/** Instantly parse job metadata using heuristics without LLM calls */
export async function parseJobMetadata(jobDescription: string): Promise<JobMetadata> {
  const res = await apiPost('/jobs/parse-metadata', {
    job_description: jobDescription,
  });
  if (!res.ok) {
    throw new Error(`Failed to detect job details (${res.status})`);
  }
  return res.json();
}
