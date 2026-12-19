import { useCallback, useRef, useState } from 'react';

export function useAudioPlayer() {
  const [isPlaying, setIsPlaying] = useState(false);
  const [autoplayBlocked, setAutoplayBlocked] = useState(false);
  const audioCtxRef = useRef(null);
  const currentAudioRef = useRef(null);

  // Must be called synchronously inside the user's Tap-to-Speak click handler (§13.3-13.4)
  const unlock = useCallback(() => {
    try {
      if (typeof window !== 'undefined' && window.speechSynthesis) {
        window.speechSynthesis.cancel();
      }
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) {
        if (!audioCtxRef.current) {
          audioCtxRef.current = new AudioCtx();
        }
        if (audioCtxRef.current.state === 'suspended') {
          audioCtxRef.current.resume().catch(() => {});
        }
        const buffer = audioCtxRef.current.createBuffer(1, 1, 22050);
        const source = audioCtxRef.current.createBufferSource();
        source.buffer = buffer;
        source.connect(audioCtxRef.current.destination);
        source.start(0);
      }
    } catch {
      // Ignore unlock failures; text subtitle always remains visible
    }
  }, []);

  const stop = useCallback(() => {
    if (currentAudioRef.current) {
      currentAudioRef.current.pause();
      currentAudioRef.current = null;
    }
    if (typeof window !== 'undefined' && window.speechSynthesis) {
      window.speechSynthesis.cancel();
    }
    setIsPlaying(false);
  }, []);

  const play = useCallback(({ text, audioB64, audioMime, language, onEnd }) => {
    stop();
    setAutoplayBlocked(false);

    if (audioB64 && audioMime) {
      const audio = new Audio(`data:${audioMime};base64,${audioB64}`);
      currentAudioRef.current = audio;
      setIsPlaying(true);
      audio.onended = () => {
        setIsPlaying(false);
        onEnd?.();
      };
      audio.onerror = () => {
        setIsPlaying(false);
        onEnd?.();
      };
      audio.play().catch((err) => {
        setIsPlaying(false);
        if (err?.name === 'NotAllowedError') {
          setAutoplayBlocked(true);
        }
        onEnd?.();
      });
      return;
    }

    // Default TTS_PROVIDER=browser -> window.speechSynthesis
    if (text && typeof window !== 'undefined' && window.speechSynthesis) {
      try {
        const utter = new SpeechSynthesisUtterance(text);
        utter.lang = language === 'hi' || language === 'hinglish' ? 'hi-IN' : 'en-IN';
        utter.rate = 1.02;
        utter.onstart = () => setIsPlaying(true);
        utter.onend = () => {
          setIsPlaying(false);
          onEnd?.();
        };
        utter.onerror = () => {
          setIsPlaying(false);
          onEnd?.();
        };
        window.speechSynthesis.speak(utter);
      } catch {
        setIsPlaying(false);
        onEnd?.();
      }
    } else {
      onEnd?.();
    }
  }, [stop]);

  return { isPlaying, autoplayBlocked, unlock, play, stop };
}
