import { beforeEach, describe, expect, it } from 'vitest';
import {
  DEFAULT_TAILOR_LENGTH,
  TAILOR_LENGTH_STORAGE_KEY,
  buildPreviewLengthOptions,
  readTailorLength,
  writeTailorLength,
} from '@/lib/utils/tailor-length-settings';
import type { PageFitSettings } from '@/lib/api/resume';

const pageFit = { template: 'swiss-single', pageSize: 'A4' } as PageFitSettings;

beforeEach(() => localStorage.clear());

describe('tailor length settings', () => {
  it('defaults to a two-page limit', () => {
    expect(DEFAULT_TAILOR_LENGTH).toEqual({ maxPages: 2 });
    expect(readTailorLength()).toEqual(DEFAULT_TAILOR_LENGTH);
  });

  it('round-trips a saved choice, including "no limit"', () => {
    writeTailorLength({ maxPages: null });
    expect(readTailorLength()).toEqual({ maxPages: null });
  });

  it.each([
    ['not json', DEFAULT_TAILOR_LENGTH],
    [JSON.stringify({ maxPages: 9, maxBulletsPerEntry: 'lots' }), DEFAULT_TAILOR_LENGTH],
    [JSON.stringify({ maxPages: 3, maxBulletsPerEntry: 5 }), { maxPages: 3 }],
  ])('falls back per field on bad stored value %s', (raw, expected) => {
    localStorage.setItem(TAILOR_LENGTH_STORAGE_KEY, raw);
    expect(readTailorLength()).toEqual(expected);
  });

  it('sends the page limit with page fit', () => {
    expect(buildPreviewLengthOptions({ maxPages: 2 }, pageFit)).toEqual({
      pageFit,
      maxPages: 2,
    });
  });

  it('sends nothing when the page limit is off', () => {
    expect(buildPreviewLengthOptions({ maxPages: null }, pageFit)).toEqual({});
  });
});
