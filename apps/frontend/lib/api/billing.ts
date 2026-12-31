import { apiFetch } from './client';

export type BillingPackageId = 'match_10' | 'match_20' | 'match_50';

export interface BillingPackage {
  package_id: BillingPackageId;
  match_count: 10 | 20 | 50;
  /** Amount in grosz, despite the legacy PLN name used by the API contract. */
  price_pln_grosz: 499 | 899 | 1999;
  ai_access_days: 30;
  match_expiry: 'never';
}

export interface BillingEntitlements {
  is_admin: boolean;
  trial_matches_remaining: number | null;
  purchased_matches_remaining: number | null;
  matches_remaining: number | null;
  ai_access_active: boolean;
  ai_access_until: string | null;
  ai_actions_remaining: number | null;
  ai_input_tokens_remaining: number | null;
  ai_output_tokens_remaining: number | null;
  ai_web_searches_remaining: number | null;
  ai_quota_window_starts_at: string | null;
  ai_quota_window_ends_at: string | null;
  /** Legacy field used only to hide an already redeemed promo input. */
  promo_221_redeemed?: boolean;
}

export interface BillingCatalog {
  currency: 'PLN';
  packages: BillingPackage[];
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

export async function createBillingCheckout(packageId: BillingPackageId): Promise<string> {
  const result = await postJson<{ client_secret: string }>('/billing/checkout', {
    package_id: packageId,
  });
  return result.client_secret;
}

export async function claimAdminBootstrap(code: string): Promise<void> {
  await postJson('/billing/admin/bootstrap', { code });
}
