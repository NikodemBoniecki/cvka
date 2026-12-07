import { describe, expect, it } from 'vitest';
import { protectResumeText } from '@/lib/utils/resume-typography';

describe('resume typography', () => {
  it('keeps single-letter words with the word that follows', () => {
    expect(protectResumeText('Studiuję w zespole i uczę się a projekty')).toBe(
      'Studiuję w\u00a0zespole i\u00a0uczę się a\u00a0projekty'
    );
  });

  it('does not alter HTML attributes or non-text resume values', () => {
    expect(protectResumeText('<a href="https://example.com/a b">w pracy</a>')).toBe(
      '<a href="https://example.com/a b">w\u00a0pracy</a>'
    );
    expect(protectResumeText(2026)).toBe(2026);
    expect(protectResumeText(['w pracy', { name: 'i zespół' }])).toEqual([
      'w\u00a0pracy',
      { name: 'i\u00a0zespół' },
    ]);
  });
});
