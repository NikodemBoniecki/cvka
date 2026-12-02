import { type BackgroundTheme, type TemplateSettings, parseBackgroundTheme } from '@/lib/types/template-settings';
import { PAGE_DIMENSIONS } from '@/lib/constants/page-dimensions';
import styles from './styles/backdrop.module.css';

type PrintPage = Pick<TemplateSettings, 'pageSize' | 'margins'>;

interface ResumeBackdropProps {
  theme?: BackgroundTheme | null;
  printPage?: PrintPage;
}

// Chromium's margin boxes need an explicit offset for every background layer.
function backgroundPosition(x: number, y: number): string {
  return Array(3).fill(`${-x}mm ${-y}mm`).join(', ');
}

/** Chromium clips fixed elements at the print margins. Paint those margins with
 * slices of the same background, aligned to the physical paper. */
function printBackdropCss({ pageSize, margins }: PrintPage): string {
  const { width, height } = PAGE_DIMENSIONS[pageSize];
  const { top, right, bottom, left } = margins;
  const innerWidth = width - left - right;
  const innerHeight = height - top - bottom;
  const rightEdge = width - right;
  const bottomEdge = height - bottom;
  const boxes = [
    ['top-left-corner', 0, 0],
    ['top-right', left, 0, `width:${innerWidth}mm;`],
    ['top-right-corner', rightEdge, 0],
    ['left-middle', 0, top, `height:${innerHeight}mm;`],
    ['right-middle', rightEdge, top, `height:${innerHeight}mm;`],
    ['bottom-left-corner', 0, bottomEdge],
    ['bottom-center', left, bottomEdge, `width:${innerWidth}mm;`],
    ['bottom-right-corner', rightEdge, bottomEdge],
  ] as const;
  const paint = boxes.map(([name, x, y, size = '']) => `
    @${name} {
      content: "";
      ${size}
      background-color: var(--backdrop-color, #fff);
      background-image: var(--backdrop-image, none);
      background-size: var(--backdrop-print-size, var(--backdrop-full-size));
      background-position: ${backgroundPosition(x, y)};
      print-color-adjust: exact;
    }`
  ).join('');

  return `@media print {
    :root {
      --backdrop-page-size: ${width}mm ${height}mm;
      --backdrop-full-size: var(--backdrop-page-size), var(--backdrop-page-size), var(--backdrop-page-size);
      --backdrop-print-position: ${backgroundPosition(left, top)};
    }
    @page {
      size: ${pageSize === 'LETTER' ? 'letter' : 'A4'};
      margin: ${top}mm ${right}mm ${bottom}mm ${left}mm;
      background-color: var(--backdrop-edge-color, var(--backdrop-color, #fff));
      ${paint}
    }
  }`;
}

/** The preview and print route share the same decorative layer. */
export function ResumeBackdrop({ theme, printPage }: ResumeBackdropProps) {
  const validTheme = parseBackgroundTheme(theme);
  if (!validTheme || validTheme === 'plain') return null;

  return (
    <>
      {printPage && <style>{printBackdropCss(printPage)}</style>}
      <div
        aria-hidden="true"
        className={printPage ? `${styles.backdrop} ${styles.print}` : styles.backdrop}
        data-background-theme={validTheme}
      />
    </>
  );
}
