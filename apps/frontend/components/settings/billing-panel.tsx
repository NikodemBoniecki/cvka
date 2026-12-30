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
} from '@/lib/api/billing';
import { useTranslations } from '@/lib/i18n';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Alert } from '@/components/ui/alert';
import { SpinnerGap } from '@phosphor-icons/react';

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

  const buyPlan = (planId: string) =>
    run(async () => {
      const url = await createBillingCheckout(planId);
      window.location.assign(url);
    });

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
          <article className="rounded-xl border border-line bg-panel p-5">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h3 className="font-serif text-lg font-bold text-ink">{entitlements.plan_name}</h3>
              <p className="font-mono text-sm text-steel">
                {entitlements.remaining === null
                  ? t('billing.unlimited')
                  : t('billing.remaining', {
                      remaining: entitlements.remaining,
                      limit: entitlements.limit ?? 0,
                    })}
              </p>
            </div>
            <p className="mt-2 text-sm text-steel">
              {entitlements.all_features ? t('billing.allFeatures') : t('billing.freeFeatures')}
            </p>
          </article>
          <div className="grid gap-3 sm:grid-cols-2">
            {(['plus', 'pro'] as const).map((planId) => {
              const plan = catalog.plans[planId];
              const formattedPrice = new Intl.NumberFormat(locale, {
                style: 'currency',
                currency: catalog.currency,
              }).format(plan.price_pln / 100);
              return (
                <article key={planId} className="rounded-xl border border-line bg-panel p-5">
                  <h3 className="font-serif text-lg font-bold text-ink">{plan.name}</h3>
                  <p className="mt-2 font-mono text-2xl font-bold text-ink">
                    {formattedPrice}
                    <span className="text-sm font-normal text-steel"> / {t('billing.month')}</span>
                  </p>
                  <p className="mt-1 text-sm text-steel">
                    {t('billing.monthlyMatches', { count: plan.match_limit })}
                  </p>
                  <Button
                    type="button"
                    className="mt-4 w-full"
                    disabled={busy}
                    onClick={() => buyPlan(planId)}
                  >
                    {busy ? t('billing.working') : t('billing.choosePlan')}
                  </Button>
                </article>
              );
            })}
          </div>
          <p className="rounded-lg border border-line px-4 py-3 text-xs text-steel">
            {t('billing.packsRetained', {
              packs: catalog.one_time_packs
                .filter((pack) => pack.count > 3)
                .map((pack) => `${pack.count}: ${(pack.price_pln / 100).toFixed(2)} zł`)
                .join(' · '),
            })}
          </p>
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
          {entitlements.plan_id !== 'admin' && (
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
