import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { BillingPanel } from '@/components/settings/billing-panel';

const api = vi.hoisted(() => ({
  fetchBillingCatalog: vi.fn(),
  fetchBillingEntitlements: vi.fn(),
  redeemBillingPromo: vi.fn(),
  claimAdminBootstrap: vi.fn(),
  createBillingCheckout: vi.fn(),
}));

const stripe = vi.hoisted(() => ({
  factory: vi.fn(),
  initCheckoutFormSdk: vi.fn(),
  createForm: vi.fn(),
  mount: vi.fn(),
  on: vi.fn(),
  loadActions: vi.fn(),
  confirm: vi.fn(),
  confirmHandler: null as null | ((event: unknown) => void | Promise<void>),
}));

vi.mock('@/lib/api/billing', () => api);
vi.mock('@/lib/i18n', () => ({
  useTranslations: () => ({
    locale: 'en',
    t: (key: string, params?: Record<string, string | number>) =>
      params ? `${key}:${Object.values(params).join(',')}` : key,
  }),
}));

const catalog = {
  currency: 'PLN',
  packages: [
    {
      package_id: 'match_10',
      match_count: 10,
      price_pln_grosz: 499,
      ai_access_days: 30,
      match_expiry: 'never',
    },
    {
      package_id: 'match_20',
      match_count: 20,
      price_pln_grosz: 899,
      ai_access_days: 30,
      match_expiry: 'never',
    },
    {
      package_id: 'match_50',
      match_count: 50,
      price_pln_grosz: 1999,
      ai_access_days: 30,
      match_expiry: 'never',
    },
  ],
};

const freeEntitlements = {
  is_admin: false,
  trial_matches_remaining: 3,
  purchased_matches_remaining: 0,
  matches_remaining: 3,
  ai_access_active: false,
  ai_access_until: null,
  ai_actions_remaining: 0,
  ai_input_tokens_remaining: 0,
  ai_output_tokens_remaining: 0,
  ai_web_searches_remaining: 0,
  ai_quota_window_starts_at: null,
  ai_quota_window_ends_at: null,
};

describe('BillingPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubEnv('NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY', 'pk_test_cvka');
    stripe.confirmHandler = null;
    stripe.confirm.mockResolvedValue({ type: 'success' });
    stripe.loadActions.mockResolvedValue({ type: 'success', actions: { confirm: stripe.confirm } });
    stripe.createForm.mockReturnValue({ mount: stripe.mount, on: stripe.on });
    stripe.initCheckoutFormSdk.mockReturnValue({
      createForm: stripe.createForm,
      loadActions: stripe.loadActions,
    });
    stripe.factory.mockReturnValue({ initCheckoutFormSdk: stripe.initCheckoutFormSdk });
    stripe.on.mockImplementation((_event, handler) => {
      stripe.confirmHandler = handler;
    });
    window.Stripe = stripe.factory as typeof window.Stripe;
    api.fetchBillingCatalog.mockResolvedValue(catalog);
    api.fetchBillingEntitlements.mockResolvedValue(freeEntitlements);
    api.createBillingCheckout.mockResolvedValue('cs_test_embedded_secret');
    api.redeemBillingPromo.mockResolvedValue({
      ...freeEntitlements,
      trial_matches_remaining: 5,
      matches_remaining: 5,
    });
  });

  it('shows exact one-time packages, lifetime credits, and no-renewal terms', async () => {
    render(<BillingPanel />);

    expect(await screen.findByText('billing.trialRemaining:3')).toBeInTheDocument();
    expect(screen.getByText('billing.purchasedRemaining:0')).toBeInTheDocument();
    expect(screen.getByText('billing.matchesRemaining:3')).toBeInTheDocument();
    for (const [count, price] of [
      [10, '4.99'],
      [20, '8.99'],
      [50, '19.99'],
    ] as const) {
      expect(screen.getByText(`billing.packageMatches:${count}`)).toBeInTheDocument();
      expect(screen.getByText(new RegExp(price.replace('.', '\\.')))).toBeInTheDocument();
    }
    expect(screen.getAllByText('billing.aiAccessIncluded:30')).toHaveLength(3);
    expect(screen.getByText('billing.packageTerms')).toBeInTheDocument();
    expect(screen.getByText('billing.matchingAfterAiExpiry')).toBeInTheDocument();
    expect(screen.queryByText(/billing\.(month|monthlyMatches)/)).toBeNull();
    expect(screen.queryByText('Plus')).toBeNull();
    expect(screen.queryByText('Pro')).toBeNull();
  });

  it('shows trial credits separately from purchased credits and active AI access', async () => {
    api.fetchBillingEntitlements.mockResolvedValue({
      ...freeEntitlements,
      trial_matches_remaining: 1,
      purchased_matches_remaining: 20,
      matches_remaining: 21,
      ai_access_active: true,
      ai_access_until: '2027-01-30T00:00:00Z',
    });
    render(<BillingPanel />);

    expect(await screen.findByText('billing.trialRemaining:1')).toBeInTheDocument();
    expect(screen.getByText('billing.purchasedRemaining:20')).toBeInTheDocument();
    expect(screen.getByText('billing.matchesRemaining:21')).toBeInTheDocument();
    expect(screen.getByText(/billing.aiAccessUntil:/)).toBeInTheDocument();
    expect(screen.queryByText('billing.aiInactive')).toBeNull();
  });

  it('shows remaining non-match AI actions and the active quota window expiry', async () => {
    api.fetchBillingEntitlements.mockResolvedValue({
      ...freeEntitlements,
      ai_access_active: true,
      ai_access_until: '2027-03-30T00:00:00Z',
      ai_actions_remaining: 7,
      ai_input_tokens_remaining: 85_000,
      ai_output_tokens_remaining: 15_000,
      ai_web_searches_remaining: 3,
      ai_quota_window_starts_at: '2027-01-30T00:00:00Z',
      ai_quota_window_ends_at: '2027-02-28T00:00:00Z',
    });
    render(<BillingPanel />);

    expect(await screen.findByText('billing.aiActionsRemaining:7,10')).toBeInTheDocument();
    expect(screen.getByText('billing.aiInputTokensRemaining:85000,100000')).toBeInTheDocument();
    expect(screen.getByText('billing.aiOutputTokensRemaining:15000,20000')).toBeInTheDocument();
    expect(screen.getByText('billing.aiWebSearchesRemaining:3,5')).toBeInTheDocument();
    expect(screen.getByText('billing.aiAccessUntil:Mar 30, 2027')).toBeInTheDocument();
    expect(screen.getByText('billing.aiQuotaWindowUntil:Feb 28, 2027')).toBeInTheDocument();
  });

  it('shows unlimited AI quotas for administrators', async () => {
    api.fetchBillingEntitlements.mockResolvedValue({
      ...freeEntitlements,
      is_admin: true,
      ai_actions_remaining: null,
      ai_input_tokens_remaining: null,
      ai_output_tokens_remaining: null,
      ai_web_searches_remaining: null,
    });
    render(<BillingPanel />);

    expect(await screen.findAllByText('billing.aiQuotaUnlimited')).toHaveLength(4);
    expect(screen.queryByText('billing.aiQuotaWindowNoActive')).toBeNull();
  });

  it('shows unlimited matches instead of trial or purchased balances for administrators', async () => {
    api.fetchBillingEntitlements.mockResolvedValue({
      ...freeEntitlements,
      is_admin: true,
      trial_matches_remaining: null,
      purchased_matches_remaining: null,
      matches_remaining: null,
      ai_actions_remaining: null,
      ai_input_tokens_remaining: null,
      ai_output_tokens_remaining: null,
      ai_web_searches_remaining: null,
    });
    render(<BillingPanel />);

    expect(await screen.findByText('billing.adminUnlimitedMatches')).toBeInTheDocument();
    expect(
      screen.queryByText(/billing\.(trialRemaining|purchasedRemaining|matchesRemaining)/)
    ).toBeNull();
  });

  it('starts checkout with the selected catalog package identifier', async () => {
    render(<BillingPanel />);

    fireEvent.click(await screen.findByRole('button', { name: 'billing.buyPackage:20' }));
    await waitFor(() => expect(api.createBillingCheckout).toHaveBeenCalledWith('match_20'));
    await waitFor(() => expect(stripe.mount).toHaveBeenCalledWith('#checkout-form'));
    expect(stripe.factory).toHaveBeenCalledWith('pk_test_cvka');
    expect(stripe.initCheckoutFormSdk).toHaveBeenCalledWith({
      clientSecret: 'cs_test_embedded_secret',
      appearance: {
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
      },
    });
    expect(stripe.createForm).toHaveBeenCalledWith({ layout: 'expanded' });

    const formConfirmEvent = { type: 'confirm' };
    await act(async () => {
      await stripe.confirmHandler?.(formConfirmEvent);
    });
    expect(stripe.loadActions).toHaveBeenCalled();
    expect(stripe.confirm).toHaveBeenCalledWith({ formConfirmEvent });
  });

  it('applies promo code 221 and refreshes the lifetime trial pool', async () => {
    render(<BillingPanel />);
    fireEvent.change(await screen.findByLabelText('billing.promoLabel'), {
      target: { value: '221' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'billing.applyPromo' }));

    await waitFor(() => expect(api.redeemBillingPromo).toHaveBeenCalledWith('221'));
    expect(await screen.findByText('billing.promoApplied')).toBeInTheDocument();
    expect(screen.getByText('billing.trialRemaining:5')).toBeInTheDocument();
  });

  it('offers the one-time Google admin bootstrap code field', async () => {
    render(<BillingPanel />);
    fireEvent.click(await screen.findByText('billing.adminBootstrap'));
    expect(screen.getByLabelText('billing.adminCodeLabel')).toHaveAttribute('type', 'password');
  });
});
