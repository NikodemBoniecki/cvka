'use client';

import { useCallback, useEffect, useState } from 'react';
import { ArrowClockwise, ArrowSquareOut, SignOut, SpinnerGap } from '@phosphor-icons/react';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { StatusIndicator } from '@/components/ui/status-indicator';
import {
  fetchSubscriptionCliStatus,
  logoutSubscriptionCli,
  startSubscriptionCliLogin,
  type SubscriptionCliLoginStatus,
  type SubscriptionCliProvider,
} from '@/lib/api/subscription-cli';
import { useTranslations } from '@/lib/i18n';

interface SubscriptionCliConnectionProps {
  provider: SubscriptionCliProvider;
  onConnectionChange?: () => void;
}

export function SubscriptionCliConnection({
  provider,
  onConnectionChange,
}: SubscriptionCliConnectionProps) {
  const { t } = useTranslations();
  const [login, setLogin] = useState<SubscriptionCliLoginStatus | null>(null);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const result = await fetchSubscriptionCliStatus(provider);
      setLogin(result);
      setError(false);
    } catch {
      setError(true);
    }
  }, [provider]);

  useEffect(() => {
    let cancelled = false;
    fetchSubscriptionCliStatus(provider)
      .then((result) => {
        if (!cancelled) setLogin(result);
      })
      .catch(() => {
        if (!cancelled) setError(true);
      });
    return () => {
      cancelled = true;
    };
  }, [provider]);

  useEffect(() => {
    if (login?.phase !== 'starting' && login?.phase !== 'waiting') return;
    const interval = window.setInterval(() => {
      void refresh();
    }, 2000);
    return () => window.clearInterval(interval);
  }, [login?.phase, refresh]);

  useEffect(() => {
    if (login?.phase === 'connected') onConnectionChange?.();
  }, [login?.phase, onConnectionChange]);

  const signIn = async (restart = false) => {
    setWorking(true);
    setError(false);
    try {
      const result = await startSubscriptionCliLogin(provider, restart);
      setLogin(result);
    } catch {
      setError(true);
    } finally {
      setWorking(false);
    }
  };

  const signOut = async () => {
    setWorking(true);
    setError(false);
    try {
      const result = await logoutSubscriptionCli(provider);
      setLogin(result);
      onConnectionChange?.();
    } catch {
      setError(true);
    } finally {
      setWorking(false);
    }
  };

  const connected = login?.connected ?? false;
  const pending = login?.phase === 'starting' || login?.phase === 'waiting';

  return (
    <div className="space-y-3 border border-line bg-white p-4 shadow-sw-nested">
      <div className="flex flex-wrap items-center justify-between gap-3">
        {login === null ? (
          <StatusIndicator tone="neutral">
            {t('settings.llmConfiguration.subscriptionCliChecking')}
          </StatusIndicator>
        ) : connected ? (
          <StatusIndicator tone="ready">
            {t('settings.llmConfiguration.subscriptionCliConnected')}
          </StatusIndicator>
        ) : (
          <StatusIndicator tone="warning">
            {t('settings.llmConfiguration.subscriptionCliNotConnected')}
          </StatusIndicator>
        )}
        <Button
          type="button"
          onClick={connected ? signOut : () => signIn(pending)}
          disabled={working || login === null}
          variant={connected || pending ? 'secondary' : 'default'}
        >
          {working || pending ? (
            working ? (
              <SpinnerGap aria-hidden="true" className="animate-spin" />
            ) : pending ? (
              <ArrowClockwise aria-hidden="true" />
            ) : null
          ) : connected ? (
            <SignOut aria-hidden="true" />
          ) : null}
          {working
            ? connected
              ? t('settings.llmConfiguration.subscriptionCliSigningOut')
              : t('settings.llmConfiguration.subscriptionCliStarting')
            : pending
              ? t('settings.llmConfiguration.subscriptionCliRestartLogin')
              : connected
                ? t('settings.llmConfiguration.subscriptionCliSignOut')
                : t('settings.llmConfiguration.subscriptionCliSignIn')}
        </Button>
      </div>

      {pending && (
        <p className="text-xs text-steel font-mono">
          {t('settings.llmConfiguration.subscriptionCliAwaiting')}
        </p>
      )}
      {login?.authorization_url && (
        <Alert tone="info">
          <a
            href={login.authorization_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-2 font-mono text-xs uppercase tracking-wider underline-offset-4 hover:underline"
          >
            {t('settings.llmConfiguration.subscriptionCliOpenLogin')}
            <ArrowSquareOut aria-hidden="true" className="size-3.5" />
          </a>
          {login.user_code && (
            <p className="mt-3 font-mono text-lg font-bold tracking-widest">
              {t('settings.llmConfiguration.subscriptionCliDeviceCode')}: {login.user_code}
            </p>
          )}
        </Alert>
      )}
      {connected && (
        <Alert tone="success">{t('settings.llmConfiguration.subscriptionCliSignInComplete')}</Alert>
      )}
      {error && (
        <Alert tone="error">{t('settings.llmConfiguration.subscriptionCliStatusFailed')}</Alert>
      )}
      {login?.phase === 'failed' && (
        <Alert tone="error">{t('settings.llmConfiguration.subscriptionCliLoginFailed')}</Alert>
      )}
    </div>
  );
}
