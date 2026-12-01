import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ChatGptConnection } from '@/components/settings/chatgpt-connection';

const api = vi.hoisted(() => ({
  disconnectChatGpt: vi.fn(),
  fetchChatGptModels: vi.fn(),
  fetchChatGptStatus: vi.fn(),
  startChatGptLogin: vi.fn(),
  switchChatGptAccount: vi.fn(),
  t: (key: string) => key,
}));

vi.mock('@/lib/i18n', () => ({ useTranslations: () => ({ t: api.t }) }));
vi.mock('@/lib/api/chatgpt', () => ({
  CHATGPT_USAGE_URL: 'https://chatgpt.com/settings/usage',
  ChatGptRequestError: class ChatGptRequestError extends Error {
    status = 500;
  },
  disconnectChatGpt: api.disconnectChatGpt,
  fetchChatGptModels: api.fetchChatGptModels,
  fetchChatGptStatus: api.fetchChatGptStatus,
  startChatGptLogin: api.startChatGptLogin,
  switchChatGptAccount: api.switchChatGptAccount,
}));

describe('ChatGptConnection account switching', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.fetchChatGptStatus.mockResolvedValue({
      connected: true,
      email: 'current@example.com',
      plan_declined: false,
    });
    api.fetchChatGptModels.mockResolvedValue([]);
  });

  it('keeps the existing connection when the account reset fails', async () => {
    api.switchChatGptAccount.mockRejectedValue(new Error('reset failed'));
    render(<ChatGptConnection model="test-model" onModelChange={vi.fn()} />);

    fireEvent.click(await screen.findByRole('button', { name: 'settings.chatgpt.changeAccount' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'settings.chatgpt.switchAccountFailed'
    );
    expect(screen.getByText('current@example.com')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'settings.chatgpt.changeAccount' })).toBeEnabled();
    expect(api.startChatGptLogin).not.toHaveBeenCalled();
  });

  it('leaves sign-in available when reset succeeds but login cannot start', async () => {
    api.switchChatGptAccount.mockResolvedValue({ revoked: false });
    api.startChatGptLogin.mockRejectedValue(new Error('login failed'));
    render(<ChatGptConnection model="test-model" onModelChange={vi.fn()} />);

    fireEvent.click(await screen.findByRole('button', { name: 'settings.chatgpt.changeAccount' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('settings.chatgpt.signInFailed');
    await waitFor(() => expect(screen.queryByText('current@example.com')).not.toBeInTheDocument());
    expect(screen.getByRole('button', { name: 'settings.chatgpt.continue' })).toBeEnabled();
    await waitFor(() => expect(api.startChatGptLogin).toHaveBeenCalledOnce());
  });
});
