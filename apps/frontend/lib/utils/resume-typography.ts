const HTML_TAG = /(<[^>]*>)/g;
const SINGLE_LETTER_WORD = /(^|[\s])([\p{L}]) (?=\p{L})/gu;

function protectText(text: string): string {
  return text
    .split(HTML_TAG)
    .map((part, index) => (index % 2 === 0 ? part.replace(SINGLE_LETTER_WORD, '$1$2\u00a0') : part))
    .join('');
}

/** Keep one-letter words attached to the following word in rendered resume text. */
export function protectResumeText(value: unknown): unknown {
  if (typeof value === 'string') return protectText(value);
  if (Array.isArray(value)) return value.map(protectResumeText);
  if (value === null || typeof value !== 'object') return value;

  const prototype = Object.getPrototypeOf(value);
  if (prototype !== Object.prototype && prototype !== null) return value;

  return Object.fromEntries(
    Object.entries(value).map(([key, nested]) => [key, protectResumeText(nested)])
  );
}
