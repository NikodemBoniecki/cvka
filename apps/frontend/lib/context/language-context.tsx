'use client';

import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import { locales, defaultLocale, localeNames, type Locale } from '@/i18n/config';

const UI_STORAGE_KEY = 'resume_matcher_ui_language';

interface LanguageContextValue {
  contentLanguage: 'pl';
  uiLanguage: Locale;
  isLoading: boolean;
  setUiLanguage: (lang: Locale) => void;
  languageNames: typeof localeNames;
  supportedLanguages: readonly Locale[];
}

const LanguageContext = createContext<LanguageContextValue | undefined>(undefined);

export function LanguageProvider({ children }: { children: React.ReactNode }) {
  const [uiLanguage, setUiLanguageState] = useState<Locale>(defaultLocale);
  const [isLoading, setIsLoading] = useState(true);

  // L-08: the root layout hardcodes lang="en-US" and, being a server component,
  // cannot know the user's choice — so every non-English locale was announced
  // to screen readers as English. Keep the document language in sync here.
  useEffect(() => {
    if (typeof document !== 'undefined') {
      document.documentElement.lang = uiLanguage;
    }
  }, [uiLanguage]);

  // The interface locale is local to this browser. Generated documents use
  // Polish server-side and no longer need a client-side language preference.
  useEffect(() => {
    try {
      const cachedUiLang = localStorage.getItem(UI_STORAGE_KEY);
      if (cachedUiLang && locales.includes(cachedUiLang as Locale)) {
        setUiLanguageState(cachedUiLang as Locale);
      }
      localStorage.removeItem('resume_matcher_content_language');
    } catch (error) {
      console.error('Failed to load UI language preference:', error);
    } finally {
      setIsLoading(false);
    }
  }, []);

  const setUiLanguage = useCallback((lang: Locale) => {
    if (!locales.includes(lang)) {
      console.error(`Unsupported UI language: ${lang}`);
      return;
    }
    setUiLanguageState(lang);
    localStorage.setItem(UI_STORAGE_KEY, lang);
  }, []);

  return (
    <LanguageContext.Provider
      value={{
        contentLanguage: 'pl',
        uiLanguage,
        isLoading,
        setUiLanguage,
        languageNames: localeNames,
        supportedLanguages: locales,
      }}
    >
      {children}
    </LanguageContext.Provider>
  );
}

export function useLanguage() {
  const context = useContext(LanguageContext);
  if (context === undefined) {
    throw new Error('useLanguage must be used within a LanguageProvider');
  }
  return context;
}
