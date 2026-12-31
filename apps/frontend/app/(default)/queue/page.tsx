'use client';

import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import Link from 'next/link';
import {
  ArrowsClockwise,
  CaretDown,
  CaretRight,
  SpinnerGap,
  Trash,
  X,
} from '@phosphor-icons/react';
import {
  fetchResumeList,
  fetchJobQueue,
  fetchQueueBatches,
  fetchQueueBatch,
  createQueueBatch,
  submitQueueBatchAnswers,
  retryQueueBatchOffer,
  deleteQueueItem,
  retryQueueItem,
  deleteSavedJobOffer,
  clearQueueItems,
  fetchSavedJobOffers,
  importJobOfferUrl,
  JobOfferImportError,
  fetchResume,
  QueueItemInProgressError,
  ResumeCreationQuotaError,
  type QueueItem,
  type QueueBatch,
  type HeavyPreparation,
  type HeavyQuestionContext,
  type QueueItemStatus,
  type ResumeListItem,
  type ImportedJobOffer,
} from '@/lib/api/resume';
import { fetchPromptConfig, type PromptOption } from '@/lib/api/config';
import { useStatusCache } from '@/lib/context/status-cache';
import { useTranslations } from '@/lib/i18n';
import { formatDate } from '@/lib/format-date';
import { cn } from '@/lib/utils';
import { Alert } from '@/components/ui/alert';
import { Button, buttonClass } from '@/components/ui/button';
import { Dropdown } from '@/components/ui/dropdown';
import { EmptyState } from '@/components/ui/empty-state';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { PageFrame } from '@/components/ui/page-frame';
import { PageHeader } from '@/components/ui/page-header';
import { PanelHeader } from '@/components/ui/panel-header';
import { StatusIndicator, type StatusTone } from '@/components/ui/status-indicator';
import { Textarea } from '@/components/ui/textarea';
import { LlmSetupAlert } from '@/components/common/llm-setup-alert';
import { FadePresence } from '@/components/common/presence';
import { HeavyPlusAnalysisView } from '@/components/tailor/heavy-plus-analysis';
import { TAILOR_PAGE_LIMITS, type TailorPageLimit } from '@/lib/utils/tailor-length-settings';
import { PaginatedPreview } from '@/components/preview';
import { type ResumeData } from '@/components/dashboard/resume-component';
import { DEFAULT_TEMPLATE_SETTINGS, type TemplateSettings } from '@/lib/types/template-settings';
import { withLocalizedDefaultSections } from '@/lib/utils/section-helpers';
import { playAttentionSound, unlockAttentionSound } from '@/lib/attention-sound';

const MIN_JOB_DESCRIPTION_LENGTH = 50;
const POLL_INTERVAL_MS = 2500;
const OFFER_URL_IMPORT_DEBOUNCE_MS = 500;
const trimPracujApplicationTail = (content: string) => {
  const markers = [
    /^\s*(?:#{1,6}\s*)?(?:[-*]\s*)?\*{0,2}\s*\[?(?:Aplikuj na ofertę|Aplikuj szybko|Apply quickly|Apply for (?:the )?(?:job|offer))(?=\s|$|\]|\*)/im,
    /^\s*(?:Klikając w przycisk [“"']?Aplikuj|By clicking [“"']?Apply)/im,
    /^\s*(?:Zapisz Drukuj Udostępnij|Save Print Share)\s*$/im,
  ];
  const cutAt = markers
    .map((marker) => marker.exec(content)?.index)
    .filter((index): index is number => index !== undefined)
    .reduce((earliest, index) => Math.min(earliest, index), content.length);
  return content.slice(0, cutAt).trimEnd();
};
const QUEUE_COOLDOWN_SECONDS = 5;
const VISIBLE_PROMPT_IDS = ['ronaldinho'] as const;
const isVisiblePromptId = (id: string) =>
  VISIBLE_PROMPT_IDS.includes(id as (typeof VISIBLE_PROMPT_IDS)[number]);
const isHeavyPromptId = (id: string) =>
  id === 'ronaldinho';

const STATUS_TONE: Record<QueueItemStatus, StatusTone> = {
  pending: 'neutral',
  processing: 'active',
  completed: 'ready',
  failed: 'error',
};

const FAILURE_CODES = new Set(['not_found', 'too_large', 'timeout', 'failed']);

const masterLabel = (m: ResumeListItem) => m.title || m.filename || m.resume_id;

const QUEUE_STAGE_GROUP: Record<string, string> = {
  load_job_keywords: 'keywords',
  extract_job_keywords: 'keywords',
  load_job: 'keywords',
  load_resume: 'keywords',
  load_original_resume: 'keywords',
  select_bullets: 'select',
  plan_skill_targets: 'plan',
  generate_resume_diffs: 'tailor',
  apply_resume_diffs: 'tailor',
  generate_resume: 'tailor',
  heavy_generate: 'tailor',
  preserve_source_fields: 'tailor',
  complete_heavy_rewrite: 'tailor',
  verify_resume_diffs: 'refine',
  refine_resume: 'refine',
  critique_writing: 'critique',
  heavy_fact_check: 'critique',
  rewrite_writing: 'rewrite',
  final_page_check: 'verify',
  register_preview: 'verify',
  calculate_diff: 'verify',
  calculate_ats_score: 'verify',
  generate_auxiliary_messages: 'verify',
  save_tailored_resume: 'verify',
  finalize_resume: 'verify',
  fit_resume_pages: 'verify',
  complete: 'verify',
  serialize_preview: 'verify',
};

const formatElapsed = (seconds: number) => {
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  return minutes > 0 ? `${minutes}:${String(remainder).padStart(2, '0')}` : `${seconds}s`;
};
const collapsedQueueItemsKey = (resumeId: string) => `queue_collapsed_items_${resumeId}`;

const readCollapsedQueueItems = (resumeId: string) => {
  try {
    const stored = localStorage.getItem(collapsedQueueItemsKey(resumeId));
    const parsed: unknown = stored ? JSON.parse(stored) : [];
    return new Set(
      Array.isArray(parsed) ? parsed.filter((id): id is string => typeof id === 'string') : []
    );
  } catch {
    return new Set<string>();
  }
};

type PlannedOffer = ImportedJobOffer & {
  queueId: string;
  status: QueueItemStatus | 'waiting_for_answers';
  queueItemId?: string;
  savedOfferJobId?: string;
};

const plannedOffersFromBatch = (batch: QueueBatch): PlannedOffer[] =>
  batch.offers.map((offer, index) => ({
    role: offer.role,
    company: offer.company,
    job_req_id: offer.job_req_id,
    source_url: offer.source_url,
    job_description: offer.job_description,
    queueId: `${batch.batch_id}-${index}`,
    status: offer.status === 'ready' ? 'processing' : offer.status,
    queueItemId: offer.queue_item_id ?? undefined,
  }));

const answersForOffer = (offer: QueueBatch['offers'][number]) => {
  const heavy: Record<string, { level: 'used' | 'basic' | 'none'; context: string }> = {};
  const ronaldinho: Record<string, RonaldinhoAnswer> = {};
  for (const value of offer.answers) {
    const id = typeof value.id === 'string' ? value.id : '';
    if (!id) continue;
    const activities = Array.isArray(value.activities)
      ? value.activities.filter((item): item is string => typeof item === 'string')
      : [];
    const contextIds = Array.isArray(value.context_ids)
      ? value.context_ids.filter((item): item is string => typeof item === 'string')
      : [];
    if (
      activities.length ||
      contextIds.length ||
      value.none === true ||
      value.answer === 'yes' ||
      value.answer === 'no'
    ) {
      ronaldinho[id] = {
        activities,
        contextIds,
        none: value.none === true,
        ...(value.answer === 'yes' || value.answer === 'no' ? { answer: value.answer } : {}),
      };
    }
    if (value.level === 'used' || value.level === 'basic' || value.level === 'none') {
      heavy[id] = {
        level: value.level,
        context: typeof value.context === 'string' ? value.context : '',
      };
    }
  }
  return { heavy, ronaldinho };
};

type RestoredQueuePreparation = Omit<HeavyPreparation, 'match_operation_id'> & {
  match_operation_id?: string;
  resumeId: string;
  jobDescription: string;
};

type RonaldinhoAnswer = {
  activities: string[];
  contextIds: string[];
  none: boolean;
  answer?: 'yes' | 'no';
};

export default function QueuePage() {
  const { t, locale } = useTranslations();
  const { status: systemStatus, isLoading: statusLoading } = useStatusCache();
  const isLlmConfigured = !statusLoading && systemStatus?.llm_configured;
  // Agent mode: the user's coding agent tailors; the button shows a prompt for it.
  const agentMode = !statusLoading && Boolean(systemStatus?.agent_mode);
  const [wizardStep, setWizardStep] = useState(1);
  const [plannedOffers, setPlannedOffers] = useState<PlannedOffer[]>([]);
  const [activeOfferIndex, setActiveOfferIndex] = useState(0);
  const [batchActive, setBatchActive] = useState(false);
  const [queueBatch, setQueueBatch] = useState<QueueBatch | null>(null);
  const batchRequest = useRef(0);
  const restoredCheckpoint = useRef('');

  // Master resumes
  const [masters, setMasters] = useState<ResumeListItem[]>([]);
  const [selectedResumeId, setSelectedResumeId] = useState('');
  const [resumesLoading, setResumesLoading] = useState(true);
  const [masterPreview, setMasterPreview] = useState<{
    resumeData: ResumeData;
    settings: TemplateSettings;
  } | null>(null);
  const [masterPreviewLoading, setMasterPreviewLoading] = useState(false);
  const [masterPreviewError, setMasterPreviewError] = useState(false);

  // Prompt options
  const [promptOptions, setPromptOptions] = useState<PromptOption[]>([]);
  const [selectedPromptId, setSelectedPromptId] = useState('ronaldinho');
  const [maxPages, setMaxPages] = useState<TailorPageLimit>(null);
  const [queueHeavyPreparation, setQueueHeavyPreparation] =
    useState<RestoredQueuePreparation | null>(null);
  const [heavyAnswers, setHeavyAnswers] = useState<
    Record<string, { level: 'used' | 'basic' | 'none'; context: string }>
  >({});
  const [ronaldinhoAnswers, setRonaldinhoAnswers] = useState<Record<string, RonaldinhoAnswer>>({});
  const [promptLoading, setPromptLoading] = useState(true);
  const hasUserSelectedPrompt = useRef(false);

  // Queue state
  const [queueItems, setQueueItems] = useState<QueueItem[]>([]);
  const [queueLoad, setQueueLoad] = useState<'loading' | 'ready' | 'error'>('loading');
  const [isRefreshingQueue, setIsRefreshingQueue] = useState(false);
  const [isAddingToQueue, setIsAddingToQueue] = useState(false);
  const [queueError, setQueueError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [collapsedQueueItems, setCollapsedQueueItems] = useState<Set<string>>(new Set());

  // Form inputs
  const [jobDescriptionInput, setJobDescriptionInput] = useState('');
  const [jobUrlInput, setJobUrlInput] = useState('');
  const [pendingUrlImports, setPendingUrlImports] = useState(0);
  const isImportingUrl = pendingUrlImports > 0;
  const urlImportQueue = useRef(Promise.resolve());

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      setResumesLoading(true);
      try {
        const list = await fetchResumeList(true);
        if (cancelled) return;
        const ready = list.filter((r) => r.is_master && r.processing_status === 'ready');
        setMasters(ready);
        const storedId = localStorage.getItem('master_resume_id');
        const storedQueueResumeId = localStorage.getItem('queue_resume_id');
        const initial =
          ready.find((r) => r.resume_id === storedQueueResumeId) ??
          ready.find((r) => r.is_default_master) ??
          ready.find((r) => r.resume_id === storedId) ??
          ready[0];
        if (initial) setSelectedResumeId(initial.resume_id);
      } catch (err) {
        console.error('Failed to load resumes', err);
      } finally {
        if (!cancelled) setResumesLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    void fetchSavedJobOffers()
      .then((savedOffers) => {
        if (cancelled || savedOffers.length === 0) return;
        setPlannedOffers((current) => {
          const knownUrls = new Set(current.map((offer) => offer.source_url));
          const savedPlans: PlannedOffer[] = savedOffers
            .filter((offer) => !knownUrls.has(offer.source_url))
            .map((offer) => ({
              source_url: offer.source_url,
              job_description: offer.job_description,
              role: offer.role,
              company: offer.company,
              job_req_id: offer.job_req_id,
              queueId: offer.job_id,
              status: 'pending',
              savedOfferJobId: offer.job_id,
            }));
          return [...current, ...savedPlans];
        });
        setWizardStep((current) => (current === 1 ? 2 : current));
      })
      .catch((err) => {
        console.error('Failed to load saved offer drafts', err);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!selectedResumeId) return;
    let cancelled = false;
    setMasterPreview(null);
    setMasterPreviewError(false);
    setMasterPreviewLoading(true);
    void fetchResume(selectedResumeId)
      .then((data) => {
        if (cancelled) return;
        let resumeData = data.processed_resume as ResumeData | null;
        if (!resumeData && data.raw_resume?.content) {
          try {
            resumeData = JSON.parse(data.raw_resume.content) as ResumeData;
          } catch {
            resumeData = null;
          }
        }
        if (!resumeData) {
          setMasterPreviewError(true);
          return;
        }
        const saved = data.template_settings;
        setMasterPreview({
          resumeData,
          settings: {
            ...DEFAULT_TEMPLATE_SETTINGS,
            ...saved,
            backgroundTheme: 'plain',
            margins: { ...DEFAULT_TEMPLATE_SETTINGS.margins, ...saved?.margins },
            spacing: { ...DEFAULT_TEMPLATE_SETTINGS.spacing, ...saved?.spacing },
            fontSize: { ...DEFAULT_TEMPLATE_SETTINGS.fontSize, ...saved?.fontSize },
            photo: saved?.photo ?? null,
            gdprConsent: saved?.gdprConsent ?? 'current',
          },
        });
      })
      .catch((err) => {
        if (cancelled) return;
        console.error('Failed to load master resume preview', err);
        setMasterPreviewError(true);
      })
      .finally(() => {
        if (!cancelled) setMasterPreviewLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedResumeId]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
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
        if (!cancelled) setPromptLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const handleTextareaKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter') e.stopPropagation();
  };

  const handleImportJobUrl = useCallback(
    async (url: string) => {
      setQueueError(null);
      try {
        const imported = await importJobOfferUrl(url);
        if (imported.job_description.trim().length < MIN_JOB_DESCRIPTION_LENGTH) {
          throw new Error(t('tailor.errors.jobDescriptionTooShort'));
        }
        setPlannedOffers((current) => [
          ...current,
          { ...imported, queueId: crypto.randomUUID(), status: 'pending' },
        ]);
      } catch (err) {
        console.error('Failed to import job offer URL', err);
        setQueueError(
          err instanceof JobOfferImportError
            ? t(`queue.errors.${err.code}`)
            : err instanceof Error && err.message
              ? err.message
              : t('queue.errors.importFailed')
        );
      }
    },
    [t]
  );

  const enqueueJobUrlImport = useCallback(
    (url: string) => {
      setPendingUrlImports((count) => count + 1);
      urlImportQueue.current = urlImportQueue.current
        .then(() => handleImportJobUrl(url))
        .catch((err: unknown) => {
          console.error('Unexpected error while importing job offer URL', err);
          setQueueError(t('queue.errors.importFailed'));
        })
        .finally(() => setPendingUrlImports((count) => Math.max(0, count - 1)));
    },
    [handleImportJobUrl, t]
  );

  const removePlannedOffer = async (offer: PlannedOffer) => {
    if (offer.savedOfferJobId) {
      try {
        await deleteSavedJobOffer(offer.savedOfferJobId);
      } catch (err) {
        console.error('Failed to remove saved offer draft', err);
        setQueueError(t('queue.errors.deleteFailed'));
        return;
      }
    }
    setPlannedOffers((current) => current.filter((item) => item.queueId !== offer.queueId));
  };

  useEffect(() => {
    const url = jobUrlInput.trim();
    if (!url || !selectedResumeId || wizardStep !== 2) return;

    const timeoutId = window.setTimeout(() => {
      setJobUrlInput((current) => (current.trim() === url ? '' : current));
      enqueueJobUrlImport(url);
    }, OFFER_URL_IMPORT_DEBOUNCE_MS);

    return () => window.clearTimeout(timeoutId);
  }, [enqueueJobUrlImport, jobUrlInput, selectedResumeId, wizardStep]);

  // Only the newest read may update the list; mutations also retire reads in flight.
  const queueRequest = useRef(0);
  // The master whose rows are on screen: a late answer about another one is dropped.
  const activeMaster = useRef('');

  const loadQueue = useCallback(async () => {
    // No master means no queue: an unfiltered read would list every master's jobs.
    if (!selectedResumeId || selectedResumeId !== activeMaster.current) return;
    const request = ++queueRequest.current;
    try {
      const items = await fetchJobQueue(selectedResumeId);
      if (request !== queueRequest.current) return;
      setQueueItems(items);
      setQueueLoad('ready');
    } catch (err) {
      console.error('Failed to load queue', err);
      if (request === queueRequest.current) setQueueLoad('error');
    }
  }, [selectedResumeId]);

  // Wait for the master selection so an unfiltered read never lands last. A new
  // selection retires the read in flight and drops the previous master's rows, so
  // none stay actionable while the new queue loads.
  useEffect(() => {
    if (resumesLoading) return;
    activeMaster.current = selectedResumeId;
    queueRequest.current++;
    setQueueItems([]);
    if (!selectedResumeId) {
      setQueueLoad('ready');
      return;
    }
    setQueueLoad('loading');
    void loadQueue();
  }, [loadQueue, resumesLoading, selectedResumeId]);

  const loadQueueBatch = useCallback(async () => {
    if (!selectedResumeId || selectedResumeId !== activeMaster.current) return;
    const request = ++batchRequest.current;
    try {
      const batches = await fetchQueueBatches(selectedResumeId);
      if (request !== batchRequest.current || selectedResumeId !== activeMaster.current) return;
      const latest = batches[0];
      if (!latest) {
        setQueueBatch(null);
        return;
      }
      let snapshot = await fetchQueueBatch(latest.batch_id);
      if (request !== batchRequest.current || selectedResumeId !== activeMaster.current) return;
      if (!isVisiblePromptId(snapshot.prompt_id)) {
        const disabledError = 'This tailoring mode is disabled. Start new matches with Ronaldinho.';
        snapshot = {
          ...snapshot,
          prompt_id: 'ronaldinho',
          status: 'completed',
          active_index: snapshot.offers.length,
          error: disabledError,
          offers: snapshot.offers.map((offer) =>
            ['completed', 'failed', 'skipped'].includes(offer.status)
              ? offer
              : { ...offer, status: 'failed', error: disabledError, questions: [], contexts: [] }
          ),
        };
      }
      setQueueBatch(snapshot);
      setPlannedOffers(plannedOffersFromBatch(snapshot));
      setActiveOfferIndex(Math.min(snapshot.active_index, Math.max(0, snapshot.offers.length - 1)));
      setSelectedPromptId(snapshot.prompt_id);
      setMaxPages(snapshot.max_pages as TailorPageLimit);
      setBatchActive(snapshot.status !== 'completed');
      setWizardStep(5);
      const activeOffer = snapshot.offers[snapshot.active_index];
      if (activeOffer?.status === 'waiting_for_answers') {
        const checkpoint = `${snapshot.batch_id}:${snapshot.active_index}:${snapshot.updated_at}`;
        if (restoredCheckpoint.current !== checkpoint) {
          restoredCheckpoint.current = checkpoint;
          playAttentionSound();
          const restoredAnswers = answersForOffer(activeOffer);
          setQueueHeavyPreparation({
            fingerprint: activeOffer.fingerprint ?? '',
            questions: activeOffer.questions,
            contexts: activeOffer.contexts ?? [],
            analysis: activeOffer.analysis,
            resumeId: snapshot.resume_id,
            jobDescription: trimPracujApplicationTail(activeOffer.job_description.trim()),
          });
          setHeavyAnswers(restoredAnswers.heavy);
          setRonaldinhoAnswers(restoredAnswers.ronaldinho);
          setJobDescriptionInput(trimPracujApplicationTail(activeOffer.job_description.trim()));
        }
        setIsAddingToQueue(false);
      } else {
        restoredCheckpoint.current = '';
        setQueueHeavyPreparation(null);
        setHeavyAnswers({});
        setRonaldinhoAnswers({});
        setIsAddingToQueue(snapshot.status === 'pending' || snapshot.status === 'processing');
      }
    } catch (err) {
      console.error('Failed to restore queue batch', err);
    }
  }, [selectedResumeId]);

  useEffect(() => {
    if (resumesLoading || !selectedResumeId) return;
    batchRequest.current++;
    void loadQueueBatch();
  }, [loadQueueBatch, resumesLoading, selectedResumeId]);

  useEffect(() => {
    setCollapsedQueueItems(
      selectedResumeId ? readCollapsedQueueItems(selectedResumeId) : new Set()
    );
  }, [selectedResumeId]);

  const toggleQueueItem = (itemId: string) => {
    const next = new Set(collapsedQueueItems);
    if (next.has(itemId)) next.delete(itemId);
    else next.add(itemId);
    setCollapsedQueueItems(next);
    if (selectedResumeId) {
      localStorage.setItem(collapsedQueueItemsKey(selectedResumeId), JSON.stringify([...next]));
    }
  };

  const forgetCollapsedQueueItems = (resumeId: string, itemIds: string[]) => {
    if (!resumeId || itemIds.length === 0) return;
    const stored = readCollapsedQueueItems(resumeId);
    itemIds.forEach((itemId) => stored.delete(itemId));
    localStorage.setItem(collapsedQueueItemsKey(resumeId), JSON.stringify([...stored]));
    if (resumeId === selectedResumeId) setCollapsedQueueItems(stored);
  };

  const hasActiveItems = queueItems.some(
    (item) => item.status === 'pending' || item.status === 'processing'
  );
  const shouldPollQueue = Boolean(selectedResumeId) && (queueLoad !== 'ready' || hasActiveItems);
  const shouldPollBatch = Boolean(
    queueBatch && queueBatch.status !== 'completed' && selectedResumeId
  );

  useEffect(() => {
    if (queueLoad === 'ready' && queueItems.length > 0) setWizardStep(5);
  }, [queueItems.length, queueLoad]);

  // Keep retrying while the initial list is unresolved or an item is active.
  // A transient read failure must not make a page reload the only way to see results.
  useEffect(() => {
    if (!shouldPollQueue) return;
    const interval = setInterval(loadQueue, POLL_INTERVAL_MS);
    return () => clearInterval(interval);
  }, [shouldPollQueue, loadQueue]);

  useEffect(() => {
    if (!shouldPollBatch) return;
    const interval = setInterval(loadQueueBatch, POLL_INTERVAL_MS);
    return () => clearInterval(interval);
  }, [shouldPollBatch, loadQueueBatch]);

  const handleRefresh = async () => {
    setIsRefreshingQueue(true);
    try {
      await Promise.all([loadQueue(), loadQueueBatch()]);
    } finally {
      setIsRefreshingQueue(false);
    }
  };

  const submitBatchOffer = async (
    index: number,
    preparation: RestoredQueuePreparation | null,
    skipAnswers = false
  ) => {
    const offer = plannedOffers[index];
    if (!offer) return;
    const answers = preparation
      ? isHeavyPromptId(selectedPromptId)
        ? preparation.questions.map((question) => {
            if (question.answer_mode === 'yes_no') {
              return {
                id: question.id,
                keyword: question.keyword,
                answer_mode: question.answer_mode,
                fact_kind: question.fact_kind,
                answer: ronaldinhoAnswers[question.id]?.answer,
                cv_label: question.cv_label,
              };
            }
            if (
              question.answer_mode === 'activities' ||
              (!question.answer_mode && selectedPromptId === 'ronaldinho')
            ) {
              const answer = ronaldinhoAnswers[question.id];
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
            return {
              id: question.id,
              keyword: question.keyword,
              answer_mode: question.answer_mode ?? 'options',
              fact_kind: question.fact_kind ?? 'technical_skill',
              level: answer?.level,
              context: answer?.context.trim() ?? '',
            };
          })
        : skipAnswers
          ? []
          : preparation.questions
              .filter((question) => Boolean(heavyAnswers[question.id]?.level))
              .map((question) => ({
                id: question.id,
                keyword: question.keyword,
                level: heavyAnswers[question.id].level,
                context: heavyAnswers[question.id].context.trim(),
              }))
      : [];
    if (!queueBatch) throw new Error(t('queue.errors.addFailed'));
    const updated = await submitQueueBatchAnswers(queueBatch.batch_id, index, answers);
    setQueueBatch(updated);
    setPlannedOffers(plannedOffersFromBatch(updated));
    setQueueHeavyPreparation(null);
    setHeavyAnswers({});
    setRonaldinhoAnswers({});
  };
  const handleStartBatch = async () => {
    if (!plannedOffers.length || !selectedResumeId) return;
    unlockAttentionSound();
    setIsAddingToQueue(true);
    setQueueError(null);
    setWizardStep(5);
    try {
      const created = await createQueueBatch({
        resume_id: selectedResumeId,
        prompt_id: selectedPromptId,
        max_pages: maxPages,
        rate_limit_seconds: QUEUE_COOLDOWN_SECONDS,
        offers: plannedOffers.map(({ role, company, job_req_id, source_url, job_description }) => ({
          role,
          company,
          job_req_id,
          source_url,
          job_description: trimPracujApplicationTail(job_description.trim()),
        })),
      });
      restoredCheckpoint.current = '';
      setQueueBatch(created);
      setPlannedOffers(plannedOffersFromBatch(created));
      setActiveOfferIndex(created.active_index);
      setBatchActive(created.status !== 'completed');
      setSelectedPromptId(created.prompt_id);
      setMaxPages(created.max_pages as TailorPageLimit);
      setIsAddingToQueue(created.status === 'pending' || created.status === 'processing');
      localStorage.setItem('queue_resume_id', selectedResumeId);
    } catch (err) {
      console.error('Failed to create queue batch', err);
      setQueueError(t('queue.errors.addFailed'));
      setWizardStep(4);
      setIsAddingToQueue(false);
    }
  };

  const handleHeavyContinue = async (skipAnswers: boolean) => {
    const preparation = queueHeavyPreparation;
    if (!preparation) return;
    if (isHeavyPromptId(selectedPromptId)) {
      if (skipAnswers) return;
      const answersComplete = preparation.questions.every((question) => {
        if (question.answer_mode === 'yes_no') {
          const answer = ronaldinhoAnswers[question.id]?.answer;
          return answer === 'yes' || answer === 'no';
        }
        if (
          question.answer_mode === 'activities' ||
          (!question.answer_mode && selectedPromptId === 'ronaldinho')
        ) {
          const answer = ronaldinhoAnswers[question.id];
          return Boolean(
            answer &&
            (answer.none ||
              (answer.activities.length > 0 &&
                (!preparation.contexts?.length || answer.contextIds.length > 0)))
          );
        }
        return Boolean(heavyAnswers[question.id]?.level);
      });
      if (!answersComplete) return;
    }
    const trimmed = trimPracujApplicationTail(jobDescriptionInput.trim());
    if (preparation.resumeId !== selectedResumeId || preparation.jobDescription !== trimmed) {
      setQueueHeavyPreparation(null);
      setQueueError(t('queue.errors.addFailed'));
      return;
    }
    setIsAddingToQueue(true);
    setQueueError(null);
    try {
      await submitBatchOffer(activeOfferIndex, preparation, skipAnswers);
    } catch (err) {
      console.error('Failed to add Heavy job to queue', err);
      if (!batchActive) setQueueHeavyPreparation(null);
      setQueueError(
        err instanceof ResumeCreationQuotaError
          ? t('queue.errors.resumeQuotaReached')
          : t('queue.errors.addFailed')
      );
    } finally {
      setIsAddingToQueue(false);
    }
  };

  const activeQueueHeavyPreparation =
    queueHeavyPreparation?.resumeId === selectedResumeId &&
    queueHeavyPreparation?.jobDescription === trimPracujApplicationTail(jobDescriptionInput.trim())
      ? queueHeavyPreparation
      : null;
  const allHeavyQuestionsAnswered = activeQueueHeavyPreparation
    ? activeQueueHeavyPreparation.questions.every((question) => {
        if (question.answer_mode === 'yes_no') {
          const answer = ronaldinhoAnswers[question.id]?.answer;
          return answer === 'yes' || answer === 'no';
        }
        if (
          question.answer_mode === 'activities' ||
          (!question.answer_mode && selectedPromptId === 'ronaldinho')
        ) {
          const answer = ronaldinhoAnswers[question.id];
          return Boolean(
            answer &&
            (answer.none ||
              (answer.activities.length > 0 &&
                (!activeQueueHeavyPreparation.contexts?.length || answer.contextIds.length > 0)))
          );
        }
        return Boolean(heavyAnswers[question.id]?.level);
      })
    : true;

  const handleDeleteItem = async (itemId: string) => {
    const resumeId = selectedResumeId;
    setActionError(null);
    try {
      await deleteQueueItem(itemId);
      if (activeMaster.current !== resumeId) return;
      forgetCollapsedQueueItems(resumeId, [itemId]);
      queueRequest.current++;
      setQueueItems((prev) => prev.filter((i) => i.item_id !== itemId));
    } catch (err) {
      console.error('Failed to delete queue item', err);
      if (err instanceof QueueItemInProgressError) {
        setActionError(t('queue.errors.deleteInProgress'));
        void loadQueue();
      } else {
        setActionError(t('queue.errors.deleteFailed'));
      }
    }
  };

  const handleRetryItem = async (itemId: string) => {
    const resumeId = selectedResumeId;
    setActionError(null);
    try {
      const updated = await retryQueueItem(itemId);
      if (activeMaster.current !== resumeId) return;
      queueRequest.current++;
      setQueueItems((prev) => prev.map((item) => (item.item_id === itemId ? updated : item)));
    } catch (err) {
      console.error('Failed to retry queue item', err);
      setActionError(t('queue.errors.retryFailed'));
    }
  };

  const handleRetryBatchOffer = async (offerIndex: number) => {
    if (!queueBatch || batchActive) return;
    setActionError(null);
    try {
      const updated = await retryQueueBatchOffer(queueBatch.batch_id, offerIndex);
      setQueueBatch(updated);
      setPlannedOffers(plannedOffersFromBatch(updated));
      setActiveOfferIndex(updated.active_index);
      setBatchActive(true);
      setIsAddingToQueue(true);
    } catch (err) {
      console.error('Failed to retry queue batch offer', err);
      setActionError(t('queue.errors.retryFailed'));
    }
  };

  const handleClearCompleted = async () => {
    const resumeId = selectedResumeId;
    if (!resumeId) return;
    setActionError(null);
    try {
      await clearQueueItems(resumeId, 'completed');
      if (activeMaster.current !== resumeId) return;
      forgetCollapsedQueueItems(
        resumeId,
        queueItems.filter((item) => item.status === 'completed').map((item) => item.item_id)
      );
      queueRequest.current++;
      setQueueItems((prev) => prev.filter((i) => i.status !== 'completed'));
    } catch (err) {
      console.error('Failed to clear completed items', err);
      setActionError(t('queue.errors.clearFailed'));
    }
  };

  const handleClearAll = async () => {
    const resumeId = selectedResumeId;
    if (!resumeId) return;
    setActionError(null);
    try {
      await clearQueueItems(resumeId);
      if (activeMaster.current !== resumeId) return;
      forgetCollapsedQueueItems(
        resumeId,
        queueItems.filter((item) => item.status !== 'processing').map((item) => item.item_id)
      );
      queueRequest.current++;
      setQueueItems((prev) => prev.filter((i) => i.status === 'processing'));
    } catch (err) {
      console.error('Failed to clear queue', err);
      setActionError(t('queue.errors.clearFailed'));
    }
  };

  const selectedMaster = masters.find((master) => master.resume_id === selectedResumeId);
  const localizedMasterPreview = useMemo(
    () => (masterPreview ? withLocalizedDefaultSections(masterPreview.resumeData, t) : null),
    [masterPreview, t]
  );

  return (
    <PageFrame
      width="narrow"
      className={cn(
        'min-w-0 max-w-full overflow-x-clip',
        wizardStep === 1 && 'max-md:h-dvh max-md:min-h-0 max-md:overflow-y-hidden'
      )}
    >
      <PageHeader className="flex flex-row items-center gap-2 p-4 sm:gap-3 sm:p-6 md:p-12">
        <PageHeader.Title className="min-w-0 flex-1 whitespace-nowrap text-center text-sm sm:text-2xl md:absolute md:left-1/2 md:w-max md:-translate-x-1/2 md:text-4xl lg:text-5xl">
          {t('queue.title')}
        </PageHeader.Title>
      </PageHeader>

      <nav
        aria-label={t('queue.wizard.label')}
        className="mx-auto min-w-0 w-full max-w-7xl px-4 pt-6 sm:px-6 md:px-8"
      >
        <ol className="grid min-w-0 w-full grid-cols-2 gap-2 sm:grid-cols-5">
          {(['resume', 'offers', 'settings', 'review', 'processing'] as const).map(
            (stepKey, index) => {
              const stepNumber = index + 1;
              const current = stepNumber === wizardStep;
              return (
                <li key={stepKey} className="min-w-0">
                  <button
                    type="button"
                    aria-current={current ? 'step' : undefined}
                    disabled={
                      stepNumber !== 5 && (stepNumber > wizardStep || batchActive || hasActiveItems)
                    }
                    onClick={() => setWizardStep(stepNumber)}
                    className={cn(
                      'flex min-h-14 min-w-0 w-full items-center gap-2 rounded-md border border-line px-2 py-2 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:opacity-40 sm:gap-3 sm:px-3',
                      current
                        ? 'bg-primary text-on-accent'
                        : 'bg-panel text-ink hover:bg-panel-hover'
                    )}
                  >
                    <span className="font-mono text-sm font-bold">0{stepNumber}</span>
                    <span className="min-w-0 truncate text-sm font-bold">
                      {t(`queue.wizard.steps.${stepKey}`)}
                    </span>
                  </button>
                </li>
              );
            }
          )}
        </ol>
      </nav>

      <div
        className={cn(
          'mx-auto grid min-w-0 w-full max-w-7xl gap-8 p-4 sm:p-6 md:p-8',
          wizardStep === 5 && 'lg:grid-cols-2'
        )}
      >
        {/* Add a job */}
        <section className="mx-auto min-w-0 w-full max-w-4xl space-y-4">
          {agentMode && (
            <Alert tone="info" title={t('agentPrompt.modeTitle')}>
              {t('agentPrompt.queuePageMessage')}
            </Alert>
          )}

          {!statusLoading && !isLlmConfigured && !agentMode && (
            <LlmSetupAlert
              titleKey="tailor.setupRequiredTitle"
              messageKey="tailor.noApiKeyMessage"
              actionKey="tailor.configureApiKey"
            />
          )}

          {wizardStep === 5 && (
            <section className="space-y-3" aria-label={t('queue.wizard.listLabel')}>
              <p className="text-sm font-bold">
                {t('tailor.selectResume')}:{' '}
                {selectedMaster ? masterLabel(selectedMaster) : selectedResumeId}
              </p>
              <p className="font-mono text-xs uppercase text-ink-soft">
                {t('queue.monitor.count', { count: plannedOffers.length })}
              </p>
              <ol className="space-y-2">
                {plannedOffers.map((offer, index) => (
                  <li
                    key={offer.queueId}
                    className={cn(
                      'flex min-w-0 flex-wrap items-center gap-3 border border-line p-3',
                      index === activeOfferIndex && 'border-primary'
                    )}
                  >
                    <span className="min-w-0 flex-1">
                      <span className="block break-words font-bold">
                        {offer.role || t('queue.monitor.untitled')}
                      </span>
                      <span className="block break-all text-sm text-ink-soft">
                        {offer.company || t('queue.wizard.companyUnknown')}
                      </span>
                    </span>
                    <span className="font-mono text-xs uppercase">
                      {t(`queue.wizard.status.${offer.status}`)}
                    </span>
                    {offer.status === 'failed' && queueBatch && (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => void handleRetryBatchOffer(index)}
                        disabled={batchActive}
                      >
                        {t('common.retry')}
                      </Button>
                    )}
                  </li>
                ))}
              </ol>
            </section>
          )}
          {wizardStep === 5 && batchActive && isAddingToQueue && !activeQueueHeavyPreparation && (
            <p
              role="status"
              className="flex items-center gap-2 font-mono text-xs uppercase text-steel"
            >
              <SpinnerGap className="animate-spin" aria-hidden="true" />
              {t('common.processing')}
            </p>
          )}

          {wizardStep === 1 && (
            <div className="space-y-6">
              <div className="flex min-w-0 items-center justify-center gap-2 sm:gap-3">
                {masters.length > 1 ? (
                  <Dropdown
                    className="min-w-0 w-full max-w-3xl"
                    options={masters.map((m) => ({ id: m.resume_id, label: masterLabel(m) }))}
                    value={selectedResumeId}
                    onChange={(resumeId) => {
                      localStorage.setItem('queue_resume_id', resumeId);
                      setSelectedResumeId(resumeId);
                    }}
                    disabled={isAddingToQueue}
                  />
                ) : (
                  <div className="flex min-h-11 min-w-0 w-full max-w-3xl items-center overflow-hidden border border-line bg-panel px-3 font-mono text-sm font-bold break-words text-ink sm:px-4">
                    {resumesLoading
                      ? t('common.loading')
                      : masters.length === 1
                        ? masterLabel(masters[0])
                        : t('queue.form.noMaster')}
                  </div>
                )}
                <Button
                  type="button"
                  size="lg"
                  className="shrink-0"
                  onClick={() => setWizardStep(2)}
                  disabled={!selectedResumeId || resumesLoading}
                >
                  {t('common.next')}
                </Button>
              </div>

              {masterPreviewLoading && (
                <p
                  role="status"
                  className="flex items-center justify-center gap-2 py-4 font-mono text-xs uppercase text-ink-soft"
                >
                  <SpinnerGap className="animate-spin" aria-hidden="true" />
                  {t('common.loading')}
                </p>
              )}
              {masterPreviewError && <Alert tone="error">{t('queue.errors.loadFailed')}</Alert>}
              {localizedMasterPreview && masterPreview && (
                <section
                  aria-label={t('tailor.selectResume')}
                  className="mx-auto h-[75vh] max-h-[65rem] min-h-[28rem] min-w-0 w-full max-w-[250mm] overflow-hidden"
                >
                  <PaginatedPreview
                    resumeData={localizedMasterPreview}
                    settings={masterPreview.settings}
                    showControls={false}
                    fitToAvailableWidth
                    mobilePageLimit={1}
                    pageLayout="grid"
                    fitPagesToWidth
                    pagesPerRow={2}
                    transparentCanvas
                  />
                </section>
              )}
            </div>
          )}

          {wizardStep === 3 && (
            <div className="mx-auto grid min-w-0 w-full max-w-4xl gap-4 sm:grid-cols-2">
              <Dropdown
                options={promptOptions
                  .filter((opt) => isVisiblePromptId(opt.id))
                  .map((opt) => ({
                    id: opt.id,
                    label: t(`tailor.promptOptions.${opt.id}.label`),
                    description: t(`tailor.promptOptions.${opt.id}.description`),
                  }))}
                value={selectedPromptId}
                onChange={(value) => {
                  hasUserSelectedPrompt.current = true;
                  setSelectedPromptId(value);
                  setQueueHeavyPreparation(null);
                  setHeavyAnswers({});
                  setRonaldinhoAnswers({});
                }}
                label={t('tailor.promptLabel')}
                disabled={isAddingToQueue || isImportingUrl || promptLoading}
              />
              <Dropdown
                options={TAILOR_PAGE_LIMITS.map((limit) => ({
                  id: String(limit ?? 'none'),
                  label: t(`tailor.length.pageLimitOptions.${limit ?? 'none'}`),
                }))}
                value={String(maxPages ?? 'none')}
                onChange={(value) =>
                  setMaxPages((value === 'none' ? null : Number(value)) as TailorPageLimit)
                }
                label={t('tailor.length.pageLimitLabel')}
                disabled={isAddingToQueue || isImportingUrl}
              />
            </div>
          )}

          {wizardStep === 2 && (
            <div className="mx-auto min-w-0 w-full max-w-4xl space-y-2">
              <Label htmlFor="queue-job-url">{t('queue.form.jobUrlLabel')}</Label>
              <div className="flex min-w-0 flex-col gap-3 sm:flex-row">
                <div className="relative min-w-0 flex-1">
                  <Input
                    id="queue-job-url"
                    type="url"
                    placeholder={t('queue.form.jobUrlPlaceholder')}
                    value={jobUrlInput}
                    onChange={(e) => {
                      setJobUrlInput(e.target.value);
                      setQueueError(null);
                    }}
                    disabled={isAddingToQueue || !selectedResumeId}
                    className="job-offer-url-input pr-12"
                  />
                  {jobUrlInput && (
                    <button
                      type="button"
                      aria-label={t('common.clearInput')}
                      title={t('common.clearInput')}
                      disabled={isAddingToQueue || !selectedResumeId}
                      onClick={() => {
                        setJobUrlInput('');
                        setQueueError(null);
                      }}
                      className="group absolute right-2 top-1/2 grid size-8 -translate-y-1/2 place-items-center text-ink/40 opacity-60 transition-colors duration-200 hover:text-black hover:opacity-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-not-allowed disabled:opacity-30"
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
              {isImportingUrl && (
                <p role="status" className="flex items-center gap-2 text-sm text-ink-soft">
                  <SpinnerGap className="animate-spin" aria-hidden="true" />
                  {t('queue.form.importingUrl')}
                </p>
              )}
              <ol className="space-y-2" aria-label={t('queue.wizard.listLabel')}>
                {plannedOffers.map((offer) => (
                  <li
                    key={offer.queueId}
                    className="flex min-w-0 items-center gap-3 border border-line p-3"
                  >
                    <span className="min-w-0 flex-1">
                      <span className="block break-words font-bold">
                        {offer.role || t('queue.monitor.untitled')}
                      </span>
                      <span className="block break-all text-sm text-ink-soft">
                        {offer.company || offer.source_url}
                      </span>
                    </span>
                    <button
                      type="button"
                      aria-label={t('queue.wizard.removeOffer', {
                        title: offer.role || offer.source_url,
                      })}
                      title={t('queue.wizard.removeOffer', {
                        title: offer.role || offer.source_url,
                      })}
                      onClick={() => void removePlannedOffer(offer)}
                      disabled={isImportingUrl || batchActive}
                      className="grid size-10 shrink-0 place-items-center text-ink-soft hover:text-destructive focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:opacity-40"
                    >
                      <Trash aria-hidden="true" size={20} />
                    </button>
                  </li>
                ))}
              </ol>
            </div>
          )}

          <FadePresence show={!!queueError}>
            <Alert tone="error">{queueError}</Alert>
          </FadePresence>
          {wizardStep === 5 && activeQueueHeavyPreparation && (
            <section
              className="space-y-4 border-2 border-line p-4"
              aria-label={t('tailor.heavyQuestionsTitle')}
            >
              <p className="font-mono text-sm font-bold uppercase">
                {plannedOffers[activeOfferIndex]?.role || t('queue.monitor.untitled')}
                {plannedOffers[activeOfferIndex]?.company
                  ? ` · ${plannedOffers[activeOfferIndex].company}`
                  : ''}
              </p>
              <p role="status" className="inline-flex items-center gap-2">
                <span aria-hidden="true" className="size-3 shrink-0 bg-primary" />
                <span className="font-mono text-xs font-bold uppercase tracking-wider text-ink">
                  {t('queue.wizard.status.waitingForAnswers')}
                </span>
              </p>
              <h2 className="font-serif text-xl">{t('tailor.heavyQuestionsTitle')}</h2>
              <p className="text-sm text-ink-soft">
                {t(
                  selectedPromptId === 'ronaldinho'
                    ? 'tailor.ronaldinho.help'
                    : isHeavyPromptId(selectedPromptId)
                      ? 'tailor.heavyQuestionsRequiredHelp'
                      : 'tailor.heavyQuestionsHelp'
                )}
              </p>
              {selectedPromptId === 'ronaldinho' &&
                activeQueueHeavyPreparation.analysis?.hard_must_have && (
                  <HeavyPlusAnalysisView
                    analysis={activeQueueHeavyPreparation.analysis}
                    collapsible
                  />
                )}
              {activeQueueHeavyPreparation.questions.map((question) => (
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
                          disabled={isAddingToQueue}
                        >
                          {t(`tailor.answer${answer === 'yes' ? 'Yes' : 'No'}`)}
                        </Button>
                      ))}
                    </div>
                  ) : question.answer_mode === 'activities' ||
                    (!question.answer_mode && selectedPromptId === 'ronaldinho') ? (
                    question.activities ? (
                      <div className="space-y-3">
                        <p className="text-sm text-ink-soft">
                          {t('tailor.ronaldinho.selectActivities')}
                        </p>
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
                                disabled={isAddingToQueue}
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
                            disabled={isAddingToQueue}
                          >
                            {t('tailor.ronaldinho.noneOfThese')}
                          </Button>
                        </div>
                        {(ronaldinhoAnswers[question.id]?.activities.length ?? 0) > 0 &&
                          (activeQueueHeavyPreparation.contexts?.length ?? 0) > 0 && (
                            <div className="space-y-2">
                              <p className="text-sm font-medium">
                                {t('tailor.ronaldinho.contextQuestion')}
                              </p>
                              <p className="text-sm text-ink-soft">
                                {t('tailor.ronaldinho.selectContexts')}
                              </p>
                              <div className="flex flex-wrap gap-2" role="group">
                                {activeQueueHeavyPreparation.contexts?.map(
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
                                      disabled={isAddingToQueue}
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
                        return (
                          <Button
                            key={choice}
                            type="button"
                            variant={
                              heavyAnswers[question.id]?.context === question.options?.[choice]
                                ? 'default'
                                : 'outline'
                            }
                            className="h-auto justify-start whitespace-normal py-3 text-left"
                            aria-pressed={
                              heavyAnswers[question.id]?.context === question.options![choice]
                            }
                            onClick={() =>
                              setHeavyAnswers((current) => ({
                                ...current,
                                [question.id]: {
                                  level,
                                  context: question.options?.[choice] ?? '',
                                },
                              }))
                            }
                            disabled={isAddingToQueue}
                          >
                            <span className="mr-2 font-mono font-bold uppercase">{choice}</span>
                            {question.options![choice]}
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
                          disabled={isAddingToQueue}
                        >
                          {t(
                            `tailor.heavyChoice${level === 'used' ? 'Used' : level === 'basic' ? 'Basic' : 'None'}`
                          )}
                        </Button>
                      ))}
                    </div>
                  )}
                  {selectedPromptId !== 'ronaldinho' &&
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
                            [question.id]: { ...current[question.id], context: event.target.value },
                          }))
                        }
                        onKeyDown={handleTextareaKeyDown}
                        disabled={isAddingToQueue}
                      />
                    )}
                </div>
              ))}
              <div className="flex flex-wrap gap-3">
                <Button
                  size="lg"
                  onClick={() => handleHeavyContinue(false)}
                  disabled={
                    isAddingToQueue ||
                    (isHeavyPromptId(selectedPromptId) && !allHeavyQuestionsAnswered)
                  }
                >
                  {t('tailor.heavyContinue')}
                </Button>
                {!isHeavyPromptId(selectedPromptId) && (
                  <Button
                    size="lg"
                    variant="outline"
                    onClick={() => handleHeavyContinue(true)}
                    disabled={isAddingToQueue}
                  >
                    {t('tailor.heavySkip')}
                  </Button>
                )}
              </div>
            </section>
          )}

          {wizardStep === 4 && (
            <div className="mx-auto min-w-0 w-full max-w-4xl space-y-4">
              <ol className="space-y-2">
                {plannedOffers.map((offer) => (
                  <li key={offer.queueId} className="border border-line p-4">
                    <p className="font-bold">{offer.role || t('queue.monitor.untitled')}</p>
                    <p className="text-sm text-ink-soft">
                      {offer.company || t('queue.wizard.companyUnknown')}
                    </p>
                    <details className="mt-3 border-t border-line pt-3">
                      <summary className="flex cursor-pointer items-center justify-between gap-3 text-sm font-bold">
                        <span>{t('queue.form.jobDescriptionLabel')}</span>
                        <span className="font-mono text-xs text-steel">
                          {t('tailor.charactersCount', { count: offer.job_description.length })}
                        </span>
                      </summary>
                      <p className="mt-3 max-h-64 overflow-y-auto whitespace-pre-wrap text-sm">
                        {offer.job_description}
                      </p>
                    </details>
                  </li>
                ))}
              </ol>
              <div className="flex justify-center gap-3">
                <Button
                  type="button"
                  size="lg"
                  variant="secondary"
                  onClick={() => setWizardStep(3)}
                >
                  {t('common.back')}
                </Button>
                <Button
                  size="lg"
                  onClick={handleStartBatch}
                  disabled={
                    !plannedOffers.length ||
                    !selectedResumeId ||
                    isAddingToQueue ||
                    !(isLlmConfigured || agentMode)
                  }
                >
                  {t('queue.wizard.start')}
                </Button>
              </div>
            </div>
          )}

          {wizardStep > 1 && wizardStep < 4 && (
            <div className="mx-auto flex w-full max-w-4xl justify-center gap-3">
              <Button
                type="button"
                size="lg"
                variant="secondary"
                onClick={() => setWizardStep((step) => step - 1)}
                disabled={isAddingToQueue || batchActive}
              >
                {t('common.back')}
              </Button>
              <Button
                type="button"
                size="lg"
                onClick={() => setWizardStep((step) => step + 1)}
                disabled={
                  wizardStep === 1
                    ? !selectedResumeId || resumesLoading
                    : wizardStep === 2
                      ? plannedOffers.length === 0 || isImportingUrl || !selectedResumeId
                      : promptLoading || isAddingToQueue
                }
              >
                {t('common.next')}
              </Button>
            </div>
          )}

          {wizardStep === 5 && !batchActive && plannedOffers.length > 0 && (
            <Alert tone="info">{t('queue.wizard.finished')}</Alert>
          )}
        </section>

        {/* Queue monitor */}
        {wizardStep === 5 && (
          <section className="mx-auto min-w-0 w-full max-w-4xl space-y-4">
            <PanelHeader tone="output" title={t('queue.monitor.title')}>
              <span className="font-mono text-xs tabular-nums text-steel">
                {t('queue.monitor.count', { count: queueItems.length })}
              </span>
            </PanelHeader>

            <div className="flex flex-wrap items-center gap-3">
              <Button
                variant="outline"
                size="sm"
                onClick={handleRefresh}
                disabled={isRefreshingQueue}
              >
                <ArrowsClockwise
                  className={isRefreshingQueue ? 'animate-spin' : undefined}
                  aria-hidden="true"
                />
                {t('queue.monitor.refresh')}
              </Button>
              {!batchActive && queueItems.some((i) => i.status === 'completed') && (
                <Button variant="outline" size="sm" onClick={handleClearCompleted}>
                  {t('queue.monitor.clearCompleted')}
                </Button>
              )}
              {!batchActive && queueItems.some((i) => i.status !== 'processing') && (
                <Button variant="outline-destructive" size="sm" onClick={handleClearAll}>
                  {t('queue.monitor.clearAll')}
                </Button>
              )}
            </div>

            <FadePresence show={!!actionError}>
              <Alert tone="error">{actionError}</Alert>
            </FadePresence>

            {queueLoad === 'error' && (
              <Alert tone="error" title={t('queue.errors.loadFailed')}>
                <Button
                  variant="outline"
                  size="sm"
                  className="mt-3"
                  onClick={handleRefresh}
                  disabled={isRefreshingQueue}
                >
                  <ArrowsClockwise aria-hidden="true" />
                  {t('common.retry')}
                </Button>
              </Alert>
            )}

            {queueItems.length === 0 ? (
              queueLoad === 'loading' ? (
                <p className="flex items-center gap-2 py-6 font-mono text-xs uppercase text-steel">
                  <SpinnerGap className="animate-spin" aria-hidden="true" />
                  {t('common.loading')}
                </p>
              ) : (
                queueLoad === 'ready' && (
                  <EmptyState
                    variant="framed"
                    title={t('queue.monitor.emptyTitle')}
                    description={t('queue.monitor.emptyDescription')}
                  />
                )
              )
            ) : (
              <ul className="space-y-3">
                {queueItems.map((item) => (
                  <QueueRow
                    key={item.item_id}
                    item={item}
                    locale={locale}
                    t={t}
                    onDelete={() => handleDeleteItem(item.item_id)}
                    onRetry={() => handleRetryItem(item.item_id)}
                    disableDelete={batchActive}
                    isExpanded={!collapsedQueueItems.has(item.item_id)}
                    onToggle={() => toggleQueueItem(item.item_id)}
                  />
                ))}
              </ul>
            )}
          </section>
        )}
      </div>
    </PageFrame>
  );
}

function QueueRow({
  item,
  locale,
  t,
  onDelete,
  onRetry,
  disableDelete,
  isExpanded,
  onToggle,
}: {
  item: QueueItem;
  locale: string;
  t: (key: string, params?: Record<string, string | number>) => string;
  onDelete: () => void;
  onRetry: () => void;
  disableDelete: boolean;
  isExpanded: boolean;
  onToggle: () => void;
}) {
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const startedAt = Date.parse(item.duration_started_at || item.created_at);
  useEffect(() => {
    if (!Number.isFinite(startedAt)) return;
    const finished = item.status === 'completed' || item.status === 'failed';
    const endedAt = finished ? Date.parse(item.updated_at) : undefined;
    const updateElapsed = () => {
      const currentTime = endedAt ?? Date.now();
      setElapsedSeconds(Math.max(0, Math.floor((currentTime - startedAt) / 1000)));
    };
    updateElapsed();
    if (finished) return;
    const timer = window.setInterval(updateElapsed, 1000);
    return () => window.clearInterval(timer);
  }, [item.duration_started_at, item.created_at, item.status, item.updated_at, startedAt]);
  const title = item.title || item.role || t('queue.monitor.untitled');
  const stageGroup = item.current_stage ? QUEUE_STAGE_GROUP[item.current_stage] : undefined;
  const [failureCode, failureDetail] = (item.error || '').split('|', 2);
  const failure = FAILURE_CODES.has(failureCode) ? failureCode : 'failed';
  return (
    <li className="space-y-2 border border-line bg-white p-4 shadow-sw-nested">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-2">
          <button
            type="button"
            className="mt-0.5 inline-flex size-6 shrink-0 items-center justify-center text-steel hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
            aria-expanded={isExpanded}
            aria-controls={`queue-item-details-${item.item_id}`}
            aria-label={t(isExpanded ? 'queue.monitor.collapseItem' : 'queue.monitor.expandItem', {
              item: title,
            })}
            onClick={onToggle}
          >
            {isExpanded ? (
              <CaretDown className="size-4" aria-hidden="true" />
            ) : (
              <CaretRight className="size-4" aria-hidden="true" />
            )}
          </button>
          <div className="min-w-0 space-y-1">
            <p className="font-mono text-sm font-bold break-words text-ink">{title}</p>
            {(item.company || item.job_req_id) && (
              <p className="font-mono text-xs text-steel">
                {[
                  item.company,
                  item.job_req_id && t('queue.monitor.jobId', { id: item.job_req_id }),
                ]
                  .filter(Boolean)
                  .join(' / ')}
              </p>
            )}
          </div>
        </div>
        <StatusIndicator tone={STATUS_TONE[item.status]}>
          {item.status === 'processing' && (
            <SpinnerGap className="mr-1 inline size-3 animate-spin" aria-hidden="true" />
          )}
          {t(`queue.status.${item.status}`)}
        </StatusIndicator>
      </div>

      <div id={`queue-item-details-${item.item_id}`} hidden={!isExpanded} className="space-y-2">
        <p className="truncate text-sm text-ink-soft">{item.job_description_snippet}</p>
        {item.prompt_id === 'ronaldinho' && (
          <p className="font-mono text-xs text-steel">
            {t(`tailor.promptOptions.${item.prompt_id}.label`)}
          </p>
        )}

        <p className="font-mono text-xs text-steel">
          {t('queue.monitor.duration', { duration: formatElapsed(elapsedSeconds) })}
          {item.status === 'pending' && ` · ${t('queue.status.pending')}`}
          {item.status === 'processing' &&
            stageGroup &&
            ` · ${t(`tailor.progress.steps.${stageGroup}`)}`}
        </p>

        {item.status === 'failed' && (
          <div className="space-y-1 text-sm text-destructive">
            <p>{t(`queue.errors.item.${failure}`)}</p>
            {failureDetail && <p className="break-words text-xs">{failureDetail}</p>}
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="font-mono text-xs text-steel">{formatDate(item.created_at, locale)}</span>
        <div className="flex items-center gap-3">
          {item.status === 'failed' && (
            <Button variant="outline" size="sm" onClick={onRetry} disabled={disableDelete}>
              {t('common.retry')}
            </Button>
          )}
          {item.status === 'completed' && item.tailored_resume_id && (
            <Link
              href={`/resumes/${item.tailored_resume_id}`}
              className={buttonClass({ variant: 'outline', size: 'sm' })}
            >
              {t('queue.monitor.viewResume')}
            </Link>
          )}
          {item.status !== 'processing' && (
            <Button
              variant="ghost"
              size="icon-sm"
              onClick={onDelete}
              disabled={disableDelete}
              aria-label={t('queue.monitor.remove')}
              title={t('queue.monitor.remove')}
            >
              <Trash aria-hidden="true" />
            </Button>
          )}
        </div>
      </div>
    </li>
  );
}
