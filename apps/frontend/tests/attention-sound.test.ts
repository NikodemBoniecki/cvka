import { describe, expect, it, vi } from 'vitest';

const audio = vi.hoisted(() => ({
  oscillators: [] as Array<{ start: ReturnType<typeof vi.fn>; stop: ReturnType<typeof vi.fn> }>,
  resume: vi.fn(),
  context: null as TestAudioContext | null,
}));

class TestAudioContext {
  currentTime = 0;
  destination = {};
  state: AudioContextState = 'suspended';

  constructor() {
    audio.oscillators = [];
    audio.context = this;
    audio.resume.mockImplementation(async () => {
      this.state = 'running';
    });
  }

  resume() {
    return audio.resume();
  }

  createOscillator() {
    const oscillator = {
      type: 'sine',
      frequency: { value: 0 },
      connect: vi.fn(),
      start: vi.fn(),
      stop: vi.fn(),
    };
    audio.oscillators.push(oscillator);
    return oscillator;
  }

  createGain() {
    return {
      gain: { setValueAtTime: vi.fn(), exponentialRampToValueAtTime: vi.fn() },
      connect: vi.fn(),
    };
  }
}

describe('attention sound', () => {
  it('plays one two-tone signal after browser audio is unlocked', async () => {
    vi.resetModules();
    vi.stubGlobal('AudioContext', TestAudioContext as unknown as typeof AudioContext);
    const { playAttentionSound, unlockAttentionSound } = await import('@/lib/attention-sound');
    unlockAttentionSound();
    await vi.waitFor(() => expect(audio.resume).toHaveBeenCalledTimes(1));

    playAttentionSound();

    expect(audio.oscillators).toHaveLength(2);
    expect(audio.oscillators.every((oscillator) => oscillator.start.mock.calls.length === 1)).toBe(
      true
    );
  });

  it('does nothing when Web Audio is unavailable or cannot be constructed', async () => {
    vi.resetModules();
    vi.stubGlobal('AudioContext', undefined);
    let sound = await import('@/lib/attention-sound');
    expect(() => {
      sound.unlockAttentionSound();
      sound.playAttentionSound();
    }).not.toThrow();

    vi.resetModules();
    vi.stubGlobal(
      'AudioContext',
      class {
        constructor() {
          throw new Error('Audio unavailable');
        }
      }
    );
    sound = await import('@/lib/attention-sound');
    expect(() => sound.playAttentionSound()).not.toThrow();
  });

  it('ignores autoplay rejection without throwing or producing tones', async () => {
    vi.resetModules();
    class BlockedAudioContext extends TestAudioContext {
      resume() {
        return Promise.reject(new Error('Autoplay blocked'));
      }
    }
    vi.stubGlobal('AudioContext', BlockedAudioContext as unknown as typeof AudioContext);
    const { playAttentionSound, unlockAttentionSound } = await import('@/lib/attention-sound');

    unlockAttentionSound();
    playAttentionSound();
    await vi.waitFor(() => expect(audio.context).not.toBeNull());
    await Promise.resolve();

    expect(audio.oscillators).toHaveLength(0);
  });
});
