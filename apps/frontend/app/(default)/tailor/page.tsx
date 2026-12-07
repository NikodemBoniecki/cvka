'use client';

import React, { useState, useEffect, useRef, useCallback } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { Button, buttonClass } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Label, labelClass } from '@/components/ui/label';
import { Alert } from '@/components/ui/alert';
import { PageFrame } from '@/components/ui/page-frame';
import { PageHeader } from '@/components/ui/page-header';
import { LlmSetupAlert } from '@/components/common/llm-setup-alert';
import { AgentPromptDialog } from '@/components/agent/agent-prompt-dialog';
import { FadePresence } from '@/components/common/presence';
import type { ImprovedResult } from '@/components/common/resume_previewer_context';
import type { ResumeData } from '@/components/dashboard/resume-component';
import {
  uploadJobDescriptions,
  importJobOfferUrl,
  previewImproveResume,
  prepareHeavy,
  type HeavyPreparation,
  confirmImproveResume,
  fetchResumeList,
  toPageFitSettings,
  type ResumeListItem,
} from '@/lib/api/resume';
import { newProgressId, subscribeToProgress } from '@/lib/api/progress';
import {
  DEFAULT_TAILOR_LENGTH,
  TAILOR_PAGE_LIMITS,
  buildPreviewLengthOptions,
  readTailorLength,
  writeTailorLength,
  type TailorLengthSettings,
  type TailorPageLimit,
} from '@/lib/utils/tailor-length-settings';
import { DEFAULT_TEMPLATE_SETTINGS } from '@/lib/types/template-settings';
import { fetchPromptConfig, type PromptOption } from '@/lib/api/config';
import { getPreviewErrorMessage } from '@/lib/utils/preview-error';
import { Dropdown } from '@/components/ui/dropdown';
import { useStatusCache } from '@/lib/context/status-cache';
import { ListNumbers, SpinnerGap } from '@phosphor-icons/react';
import { useTranslations } from '@/lib/i18n';
import { TailorProgress } from '@/components/tailor/tailor-progress';
import { useOperationOwner } from '@/hooks/use-operation-owner';
import { cn } from '@/lib/utils';

const VISIBLE_PROMPT_IDS = ['keywords', 'heavy'] as const;

const isVisiblePromptId = (id: string): id is (typeof VISIBLE_PROMPT_IDS)[number] =>
  VISIBLE_PROMPT_IDS.includes(id as (typeof VISIBLE_PROMPT_IDS)[number]);

const masterLabel = (m: ResumeListItem) => m.title || m.filename || m.resume_id;

export default function TailorPage() {
  const { t, locale } = useTranslations();
  const { begin, isCurrent } = useOperationOwner('tailor');
  const confirmedResponses = useRef(new WeakMap<ImprovedResult, ImprovedResult>());
  const countedResumes = useRef(new Set<string>());
  const [jobDescription, setJobDescription] = useState('');
  const [jobOfferUrl, setJobOfferUrl] = useState('');
  const [isImportingOffer, setIsImportingOffer] = useState(false);
  const [offerImported, setOfferImported] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [masterResumeId, setMasterResumeId] = useState<string | null>(null);
  const [masters, setMasters] = useState<ResumeListItem[]>([]);
  // The master a preview was built from; confirm must send this, not the picker's current value.
  const previewSourceIdRef = useRef<string | null>(null);
  const [promptOptions, setPromptOptions] = useState<PromptOption[]>([]);
  const [selectedPromptId, setSelectedPromptId] = useState('keywords');
  const [heavyPreparation, setHeavyPreparation] = useState<
    (HeavyPreparation & { resumeId: string; jobId: string }) | null
  >(null);
  const [heavyAnswers, setHeavyAnswers] = useState<
    Record<string, { level: 'used' | 'basic' | 'none'; context: string }>
  >({});
  const [promptLoading, setPromptLoading] = useState(false);
  const hasUserSelectedPrompt = useRef(false);
  // Live stage of the running preview (null until the first update).
  const [progressStage, setProgressStage] = useState<string | null>(null);
  const [progressStageComplete, setProgressStageComplete] = useState(false);
  const [withHeavyPreparation, setWithHeavyPreparation] = useState(false);
  const [isGenerating, setIsGenerating] = useState(false);
  // Page limit / bullet cap for tailoring; loaded from storage after mount.
  const [tailorLength, setTailorLength] = useState<TailorLengthSettings>(DEFAULT_TAILOR_LENGTH);

  useEffect(() => {
    setTailorLength(readTailorLength());
  }, []);

  const updateTailorLength = (patch: Partial<TailorLengthSettings>) => {
    const next = { ...tailorLength, ...patch };
    setTailorLength(next);
    writeTailorLength(next);
  };
  // Elapsed timer for long operations
  const [elapsed, setElapsed] = useState(0);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const startTimer = useCallback(() => {
    if (timerRef.current) clearInterval(timerRef.current);
    setElapsed(0);
    timerRef.current = setInterval(() => setElapsed((s) => s + 1), 1000);
  }, []);

  const stopTimer = useCallback(() => {
    if (timerRef.current) clearInterval(timerRef.current);
    timerRef.current = null;
    setElapsed(0);
  }, []);

  const pauseTimer = useCallback(() => {
    if (timerRef.current) clearInterval(timerRef.current);
    timerRef.current = null;
  }, []);

  useEffect(() => {
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
    };
  }, []);

  const router = useRouter();
  const {
    status: systemStatus,
    isLoading: statusLoading,
    incrementJobs,
    incrementImprovements,
    incrementResumes,
  } = useStatusCache();

  // Check if LLM is configured
  const isLlmConfigured = !statusLoading && systemStatus?.llm_configured;
  // Agent mode: the user's coding agent tailors; the button shows a prompt for it.
  const agentMode = !statusLoading && Boolean(systemStatus?.agent_mode);
  const [showAgentPrompt, setShowAgentPrompt] = useState(false);

  useEffect(() => {
    let cancelled = false;

    void (async () => {
      try {
        const rows = await fetchResumeList(true);
        if (cancelled) return;
        const ready = rows.filter((r) => r.is_master && r.processing_status === 'ready');
        const storedId = localStorage.getItem('master_resume_id');
        const initial =
          ready.find((r) => r.is_default_master) ??
          ready.find((r) => r.resume_id === storedId) ??
          ready[0];
        if (!initial) {
          router.push('/dashboard');
          return;
        }
        setMasters(ready);
        setMasterResumeId(initial.resume_id);
      } catch {
        if (cancelled) return;
        const storedId = localStorage.getItem('master_resume_id');
        if (storedId) setMasterResumeId(storedId);
        else router.push('/dashboard');
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [router]);

  useEffect(() => {
    let cancelled = false;

    const loadPromptConfig = async () => {
      setPromptLoading(true);
      try {
        const config = await fetchPromptConfig();
        if (!cancelled) {
          setPromptOptions(config.prompt_options || []);
          if (!hasUserSelectedPrompt.current) {
            setSelectedPromptId(
              isVisiblePromptId(config.default_prompt_id) ? config.default_prompt_id : 'keywords'
            );
          }
        }
      } catch (err) {
        console.error('Failed to load prompt config', err);
      } finally {
        if (!cancelled) {
          setPromptLoading(false);
        }
      }
    };

    void loadPromptConfig();
    return () => {
      cancelled = true;
    };
  }, []);

  const handleTextareaKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter') e.stopPropagation();
  };

  const buildConfirmPayload = (result: ImprovedResult) => {
    const sourceId = previewSourceIdRef.current ?? masterResumeId;
    if (!sourceId) {
      throw new Error('Master resume ID is missing.');
    }
    const resumePreview = result.data.resume_preview;
    if (!resumePreview || typeof resumePreview !== 'object' || Array.isArray(resumePreview)) {
      throw new Error('Resume preview data is invalid.');
    }
    const previewRecord = resumePreview as unknown as Record<string, unknown>;
    if (
      !previewRecord.personalInfo ||
      typeof previewRecord.personalInfo !== 'object' ||
      Array.isArray(previewRecord.personalInfo)
    ) {
      throw new Error('Resume preview data is invalid.');
    }
    return {
      resume_id: sourceId,
      job_id: result.data.job_id,
      preview_id: result.data.preview_id ?? null,
      improved_data: resumePreview as ResumeData,
      improvements:
        result.data.improvements?.map((item) => ({
          suggestion: item.suggestion,
          lineNumber: typeof item.lineNumber === 'number' ? item.lineNumber : null,
        })) ?? [],
      forced_keywords: [],
      master_skills_to_add: [],
    };
  };

  const confirmAndNavigate = async (result: ImprovedResult, token: number) => {
    let confirmed = confirmedResponses.current.get(result);
    if (!confirmed) {
      const expiresAt = Date.parse(result.data.preview_expires_at ?? '');
      if (Number.isFinite(expiresAt) && expiresAt <= Date.now()) {
        throw new Error('Preview expired');
      }
      const payload = buildConfirmPayload(result);
      for (let attempt = 0; ; attempt += 1) {
        try {
          confirmed = await confirmImproveResume(payload);
          break;
        } catch (failure) {
          const confirmationBusy =
            failure instanceof Error &&
            /confirmation is already in progress|confirmation ownership expired/i.test(
              failure.message
            );
          if (!confirmationBusy || attempt >= 4) throw failure;
          await new Promise((resolve) => setTimeout(resolve, 1200));
          if (!isCurrent(token)) return;
        }
      }
      // Acknowledgement is durable even if a later client effect fails.
      confirmedResponses.current.set(result, confirmed);
    }
    if (!isCurrent(token)) return;
    const newResumeId = confirmed?.data?.resume_id;
    if (newResumeId && !countedResumes.current.has(newResumeId)) {
      countedResumes.current.add(newResumeId);
      incrementImprovements();
      incrementResumes();
    }
    if (newResumeId) {
      router.push(`/resumes/${encodeURIComponent(newResumeId)}`);
      return;
    }
    throw new Error('Confirmation completed without a resume ID.');
  };

  const getGenerateValidationError = (trimmedDescription: string) => {
    if (!trimmedDescription) return null;
    if (trimmedDescription.length < 50) {
      return t('tailor.errors.jobDescriptionTooShort');
    }
    return null;
  };

  const runGenerate = async (
    resumeId: string,
    description: string,
    token: number,
    prepared?: HeavyPreparation & { resumeId: string; jobId: string },
    skipAnswers = false
  ): Promise<boolean | undefined> => {
    setError(null);
    setProgressStage(null);
    setProgressStageComplete(false);
    setWithHeavyPreparation(selectedPromptId === 'heavy');
    setIsGenerating(true);
    let stopProgress: (() => void) | null = null;
    try {
      // 1. Upload Job Description
      // The API expects an array of strings
      previewSourceIdRef.current = resumeId;
      if (!prepared && selectedPromptId === 'heavy') setProgressStage('upload_offer');
      const jobId = prepared?.jobId ?? (await uploadJobDescriptions([description], resumeId));
      if (!isCurrent(token)) return;
      if (!prepared) incrementJobs();
      if (!prepared) {
        const preparationProgressId = selectedPromptId === 'heavy' ? newProgressId() : undefined;
        if (preparationProgressId) {
          stopProgress = subscribeToProgress(preparationProgressId, (stage) => {
            if (isCurrent(token)) setProgressStage(stage);
          });
          setProgressStage('prepare_questions');
        }
        const preparation = await prepareHeavy(
          resumeId,
          jobId,
          selectedPromptId,
          preparationProgressId
        );
        stopProgress?.();
        stopProgress = null;
        if (!isCurrent(token)) return;
        if (preparation.questions.length > 0) {
          setProgressStage('prepare_questions_done');
          setProgressStageComplete(true);
          setHeavyPreparation({ ...preparation, resumeId, jobId });
          setHeavyAnswers({});
          return true;
        }
        if (selectedPromptId === 'heavy') {
          setError(t('tailor.heavyNoQuestions'));
          return false;
        }
      }

      // 2. Preview Resume
      const progressId = newProgressId();
      stopProgress = subscribeToProgress(progressId, (stage) => {
        if (isCurrent(token)) setProgressStage(stage);
      });
      // Fit pages the way the source resume is formatted.
      const templateSettings =
        masters.find((m) => m.resume_id === resumeId)?.template_settings ??
        DEFAULT_TEMPLATE_SETTINGS;
      const result = await previewImproveResume(resumeId, jobId, selectedPromptId, {
        ...buildPreviewLengthOptions(tailorLength, toPageFitSettings(templateSettings, locale)),
        progressId,
        ...(prepared
          ? {
              heavyAnswers: prepared.questions
                .filter((question) => {
                  const level = heavyAnswers[question.id]?.level;
                  return (
                    !skipAnswers &&
                    (selectedPromptId === 'heavy'
                      ? Boolean(level)
                      : ['used', 'basic'].includes(level ?? ''))
                  );
                })
                .map((question) => ({
                  id: question.id,
                  keyword: question.keyword,
                  level: heavyAnswers[question.id].level,
                  context: heavyAnswers[question.id].context.trim(),
                  answer: `${heavyAnswers[question.id].level === 'used' ? 'I have used' : heavyAnswers[question.id].level === 'basic' ? 'I have basic knowledge of' : 'I do not have experience with'} ${question.keyword}${heavyAnswers[question.id].level === 'used' ? ' in practice' : ''}.${heavyAnswers[question.id].context.trim() ? ` ${heavyAnswers[question.id].context.trim()}` : ''}`,
                })),
              heavySourceFingerprint: prepared.fingerprint,
            }
          : {}),
      });
      if (!isCurrent(token)) return;
      try {
        await confirmAndNavigate(result, token);
      } catch (confirmError) {
        if (!isCurrent(token)) return;
        console.error(confirmError);
        setError(t('tailor.errors.failedToConfirm'));
      }
      return false;
    } catch (err) {
      if (!isCurrent(token)) return;
      console.error(err);
      setError(getPreviewErrorMessage(err, t));
    } finally {
      stopProgress?.();
      if (isCurrent(token)) setIsGenerating(false);
    }
  };

  const handleHeavyContinue = async (skipAnswers = false) => {
    if (!heavyPreparation || isLoading) return;
    if (
      selectedPromptId === 'heavy' &&
      (skipAnswers ||
        !heavyPreparation.questions.every((question) => Boolean(heavyAnswers[question.id]?.level)))
    ) {
      return;
    }
    const token = begin();
    if (token === null) return;
    setIsLoading(true);
    setError(null);
    startTimer();
    try {
      await runGenerate(
        heavyPreparation.resumeId,
        jobDescription.trim(),
        token,
        heavyPreparation,
        skipAnswers
      );
      if (isCurrent(token)) setHeavyPreparation(null);
    } finally {
      if (isCurrent(token)) {
        setIsLoading(false);
        stopTimer();
      }
    }
  };

  const handleGenerate = async () => {
    const trimmedDescription = jobDescription.trim();
    if (!trimmedDescription || !masterResumeId) return;
    const validationError = getGenerateValidationError(trimmedDescription);
    if (validationError) {
      setError(validationError);
      return;
    }
    setHeavyPreparation(null);
    const resumeId = masterResumeId;
    const token = begin();
    if (token === null) return;
    setIsLoading(true);
    setError(null);
    startTimer();
    let questionsPending = false;
    try {
      questionsPending = (await runGenerate(resumeId, trimmedDescription, token)) === true;
    } finally {
      if (isCurrent(token)) {
        setIsLoading(false);
        if (questionsPending) pauseTimer();
        else stopTimer();
      }
    }
  };

  const handleImportOfferUrl = async () => {
    const url = jobOfferUrl.trim();
    if (!url || isImportingOffer || isLoading) return;
    setIsImportingOffer(true);
    setError(null);
    setOfferImported(false);
    try {
      const imported = await importJobOfferUrl(url);
      if (!imported.job_description.trim()) {
        throw new Error(t('queue.errors.importFailed'));
      }
      setJobDescription(imported.job_description);
      setHeavyPreparation(null);
      setOfferImported(true);
    } catch (err) {
      console.error('Failed to import job offer URL', err);
      setError(err instanceof Error && err.message ? err.message : t('queue.errors.importFailed'));
    } finally {
      setIsImportingOffer(false);
    }
  };

  const allHeavyQuestionsAnswered =
    heavyPreparation?.questions.every((question) => Boolean(heavyAnswers[question.id]?.level)) ??
    true;

  const fallbackPromptOptions = [
    {
      id: 'nudge',
      label: t('tailor.promptOptions.nudge.label'),
      description: t('tailor.promptOptions.nudge.description'),
    },
    {
      id: 'keywords',
      label: t('tailor.promptOptions.keywords.label'),
      description: t('tailor.promptOptions.keywords.description'),
    },
    {
      id: 'full',
      label: t('tailor.promptOptions.full.label'),
      description: t('tailor.promptOptions.full.description'),
    },
    {
      id: 'heavy',
      label: t('tailor.promptOptions.heavy.label'),
      description: t('tailor.promptOptions.heavy.description'),
    },
  ];
  const visiblePromptOptions = (promptOptions.length > 0 ? promptOptions : fallbackPromptOptions)
    .filter((option) => isVisiblePromptId(option.id))
    .map((option) => ({
      id: option.id,
      label: t(`tailor.promptOptions.${option.id}.label`),
      description: t(`tailor.promptOptions.${option.id}.description`),
    }));

  return (
    <PageFrame width="narrow" className="my-auto">
      <PageHeader className="p-6 md:p-6">
        <PageHeader.Back href="/dashboard">{t('common.back')}</PageHeader.Back>
        <PageHeader.Title>{t('tailor.heroTitle')}</PageHeader.Title>
        <PageHeader.Subtitle>{t('tailor.subtitle')}</PageHeader.Subtitle>
        <PageHeader.Actions>
          <Link href="/queue" className={buttonClass({ variant: 'outline', size: 'sm' })}>
            <ListNumbers aria-hidden="true" />
            {t('nav.queue')}
          </Link>
        </PageHeader.Actions>
      </PageHeader>

      <div className="p-6">
        <div className="space-y-3">
          {agentMode && (
            <Alert tone="info" title={t('agentPrompt.modeTitle')}>
              {t('agentPrompt.tailorPageMessage')}
            </Alert>
          )}

          {/* LLM Not Configured Warning */}
          {!statusLoading && !isLlmConfigured && !agentMode && (
            <LlmSetupAlert
              titleKey="tailor.setupRequiredTitle"
              messageKey="tailor.noApiKeyMessage"
              actionKey="tailor.configureApiKey"
            />
          )}

          <div className="grid gap-4">
            {masters.length > 1 ? (
              <Dropdown
                label={t('tailor.selectResume')}
                description={t('tailor.selectResumeDescription')}
                options={masters.map((m) => ({ id: m.resume_id, label: masterLabel(m) }))}
                value={masterResumeId ?? ''}
                onChange={(value) => {
                  setMasterResumeId(value);
                  setHeavyPreparation(null);
                }}
                disabled={isLoading || promptLoading}
              />
            ) : (
              (masters.length === 1 || !masterResumeId) && (
                <div className="space-y-1">
                  <span className={cn('block', labelClass)}>{t('tailor.tailoringLabel')}</span>
                  <p className="text-sm text-ink-soft">{t('tailor.selectResumeDescription')}</p>
                  <p className="flex min-h-10 items-center font-mono text-sm font-bold break-words text-ink">
                    {masters.length === 1 ? masterLabel(masters[0]) : t('common.loading')}
                  </p>
                </div>
              )
            )}

            <Dropdown
              options={visiblePromptOptions}
              value={selectedPromptId}
              onChange={(value) => {
                hasUserSelectedPrompt.current = true;
                setSelectedPromptId(value);
                setHeavyPreparation(null);
              }}
              label={t('tailor.promptLabel')}
              description={t('tailor.promptDescription')}
              disabled={isLoading || promptLoading}
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <Dropdown
              options={TAILOR_PAGE_LIMITS.map((limit) => ({
                id: String(limit ?? 'none'),
                label: t(`tailor.length.pageLimitOptions.${limit ?? 'none'}`),
              }))}
              value={String(tailorLength.maxPages ?? 'none')}
              onChange={(value) =>
                updateTailorLength({
                  maxPages: (value === 'none' ? null : Number(value)) as TailorPageLimit,
                })
              }
              label={t('tailor.length.pageLimitLabel')}
              description={t('tailor.length.pageLimitDescription')}
              disabled={isLoading}
            />
          </div>

          <div className="space-y-2">
            <Label htmlFor="tailor-job-url">{t('queue.form.jobUrlLabel')}</Label>
            <div className="flex flex-col gap-3 sm:flex-row">
              <Input
                id="tailor-job-url"
                type="url"
                placeholder={t('queue.form.jobUrlPlaceholder')}
                value={jobOfferUrl}
                onChange={(event) => {
                  setJobOfferUrl(event.target.value);
                  setOfferImported(false);
                }}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') {
                    event.preventDefault();
                    void handleImportOfferUrl();
                  }
                }}
                disabled={isLoading || isImportingOffer}
                aria-describedby="tailor-job-url-hint"
              />
              <Button
                type="button"
                variant="outline"
                onClick={() => void handleImportOfferUrl()}
                disabled={isLoading || isImportingOffer || !jobOfferUrl.trim()}
              >
                {isImportingOffer ? (
                  <>
                    <SpinnerGap className="animate-spin" aria-hidden="true" />
                    {t('queue.form.importingUrl')}
                  </>
                ) : (
                  t('queue.form.importUrl')
                )}
              </Button>
            </div>
            <p id="tailor-job-url-hint" className="text-sm text-ink-soft">
              {t('tailor.offerUrlHint')}
            </p>
            {offerImported && (
              <p role="status" className="text-sm text-primary">
                {t('tailor.offerImported')}
              </p>
            )}
          </div>

          <div className="space-y-2">
            <Label htmlFor="job-description">{t('tailor.pasteJobDescription')}</Label>
            <div className="relative">
              <Textarea
                id="job-description"
                aria-describedby="job-description-hint"
                placeholder={t('tailor.jobDescriptionPlaceholder')}
                className="min-h-48 resize-none p-4 pb-8"
                value={jobDescription}
                onChange={(e) => {
                  setJobDescription(e.target.value);
                  setOfferImported(false);
                  setHeavyPreparation(null);
                }}
                onKeyDown={handleTextareaKeyDown}
                disabled={isLoading}
              />
              <div className="absolute bottom-2 right-2 font-mono text-xs tabular-nums text-steel pointer-events-none">
                {t('tailor.charactersCount', { count: jobDescription.length })}
              </div>
            </div>
            <p id="job-description-hint" className="text-sm text-ink-soft">
              {t('tailor.jobDescriptionHint')}
            </p>
          </div>

          <FadePresence show={!!error}>
            <Alert tone="error">{error}</Alert>
          </FadePresence>

          {heavyPreparation && (
            <section
              className="space-y-4 border-2 border-line p-4"
              aria-label={t('tailor.heavyQuestionsTitle')}
            >
              <h2 className="font-serif text-xl">{t('tailor.heavyQuestionsTitle')}</h2>
              <p className="text-sm text-ink-soft">
                {t(
                  selectedPromptId === 'heavy'
                    ? 'tailor.heavyQuestionsRequiredHelp'
                    : 'tailor.heavyQuestionsHelp'
                )}
              </p>
              {heavyPreparation.questions.map((question) => (
                <div key={question.id} className="space-y-2 border border-line p-3">
                  <p className="text-sm font-medium">{question.question}</p>
                  <div className="flex flex-wrap gap-3" role="group" aria-label={question.question}>
                    {(['used', 'basic', 'none'] as const).map((level) => (
                      <Button
                        key={level}
                        type="button"
                        size="sm"
                        variant={heavyAnswers[question.id]?.level === level ? 'default' : 'outline'}
                        aria-pressed={heavyAnswers[question.id]?.level === level}
                        onClick={() =>
                          setHeavyAnswers((current) => ({
                            ...current,
                            [question.id]: {
                              level,
                              context: current[question.id]?.context ?? '',
                            },
                          }))
                        }
                        disabled={isLoading}
                      >
                        {t(
                          `tailor.heavyChoice${level === 'used' ? 'Used' : level === 'basic' ? 'Basic' : 'None'}`
                        )}
                      </Button>
                    ))}
                  </div>
                  {heavyAnswers[question.id]?.level &&
                    heavyAnswers[question.id].level !== 'none' && (
                      <Textarea
                        aria-label={t('tailor.heavyContext')}
                        placeholder={t('tailor.heavyContext')}
                        className="min-h-12"
                        maxLength={240}
                        value={heavyAnswers[question.id]?.context ?? ''}
                        onChange={(event) =>
                          setHeavyAnswers((current) => ({
                            ...current,
                            [question.id]: {
                              ...current[question.id],
                              context: event.target.value,
                            },
                          }))
                        }
                        onKeyDown={handleTextareaKeyDown}
                        disabled={isLoading}
                      />
                    )}
                </div>
              ))}
              <div className="flex flex-wrap gap-3">
                <Button
                  onClick={() => handleHeavyContinue(false)}
                  disabled={
                    isLoading || (selectedPromptId === 'heavy' && !allHeavyQuestionsAnswered)
                  }
                >
                  {t('tailor.heavyContinue')}
                </Button>
                {selectedPromptId !== 'heavy' && (
                  <Button
                    variant="outline"
                    onClick={() => handleHeavyContinue(true)}
                    disabled={isLoading}
                  >
                    {t('tailor.heavySkip')}
                  </Button>
                )}
              </div>
            </section>
          )}

          <Button
            size="lg"
            onClick={agentMode ? () => setShowAgentPrompt(true) : handleGenerate}
            disabled={
              isLoading ||
              statusLoading ||
              !jobDescription.trim() ||
              !(isLlmConfigured || agentMode) ||
              !masterResumeId ||
              Boolean(heavyPreparation)
            }
            className="w-full"
          >
            {isLoading ? (
              <>
                <SpinnerGap className="w-5 h-5 animate-spin" />
                {t('common.processing')}
                {elapsed > 0 && <span className="text-xs tabular-nums">{elapsed}s</span>}
              </>
            ) : statusLoading ? (
              <>
                <SpinnerGap className="w-5 h-5 animate-spin" />
                {t('common.checking')}
              </>
            ) : agentMode ? (
              t('agentPrompt.getPrompt')
            ) : !isLlmConfigured ? (
              t('tailor.configureApiKeyFirst')
            ) : (
              t('tailor.generateTailored')
            )}
          </Button>

          {(isGenerating || (heavyPreparation && selectedPromptId === 'heavy')) && (
            <TailorProgress
              stage={progressStage}
              elapsed={elapsed}
              stageComplete={progressStageComplete}
              isHeavy={selectedPromptId === 'heavy'}
              withHeavyPreparation={withHeavyPreparation}
              withSelection={tailorLength.maxPages != null}
              withPageCheck={tailorLength.maxPages != null}
              withRewrite={selectedPromptId !== 'nudge' && selectedPromptId !== 'heavy'}
            />
          )}
        </div>
      </div>

      <AgentPromptDialog
        task={showAgentPrompt ? 'tailor' : null}
        resumeId={masterResumeId ?? ''}
        jobDescription={jobDescription}
        onClose={() => setShowAgentPrompt(false)}
      />
    </PageFrame>
  );
}
