'use client';

import { useEffect, useRef, useState } from 'react';
import { PencilSimpleLine, SpinnerGap } from '@phosphor-icons/react';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import type { ResumeData } from '@/components/dashboard/resume-component';
import { TailorProgress } from '@/components/tailor/tailor-progress';
import { WritingScoreCard } from '@/components/tailor/writing-score-card';
import { newProgressId, subscribeToProgress } from '@/lib/api/progress';
import {
  checkWriting,
  improveWriting,
  type WritingImproveResult,
  type WritingReport,
} from '@/lib/api/writing';
import { useOptionalStatusCache } from '@/lib/context/status-cache';
import { useTranslations } from '@/lib/i18n';
import { lineAt, locatePath } from '@/lib/utils/resume-paths';

const CHECK_DEBOUNCE_MS = 800;

interface WritingPanelProps {
  resumeData: ResumeData;
  jobKeywords?: string[] | null;
  /** Puts the accepted rewrite into the editor (it then saves like any edit). */
  onApply: (data: ResumeData) => void;
  /** In agent mode the agent rewrites: the button asks for a prompt instead. */
  agentMode: boolean;
  onAgentPrompt: () => void;
}

function writingFingerprintFor(resume: ResumeData, jobKeywords?: string[] | null): string {
  return JSON.stringify({
    summary: resume.summary ?? '',
    workExperience: (resume.workExperience ?? []).map((entry) => ({
      description: entry.description ?? [],
      descriptionStyles: entry.descriptionStyles ?? [],
    })),
    personalProjects: (resume.personalProjects ?? []).map((entry) => ({
      description: entry.description ?? [],
      descriptionStyles: entry.descriptionStyles ?? [],
    })),
    jobKeywords: jobKeywords ?? null,
  });
}

/** Writing score for the resume being edited, and the Improve writing action. */
export function WritingPanel({
  resumeData,
  jobKeywords,
  onApply,
  agentMode,
  onAgentPrompt,
}: WritingPanelProps) {
  const { t } = useTranslations();
  // Without an AI provider Improve writing is unavailable (unknown status: allow and report errors).
  const statusCache = useOptionalStatusCache();
  const canImprove = statusCache?.status ? Boolean(statusCache.status.llm_configured) : true;
  const [report, setReport] = useState<WritingReport | null>(null);
  const [checkFailed, setCheckFailed] = useState(false);
  const [improving, setImproving] = useState(false);
  const [stage, setStage] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [proposal, setProposal] = useState<WritingImproveResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  // The resume the proposal was made from; applying it over later edits would lose them.
  const requestedFrom = useRef<string | null>(null);
  const resumeDataRef = useRef(resumeData);
  const jobKeywordsRef = useRef(jobKeywords);
  const skipCheckForFingerprint = useRef<string | null>(null);
  const writingFingerprint = writingFingerprintFor(resumeData, jobKeywords);

  useEffect(() => {
    resumeDataRef.current = resumeData;
    jobKeywordsRef.current = jobKeywords;
  }, [resumeData, jobKeywords]);

  useEffect(() => {
    if (skipCheckForFingerprint.current === writingFingerprint) {
      skipCheckForFingerprint.current = null;
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(() => {
      checkWriting(resumeDataRef.current, {
        signal: controller.signal,
        jobKeywords: jobKeywordsRef.current,
      }).then(
        (next) => {
          if (controller.signal.aborted) return;
          setReport(next);
          setCheckFailed(false);
        },
        (err) => {
          if (controller.signal.aborted) return;
          console.error('Writing check failed:', err);
          setCheckFailed(true);
        }
      );
    }, CHECK_DEBOUNCE_MS);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [writingFingerprint]);

  useEffect(() => {
    if (!improving) return;
    setElapsed(0);
    const timer = setInterval(() => setElapsed((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, [improving]);

  const handleImprove = async () => {
    if (agentMode) {
      onAgentPrompt();
      return;
    }
    setImproving(true);
    setError(null);
    setProposal(null);
    setStage(null);
    requestedFrom.current = writingFingerprint;
    const progressId = newProgressId();
    const stop = subscribeToProgress(progressId, setStage);
    try {
      setProposal(await improveWriting(resumeData, progressId, jobKeywords));
    } catch (err) {
      console.error('Improve writing failed:', err);
      setError(t('builder.writing.error'));
    } finally {
      stop();
      setImproving(false);
    }
  };

  const handleApply = () => {
    if (!proposal) return;
    if (requestedFrom.current !== writingFingerprint) {
      setError(t('builder.writing.changedMeanwhile'));
      setProposal(null);
      return;
    }
    const improvedFingerprint = writingFingerprintFor(proposal.improved_data, jobKeywords);
    skipCheckForFingerprint.current =
      improvedFingerprint === writingFingerprint ? null : improvedFingerprint;
    setReport(proposal.writing);
    setCheckFailed(false);
    onApply(proposal.improved_data);
    setProposal(null);
  };

  const handleFixLongDash = (path: string) => {
    const currentLine = lineAt(resumeData, path);
    if (!currentLine) return;
    const fixedLine = currentLine.replace(/[—–]|-{2,3}/g, '-');
    if (fixedLine === currentLine) return;

    if (path === 'summary') {
      onApply({ ...resumeData, summary: fixedLine });
      return;
    }

    const match = /^(workExperience|personalProjects)\[(\d+)\]\.description\[(\d+)\]$/.exec(path);
    if (!match) return;

    const [, section, entryIndex, lineIndex] = match;
    const index = Number(entryIndex);
    const descriptionIndex = Number(lineIndex);
    if (section === 'workExperience') {
      const entries = [...(resumeData.workExperience ?? [])];
      const entry = entries[index];
      if (!entry?.description?.[descriptionIndex]) return;
      const description = [...entry.description];
      description[descriptionIndex] = fixedLine;
      entries[index] = { ...entry, description };
      onApply({ ...resumeData, workExperience: entries });
      return;
    }

    const projects = [...(resumeData.personalProjects ?? [])];
    const project = projects[index];
    if (!project?.description?.[descriptionIndex]) return;
    const description = [...project.description];
    description[descriptionIndex] = fixedLine;
    projects[index] = { ...project, description };
    onApply({ ...resumeData, personalProjects: projects });
  };

  const where = (path: string) => {
    const location = locatePath(resumeData, path);
    if (location.kind === 'summary') return t('tailor.forceKeywords.where.summary');
    if (location.kind === 'bullet')
      return t('tailor.forceKeywords.where.bullet', { entry: location.entry, line: location.line });
    return path;
  };

  return (
    <div className="space-y-4">
      <div className="border-2 border-line bg-white p-4">
        <h3 className="mb-2 font-mono text-sm font-bold uppercase">
          {t('builder.writing.aboutTitle')}
        </h3>
        <p className="text-sm leading-relaxed text-ink-soft">
          {t('builder.writing.aboutDescription')}
        </p>
        <Button
          className="mt-4"
          onClick={() => void handleImprove()}
          disabled={improving || (!agentMode && !canImprove)}
        >
          {improving ? (
            <SpinnerGap className="size-4 animate-spin" aria-hidden="true" />
          ) : (
            <PencilSimpleLine className="size-4" aria-hidden="true" />
          )}
          {improving ? t('builder.writing.improving') : t('builder.writing.improve')}
        </Button>
        {!agentMode && !canImprove && (
          <p className="mt-2 text-sm text-ink-soft">{t('builder.writing.needsProvider')}</p>
        )}
      </div>

      {improving && (
        <TailorProgress
          stage={stage}
          elapsed={elapsed}
          withSelection={false}
          withRewrite
          steps={['critique', 'rewrite', 'verify']}
        />
      )}

      {error && <Alert tone="error">{error}</Alert>}

      {proposal && (
        <section
          aria-labelledby="writing-proposal-heading"
          className="space-y-3 border-2 border-line bg-white p-4"
        >
          <h3
            id="writing-proposal-heading"
            className="font-mono text-sm font-bold uppercase tracking-wider"
          >
            {t('builder.writing.reviewTitle')}
          </h3>
          {proposal.changes.length === 0 ? (
            <p className="text-sm text-ink-soft">{t('builder.writing.noChanges')}</p>
          ) : (
            <ul className="space-y-3">
              {proposal.changes.map((change) => (
                <li key={change.path} className="border border-line bg-info-tint p-3">
                  <p className="font-mono text-xs uppercase tracking-wider text-ink-soft">
                    {where(change.path)}
                  </p>
                  <del className="mt-1 block whitespace-pre-line text-sm text-destructive line-through">
                    {change.before}
                  </del>
                  <ins className="block whitespace-pre-line text-sm text-ink no-underline">
                    {change.after}
                  </ins>
                </li>
              ))}
            </ul>
          )}
          <p className="text-sm text-ink-soft">{t('builder.writing.applyNote')}</p>
          <div className="flex flex-wrap gap-3">
            <Button variant="outline" onClick={() => setProposal(null)}>
              {t('builder.writing.discard')}
            </Button>
            <Button
              variant="success"
              onClick={handleApply}
              disabled={proposal.changes.length === 0}
            >
              {t('builder.writing.applyChanges')}
            </Button>
          </div>
        </section>
      )}

      {proposal ? (
        <WritingScoreCard writing={proposal.writing} resume={proposal.improved_data} />
      ) : report ? (
        <WritingScoreCard writing={report} resume={resumeData} onFixLongDash={handleFixLongDash} />
      ) : checkFailed ? (
        <Alert tone="error">{t('builder.writing.checkError')}</Alert>
      ) : null}
    </div>
  );
}
