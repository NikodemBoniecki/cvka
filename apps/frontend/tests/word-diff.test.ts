import { describe, expect, it } from 'vitest';
import { diffWordTokens, tokenizeWords } from '@/lib/utils/word-diff';

const diff = (before: string, after: string) => {
  const oldTokens = tokenizeWords(before).map((token) => token.normalized);
  const newTokens = tokenizeWords(after).map((token) => token.normalized);
  const result = diffWordTokens(oldTokens, newTokens);
  return {
    added: result.added.map((index) => newTokens[index]),
    removed: result.removed.map((index) => oldTokens[index]),
  };
};

describe('word diff', () => {
  it('does not mark unchanged words when text is shifted by an insertion', () => {
    expect(
      diff('od analizy dla klienta z zespołem', 'Nowy zakres: od analizy dla klienta z zespołem')
    ).toEqual({
      added: ['nowy', 'zakres'],
      removed: [],
    });
  });

  it('ignores casing and whitespace-only formatting changes', () => {
    expect(diff('Senior Product Manager od 2021', 'senior   product\nmanager od 2021')).toEqual({
      added: [],
      removed: [],
    });
  });

  it('does not report unchanged words that move to a different position', () => {
    expect(diff('Senior Product Manager od start', 'od start Senior Product Manager')).toEqual({
      added: [],
      removed: [],
    });
  });

  it('keeps real additions and removals, including one-letter words', () => {
    expect(diff('Praca z klientem od 2021', 'Praca dla klienta z 2022')).toEqual({
      added: ['dla', 'klienta', '2022'],
      removed: ['klientem', 'od', '2021'],
    });
  });

  it('matches repeated short words in context instead of treating all as changed', () => {
    expect(diff('z zespołem i z klientem', 'Nowość z zespołem i z klientem')).toEqual({
      added: ['nowość'],
      removed: [],
    });
  });

  it('keeps additions and removals at the right side of a multi-page resume sequence', () => {
    expect(
      diff(
        'Senior Engineer Ready for review with care Built for clients with focus Maintained APIs with care',
        'Senior Engineer Ready for review with care Added engineer detail Built clients with focus Maintained APIs with impact'
      )
    ).toEqual({
      added: ['added', 'engineer', 'detail', 'impact'],
      removed: ['for', 'care'],
    });
  });
});
