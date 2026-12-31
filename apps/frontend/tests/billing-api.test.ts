import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createBillingCheckout } from '@/lib/api/billing';

const apiFetch = vi.hoisted(() => vi.fn());

vi.mock('@/lib/api/client', () => ({ apiFetch }));

describe('billing checkout API', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiFetch.mockResolvedValue(
      new Response(JSON.stringify({ client_secret: 'cs_test_embedded_secret' }), { status: 200 })
    );
  });

  it('posts the selected package ID and returns the embedded Checkout client secret', async () => {
    await expect(createBillingCheckout('match_20')).resolves.toBe('cs_test_embedded_secret');

    expect(apiFetch).toHaveBeenCalledWith(
      '/billing/checkout',
      expect.objectContaining({
        method: 'POST',
        credentials: 'include',
        body: JSON.stringify({ package_id: 'match_20' }),
      })
    );
  });
});
