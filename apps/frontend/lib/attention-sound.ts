let attentionAudioContext: AudioContext | null = null;

const getAudioContext = () => {
  if (typeof window === 'undefined' || !window.AudioContext) return null;
  try {
    attentionAudioContext ??= new window.AudioContext();
    return attentionAudioContext;
  } catch {
    return null;
  }
};

export const unlockAttentionSound = () => {
  const context = getAudioContext();
  if (context?.state === 'suspended') void context.resume().catch(() => undefined);
};

export const playAttentionSound = () => {
  const context = getAudioContext();
  if (!context) return;

  const play = () => {
    const now = context.currentTime;
    [740, 990].forEach((frequency, index) => {
      const start = now + index * 0.16;
      const oscillator = context.createOscillator();
      const gain = context.createGain();
      oscillator.type = 'sine';
      oscillator.frequency.value = frequency;
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.exponentialRampToValueAtTime(0.045, start + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.12);
      oscillator.connect(gain);
      gain.connect(context.destination);
      oscillator.start(start);
      oscillator.stop(start + 0.13);
    });
  };

  if (context.state === 'running') {
    play();
  } else {
    void context
      .resume()
      .then(play)
      .catch(() => undefined);
  }
};
