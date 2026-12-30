import { apiFetch } from './client';

export interface BillingPlan {
  plan_id: string;
  name: string;
  price_pln: number;
  interval: 'once' | 'month';
  match_limit: number;
  stripe_price_id: string | null;
}

export interface BillingEntitlements {
  plan_id: string;
  plan_name: string;
  price_pln: number;
  interval: string;
  limit: number | null;
  used: number;
  remaining: number | null;
  period_start: string;
  period_end: string | null;
  all_features: boolean;
  promo_221_redeemed: boolean;
}

export interface BillingCatalog {
  currency: 'PLN';
  one_time_packs: Array<{ count: number; price_pln: number }>;
  plans: Record<string, BillingPlan>;
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await apiFetch(path, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    const data = (await response.json().catch(() => ({}))) as { detail?: string };
    throw new Error(data.detail ?? `Billing request failed (${response.status}).`);
  }
  return response.json() as Promise<T>;
}

export async function fetchBillingCatalog(): Promise<BillingCatalog> {
  const response = await apiFetch('/billing/catalog', { credentials: 'include' });
  if (!response.ok) throw new Error(`Billing catalog failed (${response.status}).`);
  return response.json() as Promise<BillingCatalog>;
}

export async function fetchBillingEntitlements(): Promise<BillingEntitlements> {
  const response = await apiFetch('/billing/entitlements', { credentials: 'include' });
  if (!response.ok) throw new Error(`Billing status failed (${response.status}).`);
  return response.json() as Promise<BillingEntitlements>;
}

export async function redeemBillingPromo(code: string): Promise<BillingEntitlements> {
  const result = await postJson<{ entitlements: BillingEntitlements }>('/billing/promo', { code });
  return result.entitlements;
}

export async function createBillingCheckout(planId: string): Promise<string> {
  const result = await postJson<{ checkout_url: string }>('/billing/checkout', { plan_id: planId });
  return result.checkout_url;
}

export async function claimAdminBootstrap(code: string): Promise<void> {
  await postJson('/billing/admin/bootstrap', { code });
}
