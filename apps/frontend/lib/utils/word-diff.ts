export interface WordToken {
  value: string;
  normalized: string;
  start: number;
  end: number;
}

export interface WordDiff {
  added: number[];
  removed: number[];
}

/** Tokenize visible words while leaving punctuation and whitespace out of comparison. */
export function tokenizeWords(text: string): WordToken[] {
  const tokens: WordToken[] = [];
  const expression = /[\p{L}\p{N}+#.\/-]+/gu;
  for (const match of text.matchAll(expression)) {
    if (!/[\p{L}\p{N}]/u.test(match[0])) continue;
    tokens.push({
      value: match[0],
      normalized: match[0].normalize('NFKC').toLocaleLowerCase(),
      start: match.index,
      end: match.index + match[0].length,
    });
  }
  return tokens;
}

/** Return changed token positions from a shortest, order-preserving word diff. */
export function diffWordTokens(before: string[], after: string[]): WordDiff {
  const width = after.length + 1;
  const rows = Array.from({ length: before.length + 1 }, () => new Uint32Array(width));

  for (let oldIndex = before.length - 1; oldIndex >= 0; oldIndex -= 1) {
    for (let newIndex = after.length - 1; newIndex >= 0; newIndex -= 1) {
      rows[oldIndex][newIndex] =
        before[oldIndex] === after[newIndex]
          ? rows[oldIndex + 1][newIndex + 1] + 1
          : Math.max(rows[oldIndex + 1][newIndex], rows[oldIndex][newIndex + 1]);
    }
  }

  const added: number[] = [];
  const removed: number[] = [];
  let oldIndex = 0;
  let newIndex = 0;
  while (oldIndex < before.length && newIndex < after.length) {
    if (before[oldIndex] === after[newIndex]) {
      oldIndex += 1;
      newIndex += 1;
    } else if (rows[oldIndex + 1][newIndex] >= rows[oldIndex][newIndex + 1]) {
      removed.push(oldIndex++);
    } else {
      added.push(newIndex++);
    }
  }
  while (oldIndex < before.length) removed.push(oldIndex++);
  while (newIndex < after.length) added.push(newIndex++);

  // LCS treats a moved word as a deletion plus an insertion. Pair those equal
  // tokens across the unmatched tails so moving an unchanged title or clause
  // does not become a visible text change.
  const remainingRemoved = new Map<string, number>();
  for (const index of removed) {
    const word = before[index];
    remainingRemoved.set(word, (remainingRemoved.get(word) ?? 0) + 1);
  }
  const trulyAdded: number[] = [];
  for (const index of added) {
    const word = after[index];
    const count = remainingRemoved.get(word) ?? 0;
    if (count > 0) remainingRemoved.set(word, count - 1);
    else trulyAdded.push(index);
  }
  const unmatchedRemoved = new Map(remainingRemoved);
  const trulyRemoved = removed.filter((index) => {
    const word = before[index];
    const count = unmatchedRemoved.get(word) ?? 0;
    if (count === 0) return false;
    unmatchedRemoved.set(word, count - 1);
    return true;
  });
  return { added: trulyAdded, removed: trulyRemoved };
}
