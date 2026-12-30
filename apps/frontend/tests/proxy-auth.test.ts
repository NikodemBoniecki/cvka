import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { NextRequest } from 'next/server';
import { proxy } from '@/proxy';

const fetchMock = vi.fn<typeof fetch>();

function request(path: string, withSession = false): NextRequest {
  const headers = new Headers();
  if (withSession) headers.set('cookie', 'cvka_session=opaque-session-value');
  return new NextRequest(`https://cvka.221studio.pl${path}`, { headers });
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

describe('authentication proxy', () => {
  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('redirects an authenticated visitor from the root to the dashboard', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse({ auth_required: true }))
      .mockResolvedValueOnce(jsonResponse({ user_id: 'user-id' }));

    const response = await proxy(request('/', true));

    expect(response.status).toBe(307);
    expect(response.headers.get('location')).toBe('https://cvka.221studio.pl/dashboard');
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('keeps the public landing page for a visitor without a session cookie', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse({ auth_required: true }))
      .mockResolvedValueOnce(jsonResponse({ detail: 'Authentication required' }, 401));

    const response = await proxy(request('/'));

    expect(response.status).toBe(200);
    expect(response.headers.get('location')).toBeNull();
  });

  it('keeps the public landing page when the session is expired or revoked', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse({ auth_required: true }))
      .mockResolvedValueOnce(jsonResponse({ detail: 'Authentication required' }, 401));

    const response = await proxy(request('/', true));

    expect(response.status).toBe(200);
    expect(response.headers.get('location')).toBeNull();
  });

  it('does not redirect the root when account authentication is disabled', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ auth_required: false }));

    const response = await proxy(request('/', true));

    expect(response.status).toBe(200);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('keeps protected routes behind the existing login redirect', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse({ auth_required: true }))
      .mockResolvedValueOnce(jsonResponse({ detail: 'Authentication required' }, 401));

    const response = await proxy(request('/dashboard'));

    expect(response.status).toBe(307);
    expect(response.headers.get('location')).toBe('https://cvka.221studio.pl/');
  });
});
