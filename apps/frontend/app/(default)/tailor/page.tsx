'use client';

import React, { useState, useEffect, useRef, useCallback } from 'react';
import { useRouter } from 'next/navigation';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Label, labelClass } from '@/components/ui/label';
import { Alert } from '@/components/ui/alert';
import { PageFrame } from '@/components/ui/page-frame';
import { PageHeader } from '@/components/ui/page-header';
import { LlmSetupAlert } from '@/components/common/llm-setup-alert';
import { AgentPromptDialog } from '@/components/agent/agent-prompt-dialog';
import { FadePresence } from '@/components/common/presence';
import {
  fetchTailoringOperation,
  fetchResumeCreationQuota,
  importJobOfferUrl,
  JobOfferImportError,
  cancelHeavyPreparation,
  prepareQueueHeavy,
  startTailoringOperation,
  ResumeCreationQuotaError,
  type QueueItem,
  type HeavyPreparation,
  type HeavyQuestionContext,
  fetchResumeList,
  type ResumeListItem,
} from '@/lib/api/resume';
import { newProgressId, subscribeToProgress, type ProgressTiming } from '@/lib/api/progress';
import {
  DEFAULT_TAILOR_LENGTH,
  TAILOR_PAGE_LIMITS,
  readTailorLength,
  writeTailorLength,
  type TailorLengthSettings,
  type TailorPageLimit,
} from '@/lib/utils/tailor-length-settings';
import { fetchPromptConfig, type PromptOption } from '@/lib/api/config';
import { Dropdown } from '@/components/ui/dropdown';
import { useStatusCache } from '@/lib/context/status-cache';
import {
  ArrowLeft,
  ArrowRight,
  CaretDown,
  CheckCircle,
  SpinnerGap,
  X,
} from '@phosphor-icons/react';
import { useTranslations } from '@/lib/i18n';
import { TailorProgress } from '@/components/tailor/tailor-progress';
import { HeavyPlusAnalysisView } from '@/components/tailor/heavy-plus-analysis';
import { useOperationOwner } from '@/hooks/use-operation-owner';
import { cn } from '@/lib/utils';
import { playAttentionSound, unlockAttentionSound } from '@/lib/attention-sound';

const VISIBLE_PROMPT_IDS = ['heavy', 'heavy_plus', 'ronaldinho'] as const;
const TAILOR_DRAFT_STORAGE_KEY = 'active_tailor_draft';

type TailorDraft = {
  step?: number;
  masterResumeId?: string | null;
  jobDescription?: string;
  jobOfferUrl?: string;
  offerImported?: boolean;
  manualOffer?: { title: string; company: string; description: string };
  selectedPromptId?: string;
  heavyPreparation?: HeavyPreparation & { resumeId: string; jobDescription: string };
  heavyAnswers?: Record<string, { level: 'used' | 'basic' | 'none'; context: string }>;
  ronaldinhoAnswers?: Record<string, RonaldinhoAnswer>;
  withHeavyPreparation?: boolean;
};

const isVisiblePromptId = (id: string): id is (typeof VISIBLE_PROMPT_IDS)[number] =>
  VISIBLE_PROMPT_IDS.includes(id as (typeof VISIBLE_PROMPT_IDS)[number]);
const isHeavyPromptId = (id: string) =>
  id === 'heavy' || id === 'heavy_plus' || id === 'ronaldinho';

const isValidHttpUrl = (value: string) => {
  try {
    const url = new URL(value);
    return ['http:', 'https:'].includes(url.protocol) && url.hostname.includes('.');
  } catch {
    return false;
  }
};

const masterLabel = (m: ResumeListItem) => m.title || m.filename || m.resume_id;

const formatManualOffer = (offer: { title: string; company: string; description: string }) =>
  [
    offer.title.trim() && `Stanowisko: ${offer.title.trim()}`,
    offer.company.trim() && `Firma: ${offer.company.trim()}`,
    offer.description.trim(),
  ]
    .filter(Boolean)
    .join('\n\n');

type RonaldinhoAnswer = {
  activities: string[];
  contextIds: string[];
  none: boolean;
  answer?: 'yes' | 'no';
};

export default function TailorPage() {
  const { t } = useTranslations();
  const router = useRouter();
  const { begin, isCurrent } = useOperationOwner('tailor');
  const [jobDescription, setJobDescription] = useState('');
  const [jobOfferUrl, setJobOfferUrl] = useState('');
  const [isImportingOffer, setIsImportingOffer] = useState(false);
  const [offerImported, setOfferImported] = useState(false);
  const [manualOffer, setManualOffer] = useState({ title: '', company: '', description: '' });
  const [manualMode, setManualMode] = useState(false);
  const [manualOpen, setManualOpen] = useState(false);
  const offerImportInFlightRef = useRef(false);
  const lastAttemptedOfferUrlRef = useRef('');
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [masterResumeId, setMasterResumeId] = useState<string | null>(null);
  const [masters, setMasters] = useState<ResumeListItem[]>([]);
  const [mastersLoaded, setMastersLoaded] = useState(false);
  const [step, setStep] = useState(1);
  const [resumeQuota, setResumeQuota] = useState<{
    remaining: number;
    limit: number;
  } | null>(null);
  const [promptOptions, setPromptOptions] = useState<PromptOption[]>([]);
  const [selectedPromptId, setSelectedPromptId] = useState('ronaldinho');
  const [heavyPreparation, setHeavyPreparation] = useState<
    (HeavyPreparation & { resumeId: string; jobDescription: string }) | null
  >(null);

  useEffect(() => {
    const operationId = heavyPreparation?.match_operation_id;
    return () => {
      if (operationId) void cancelHeavyPreparation(operationId);
    };
  }, [heavyPreparation?.match_operation_id]);
  const [heavyAnswers, setHeavyAnswers] = useState<
    Record<string, { level: 'used' | 'basic' | 'none'; context: string }>
  >({});
  const [ronaldinhoAnswers, setRonaldinhoAnswers] = useState<Record<string, RonaldinhoAnswer>>({});
  const [promptLoading, setPromptLoading] = useState(false);
  const hasUserSelectedPrompt = useRef(false);
  // Live stage of the running preview (null until the first update).
  const [progressStage, setProgressStage] = useState<string | null>(null);
  const [progressTiming, setProgressTiming] = useState<ProgressTiming | null>(null);
  const [progressStageComplete, setProgressStageComplete] = useState(false);
  const [withHeavyPreparation, setWithHeavyPreparation] = useState(false);
  const [isGenerating, setIsGenerating] = useState(false);
  const [tailoringOperation, setTailoringOperation] = useState<QueueItem | null>(null);
  const operationRunning =
    tailoringOperation?.status === 'pending' || tailoringOperation?.status === 'processing';
  const redirectedResumeIdRef = useRef<string | null>(null);
  const draftRestoredRef = useRef(false);
  const skipInitialDraftWriteRef = useRef(true);
  const [elapsed, setElapsed] = useState(0);
  const {
    status: systemStatus,
    isLoading: statusLoading,
    incrementJobs,
    incrementImprovements,
    incrementResumes,
  } = useStatusCache();
  // Page limit / bullet cap for tailoring; loaded from storage after mount.
  const [tailorLength, setTailorLength] = useState<TailorLengthSettings>(DEFAULT_TAILOR_LENGTH);
  const [interviewMaxPages, setInterviewMaxPages] = useState<TailorPageLimit>(null);
  const activeMaxPages = ['ronaldinho'].includes(selectedPromptId)
    ? interviewMaxPages
    : tailorLength.maxPages;

  useEffect(() => {
    setTailorLength(readTailorLength());
  }, []);

  useEffect(() => {
    try {
      const savedDraft = localStorage.getItem(TAILOR_DRAFT_STORAGE_KEY);
      if (savedDraft) {
        const draft = JSON.parse(savedDraft) as TailorDraft;
        if (typeof draft.step === 'number' && draft.step >= 1 && draft.step <= 4) {
          setStep(draft.step);
        }
        if (draft.masterResumeId) setMasterResumeId(draft.masterResumeId);
        if (typeof draft.jobDescription === 'string') setJobDescription(draft.jobDescription);
        if (typeof draft.jobOfferUrl === 'string') setJobOfferUrl(draft.jobOfferUrl);
        if (typeof draft.offerImported === 'boolean') setOfferImported(draft.offerImported);
        if (draft.manualOffer) {
          setManualOffer(draft.manualOffer);
          setManualMode(true);
          setManualOpen(true);
        }
        if (typeof draft.selectedPromptId === 'string') {
          setSelectedPromptId(draft.selectedPromptId);
          hasUserSelectedPrompt.current = true;
        }
        if (draft.heavyPreparation) setHeavyPreparation(draft.heavyPreparation);
        if (draft.heavyAnswers) setHeavyAnswers(draft.heavyAnswers);
        if (draft.ronaldinhoAnswers) setRonaldinhoAnswers(draft.ronaldinhoAnswers);
        if (typeof draft.withHeavyPreparation === 'boolean') {
          setWithHeavyPreparation(draft.withHeavyPreparation);
        }
      }
    } catch (err) {
      console.error('Failed to restore tailoring draft', err);
      localStorage.removeItem(TAILOR_DRAFT_STORAGE_KEY);
    }
    draftRestoredRef.current = true;

    const operationId = localStorage.getItem('active_tailor_operation_id');
    if (!operationId) return;
    const savedDescription = localStorage.getItem('active_tailor_job_description');
    if (savedDescription) setJobDescription(savedDescription);
    let cancelled = false;
    const refresh = async () => {
      try {
        const operation = await fetchTailoringOperation(operationId);
        if (cancelled) return;
        setTailoringOperation(operation);
        setMasterResumeId(operation.resume_id);
        setStep(4);
        localStorage.setItem('master_resume_id', operation.resume_id);
        setSelectedPromptId(operation.prompt_id || 'ronaldinho');
        hasUserSelectedPrompt.current = true;
        setWithHeavyPreparation(isHeavyPromptId(operation.prompt_id || ''));
        setIsGenerating(operation.status === 'pending' || operation.status === 'processing');
        const startedAt = Date.parse(operation.created_at);
        if (Number.isFinite(startedAt)) {
          setElapsed(Math.max(0, Math.floor((Date.now() - startedAt) / 1000)));
        }
        window.clearInterval(interval);
      } catch {
        // The start request may still be committing after a quick page refresh.
      }
    };
    const interval = window.setInterval(() => void refresh(), 2000);
    void refresh();
    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, []);

  useEffect(() => {
    if (!draftRestoredRef.current || skipInitialDraftWriteRef.current || operationRunning) {
      skipInitialDraftWriteRef.current = false;
      return;
    }
    const draft: TailorDraft = {
      step,
      masterResumeId,
      jobDescription,
      jobOfferUrl,
      offerImported,
      manualOffer: manualMode ? manualOffer : undefined,
      selectedPromptId,
      heavyPreparation: heavyPreparation ?? undefined,
      heavyAnswers,
      ronaldinhoAnswers,
      withHeavyPreparation,
    };
    localStorage.setItem(TAILOR_DRAFT_STORAGE_KEY, JSON.stringify(draft));
  }, [
    heavyAnswers,
    heavyPreparation,
    jobDescription,
    jobOfferUrl,
    masterResumeId,
    offerImported,
    manualMode,
    manualOffer,
    operationRunning,
    ronaldinhoAnswers,
    selectedPromptId,
    step,
    withHeavyPreparation,
  ]);

  useEffect(() => {
    if (!tailoringOperation || !['pending', 'processing'].includes(tailoringOperation.status))
      return;
    let cancelled = false;
    const refresh = async () => {
      try {
        const operation = await fetchTailoringOperation(tailoringOperation.item_id);
        if (cancelled) return;
        setTailoringOperation(operation);
        setIsGenerating(operation.status === 'pending' || operation.status === 'processing');
        const startedAt = Date.parse(operation.created_at);
        if (Number.isFinite(startedAt)) {
          setElapsed(Math.max(0, Math.floor((Date.now() - startedAt) / 1000)));
        }
        if (operation.status === 'completed') {
          incrementImprovements();
          incrementResumes();
        }
      } catch (err) {
        console.error('Failed to refresh tailoring operation', err);
      }
    };
    const interval = window.setInterval(() => void refresh(), 2000);
    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, [incrementImprovements, incrementResumes, tailoringOperation]);

  useEffect(() => {
    if (!tailoringOperation?.job_id || tailoringOperation.status !== 'processing') return;
    return subscribeToProgress(tailoringOperation.job_id, (stage, timing) => {
      setProgressStage(stage);
      setProgressTiming(timing ?? null);
    });
  }, [tailoringOperation?.job_id, tailoringOperation?.status]);

  useEffect(() => {
    const resumeId =
      tailoringOperation?.status === 'completed' ? tailoringOperation.tailored_resume_id : null;
    if (!resumeId || redirectedResumeIdRef.current === resumeId) return;
    redirectedResumeIdRef.current = resumeId;
    localStorage.removeItem('active_tailor_operation_id');
    localStorage.removeItem(TAILOR_DRAFT_STORAGE_KEY);
    router.push(`/resumes/${encodeURIComponent(resumeId)}`);
  }, [router, tailoringOperation?.status, tailoringOperation?.tailored_resume_id]);

  const updateTailorLength = (patch: Partial<TailorLengthSettings>) => {
    const next = { ...tailorLength, ...patch };
    setTailorLength(next);
    writeTailorLength(next);
  };
  // Elapsed timer for long operations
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

  // Check if LLM is configured
  const isLlmConfigured = !statusLoading && systemStatus?.llm_configured;
  // Agent mode: the user's coding agent tailors; the button shows a prompt for it.
  const agentMode = !statusLoading && Boolean(systemStatus?.agent_mode);
  const [showAgentPrompt, setShowAgentPrompt] = useState(false);
  const getQueueErrorMessage = (error: unknown) =>
    error instanceof ResumeCreationQuotaError
      ? t('queue.errors.resumeQuotaReached')
      : t('queue.errors.addFailed');

  useEffect(() => {
    let cancelled = false;
    void fetchResumeCreationQuota()
      .then((quota) => {
        if (!cancelled && quota.enabled && quota.limit != null && quota.remaining != null) {
          setResumeQuota({ remaining: quota.remaining, limit: quota.limit });
        }
      })
      .catch(() => {
        if (!cancelled) setResumeQuota(null);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;

    void (async () => {
      try {
        const rows = await fetchResumeList(true);
        if (cancelled) return;
        const ready = rows.filter((r) => r.is_master && r.processing_status === 'ready');
        setMastersLoaded(true);
        let draftResumeId: string | null = null;
        try {
          const savedDraft = localStorage.getItem(TAILOR_DRAFT_STORAGE_KEY);
          if (savedDraft) {
            draftResumeId = (JSON.parse(savedDraft) as TailorDraft).masterResumeId ?? null;
          }
        } catch {
          // A malformed draft should not prevent loading the available master resumes.
        }
        const storedId = localStorage.getItem('master_resume_id');
        const initial =
          ready.find((r) => r.resume_id === draftResumeId) ??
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
        setMastersLoaded(true);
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
              isVisiblePromptId(config.default_prompt_id) ? config.default_prompt_id : 'ronaldinho'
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

  const getGenerateValidationError = useCallback(
    (trimmedDescription: string) => {
      if (!trimmedDescription) return null;
      if (trimmedDescription.length < 50) {
        return t('tailor.errors.jobDescriptionTooShort');
      }
      return null;
    },
    [t]
  );

  const buildPreparedAnswers = (preparation: HeavyPreparation, skipAnswers = false) => {
    if (isHeavyPromptId(selectedPromptId)) {
      return preparation.questions.flatMap((question) => {
        if (question.answer_mode === 'yes_no') {
          const answer = ronaldinhoAnswers[question.id]?.answer;
          if (answer !== 'yes' && answer !== 'no') return [];
          return {
            id: question.id,
            keyword: question.keyword,
            answer_mode: question.answer_mode,
            fact_kind: question.fact_kind,
            answer,
            cv_label: question.cv_label,
          };
        }
        if (
          question.answer_mode === 'activities' ||
          (!question.answer_mode && selectedPromptId === 'ronaldinho')
        ) {
          const answer = ronaldinhoAnswers[question.id];
          if (
            !answer ||
            (!answer.none &&
              (!answer.activities.length ||
                (Boolean(preparation.contexts?.length) && !answer.contextIds.length)))
          )
            return [];
          return {
            id: question.id,
            keyword: question.keyword,
            answer_mode: question.answer_mode ?? 'activities',
            fact_kind: question.fact_kind ?? 'experience',
            activities: answer?.none ? [] : (answer?.activities ?? []),
            context_ids: answer?.none ? [] : (answer?.contextIds ?? []),
            none: answer?.none ?? false,
          };
        }
        const answer = heavyAnswers[question.id];
        if (!answer?.level) return [];
        return {
          id: question.id,
          keyword: question.keyword,
          answer_mode: question.answer_mode ?? 'options',
          fact_kind: question.fact_kind ?? 'technical_skill',
          level: answer?.level,
          context: answer?.context.trim() ?? '',
        };
      });
    }
    return preparation.questions
      .filter((question) => {
        const level = heavyAnswers[question.id]?.level;
        return (
          !skipAnswers &&
          (isHeavyPromptId(selectedPromptId)
            ? Boolean(level)
            : ['used', 'basic'].includes(level ?? ''))
        );
      })
      .map((question) => ({
        id: question.id,
        keyword: question.keyword,
        level: heavyAnswers[question.id].level,
        context: heavyAnswers[question.id].context.trim(),
      }));
  };

  const enqueueTailoring = async (
    resumeId: string,
    description: string,
    preparation?: HeavyPreparation,
    skipAnswers = false
  ) => {
    const answers = preparation ? buildPreparedAnswers(preparation, skipAnswers) : undefined;
    const operationId = preparation?.match_operation_id ?? crypto.randomUUID();
    localStorage.setItem('active_tailor_operation_id', operationId);
    localStorage.setItem('active_tailor_job_description', description);
    localStorage.setItem('active_tailor_prompt_id', selectedPromptId);
    localStorage.setItem('master_resume_id', resumeId);
    const operation = await startTailoringOperation(
      operationId,
      resumeId,
      description,
      selectedPromptId,
      answers ?? [],
      preparation?.fingerprint ?? '',
      activeMaxPages,
      offerImported ? jobOfferUrl.trim() : undefined,
      preparation?.analysis ?? undefined
    );
    setTailoringOperation(operation);
    setIsGenerating(operation.status === 'pending' || operation.status === 'processing');
    incrementJobs();
    setHeavyPreparation(null);
    setHeavyAnswers({});
    setRonaldinhoAnswers({});
    localStorage.setItem('master_resume_id', resumeId);
  };

  const runGenerate = async (resumeId: string, description: string, token: number) => {
    setError(null);
    setProgressStage(null);
    setProgressTiming(null);
    setProgressStageComplete(false);
    setWithHeavyPreparation(isHeavyPromptId(selectedPromptId));
    setIsGenerating(true);
    let stopProgress: (() => void) | null = null;
    try {
      const preparationProgressId = newProgressId();
      stopProgress = subscribeToProgress(preparationProgressId, (stage, timing) => {
        if (isCurrent(token)) {
          setProgressStage(stage);
          setProgressTiming(timing ?? null);
        }
      });
      setProgressStage('prepare_questions');
      const preparation = await prepareQueueHeavy(
        resumeId,
        description,
        selectedPromptId,
        preparationProgressId
      );
      stopProgress?.();
      stopProgress = null;
      if (!isCurrent(token)) return;
      if (
        selectedPromptId === 'ronaldinho' &&
        preparation.questions.some((question) => {
          if (question.answer_mode === 'yes_no') return false;
          if (question.answer_mode === 'options') {
            return (
              !question.options ||
              Object.values(question.options).some(
                (option) => typeof option !== 'string' || !option.trim()
              )
            );
          }
          if (question.answer_mode && question.answer_mode !== 'activities') return true;
          const activities = question.activities;
          return (
            !activities ||
            activities.length < 2 ||
            activities.length > 4 ||
            activities.some((activity) => typeof activity !== 'string' || !activity.trim())
          );
        })
      ) {
        if (preparation.match_operation_id) {
          await cancelHeavyPreparation(preparation.match_operation_id);
        }
        setError(t('tailor.ronaldinho.invalidQuestions'));
        return false;
      }
      if (preparation.questions.length > 0) {
        setProgressStage('prepare_questions_done');
        setProgressStageComplete(true);
        setHeavyPreparation({ ...preparation, resumeId, jobDescription: description });
        setHeavyAnswers({});
        setRonaldinhoAnswers({});
        playAttentionSound();
        return true;
      }
      if (isHeavyPromptId(selectedPromptId) && selectedPromptId !== 'ronaldinho') {
        if (preparation.match_operation_id) {
          await cancelHeavyPreparation(preparation.match_operation_id);
        }
        setError(t('tailor.interviewNoQuestions'));
        return false;
      }
      await enqueueTailoring(resumeId, description, preparation);
    } catch (err) {
      if (!isCurrent(token)) return;
      console.error(err);
      setError(getQueueErrorMessage(err));
    } finally {
      stopProgress?.();
      if (isCurrent(token)) setIsGenerating(false);
    }
  };

  const handleHeavyContinue = async (skipAnswers = false) => {
    if (!heavyPreparation || isLoading) return;
    const token = begin();
    if (token === null) return;
    setIsLoading(true);
    setError(null);
    startTimer();
    try {
      await enqueueTailoring(
        heavyPreparation.resumeId,
        heavyPreparation.jobDescription,
        heavyPreparation,
        skipAnswers
      );
    } catch (err) {
      if (isCurrent(token)) {
        console.error('Failed to enqueue tailoring', err);
        if (heavyPreparation.match_operation_id) {
          await cancelHeavyPreparation(heavyPreparation.match_operation_id).catch(() => undefined);
        }
        setError(getQueueErrorMessage(err));
      }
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
    unlockAttentionSound();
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

  const handleImportOfferUrl = useCallback(
    async (rawUrl: string): Promise<string | null> => {
      const url = rawUrl.trim();
      if (!url || offerImportInFlightRef.current || isLoading) return null;
      lastAttemptedOfferUrlRef.current = url;
      if (!isValidHttpUrl(url)) {
        setError(t('queue.errors.importFailed'));
        setOfferImported(false);
        return null;
      }
      offerImportInFlightRef.current = true;
      setIsImportingOffer(true);
      setError(null);
      setOfferImported(false);
      try {
        const imported = await importJobOfferUrl(url);
        const description = imported.job_description.trim();
        if (!description) throw new Error(t('queue.errors.importFailed'));
        const validationError = getGenerateValidationError(description);
        if (validationError) throw new Error(validationError);
        setJobDescription(imported.job_description);
        setHeavyPreparation(null);
        setOfferImported(true);
        return imported.job_description;
      } catch (err) {
        console.error('Failed to import job offer URL', err);
        setError(
          err instanceof JobOfferImportError
            ? t(`queue.errors.${err.code}`)
            : err instanceof Error && err.message
              ? err.message
              : t('queue.errors.importFailed')
        );
        return null;
      } finally {
        offerImportInFlightRef.current = false;
        setIsImportingOffer(false);
      }
    },
    [getGenerateValidationError, isLoading, t]
  );

  useEffect(() => {
    const url = jobOfferUrl.trim();
    if (
      step !== 2 ||
      !url ||
      offerImported ||
      isImportingOffer ||
      lastAttemptedOfferUrlRef.current === url
    )
      return;
    const timer = window.setTimeout(() => {
      void handleImportOfferUrl(url);
    }, 500);
    return () => window.clearTimeout(timer);
  }, [handleImportOfferUrl, isImportingOffer, jobOfferUrl, offerImported, step]);

  const fallbackPromptOptions = [
    {
      id: 'nudge',
      label: t('tailor.promptOptions.nudge.label'),
      description: t('tailor.promptOptions.nudge.description'),
    },
    {
      id: 'full',
      label: t('tailor.promptOptions.full.label'),
      description: t('tailor.promptOptions.full.description'),
    },
    {
      id: 'heavy_plus',
      label: t('tailor.promptOptions.heavy_plus.label'),
      description: t('tailor.promptOptions.heavy_plus.description'),
    },
    {
      id: 'heavy',
      label: t('tailor.promptOptions.heavy.label'),
      description: t('tailor.promptOptions.heavy.description'),
    },
    {
      id: 'ronaldinho',
      label: t('tailor.promptOptions.ronaldinho.label'),
      description: t('tailor.promptOptions.ronaldinho.description'),
    },
  ];
  const visiblePromptOptions = (promptOptions.length > 0 ? promptOptions : fallbackPromptOptions)
    .filter((option) => isVisiblePromptId(option.id))
    .map((option) => ({
      id: option.id,
      label: t(`tailor.promptOptions.${option.id}.label`),
      description: t(`tailor.promptOptions.${option.id}.description`),
    }));
  const steps = ['resume', 'offer', 'settings', 'review'] as const;
  const activePromptLabel =
    visiblePromptOptions.find((option) => option.id === selectedPromptId)?.label ??
    selectedPromptId;
  const selectedMaster = masters.find((master) => master.resume_id === masterResumeId);
  const updateManualOffer = (next: typeof manualOffer) => {
    setManualOffer(next);
    setManualMode(true);
    setJobDescription(formatManualOffer(next));
    setHeavyPreparation(null);
    setHeavyAnswers({});
    setRonaldinhoAnswers({});
    setError(null);
  };
  const canAdvance =
    step === 1
      ? mastersLoaded && Boolean(masterResumeId)
      : step === 2
        ? manualMode
          ? manualOffer.description.trim().length >= 50
          : Boolean(jobOfferUrl.trim()) || jobDescription.trim().length >= 50
        : true;

  const advanceStep = async () => {
    if (step === 2) {
      let description = jobDescription.trim();
      if (!manualMode && jobOfferUrl.trim() && !offerImported) {
        const importedDescription = await handleImportOfferUrl(jobOfferUrl);
        if (!importedDescription) return;
        description = importedDescription.trim();
      }
      const validationError = getGenerateValidationError(description);
      if (validationError) {
        setError(validationError);
        return;
      }
    }
    setError(null);
    setStep((current) => Math.min(steps.length, current + 1));
  };

  return (
    <PageFrame width="narrow" className="min-w-0 max-w-full overflow-x-clip">
      <PageHeader className="grid grid-cols-1 items-center gap-4 px-4 py-6 sm:px-6 md:px-12 md:py-12 xl:grid-cols-[1fr_auto_1fr]">
        <PageHeader.Title className="min-w-0 text-center text-2xl sm:text-3xl md:text-4xl xl:col-start-2 xl:row-start-1 xl:w-max xl:whitespace-nowrap xl:text-5xl">
          {t('tailor.heroTitle')}
        </PageHeader.Title>
        {resumeQuota && (
          <div className="justify-self-center xl:col-start-3 xl:row-start-1 xl:justify-self-end">
            <span className="inline-flex whitespace-nowrap rounded-full border border-line bg-panel px-4 py-2 font-mono text-xs font-bold text-ink">
              {t('tailor.freeUsesRemaining', {
                remaining: resumeQuota.remaining,
                limit: resumeQuota.limit,
              })}
            </span>
          </div>
        )}
      </PageHeader>

      <div className="mx-auto w-full max-w-7xl p-6">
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

          <nav aria-label={t('tailor.steps.label')}>
            <ol className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {steps.map((stepKey, index) => {
                const stepNumber = index + 1;
                const current = stepNumber === step;
                return (
                  <li key={stepKey}>
                    <button
                      type="button"
                      aria-current={current ? 'step' : undefined}
                      disabled={stepNumber > step || isLoading || operationRunning}
                      onClick={() => setStep(stepNumber)}
                      className={cn(
                        'flex min-h-14 w-full items-center gap-3 rounded-md border border-line px-3 py-2 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:opacity-40',
                        current
                          ? 'bg-primary text-on-accent'
                          : 'bg-panel text-ink hover:bg-panel-hover'
                      )}
                    >
                      <span className="font-mono text-sm font-bold">0{stepNumber}</span>
                      <span className="text-sm font-bold">{t(`tailor.steps.${stepKey}`)}</span>
                    </button>
                  </li>
                );
              })}
            </ol>
          </nav>

          <section
            aria-labelledby="tailor-step-title"
            className="space-y-6 border border-line p-4 sm:p-6"
          >
            <h2
              id="tailor-step-title"
              className="font-serif text-3xl font-bold leading-tight md:text-4xl"
            >
              {t(`tailor.steps.${steps[step - 1]}`)}
            </h2>

            {step === 1 && (
              <div className="grid gap-4">
                {masters.length > 1 ? (
                  <Dropdown
                    label={t('tailor.selectResume')}
                    labelVisuallyHidden
                    options={masters.map((m) => ({ id: m.resume_id, label: masterLabel(m) }))}
                    value={masterResumeId ?? ''}
                    onChange={(value) => {
                      setMasterResumeId(value);
                      setHeavyPreparation(null);
                      setHeavyAnswers({});
                      setRonaldinhoAnswers({});
                    }}
                    disabled={isLoading || operationRunning || promptLoading}
                  />
                ) : (
                  <div>
                    <p className="flex min-h-12 items-center border border-line bg-panel px-4 font-mono text-sm font-bold break-words text-ink">
                      {mastersLoaded && masters.length === 1
                        ? masterLabel(masters[0])
                        : t('common.loading')}
                    </p>
                  </div>
                )}
              </div>
            )}

            {step === 2 && (
              <div className="space-y-6">
                <div className="space-y-2">
                  <Label htmlFor="tailor-job-url">{t('queue.form.jobUrlLabel')}</Label>
                  <div className="flex flex-col gap-3 sm:flex-row">
                    <div className="relative min-w-0 flex-1">
                      <Input
                        id="tailor-job-url"
                        type="url"
                        autoComplete="off"
                        autoCapitalize="none"
                        autoCorrect="off"
                        spellCheck={false}
                        placeholder={t('queue.form.jobUrlPlaceholder')}
                        value={jobOfferUrl}
                        onChange={(event) => {
                          setJobOfferUrl(event.target.value);
                          setManualMode(false);
                          setManualOpen(false);
                          lastAttemptedOfferUrlRef.current = '';
                          setError(null);
                          setJobDescription('');
                          setOfferImported(false);
                          setHeavyPreparation(null);
                        }}
                        onKeyDown={(event) => {
                          if (event.key === 'Enter') {
                            event.preventDefault();
                            void advanceStep();
                          }
                        }}
                        disabled={isLoading || isImportingOffer}
                        className={cn(
                          'job-offer-url-input pr-12',
                          offerImported &&
                            'job-offer-url-input-imported border-import-success bg-import-success-tint pl-11 focus-visible:border-import-success focus-visible:ring-import-success'
                        )}
                      />
                      {offerImported && (
                        <CheckCircle
                          aria-hidden="true"
                          className="absolute left-3 top-1/2 size-5 -translate-y-1/2 text-import-success"
                        />
                      )}
                      {jobOfferUrl && (
                        <button
                          type="button"
                          aria-label={t('common.clearInput')}
                          title={t('common.clearInput')}
                          disabled={isLoading || isImportingOffer}
                          onClick={() => {
                            setJobOfferUrl('');
                            setManualMode(false);
                            lastAttemptedOfferUrlRef.current = '';
                            setError(null);
                            setJobDescription('');
                            setOfferImported(false);
                            setHeavyPreparation(null);
                          }}
                          className="group absolute right-2 top-1/2 grid size-8 -translate-y-1/2 place-items-center text-ink opacity-100 transition-colors duration-200 hover:text-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:opacity-30"
                        >
                          <X
                            aria-hidden="true"
                            size={18}
                            className="transition-transform duration-200 group-hover:scale-110 group-hover:[stroke-width:2.5]"
                          />
                        </button>
                      )}
                    </div>
                  </div>
                  {offerImported && (
                    <p role="status" className="sr-only">
                      {t('tailor.offerImported')}
                    </p>
                  )}
                </div>
                <div className="border border-line bg-panel">
                  <button
                    type="button"
                    aria-expanded={manualOpen}
                    aria-controls="tailor-manual-offer"
                    disabled={isLoading || isImportingOffer}
                    onClick={() => {
                      if (!manualOpen && !manualMode) {
                        const next = {
                          ...manualOffer,
                          description:
                            offerImported && jobDescription
                              ? jobDescription
                              : manualOffer.description,
                        };
                        setJobOfferUrl('');
                        setOfferImported(false);
                        lastAttemptedOfferUrlRef.current = '';
                        updateManualOffer(next);
                      }
                      setManualOpen((open) => !open);
                    }}
                    className="flex min-h-14 w-full items-center justify-between gap-3 p-4 text-left font-bold text-ink hover:bg-panel-hover focus-visible:outline-2 focus-visible:outline-primary disabled:opacity-50"
                  >
                    <span>{t('tailor.manualOfferTitle')}</span>
                    <CaretDown
                      aria-hidden="true"
                      className={cn('size-5 transition-transform', manualOpen && 'rotate-180')}
                    />
                  </button>
                  {manualOpen && (
                    <div id="tailor-manual-offer" className="space-y-4 border-t border-line p-4">
                      <p className="text-sm text-ink-soft">{t('tailor.manualOfferHint')}</p>
                      <div className="grid gap-4 sm:grid-cols-2">
                        <div className="space-y-2">
                          <Label htmlFor="tailor-manual-title">
                            {t('queue.form.roleLabel')} ({t('queue.manualAdd.optional')})
                          </Label>
                          <Input
                            id="tailor-manual-title"
                            value={manualOffer.title}
                            placeholder={t('queue.form.rolePlaceholder')}
                            onChange={(event) =>
                              updateManualOffer({ ...manualOffer, title: event.target.value })
                            }
                          />
                        </div>
                        <div className="space-y-2">
                          <Label htmlFor="tailor-manual-company">
                            {t('queue.form.companyLabel')} ({t('queue.manualAdd.optional')})
                          </Label>
                          <Input
                            id="tailor-manual-company"
                            value={manualOffer.company}
                            placeholder={t('queue.form.companyPlaceholder')}
                            onChange={(event) =>
                              updateManualOffer({ ...manualOffer, company: event.target.value })
                            }
                          />
                        </div>
                      </div>
                      <div className="space-y-2">
                        <Label htmlFor="tailor-manual-description">
                          {t('queue.form.jobDescriptionLabel')}
                        </Label>
                        <Textarea
                          id="tailor-manual-description"
                          rows={10}
                          value={manualOffer.description}
                          placeholder={t('queue.manualAdd.jobDescriptionPlaceholder')}
                          onKeyDown={handleTextareaKeyDown}
                          onChange={(event) =>
                            updateManualOffer({ ...manualOffer, description: event.target.value })
                          }
                        />
                        <p className="text-right font-mono text-xs text-steel">
                          {t('tailor.charactersCount', { count: manualOffer.description.length })}
                        </p>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            )}

            {step === 3 && (
              <div className="grid gap-6">
                <Dropdown
                  options={visiblePromptOptions}
                  value={selectedPromptId}
                  onChange={(value) => {
                    hasUserSelectedPrompt.current = true;
                    setSelectedPromptId(value);
                    setHeavyPreparation(null);
                    setHeavyAnswers({});
                    setRonaldinhoAnswers({});
                  }}
                  label={t('tailor.promptLabel')}
                  disabled={isLoading || operationRunning || promptLoading}
                />
                <Dropdown
                  options={TAILOR_PAGE_LIMITS.map((limit) => ({
                    id: String(limit ?? 'none'),
                    label: t(`tailor.length.pageLimitOptions.${limit ?? 'none'}`),
                  }))}
                  value={String(activeMaxPages ?? 'none')}
                  onChange={(value) =>
                    selectedPromptId === 'ronaldinho'
                      ? setInterviewMaxPages(
                          (value === 'none' ? null : Number(value)) as TailorPageLimit
                        )
                      : updateTailorLength({
                          maxPages: (value === 'none' ? null : Number(value)) as TailorPageLimit,
                        })
                  }
                  label={t('tailor.length.pageLimitLabel')}
                  disabled={isLoading || operationRunning}
                />
              </div>
            )}

            {step === 4 && (
              <div className="space-y-6">
                <dl className="grid gap-3 border border-line p-4 sm:grid-cols-3">
                  <div>
                    <dt className={labelClass}>{t('tailor.selectResume')}</dt>
                    <dd className="mt-1 break-words font-bold text-ink">
                      {selectedMaster ? masterLabel(selectedMaster) : masterResumeId}
                    </dd>
                  </div>
                  <div>
                    <dt className={labelClass}>{t('tailor.promptLabel')}</dt>
                    <dd className="mt-1 font-bold text-ink">{activePromptLabel}</dd>
                  </div>
                  <div>
                    <dt className={labelClass}>{t('tailor.length.pageLimitLabel')}</dt>
                    <dd className="mt-1 font-bold text-ink">
                      {t(`tailor.length.pageLimitOptions.${activeMaxPages ?? 'none'}`)}
                    </dd>
                  </div>
                </dl>

                <details className="border border-line bg-panel">
                  <summary className="flex cursor-pointer list-none items-center justify-between gap-4 p-4 font-bold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary [&::-webkit-details-marker]:hidden">
                    <span>{t('tailor.steps.descriptionReview')}</span>
                    <span className="flex items-center gap-2 font-mono text-xs text-steel">
                      {t('tailor.charactersCount', { count: jobDescription.length })}
                      <CaretDown aria-hidden="true" className="size-4" />
                    </span>
                  </summary>
                  <div className="max-h-80 overflow-y-auto whitespace-pre-wrap border-t border-line p-4 text-sm text-ink">
                    {jobDescription}
                  </div>
                </details>
              </div>
            )}
          </section>

          {step < 4 && !heavyPreparation && (
            <div className="flex justify-between gap-3">
              {step > 1 ? (
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => {
                    setError(null);
                    setStep((current) => Math.max(1, current - 1));
                  }}
                  disabled={isLoading || operationRunning || isImportingOffer}
                >
                  <ArrowLeft aria-hidden="true" />
                  {t('common.back')}
                </Button>
              ) : (
                <span />
              )}
              <Button
                type="button"
                onClick={() => void advanceStep()}
                disabled={!canAdvance || isLoading || operationRunning || isImportingOffer}
                aria-busy={isImportingOffer}
              >
                {isImportingOffer && step === 2 ? (
                  <>
                    <SpinnerGap className="animate-spin" aria-hidden="true" />
                    {t('queue.form.importingUrl')}
                  </>
                ) : (
                  <>
                    {t('common.next')}
                    <ArrowRight aria-hidden="true" />
                  </>
                )}
              </Button>
            </div>
          )}

          <FadePresence show={!!error}>
            <Alert tone="error">{error}</Alert>
          </FadePresence>

          {heavyPreparation && (
            <section
              className="space-y-4 border-2 border-line p-4"
              aria-label={t('tailor.heavyQuestionsTitle')}
            >
              <p role="status" className="font-mono text-xs font-bold uppercase text-ink">
                {t('tailor.waitingForAnswers')}
              </p>
              <h2 className="font-serif text-xl">{t('tailor.heavyQuestionsTitle')}</h2>
              {['heavy', 'heavy_plus', 'ronaldinho'].includes(selectedPromptId) &&
                heavyPreparation.analysis?.hard_must_have && (
                  <HeavyPlusAnalysisView analysis={heavyPreparation.analysis} />
                )}
              {heavyPreparation.questions.map((question) => (
                <div key={question.id} className="space-y-2 border border-line p-3">
                  <p className="text-sm font-medium">{question.question}</p>
                  {question.answer_mode === 'yes_no' ? (
                    <div
                      className="flex flex-wrap gap-3"
                      role="group"
                      aria-label={question.question}
                    >
                      {(['yes', 'no'] as const).map((answer) => (
                        <Button
                          key={answer}
                          type="button"
                          variant={
                            ronaldinhoAnswers[question.id]?.answer === answer
                              ? 'default'
                              : 'outline'
                          }
                          aria-pressed={ronaldinhoAnswers[question.id]?.answer === answer}
                          onClick={() =>
                            setRonaldinhoAnswers((current) => ({
                              ...current,
                              [question.id]: {
                                activities: [],
                                contextIds: [],
                                none: false,
                                answer,
                              },
                            }))
                          }
                          disabled={isLoading}
                        >
                          {t(`tailor.answer${answer === 'yes' ? 'Yes' : 'No'}`)}
                        </Button>
                      ))}
                    </div>
                  ) : question.answer_mode === 'activities' ||
                    (!question.answer_mode && selectedPromptId === 'ronaldinho') ? (
                    question.activities ? (
                      <div className="space-y-3">
                        <div className="grid gap-2" role="group" aria-label={question.question}>
                          {question.activities.map((activity) => {
                            const answer = ronaldinhoAnswers[question.id];
                            const selected = answer?.activities.includes(activity) ?? false;
                            return (
                              <Button
                                key={activity}
                                type="button"
                                variant={selected ? 'default' : 'outline'}
                                className="h-auto justify-start whitespace-normal py-3 text-left"
                                aria-pressed={selected}
                                onClick={() =>
                                  setRonaldinhoAnswers((current) => {
                                    const previous = current[question.id] ?? {
                                      activities: [],
                                      contextIds: [],
                                      none: false,
                                    };
                                    const activities = selected
                                      ? previous.activities.filter((item) => item !== activity)
                                      : [...previous.activities, activity];
                                    return {
                                      ...current,
                                      [question.id]: {
                                        ...previous,
                                        activities,
                                        contextIds: activities.length ? previous.contextIds : [],
                                        none: false,
                                      },
                                    };
                                  })
                                }
                                disabled={isLoading}
                              >
                                {activity}
                              </Button>
                            );
                          })}
                          <Button
                            type="button"
                            variant={ronaldinhoAnswers[question.id]?.none ? 'default' : 'outline'}
                            className="h-auto justify-start whitespace-normal py-3 text-left"
                            aria-pressed={ronaldinhoAnswers[question.id]?.none ?? false}
                            onClick={() =>
                              setRonaldinhoAnswers((current) => ({
                                ...current,
                                [question.id]: {
                                  activities: [],
                                  contextIds: [],
                                  none: !(current[question.id]?.none ?? false),
                                },
                              }))
                            }
                            disabled={isLoading}
                          >
                            {t('tailor.ronaldinho.noneOfThese')}
                          </Button>
                        </div>
                        {(ronaldinhoAnswers[question.id]?.activities.length ?? 0) > 0 &&
                          (heavyPreparation?.contexts?.length ?? 0) > 0 && (
                            <div className="space-y-2">
                              <p className="text-sm font-medium">
                                {t('tailor.ronaldinho.contextQuestion')}
                              </p>
                              <div className="flex flex-wrap gap-2" role="group">
                                {heavyPreparation?.contexts?.map(
                                  (context: HeavyQuestionContext) => (
                                    <Button
                                      key={context.id}
                                      type="button"
                                      size="sm"
                                      variant={
                                        ronaldinhoAnswers[question.id]?.contextIds.includes(
                                          context.id
                                        )
                                          ? 'default'
                                          : 'outline'
                                      }
                                      aria-pressed={ronaldinhoAnswers[
                                        question.id
                                      ]?.contextIds.includes(context.id)}
                                      onClick={() =>
                                        setRonaldinhoAnswers((current) => {
                                          const previous = current[question.id] ?? {
                                            activities: [],
                                            contextIds: [],
                                            none: false,
                                          };
                                          const contextIds = previous.contextIds.includes(
                                            context.id
                                          )
                                            ? previous.contextIds.filter((id) => id !== context.id)
                                            : [...previous.contextIds, context.id];
                                          return {
                                            ...current,
                                            [question.id]: {
                                              ...previous,
                                              contextIds,
                                              none: false,
                                            },
                                          };
                                        })
                                      }
                                      disabled={isLoading}
                                    >
                                      {context.label}
                                    </Button>
                                  )
                                )}
                              </div>
                            </div>
                          )}
                      </div>
                    ) : (
                      <Alert tone="error">{t('tailor.ronaldinho.invalidQuestions')}</Alert>
                    )
                  ) : question.answer_mode === 'options' && question.options ? (
                    <div className="grid gap-2" role="group" aria-label={question.question}>
                      {(['a', 'b', 'c'] as const).map((choice) => {
                        const level = choice === 'a' ? 'used' : choice === 'b' ? 'basic' : 'none';
                        const answerText = question.options?.[choice];
                        if (!answerText) return null;
                        return (
                          <Button
                            key={choice}
                            type="button"
                            variant={
                              heavyAnswers[question.id]?.context === answerText
                                ? 'default'
                                : 'outline'
                            }
                            className="h-auto justify-start whitespace-normal py-3 text-left"
                            aria-pressed={heavyAnswers[question.id]?.context === answerText}
                            onClick={() =>
                              setHeavyAnswers((current) => ({
                                ...current,
                                [question.id]: { level, context: answerText },
                              }))
                            }
                            disabled={isLoading}
                          >
                            <span className="mr-2 font-mono font-bold uppercase">{choice}</span>
                            {answerText}
                          </Button>
                        );
                      })}
                    </div>
                  ) : (
                    <div
                      className="flex flex-wrap gap-3"
                      role="group"
                      aria-label={question.question}
                    >
                      {(['used', 'basic', 'none'] as const).map((level) => (
                        <Button
                          key={level}
                          type="button"
                          size="sm"
                          variant={
                            heavyAnswers[question.id]?.level === level ? 'default' : 'outline'
                          }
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
                  )}
                  {!['heavy', 'heavy_plus', 'ronaldinho'].includes(selectedPromptId) &&
                    heavyAnswers[question.id]?.level &&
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
                <Button onClick={() => handleHeavyContinue(false)} disabled={isLoading}>
                  {t('tailor.heavyContinue')}
                </Button>
                {!isHeavyPromptId(selectedPromptId) && (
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

          {step === 4 && (
            <>
              <div className="flex flex-col gap-3 sm:flex-row">
                <Button
                  size="lg"
                  onClick={agentMode ? () => setShowAgentPrompt(true) : handleGenerate}
                  disabled={
                    isLoading ||
                    operationRunning ||
                    statusLoading ||
                    !jobDescription.trim() ||
                    !(isLlmConfigured || agentMode) ||
                    !masterResumeId ||
                    Boolean(heavyPreparation)
                  }
                  className="w-full sm:flex-1"
                >
                  {isLoading || operationRunning ? (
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
              </div>
              {step > 1 && !heavyPreparation && (
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => {
                    setError(null);
                    setStep(3);
                  }}
                  disabled={isLoading || operationRunning}
                >
                  <ArrowLeft aria-hidden="true" />
                  {t('common.back')}
                </Button>
              )}
            </>
          )}

          {tailoringOperation?.status === 'failed' && (
            <Alert tone="error">{t('queue.errors.item.failed')}</Alert>
          )}

          {(isGenerating ||
            operationRunning ||
            (heavyPreparation && isHeavyPromptId(selectedPromptId))) && (
            <TailorProgress
              stage={progressStage}
              timing={progressTiming}
              elapsed={elapsed}
              stageComplete={progressStageComplete}
              isHeavy={isHeavyPromptId(selectedPromptId)}
              withHeavyPreparation={withHeavyPreparation}
              withSelection={activeMaxPages != null}
              withPageCheck={activeMaxPages != null}
              withRewrite={selectedPromptId !== 'nudge' && !isHeavyPromptId(selectedPromptId)}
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
