import type { Metadata, Viewport } from 'next';
import Script from 'next/script';
import {
  Archivo,
  Barlow,
  Bricolage_Grotesque,
  Cormorant_Garamond,
  DM_Mono,
  DM_Sans,
  Fira_Sans,
  Fraunces,
  IBM_Plex_Sans,
  Inter,
  JetBrains_Mono,
  Lato,
  Lora,
  Manrope,
  Merriweather,
  Montserrat,
  Nunito_Sans,
  Open_Sans,
  Outfit,
  Playfair_Display,
  Plus_Jakarta_Sans,
  Quicksand,
  Roboto,
  Roboto_Condensed,
  Source_Sans_3,
  Syne,
  Work_Sans,
  Noto_Sans_JP,
  Noto_Sans_KR,
  Noto_Sans_SC,
  Raleway,
} from 'next/font/google';
import { THEME_COLOR } from '@/lib/theme-color';
import './(default)/css/globals.css';

const fontMerriweather = Merriweather({
  variable: '--font-merriweather',
  weight: ['400', '700'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontSourceSans3 = Source_Sans_3({
  variable: '--font-source-sans-3',
  weight: ['400', '600', '700'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontInter = Inter({
  variable: '--font-inter',
  weight: ['400', '700'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontOpenSans = Open_Sans({
  variable: '--font-open-sans',
  weight: ['400', '700'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontLora = Lora({
  variable: '--font-lora',
  weight: ['400', '600'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontWorkSans = Work_Sans({
  variable: '--font-work-sans',
  weight: ['400', '600', '700'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontFiraSans = Fira_Sans({
  variable: '--font-fira-sans',
  weight: ['400', '600'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontPlusJakartaSans = Plus_Jakarta_Sans({
  variable: '--font-plus-jakarta-sans',
  weight: ['400', '700'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontDmSans = DM_Sans({
  variable: '--font-dm-sans',
  weight: ['400', '700'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontIbmPlexSans = IBM_Plex_Sans({
  variable: '--font-ibm-plex-sans',
  weight: ['400', '700'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontJetBrainsMono = JetBrains_Mono({
  variable: '--font-jetbrains-mono',
  weight: ['400', '600'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontMontserrat = Montserrat({
  variable: '--font-montserrat',
  weight: ['400', '600'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontRoboto = Roboto({
  variable: '--font-roboto',
  weight: ['400', '500'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontOutfit = Outfit({
  variable: '--font-outfit',
  weight: ['400', '800'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontPlayfairDisplay = Playfair_Display({
  variable: '--font-playfair-display',
  weight: ['400', '700'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontFraunces = Fraunces({
  variable: '--font-fraunces',
  weight: ['400', '700'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontSyne = Syne({
  variable: '--font-syne',
  weight: ['400', '700'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontCormorantGaramond = Cormorant_Garamond({
  variable: '--font-cormorant-garamond',
  weight: ['400', '600'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontArchivo = Archivo({
  variable: '--font-archivo',
  weight: ['400', '600'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontBricolageGrotesque = Bricolage_Grotesque({
  variable: '--font-bricolage-grotesque',
  weight: ['400', '700'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontNunitoSans = Nunito_Sans({
  variable: '--font-nunito-sans',
  weight: ['400', '700'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontQuicksand = Quicksand({
  variable: '--font-quicksand',
  weight: ['400', '700'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontBarlow = Barlow({
  variable: '--font-barlow',
  weight: ['400', '600'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const fontRobotoCondensed = Roboto_Condensed({
  variable: '--font-roboto-condensed',
  weight: ['400', '700'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});
const resumeFonts = [
  fontMerriweather,
  fontSourceSans3,
  fontInter,
  fontOpenSans,
  fontLora,
  fontWorkSans,
  fontFiraSans,
  fontPlusJakartaSans,
  fontDmSans,
  fontIbmPlexSans,
  fontJetBrainsMono,
  fontMontserrat,
  fontRoboto,
  fontOutfit,
  fontPlayfairDisplay,
  fontFraunces,
  fontSyne,
  fontCormorantGaramond,
  fontArchivo,
  fontBricolageGrotesque,
  fontNunitoSans,
  fontQuicksand,
  fontBarlow,
  fontRobotoCondensed,
];

const manrope = Manrope({
  variable: '--font-terrene-manrope',
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
});

const dmMono = DM_Mono({
  variable: '--font-terrene-dm-mono',
  weight: ['300', '400', '500'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
});

// Lato for the Modern Deedy and Deedy resume templates. Self-hosted at build time like the other
// faces. Lato is a static family, so each weight/style is its own file; `preload: false`
// keeps those files off every page, since only resumes in those templates use them.
// Deedy draws the first name in Hairline (100).
const lato = Lato({
  variable: '--font-lato',
  weight: ['100', '300', '400', '700'],
  style: ['normal', 'italic'],
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});

// Raleway for the Deedy template's contact lines, roles and dates. A variable font,
// so one file covers every weight.
const raleway = Raleway({
  variable: '--font-raleway',
  subsets: ['latin', 'latin-ext'],
  display: 'swap',
  preload: false,
});

// CJK fallbacks for Chinese/Japanese/Korean resume content.
//
// `preload: false` because the CJK unicode-ranges are not preloadable anyway
// (Google exposes no `chinese-simplified` subset to next/font) and we don't
// want to ship a large font to users who never render CJK. Turbopack already
// skips preloading these, but the legacy webpack font path errors on a
// preloaded font declared without `subsets`, so this keeps both building.
//
// No `weight` array: Google serves these as variable fonts, so listing four
// weights emitted four identical @font-face blocks per unicode subset — 405
// rules and 372 KB of render-blocking CSS for one face, ~4x duplication.
//
// All three regional faces are loaded because Noto Sans SC covers only 0.7% of
// Hangul (Korean rendered as tofu) while covering ~93% of kana (hijacking
// Japanese with Simplified-Chinese glyph forms). The per-locale ordering lives
// in lib/types/template-settings.ts.
const notoSansSC = Noto_Sans_SC({
  variable: '--font-noto-sans-sc',
  display: 'swap',
  preload: false,
});

const notoSansKR = Noto_Sans_KR({
  variable: '--font-noto-sans-kr',
  display: 'swap',
  preload: false,
});

const notoSansJP = Noto_Sans_JP({
  variable: '--font-noto-sans-jp',
  display: 'swap',
  preload: false,
});

export const metadata: Metadata = {
  title: 'CVKA',
  description: 'CVKA — narzędzia do CV od 221 Studio.',
  applicationName: 'CVKA',
  authors: [{ name: 'Nikodem Boniecki', url: 'https://221studio.pl/' }],
  creator: '221 Studio',
  publisher: '221 Studio',
  keywords: ['resume', 'matcher', 'job', 'application'],
};

export const viewport: Viewport = { themeColor: THEME_COLOR };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pl-PL" className="h-full" suppressHydrationWarning>
      <head>
        <script
          dangerouslySetInnerHTML={{
            __html:
              "try{document.documentElement.dataset.theme=localStorage.getItem('cvka.theme')==='light'?'light':'dark'}catch{document.documentElement.dataset.theme='dark'}",
          }}
        />
      </head>
      <body
        className={`${manrope.variable} ${dmMono.variable} ${lato.variable} ${raleway.variable} ${notoSansSC.variable} ${notoSansKR.variable} ${notoSansJP.variable} ${resumeFonts.map((font) => font.variable).join(' ')} antialiased bg-canvas text-ink-soft min-h-full`}
      >
        <Script src="https://js.stripe.com/dahlia/stripe.js" strategy="beforeInteractive" />
        {children}
      </body>
    </html>
  );
}
