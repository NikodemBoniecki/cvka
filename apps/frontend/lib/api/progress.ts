import { API_BASE } from './client';

export interface ProgressTiming {
  elapsedMs: number;
  receivedAt: number;
  completedStages: Array<{ stage: string; durationMs: number }>;
}

/** A fresh random id for GET /resumes/improve/progress/{id}: 32 hex characters. */
export function newProgressId(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

/**
 * Follows the live stages of a running preview or writing run (server-sent
 * events). Calls `onStage` with each backend stage name; returns a function
 * that stops listening. Without EventSource it does nothing, and the caller
 * still has its elapsed timer.
 */
export function subscribeToProgress(
  id: string,
  onStage: (stage: string, timing?: ProgressTiming) => void
): () => void {
  if (typeof EventSource === 'undefined') return () => undefined;
  const source = new EventSource(`${API_BASE}/resumes/improve/progress/${encodeURIComponent(id)}`);
  source.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data) as {
        stage?: unknown;
        elapsed_ms?: unknown;
        completed_stages?: unknown;
      };
      if (typeof data.stage !== 'string') return;
      const completedStages = Array.isArray(data.completed_stages)
        ? data.completed_stages.flatMap((item) => {
            if (!item || typeof item !== 'object') return [];
            const stage = (item as { stage?: unknown }).stage;
            const durationMs = (item as { duration_ms?: unknown }).duration_ms;
            return typeof stage === 'string' && typeof durationMs === 'number'
              ? [{ stage, durationMs: Math.max(0, durationMs) }]
              : [];
          })
        : [];
      const timing =
        typeof data.elapsed_ms === 'number'
          ? {
              elapsedMs: Math.max(0, data.elapsed_ms),
              receivedAt: performance.now(),
              completedStages,
            }
          : undefined;
      onStage(data.stage, timing);
    } catch {
      // A malformed event only skips one stage update.
    }
  };
  source.addEventListener('done', () => source.close());
  source.onerror = () => source.close();
  return () => source.close();
}
