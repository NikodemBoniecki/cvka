'use client';

import { SwissGrid } from '@/components/home/swiss-grid';
import { ResumeUploadDialog } from '@/components/dashboard/resume-upload-dialog';
import { AgentPromptDialog, type AgentTask } from '@/components/agent/agent-prompt-dialog';
import { useAgentRefresh } from '@/hooks/use-agent-refresh';
import { MasterResumeChoiceDialog } from '@/components/dashboard/master-resume-choice-dialog';
import type { ResumeData } from '@/components/dashboard/resume-component';
import { useState, useEffect, useCallback, useRef } from 'react';
import { useRouter } from 'next/navigation';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { Card, CardTitle, CardDescription } from '@/components/ui/card';
import { StatusIndicator, type StatusTone } from '@/components/ui/status-indicator';
import Link from 'next/link';
import { useTranslations } from '@/lib/i18n';
import { formatDate } from '@/lib/format-date';
import { cn } from '@/lib/utils';
import {
  consumeManualCreateSavedNotice,
  consumeResumeEditedNotice,
} from '@/lib/utils/manual-create-storage';

// Optimized Imports for Performance (No Barrel Imports)
import { ArrowsClockwise, FileText, Plus, TrashSimple } from '@phosphor-icons/react';

import {
  fetchResume,
  fetchResumeList,
  deleteResume,
  retryProcessing,
  fetchJobDescription,
  setDefaultMasterResume,
  duplicateResume,
  MAX_MASTER_RESUMES,
  type ResumeListItem,
} from '@/lib/api/resume';
import { useStatusCache } from '@/lib/context/status-cache';
import { hasMeaningfulResumeContent } from '@/lib/utils/resume-content';

type ProcessingStatus = 'pending' | 'processing' | 'ready' | 'failed' | 'loading';

// Stretched link: its ::after covers the whole tile, so the tile navigates by mouse and
// keyboard. Tile action buttons sit above it (z-10) and stay outside the link.
const TILE_LINK =
  'after:absolute after:inset-0 focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-brand-white';
// Tile highlight (owner ruling, round 2): hover, or keyboard focus anywhere inside a tile, fills
// the tile 221 Orange with black text. There is no ink outline: Card interactive's
// `hover:border-line` is overridden here so the 2px border stays transparent, and its 1px press-in
// is cancelled. Focus adds a 2px inset white ring on the link or button (a primary ring would
// vanish on the fill). Inherited text turns black with the tile; anything that sets its own
// colour (secondary captions, spinner, status squares, monogram frames) opts in below so it
// stays readable on orange.
const TILE_FILL =
  'hover:border-transparent hover:translate-x-0 hover:translate-y-0 hover:bg-primary hover:text-on-accent has-[:focus-visible]:z-20 has-[:focus-visible]:bg-primary has-[:focus-visible]:text-on-accent';
const TILE_ON_ACCENT = 'group-hover:text-on-accent group-has-[:focus-visible]:text-on-accent';
const TILE_WHITE_BORDER =
  'group-hover:border-brand-white group-has-[:focus-visible]:border-brand-white';
// StatusIndicator (components/ui) colours its square and label itself, so the tile reaches in.
const TILE_STATUS =
  'group-hover:[&>span:first-child]:bg-white group-hover:[&>span:last-child]:text-on-accent group-has-[:focus-visible]:[&>span:first-child]:bg-white group-has-[:focus-visible]:[&>span:last-child]:text-on-accent';
const STATUS_TONE: Record<ResumeListItem['processing_status'], StatusTone> = {
  ready: 'ready',
  processing: 'active',
  pending: 'neutral',
  failed: 'error',
};
// Monogram fills use only 221 Orange and warm white; black text stays readable on both.
const MONOGRAM_FILLS = ['bg-primary', 'bg-ink', 'bg-success', 'bg-steel', 'bg-destructive'];

export default function DashboardPage() {
  const { t, locale } = useTranslations();
  const [masterResumeId, setMasterResumeId] = useState<string | null>(null);
  const [masterResumeSlots, setMasterResumeSlots] = useState<ResumeListItem[]>([]);
  const [previewMasterId, setPreviewMasterId] = useState<string | null>(null);
  const [previewMasterData, setPreviewMasterData] = useState<ResumeData | null>(null);
  const [previewTemplateSettings, setPreviewTemplateSettings] =
    useState<ResumeListItem['template_settings']>(null);
  const [previewProcessingStatus, setPreviewProcessingStatus] =
    useState<ProcessingStatus>('loading');
  const [switchingMasterId, setSwitchingMasterId] = useState<string | null>(null);
  const [processingStatus, setProcessingStatus] = useState<ProcessingStatus>('loading');
  const [showDeleteDialog, setShowDeleteDialog] = useState(false);
  const [resumeToDelete, setResumeToDelete] = useState<ResumeListItem | null>(null);
  const [deletingResumeId, setDeletingResumeId] = useState<string | null>(null);
  const [listError, setListError] = useState(false);
  const [deleteError, setDeleteError] = useState(false);
  // One dialog for failed tile actions (set default, duplicate, re-upload default).
  const [actionError, setActionError] = useState<string | null>(null);
  const [tailoredResumes, setTailoredResumes] = useState<ResumeListItem[]>([]);
  const [otherMasters, setOtherMasters] = useState<ResumeListItem[]>([]);
  const [defaultMasterTitle, setDefaultMasterTitle] = useState<string | null>(null);
  const [isRetrying, setIsRetrying] = useState(false);
  const [isDuplicating, setIsDuplicating] = useState(false);
  const [isUploadDialogOpen, setIsUploadDialogOpen] = useState(false);
  const [isMasterChoiceDialogOpen, setIsMasterChoiceDialogOpen] = useState(false);
  const [manualCreateSavedNotice, setManualCreateSavedNotice] = useState(false);
  const [resumeEditedNotice, setResumeEditedNotice] = useState(false);
  const [agentTask, setAgentTask] = useState<AgentTask | null>(null);
  // Set by "Delete and re-upload": the next completed upload replaces the deleted default.
  const [reuploadReplacesDefault, setReuploadReplacesDefault] = useState(false);
  const router = useRouter();

  // Status cache for optimistic counter updates and LLM status check
  const {
    status: systemStatus,
    isLoading: statusLoading,
    incrementResumes,
    decrementResumes,
    setHasMasterResume,
  } = useStatusCache();
  // Read through a ref so the list reconcile keeps a stable identity (it drives the load effects).
  const setHasMasterResumeRef = useRef(setHasMasterResume);
  useEffect(() => {
    setHasMasterResumeRef.current = setHasMasterResume;
  }, [setHasMasterResume]);

  // Request id guard for concurrent loadTailoredResumes invocations
  const loadRequestIdRef = useRef(0);
  const statusRequestIdRef = useRef(0);
  const pollAttemptsRef = useRef(0);
  const otherMastersPollAttemptsRef = useRef(0);
  const [statusRevision, setStatusRevision] = useState(0);
  // Bumped when the latest list load ends without new data, so the extra-master poll it
  // superseded is rescheduled (a successful load re-arms it through `otherMasters`).
  const [listRevision, setListRevision] = useState(0);
  const activeMasterIdRef = useRef<string | null>(null);
  const masterResumeSlotsRef = useRef<ResumeListItem[]>([]);
  const previewMasterIdRef = useRef<string | null>(null);
  const previewLoadedIdRef = useRef<string | null>(null);
  const previewRequestIdRef = useRef(0);
  const mountedRef = useRef(true);
  // Lightweight in-memory cache for job snippets to avoid N+1 refetches
  const jobSnippetCacheRef = useRef<Record<string, string>>({});

  useEffect(() => {
    if (consumeManualCreateSavedNotice()) setManualCreateSavedNotice(true);
    if (consumeResumeEditedNotice()) setResumeEditedNotice(true);
  }, []);

  // Check if LLM is configured (API key is set)
  const isLlmConfigured = !statusLoading && systemStatus?.llm_configured;
  // Agent mode: the user's coding agent creates and tailors resumes, so the
  // create tiles show a prompt for it instead of calling the app's AI.
  const agentMode = !statusLoading && Boolean(systemStatus?.agent_mode);

  // Any ready master can be tailored (the tailor page picks the default, else the
  // stored id, else the first ready one), so a failed default must not block the rest.
  const hasReadyMaster =
    processingStatus === 'ready' || otherMasters.some((r) => r.processing_status === 'ready');
  const isTailorEnabled = Boolean(masterResumeId) && hasReadyMaster && isLlmConfigured;

  const formatEditedDate = (value: string) =>
    formatDate(value, locale, { month: 'short', day: '2-digit', year: 'numeric' }) ||
    t('common.unknown');

  const adoptMasterResume = useCallback((resumeId: string | null) => {
    if (activeMasterIdRef.current !== resumeId) {
      statusRequestIdRef.current += 1;
      pollAttemptsRef.current = 0;
      setIsRetrying(false);
    }
    activeMasterIdRef.current = resumeId;
    setMasterResumeId(resumeId);
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      loadRequestIdRef.current += 1;
      statusRequestIdRef.current += 1;
    };
  }, []);

  const checkResumeStatus = useCallback(
    async (resumeId: string, background = false) => {
      if (!mountedRef.current || activeMasterIdRef.current !== resumeId) return;
      if (!background) pollAttemptsRef.current = 0;
      const requestId = ++statusRequestIdRef.current;
      const isCurrent = () =>
        mountedRef.current &&
        requestId === statusRequestIdRef.current &&
        activeMasterIdRef.current === resumeId;
      try {
        if (!background) setProcessingStatus('loading');
        const data = await fetchResume(resumeId);
        if (!isCurrent()) return;
        const savedStatus = data.raw_resume?.processing_status || 'pending';
        // Older backend versions accepted `{}` as a valid ResumeData object.
        // Surface that legacy state as failed so users can retry it safely.
        const status =
          savedStatus === 'ready' && !hasMeaningfulResumeContent(data.processed_resume)
            ? 'failed'
            : savedStatus;
        setProcessingStatus(status as ProcessingStatus);
      } catch (err: unknown) {
        if (!isCurrent()) return;
        console.error('Failed to check resume status:', err);
        // If resume not found (404), clear the stale localStorage
        if (err instanceof Error && err.message.includes('404')) {
          localStorage.removeItem('master_resume_id');
          adoptMasterResume(null);
          return;
        }
        setProcessingStatus('failed');
      } finally {
        if (isCurrent()) setStatusRevision((version) => version + 1);
      }
    },
    [adoptMasterResume]
  );

  const handleSelectMaster = useCallback(async (resumeId: string) => {
    if (previewMasterIdRef.current === resumeId && previewLoadedIdRef.current === resumeId) return;
    const requestId = ++previewRequestIdRef.current;
    previewMasterIdRef.current = resumeId;
    setPreviewMasterId(resumeId);
    setSwitchingMasterId(resumeId);
    setPreviewMasterData(null);
    setPreviewTemplateSettings(null);
    setPreviewProcessingStatus('loading');
    try {
      const data = await fetchResume(resumeId);
      if (!mountedRef.current || requestId !== previewRequestIdRef.current) return;
      const processedResume = data.processed_resume as ResumeData | null;
      const savedStatus = data.raw_resume?.processing_status || 'pending';
      const status =
        savedStatus === 'ready' && !hasMeaningfulResumeContent(processedResume)
          ? 'failed'
          : savedStatus;
      setPreviewMasterData(
        processedResume && hasMeaningfulResumeContent(processedResume) ? processedResume : null
      );
      setPreviewTemplateSettings(data.template_settings ?? null);
      setPreviewProcessingStatus(status as ProcessingStatus);
      previewLoadedIdRef.current = resumeId;
    } catch (err) {
      if (!mountedRef.current || requestId !== previewRequestIdRef.current) return;
      console.error('Failed to load selected master resume preview:', err);
      setPreviewProcessingStatus('failed');
      previewLoadedIdRef.current = resumeId;
    } finally {
      if (mountedRef.current && requestId === previewRequestIdRef.current) {
        setSwitchingMasterId(null);
      }
    }
  }, []);

  useEffect(() => {
    const storedId = localStorage.getItem('master_resume_id');
    if (storedId) {
      adoptMasterResume(storedId);
      void handleSelectMaster(storedId);
      void checkResumeStatus(storedId);
    }
  }, [adoptMasterResume, checkResumeStatus, handleSelectMaster]);

  useEffect(() => {
    const handleDefaultMasterChanged = (event: Event) => {
      const resumeId = (event as CustomEvent<{ resumeId?: string }>).detail?.resumeId;
      if (!resumeId) return;
      try {
        localStorage.setItem('master_resume_id', resumeId);
      } catch {
        // The dashboard state can still update if browser storage is unavailable.
      }
      adoptMasterResume(resumeId);
      previewMasterIdRef.current = resumeId;
      previewLoadedIdRef.current = null;
      setDefaultMasterTitle(
        masterResumeSlotsRef.current.find((resume) => resume.resume_id === resumeId)?.title ?? null
      );
      void handleSelectMaster(resumeId);
      void checkResumeStatus(resumeId);
    };
    window.addEventListener('cvka:default-master-changed', handleDefaultMasterChanged);
    return () =>
      window.removeEventListener('cvka:default-master-changed', handleDefaultMasterChanged);
  }, [adoptMasterResume, checkResumeStatus, handleSelectMaster]);

  // A bounded backoff preserves the processing label and never overlaps requests.
  // Focus or an explicit refresh starts a fresh observation window.
  useEffect(() => {
    if (
      !masterResumeId ||
      !['pending', 'processing'].includes(processingStatus) ||
      pollAttemptsRef.current >= 12
    )
      return;
    const requestId = statusRequestIdRef.current;
    const delay = Math.min(30_000, 3_000 * 2 ** pollAttemptsRef.current);
    const timer = window.setTimeout(() => {
      if (requestId !== statusRequestIdRef.current || document.hidden) return;
      pollAttemptsRef.current += 1;
      void checkResumeStatus(masterResumeId, true);
    }, delay);
    return () => window.clearTimeout(timer);
  }, [masterResumeId, processingStatus, statusRevision, checkResumeStatus]);

  // `background` marks a poll-driven refresh: it must not reset the default master's
  // observation window or flash its status back to "checking".
  const loadTailoredResumes = useCallback(
    async (background = false) => {
      const requestId = ++loadRequestIdRef.current;
      const isCurrent = () => mountedRef.current && requestId === loadRequestIdRef.current;
      try {
        setListError(false);
        const data = await fetchResumeList(true);
        if (!isCurrent()) return;
        const masters = data.filter((r) => r.is_master);
        const masterFromList = masters.find((r) => r.is_default_master) ?? masters[0];
        const initialOrder = masterFromList
          ? [
              masterFromList,
              ...masters.filter((resume) => resume.resume_id !== masterFromList.resume_id),
            ]
          : masters;
        const mastersById = new Map(masters.map((resume) => [resume.resume_id, resume]));
        const existingSlots = masterResumeSlotsRef.current
          .filter((resume) => mastersById.has(resume.resume_id))
          .map((resume) => mastersById.get(resume.resume_id)!);
        const existingSlotIds = new Set(existingSlots.map((resume) => resume.resume_id));
        const nextSlots = [
          ...existingSlots,
          ...initialOrder.filter((resume) => !existingSlotIds.has(resume.resume_id)),
        ];
        masterResumeSlotsRef.current = nextSlots;
        setMasterResumeSlots(nextSlots);
        const selectedPreviewExists = masters.some(
          (resume) => resume.resume_id === previewMasterIdRef.current
        );
        const nextPreviewId = selectedPreviewExists
          ? previewMasterIdRef.current
          : (masterFromList?.resume_id ?? null);
        if (nextPreviewId && previewLoadedIdRef.current !== nextPreviewId) {
          void handleSelectMaster(nextPreviewId);
        } else if (!nextPreviewId) {
          previewMasterIdRef.current = null;
          previewLoadedIdRef.current = null;
          setPreviewMasterId(null);
          setPreviewMasterData(null);
          setPreviewTemplateSettings(null);
        }
        // Server truth for the shared flag Settings reads; other pages can leave it stale.
        setHasMasterResumeRef.current(masters.length > 0);
        const storedId = localStorage.getItem('master_resume_id');
        const resolvedMasterId = masterFromList?.resume_id || storedId;

        if (resolvedMasterId) {
          const sameMaster = activeMasterIdRef.current === resolvedMasterId;
          localStorage.setItem('master_resume_id', resolvedMasterId);
          adoptMasterResume(resolvedMasterId);
          void checkResumeStatus(resolvedMasterId, background && sameMaster);
        } else {
          localStorage.removeItem('master_resume_id');
          adoptMasterResume(null);
        }

        setOtherMasters(masters.filter((r) => r.resume_id !== resolvedMasterId));
        setDefaultMasterTitle(masterFromList?.title ?? null);
        const filtered = data.filter((r) => !r.is_master && Boolean(r.parent_id));
        setTailoredResumes(filtered);

        // Only fetch job descriptions for resumes that are actually tailored
        // (identified by having a non-null parent_id). This avoids N+1 calls
        // for untailored resumes.
        const tailoredWithParent = filtered.filter((r) => r.parent_id);

        // Fetch job description snippets for tailored resumes in parallel and attach to state
        // Use a small in-memory cache to avoid re-fetching the same snippet repeatedly.
        const jobSnippets: Record<string, string> = {};
        await Promise.all(
          tailoredWithParent.map(async (r) => {
            // Use cached snippet when available
            if (jobSnippetCacheRef.current[r.resume_id]) {
              jobSnippets[r.resume_id] = jobSnippetCacheRef.current[r.resume_id];
              return;
            }
            try {
              const jd = await fetchJobDescription(r.resume_id);
              const snippet = (jd?.content || '').slice(0, 80);
              if (isCurrent()) jobSnippetCacheRef.current[r.resume_id] = snippet;
              jobSnippets[r.resume_id] = snippet;
            } catch {
              // ignore missing job descriptions and cache empty result
              if (isCurrent()) jobSnippetCacheRef.current[r.resume_id] = '';
              jobSnippets[r.resume_id] = '';
            }
          })
        );

        // Only apply results if this invocation is the latest (prevents stale overwrite)
        if (isCurrent()) {
          setTailoredResumes((prev) =>
            prev.map((r) => ({ ...r, jobSnippet: jobSnippets[r.resume_id] || '' }))
          );
        }
      } catch (err) {
        if (!isCurrent()) return;
        console.error('Failed to load tailored resumes:', err);
        setListError(true);
        setListRevision((version) => version + 1);
      }
    },
    [adoptMasterResume, checkResumeStatus, handleSelectMaster]
  );

  // Extra masters parse in the background; refresh the list with the same bounded
  // backoff as the default master until none is pending or processing.
  useEffect(() => {
    const isParsing = otherMasters.some((r) =>
      ['pending', 'processing'].includes(r.processing_status)
    );
    if (!isParsing) {
      otherMastersPollAttemptsRef.current = 0;
      return;
    }
    if (otherMastersPollAttemptsRef.current >= 12) return;
    // A reload started after scheduling (focus, upload, an action) supersedes this
    // poll; the list it loads, or `listRevision` when it fails, re-runs this effect.
    const requestId = loadRequestIdRef.current;
    const delay = Math.min(30_000, 3_000 * 2 ** otherMastersPollAttemptsRef.current);
    const timer = window.setTimeout(() => {
      if (requestId !== loadRequestIdRef.current || document.hidden) return;
      otherMastersPollAttemptsRef.current += 1;
      void loadTailoredResumes(true);
    }, delay);
    return () => window.clearTimeout(timer);
  }, [otherMasters, listRevision, loadTailoredResumes]);

  useEffect(() => {
    void loadTailoredResumes();
  }, [loadTailoredResumes]);

  // Agent mode: resumes the agent saves appear without a reload.
  useAgentRefresh(agentMode, () => loadTailoredResumes(true));

  // Refresh list when window gains focus (e.g., returning from viewer after delete)
  useEffect(() => {
    const handleFocus = () => {
      otherMastersPollAttemptsRef.current = 0;
      void loadTailoredResumes();
    };
    window.addEventListener('focus', handleFocus);
    return () => window.removeEventListener('focus', handleFocus);
  }, [loadTailoredResumes, checkResumeStatus]);

  const handleUploadComplete = (resumeId: string) => {
    // Update cached counters
    incrementResumes();
    setHasMasterResume(true);
    if (reuploadReplacesDefault) {
      setReuploadReplacesDefault(false);
      otherMastersPollAttemptsRef.current = 0;
      void makeReuploadDefault(resumeId);
      return;
    }
    // Only the first upload becomes the default; later ones join the other masters
    if (!masterResumeId) {
      localStorage.setItem('master_resume_id', resumeId);
      adoptMasterResume(resumeId);
      // Check status after upload completes
      void checkResumeStatus(resumeId);
    }
    otherMastersPollAttemptsRef.current = 0;
    void loadTailoredResumes();
  };

  // Deleting the old default promoted another track on the server, so the
  // re-upload takes the default explicitly. The list reload shows it either way.
  const makeReuploadDefault = async (resumeId: string) => {
    try {
      await setDefaultMasterResume(resumeId);
      localStorage.setItem('master_resume_id', resumeId);
    } catch (err) {
      console.error('Failed to set the re-uploaded resume as default:', err);
      // Close the upload dialog (still showing success until its 1.5 s auto-close) in the
      // same render, so the error never stacks on it or loses the scroll lock when it closes.
      setIsUploadDialogOpen(false);
      setActionError(t('resumeViewer.setDefaultError'));
    }
    await loadTailoredResumes();
  };

  const handleUploadDialogOpenChange = (open: boolean) => {
    setIsUploadDialogOpen(open);
    // A re-upload dialog closed without an upload ends the replacement.
    if (!open) setReuploadReplacesDefault(false);
  };

  const handleOpenUpload = () => setIsUploadDialogOpen(true);

  const handleDuplicate = async (resumeId: string) => {
    setIsDuplicating(true);
    try {
      await duplicateResume(resumeId);
      incrementResumes();
      await loadTailoredResumes();
    } catch (err) {
      console.error('Failed to duplicate resume:', err);
      // A 409 (master limit, not ready) carries a message written for the user.
      const isConflict = (err as { status?: number } | null)?.status === 409;
      setActionError(
        isConflict && err instanceof Error ? err.message : t('resumeViewer.duplicateError')
      );
    } finally {
      setIsDuplicating(false);
    }
  };

  const handleChooseManual = () => {
    setIsMasterChoiceDialogOpen(false);
    router.push('/builder?mode=create');
  };

  const handleRetryProcessing = async () => {
    const resumeId = previewMasterId;
    if (!resumeId || isRetrying) return;
    const requestId = previewRequestIdRef.current;
    setIsRetrying(true);
    setPreviewProcessingStatus('loading');
    try {
      const result = await retryProcessing(resumeId);
      if (!mountedRef.current || requestId !== previewRequestIdRef.current) return;
      setPreviewProcessingStatus(result.processing_status);
      previewLoadedIdRef.current = null;
      if (result.processing_status === 'ready') void handleSelectMaster(resumeId);
    } catch (err) {
      if (!mountedRef.current || requestId !== previewRequestIdRef.current) return;
      console.error('Retry selected resume processing failed:', err);
      setPreviewProcessingStatus('failed');
    } finally {
      if (mountedRef.current && requestId === previewRequestIdRef.current) setIsRetrying(false);
    }
  };

  const handleDeleteAndReupload = () => {
    setShowDeleteDialog(true);
  };

  const confirmDeleteAndReupload = async () => {
    if (!masterResumeId) return;
    const resumeId = masterResumeId;
    const invalidationId = ++loadRequestIdRef.current;
    try {
      setDeleteError(false);
      await deleteResume(resumeId);
      if (!mountedRef.current || activeMasterIdRef.current !== resumeId) return;
      decrementResumes();
      // The server promotes a remaining master, so the flag only clears with the last one.
      setHasMasterResume(otherMasters.length > 0);
      localStorage.removeItem('master_resume_id');
      adoptMasterResume(null);
      setProcessingStatus('loading');
      setReuploadReplacesDefault(true);
      setIsUploadDialogOpen(true);
      await loadTailoredResumes();
    } catch (err) {
      if (!mountedRef.current || activeMasterIdRef.current !== resumeId) return;
      console.error('Failed to delete resume:', err);
      setShowDeleteDialog(false);
      setDeleteError(true);
    } finally {
      // No reload followed (the delete failed or the master changed): re-arm the poll.
      if (mountedRef.current && invalidationId === loadRequestIdRef.current) {
        setListRevision((version) => version + 1);
      }
    }
  };

  const confirmDeleteTailoredResume = async () => {
    if (!resumeToDelete || deletingResumeId) return;
    const resumeId = resumeToDelete.resume_id;
    setDeletingResumeId(resumeId);
    try {
      await deleteResume(resumeId);
      decrementResumes();
      setTailoredResumes((current) => current.filter((resume) => resume.resume_id !== resumeId));
      delete jobSnippetCacheRef.current[resumeId];
      setResumeToDelete(null);
      void loadTailoredResumes(true);
    } catch (err) {
      console.error('Failed to delete tailored resume:', err);
      setResumeToDelete(null);
      setActionError(t('dashboard.errors.deleteFailed'));
    } finally {
      setDeletingResumeId(null);
    }
  };

  // Persistent state is a StatusIndicator square; SpinnerGap marks in-flight work only.
  const getStatusDisplay = (): { text: string; tone: StatusTone; busy: boolean } => {
    switch (processingStatus) {
      case 'loading':
        return { text: t('dashboard.status.checking'), tone: 'neutral', busy: true };
      case 'processing':
        return { text: t('dashboard.status.processing'), tone: 'active', busy: true };
      case 'ready':
        return { text: t('dashboard.status.ready'), tone: 'ready', busy: false };
      case 'failed':
        return { text: t('dashboard.status.failed'), tone: 'error', busy: false };
      default:
        return { text: t('dashboard.status.pending'), tone: 'neutral', busy: false };
    }
  };

  const getMonogram = (title: string): string => {
    const words = title.split(/\s+/).filter((w) => /^[a-zA-Z]/.test(w));
    return words
      .slice(0, 3)
      .map((w) => w.charAt(0).toUpperCase())
      .join('');
  };

  const hashTitle = (title: string): number => {
    let hash = 0;
    for (let i = 0; i < title.length; i++) {
      hash = (hash << 5) - hash + title.charCodeAt(i);
      hash |= 0;
    }
    return Math.abs(hash);
  };

  const openMasterChoice = () =>
    agentMode ? setAgentTask('createMaster') : setIsMasterChoiceDialogOpen(true);
  const openTailorNewOffer = () => (agentMode ? setAgentTask('tailor') : router.push('/tailor'));
  const masterResumeOptions = masterResumeSlots
    .map((resume) => ({
      resumeId: resume.resume_id,
      title:
        resume.title ||
        resume.filename ||
        (resume.resume_id === masterResumeId
          ? defaultMasterTitle || t('dashboard.masterResume')
          : t('dashboard.masterTrack')),
    }))
    .slice(0, MAX_MASTER_RESUMES);
  const statusDisplay = getStatusDisplay();
  const previewStatusText = t(
    `dashboard.status.${previewProcessingStatus === 'loading' ? 'checking' : previewProcessingStatus}`
  );

  return (
    <SwissGrid
      banner={
        listError && (
          <Alert tone="error" title={t('dashboard.errors.loadFailed')}>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="mt-3"
              onClick={() => void loadTailoredResumes()}
            >
              <ArrowsClockwise aria-hidden="true" />
              {t('common.retry')}
            </Button>
          </Alert>
        )
      }
      masterResumeId={previewMasterId}
      masterResumeStatus={previewMasterId ? previewStatusText : undefined}
      masterResumeProcessingStatus={previewProcessingStatus}
      masterResumeData={previewMasterData}
      masterTemplateSettings={previewTemplateSettings}
      masterResumeOptions={masterResumeOptions}
      switchingMasterId={switchingMasterId}
      onSelectMaster={handleSelectMaster}
      onRetryMaster={handleRetryProcessing}
      onDeleteMaster={previewMasterId === masterResumeId ? handleDeleteAndReupload : undefined}
      onDuplicateMaster={handleDuplicate}
      isRetryingMaster={isRetrying}
      isDuplicatingMaster={isDuplicating}
      onCreateResume={openMasterChoice}
      onUploadResume={handleOpenUpload}
      onTailorNewOffer={openTailorNewOffer}
    >
      <>
        {masterResumeId && (
          <Card
            variant="interactive"
            className={cn('min-h-56', TILE_FILL)}
            aria-label={t('dashboard.selectedForTailoring')}
          >
            <div className="flex flex-1 flex-col">
              <div className="mb-6 flex items-start justify-between">
                <div
                  className={cn(
                    'flex size-12 items-center justify-center border-2 border-line bg-primary text-on-accent',
                    TILE_WHITE_BORDER
                  )}
                >
                  <FileText aria-hidden="true" className="size-6" />
                </div>
                <StatusIndicator tone={statusDisplay.tone} className={TILE_STATUS}>
                  {statusDisplay.text}
                </StatusIndicator>
              </div>
              <CardTitle className="text-lg">
                <Link href={`/resumes/${masterResumeId}`} className={TILE_LINK}>
                  {defaultMasterTitle || t('dashboard.masterResume')}
                </Link>
              </CardTitle>
              <CardDescription className={cn('mt-auto pt-4', TILE_ON_ACCENT)}>
                {t('dashboard.selectedForTailoring')}
              </CardDescription>
            </div>
          </Card>
        )}

        {/* Tailored CVs */}
        {tailoredResumes.map((resume) => {
          const title =
            resume.title || resume.jobSnippet || resume.filename || t('dashboard.tailoredResume');
          const monogramFill = MONOGRAM_FILLS[hashTitle(title) % MONOGRAM_FILLS.length];
          return (
            <Card
              key={resume.resume_id}
              variant="interactive"
              className={cn('min-h-56', TILE_FILL)}
            >
              <div className="flex-1 flex flex-col">
                <div className="flex justify-between items-start mb-6">
                  <div
                    className={cn(
                      'size-12 border-2 border-line text-on-accent flex items-center justify-center',
                      TILE_WHITE_BORDER,
                      monogramFill
                    )}
                  >
                    <span className="font-mono font-bold">{getMonogram(title)}</span>
                  </div>
                  <StatusIndicator
                    tone={STATUS_TONE[resume.processing_status]}
                    className={TILE_STATUS}
                  >
                    {t(`dashboard.status.${resume.processing_status}`)}
                  </StatusIndicator>
                </div>
                <CardTitle className="text-lg">
                  <Link
                    href={`/resumes/${resume.resume_id}`}
                    className={cn(
                      'block font-serif text-base font-bold leading-tight mb-1 w-full line-clamp-2',
                      TILE_LINK
                    )}
                  >
                    {title}
                  </Link>
                </CardTitle>
                {resume.prompt_id && (
                  <CardDescription className={cn('pt-2 text-xs', TILE_ON_ACCENT)}>
                    {t('dashboard.tailoringMode')}:{' '}
                    {t(`tailor.promptOptions.${resume.prompt_id}.label`)}
                  </CardDescription>
                )}
                <CardDescription
                  className={cn('mt-auto pt-4 pr-12 uppercase tabular-nums', TILE_ON_ACCENT)}
                >
                  {t('dashboard.edited', {
                    date: formatEditedDate(resume.updated_at || resume.created_at),
                  })}
                </CardDescription>
              </div>
              <button
                type="button"
                aria-label={`${t('dashboard.deleteResume')}: ${title}`}
                title={t('dashboard.deleteResume')}
                onClick={(event) => {
                  event.preventDefault();
                  event.stopPropagation();
                  setResumeToDelete(resume);
                }}
                className="absolute bottom-3 right-3 z-10 grid size-11 place-items-center rounded-full text-steel transition-colors hover:bg-black/10 hover:text-on-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary group-hover:text-on-accent group-hover:hover:bg-black/10 group-hover:hover:text-on-accent group-has-[:focus-visible]:text-on-accent"
              >
                <TrashSimple aria-hidden="true" size={20} />
              </button>
            </Card>
          );
        })}

        {/* The action creates a new tailored CV from a job offer. */}
        <Card className="min-h-56">
          <div className="flex-1 flex flex-col items-center justify-center text-center h-full">
            <Button
              type="button"
              className="size-20"
              onClick={openTailorNewOffer}
              disabled={agentMode ? !masterResumeId || !hasReadyMaster : !isTailorEnabled}
              aria-label={t('dashboard.tailorNewOffer')}
              title={t('dashboard.tailorNewOffer')}
            >
              <Plus aria-hidden="true" className="size-8" />
            </Button>
            <p className="text-xs font-mono mt-4 uppercase text-steel">
              {t('dashboard.tailorNewOffer')}
            </p>
          </div>
        </Card>
      </>

      <AgentPromptDialog task={agentTask} onClose={() => setAgentTask(null)} />
      <ConfirmDialog
        open={manualCreateSavedNotice}
        onOpenChange={setManualCreateSavedNotice}
        title={t('dashboard.manualCreateSaved')}
        description=""
        confirmLabel={t('common.ok')}
        confirmVariant="default"
        showCancelButton={false}
        onConfirm={() => setManualCreateSavedNotice(false)}
      />
      <ConfirmDialog
        open={resumeEditedNotice}
        onOpenChange={setResumeEditedNotice}
        title={t('dashboard.resumeEdited')}
        description=""
        confirmLabel={t('common.ok')}
        confirmVariant="default"
        showCancelButton={false}
        onConfirm={() => setResumeEditedNotice(false)}
      />
      <MasterResumeChoiceDialog
        open={isMasterChoiceDialogOpen}
        onOpenChange={setIsMasterChoiceDialogOpen}
        onChooseManual={handleChooseManual}
      />
      <ResumeUploadDialog
        open={isUploadDialogOpen}
        onOpenChange={handleUploadDialogOpenChange}
        onUploadComplete={handleUploadComplete}
        becomesDefault={reuploadReplacesDefault}
        trigger={<button type="button" className="hidden" tabIndex={-1} aria-hidden="true" />}
      />

      <ConfirmDialog
        open={showDeleteDialog}
        onOpenChange={setShowDeleteDialog}
        title={t('confirmations.deleteMasterResumeTitle')}
        description={t('confirmations.deleteMasterResumeDescription')}
        confirmLabel={t('dashboard.deleteAndReupload')}
        cancelLabel={t('confirmations.keepResumeCancelLabel')}
        onConfirm={confirmDeleteAndReupload}
        variant="danger"
      />

      <ConfirmDialog
        open={deleteError}
        onOpenChange={setDeleteError}
        title={t('common.error')}
        description={t('dashboard.errors.deleteFailed')}
        confirmLabel={t('common.retry')}
        cancelLabel={t('common.cancel')}
        onConfirm={confirmDeleteAndReupload}
        onCancel={() => setDeleteError(false)}
        variant="danger"
      />

      <ConfirmDialog
        open={resumeToDelete !== null}
        onOpenChange={(open) => {
          if (!open && !deletingResumeId) setResumeToDelete(null);
        }}
        title={t('confirmations.deleteResume')}
        description={t('confirmations.deleteResumeDescription')}
        confirmLabel={t('confirmations.deleteResumeConfirmLabel')}
        cancelLabel={t('confirmations.keepResumeCancelLabel')}
        confirmDisabled={deletingResumeId !== null}
        cancelDisabled={deletingResumeId !== null}
        closeOnConfirm={false}
        onConfirm={confirmDeleteTailoredResume}
        variant="danger"
      />

      <ConfirmDialog
        open={actionError !== null}
        onOpenChange={(open) => !open && setActionError(null)}
        title={t('common.error')}
        description={actionError ?? ''}
        confirmLabel={t('common.ok')}
        onConfirm={() => setActionError(null)}
        variant="danger"
        showCancelButton={false}
      />
    </SwissGrid>
  );
}
