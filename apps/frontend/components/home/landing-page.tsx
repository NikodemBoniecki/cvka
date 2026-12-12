'use client';

import Image from 'next/image';
import Link from 'next/link';
import { useLayoutEffect, useRef, type ReactNode } from 'react';
import { ArrowRight } from '@phosphor-icons/react';
import gsap from 'gsap';
import { CustomEase } from 'gsap/CustomEase';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { useReducedMotion } from 'motion/react';
import { useLanguage } from '@/lib/context/language-context';
import './landing-page.css';

gsap.registerPlugin(ScrollTrigger, CustomEase);
CustomEase.create('hop', '0.9, 0, 0.1, 1');

const copy = {
  pl: {
    language: 'Język strony',
    headline: ['CV dopasowane do oferty.', 'Zwiększ swoje szanse.'],
    action: 'Otwórz',
    stats: [
      ['01', 'Wybierz swoje CV', 'Zacznij od dokumentu, który już masz.'],
      ['02', 'Wklej link do oferty pracy', 'CVKA pobierze opis stanowiska z ogłoszenia.'],
      ['03', 'Sprawdź swoje dopasowane CV', 'Przejrzyj gotowy dokument i pobierz go jako PDF.'],
    ],
    statement:
      'Dobre CV pokazuje, dlaczego pasujesz do konkretnej roli. CVKA pomaga dopasować dokument do wymagań oferty, a decyzje zostawia Tobie.',
    how: 'Jak działa CVKA',
    body: 'Zaczynasz od swojej oferty. Wybierasz CV, ustawiasz zakres zmian i sprawdzasz gotowy dokument.',
    tags: ['Twoje CV', 'Oferta pracy', 'Twoje decyzje', 'Gotowy dokument', 'PDF', 'Bez abonamentu'],
    factsTitle: ['Co dostajesz ', 'bezpłatnie'],
    facts: [
      'Kreator CV',
      'Analiza ATS',
      '3 Darmowe dopasowania',
      'Audyt CV',
      'Wszystko w jednym miejscu',
    ],
    pricingEyebrow: 'Pakiety jednorazowe',
    pricingTitle: 'Zacznij za darmo. Dokup użycia, kiedy ich potrzebujesz.',
    pricingIntro: 'Każde konto zaczyna od trzech bezpłatnych dopasowań na używanym urządzeniu.',
    uses: 'dopasowań CV',
    perUse: 'za jedno dopasowanie',
    bestValue: 'Najniższy koszt użycia',
    oneTime: 'Jednorazowy zakup. Bez abonamentu.',
    buy: 'Kup teraz',
    buySoon: 'Zakup pakietów będzie dostępny wkrótce.',
  },
  en: {
    language: 'Page language',
    headline: ['A CV tailored to the job.', 'Improve your chances.'],
    action: 'Open',
    stats: [
      ['01', 'Choose your CV', 'Start with a document you already have.'],
      ['02', 'Paste a job link', 'CVKA imports the job description for you.'],
      ['03', 'Review your tailored CV', 'Check the finished document and download it as a PDF.'],
    ],
    statement:
      'A good CV shows why you fit a specific role. CVKA helps tailor your document to the job requirements and leaves every decision to you.',
    how: 'How CVKA works',
    body: 'Start with a job listing. Choose a CV, set the scope of changes, and review the finished document.',
    tags: ['Your CV', 'Job listing', 'Your decisions', 'Ready document', 'PDF', 'No subscription'],
    factsTitle: ['What you get ', 'for free'],
    facts: [
      'CV Builder',
      'ATS Analysis',
      '3 Free Tailorings',
      'CV Audit',
      'Everything in One Place',
    ],
    pricingEyebrow: 'One-time packs',
    pricingTitle: 'Start for free. Add uses when you need them.',
    pricingIntro: 'Every account starts with three free tailorings on the device you use.',
    uses: 'CV tailorings',
    perUse: 'per tailoring',
    bestValue: 'Lowest cost per use',
    oneTime: 'One-time purchase. No subscription.',
    buy: 'Buy now',
    buySoon: 'Pack purchases will be available soon.',
  },
} as const;

const packageOptions = [
  { count: 10, price: 4.99, featured: false },
  { count: 20, price: 8.99, featured: false },
  { count: 50, price: 19.99, featured: true },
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

  useLayoutEffect(() => {
    const wrapper = wrapperRef.current;
    if (!wrapper) return;
    const markedElements = wrapper.querySelectorAll<HTMLElement>('[data-reveal-item]');
    const elements = markedElements.length
      ? Array.from(markedElements)
      : Array.from(wrapper.children);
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
  }, [animateOnScroll, delay, fromY]);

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
    const circle = button.querySelector<HTMLElement>('.circle');
    const icon = button.querySelector<HTMLElement>('.icon');
    const text = button.querySelector<HTMLElement>('.button-text');
    if (!circle || !icon || !text) return;
    if (reduceMotion) {
      gsap.set([button, circle, icon, text], { clearProps: 'all' });
      gsap.set(circle, { scale: 1, opacity: 1 });
      gsap.set(icon, { x: 0, opacity: 1 });
      return;
    }
    gsap.set(button, { scale: 0, transformOrigin: 'center' });
    gsap.set(circle, { scale: 0, transformOrigin: 'center', opacity: 0 });
    gsap.set(icon, { opacity: 0, x: -20 });
    gsap.set(text, { y: '100%', opacity: 0 });
    const timeline = gsap.timeline({ delay });
    timeline.to(button, { scale: 1, duration: 0.45, ease: 'back.out(1.7)' });
    timeline.to(circle, { scale: 1, opacity: 1, duration: 0.35, ease: 'power3.out' }, '<0.05');
    timeline.to(icon, { opacity: 1, x: 0, duration: 0.35, ease: 'power3.out' }, '<0.05');
    timeline.to(text, { y: '0%', opacity: 1, duration: 0.55, ease: 'power4.out' }, '<0.05');
    return () => {
      timeline.kill();
    };
  }, [delay, label, reduceMotion]);

  return (
    <Link className="btn" href="/login" ref={buttonRef}>
      <span className="circle" aria-hidden="true" />
      <span className="icon" aria-hidden="true">
        <ArrowRight />
      </span>
      <span className="button-text">{label}</span>
    </Link>
  );
}

export default function LandingPage() {
  const { uiLanguage, setUiLanguage } = useLanguage();
  const language = uiLanguage === 'en' ? 'en' : 'pl';
  const text = copy[language];
  const formatter = new Intl.NumberFormat(language === 'pl' ? 'pl-PL' : 'en-GB', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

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
          <div className="hero-bg">
            <Image src="/cvka-landing/hero-workspace.webp" alt="" fill priority sizes="100vw" />
          </div>
          <div className="hero-gradient" />
          <div className="hero-logo">
            <Image src="/icon.svg" alt="CVKA" width={160} height={160} priority />
          </div>
          <div className="container">
            <div className="hero-content">
              <div className="hero-header">
                <Reveal animateOnScroll={false} delay={0.1} fromY="-100%">
                  <h1>
                    {text.headline.map((line) => (
                      <span data-reveal-item key={line}>
                        {line}
                      </span>
                    ))}
                  </h1>
                </Reveal>
              </div>
              <AnimatedLink label={text.action} delay={0.55} />
            </div>
          </div>
          <div className="hero-stats">
            <div className="container">
              {text.stats.map(([value, label, benefit], index) => (
                <article className="stat" key={value}>
                  <div className="stat-count">
                    <Reveal animateOnScroll={false} delay={0.95 + index * 0.25} fromY="-100%">
                      <h2>{value}</h2>
                    </Reveal>
                  </div>
                  <div className="stat-info">
                    <Reveal animateOnScroll={false} delay={1.08 + index * 0.25} fromY="-100%">
                      <p>{label}</p>
                      <p className="stat-benefit">{benefit}</p>
                    </Reveal>
                  </div>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="what-we-do">
          <div className="container">
            <div className="what-we-do-header">
              <Reveal delay={0.1}>
                <h1>
                  <span className="spacer">&nbsp;</span>
                  {text.statement}
                </h1>
              </Reveal>
            </div>
            <div className="what-we-do-content">
              <div className="what-we-do-col">
                <Reveal delay={0.1}>
                  <p>{text.how}</p>
                </Reveal>
                <Reveal delay={0.15}>
                  <p className="lg">{text.body}</p>
                </Reveal>
              </div>
              <div className="what-we-do-col">
                <div className="what-we-do-tags">
                  {text.tags.map((tag) => (
                    <div className="what-we-do-tag" key={tag}>
                      <h3>{tag}</h3>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </section>

        <section className="more-facts">
          <div className="container">
            <Reveal>
              <h2 className="more-facts-title">
                {text.factsTitle[0]}
                <strong>{text.factsTitle[1]}</strong>
              </h2>
            </Reveal>
            <div className="more-facts-items">
              {text.facts.map((fact, index) => (
                <div className="fact" key={fact}>
                  <Reveal delay={index * 0.1}>
                    <h2>{fact}</h2>
                  </Reveal>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section className="cvka-pricing" id="pakiety">
          <div className="cvka-pricing-heading">
            <p>{text.pricingEyebrow}</p>
            <Reveal delay={0.1}>
              <h2>{text.pricingTitle}</h2>
            </Reveal>
            <Reveal delay={0.15}>
              <p>{text.pricingIntro}</p>
            </Reveal>
          </div>
          <div className="cvka-pricing-grid">
            {packageOptions.map((option) => {
              const price = formatter.format(option.price);
              const unit = formatter.format(option.price / option.count);
              return (
                <article
                  className={`cvka-price-card${option.featured ? ' cvka-price-card-featured' : ''}`}
                  key={option.count}
                >
                  <div>
                    <div className="cvka-price-card-top">
                      <h3>
                        {option.count} {text.uses}
                      </h3>
                      {option.featured && <span>{text.bestValue}</span>}
                    </div>
                    <div className="cvka-price-card-price">{price} zł</div>
                    <p className="cvka-price-card-note">
                      {unit} zł {text.perUse}
                    </p>
                  </div>
                  <div>
                    <p>{text.oneTime}</p>
                    <button className="btn" type="button" disabled>
                      <span className="circle" />
                      <span className="icon">
                        <ArrowRight aria-hidden="true" />
                      </span>
                      <span className="button-text">{text.buy}</span>
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
          <p className="cvka-price-card-note" style={{ textAlign: 'center', marginTop: '1.5rem' }}>
            {text.buySoon}
          </p>
        </section>
      </main>
    </div>
  );
}
