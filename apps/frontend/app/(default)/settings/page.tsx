'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, m } from 'motion/react';
import {
  fetchLlmConfig,
  updateLlmConfig,
  testLlmConnection,
  fetchPromptConfig,
  updatePromptConfig,
  resetDatabase,
  PROVIDER_INFO,
  type LLMProvider,
  type LLMHealthCheck,
  type PromptOption,
  type ReasoningEffort,
} from '@/lib/api/config';
import { API_URL, apiFetch } from '@/lib/api/client';
import { CHATGPT_RETURN_OUTCOMES, type ChatGptReturnOutcome } from '@/lib/api/chatgpt';
import { ChatGptConnection } from '@/components/settings/chatgpt-connection';
import { useStatusCache } from '@/lib/context/status-cache';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Alert } from '@/components/ui/alert';
import { StatusIndicator } from '@/components/ui/status-indicator';
import { SegmentedControl } from '@/components/ui/segmented-control';
import { PageFrame } from '@/components/ui/page-frame';
import { PageHeader } from '@/components/ui/page-header';
import { SettingsSupportStrip } from '@/components/settings/community';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { Dropdown } from '@/components/ui/dropdown';
import {
  FloppyDisk,
  Key,
  Database,
  Pulse,
  SpinnerGap,
  Check,
  ArrowsClockwise,
  HardDrives,
  FileText,
  Briefcase,
  Clock,
  SlidersHorizontal,
  Globe,
  Trash,
  Warning,
} from '@phosphor-icons/react';
import { useLanguage } from '@/lib/context/language-context';
import { useTranslations } from '@/lib/i18n';
import { DURATION } from '@/lib/motion';
import { ATTACHMENT_DRAFT_STORAGE_PREFIX } from '@/lib/utils/attachment-draft-storage';
import { RESUME_DRAFT_STORAGE_PREFIX, safeStorage } from '@/lib/utils/resume-draft-storage';
import type { Locale } from '@/i18n/config';

type Status = 'idle' | 'loading' | 'saving' | 'saved' | 'error' | 'testing';

const ENABLED_LLM_PROVIDERS: LLMProvider[] = ['openrouter', 'chatgpt'];
const REASONING_EFFORT: ReasoningEffort = 'medium';

/**
 * The outcome the backend appends (`?chatgpt=`) when it sends the browser back
 * from OpenAI. Removed from the address bar so a reload does not repeat it.
 */
function takeChatGptReturn(): ChatGptReturnOutcome | null {
  const url = new URL(window.location.href);
  const value = url.searchParams.get('chatgpt');
  if (value === null) return null;
  url.searchParams.delete('chatgpt');
  window.history.replaceState(window.history.state, '', url.toString());
  return CHATGPT_RETURN_OUTCOMES.find((outcome) => outcome === value) ?? 'error';
}

const unwrapCodeBlock = (value?: string | null): string | null => {
  if (!value) return null;
  const trimmed = value.trim();
  if (!trimmed) return null;
  const fenced = trimmed.match(/^```[a-zA-Z0-9_-]*\n([\s\S]*?)\n```\s*$/);
  if (fenced) {
    return fenced[1]?.trimEnd() || null;
  }
  return trimmed;
};

const getHealthCheckMessage = (
  t: (key: string, params?: Record<string, string | number>) => string,
  baseKey: string,
  code?: string,
  fallback?: string
): string | null => {
  if (code) {
    const key = `${baseKey}.${code}`;
    const localized = t(key);
    return localized !== key ? localized : (fallback ?? code);
  }
  return fallback ?? null;
};

export default function SettingsPage() {
  const [status, setStatus] = useState<Status>('loading');
  const [error, setError] = useState<string | null>(null);

  // LLM Config state
  const [provider, setProvider] = useState<LLMProvider>('openrouter');
  const [model, setModel] = useState(PROVIDER_INFO.openrouter.defaultModel);
  const [sharedLlmConfig, setSharedLlmConfig] = useState(false);
  // Read once per mount (refs survive Strict Mode's effect replay).
  const chatGptReturnRef = useRef<ChatGptReturnOutcome | null | undefined>(undefined);
  const [chatGptReturn, setChatGptReturn] = useState<ChatGptReturnOutcome | null>(null);
  // `null` until the sign-in panel has checked: Save stays off until the account is connected.
  const [chatGptConnected, setChatGptConnected] = useState<boolean | null>(null);
  const readChatGptReturn = useCallback((): ChatGptReturnOutcome | null => {
    if (chatGptReturnRef.current === undefined) chatGptReturnRef.current = takeChatGptReturn();
    return chatGptReturnRef.current;
  }, []);

  // Use cached system status (loaded on app start, refreshes every 30 min)
  const {
    status: systemStatus,
    isLoading: statusLoading,
    lastFetched,
    refreshStatus,
  } = useStatusCache();

  // Health check result from manual test
  const [healthCheck, setHealthCheck] = useState<LLMHealthCheck | null>(null);

  const [promptConfigLoading, setPromptConfigLoading] = useState(false);
  const [promptOptions, setPromptOptions] = useState<PromptOption[]>([]);
  const [defaultPromptId, setDefaultPromptId] = useState('keywords');

  // Danger Zone state
  const [showResetDatabaseDialog, setShowResetDatabaseDialog] = useState(false);
  const [showSuccessDialog, setShowSuccessDialog] = useState(false);
  const [successMessage, setSuccessDialogMessage] = useState({ title: '', description: '' });
  const [isResetting, setIsResetting] = useState(false);

  // Language settings
  const {
    uiLanguage,
    setUiLanguage,
    languageNames,
    supportedLanguages,
    isLoading: languageLoading,
  } = useLanguage();

  // Translations
  const { t } = useTranslations();
  const providerInfo = PROVIDER_INFO[provider];
  const fallbackPromptOptions = useMemo<PromptOption[]>(
    () => [
      {
        id: 'nudge',
        label: t('tailor.promptOptions.nudge.label'),
        description: t('tailor.promptOptions.nudge.description'),
      },
      {
        id: 'keywords',
        label: t('tailor.promptOptions.keywords.label'),
        description: t('tailor.promptOptions.keywords.description'),
      },
      {
        id: 'full',
        label: t('tailor.promptOptions.full.label'),
        description: t('tailor.promptOptions.full.description'),
      },
      {
        id: 'heavy',
        label: t('tailor.promptOptions.heavy.label'),
        description: t('tailor.promptOptions.heavy.description'),
      },
      {
        id: 'heavy_plus',
        label: t('tailor.promptOptions.heavy_plus.label'),
        description: t('tailor.promptOptions.heavy_plus.description'),
      },
    ],
    [t]
  );
  const promptOptionOverrides = useMemo<Record<string, { label: string; description: string }>>(
    () => ({
      nudge: {
        label: t('tailor.promptOptions.nudge.label'),
        description: t('tailor.promptOptions.nudge.description'),
      },
      keywords: {
        label: t('tailor.promptOptions.keywords.label'),
        description: t('tailor.promptOptions.keywords.description'),
      },
      full: {
        label: t('tailor.promptOptions.full.label'),
        description: t('tailor.promptOptions.full.description'),
      },
      heavy: {
        label: t('tailor.promptOptions.heavy.label'),
        description: t('tailor.promptOptions.heavy.description'),
      },
      heavy_plus: {
        label: t('tailor.promptOptions.heavy_plus.label'),
        description: t('tailor.promptOptions.heavy_plus.description'),
      },
    }),
    [t]
  );
  const localizedPromptOptions = useMemo(() => {
    const options = promptOptions.length ? promptOptions : fallbackPromptOptions;
    return options.map((option) => {
      const override = promptOptionOverrides[option.id];
      return override ? { ...option, ...override } : option;
    });
  }, [promptOptions, fallbackPromptOptions, promptOptionOverrides]);
  const healthDetailItems = useMemo(() => {
    if (!healthCheck) return [];

    return [
      {
        key: 'testPrompt',
        label: t('settings.llmConfiguration.testPromptLabel'),
        value: unwrapCodeBlock(healthCheck.test_prompt),
      },
      {
        key: 'modelOutput',
        label: t('settings.llmConfiguration.modelOutputLabel'),
        value: unwrapCodeBlock(healthCheck.model_output),
      },
      {
        key: 'reasoningContent',
        label: t('settings.llmConfiguration.reasoningContentLabel'),
        value: unwrapCodeBlock(healthCheck.reasoning_content),
      },
      {
        key: 'errorDetail',
        label: t('settings.llmConfiguration.errorDetailLabel'),
        value: unwrapCodeBlock(healthCheck.error_detail),
      },
    ].filter((item) => item.value);
  }, [healthCheck, t]);
  const healthCheckError = useMemo(() => {
    if (!healthCheck) return null;
    return getHealthCheckMessage(
      t,
      'settings.llmConfiguration.healthErrors',
      healthCheck.error_code,
      healthCheck.error
    );
  }, [healthCheck, t]);
  const healthCheckWarning = useMemo(() => {
    if (!healthCheck) return null;
    return getHealthCheckMessage(
      t,
      'settings.llmConfiguration.healthWarnings',
      healthCheck.warning_code,
      healthCheck.warning
    );
  }, [healthCheck, t]);

  // Load LLM config and feature config on mount
  useEffect(() => {
    let cancelled = false;

    async function loadConfig() {
      const returnedFromChatGpt = readChatGptReturn();
      if (returnedFromChatGpt) setChatGptReturn(returnedFromChatGpt);
      try {
        const [llmConfig, promptConfig, authModeResponse] = await Promise.all([
          fetchLlmConfig().catch(() => null),
          fetchPromptConfig().catch(() => null),
          apiFetch('/auth/providers', { cache: 'no-store' }, 15_000).catch(() => null),
        ]);

        if (cancelled) return;

        if (authModeResponse?.ok) {
          const authMode = (await authModeResponse.json()) as { auth_required?: boolean };
          setSharedLlmConfig(authMode.auth_required === true);
        }

        if (llmConfig) {
          const providerFromBackend = llmConfig.provider;
          const safeProvider: LLMProvider = ENABLED_LLM_PROVIDERS.includes(providerFromBackend)
            ? providerFromBackend
            : 'openrouter';
          // Return from ChatGPT sign-in directly to its connection panel.
          const activeProvider: LLMProvider = returnedFromChatGpt ? 'chatgpt' : safeProvider;
          setProvider(activeProvider);
          setModel(
            returnedFromChatGpt
              ? PROVIDER_INFO.chatgpt.defaultModel
              : safeProvider === 'openrouter'
                ? PROVIDER_INFO.openrouter.defaultModel
                : llmConfig.model || PROVIDER_INFO.chatgpt.defaultModel
          );
          if (!ENABLED_LLM_PROVIDERS.includes(providerFromBackend)) {
            setError(t('settings.errors.unknownProvider', { provider: providerFromBackend }));
          }
        }

        if (promptConfig) {
          setPromptOptions(promptConfig.prompt_options || []);
          setDefaultPromptId(promptConfig.default_prompt_id || 'keywords');
        }

        setStatus('idle');
      } catch (err) {
        console.error('Failed to load settings', err);
        if (!cancelled) {
          setError(t('settings.errors.unableToConnectBackend'));
          setStatus('error');
        }
      }
    }

    void loadConfig();
    return () => {
      cancelled = true;
    };
  }, [t, readChatGptReturn]);

  const handleProviderChange = (newProvider: LLMProvider) => {
    if (!ENABLED_LLM_PROVIDERS.includes(newProvider) || newProvider === provider) return;
    switchProvider(newProvider);
  };

  const switchProvider = (newProvider: LLMProvider) => {
    setProvider(newProvider);
    setModel(PROVIDER_INFO[newProvider].defaultModel);
  };

  const handleSave = async () => {
    setStatus('saving');
    setError(null);
    setHealthCheck(null);
    try {
      await updateLlmConfig({
        provider,
        model: model.trim() || PROVIDER_INFO[provider].defaultModel,
        reasoning_effort: REASONING_EFFORT,
      });
      await refreshStatus();
      setStatus('saved');
      setTimeout(() => setStatus('idle'), 2000);
    } catch (err) {
      console.error('Failed to save config', err);
      setError((err as Error).message || t('settings.errors.unableToSaveConfiguration'));
      setStatus('error');
    }
  };

  const handleTestConnection = async () => {
    setStatus('testing');
    setError(null);
    setHealthCheck(null);
    try {
      const result = await testLlmConnection(
        sharedLlmConfig
          ? undefined
          : {
              provider,
              model: model.trim() || PROVIDER_INFO[provider].defaultModel,
              reasoning_effort: REASONING_EFFORT,
            }
      );
      setHealthCheck(result);
      setStatus('idle');
    } catch (err) {
      console.error('Failed to test connection', err);
      setHealthCheck({ healthy: false, provider, model, error: (err as Error).message });
      setStatus('idle');
    }
  };

  const handlePromptConfigChange = async (value: string) => {
    setPromptConfigLoading(true);
    setError(null);
    try {
      const updated = await updatePromptConfig({ default_prompt_id: value });
      setDefaultPromptId(updated.default_prompt_id);
      if (updated.prompt_options?.length) setPromptOptions(updated.prompt_options);
    } catch (err) {
      console.error('Failed to update prompt config', err);
      setError((err as Error).message || t('settings.errors.unableToSaveConfiguration'));
    } finally {
      setPromptConfigLoading(false);
    }
  };

  // Handle Reset Database
  const handleResetDatabase = async () => {
    setIsResetting(true);
    try {
      await resetDatabase();

      // Clear all related localStorage keys. Routed through safeStorage so a
      // context where storage throws (enterprise policy, iframe) cannot abort
      // the reset flow *after* the server-side wipe has already succeeded.
      safeStorage.remove('master_resume_id');
      safeStorage.remove('resume_builder_draft');
      try {
        Object.keys(localStorage)
          .filter(
            (key) =>
              key.startsWith(RESUME_DRAFT_STORAGE_PREFIX) ||
              key.startsWith(ATTACHMENT_DRAFT_STORAGE_PREFIX)
          )
          .forEach((key) => safeStorage.remove(key));
      } catch {
        // Enumerating localStorage can throw for the same reasons; the scoped
        // drafts simply stay until their TTL expires.
      }
      safeStorage.remove('resume_builder_settings');

      // Refresh status to show empty counts
      await refreshStatus();
      // Clear health check as context is lost
      setHealthCheck(null);
      setError(null);
      setSuccessDialogMessage({
        title: t('common.success'),
        description: t('common.databaseReset'),
      });
      setShowSuccessDialog(true);
    } catch (err) {
      console.error('Failed to reset database', err);
      setError(t('settings.errors.failedToResetDatabase'));
    } finally {
      setIsResetting(false);
      setShowResetDatabaseDialog(false);
    }
  };

  // Format last fetched time for display
  const formatLastFetched = () => {
    if (!lastFetched) return t('settings.systemStatus.lastFetched.never');
    // oxlint-disable-next-line react/purity -- relative "last fetched" label must read the clock
    const now = new Date();
    const diff = Math.floor((now.getTime() - lastFetched.getTime()) / 1000);
    if (diff < 60) return t('settings.systemStatus.lastFetched.justNow');
    if (diff < 3600)
      return t('settings.systemStatus.lastFetched.minutesAgo', { minutes: Math.floor(diff / 60) });
    return t('settings.systemStatus.lastFetched.hoursAgo', { hours: Math.floor(diff / 3600) });
  };

  const chatGptSaveBlocked = provider === 'chatgpt' && chatGptConnected !== true;
  // The Save label swaps only between these three states; keying the swap on
  // `status` itself would crossfade an unchanged label on loading/testing.
  const saveState = status === 'saving' ? 'saving' : status === 'saved' ? 'saved' : 'idle';

  return (
    <>
      <PageFrame width="narrow">
        <PageHeader>
          <PageHeader.Back href="/dashboard">{t('common.back')}</PageHeader.Back>
          <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-4">
            <div>
              <PageHeader.Title>{t('settings.title')}</PageHeader.Title>
            </div>
            <SettingsSupportStrip />
          </div>
        </PageHeader>

        <div className="px-8 py-8 md:px-12 space-y-8">
          {/* API Key Not Configured Warning */}
          {!statusLoading && systemStatus && !systemStatus.llm_configured && (
            <Alert tone="warning">
              <StatusIndicator tone="warning" live={false}>
                {t('settings.setupRequired.title')}
              </StatusIndicator>
              <p className="mt-2">{t('settings.setupRequired.description')}</p>
            </Alert>
          )}

          {/* System Status Panel */}
          <section className="space-y-4">
            <div className="flex items-center justify-between border-b border-panel-hover pb-2">
              <div className="flex items-center gap-3">
                <div className="flex items-center gap-2">
                  <Pulse className="w-4 h-4" />
                  <h2 className="font-serif text-xl font-bold text-ink text-balance">
                    {t('settings.systemStatus.title')}
                  </h2>
                </div>
                {lastFetched && (
                  <span className="font-mono text-xs text-steel flex items-center gap-1">
                    <Clock className="size-4" />
                    {formatLastFetched()}
                  </span>
                )}
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={refreshStatus}
                disabled={statusLoading}
                className="gap-1 text-xs"
              >
                <ArrowsClockwise className={statusLoading ? 'animate-spin' : undefined} />
                {t('settings.systemStatus.refresh')}
              </Button>
            </div>

            {statusLoading ? (
              <div className="flex items-center justify-center p-8">
                <SpinnerGap className="w-6 h-6 animate-spin text-steel" />
              </div>
            ) : !systemStatus ? (
              <Alert tone="error" title={t('settings.systemStatus.unableToConnect')}>
                <p>{t('settings.systemStatus.expectedAt', { apiUrl: API_URL })}</p>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={refreshStatus}
                  className="mt-3"
                >
                  <ArrowsClockwise aria-hidden="true" />
                  {t('common.retry')}
                </Button>
              </Alert>
            ) : (
              // @container so the status cards adapt to the section width
              // rather than the viewport — useful when the settings page is
              // shown alongside a sidebar or in a split view.
              <div className="@container">
                <div className="grid grid-cols-2 @3xl:grid-cols-4 gap-4">
                  {/* LLM Status */}
                  <div className="border border-line bg-white p-4 shadow-sw-nested">
                    <div className="flex items-center gap-2 mb-2">
                      <HardDrives className="w-4 h-4 text-steel" />
                      <span className="font-mono text-xs uppercase text-steel">
                        {t('settings.statusCards.llm')}
                      </span>
                    </div>
                    <StatusIndicator tone={systemStatus.llm_healthy ? 'ready' : 'error'}>
                      {systemStatus.llm_healthy
                        ? t('settings.statusValues.healthy')
                        : t('settings.statusValues.offline')}
                    </StatusIndicator>
                  </div>

                  {/* Database Status */}
                  <div className="border border-line bg-white p-4 shadow-sw-nested">
                    <div className="flex items-center gap-2 mb-2">
                      <Database className="w-4 h-4 text-steel" />
                      <span className="font-mono text-xs uppercase text-steel">
                        {t('settings.statusCards.database')}
                      </span>
                    </div>
                    <StatusIndicator tone="ready">
                      {t('settings.statusValues.connected')}
                    </StatusIndicator>
                  </div>

                  {/* Resumes Count */}
                  <div className="border border-line bg-white p-4 shadow-sw-nested">
                    <div className="flex items-center gap-2 mb-2">
                      <FileText className="w-4 h-4 text-steel" />
                      <span className="font-mono text-xs uppercase text-steel">
                        {t('settings.statusCards.resumes')}
                      </span>
                    </div>
                    <span className="font-mono text-2xl font-bold tabular-nums">
                      {systemStatus.database_stats.total_resumes}
                    </span>
                  </div>

                  {/* Jobs Count */}
                  <div className="border border-line bg-white p-4 shadow-sw-nested">
                    <div className="flex items-center gap-2 mb-2">
                      <Briefcase className="w-4 h-4 text-steel" />
                      <span className="font-mono text-xs uppercase text-steel">
                        {t('settings.statusCards.jobs')}
                      </span>
                    </div>
                    <span className="font-mono text-2xl font-bold tabular-nums">
                      {systemStatus.database_stats.total_jobs}
                    </span>
                  </div>
                </div>
              </div>
            )}

            {/* Additional Stats Row */}
            {systemStatus && (
              <div className="grid grid-cols-2 gap-4">
                <div className="border border-line bg-white p-4 shadow-sw-nested">
                  <div className="flex items-center gap-2 mb-2">
                    <span className="font-mono text-xs uppercase text-steel">
                      {t('settings.statusCards.jobMatches')}
                    </span>
                  </div>
                  <span className="font-mono text-2xl font-bold tabular-nums">
                    {systemStatus.database_stats.total_improvements}
                  </span>
                </div>
                <div className="border border-line bg-white p-4 shadow-sw-nested">
                  <div className="flex items-center gap-2 mb-2">
                    <FileText className="w-4 h-4 text-steel" />
                    <span className="font-mono text-xs uppercase text-steel">
                      {t('settings.statusCards.masterResume')}
                    </span>
                  </div>
                  {systemStatus.has_master_resume ? (
                    <StatusIndicator tone="ready">
                      {t('settings.statusValues.configured')}
                    </StatusIndicator>
                  ) : (
                    <StatusIndicator tone="warning">
                      {t('settings.statusValues.notSet')}
                    </StatusIndicator>
                  )}
                </div>
              </div>
            )}
          </section>

          {/* LLM Configuration */}
          <section className="space-y-6">
            <div className="flex items-center gap-2 border-b border-panel-hover pb-2">
              <Key className="w-4 h-4" />
              <h2 className="font-serif text-xl font-bold text-ink text-balance">
                {t('settings.llmConfigurationTitle')}
              </h2>
            </div>

            <div className="grid gap-6">
              <div className="space-y-2">
                <Label id="provider-label">{t('settings.providerLabel')}</Label>
                {sharedLlmConfig ? (
                  <p className="font-mono text-sm text-ink">{providerInfo.name}</p>
                ) : (
                  <SegmentedControl
                    aria-labelledby="provider-label"
                    size="sm"
                    className="grid grid-cols-2"
                    items={[
                      { value: 'openrouter', label: 'OpenRouter' },
                      { value: 'chatgpt', label: t('settings.llmConfiguration.chatgptShortName') },
                    ]}
                    value={provider}
                    onChange={handleProviderChange}
                  />
                )}
                <p className="text-xs text-steel font-mono">
                  {sharedLlmConfig
                    ? t('settings.llmConfiguration.sharedManaged')
                    : t('settings.llmConfiguration.selectedProvider', {
                        provider: providerInfo.name,
                      })}
                </p>
              </div>

              {provider === 'chatgpt' ? (
                <>
                  <ChatGptConnection
                    model={model}
                    onModelChange={setModel}
                    returnOutcome={chatGptReturn}
                    onConnectionChange={refreshStatus}
                    onStatusChange={setChatGptConnected}
                  />
                </>
              ) : (
                <>
                  <div className="space-y-2">
                    <Label htmlFor="model">{t('settings.llmConfiguration.modelLabel')}</Label>
                    <Input
                      id="model"
                      value={model}
                      readOnly
                      aria-readonly="true"
                      placeholder={providerInfo.defaultModel}
                      autoComplete="off"
                      spellCheck={false}
                      className="font-mono"
                    />
                    <p className="text-xs text-steel font-mono">
                      {t('settings.llmConfiguration.defaultModel', {
                        model: providerInfo.defaultModel,
                      })}
                    </p>
                  </div>
                </>
              )}

              {/* Action Buttons */}
              <div className="flex gap-4">
                {!sharedLlmConfig && (
                  <Button
                    type="button"
                    onClick={handleSave}
                    disabled={status === 'saving' || status === 'loading' || chatGptSaveBlocked}
                    aria-describedby={chatGptSaveBlocked ? 'chatgpt-save-hint' : undefined}
                    className="flex-1"
                  >
                    <AnimatePresence mode="wait" initial={false}>
                      <m.span
                        key={saveState}
                        className="inline-flex items-center gap-2"
                        initial={{ opacity: 0 }}
                        animate={{ opacity: 1, transition: { duration: DURATION.swap } }}
                        exit={{ opacity: 0, transition: { duration: DURATION.swap } }}
                      >
                        {saveState === 'saving' ? (
                          <>
                            <SpinnerGap aria-hidden="true" className="animate-spin" />
                            {t('common.saving')}
                          </>
                        ) : saveState === 'saved' ? (
                          <>
                            <Check />
                            {t('common.saved')}
                          </>
                        ) : (
                          <>
                            <FloppyDisk />
                            {t('common.save')}
                          </>
                        )}
                      </m.span>
                    </AnimatePresence>
                  </Button>
                )}
                <Button
                  type="button"
                  variant="outline"
                  onClick={handleTestConnection}
                  disabled={status === 'testing' || status === 'saving'}
                  className={sharedLlmConfig ? 'flex-1' : undefined}
                >
                  {status === 'testing' ? (
                    <>
                      <SpinnerGap aria-hidden="true" className="animate-spin" />
                      {t('common.checking')}
                    </>
                  ) : (
                    <>
                      <Pulse className="w-4 h-4" />
                      {t('settings.llmConfiguration.testConnection')}
                    </>
                  )}
                </Button>
              </div>

              {provider === 'chatgpt' && chatGptConnected === false && (
                <p id="chatgpt-save-hint" className="text-xs text-steel font-mono">
                  {t('settings.chatgpt.connectToSave')}
                </p>
              )}

              {/* Error Message */}
              {error && (
                <Alert tone="error" className="break-words">
                  {t('settings.llmConfiguration.errorPrefix', { error })}
                </Alert>
              )}

              {/* Health Check Result */}
              {healthCheck && (
                <Alert tone={healthCheck.healthy ? 'success' : 'error'} className="break-words">
                  <div className="mb-2">
                    <StatusIndicator tone={healthCheck.healthy ? 'ready' : 'error'} live={false}>
                      {healthCheck.healthy
                        ? t('settings.llmConfiguration.connectionSuccessful')
                        : t('settings.llmConfiguration.connectionFailed')}
                    </StatusIndicator>
                  </div>
                  <p className="font-mono text-xs text-ink-soft">
                    {t('settings.llmConfiguration.connectionDetails', {
                      provider: healthCheck.provider,
                      model: healthCheck.model,
                    })}
                  </p>
                  {healthCheckError && (
                    <p className="font-mono text-xs text-destructive mt-1 break-words">
                      {healthCheckError}
                    </p>
                  )}
                  {healthCheckWarning && (
                    <p className="font-mono text-xs text-warning-text mt-1 break-words">
                      {healthCheckWarning}
                    </p>
                  )}
                  {healthDetailItems.length > 0 && (
                    <div className="mt-3 space-y-3">
                      {healthDetailItems.map((item) =>
                        item.key === 'reasoningContent' ? (
                          <details key={item.key} className="group">
                            <summary className="cursor-pointer font-mono text-xs uppercase tracking-wider text-ink-soft hover:text-ink">
                              {item.label}
                            </summary>
                            <pre className="mt-1 whitespace-pre-wrap break-words rounded-lg border border-line bg-white p-3 font-mono text-xs text-ink-soft shadow-sw-nested">
                              {item.value}
                            </pre>
                          </details>
                        ) : (
                          <div key={item.key}>
                            <p className="font-mono text-xs uppercase tracking-wider text-ink-soft">
                              {item.label}
                            </p>
                            <pre className="mt-1 whitespace-pre-wrap break-words rounded-lg border border-line bg-white p-3 font-mono text-xs text-ink-soft shadow-sw-nested">
                              {item.value}
                            </pre>
                          </div>
                        )
                      )}
                    </div>
                  )}
                </Alert>
              )}
            </div>
          </section>

          {/* Tailoring prompt */}
          <section className="space-y-6">
            <div className="flex items-center gap-2 border-b border-panel-hover pb-2">
              <SlidersHorizontal className="w-4 h-4" />
              <h2 className="font-serif text-xl font-bold text-ink text-balance">
                {t('settings.promptSettings.title')}
              </h2>
            </div>
            <Dropdown
              options={localizedPromptOptions}
              value={defaultPromptId}
              onChange={handlePromptConfigChange}
              description={t('settings.promptSettings.description')}
              disabled={promptConfigLoading}
            />
          </section>

          {/* Language Settings Section */}
          <section className="space-y-6">
            <div className="flex items-center gap-2 border-b border-panel-hover pb-2">
              <Globe className="w-4 h-4" />
              <h2 className="font-serif text-xl font-bold text-ink text-balance">
                {t('settings.languageTitle')}
              </h2>
            </div>

            {/* UI Language */}
            <div className="space-y-4">
              <div>
                <h3
                  id="ui-language-heading"
                  className="font-mono text-xs font-bold uppercase tracking-wider text-ink-soft mb-2"
                >
                  {t('settings.uiLanguage')}
                </h3>
                <p className="text-sm text-ink-soft mb-3">{t('settings.uiLanguageDescription')}</p>
              </div>

              <SegmentedControl
                aria-labelledby="ui-language-heading"
                className="grid grid-cols-2 md:grid-cols-4"
                items={supportedLanguages.map((lang) => ({
                  value: lang,
                  label: languageNames[lang],
                  disabled: languageLoading,
                }))}
                value={uiLanguage}
                onChange={(lang) => setUiLanguage(lang as Locale)}
              />
            </div>
          </section>

          {/* Danger Zone */}
          <section className="space-y-6">
            <div className="flex items-center gap-2 border-b border-destructive pb-2">
              <Warning className="w-4 h-4 text-destructive" />
              <h2 className="font-serif text-xl font-bold text-ink text-balance">
                {t('settings.dangerZone')}
              </h2>
            </div>

            <div className="grid md:grid-cols-2 gap-6">
              {/* Reset Database */}
              <div className="border border-destructive bg-destructive-tint p-6 space-y-4">
                <div>
                  <h3 className="font-serif text-lg font-bold text-ink text-balance mb-1">
                    {t('settings.resetDatabase')}
                  </h3>
                  <p className="text-xs text-ink-soft text-pretty">
                    {t('settings.resetDatabaseDescription')}
                  </p>
                </div>
                <Button
                  type="button"
                  variant="destructive"
                  className="w-full"
                  onClick={() => setShowResetDatabaseDialog(true)}
                  disabled={isResetting}
                >
                  <Trash className="w-4 h-4" />
                  {t('settings.resetDatabase')}
                </Button>
              </div>
            </div>
          </section>
        </div>
      </PageFrame>

      <ConfirmDialog
        open={showResetDatabaseDialog}
        onOpenChange={setShowResetDatabaseDialog}
        title={t('confirmations.resetDatabase')}
        description={t('confirmations.resetDatabaseDescription')}
        confirmLabel={t('common.reset')}
        variant="danger"
        onConfirm={handleResetDatabase}
      />

      <ConfirmDialog
        open={showSuccessDialog}
        onOpenChange={setShowSuccessDialog}
        title={successMessage.title}
        description={successMessage.description}
        confirmLabel={t('common.close')}
        showCancelButton={false}
        variant="success"
        onConfirm={() => setShowSuccessDialog(false)}
      />
    </>
  );
}
