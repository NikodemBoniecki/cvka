'use client';

import { useCallback, useEffect, useState } from 'react';
import {
  claimAdminBootstrap,
  createBillingCheckout,
  fetchBillingCatalog,
  fetchBillingEntitlements,
  redeemBillingPromo,
  type BillingCatalog,
  type BillingEntitlements,
  type BillingPackageId,
} from '@/lib/api/billing';
import { useTranslations } from '@/lib/i18n';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Alert } from '@/components/ui/alert';
import { SpinnerGap } from '@phosphor-icons/react';

interface StripeCheckoutForm {
  mount(selector: string): void;
  on(event: 'confirm', handler: (event: unknown) => void): void;
}

interface StripeCheckoutActions {
  confirm(options: {
    formConfirmEvent: unknown;
  }): Promise<{ type: 'success' } | { type: 'error'; error: { message: string } }>;
}

interface StripeCheckoutSdk {
  createForm(options: { layout: 'expanded' }): StripeCheckoutForm;
  loadActions(): Promise<
    | { type: 'success'; actions: StripeCheckoutActions }
    | { type: 'error'; error: { message: string } }
  >;
}

interface StripeInstance {
  initCheckoutFormSdk(options: {
    clientSecret: string;
    appearance: Record<string, unknown>;
  }): StripeCheckoutSdk;
}

declare global {
  interface Window {
    Stripe?: (publishableKey: string) => StripeInstance;
  }
}

const STRIPE_APPEARANCE = {
  theme: 'stripe',
  labels: 'auto',
  inputs: 'spaced',
  variables: {
    borderRadius: '4px',
    colorBackground: '#ffffff',
    colorDanger: '#df1b41',
    colorPrimary: '#0570de',
    colorSuccess: '#00c853',
    colorText: '#30313d',
    fontFamily: 'default',
    fontSizeBase: '16px',
    spacingUnit: '4px',
  },
} satisfies Record<string, unknown>;

export function BillingPanel() {
  const { t, locale } = useTranslations();
  const [catalog, setCatalog] = useState<BillingCatalog | null>(null);
  const [entitlements, setEntitlements] = useState<BillingEntitlements | null>(null);
  const [promo, setPromo] = useState('');
  const [adminCode, setAdminCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [checkoutClientSecret, setCheckoutClientSecret] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [nextCatalog, nextEntitlements] = await Promise.all([
        fetchBillingCatalog(),
        fetchBillingEntitlements(),
      ]);
      setCatalog(nextCatalog);
      setEntitlements(nextEntitlements);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh().catch((reason: unknown) => setError((reason as Error).message));
  }, [refresh]);

  useEffect(() => {
    if (!checkoutClientSecret) return;
    const publishableKey = process.env.NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY;
    const stripeFactory = window.Stripe;
    if (!publishableKey || !stripeFactory) {
      setError(t('billing.stripeCheckoutUnavailable'));
      return;
    }

    let active = true;
    const checkout = stripeFactory(publishableKey).initCheckoutFormSdk({
      clientSecret: checkoutClientSecret,
      appearance: STRIPE_APPEARANCE,
    });
    const form = checkout.createForm({ layout: 'expanded' });
    form.mount('#checkout-form');
    void checkout
      .loadActions()
      .then((result) => {
        if (!active) return;
        if (result.type === 'error') {
          setError(result.error.message);
          return;
        }
        const actions = result.actions;
        form.on('confirm', async (event) => {
          setBusy(true);
          setError(null);
          setNotice(null);
          try {
            const confirmation = await actions.confirm({ formConfirmEvent: event });
            if (confirmation.type === 'error') {
              setError(confirmation.error.message);
            } else {
              setNotice(t('billing.paymentSubmitted'));
            }
          } catch (reason) {
            if (active) setError((reason as Error).message);
          } finally {
            if (active) setBusy(false);
          }
        });
      })
      .catch((reason: unknown) => {
        if (active) setError((reason as Error).message);
      });

    return () => {
      active = false;
    };
  }, [checkoutClientSecret, t]);

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const submitPromo = () =>
    run(async () => {
      const next = await redeemBillingPromo(promo.trim());
      setEntitlements(next);
      setPromo('');
      setNotice(t('billing.promoApplied'));
    });

  const submitAdmin = () =>
    run(async () => {
      await claimAdminBootstrap(adminCode);
      setAdminCode('');
      await refresh();
      setNotice(t('billing.adminGranted'));
    });

  const buyPackage = (packageId: BillingPackageId) =>
    run(async () => {
      if (!process.env.NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY || !window.Stripe) {
        throw new Error(t('billing.stripeCheckoutUnavailable'));
      }
      const clientSecret = await createBillingCheckout(packageId);
      setCheckoutClientSecret(clientSecret);
    });

  const formattedAiAccessUntil = entitlements?.ai_access_until
    ? new Intl.DateTimeFormat(locale, { dateStyle: 'medium' }).format(
        new Date(entitlements.ai_access_until)
      )
    : null;
  const formattedAiQuotaWindowEnd = entitlements?.ai_quota_window_ends_at
    ? new Intl.DateTimeFormat(locale, { dateStyle: 'medium' }).format(
        new Date(entitlements.ai_quota_window_ends_at)
      )
    : null;
  const aiQuotaBalances = [
    ['aiActionsRemaining', entitlements?.ai_actions_remaining, 10],
    ['aiInputTokensRemaining', entitlements?.ai_input_tokens_remaining, 100_000],
    ['aiOutputTokensRemaining', entitlements?.ai_output_tokens_remaining, 20_000],
    ['aiWebSearchesRemaining', entitlements?.ai_web_searches_remaining, 5],
  ] as const;

  return (
    <section className="space-y-4" aria-labelledby="billing-title">
      <div>
        <h2 id="billing-title" className="font-serif text-xl font-bold text-ink">
          {t('billing.title')}
        </h2>
        <p className="mt-1 text-sm text-steel">{t('billing.description')}</p>
      </div>
      {error && <Alert tone="error">{error}</Alert>}
      {notice && <Alert tone="success">{notice}</Alert>}
      {!catalog || !entitlements ? (
        <div className="flex items-center gap-2 rounded-xl border border-line bg-panel p-5 text-steel">
          {loading ? (
            <>
              <SpinnerGap className="size-4 animate-spin" aria-hidden="true" />
              {t('billing.loading')}
            </>
          ) : (
            <Button
              type="button"
              variant="outline"
              onClick={() =>
                void refresh().catch((reason: unknown) => setError((reason as Error).message))
              }
            >
              {t('common.retry')}
            </Button>
          )}
        </div>
      ) : (
        <div className="space-y-4">
          {checkoutClientSecret && (
            <section
              className="space-y-3 rounded-xl border border-line bg-panel p-5"
              aria-labelledby="billing-checkout-title"
            >
              <h3 id="billing-checkout-title" className="font-serif text-lg font-bold text-ink">
                {t('billing.stripeCheckoutTitle')}
              </h3>
              <div id="checkout-form" className="min-h-24 rounded-lg bg-canvas p-3" />
              <Button
                type="button"
                variant="outline"
                disabled={busy}
                onClick={() => setCheckoutClientSecret(null)}
              >
                {t('billing.stripeCheckoutCancel')}
              </Button>
            </section>
          )}
          <article className="rounded-xl border border-line bg-panel p-5">
            <h3 className="font-serif text-lg font-bold text-ink">{t('billing.balanceTitle')}</h3>
            {entitlements.is_admin ? (
              <p className="mt-3 rounded-lg border border-line px-3 py-2 font-mono text-sm font-bold text-ink">
                {t('billing.adminUnlimitedMatches')}
              </p>
            ) : (
              <>
                <p className="mt-2 text-sm text-steel">{t('billing.trialLifetime')}</p>
                <div className="mt-3 grid gap-2 sm:grid-cols-3">
                  <p className="rounded-lg border border-line px-3 py-2 font-mono text-sm text-ink">
                    {t('billing.trialRemaining', {
                      remaining: entitlements.trial_matches_remaining ?? 0,
                    })}
                  </p>
                  <p className="rounded-lg border border-line px-3 py-2 font-mono text-sm text-ink">
                    {t('billing.purchasedRemaining', {
                      remaining: entitlements.purchased_matches_remaining ?? 0,
                    })}
                  </p>
                  <p className="rounded-lg border border-line px-3 py-2 font-mono text-sm font-bold text-ink">
                    {t('billing.matchesRemaining', {
                      remaining: entitlements.matches_remaining ?? 0,
                    })}
                  </p>
                </div>
              </>
            )}
            <p className="mt-3 text-sm text-steel">
              {entitlements.is_admin
                ? t('billing.adminAccess')
                : entitlements.ai_access_active
                  ? t('billing.aiAccessUntil', {
                      date: formattedAiAccessUntil ?? t('billing.aiAccessActive'),
                    })
                  : t('billing.aiInactive')}
            </p>
            <div className="mt-4 rounded-lg border border-line px-3 py-3">
              <h4 className="text-sm font-semibold text-ink">{t('billing.aiQuotaTitle')}</h4>
              <div className="mt-2 grid gap-2 sm:grid-cols-2">
                {aiQuotaBalances.map(([key, remaining, limit]) => (
                  <p key={key} className="rounded-md bg-canvas px-3 py-2 text-sm text-steel">
                    {entitlements.is_admin
                      ? t('billing.aiQuotaUnlimited')
                      : t(`billing.${key}`, {
                          remaining: remaining ?? 0,
                          limit,
                        })}
                  </p>
                ))}
              </div>
              {!entitlements.is_admin && (
                <p className="mt-2 text-sm text-steel">
                  {formattedAiQuotaWindowEnd
                    ? t('billing.aiQuotaWindowUntil', { date: formattedAiQuotaWindowEnd })
                    : t('billing.aiQuotaWindowNoActive')}
                </p>
              )}
            </div>
          </article>
          <div className="grid gap-3 sm:grid-cols-3">
            {catalog.packages.map((billingPackage) => {
              const formattedPrice = new Intl.NumberFormat(locale, {
                style: 'currency',
                currency: catalog.currency,
              }).format(billingPackage.price_pln_grosz / 100);
              return (
                <article
                  key={billingPackage.package_id}
                  className="rounded-xl border border-line bg-panel p-5"
                >
                  <h3 className="font-serif text-lg font-bold text-ink">
                    {t('billing.packageMatches', { count: billingPackage.match_count })}
                  </h3>
                  <p className="mt-2 font-mono text-2xl font-bold text-ink">{formattedPrice}</p>
                  <p className="mt-2 text-sm text-steel">
                    {t('billing.aiAccessIncluded', { days: billingPackage.ai_access_days })}
                  </p>
                  <Button
                    type="button"
                    className="mt-4 w-full"
                    disabled={busy}
                    onClick={() => buyPackage(billingPackage.package_id)}
                  >
                    {busy
                      ? t('billing.working')
                      : t('billing.buyPackage', { count: billingPackage.match_count })}
                  </Button>
                </article>
              );
            })}
          </div>
          <p className="rounded-lg border border-line px-4 py-3 text-xs text-steel">
            {t('billing.packageTerms')}
          </p>
          <p className="text-sm text-steel">{t('billing.matchingAfterAiExpiry')}</p>
          {!entitlements.promo_221_redeemed && (
            <form
              className="grid gap-2 rounded-xl border border-line bg-panel p-5 sm:grid-cols-[1fr_auto] sm:items-end"
              onSubmit={(event) => {
                event.preventDefault();
                void submitPromo();
              }}
            >
              <div className="space-y-2">
                <Label htmlFor="billing-promo">{t('billing.promoLabel')}</Label>
                <Input
                  id="billing-promo"
                  value={promo}
                  onChange={(event) => setPromo(event.target.value)}
                />
              </div>
              <Button type="submit" variant="outline" disabled={busy || !promo.trim()}>
                {t('billing.applyPromo')}
              </Button>
            </form>
          )}
          {!entitlements.is_admin && (
            <details className="rounded-xl border border-line bg-panel p-5">
              <summary className="cursor-pointer text-sm font-medium text-ink">
                {t('billing.adminBootstrap')}
              </summary>
              <form
                className="mt-4 grid gap-2 sm:grid-cols-[1fr_auto] sm:items-end"
                onSubmit={(event) => {
                  event.preventDefault();
                  void submitAdmin();
                }}
              >
                <div className="space-y-2">
                  <Label htmlFor="admin-bootstrap-code">{t('billing.adminCodeLabel')}</Label>
                  <Input
                    id="admin-bootstrap-code"
                    type="password"
                    autoComplete="off"
                    value={adminCode}
                    onChange={(event) => setAdminCode(event.target.value)}
                  />
                </div>
                <Button type="submit" variant="outline" disabled={busy || !adminCode}>
                  {t('billing.adminSubmit')}
                </Button>
              </form>
            </details>
          )}
        </div>
      )}
    </section>
  );
}
