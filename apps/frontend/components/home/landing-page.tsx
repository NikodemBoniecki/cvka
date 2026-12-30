'use client';

import Link from 'next/link';
import Image from 'next/image';
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import gsap from 'gsap';
import { CustomEase } from 'gsap/CustomEase';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { useReducedMotion } from 'motion/react';
import { useLanguage } from '@/lib/context/language-context';
import BlindingLight from './blinding-light/BlindingLight';
import './landing-page.css';

gsap.registerPlugin(ScrollTrigger, CustomEase);
CustomEase.create('hop', '0.9, 0, 0.1, 1');

const copy = {
  pl: {
    language: 'Język strony',
    headline: (
      <>
        Jedno <span className="hero-keyword">CV</span> nie pasuje do każdej{' '}
        <span className="hero-keyword">oferty.</span>
      </>
    ),
    heroDescription: [
      <>
        Dopasuj swoje CV do <span className="hero-keyword">konkretnego stanowiska</span> z pomocą{' '}
        <span className="hero-keyword">AI</span>.
      </>,
      <>Dodaj dokument, wklej ofertę i otrzymaj wersję gotową do sprawdzenia.</>,
    ],
    action: 'Dopasuj CV bezpłatnie',
    heroNote: (
      <>
        <span className="hero-keyword">3 darmowe</span> dopasowania na start.
      </>
    ),
    stepsTitle: 'Jak to działa?',
    steps: [
      ['01', 'Dodaj CV', 'Prześlij PDF lub DOCX. Nie musisz tworzyć dokumentu od zera.'],
      [
        '02',
        'Wklej ofertę pracy',
        'CVKA przeanalizuje wymagania stanowiska i porówna je z Twoim doświadczeniem.',
      ],
      [
        '03',
        'Pobierz dopasowane CV',
        'Sprawdź zaproponowane zmiany, edytuj dokument i pobierz PDF.',
      ],
    ],
    featuresTitle: 'Wszystko, czego potrzebujesz do pracy nad CV.',
    features: [
      ['Dopasowanie AI', 'Przygotuj CV pod wymagania konkretnej oferty.'],
      ['Analiza ATS', 'Sprawdź słowa kluczowe i dopasowanie dokumentu.'],
      ['Edytor CV', 'Poprawiaj treść i wygląd w jednym miejscu.'],
      ['Audyt CV', 'Sprawdź jakość i czytelność swojego dokumentu.'],
    ],
    featurePreview: 'Podgląd funkcji',
    pricingEyebrow: 'Cennik',
    pricingTitle: (
      <>
        Zacznij za darmo.
        <br />
        Wybierz pakiet jednorazowy lub plan miesięczny.
      </>
    ),
    uses: 'dopasowań',
    perUse: 'za jedno dopasowanie',
    bestValue: 'Bestseller',
    oneTime: 'Pakiet jednorazowy.',
    monthlyPlansNote:
      'Potrzebujesz większej puli? Sprawdź plany Plus i Pro z miesięcznym limitem dopasowań.',
    monthlyPlansAction: 'Zobacz plany miesięczne',
    buy: 'Kup teraz',
    freeNote: 'Na start. Bez abonamentu.',
    freeAction: 'Zacznij za darmo',
    finalTitle: 'Nie wysyłaj wszędzie tego samego CV.',
    finalDescription:
      'Dopasuj dokument do kolejnej oferty i pokaż pracodawcy doświadczenie, którego szuka.',
    finalAction: 'Dopasuj swoje CV',
  },
  en: {
    language: 'Page language',
    headline: (
      <>
        One <span className="hero-keyword">CV</span> does not fit every{' '}
        <span className="hero-keyword">job.</span>
      </>
    ),
    heroDescription: [
      <>
        Tailor your CV to a <span className="hero-keyword">specific role</span> with{' '}
        <span className="hero-keyword">AI</span>.
      </>,
      <>Add your document, paste a job listing, and get a version ready for review.</>,
    ],
    action: 'Tailor your CV for free',
    heroNote: (
      <>
        <span className="hero-keyword">3 free</span> tailorings to get started.
      </>
    ),
    stepsTitle: 'How does it work?',
    steps: [
      ['01', 'Add your CV', 'Upload a PDF or DOCX. You do not need to start from scratch.'],
      [
        '02',
        'Paste the job listing',
        'CVKA analyzes the role requirements and compares them with your experience.',
      ],
      [
        '03',
        'Download your tailored CV',
        'Review suggested changes, edit your document, and download the PDF.',
      ],
    ],
    featuresTitle: 'Everything you need to work on your CV.',
    features: [
      ['AI tailoring', 'Prepare your CV for the requirements of a specific job.'],
      ['ATS analysis', 'Check keywords and how well your document matches.'],
      ['CV editor', 'Improve your content and layout in one place.'],
      ['CV audit', 'Check the quality and readability of your document.'],
    ],
    featurePreview: 'Feature preview',
    pricingEyebrow: 'Pricing',
    pricingTitle: 'Start free. Choose one-time packs or a monthly plan.',
    uses: 'tailorings',
    perUse: 'per tailoring',
    bestValue: 'Bestseller',
    oneTime: 'One-time pack.',
    monthlyPlansNote:
      'Need a larger allowance? View the Plus and Pro plans with monthly tailoring limits.',
    monthlyPlansAction: 'View monthly plans',
    buy: 'Buy now',
    freeNote: 'A head start. No subscription.',
    freeAction: 'Start for free',
    finalTitle: 'Do not send the same CV everywhere.',
    finalDescription:
      'Tailor your document to your next job and show the employer the experience they are looking for.',
    finalAction: 'Tailor your CV',
  },
} as const;

const packageOptions = [
  { count: 3, price: 0, featured: false, free: true },
  { count: 10, price: 4.99, featured: false },
  { count: 20, price: 8.99, featured: false },
  { count: 50, price: 19.99, featured: true },
] as const;

const featureScreenshots = [
  '/features/ai-tailoring.webp',
  '/features/ats-analysis.webp',
  '/features/cv-editor.webp',
  '/features/cv-audit.webp',
] as const;

function Reveal({
  children,
  delay = 0,
  animateOnScroll = true,
  className,
  fromY = '100%',
}: {
  children: ReactNode;
  delay?: number;
  animateOnScroll?: boolean;
  className?: string;
  fromY?: string;
}) {
  const wrapperRef = useRef<HTMLDivElement>(null);
  const reduceMotion = useReducedMotion() ?? false;

  useLayoutEffect(() => {
    const wrapper = wrapperRef.current;
    if (!wrapper) return;
    const markedElements = wrapper.querySelectorAll<HTMLElement>('[data-reveal-item]');
    const elements = markedElements.length
      ? Array.from(markedElements)
      : Array.from(wrapper.children);
    if (reduceMotion) {
      gsap.set(elements, { clearProps: 'all' });
      return;
    }
    const context = gsap.context(() => {
      gsap.set(elements, { y: fromY, opacity: 0 });
      gsap.to(elements, {
        y: '0%',
        opacity: 1,
        duration: 1,
        stagger: 0.12,
        delay,
        ease: 'power4.out',
        ...(animateOnScroll
          ? { scrollTrigger: { trigger: wrapper, start: 'top 90%', once: true } }
          : {}),
      });
    }, wrapper);
    return () => context.revert();
  }, [animateOnScroll, delay, fromY, reduceMotion]);

  return (
    <div ref={wrapperRef} className={className} data-copy-wrapper>
      {children}
    </div>
  );
}

function AnimatedLink({ label, delay = 0 }: { label: string; delay?: number }) {
  const buttonRef = useRef<HTMLAnchorElement>(null);
  const reduceMotion = useReducedMotion() ?? false;

  useLayoutEffect(() => {
    const button = buttonRef.current;
    if (!button) return;
    const text = button.querySelector<HTMLElement>('.button-text');
    if (!text) return;
    if (reduceMotion) {
      gsap.set([button, text], { clearProps: 'all' });
      return;
    }
    gsap.set(button, { scale: 0, transformOrigin: 'center' });
    gsap.set(text, { y: '100%', opacity: 0 });
    const timeline = gsap.timeline({ delay });
    timeline.to(button, { scale: 1, duration: 0.45, ease: 'back.out(1.7)' });
    timeline.to(text, { y: '0%', opacity: 1, duration: 0.55, ease: 'power4.out' }, '<0.05');
    return () => {
      timeline.kill();
    };
  }, [delay, label, reduceMotion]);

  return (
    <Link className="btn landing-action" href="/login" ref={buttonRef}>
      <span className="button-text">{label}</span>
    </Link>
  );
}

export default function LandingPage() {
  const { uiLanguage, setUiLanguage } = useLanguage();
  const [hoveredFeature, setHoveredFeature] = useState<number | null>(null);
  const [previewFeature, setPreviewFeature] = useState<number | null>(null);
  const updateFeature = useCallback((index: number | null) => {
    if (index !== null) setPreviewFeature(index);
    setHoveredFeature(index);
  }, []);
  const hoverIntentTimerRef = useRef<number | null>(null);
  const lastPointerPositionRef = useRef<{ x: number; y: number } | null>(null);
  const lastPointerTypeRef = useRef<string | null>(null);
  const featurePanelRef = useRef<HTMLDivElement>(null);
  const reduceMotion = useReducedMotion() ?? false;
  const language = uiLanguage === 'en' ? 'en' : 'pl';
  const text = copy[language];
  const formatter = new Intl.NumberFormat(language === 'pl' ? 'pl-PL' : 'en-GB', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

  useEffect(() => {
    if (hoveredFeature === null) return;

    const scrollTimer = window.setTimeout(
      () => {
        const featurePanel = featurePanelRef.current;
        if (!featurePanel) return;

        const rect = featurePanel.getBoundingClientRect();
        if (rect.height === 0) return;

        const fitsViewport = rect.height <= window.innerHeight - 48;
        const scrollOffset = fitsViewport
          ? rect.top + rect.height / 2 - window.innerHeight / 2
          : rect.top - 24;
        if (Math.abs(scrollOffset) < 72) return;

        const maxScroll = document.documentElement.scrollHeight - window.innerHeight;
        const top = Math.max(0, Math.min(window.scrollY + scrollOffset, maxScroll));
        window.scrollTo({ top, behavior: reduceMotion ? 'auto' : 'smooth' });
      },
      reduceMotion ? 0 : 520
    );

    return () => window.clearTimeout(scrollTimer);
  }, [hoveredFeature, reduceMotion]);

  useEffect(() => {
    if (hoveredFeature === null) return;

    const handlePointerMove = (event: PointerEvent) => {
      if (event.pointerType === 'touch') return;

      const previousPosition = lastPointerPositionRef.current;
      const pointerMoved =
        previousPosition === null ||
        Math.abs(event.clientX - previousPosition.x) > 0.5 ||
        Math.abs(event.clientY - previousPosition.y) > 0.5;
      lastPointerPositionRef.current = { x: event.clientX, y: event.clientY };
      if (!pointerMoved) return;

      const target = event.target instanceof Element ? event.target.closest('.fact') : null;
      if (!target) {
        updateFeature(null);
        return;
      }

      const features = featurePanelRef.current?.querySelectorAll('.fact');
      const targetIndex = features ? Array.from(features).indexOf(target) : -1;
      updateFeature(targetIndex < 0 ? null : targetIndex);
    };

    const handleTouchStart = (event: PointerEvent) => {
      if (event.pointerType !== 'touch') return;
      const target = event.target instanceof Element ? event.target.closest('.fact') : null;
      if (!target) updateFeature(null);
    };

    window.addEventListener('pointermove', handlePointerMove);
    window.addEventListener('pointerdown', handleTouchStart);

    return () => {
      window.removeEventListener('pointermove', handlePointerMove);
      window.removeEventListener('pointerdown', handleTouchStart);
    };
  }, [hoveredFeature, updateFeature]);

  return (
    <div className="cvkaLanding">
      <div className="languageDock">
        <div className="language" role="group" aria-label={text.language}>
          <button
            type="button"
            aria-pressed={language === 'pl'}
            onClick={() => setUiLanguage('pl')}
          >
            PL
          </button>
          <span aria-hidden="true">/</span>
          <button
            type="button"
            aria-pressed={language === 'en'}
            onClick={() => setUiLanguage('en')}
          >
            EN
          </button>
        </div>
      </div>
      <main>
        <section className="hero">
          <BlindingLight placement="hero" />
          <div className="hero-intro">
            <div className="container">
              <div className="hero-content">
                <div className="hero-header">
                  <Reveal animateOnScroll={false} delay={0.1} fromY="-100%">
                    <h1>{text.headline}</h1>
                  </Reveal>
                </div>
              </div>
            </div>
            <div className="hero-actions">
              <Reveal animateOnScroll={false} delay={0.8} fromY="-100%">
                <p className="hero-description" data-reveal-item>
                  {text.heroDescription[0]}
                </p>
                <p className="hero-description" data-reveal-item>
                  {text.heroDescription[1]}
                </p>
              </Reveal>
              <AnimatedLink label={text.action} delay={1.25} />
              <Reveal animateOnScroll={false} delay={1.5} fromY="-100%">
                <p className="hero-note">{text.heroNote}</p>
              </Reveal>
            </div>
          </div>
          <div className="hero-how" id="jak-to-dziala">
            <div className="container">
              <div className="hero-how-header">
                <Reveal delay={0.1}>
                  <h2>{text.stepsTitle}</h2>
                </Reveal>
              </div>
              <div className="how-steps">
                {text.steps.map(([number, title, description], index) => (
                  <Reveal className="how-step-reveal" delay={index * 0.1} key={number}>
                    <article className="how-step">
                      <span className="how-step-number">{number}</span>
                      <h3>{title}</h3>
                      <p>{description}</p>
                    </article>
                  </Reveal>
                ))}
              </div>
            </div>
          </div>
        </section>

        <section className="more-facts">
          <div className="container">
            <Reveal>
              <h2 className="more-facts-title">{text.featuresTitle}</h2>
            </Reveal>
            <div
              className={`more-facts-items${hoveredFeature === null ? '' : ' is-expanded'}`}
              ref={featurePanelRef}
            >
              {text.features.map(([title, description], index) => (
                <button
                  type="button"
                  className={`fact${hoveredFeature === index ? ' is-active' : ''}`}
                  key={title}
                  aria-expanded={hoveredFeature === index}
                  aria-controls="feature-video-slot"
                  onPointerEnter={(event) => {
                    lastPointerTypeRef.current = event.pointerType;
                    if (event.pointerType === 'touch') return;
                    lastPointerPositionRef.current = {
                      x: event.clientX,
                      y: event.clientY,
                    };
                    if (hoverIntentTimerRef.current !== null) {
                      window.clearTimeout(hoverIntentTimerRef.current);
                    }
                    if (hoveredFeature !== null) {
                      updateFeature(index);
                      return;
                    }
                    hoverIntentTimerRef.current = window.setTimeout(() => {
                      hoverIntentTimerRef.current = null;
                      updateFeature(index);
                    }, 150);
                  }}
                  onPointerMove={(event) => {
                    lastPointerTypeRef.current = event.pointerType;
                    lastPointerPositionRef.current = {
                      x: event.clientX,
                      y: event.clientY,
                    };
                  }}
                  onPointerLeave={() => {
                    if (hoverIntentTimerRef.current !== null) {
                      window.clearTimeout(hoverIntentTimerRef.current);
                      hoverIntentTimerRef.current = null;
                    }
                  }}
                  onFocus={() => {
                    if (lastPointerTypeRef.current !== 'touch') updateFeature(index);
                  }}
                  onBlur={(event) => {
                    const nextTarget = event.relatedTarget;
                    if (!(nextTarget instanceof Element) || !nextTarget.closest('.fact')) {
                      updateFeature(null);
                    }
                  }}
                  onClick={() => {
                    if (
                      lastPointerTypeRef.current !== 'touch' &&
                      !window.matchMedia('(hover: none), (pointer: coarse)').matches
                    ) {
                      return;
                    }
                    if (hoverIntentTimerRef.current !== null) {
                      window.clearTimeout(hoverIntentTimerRef.current);
                      hoverIntentTimerRef.current = null;
                    }
                    updateFeature(hoveredFeature === index ? null : index);
                  }}
                >
                  <Reveal delay={index * 0.1}>
                    <h2>{title}</h2>
                    <p>{description}</p>
                  </Reveal>
                </button>
              ))}
              <div
                className="feature-video-slot"
                id="feature-video-slot"
                role="region"
                aria-hidden={hoveredFeature === null}
                aria-label={
                  hoveredFeature === null
                    ? undefined
                    : `${text.featurePreview}: ${text.features[hoveredFeature][0]}`
                }
              >
                {previewFeature !== null && (
                  <Image
                    className="feature-video-screen"
                    src={featureScreenshots[previewFeature]}
                    width={1600}
                    height={900}
                    alt={`${text.featurePreview}: ${text.features[previewFeature][0]}`}
                  />
                )}
              </div>
            </div>
          </div>
        </section>

        <section className="cvka-pricing" id="cennik">
          <div className="cvka-pricing-heading">
            <p>{text.pricingEyebrow}</p>
            <Reveal delay={0.1}>
              <h2>{text.pricingTitle}</h2>
            </Reveal>
          </div>
          <div className="cvka-pricing-grid">
            {packageOptions.map((option, index) => {
              const price = formatter.format(option.price);
              const unit = formatter.format(option.price / option.count);
              return (
                <Reveal className="cvka-price-card-reveal" delay={index * 0.1} key={option.count}>
                  <article
                    className={`cvka-price-card${option.featured ? ' cvka-price-card-featured' : ''}${'free' in option && option.free ? ' cvka-price-card-free' : ''}`}
                  >
                    <div>
                      <div className="cvka-price-card-top">
                        <h3>
                          {option.count} {text.uses}
                        </h3>
                      </div>
                      {option.featured && (
                        <span className="cvka-price-card-ribbon">{text.bestValue}</span>
                      )}
                      <div className="cvka-price-card-price">{price} zł</div>
                      <p className="cvka-price-card-note">
                        {unit} zł {text.perUse}
                      </p>
                    </div>
                    <div>
                      <p>{'free' in option && option.free ? text.freeNote : text.oneTime}</p>
                      {'free' in option && option.free ? (
                        <Link className="btn" href="/login">
                          <span className="button-text">{text.freeAction}</span>
                        </Link>
                      ) : (
                        <button className="btn" type="button" disabled>
                          <span className="button-text">{text.buy}</span>
                        </button>
                      )}
                    </div>
                  </article>
                </Reveal>
              );
            })}
          </div>
          <div className="cvka-monthly-plans-note">
            <p>{text.monthlyPlansNote}</p>
            <Link className="btn" href="/login">
              <span className="button-text">{text.monthlyPlansAction}</span>
            </Link>
          </div>
        </section>

        <section className="final-cta">
          <div className="container">
            <Reveal>
              <h2>{text.finalTitle}</h2>
              <p>{text.finalDescription}</p>
              <AnimatedLink label={text.finalAction} delay={0.55} />
            </Reveal>
          </div>
        </section>
      </main>
    </div>
  );
}
