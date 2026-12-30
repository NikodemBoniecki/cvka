import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { BillingPanel } from '@/components/settings/billing-panel';

const api = vi.hoisted(() => ({
  fetchBillingCatalog: vi.fn(),
  fetchBillingEntitlements: vi.fn(),
  redeemBillingPromo: vi.fn(),
  claimAdminBootstrap: vi.fn(),
  createBillingCheckout: vi.fn(),
}));

vi.mock('@/lib/api/billing', () => api);
vi.mock('@/lib/i18n', () => ({
  useTranslations: () => ({
    t: (key: string, params?: Record<string, string | number>) =>
      params ? `${key}:${Object.values(params).join(',')}` : key,
  }),
}));

const catalog = {
  currency: 'PLN',
  one_time_packs: [
    { count: 3, price_pln: 0 },
    { count: 10, price_pln: 499 },
    { count: 20, price_pln: 899 },
    { count: 50, price_pln: 1999 },
  ],
  plans: {
    free: { plan_id: 'free', name: 'Free', price_pln: 0, interval: 'once', match_limit: 3 },
    plus: { plan_id: 'plus', name: 'Plus', price_pln: 2900, interval: 'month', match_limit: 30 },
    pro: { plan_id: 'pro', name: 'Pro', price_pln: 5900, interval: 'month', match_limit: 100 },
  },
};

const freeEntitlements = {
  plan_id: 'free',
  plan_name: 'Free',
  price_pln: 0,
  interval: 'once',
  limit: 3,
  used: 0,
  remaining: 3,
  period_start: 'free',
  period_end: null,
  all_features: false,
  promo_221_redeemed: false,
};

describe('BillingPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.fetchBillingCatalog.mockResolvedValue(catalog);
    api.fetchBillingEntitlements.mockResolvedValue(freeEntitlements);
    api.redeemBillingPromo.mockResolvedValue({ ...freeEntitlements, limit: 5, remaining: 5 });
  });

  it('shows monthly plans, remaining matches, and retained one-time packs', async () => {
    render(<BillingPanel />);

    expect(await screen.findByText('Plus')).toBeInTheDocument();
    expect(screen.getByText('Pro')).toBeInTheDocument();
    expect(screen.getByText('billing.remaining:3,3')).toBeInTheDocument();
    expect(screen.getByText(/10: 4\.99 zł/)).toBeInTheDocument();
    expect(screen.getByText('billing.monthlyMatches:30')).toBeInTheDocument();
    expect(screen.getByText('billing.monthlyMatches:100')).toBeInTheDocument();
  });

  it('applies promo code 221 and refreshes the displayed entitlement', async () => {
    render(<BillingPanel />);
    fireEvent.change(await screen.findByLabelText('billing.promoLabel'), {
      target: { value: '221' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'billing.applyPromo' }));

    await waitFor(() => expect(api.redeemBillingPromo).toHaveBeenCalledWith('221'));
    expect(await screen.findByText('billing.promoApplied')).toBeInTheDocument();
  });

  it('offers the one-time Google admin bootstrap code field', async () => {
    render(<BillingPanel />);
    fireEvent.click(await screen.findByText('billing.adminBootstrap'));
    expect(screen.getByLabelText('billing.adminCodeLabel')).toHaveAttribute('type', 'password');
  });
});
