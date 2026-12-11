'use client';

import { Check, SpinnerGap } from '@phosphor-icons/react';
import { useEffect, useRef, useState } from 'react';
import { useTranslations } from '@/lib/i18n';
import { cn } from '@/lib/utils';

export type TailorStep =
  | 'prepareQuestions'
  | 'uploadOffer'
  | 'loadKeywords'
  | 'loadResume'
  | 'selectBullets'
  | 'heavyPlan'
  | 'heavyGenerate'
  | 'heavyFactCheck'
  | 'preserveSource'
  | 'pageCheck'
  | 'registerPreview'
  | 'calculateDiff'
  | 'serializePreview'
  | 'keywords'
  | 'select'
  | 'plan'
  | 'tailor'
  | 'refine'
  | 'critique'
  | 'rewrite'
  | 'verify';

const STEPS: TailorStep[] = [
  'keywords',
  'plan',
  'tailor',
  'refine',
  'critique',
  'rewrite',
  'select',
  'verify',
];

/** Backend stage names (progress["stage"]) grouped into the steps the user sees. */
const STAGE_TO_STEP: Record<string, TailorStep> = {
  load_job_keywords: 'keywords',
  load_original_resume: 'keywords',
  select_bullets: 'select',
  plan_skill_targets: 'plan',
  generate_resume_diffs: 'tailor',
  apply_resume_diffs: 'tailor',
  generate_resume: 'tailor',
  heavy_generate: 'tailor',
  heavy_simple_generate: 'tailor',
  heavy_simple_fact_check: 'critique',
  heavy_simple2_generate: 'tailor',
  heavy_simple2_fact_check: 'critique',
  slop_generate: 'tailor',
  slop_fact_check: 'critique',
  preserve_source_fields: 'tailor',
  refine_resume: 'refine',
  critique_writing: 'critique',
  heavy_fact_check: 'critique',
  rewrite_writing: 'rewrite',
  final_page_check: 'verify',
  register_preview: 'verify',
  calculate_diff: 'verify',
  serialize_preview: 'verify',
};

const HEAVY_STAGE_TO_STEP: Record<string, TailorStep> = {
  prepare_questions: 'prepareQuestions',
  prepare_questions_done: 'prepareQuestions',
  upload_offer: 'uploadOffer',
  load_job_keywords: 'loadKeywords',
  load_original_resume: 'loadResume',
  select_bullets: 'selectBullets',
  heavy_plan: 'heavyPlan',
  heavy_generate: 'heavyGenerate',
  heavy_simple_generate: 'heavyGenerate',
  heavy_simple_fact_check: 'heavyFactCheck',
  heavy_simple2_generate: 'heavyGenerate',
  heavy_simple2_fact_check: 'heavyFactCheck',
  slop_generate: 'heavyGenerate',
  slop_fact_check: 'heavyFactCheck',
  heavy_fact_check: 'heavyFactCheck',
  generate_resume: 'heavyGenerate',
  preserve_source_fields: 'preserveSource',
  final_page_check: 'pageCheck',
  register_preview: 'registerPreview',
  calculate_diff: 'calculateDiff',
  serialize_preview: 'serializePreview',
};

/** After this many seconds the list explains that slow models are normal. */
export const SLOW_AFTER_SECONDS = 30;

interface TailorProgressProps {
  /** Latest backend stage, or null before the first update arrives. */
  stage: string | null;
  elapsed: number;
  /** The run selects bullets first (page limit or bullet cap). */
  withSelection: boolean;
  /** The run rewrites weak lines (every mode except Light nudge). */
  withRewrite: boolean;
  /** Show the backend's one-to-one Heavy pipeline stages. */
  isHeavy?: boolean;
  withPageCheck?: boolean;
  withHeavyPreparation?: boolean;
  stageComplete?: boolean;
  /** Only part of the pipeline runs (e.g. Improve writing in the Builder). */
  steps?: TailorStep[];
}

/** The live pipeline as a step list: done, in progress, waiting. */
export function TailorProgress({
  stage,
  elapsed,
  withSelection,
  withRewrite,
  isHeavy = false,
  withPageCheck = false,
  withHeavyPreparation = true,
  stageComplete = false,
  steps,
}: TailorProgressProps) {
  const { t } = useTranslations();
  const [stageSeconds, setStageSeconds] = useState<Record<string, number>>({});
  const [currentSeconds, setCurrentSeconds] = useState(0);
  const stageStartedAt = useRef<number | null>(null);
  const currentStage = stage
    ? isHeavy
      ? HEAVY_STAGE_TO_STEP[stage]
      : STAGE_TO_STEP[stage]
    : undefined;
  const previousStage = useRef<TailorStep | undefined>(undefined);

  useEffect(() => {
    if (stageComplete) {
      if (previousStage.current && stageStartedAt.current !== null) {
        const duration = Math.floor((Date.now() - stageStartedAt.current) / 1000);
        setStageSeconds((current) => ({
          ...current,
          [previousStage.current as TailorStep]: duration,
        }));
        setCurrentSeconds(duration);
        previousStage.current = undefined;
        stageStartedAt.current = null;
      }
      return;
    }
    if (!currentStage) return;
    const now = Date.now();
    if (previousStage.current !== currentStage) {
      if (previousStage.current && stageStartedAt.current !== null) {
        setStageSeconds((current) => ({
          ...current,
          [previousStage.current as TailorStep]: Math.floor((now - stageStartedAt.current!) / 1000),
        }));
      }
      previousStage.current = currentStage;
      stageStartedAt.current = now;
      setCurrentSeconds(0);
    }
    const timer = window.setInterval(() => {
      if (stageStartedAt.current !== null) {
        setCurrentSeconds(Math.floor((Date.now() - stageStartedAt.current) / 1000));
      }
    }, 1000);
    return () => window.clearInterval(timer);
  }, [currentStage, stageComplete]);

  const heavySteps: TailorStep[] = [
    ...(withHeavyPreparation ? ['uploadOffer' as const, 'prepareQuestions' as const] : []),
    'loadKeywords',
    'loadResume',
    'heavyPlan',
    'heavyGenerate',
    'heavyFactCheck',
    'preserveSource',
    ...(withSelection ? ['selectBullets' as const] : []),
    ...(withPageCheck ? ['pageCheck' as const] : []),
    'registerPreview',
    'calculateDiff',
    'serializePreview',
  ];
  const visible = isHeavy
    ? (steps ?? heavySteps)
    : (steps ?? STEPS).filter(
        (step) => (step !== 'select' || withSelection) && (step !== 'rewrite' || withRewrite)
      );
  const step = currentStage;
  const current = Math.max(0, step ? visible.indexOf(step) : 0);

  const formatSeconds = (seconds: number) => {
    const minutes = Math.floor(seconds / 60);
    const remainder = seconds % 60;
    return `${minutes}:${String(remainder).padStart(2, '0')}`;
  };

  return (
    <section
      aria-labelledby="tailor-progress-heading"
      className="space-y-3 border border-line bg-white p-4 shadow-sw-nested"
    >
      <div className="flex items-center justify-between gap-4">
        <h2
          id="tailor-progress-heading"
          className="font-mono text-xs font-bold uppercase tracking-wider text-ink"
        >
          {t('tailor.progress.title')}
        </h2>
        <span className="font-mono text-xs tabular-nums text-ink-soft">
          {t('tailor.progress.elapsed', { seconds: elapsed })}
        </span>
      </div>
      <ol className="space-y-2">
        {visible.map((name, index) => {
          const state =
            index < current || (stageComplete && index === current)
              ? 'done'
              : index === current
                ? 'current'
                : 'pending';
          return (
            <li
              key={name}
              aria-current={state === 'current' ? 'step' : undefined}
              className="flex items-center gap-3"
            >
              <span
                className={cn(
                  'flex size-6 shrink-0 items-center justify-center border',
                  state === 'done' && 'border-success bg-success-tint text-success',
                  state === 'current' && 'border-line bg-primary text-on-accent',
                  state === 'pending' && 'border-panel-hover bg-paper text-ink-soft'
                )}
              >
                {state === 'done' ? (
                  <Check className="size-4" aria-hidden="true" />
                ) : state === 'current' ? (
                  <SpinnerGap className="size-4 animate-spin" aria-hidden="true" />
                ) : (
                  <span className="font-mono text-xs tabular-nums">{index + 1}</span>
                )}
              </span>
              <span
                className={cn(
                  'text-sm',
                  state === 'current' ? 'font-bold text-ink' : 'text-ink-soft'
                )}
              >
                {t(`tailor.progress.${isHeavy ? 'heavySteps' : 'steps'}.${name}`)}
                <span className="sr-only"> ({t(`tailor.progress.state.${state}`)})</span>
              </span>
              <span
                className="ml-auto font-mono text-xs tabular-nums text-ink-soft"
                aria-label={`${t(`tailor.progress.${isHeavy ? 'heavySteps' : 'steps'}.${name}`)}: ${state === 'pending' ? '—' : formatSeconds(state === 'current' ? currentSeconds : (stageSeconds[name] ?? 0))}`}
              >
                {state === 'pending'
                  ? '—'
                  : formatSeconds(state === 'current' ? currentSeconds : (stageSeconds[name] ?? 0))}
              </span>
            </li>
          );
        })}
      </ol>
      <p aria-live="polite" className="text-sm text-ink-soft">
        {elapsed >= SLOW_AFTER_SECONDS ? t('tailor.progress.slow') : ''}
      </p>
    </section>
  );
}
