'use client';

import React, { useState, useEffect, useCallback, useRef } from 'react';
import Link from 'next/link';
import { ArrowsClockwise, SpinnerGap, Trash, X } from '@phosphor-icons/react';
import {
  fetchResumeList,
  fetchJobQueue,
  addJobToQueue,
  prepareQueueHeavy,
  deleteQueueItem,
  clearQueueItems,
  importJobOfferUrl,
  parseJobMetadata,
  QueueItemInProgressError,
  ResumeCreationQuotaError,
  type QueueItem,
  type HeavyPreparation,
  type QueueItemStatus,
  type ResumeListItem,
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
import { Label, labelClass } from '@/components/ui/label';
import { PageFrame } from '@/components/ui/page-frame';
import { PageHeader } from '@/components/ui/page-header';
import { PanelHeader } from '@/components/ui/panel-header';
import { StatusIndicator, type StatusTone } from '@/components/ui/status-indicator';
import { Textarea } from '@/components/ui/textarea';
import { LlmSetupAlert } from '@/components/common/llm-setup-alert';
import { AgentPromptDialog } from '@/components/agent/agent-prompt-dialog';
import { FadePresence } from '@/components/common/presence';
import { HeavyPlusAnalysisView } from '@/components/tailor/heavy-plus-analysis';
import { TAILOR_PAGE_LIMITS, type TailorPageLimit } from '@/lib/utils/tailor-length-settings';

const MIN_JOB_DESCRIPTION_LENGTH = 50;
const POLL_INTERVAL_MS = 2500;
const DETECT_DELAY_MS = 300;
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
// The backend accepts 0-60 seconds; typing past either end snaps to it.
const MAX_COOLDOWN_SECONDS = 60;
const clampCooldown = (value: number) =>
  Number.isFinite(value) ? Math.min(MAX_COOLDOWN_SECONDS, Math.max(0, value)) : 0;
const VISIBLE_PROMPT_IDS = ['keywords', 'heavy', 'heavy_plus', 'heavysimple', 'slop'] as const;
const isVisiblePromptId = (id: string) =>
  VISIBLE_PROMPT_IDS.includes(id as (typeof VISIBLE_PROMPT_IDS)[number]);
const isHeavyPromptId = (id: string) =>
  id === 'heavy' || id === 'heavy_plus' || id === 'heavysimple' || id === 'slop';

const STATUS_TONE: Record<QueueItemStatus, StatusTone> = {
  pending: 'neutral',
  processing: 'active',
  completed: 'ready',
  failed: 'error',
};

const FAILURE_CODES = new Set(['not_found', 'too_large', 'timeout', 'failed']);

const masterLabel = (m: ResumeListItem) => m.title || m.filename || m.resume_id;

export default function QueuePage() {
  const { t, locale } = useTranslations();
  const { status: systemStatus, isLoading: statusLoading, incrementJobs } = useStatusCache();
  const isLlmConfigured = !statusLoading && systemStatus?.llm_configured;
  // Agent mode: the user's coding agent tailors; the button shows a prompt for it.
  const agentMode = !statusLoading && Boolean(systemStatus?.agent_mode);
  const [showAgentPrompt, setShowAgentPrompt] = useState(false);

  // Master resumes
  const [masters, setMasters] = useState<ResumeListItem[]>([]);
  const [selectedResumeId, setSelectedResumeId] = useState('');
  const [resumesLoading, setResumesLoading] = useState(true);

  // Prompt options
  const [promptOptions, setPromptOptions] = useState<PromptOption[]>([]);
  const [selectedPromptId, setSelectedPromptId] = useState('keywords');
  const [maxPages, setMaxPages] = useState<TailorPageLimit>(null);
  const [queueHeavyPreparation, setQueueHeavyPreparation] = useState<
    (HeavyPreparation & { resumeId: string; jobDescription: string }) | null
  >(null);
  const [heavyAnswers, setHeavyAnswers] = useState<
    Record<string, { level: 'used' | 'basic' | 'none' | 'unknown'; context: string }>
  >({});
  const [promptLoading, setPromptLoading] = useState(true);
  const hasUserSelectedPrompt = useRef(false);

  // Queue state
  const [queueItems, setQueueItems] = useState<QueueItem[]>([]);
  const [queueLoad, setQueueLoad] = useState<'loading' | 'ready' | 'error'>('loading');
  const [isRefreshingQueue, setIsRefreshingQueue] = useState(false);
  const [isAddingToQueue, setIsAddingToQueue] = useState(false);
  const [queueError, setQueueError] = useState<string | null>(null);
  const [queueSuccessMessage, setQueueSuccessMessage] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  // Form inputs
  const [jobDescriptionInput, setJobDescriptionInput] = useState('');
  const [jobUrlInput, setJobUrlInput] = useState('');
  const [jobSourceUrl, setJobSourceUrl] = useState('');
  const [isImportingUrl, setIsImportingUrl] = useState(false);
  const [roleInput, setRoleInput] = useState('');
  const [companyInput, setCompanyInput] = useState('');
  const [jobReqIdInput, setJobReqIdInput] = useState('');
  // Fields the user typed into; detection only fills the others.
  const userEdited = useRef(new Set<'role' | 'company' | 'jobReqId'>());
  const [rateLimitSeconds, setRateLimitSeconds] = useState<number>(5);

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
        const initial =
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
    void (async () => {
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
        if (!cancelled) setPromptLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // Detect role, company and job ID on the server's heuristics (no AI call).
  // Detected values replace earlier detections, including with "nothing found",
  // so a previous job's company never sticks to the next description.
  useEffect(() => {
    const applyDetected = (role: string, company: string, jobReqId: string) => {
      const edited = userEdited.current;
      if (!edited.has('role')) setRoleInput(role);
      if (!edited.has('company')) setCompanyInput(company);
      if (!edited.has('jobReqId')) setJobReqIdInput(jobReqId);
    };
    const text = jobDescriptionInput.trim();
    if (!text) {
      applyDetected('', '', '');
      return;
    }
    let cancelled = false;
    const timer = setTimeout(async () => {
      try {
        const parsed = await parseJobMetadata(text);
        if (cancelled) return;
        applyDetected(parsed.role, parsed.company, parsed.job_req_id);
      } catch (err) {
        console.error('Failed to detect job details', err);
      }
    }, DETECT_DELAY_MS);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [jobDescriptionInput]);

  const editField = (
    field: 'role' | 'company' | 'jobReqId',
    value: string,
    setValue: (value: string) => void
  ) => {
    setValue(value);
    if (value.trim()) userEdited.current.add(field);
    else userEdited.current.delete(field);
  };

  const handleTextareaKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter') e.stopPropagation();
  };

  const handleJobDescriptionPaste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const pastedText = e.clipboardData.getData('text/plain');
    const cleanedText = trimPracujApplicationTail(pastedText);
    if (cleanedText === pastedText) return;

    e.preventDefault();
    const { selectionStart, selectionEnd, value } = e.currentTarget;
    setJobDescriptionInput(
      value.slice(0, selectionStart) + cleanedText + value.slice(selectionEnd)
    );
  };

  const handleImportJobUrl = async () => {
    if (!jobUrlInput.trim()) return;
    setIsImportingUrl(true);
    setQueueError(null);
    setQueueSuccessMessage(null);
    try {
      const imported = await importJobOfferUrl(jobUrlInput.trim());
      userEdited.current.clear();
      if (imported.role) userEdited.current.add('role');
      if (imported.company) userEdited.current.add('company');
      if (imported.job_req_id) userEdited.current.add('jobReqId');
      setJobDescriptionInput(imported.job_description);
      setJobSourceUrl(imported.source_url);
      setRoleInput(imported.role);
      setCompanyInput(imported.company);
      setJobReqIdInput(imported.job_req_id);
      setQueueSuccessMessage(t('queue.form.imported'));
    } catch (err) {
      console.error('Failed to import job offer URL', err);
      setQueueError(
        err instanceof Error && err.message ? err.message : t('queue.errors.importFailed')
      );
    } finally {
      setIsImportingUrl(false);
    }
  };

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

  const hasActiveItems = queueItems.some(
    (item) => item.status === 'pending' || item.status === 'processing'
  );
  const pollingPaused = queueLoad === 'error';

  // Poll while an item is waiting or being tailored. One interval per active
  // stretch; a failed read pauses polling until the user retries.
  useEffect(() => {
    if (!hasActiveItems || pollingPaused) return;
    const interval = setInterval(loadQueue, POLL_INTERVAL_MS);
    return () => clearInterval(interval);
  }, [hasActiveItems, pollingPaused, loadQueue]);

  const handleRefresh = async () => {
    setIsRefreshingQueue(true);
    try {
      await loadQueue();
    } finally {
      setIsRefreshingQueue(false);
    }
  };

  const submitQueue = async (
    trimmed: string,
    preparation: typeof queueHeavyPreparation,
    skipAnswers: boolean
  ) => {
    const answers =
      preparation && !skipAnswers
        ? preparation.questions
            .filter((question) => {
              const level = heavyAnswers[question.id]?.level;
              return isHeavyPromptId(selectedPromptId)
                ? Boolean(level)
                : ['used', 'basic'].includes(level ?? '');
            })
            .map((question) => ({
              id: question.id,
              keyword: question.keyword,
              level: heavyAnswers[question.id].level as 'used' | 'basic' | 'none' | 'unknown',
              context: heavyAnswers[question.id].context.trim(),
            }))
        : [];
    const newItem = await addJobToQueue(
      selectedResumeId,
      trimmed,
      rateLimitSeconds,
      roleInput.trim() || undefined,
      companyInput.trim() || undefined,
      jobReqIdInput.trim() || undefined,
      selectedPromptId,
      jobSourceUrl || undefined,
      preparation ? answers : undefined,
      preparation?.fingerprint,
      maxPages,
      preparation?.analysis ?? undefined
    );
    queueRequest.current++;
    setQueueItems((prev) => [newItem, ...prev.filter((i) => i.item_id !== newItem.item_id)]);
    setQueueHeavyPreparation(null);
    setHeavyAnswers({});
    setJobDescriptionInput('');
    setJobUrlInput('');
    setJobSourceUrl('');
    userEdited.current.clear();
    setRoleInput('');
    setCompanyInput('');
    setJobReqIdInput('');
    setQueueSuccessMessage(t('queue.form.added'));
    incrementJobs();
  };

  const handleAddToQueue = async (skipQuestions = false) => {
    if (isHeavyPromptId(selectedPromptId) && skipQuestions) return;
    if (!selectedResumeId) {
      setQueueError(t('queue.form.noMaster'));
      return;
    }
    const trimmed = trimPracujApplicationTail(jobDescriptionInput.trim());
    if (trimmed !== jobDescriptionInput.trim()) setJobDescriptionInput(trimmed);
    if (trimmed.length < MIN_JOB_DESCRIPTION_LENGTH) {
      setQueueError(t('tailor.errors.jobDescriptionTooShort'));
      return;
    }

    setIsAddingToQueue(true);
    setQueueError(null);
    setQueueSuccessMessage(null);

    try {
      if (!skipQuestions) {
        const prepared = await prepareQueueHeavy(
          selectedResumeId,
          trimmed,
          selectedPromptId,
          undefined,
          companyInput.trim(),
          roleInput.trim()
        );
        const preparationWithSource = {
          ...prepared,
          resumeId: selectedResumeId,
          jobDescription: trimmed,
        };
        if (isHeavyPromptId(selectedPromptId) && !prepared.questions.length) {
          setQueueError(t('tailor.heavyNoQuestions'));
          return;
        }
        if (prepared.questions.length) {
          setQueueHeavyPreparation(preparationWithSource);
          setHeavyAnswers({});
          return;
        }
        await submitQueue(trimmed, preparationWithSource, false);
        return;
      }
      await submitQueue(trimmed, null, false);
    } catch (err) {
      console.error('Failed to add job to queue', err);
      setQueueError(
        err instanceof ResumeCreationQuotaError
          ? t('queue.errors.resumeQuotaReached')
          : t('queue.errors.addFailed')
      );
    } finally {
      setIsAddingToQueue(false);
    }
  };

  const handleHeavyContinue = async (skipAnswers: boolean) => {
    const preparation = queueHeavyPreparation;
    if (!preparation) return;
    if (
      isHeavyPromptId(selectedPromptId) &&
      (skipAnswers ||
        !preparation.questions.every((question) => Boolean(heavyAnswers[question.id]?.level)))
    ) {
      return;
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
      await submitQueue(trimmed, preparation, skipAnswers);
    } catch (err) {
      console.error('Failed to add Heavy job to queue', err);
      setQueueHeavyPreparation(null);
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
  const allHeavyQuestionsAnswered =
    activeQueueHeavyPreparation?.questions.every((question) =>
      Boolean(heavyAnswers[question.id]?.level)
    ) ?? true;

  const handleDeleteItem = async (itemId: string) => {
    const resumeId = selectedResumeId;
    setActionError(null);
    try {
      await deleteQueueItem(itemId);
      if (activeMaster.current !== resumeId) return;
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

  const handleClearCompleted = async () => {
    const resumeId = selectedResumeId;
    if (!resumeId) return;
    setActionError(null);
    try {
      await clearQueueItems(resumeId, 'completed');
      if (activeMaster.current !== resumeId) return;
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
      queueRequest.current++;
      setQueueItems((prev) => prev.filter((i) => i.status === 'processing'));
    } catch (err) {
      console.error('Failed to clear queue', err);
      setActionError(t('queue.errors.clearFailed'));
    }
  };

  const formDisabled =
    isAddingToQueue || isImportingUrl || !(isLlmConfigured || agentMode) || !selectedResumeId;

  return (
    <PageFrame>
      <PageHeader>
        <PageHeader.Back href="/dashboard">{t('common.back')}</PageHeader.Back>
        <PageHeader.Title>{t('queue.title')}</PageHeader.Title>
        <PageHeader.Subtitle>{t('queue.subtitle')}</PageHeader.Subtitle>
      </PageHeader>

      <div className="grid gap-8 p-6 md:p-8 lg:grid-cols-2">
        {/* Add a job */}
        <section className="space-y-4">
          <PanelHeader tone="input" title={t('queue.form.title')} />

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

          <div className="grid gap-4 sm:grid-cols-2">
            {masters.length > 1 ? (
              <Dropdown
                label={t('tailor.selectResume')}
                description={t('queue.form.masterDescription')}
                options={masters.map((m) => ({ id: m.resume_id, label: masterLabel(m) }))}
                value={selectedResumeId}
                onChange={setSelectedResumeId}
                disabled={isAddingToQueue}
              />
            ) : (
              <div className="space-y-1">
                <span className={cn('block', labelClass)}>{t('tailor.selectResume')}</span>
                <p className="text-sm text-ink-soft">{t('queue.form.masterDescription')}</p>
                <p className="flex min-h-10 items-center font-mono text-sm font-bold break-words text-ink">
                  {resumesLoading
                    ? t('common.loading')
                    : masters.length === 1
                      ? masterLabel(masters[0])
                      : t('queue.form.noMaster')}
                </p>
              </div>
            )}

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
              }}
              label={t('tailor.promptLabel')}
              description={t('tailor.promptDescription')}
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
              description={t(
                ['heavysimple', 'slop'].includes(selectedPromptId)
                  ? 'tailor.length.pageLimitSimpleDescription'
                  : 'tailor.length.pageLimitDescription'
              )}
              disabled={isAddingToQueue || isImportingUrl}
            />
          </div>

          <div className="space-y-2">
            <Label htmlFor="queue-job-url">{t('queue.form.jobUrlLabel')}</Label>
            <div className="flex flex-col gap-3 sm:flex-row">
              <div className="relative min-w-0 flex-1">
                <Input
                  id="queue-job-url"
                  type="url"
                  placeholder={t('queue.form.jobUrlPlaceholder')}
                  value={jobUrlInput}
                  onChange={(e) => {
                    setJobUrlInput(e.target.value);
                    setJobSourceUrl('');
                  }}
                  disabled={isImportingUrl || isAddingToQueue || !selectedResumeId}
                  className="pr-10"
                />
                {jobUrlInput && (
                  <button
                    type="button"
                    aria-label={t('common.clearInput')}
                    title={t('common.clearInput')}
                    disabled={isImportingUrl || isAddingToQueue || !selectedResumeId}
                    onClick={() => {
                      setJobUrlInput('');
                      setJobSourceUrl('');
                      setQueueError(null);
                      setQueueSuccessMessage(null);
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
              <Button
                type="button"
                variant={selectedResumeId && jobUrlInput.trim() ? 'default' : 'outline'}
                onClick={handleImportJobUrl}
                disabled={
                  isImportingUrl || isAddingToQueue || !selectedResumeId || !jobUrlInput.trim()
                }
                className={cn(selectedResumeId && jobUrlInput.trim() && 'button-ready')}
              >
                {isImportingUrl ? (
                  <>
                    <SpinnerGap className="animate-spin" aria-hidden="true" />
                    {t('queue.form.importingUrl')}
                  </>
                ) : (
                  t('queue.form.importUrl')
                )}
              </Button>
            </div>
            <p className="text-sm text-ink-soft">{t('queue.form.jobUrlHint')}</p>
          </div>

          <div className="space-y-2">
            <Label htmlFor="queue-job-description">{t('queue.form.jobDescriptionLabel')}</Label>
            <Textarea
              id="queue-job-description"
              aria-describedby="queue-job-description-hint"
              placeholder={t('tailor.jobDescriptionPlaceholder')}
              className="min-h-48 resize-none p-4"
              value={jobDescriptionInput}
              onChange={(e) => setJobDescriptionInput(e.target.value)}
              onPaste={handleJobDescriptionPaste}
              onKeyDown={handleTextareaKeyDown}
              disabled={isAddingToQueue || isImportingUrl}
            />
            <p id="queue-job-description-hint" className="text-sm text-ink-soft">
              {t('queue.form.jobDescriptionHint')}
            </p>
          </div>

          <fieldset className="space-y-3 border border-line bg-white p-4 shadow-sw-nested">
            <legend className={cn('px-1', labelClass)}>{t('queue.form.detectedTitle')}</legend>
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1">
                <Label htmlFor="queue-role">{t('queue.form.roleLabel')}</Label>
                <Input
                  id="queue-role"
                  placeholder={t('queue.form.rolePlaceholder')}
                  value={roleInput}
                  onChange={(e) => editField('role', e.target.value, setRoleInput)}
                  disabled={isAddingToQueue || isImportingUrl}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="queue-company">{t('queue.form.companyLabel')}</Label>
                <Input
                  id="queue-company"
                  placeholder={t('queue.form.companyPlaceholder')}
                  value={companyInput}
                  onChange={(e) => editField('company', e.target.value, setCompanyInput)}
                  disabled={isAddingToQueue || isImportingUrl}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="queue-job-id">{t('queue.form.jobReqIdLabel')}</Label>
                <Input
                  id="queue-job-id"
                  placeholder={t('common.optional')}
                  value={jobReqIdInput}
                  onChange={(e) => editField('jobReqId', e.target.value, setJobReqIdInput)}
                  disabled={isAddingToQueue || isImportingUrl}
                />
              </div>
            </div>
          </fieldset>

          <div className="space-y-2">
            <Label htmlFor="queue-cooldown">{t('queue.form.cooldownLabel')}</Label>
            <Input
              id="queue-cooldown"
              type="number"
              min={0}
              max={MAX_COOLDOWN_SECONDS}
              step={0.5}
              aria-describedby="queue-cooldown-hint"
              className="max-w-32 font-mono tabular-nums"
              value={rateLimitSeconds}
              onChange={(e) =>
                setRateLimitSeconds(clampCooldown(Number.parseFloat(e.target.value)))
              }
              disabled={isAddingToQueue || isImportingUrl}
            />
            <p id="queue-cooldown-hint" className="text-sm text-ink-soft">
              {t('queue.form.cooldownHint')}
            </p>
          </div>

          <FadePresence show={!!queueError}>
            <Alert tone="error">{queueError}</Alert>
          </FadePresence>
          <FadePresence show={!!queueSuccessMessage}>
            <Alert tone="success">{queueSuccessMessage}</Alert>
          </FadePresence>

          {activeQueueHeavyPreparation && (
            <section
              className="space-y-4 border-2 border-line p-4"
              aria-label={t('tailor.heavyQuestionsTitle')}
            >
              <h2 className="font-serif text-xl">{t('tailor.heavyQuestionsTitle')}</h2>
              <p className="text-sm text-ink-soft">
                {t(
                  isHeavyPromptId(selectedPromptId)
                    ? 'tailor.heavyQuestionsRequiredHelp'
                    : 'tailor.heavyQuestionsHelp'
                )}
              </p>
              {['heavy_plus', 'heavysimple', 'slop'].includes(selectedPromptId) &&
                activeQueueHeavyPreparation.analysis && (
                  <HeavyPlusAnalysisView analysis={activeQueueHeavyPreparation.analysis} />
                )}
              {activeQueueHeavyPreparation.questions.map((question) => (
                <div key={question.id} className="space-y-2 border border-line p-3">
                  <p className="text-sm font-medium">{question.question}</p>
                  {['heavy_plus', 'heavysimple', 'slop'].includes(selectedPromptId) &&
                  question.options ? (
                    <div className="grid gap-2" role="group" aria-label={question.question}>
                      {(['heavysimple', 'slop'].includes(selectedPromptId)
                        ? (['a', 'b', 'c', 'd'] as const)
                        : (['a', 'b', 'c'] as const)
                      ).map((choice) => {
                        const level =
                          choice === 'a'
                            ? 'used'
                            : choice === 'b'
                              ? 'basic'
                              : choice === 'd'
                                ? 'unknown'
                                : 'none';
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
                  {!['heavy_plus', 'heavysimple', 'slop'].includes(selectedPromptId) &&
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

          <Button
            size="lg"
            className="w-full"
            onClick={agentMode ? () => setShowAgentPrompt(true) : () => handleAddToQueue()}
            disabled={formDisabled || !jobDescriptionInput.trim() || !!activeQueueHeavyPreparation}
          >
            {isAddingToQueue ? (
              <>
                <SpinnerGap className="animate-spin" aria-hidden="true" />
                {t('queue.form.adding')}
              </>
            ) : statusLoading ? (
              <>
                <SpinnerGap className="animate-spin" aria-hidden="true" />
                {t('common.checking')}
              </>
            ) : agentMode ? (
              t('agentPrompt.getPrompt')
            ) : !isLlmConfigured ? (
              t('tailor.configureApiKeyFirst')
            ) : (
              t('queue.form.submit')
            )}
          </Button>
          {!activeQueueHeavyPreparation && !agentMode && !isHeavyPromptId(selectedPromptId) && (
            <Button
              variant="outline"
              className="w-full"
              onClick={() => handleAddToQueue(true)}
              disabled={formDisabled || !jobDescriptionInput.trim()}
            >
              {t('tailor.heavySkip')}
            </Button>
          )}
          <AgentPromptDialog
            task={showAgentPrompt ? 'tailor' : null}
            resumeId={selectedResumeId}
            jobDescription={jobDescriptionInput}
            onClose={() => setShowAgentPrompt(false)}
          />
        </section>

        {/* Queue monitor */}
        <section className="min-w-0 space-y-4">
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
            {queueItems.some((i) => i.status === 'completed') && (
              <Button variant="outline" size="sm" onClick={handleClearCompleted}>
                {t('queue.monitor.clearCompleted')}
              </Button>
            )}
            {queueItems.some((i) => i.status !== 'processing') && (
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
                />
              ))}
            </ul>
          )}
        </section>
      </div>
    </PageFrame>
  );
}

function QueueRow({
  item,
  locale,
  t,
  onDelete,
}: {
  item: QueueItem;
  locale: string;
  t: (key: string, params?: Record<string, string | number>) => string;
  onDelete: () => void;
}) {
  const title = item.title || item.role || t('queue.monitor.untitled');
  const failure = item.error && FAILURE_CODES.has(item.error) ? item.error : 'failed';
  return (
    <li className="space-y-2 border border-line bg-white p-4 shadow-sw-nested">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <p className="font-mono text-sm font-bold break-words text-ink">{title}</p>
          {(item.company || item.job_req_id) && (
            <p className="font-mono text-xs text-steel">
              {[item.company, item.job_req_id && t('queue.monitor.jobId', { id: item.job_req_id })]
                .filter(Boolean)
                .join(' / ')}
            </p>
          )}
        </div>
        <StatusIndicator tone={STATUS_TONE[item.status]}>
          {item.status === 'processing' && (
            <SpinnerGap className="mr-1 inline size-3 animate-spin" aria-hidden="true" />
          )}
          {t(`queue.status.${item.status}`)}
        </StatusIndicator>
      </div>

      <p className="truncate text-sm text-ink-soft">{item.job_description_snippet}</p>
      {isHeavyPromptId(item.prompt_id || '') && (
        <p className="font-mono text-xs text-steel">
          {t(`tailor.promptOptions.${item.prompt_id}.label`)}
        </p>
      )}

      {item.status === 'failed' && (
        <p className="text-sm text-destructive">{t(`queue.errors.item.${failure}`)}</p>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="font-mono text-xs text-steel">{formatDate(item.created_at, locale)}</span>
        <div className="flex items-center gap-3">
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
