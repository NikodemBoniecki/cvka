/**
 * Keyword extraction and matching utilities for JD-Resume comparison.
 *
 * Matching mirrors backend whole-term, bilingual-equivalence and proficiency
 * matching so JD Match and the ATS score count a job's saved keywords alike.
 */

import type { ResumeData } from '@/components/dashboard/resume-component';

// Common English stop words to filter out
const STOP_WORDS = new Set([
  // Articles
  'a',
  'an',
  'the',
  // Pronouns
  'i',
  'me',
  'my',
  'myself',
  'we',
  'our',
  'ours',
  'ourselves',
  'you',
  'your',
  'yours',
  'yourself',
  'yourselves',
  'he',
  'him',
  'his',
  'himself',
  'she',
  'her',
  'hers',
  'herself',
  'it',
  'its',
  'itself',
  'they',
  'them',
  'their',
  'theirs',
  'themselves',
  'what',
  'which',
  'who',
  'whom',
  'this',
  'that',
  'these',
  'those',
  // Verbs (common)
  'am',
  'is',
  'are',
  'was',
  'were',
  'be',
  'been',
  'being',
  'have',
  'has',
  'had',
  'having',
  'do',
  'does',
  'did',
  'doing',
  'will',
  'would',
  'could',
  'should',
  'might',
  'must',
  'shall',
  'can',
  'need',
  'dare',
  'ought',
  'used',
  // Prepositions
  'a',
  'an',
  'the',
  'and',
  'but',
  'if',
  'or',
  'because',
  'as',
  'until',
  'while',
  'of',
  'at',
  'by',
  'for',
  'with',
  'about',
  'against',
  'between',
  'into',
  'through',
  'during',
  'before',
  'after',
  'above',
  'below',
  'to',
  'from',
  'up',
  'down',
  'in',
  'out',
  'on',
  'off',
  'over',
  'under',
  'again',
  'further',
  'then',
  'once',
  // Conjunctions
  'and',
  'but',
  'or',
  'nor',
  'so',
  'yet',
  'both',
  'either',
  'neither',
  'not',
  'only',
  // Common words
  'here',
  'there',
  'when',
  'where',
  'why',
  'how',
  'all',
  'each',
  'every',
  'both',
  'few',
  'more',
  'most',
  'other',
  'some',
  'such',
  'no',
  'nor',
  'not',
  'only',
  'own',
  'same',
  'so',
  'than',
  'too',
  'very',
  'just',
  'also',
  'now',
  'etc',
  'within',
  // Job posting common words (not meaningful keywords)
  'role',
  'position',
  'job',
  'work',
  'working',
  'team',
  'company',
  'looking',
  'seeking',
  'required',
  'requirements',
  'responsibilities',
  'qualifications',
  'preferred',
  'experience',
  'years',
  'year',
  'ability',
  'skills',
  'knowledge',
  'strong',
  'excellent',
  'good',
  'great',
  'well',
  'include',
  'including',
  'includes',
  'must',
  'may',
  'like',
  'etc',
  'e.g',
  'i.e',
  'such',
  'via',
  'join',
  'plus',
  'similar',
  'using',
  'familiarity',
  'familiar',
  'equivalent',
  'bonus',
  'comfort',
  'comfortable',
  'ideal',
  'ideally',
  'candidate',
  'opportunity',
  'environment',
  'inc',
  'ltd',
  'llc',
  'us',
  'and/or',
]);

// Minimum word length to consider as keyword
const MIN_WORD_LENGTH = 3;

// Han, Kana and Hangul: the backend's _CJK_CHAR_CLASS.
const CJK =
  '[\\u1100-\\u11ff\\u3040-\\u30ff\\u3130-\\u318f\\u31f0-\\u31ff\\u3400-\\u9fff\\ua960-\\ua97f' +
  '\\uac00-\\ud7ff\\uf900-\\ufaff\\uff66-\\uffdc\\u{1b000}-\\u{1b16f}\\u{20000}-\\u{3ffff}]';
const CJK_RE = new RegExp(CJK, 'u');
// Python's \w: a Unicode letter, number or underscore. CJK characters also end a
// term, so a Latin skill written next to CJK text still matches.
const WORD = '[\\p{L}\\p{N}_]';
const TERM_START = `(?:(?<!${WORD})|(?<=${CJK}))`;
const TERM_END = `(?:(?!${WORD})|(?=${CJK}))`;

// A term in a posting: letters and digits joined by . - / (Node.js, full-stack,
// CI/CD), with an optional leading dot (.NET) and trailing + or # (C++, C#).
const TERM_RE = /\.?[\p{L}\p{N}]+(?:[.\-/][\p{L}\p{N}]+)*[+#]*/gu;

export type KeywordList = ReadonlySet<string> | readonly string[];

const escapeRegExp = (text: string) => text.replace(/[\\^$.*+?()[\]{}|/]/g, '\\$&');

/** Terms in posting order. Slashes split words (Python/Django) but keep short pairs (CI/CD, UI/UX). */
function terms(text: string): string[] {
  return (text.match(TERM_RE) ?? []).flatMap((term) => {
    const parts = term.split('/');
    return parts.length > 1 && parts.some((part) => part.length > 3) ? parts : [term];
  });
}

/**
 * Extract significant keywords from text, for jobs without saved keywords.
 * Filters out stop words, short words, numbers and the `exclude` text (the
 * company name), and normalizes to lowercase. CJK text has no word breaks to
 * split on, so it is left out.
 */
export function extractKeywords(text: string, exclude = ''): Set<string> {
  const excluded = new Set(terms(exclude).map((term) => term.toLowerCase()));
  const keywords = new Set<string>();

  for (const term of terms(text)) {
    const word = term.toLowerCase();
    // Two-letter acronyms (AI, ML, QA) and C# count despite their length.
    const significant =
      word.length >= MIN_WORD_LENGTH || /[+#]/.test(word) || /^\p{Lu}{2}$/u.test(term);
    if (
      significant &&
      !STOP_WORDS.has(word) &&
      !excluded.has(word) &&
      !/^[\p{N}.\-/]+$/u.test(word) &&
      !CJK_RE.test(word)
    ) {
      keywords.add(word);
    }
  }

  return keywords;
}

/** Whether a keyword appears in text: a CJK substring, or a whole term otherwise. */
export function keywordInText(keyword: string, text: string): boolean {
  const term = keyword.trim().toLowerCase();
  if (!term) return false;
  const haystack = text.toLowerCase();
  if (CJK_RE.test(term)) return haystack.includes(term);
  return new RegExp(`${TERM_START}${escapeRegExp(term)}${TERM_END}`, 'u').test(haystack);
}

// Keep the JD comparison aligned with the backend's curated Polish/English ATS
// equivalents. These are semantic labels, not fuzzy similarity: a term matches
// only when the resume contains one of the explicit equivalents below.
const ATS_EQUIVALENTS: readonly (readonly string[])[] = [
  [
    'basic programming in any language',
    'basic programming skills in any programming language',
    'basic programming skills',
    'podstawy programowania',
    'podstawowa znajomość programowania',
    'podstawowe umiejętności programowania',
  ],
  [
    'willingness to learn',
    'willingness to learn new technologies and languages',
    'willingness to learn it procedures',
    'willingness to learn, develop and experiment',
    'openness to learning',
    'gotowość do nauki',
    'gotowość do nauki i rozwoju',
    'otwartość na naukę',
    'chęć nauki',
    'chęć nauki i rozwoju',
    'gotowość do poznawania nowych technologii',
    'chęć poznawania nowych technologii i języków',
    'gotowość do nauki, rozwoju i eksperymentowania',
  ],
  [
    'mentorship',
    'mentoring',
    'mentorship program',
    'mentoring program',
    'wsparcie mentorskie',
    'opieka mentora',
    'program mentoringowy',
  ],
  [
    'internship',
    'internships',
    'internship experience',
    'staż',
    'staże',
    'praktyka zawodowa',
    'praktyki zawodowe',
    'doświadczenie stażowe',
  ],
  [
    'customer service',
    'customer support',
    'client service',
    'obsługa klienta',
    'wsparcie klienta',
    'obsługa klientów',
    'business client service',
    'business customer service',
    'serving business clients',
    'obsługa klienta biznesowego',
    'obsługa klientów biznesowych',
    'obsługę klienta biznesowego',
    'obsługę klientów biznesowych',
    'umiejętność pracy z klientem biznesowym',
    'umiejętność pracy z klientami biznesowymi',
    'obsługiwałem klientów biznesowych',
    'obsługiwałam klientów biznesowych',
    'obsługiwałem klienta biznesowego',
    'obsługiwałam klienta biznesowego',
  ],
  [
    'troubleshooting',
    'problem solving',
    'problem-solving',
    'diagnosing and resolving technical problems',
    'diagnozowanie i rozwiązywanie problemów',
    'diagnozowanie i rozwiązywanie problemów technicznych',
    'rozwiązywanie problemów technicznych',
  ],
  [
    'technical support',
    'it support',
    'help desk',
    'helpdesk',
    'wsparcie techniczne',
    'wsparcie informatyczne',
    'pomoc techniczna',
    'pomoc informatyczna',
  ],
  [
    'computer hardware',
    'computer construction',
    'computer assembly',
    'knowledge of computer construction',
    'hardware knowledge',
    'budowa komputera',
    'znajomość budowy komputera',
    'sprzęt komputerowy',
    'montaż komputerów',
  ],
  [
    'network configuration',
    'network setup',
    'configuration of computer networks',
    'konfiguracja sieci komputerowych',
    'konfiguracja sieci',
    'podstawy konfiguracji sieci',
  ],
  [
    'prioritization',
    'setting priorities',
    'time management',
    'effective time management',
    "managing one's own time",
    'ustalanie priorytetów',
    'organizacja pracy i ustalanie priorytetów',
    'zarządzanie czasem',
    'efektywne zarządzanie czasem',
    'zarządzanie własnym czasem',
    'efektywne zarządzanie własnym czasem',
  ],
  [
    'independent work',
    'working independently',
    'self-reliance',
    'self-discipline',
    'independence and discipline',
    'samodzielność',
    'samodyscyplina',
    'samodzielność i dyscyplina',
    'samodzielna praca',
    'praca samodzielna',
    'samodzielnie',
  ],
  [
    'office suite',
    'microsoft office',
    'ms office',
    'pakiet microsoft office',
    'pakiet ms office',
    'pakiet biurowy microsoft office',
  ],
  [
    'user guidance and support',
    'user instruction and support',
    'user support',
    'instruction and support for users',
    'instruktaż i wsparcie użytkowników',
    'instruktaż użytkowników',
    'instruktaż pracowników',
    'instruowanie pracowników',
    'szkolenie pracowników z systemów',
    'wdrażanie pracowników w systemy',
    'wsparcie użytkowników systemów',
  ],
  [
    'software installation and configuration',
    'installing and configuring software',
    'software deployment',
    'software implementation',
    'wdrażanie oprogramowania',
    'konfiguracja oprogramowania',
    'wdrożenie systemu',
    'wdrożyłem system',
    'wdrożyłam system',
  ],
  [
    'it solution development and improvement',
    'developing and improving it solutions',
    'technology improvements',
    'usprawnianie rozwiązań it',
    'rozwijanie i usprawnianie rozwiązań it',
    'wdrażałem usprawnienia',
    'wdrażałam usprawnienia',
  ],
  [
    'documentation and operational reporting',
    'operational documentation',
    'dokumentacja operacyjna',
    'raportowanie operacyjne',
    'prowadzenie dokumentacji',
    'prowadziłem dokumentację',
    'prowadziłam dokumentację',
    'dokumentowanie pracy',
  ],
  [
    'working according to procedures and reporting',
    'following procedures and reporting',
    'procedural compliance',
    'praca zgodnie z procedurami',
    'przestrzeganie procedur',
    'procedury i raportowanie',
    'raportowanie zgodnie z procedurami',
  ],
  [
    'teamwork',
    'team collaboration',
    'working in a team',
    'praca zespołowa',
    'współpraca zespołowa',
    'współpraca w zespole',
  ],
  [
    'communication skills',
    'interpersonal skills',
    'umiejętności komunikacyjne',
    'zdolności komunikacyjne',
    'umiejętności interpersonalne',
  ],
];

function foldPhrase(value: string): string {
  return value
    .normalize('NFKD')
    .replace(/\p{M}/gu, '')
    .toLocaleLowerCase()
    .replace(/[^\p{L}\p{N}_]+/gu, ' ')
    .trim();
}

function tokenVariantMatches(query: string, candidate: string): boolean {
  if (query === candidate) return true;
  let common = 0;
  const limit = Math.min(query.length, candidate.length);
  while (common < limit && query[common] === candidate[common]) common += 1;
  const shorterLength = Math.min(query.length, candidate.length);
  if (common < 4 || shorterLength - common > 2) return false;
  if (common === shorterLength) {
    const longer = query.length > candidate.length ? query : candidate;
    const addedSuffix = longer.slice(shorterLength);
    return addedSuffix.length === 1 && 'aeiouys'.includes(addedSuffix);
  }
  return true;
}

type TextSpan = { start: number; end: number };
type LocatedToken = TextSpan & { folded: string };
type KeywordMatch = TextSpan & { keyword: string; matchedKeywords: string[] };

function locateTokens(text: string): LocatedToken[] {
  return [...text.matchAll(/[\p{L}\p{N}_]+/gu)].flatMap((match) => {
    if (match.index === undefined) return [];
    const folded = foldPhrase(match[0]);
    return folded ? [{ folded, start: match.index, end: match.index + match[0].length }] : [];
  });
}

function literalTermSpans(term: string, text: string): TextSpan[] {
  const phrase = term.trim();
  if (!phrase) return [];
  const pattern = CJK_RE.test(phrase)
    ? new RegExp(escapeRegExp(phrase), 'giu')
    : new RegExp(`${TERM_START}${escapeRegExp(phrase)}${TERM_END}`, 'giu');
  return [...text.matchAll(pattern)].flatMap((match) =>
    match.index === undefined ? [] : [{ start: match.index, end: match.index + match[0].length }]
  );
}

/** Return the actual source tokens used by the counter's unordered inflection match. */
function inflectedPhraseSpans(keyword: string, tokens: LocatedToken[]): TextSpan[] {
  const queryTokens = foldPhrase(keyword).split(/\s+/u).filter(Boolean);
  const unmatched = [...tokens];
  if (queryTokens.length === 0) return [];
  const matched: TextSpan[] = [];
  for (const queryToken of queryTokens) {
    const matchIndex = unmatched.findIndex((candidate) =>
      tokenVariantMatches(queryToken, candidate.folded)
    );
    if (matchIndex < 0) return [];
    const [token] = unmatched.splice(matchIndex, 1);
    matched.push({ start: token.start, end: token.end });
  }
  return matched;
}

/** Match normalized aliases in order, as the counter's folded phrase comparison does. */
function normalizedPhraseSpans(phrase: string, tokens: LocatedToken[]): TextSpan[] {
  const queryTokens = foldPhrase(phrase).split(/\s+/u).filter(Boolean);
  if (!queryTokens.length || queryTokens.length > tokens.length) return [];
  const spans: TextSpan[] = [];
  for (let start = 0; start <= tokens.length - queryTokens.length; start += 1) {
    if (queryTokens.every((query, offset) => tokens[start + offset].folded === query)) {
      spans.push({
        start: tokens[start].start,
        end: tokens[start + queryTokens.length - 1].end,
      });
    }
  }
  return spans;
}

function equivalentGroup(keyword: string): readonly string[] | undefined {
  const folded = ` ${foldPhrase(keyword)} `;
  return ATS_EQUIVALENTS.find((group) =>
    group.some((alias) => folded.includes(` ${foldPhrase(alias)} `))
  );
}

function slashParts(keyword: string): string[] {
  return [...keyword.matchAll(/[\p{L}\p{N}+#.-]+\s*\/\s*[\p{L}\p{N}+#.-]+/gu)].flatMap((match) =>
    match[0].split('/').map((part) => part.trim())
  );
}

function englishLevelSpans(keyword: string, text: string): TextSpan[] {
  if (!/\b(?:english|angielski\p{L}*)\b/iu.test(keyword)) return [];
  const requirement = keyword
    .match(/\b([ABC])\s*[- ]?([12])\b/iu)
    ?.slice(1)
    .join('')
    .toUpperCase();
  const candidateMatch = text.match(/\b([ABC])\s*[- ]?([12])\b/iu);
  const candidate = candidateMatch?.slice(1).join('').toUpperCase();
  const order: Record<string, number> = { A1: 1, A2: 2, B1: 3, B2: 4, C1: 5, C2: 6 };
  const languageSpans = [
    ...literalTermSpans('English', text),
    ...literalTermSpans('angielski', text),
  ];
  if (!languageSpans.length) return [];
  if (requirement && (!candidate || (order[candidate] ?? 0) < (order[requirement] ?? Infinity))) {
    return [];
  }
  return !requirement || candidateMatch?.index === undefined
    ? languageSpans
    : [
        ...languageSpans,
        { start: candidateMatch.index, end: candidateMatch.index + candidateMatch[0].length },
      ];
}

/** Source spans that make a keyword true for both the counter and the highlighter. */
function keywordMatchSpans(
  keyword: string,
  text: string,
  tokens: LocatedToken[],
  allowPartial = false
): TextSpan[] {
  const spans = literalTermSpans(keyword, text);

  for (const part of slashParts(keyword)) {
    const literal = literalTermSpans(part, text);
    spans.push(...(literal.length ? literal : inflectedPhraseSpans(part, tokens)));
  }

  for (const alias of equivalentGroup(keyword) ?? []) {
    spans.push(...normalizedPhraseSpans(alias, tokens));
  }

  spans.push(...inflectedPhraseSpans(keyword, tokens));
  spans.push(...englishLevelSpans(keyword, text));
  if (!spans.length && allowPartial) {
    for (const queryToken of foldPhrase(keyword).split(/\s+/u).filter(Boolean)) {
      for (const token of tokens) {
        if (tokenVariantMatches(queryToken, token.folded)) {
          spans.push({ start: token.start, end: token.end });
        }
      }
    }
  }
  return spans;
}

function matchKeywords(
  text: string,
  keywords: KeywordList,
  globallyMatchedKeywords: ReadonlySet<string> = new Set()
): KeywordMatch[] {
  const tokens = locateTokens(text);
  return [...keywords].flatMap((keyword) =>
    keywordMatchSpans(keyword, text, tokens, globallyMatchedKeywords.has(keyword)).map((span) => ({
      ...span,
      keyword,
      matchedKeywords: [keyword],
    }))
  );
}

/**
 * Split text into segments, marking which segments are keyword matches.
 * Returns an array of { text, isMatch } objects for rendering.
 */
export function segmentTextByKeywords(
  text: string,
  keywords: KeywordList,
  globallyMatchedKeywords: ReadonlySet<string> = new Set()
): Array<{ text: string; isMatch: boolean; matchedKeywords: string[] }> {
  if (!text) return [];
  const matches = matchKeywords(text, keywords, globallyMatchedKeywords);
  if (!matches.length) return [{ text, isMatch: false, matchedKeywords: [] }];

  matches.sort((left, right) => left.start - right.start || right.end - left.end);
  const merged: KeywordMatch[] = [];
  for (const match of matches) {
    const previous = merged.at(-1);
    if (previous && match.start < previous.end) {
      previous.end = Math.max(previous.end, match.end);
      if (!previous.matchedKeywords.includes(match.keyword)) {
        previous.matchedKeywords.push(match.keyword);
      }
    } else {
      merged.push({ ...match });
    }
  }

  const segments: Array<{ text: string; isMatch: boolean; matchedKeywords: string[] }> = [];
  let last = 0;
  for (const match of merged) {
    if (match.start > last) {
      segments.push({ text: text.slice(last, match.start), isMatch: false, matchedKeywords: [] });
    }
    segments.push({
      text: text.slice(match.start, match.end),
      isMatch: true,
      matchedKeywords: match.matchedKeywords,
    });
    last = match.end;
  }
  if (last < text.length) {
    segments.push({ text: text.slice(last), isMatch: false, matchedKeywords: [] });
  }
  return segments;
}

/** The resume text the backend scores keyword match on (refiner._extract_all_text). */
export function resumeKeywordText(data: ResumeData): string {
  const parts: string[] = [];

  if (data.summary) parts.push(data.summary);
  for (const exp of data.workExperience ?? []) {
    parts.push(exp.title ?? '', exp.company ?? '', ...(exp.description ?? []));
  }
  for (const edu of data.education ?? []) {
    parts.push(edu.degree ?? '', edu.institution ?? '', edu.description ?? '');
  }
  for (const proj of data.personalProjects ?? []) {
    parts.push(proj.name ?? '', proj.role ?? '', ...(proj.description ?? []));
  }
  const additional = data.additional ?? {};
  parts.push(
    ...(additional.technicalSkills ?? []),
    ...(additional.certificationsTraining ?? []),
    ...(additional.languages ?? []),
    ...(additional.awards ?? [])
  );
  for (const section of Object.values(data.customSections ?? {})) {
    if (section.sectionType === 'itemList') {
      for (const item of section.items ?? []) {
        parts.push(item.title ?? '', item.subtitle ?? '');
        const description: unknown = item.description;
        if (Array.isArray(description)) parts.push(...description);
        else if (typeof description === 'string') parts.push(description);
      }
    } else if (section.sectionType === 'text') {
      parts.push(section.text ?? '');
    } else if (section.sectionType === 'stringList') {
      parts.push(...(section.strings ?? []));
    }
  }

  return parts.filter(Boolean).join(' ');
}

/** Python's round(value, 1): ties go to even, so 6.25 → 6.2 like the stored score. */
function roundToTenth(value: number): number {
  const scaled = value * 10;
  const floor = Math.floor(scaled);
  const diff = scaled - floor;
  const rounded = diff > 0.5 || (diff === 0.5 && floor % 2 !== 0) ? floor + 1 : floor;
  return rounded / 10;
}

/**
 * Calculate match statistics between resume text and JD keywords.
 * matchPercentage is rounded to one decimal, as the ATS score's keyword match is.
 */
export function calculateMatchStats(
  resumeText: string,
  jdKeywords: KeywordList
): {
  matchedKeywords: Set<string>;
  matchCount: number;
  totalKeywords: number;
  matchPercentage: number;
} {
  const keywords = [...jdKeywords];
  const matchedTerms = new Set(matchKeywords(resumeText, keywords).map((match) => match.keyword));
  const matched = keywords.filter((keyword) => matchedTerms.has(keyword));

  const matchCount = matched.length;
  const totalKeywords = keywords.length;
  const matchPercentage = totalKeywords > 0 ? roundToTenth((matchCount / totalKeywords) * 100) : 0;

  return { matchedKeywords: new Set(matched), matchCount, totalKeywords, matchPercentage };
}
