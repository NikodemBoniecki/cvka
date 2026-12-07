import { safeStorage } from '@/lib/utils/resume-draft-storage';
import type { PageFitSettings } from '@/lib/api/resume';

/** Max pages the tailored resume is fitted to; null = no page fitting. */
export type TailorPageLimit = 1 | 2 | 3 | null;
export interface TailorLengthSettings {
  maxPages: TailorPageLimit;
}

export const TAILOR_PAGE_LIMITS: readonly TailorPageLimit[] = [1, 2, 3, null];
export const DEFAULT_TAILOR_LENGTH: TailorLengthSettings = {
  maxPages: 2,
};

export const TAILOR_LENGTH_STORAGE_KEY = 'tailor_length_settings';

function pick<T>(allowed: readonly T[], value: unknown, fallback: T): T {
  return allowed.includes(value as T) ? (value as T) : fallback;
}

/** Saved tailor length choice, falling back to defaults field by field. */
export function readTailorLength(): TailorLengthSettings {
  try {
    const saved = safeStorage.get(TAILOR_LENGTH_STORAGE_KEY);
    if (saved) {
      const parsed = JSON.parse(saved) as Partial<Record<keyof TailorLengthSettings, unknown>>;
      return {
        maxPages: pick(TAILOR_PAGE_LIMITS, parsed.maxPages, DEFAULT_TAILOR_LENGTH.maxPages),
      };
    }
  } catch {
    // fall through to defaults
  }
  return DEFAULT_TAILOR_LENGTH;
}

export function writeTailorLength(settings: TailorLengthSettings): void {
  safeStorage.set(TAILOR_LENGTH_STORAGE_KEY, JSON.stringify(settings));
}

/** Preview request options for a length choice; an off limit sends nothing for it. */
export function buildPreviewLengthOptions(
  length: TailorLengthSettings,
  pageFit: PageFitSettings
): { pageFit?: PageFitSettings; maxPages?: number } {
  return {
    ...(length.maxPages !== null ? { pageFit, maxPages: length.maxPages } : {}),
  };
}
