'use client';

import React, { useEffect, useMemo, useState, useRef, useLayoutEffect } from 'react';
import { useRouter, useParams } from 'next/navigation';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { PageFrame } from '@/components/ui/page-frame';
import { PageHeader } from '@/components/ui/page-header';
import { StatusIndicator } from '@/components/ui/status-indicator';
import { toast } from '@/components/ui/toaster';
import { DefaultBadge } from '@/components/common/default-badge';
import Resume, { type ResumeData } from '@/components/dashboard/resume-component';
import { PaginatedPreview } from '@/components/preview';
import { AtsScorePanel } from '@/components/builder/ats-score-panel';
import {
  fetchResume,
  downloadResumePdf,
  getResumePdfUrl,
  deleteResume,
  retryProcessing,
  renameResume,
  setDefaultMasterResume,
  duplicateResume,
  fetchJobDescription,
  type ResumeJobDescription,
} from '@/lib/api/resume';
import { useStatusCache } from '@/lib/context/status-cache';
import {
  NotePencil,
  DownloadSimple,
  SpinnerGap,
  PencilSimple,
  Chats,
  Copy,
  ChartBar,
  ArrowsLeftRight,
} from '@phosphor-icons/react';
import { EnrichmentModal } from '@/components/enrichment/enrichment-modal';
import { AgentPromptDialog } from '@/components/agent/agent-prompt-dialog';
import { useTranslations } from '@/lib/i18n';
import { withLocalizedDefaultSections } from '@/lib/utils/section-helpers';
import { isSameResumeData } from '@/lib/utils/resume-draft-storage';
import { useAgentRefresh } from '@/hooks/use-agent-refresh';
import { useLanguage } from '@/lib/context/language-context';
import { downloadBlobAsFile, openUrlInNewTab, sanitizeFilename } from '@/lib/utils/download';
import { useOperationOwner } from '@/hooks/use-operation-owner';
import { DEFAULT_TEMPLATE_SETTINGS, type TemplateSettings } from '@/lib/types/template-settings';

type ProcessingStatus = 'pending' | 'processing' | 'ready' | 'failed';

function resumeWords(value: unknown): Map<string, number> {
  const counts = new Map<string, number>();
  const text = JSON.stringify(value ?? '');
  for (const match of text.matchAll(/[\p{L}\p{N}+#.\/-]{2,}/gu)) {
    const word = match[0].toLocaleLowerCase();
    counts.set(word, (counts.get(word) ?? 0) + 1);
  }
  return counts;
}

function highlightWords(
  root: HTMLElement,
  wordCounts: Map<string, number>,
  className: string
): void {
  if (wordCounts.size === 0) return;
  const remaining = new Map(wordCounts);
  for (const mark of root.querySelectorAll('mark[data-change-highlight]')) {
    for (const match of (mark.textContent ?? '').matchAll(/[\p{L}\p{N}+#.\/-]{2,}/gu)) {
      const word = match[0].toLocaleLowerCase();
      const count = remaining.get(word) ?? 0;
      if (count > 0) remaining.set(word, count - 1);
    }
  }

  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes: Text[] = [];
  while (walker.nextNode()) {
    const node = walker.currentNode as Text;
    if (node.parentElement?.closest('mark, script, style, [aria-hidden="true"]')) continue;
    nodes.push(node);
  }

  for (const node of nodes) {
    const text = node.textContent ?? '';
    const expression = /[\p{L}\p{N}+#.\/-]{2,}/gu;
    let lastIndex = 0;
    let match: RegExpExecArray | null;
    const fragment = document.createDocumentFragment();
    let changed = false;
    while ((match = expression.exec(text))) {
      const word = match[0].toLocaleLowerCase();
      const count = remaining.get(word) ?? 0;
      if (count <= 0) continue;
      if (match.index > lastIndex) fragment.append(text.slice(lastIndex, match.index));
      const mark = document.createElement('mark');
      mark.className = className;
      mark.dataset.changeHighlight = 'true';
      mark.textContent = match[0];
      fragment.append(mark);
      remaining.set(word, count - 1);
      lastIndex = match.index + match[0].length;
      changed = true;
    }
    if (!changed) continue;
    if (lastIndex < text.length) fragment.append(text.slice(lastIndex));
    node.replaceWith(fragment);
  }
}

export default function ResumeViewerPage() {
  const { t } = useTranslations();
  const translationsRef = useRef(t);
  useLayoutEffect(() => {
    translationsRef.current = t;
  }, [t]);
  const { uiLanguage } = useLanguage();
  const params = useParams();
  const router = useRouter();
  const {
    status: systemStatus,
    incrementResumes,
    decrementResumes,
    setHasMasterResume,
  } = useStatusCache();
  // Agent mode: Enhance shows a prompt for the user's coding agent instead.
  const agentMode = Boolean(systemStatus?.agent_mode);
  const [resumeData, setResumeData] = useState<ResumeData | null>(null);
  const [originalResumeData, setOriginalResumeData] = useState<ResumeData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [processingStatus, setProcessingStatus] = useState<ProcessingStatus | null>(null);
  const [isMasterResume, setIsMasterResume] = useState(false);
  const [isDefaultMaster, setIsDefaultMaster] = useState(false);
  const [isSettingDefault, setIsSettingDefault] = useState(false);
  const [isDuplicating, setIsDuplicating] = useState(false);
  const [duplicateError, setDuplicateError] = useState<string | null>(null);
  const [showSetDefaultSuccessDialog, setShowSetDefaultSuccessDialog] = useState(false);
  const [showDeleteDialog, setShowDeleteDialog] = useState(false);
  const [showDeleteSuccessDialog, setShowDeleteSuccessDialog] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [renameError, setRenameError] = useState<string | null>(null);
  const [setDefaultError, setSetDefaultError] = useState<string | null>(null);
  const [showEnrichmentModal, setShowEnrichmentModal] = useState(false);
  const [isRetrying, setIsRetrying] = useState(false);
  const [isDownloading, setIsDownloading] = useState(false);
  const [resumeTitle, setResumeTitle] = useState<string | null>(null);
  const renameBusyRef = useRef(false);
  // Bumped when a rename starts and ends: an agent check that overlapped one
  // must not put the old title back.
  const titleWritesRef = useRef(0);
  const [isEditingTitle, setIsEditingTitle] = useState(false);
  const [editingTitleValue, setEditingTitleValue] = useState('');
  const [isTailoredResume, setIsTailoredResume] = useState(false);
  const [jobContext, setJobContext] = useState<ResumeJobDescription | null>(null);
  const [showAtsScore, setShowAtsScore] = useState(false);
  const [showChanges, setShowChanges] = useState(false);
  const changesPreviewRef = useRef<HTMLDivElement>(null);
  const originalChangesPreviewRef = useRef<HTMLDivElement>(null);
  // The resume's own formatting (saved in the builder), so this page and its PDF
  // match the builder. A resume never formatted shows the defaults.
  const [templateSettings, setTemplateSettings] =
    useState<TemplateSettings>(DEFAULT_TEMPLATE_SETTINGS);

  const resumeId = params?.id as string;
  const {
    begin: beginResumeLoad,
    isCurrent: isCurrentResumeLoad,
    invalidate: invalidateResumeLoad,
  } = useOperationOwner(resumeId);
  const { begin: beginRetry, isCurrent: isCurrentRetry } = useOperationOwner(resumeId);
  const { begin: beginRename, isCurrent: isCurrentRename } = useOperationOwner(resumeId);
  const { begin: beginDownload, isCurrent: isCurrentDownload } = useOperationOwner(resumeId);
  const { begin: beginDelete, isCurrent: isCurrentDelete } = useOperationOwner(resumeId);
  const { begin: beginSetDefault, isCurrent: isCurrentSetDefault } = useOperationOwner(resumeId);
  const { begin: beginDuplicate, isCurrent: isCurrentDuplicate } = useOperationOwner(resumeId);

  const localizedResumeData = useMemo(() => {
    if (!resumeData) return null;
    return withLocalizedDefaultSections(resumeData, t);
  }, [resumeData, t]);
  const localizedOriginalResumeData = useMemo(() => {
    if (!originalResumeData) return null;
    return withLocalizedDefaultSections(originalResumeData, t);
  }, [originalResumeData, t]);
  const addedWords = useMemo(() => {
    if (!originalResumeData || !resumeData) return new Map<string, number>();
    const before = resumeWords(originalResumeData);
    const after = resumeWords(resumeData);
    return new Map(
      [...after]
        .filter(([word, count]) => count > (before.get(word) ?? 0))
        .map(([word, count]) => [word, count - (before.get(word) ?? 0)] as const)
    );
  }, [originalResumeData, resumeData]);
  const removedWords = useMemo(() => {
    if (!originalResumeData || !resumeData) return new Map<string, number>();
    const before = resumeWords(originalResumeData);
    const after = resumeWords(resumeData);
    return new Map(
      [...before]
        .filter(([word, count]) => count > (after.get(word) ?? 0))
        .map(([word, count]) => [word, count - (after.get(word) ?? 0)] as const)
    );
  }, [originalResumeData, resumeData]);

  useEffect(() => {
    if (
      !showChanges ||
      !changesPreviewRef.current ||
      !originalChangesPreviewRef.current ||
      (addedWords.size === 0 && removedWords.size === 0)
    )
      return;
    const tailoredRoot = changesPreviewRef.current;
    const originalRoot = originalChangesPreviewRef.current;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const highlight = () => {
      highlightWords(
        tailoredRoot,
        addedWords,
        'bg-[#ffe45c] px-0.5 text-black underline decoration-black decoration-1 underline-offset-2'
      );
      highlightWords(
        originalRoot,
        removedWords,
        'bg-[#ffb4a9] px-0.5 text-black underline decoration-black decoration-1 underline-offset-2'
      );
    };
    const observer = new MutationObserver(() => {
      if (timer) clearTimeout(timer);
      timer = setTimeout(highlight, 80);
    });
    observer.observe(tailoredRoot, { childList: true, subtree: true });
    observer.observe(originalRoot, { childList: true, subtree: true });
    timer = setTimeout(highlight, 250);
    return () => {
      observer.disconnect();
      if (timer) clearTimeout(timer);
    };
  }, [showChanges, addedWords, removedWords]);

  useEffect(() => {
    if (!resumeId) return;
    setShowEnrichmentModal(false);
    setIsRetrying(false);
    setIsDownloading(false);
    renameBusyRef.current = false;
    setIsEditingTitle(false);
    setEditingTitleValue('');
    setRenameError(null);
    setDownloadError(null);
    setDeleteError(null);
    setShowDeleteDialog(false);
    setShowDeleteSuccessDialog(false);
    setShowSetDefaultSuccessDialog(false);
    setIsSettingDefault(false);
    setSetDefaultError(null);
    setIsDuplicating(false);
    setDuplicateError(null);
    setIsMasterResume(false);
    setIsDefaultMaster(false);
    setJobContext(null);
    setShowAtsScore(false);
    setShowChanges(false);
    setOriginalResumeData(null);
    const token = beginResumeLoad();
    if (token === null) return;

    const loadResume = async () => {
      try {
        setLoading(true);
        setError(null);
        const data = await fetchResume(resumeId);
        if (!isCurrentResumeLoad(token)) return;

        // Get processing status
        const status = (data.raw_resume?.processing_status || 'pending') as ProcessingStatus;
        setProcessingStatus(status);

        // Capture title for editable display (always set to clear stale state)
        setResumeTitle(data.title ?? null);
        setIsTailoredResume(Boolean(data.parent_id));
        if (data.parent_id) {
          void fetchJobDescription(resumeId)
            .then((job) => {
              if (isCurrentResumeLoad(token)) setJobContext(job);
            })
            .catch((err: unknown) => {
              console.warn('Could not load tailored resume job context:', err);
            });
        }
        setIsMasterResume(Boolean(data.is_master));
        setIsDefaultMaster(Boolean(data.is_default_master));
        setTemplateSettings({
          ...DEFAULT_TEMPLATE_SETTINGS,
          ...data.template_settings,
          backgroundTheme: 'plain',
          margins: { ...DEFAULT_TEMPLATE_SETTINGS.margins, ...data.template_settings?.margins },
          spacing: { ...DEFAULT_TEMPLATE_SETTINGS.spacing, ...data.template_settings?.spacing },
          fontSize: { ...DEFAULT_TEMPLATE_SETTINGS.fontSize, ...data.template_settings?.fontSize },
          photo: data.template_settings?.photo ?? null,
          gdprConsent: data.template_settings?.gdprConsent ?? 'current',
        });

        // Prioritize processed_resume if available (structured JSON)
        if (data.processed_resume) {
          setResumeData(data.processed_resume as ResumeData);
          setError(null);
        } else if (status === 'failed') {
          setError(translationsRef.current('resumeViewer.errors.processingFailed'));
        } else if (status === 'processing') {
          setError(translationsRef.current('resumeViewer.errors.stillProcessing'));
        } else if (data.raw_resume?.content) {
          // Try to parse raw_resume content as JSON (for tailored resumes stored as JSON)
          try {
            const parsed = JSON.parse(data.raw_resume.content);
            setResumeData(parsed as ResumeData);
          } catch {
            setError(translationsRef.current('resumeViewer.errors.notProcessedYet'));
          }
        } else {
          setError(translationsRef.current('resumeViewer.errors.noDataAvailable'));
        }
        if (data.parent_id) {
          try {
            const parent = await fetchResume(data.parent_id);
            if (!isCurrentResumeLoad(token)) return;
            if (parent.processed_resume) {
              setOriginalResumeData(parent.processed_resume as ResumeData);
            } else if (parent.raw_resume?.content) {
              try {
                setOriginalResumeData(JSON.parse(parent.raw_resume.content) as ResumeData);
              } catch {
                setOriginalResumeData(null);
              }
            }
          } catch (parentError) {
            console.warn('Could not load original resume for comparison:', parentError);
          }
        }
      } catch (err) {
        if (!isCurrentResumeLoad(token)) return;
        console.error('Failed to load resume:', err);
        setError(translationsRef.current('resumeViewer.errors.failedToLoad'));
      } finally {
        if (isCurrentResumeLoad(token)) setLoading(false);
      }
    };

    void loadResume();
  }, [resumeId, beginResumeLoad, isCurrentResumeLoad]);

  // Agent mode: show what the user's coding agent saves (e.g. after Enhance)
  // without a reload. The title is left alone while the user renames it.
  const viewedIdRef = useRef(resumeId);
  useEffect(() => {
    viewedIdRef.current = resumeId;
  });
  useAgentRefresh(agentMode && !loading && Boolean(resumeData), async () => {
    const id = resumeId;
    if (!id) return;
    const titleWrites = titleWritesRef.current;
    try {
      const data = await fetchResume(id);
      if (viewedIdRef.current !== id || !data.processed_resume) return;
      const latest = data.processed_resume as ResumeData;
      setResumeData((current) => (current && isSameResumeData(current, latest) ? current : latest));
      const renamedMeanwhile = titleWritesRef.current !== titleWrites || renameBusyRef.current;
      if (!isEditingTitle && !renamedMeanwhile) setResumeTitle(data.title ?? null);
    } catch (err) {
      console.warn('Could not check for agent changes:', err);
    }
  });

  const handleRetryProcessing = async () => {
    if (!resumeId) return;
    const token = beginRetry();
    if (token === null) return;
    setIsRetrying(true);
    try {
      const result = await retryProcessing(resumeId);
      if (!isCurrentRetry(token)) return;
      setProcessingStatus(result.processing_status);
      if (result.processing_status === 'ready') {
        // Reload the page to show the processed resume
        window.location.reload();
      } else {
        setError(
          t(
            result.processing_status === 'failed'
              ? 'resumeViewer.errors.processingFailed'
              : 'resumeViewer.errors.stillProcessing'
          )
        );
      }
    } catch (err) {
      if (err instanceof Error && err.message.includes('status 404')) {
        if (localStorage.getItem('master_resume_id') === resumeId) {
          localStorage.removeItem('master_resume_id');
          setHasMasterResume(false);
        }
        if (!isCurrentRetry(token)) return;
        setProcessingStatus(null);
        setError(t('common.resumeDeleted'));
      } else {
        if (!isCurrentRetry(token)) return;
        console.error('Retry processing failed:', err);
        setError(t('resumeViewer.errors.processingFailed'));
      }
    } finally {
      if (isCurrentRetry(token)) setIsRetrying(false);
    }
  };

  const handleSetDefault = async () => {
    const token = beginSetDefault();
    if (token === null) return;
    setIsSettingDefault(true);
    setSetDefaultError(null);
    try {
      await setDefaultMasterResume(resumeId);
      try {
        localStorage.setItem('master_resume_id', resumeId);
      } catch {
        // The server commit is authoritative; a blocked browser cache must not
        // report a completed default change as failed.
      }
      if (!isCurrentSetDefault(token)) return;
      setIsDefaultMaster(true);
      setShowSetDefaultSuccessDialog(true);
    } catch (err) {
      if (!isCurrentSetDefault(token)) return;
      console.error('Failed to set default master resume:', err);
      setSetDefaultError(t('resumeViewer.setDefaultError'));
    } finally {
      if (isCurrentSetDefault(token)) setIsSettingDefault(false);
    }
  };

  const handleDuplicate = async () => {
    const token = beginDuplicate();
    if (token === null) return;
    setIsDuplicating(true);
    setDuplicateError(null);
    try {
      const copy = await duplicateResume(resumeId);
      // The copy exists on the server even if the user has navigated away, so the
      // cached counter is bumped regardless of the operation still being current.
      incrementResumes();
      if (!isCurrentDuplicate(token)) return;
      // Stay disabled through the navigation so a second click cannot make another copy.
      router.push(`/resumes/${copy.resume_id}`);
    } catch (err) {
      if (!isCurrentDuplicate(token)) return;
      console.error('Failed to duplicate resume:', err);
      // A 409 (master limit, not ready) carries a message written for the user.
      const isConflict = (err as { status?: number } | null)?.status === 409;
      setDuplicateError(
        isConflict && err instanceof Error ? err.message : t('resumeViewer.duplicateError')
      );
      setIsDuplicating(false);
    }
  };

  const handleEdit = () => {
    router.push(`/builder?id=${resumeId}`);
  };

  const handleInterviewPrep = () => {
    router.push(`/builder?id=${resumeId}&tab=interview-prep`);
  };

  const handleTitleSave = async () => {
    if (renameBusyRef.current) return;
    const trimmed = editingTitleValue.trim();
    if (!trimmed || trimmed === resumeTitle) {
      setIsEditingTitle(false);
      return;
    }
    const token = beginRename();
    if (token === null) return;
    renameBusyRef.current = true;
    titleWritesRef.current += 1;
    setIsEditingTitle(false);
    try {
      setRenameError(null);
      await renameResume(resumeId, trimmed);
      if (!isCurrentRename(token)) return;
      setResumeTitle(trimmed);
      setIsEditingTitle(false);
    } catch (err) {
      if (!isCurrentRename(token)) return;
      console.error('Failed to rename resume:', err);
      setRenameError(t('resumeViewer.errors.failedToRename'));
    } finally {
      titleWritesRef.current += 1;
      if (isCurrentRename(token)) renameBusyRef.current = false;
    }
  };

  const handleTitleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') {
      void handleTitleSave();
    } else if (e.key === 'Escape') {
      setIsEditingTitle(false);
    }
  };

  // Reload resume data after enrichment
  const reloadResumeData = async (): Promise<boolean> => {
    const token = beginResumeLoad();
    if (token === null) return false;
    try {
      const data = await fetchResume(resumeId);
      if (!isCurrentResumeLoad(token)) return false;
      if (!data.processed_resume) throw new Error('Refreshed resume has no processed data');
      setResumeData(data.processed_resume as ResumeData);
      setError(null);
      return true;
    } catch (err) {
      if (!isCurrentResumeLoad(token)) return false;
      console.error('Failed to reload resume:', err);
      throw err;
    }
  };

  const handleEnrichmentComplete = async (): Promise<boolean> => {
    const refreshed = await reloadResumeData();
    if (refreshed) setShowEnrichmentModal(false);
    return refreshed;
  };

  const handleEnrichmentClose = () => {
    invalidateResumeLoad();
    setShowEnrichmentModal(false);
  };

  const handleDownload = async () => {
    const token = beginDownload();
    if (token === null) return;
    setIsDownloading(true);
    try {
      setDownloadError(null);
      if (templateSettings.photo) toast.warning(t('builder.alerts.photoReview'));
      const blob = await downloadResumePdf(resumeId, templateSettings, uiLanguage);
      const filename = sanitizeFilename(resumeTitle, resumeId, 'resume');
      downloadBlobAsFile(blob, filename);
      if (!isCurrentDownload(token)) return;
      toast.success(t('builder.alerts.downloadSuccess'));
    } catch (err) {
      if (!isCurrentDownload(token)) return;
      console.error('Failed to download resume:', err);
      if (err instanceof TypeError && err.message.includes('Failed to fetch')) {
        const fallbackUrl = getResumePdfUrl(resumeId, templateSettings, uiLanguage);
        const didOpen = openUrlInNewTab(fallbackUrl);
        if (!didOpen) {
          setDownloadError(t('common.popupBlocked', { url: fallbackUrl }));
        }
        return;
      }
      setDownloadError(
        err instanceof Error && err.message.includes('malformed profile link')
          ? err.message
          : t('resumeViewer.errors.failedToDownload')
      );
    } finally {
      if (isCurrentDownload(token)) setIsDownloading(false);
    }
  };

  const handleDeleteResume = async () => {
    const token = beginDelete();
    if (token === null) return;
    try {
      setDeleteError(null);
      await deleteResume(resumeId);
      // Update cached counters
      decrementResumes();
      if (localStorage.getItem('master_resume_id') === resumeId) {
        localStorage.removeItem('master_resume_id');
        setHasMasterResume(false);
      }
      if (!isCurrentDelete(token)) return;
      setShowDeleteDialog(false);
      setShowDeleteSuccessDialog(true);
    } catch (err) {
      if (!isCurrentDelete(token)) return;
      console.error('Failed to delete resume:', err);
      setDeleteError(t('resumeViewer.errors.failedToDelete'));
      setShowDeleteDialog(false);
    }
  };

  const handleDeleteSuccessConfirm = () => {
    setShowDeleteSuccessDialog(false);
    router.push('/dashboard');
  };

  // Delete-related dialogs, shared by the failed-processing error branch and the
  // main viewer branch so the "Delete & Start Over" recovery action works in the
  // error state. Previously these lived only in the main branch, so on the error
  // path the confirm dialog never mounted and the delete request was never sent.
  // (The loading branch omits them — it has no delete affordance.)
  const deleteDialogs = (
    <>
      <ConfirmDialog
        open={showDeleteDialog}
        onOpenChange={setShowDeleteDialog}
        title={
          isMasterResume ? t('confirmations.deleteMasterResumeTitle') : t('dashboard.deleteResume')
        }
        description={
          isMasterResume
            ? t('confirmations.deleteMasterResumeDescription')
            : t('confirmations.deleteResumeFromSystemDescription')
        }
        confirmLabel={t('confirmations.deleteResumeConfirmLabel')}
        cancelLabel={t('confirmations.keepResumeCancelLabel')}
        onConfirm={handleDeleteResume}
        variant="danger"
      />

      <ConfirmDialog
        open={showDeleteSuccessDialog}
        onOpenChange={setShowDeleteSuccessDialog}
        title={t('resumeViewer.deletedTitle')}
        description={
          isMasterResume
            ? t('resumeViewer.deletedDescriptionMaster')
            : t('resumeViewer.deletedDescriptionRegular')
        }
        confirmLabel={t('resumeViewer.returnToDashboard')}
        onConfirm={handleDeleteSuccessConfirm}
        variant="success"
        showCancelButton={false}
      />

      {deleteError && (
        <ConfirmDialog
          open={!!deleteError}
          onOpenChange={() => setDeleteError(null)}
          title={t('resumeViewer.deleteFailedTitle')}
          description={deleteError}
          confirmLabel={t('common.retry')}
          cancelLabel={t('common.cancel')}
          onConfirm={handleDeleteResume}
          onCancel={() => setDeleteError(null)}
          variant="danger"
        />
      )}
    </>
  );

  if (loading) {
    return (
      <PageFrame>
        <div className="flex items-center gap-3 p-8 md:p-12">
          <SpinnerGap aria-hidden="true" className="size-6 animate-spin text-primary" />
          <StatusIndicator tone="active">{t('resumeViewer.loading')}</StatusIndicator>
        </div>
      </PageFrame>
    );
  }

  if (error || !resumeData) {
    const isProcessing = processingStatus === 'processing';
    const isFailed = processingStatus === 'failed';

    return (
      <>
        <PageFrame>
          <div className="flex max-w-2xl flex-col gap-6 p-8 md:p-12">
            <Alert tone={isProcessing ? 'info' : isFailed ? 'warning' : 'error'}>
              {error || t('resumeViewer.resumeNotFound')}
            </Alert>
            <div className="flex flex-wrap gap-3">
              {isFailed && (
                <>
                  <Button type="button" onClick={handleRetryProcessing} disabled={isRetrying}>
                    {isRetrying ? (
                      <>
                        <SpinnerGap aria-hidden="true" className="animate-spin" />
                        {t('common.processing')}
                      </>
                    ) : (
                      t('resumeViewer.retryProcessing')
                    )}
                  </Button>
                  <Button
                    type="button"
                    variant="outline-destructive"
                    onClick={() => setShowDeleteDialog(true)}
                  >
                    {t('resumeViewer.deleteAndStartOver')}
                  </Button>
                </>
              )}
              <Button type="button" variant="outline" onClick={() => router.push('/dashboard')}>
                {t('resumeViewer.returnToDashboard')}
              </Button>
            </div>
          </div>
        </PageFrame>
        {deleteDialogs}
      </>
    );
  }

  return (
    <PageFrame>
      <PageHeader className="no-print">
        <PageHeader.Back href="/dashboard">{t('nav.backToDashboard')}</PageHeader.Back>

        {/* Editable title (the track name for a master) */}
        <div className="flex flex-col gap-6 md:flex-row md:items-start md:justify-between">
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-4">
            {isEditingTitle ? (
              <Input
                type="text"
                aria-label={t('resumeViewer.renameTitle')}
                value={editingTitleValue}
                onChange={(e) => setEditingTitleValue(e.target.value)}
                onBlur={handleTitleSave}
                onKeyDown={handleTitleKeyDown}
                autoFocus
                maxLength={80}
                placeholder={t('resumeViewer.titlePlaceholder')}
                className="h-12 max-w-xl font-serif text-2xl font-bold"
              />
            ) : (
              <>
                <PageHeader.Title className={resumeTitle ? undefined : 'text-steel'}>
                  {resumeTitle || t('resumeViewer.titlePlaceholder')}
                </PageHeader.Title>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  aria-label={t('resumeViewer.renameTitle')}
                  className="text-steel hover:text-ink"
                  onClick={() => {
                    setEditingTitleValue(resumeTitle || '');
                    setIsEditingTitle(true);
                  }}
                >
                  <PencilSimple aria-hidden="true" />
                </Button>
              </>
            )}
            {isDefaultMaster && <DefaultBadge>{t('resumeViewer.defaultBadge')}</DefaultBadge>}
            {isMasterResume && !isDefaultMaster && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={handleSetDefault}
                disabled={isSettingDefault}
              >
                {t('resumeViewer.setDefault')}
              </Button>
            )}
          </div>
          {isTailoredResume &&
            jobContext &&
            (jobContext.role || jobContext.company || jobContext.source_url) &&
            (jobContext.source_url ? (
              <a
                href={jobContext.source_url}
                target="_blank"
                rel="noopener noreferrer"
                className="block max-w-full border-l-2 border-primary pl-4 text-ink underline decoration-primary underline-offset-4 hover:text-primary md:w-72 md:shrink-0 md:text-right"
              >
                <span className="block font-mono text-xs font-bold uppercase tracking-wide text-steel">
                  {t('resumeViewer.tailoredFor')}
                </span>
                {jobContext.role && (
                  <span className="mt-1 block font-serif text-lg font-bold leading-tight">
                    {jobContext.role}
                  </span>
                )}
                {jobContext.company && (
                  <span className="mt-1 block font-mono text-xs text-steel">
                    {jobContext.company}
                  </span>
                )}
                {!jobContext.role && !jobContext.company && (
                  <span className="mt-1 block font-mono text-xs font-bold uppercase">
                    {t('resumeViewer.openJobOffer')}
                  </span>
                )}
              </a>
            ) : (
              <div className="max-w-full border-l-2 border-primary pl-4 md:w-72 md:shrink-0 md:text-right">
                <p className="font-mono text-xs font-bold uppercase tracking-wide text-steel">
                  {t('resumeViewer.tailoredFor')}
                </p>
                {jobContext.role && (
                  <p className="mt-1 font-serif text-lg font-bold leading-tight text-ink">
                    {jobContext.role}
                  </p>
                )}
                {jobContext.company && (
                  <p className="mt-1 font-mono text-xs text-steel">{jobContext.company}</p>
                )}
              </div>
            ))}
        </div>

        <PageHeader.Actions>
          {isMasterResume && (
            <Button type="button" onClick={() => setShowEnrichmentModal(true)}>
              {t('resumeViewer.enhanceResume')}
            </Button>
          )}
          <Button type="button" variant="outline" onClick={handleEdit}>
            <NotePencil aria-hidden="true" />
            {t('dashboard.editResume')}
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={handleDuplicate}
            disabled={isDuplicating}
          >
            <Copy aria-hidden="true" />
            {t('resumeViewer.duplicate')}
          </Button>
          {isTailoredResume && (
            <Button type="button" variant="outline" onClick={handleInterviewPrep}>
              <Chats aria-hidden="true" />
              {t('interviewPrep.title')}
            </Button>
          )}
          {isTailoredResume && (
            <Button
              type="button"
              variant={showAtsScore ? 'default' : 'outline'}
              aria-expanded={showAtsScore}
              aria-controls="resume-ats-score"
              onClick={() => setShowAtsScore((visible) => !visible)}
            >
              <ChartBar aria-hidden="true" />
              {t('tailor.atsScore.title')}
            </Button>
          )}
          <Button type="button" variant="outline" onClick={handleDownload} disabled={isDownloading}>
            <DownloadSimple aria-hidden="true" />
            {isDownloading ? t('common.generating') : t('resumeViewer.downloadResume')}
          </Button>
        </PageHeader.Actions>
      </PageHeader>

      {isTailoredResume && originalResumeData && (
        <div className="no-print flex justify-center border-b border-line px-6 py-4">
          <Button type="button" variant="outline" onClick={() => setShowChanges(true)}>
            <ArrowsLeftRight aria-hidden="true" />
            {t('resumeViewer.showChanges')}
          </Button>
        </div>
      )}

      <div className="px-8 py-6 md:px-12 md:py-8">
        {showAtsScore && isTailoredResume && (
          <section id="resume-ats-score" aria-label={t('tailor.atsScore.title')} className="mb-6">
            <AtsScorePanel
              resumeId={resumeId}
              hasUnsavedChanges={false}
              hasJobKeywords={Boolean(jobContext?.keywords?.length)}
              template={templateSettings.template}
            />
          </section>
        )}

        {/* Resume Viewer */}
        <div className="flex justify-center pb-4">
          <div className="no-print w-full max-w-[250mm] border border-line">
            <PaginatedPreview
              resumeData={localizedResumeData || resumeData}
              settings={templateSettings}
            />
          </div>
          {/* Browser printing shows only .resume-print (globals.css), so print this copy
              instead of the paginated preview and its controls. */}
          <div className="resume-print hidden print:block">
            <Resume
              resumeData={localizedResumeData || resumeData}
              template={templateSettings.template}
              settings={templateSettings}
              additionalSectionLabels={{
                technicalSkills: t('resume.additionalLabels.technicalSkills'),
                softSkills: t('resume.additional.softSkills'),
                languages: t('resume.additionalLabels.languages'),
                certifications: t('resume.additionalLabels.certifications'),
                awards: t('resume.additionalLabels.awards'),
              }}
              sectionHeadings={{
                summary: t('resume.sections.summary'),
                experience: t('resume.sections.experience'),
                education: t('resume.sections.education'),
                projects: t('resume.sections.projects'),
                certifications: t('resume.sections.certifications'),
                skills: t('resume.sections.skillsOnly'),
                languages: t('resume.sections.languages'),
                awards: t('resume.sections.awards'),
                links: t('resume.sections.links'),
                earlierExperience: t('resume.sections.earlierExperience'),
              }}
              fallbackLabels={{ name: t('resume.defaults.name') }}
            />
          </div>
        </div>

        <div className="flex justify-end pt-4 no-print">
          <Button type="button" variant="destructive" onClick={() => setShowDeleteDialog(true)}>
            {isMasterResume
              ? t('confirmations.deleteMasterResumeTitle')
              : t('dashboard.deleteResume')}
          </Button>
        </div>
      </div>

      {deleteDialogs}

      <ConfirmDialog
        open={downloadError !== null}
        onOpenChange={(open) => !open && setDownloadError(null)}
        title={t('resumeViewer.downloadFailedTitle')}
        description={downloadError ?? ''}
        confirmLabel={t('common.retry')}
        cancelLabel={t('common.cancel')}
        onConfirm={handleDownload}
        onCancel={() => setDownloadError(null)}
        variant="danger"
      />

      <ConfirmDialog
        open={renameError !== null}
        onOpenChange={(open) => !open && setRenameError(null)}
        title={t('resumeViewer.renameFailedTitle')}
        description={renameError ?? ''}
        confirmLabel={t('common.retry')}
        cancelLabel={t('common.cancel')}
        onConfirm={handleTitleSave}
        onCancel={() => setRenameError(null)}
        variant="danger"
      />

      <ConfirmDialog
        open={setDefaultError !== null}
        onOpenChange={(open) => !open && setSetDefaultError(null)}
        title={t('common.error')}
        description={setDefaultError ?? ''}
        confirmLabel={t('common.retry')}
        cancelLabel={t('common.cancel')}
        onConfirm={handleSetDefault}
        onCancel={() => setSetDefaultError(null)}
        variant="danger"
      />

      <ConfirmDialog
        open={duplicateError !== null}
        onOpenChange={(open) => !open && setDuplicateError(null)}
        title={t('common.error')}
        description={duplicateError ?? ''}
        confirmLabel={t('common.ok')}
        onConfirm={() => setDuplicateError(null)}
        variant="danger"
        showCancelButton={false}
      />

      <ConfirmDialog
        open={showSetDefaultSuccessDialog}
        onOpenChange={setShowSetDefaultSuccessDialog}
        title={t('common.success')}
        description={t('resumeViewer.setDefaultSuccess')}
        confirmLabel={t('common.ok')}
        onConfirm={() => setShowSetDefaultSuccessDialog(false)}
        variant="success"
        showCancelButton={false}
      />

      {/* Enrichment Modal - Only for master resume */}
      {isMasterResume && agentMode && (
        <AgentPromptDialog
          task={showEnrichmentModal ? 'enhance' : null}
          resumeId={resumeId}
          onClose={() => setShowEnrichmentModal(false)}
        />
      )}
      {isMasterResume && !agentMode && (
        <EnrichmentModal
          resumeId={resumeId}
          isOpen={showEnrichmentModal}
          onClose={handleEnrichmentClose}
          onComplete={handleEnrichmentComplete}
        />
      )}
      <Dialog open={showChanges} onOpenChange={setShowChanges}>
        <DialogContent size="xl" className="h-[88vh] w-[96vw] max-w-none">
          <DialogHeader>
            <DialogTitle>{t('resumeViewer.showChanges')}</DialogTitle>
            <DialogDescription>{t('resumeViewer.changesDescription')}</DialogDescription>
          </DialogHeader>
          <DialogBody className="overflow-hidden p-3 md:p-4">
            <div className="grid h-full min-h-0 grid-cols-1 grid-rows-2 gap-4 md:grid-cols-2 md:grid-rows-1">
              <section
                className="flex min-h-0 flex-col gap-2"
                aria-label={t('resumeViewer.originalResume')}
              >
                <h3 className="font-mono text-xs font-bold uppercase tracking-wide text-steel">
                  {t('resumeViewer.originalResume')}
                </h3>
                <div
                  ref={originalChangesPreviewRef}
                  className="min-h-0 flex-1 overflow-hidden border border-line"
                >
                  <PaginatedPreview
                    resumeData={localizedOriginalResumeData || originalResumeData!}
                    settings={templateSettings}
                    showControls={false}
                  />
                </div>
              </section>
              <section
                className="flex min-h-0 flex-col gap-2"
                aria-label={t('resumeViewer.tailoredResume')}
              >
                <h3 className="font-mono text-xs font-bold uppercase tracking-wide text-steel">
                  {t('resumeViewer.tailoredResume')}
                </h3>
                <div
                  ref={changesPreviewRef}
                  className="min-h-0 flex-1 overflow-hidden border border-line"
                >
                  <PaginatedPreview
                    resumeData={localizedResumeData || resumeData}
                    settings={templateSettings}
                    showControls={false}
                  />
                </div>
              </section>
            </div>
            <p className="mt-3 flex flex-wrap gap-x-4 gap-y-2 font-mono text-xs text-steel">
              <span className="bg-[#ffe45c] px-1 text-black underline decoration-black decoration-1 underline-offset-2">
                {t('resumeViewer.changeHighlightLegend')}
              </span>
              <span className="bg-[#ffb4a9] px-1 text-black underline decoration-black decoration-1 underline-offset-2">
                {t('resumeViewer.removedChangeHighlightLegend')}
              </span>
            </p>
          </DialogBody>
        </DialogContent>
      </Dialog>
    </PageFrame>
  );
}
