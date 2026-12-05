import { render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import Hero from '@/components/home/hero';
import { apiFetch } from '@/lib/api/client';

const router = vi.hoisted(() => ({ replace: vi.fn() }));

vi.mock('@/lib/i18n', () => ({ useTranslations: () => ({ t: (key: string) => key }) }));
vi.mock('@/lib/api/client', () => ({ apiFetch: vi.fn() }));
vi.mock('next/navigation', () => ({ useRouter: () => router }));

const response = (body: unknown, ok = true) => ({ ok, json: async () => body }) as Response;

describe('Login screen', () => {
  beforeEach(() => {
    router.replace.mockClear();
    vi.mocked(apiFetch).mockImplementation(async (endpoint) =>
      endpoint.endsWith('/auth/providers')
        ? response({ auth_required: true, google: true, linkedin: true })
        : response({}, false)
    );
  });

  it('shows only the Google and LinkedIn sign-in actions', async () => {
    render(<Hero />);

    expect(screen.getByRole('heading', { name: 'home.loginTitle' })).toBeInTheDocument();
    const google = await screen.findByRole('button', { name: 'home.googleLogin' });
    const linkedin = screen.getByRole('button', { name: 'home.linkedinLogin' });
    await waitFor(() => {
      expect(google).toBeEnabled();
      expect(linkedin).toBeEnabled();
    });
    expect(screen.getAllByRole('button')).toHaveLength(2);
    expect(screen.queryAllByRole('link')).toHaveLength(0);
    expect(screen.getByRole('img', { name: '221Studio' })).toBeInTheDocument();
  });

  it('keeps provider actions unavailable until the server confirms configuration', async () => {
    vi.mocked(apiFetch).mockImplementation(async (endpoint) =>
      endpoint.endsWith('/auth/providers')
        ? response({ auth_required: true, google: false, linkedin: false })
        : response({}, false)
    );

    render(<Hero />);
    expect(await screen.findByRole('button', { name: 'home.googleLogin' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'home.linkedinLogin' })).toBeDisabled();
  });

  it('opens the local app directly when account login is disabled', async () => {
    vi.mocked(apiFetch).mockImplementation(async (endpoint) =>
      endpoint.endsWith('/auth/providers')
        ? response({ auth_required: false, google: false, linkedin: false })
        : response({}, false)
    );

    render(<Hero />);

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith('/dashboard'));
  });
});
