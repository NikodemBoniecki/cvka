import { apiFetch } from './client';

export type SubscriptionCliProvider = 'copilot_cli' | 'cursor_cli';
export type SubscriptionCliLoginPhase =
  | 'not_connected'
  | 'starting'
  | 'waiting'
  | 'connected'
  | 'failed';

export interface SubscriptionCliLoginStatus {
  provider: SubscriptionCliProvider;
  phase: SubscriptionCliLoginPhase;
  connected: boolean;
  authorization_url: string | null;
  user_code: string | null;
  error_code: string | null;
}

async function request(
  provider: SubscriptionCliProvider,
  action: 'status' | 'login' | 'logout'
): Promise<SubscriptionCliLoginStatus> {
  const res = await apiFetch(`/config/provider-cli/${provider}/${action}`, {
    method: action === 'status' ? 'GET' : 'POST',
    credentials: 'include',
  });
  const body = (await res.json().catch(() => null)) as
    | SubscriptionCliLoginStatus
    | { detail?: unknown }
    | null;
  if (!res.ok || body === null || !('phase' in body)) {
    const detail = body && 'detail' in body ? String(body.detail) : `status ${res.status}`;
    throw new Error(detail);
  }
  return body;
}

export function fetchSubscriptionCliStatus(
  provider: SubscriptionCliProvider
): Promise<SubscriptionCliLoginStatus> {
  return request(provider, 'status');
}

export function startSubscriptionCliLogin(
  provider: SubscriptionCliProvider
): Promise<SubscriptionCliLoginStatus> {
  return request(provider, 'login');
}

export function logoutSubscriptionCli(
  provider: SubscriptionCliProvider
): Promise<SubscriptionCliLoginStatus> {
  return request(provider, 'logout');
}
