import { useCallback, useRef, useState } from 'react';

export function formatTextForSpeech(text) {
  if (!text) return '';
  let out = String(text);

  // Replace time ranges like "4:00 PM–5:00 PM" or "4:00 PM - 5:00 PM" with "4 PM to 5 PM"
  out = out.replace(
    /(\d{1,2}):00\s*(AM|PM)\s*[–—-]\s*(\d{1,2}):00\s*(AM|PM)/gi,
    '$1 $2 to $3 $4'
  );
  out = out.replace(
    /(\d{1,2}(?::\d{2})?)\s*(AM|PM)\s*[–—-]\s*(\d{1,2}(?::\d{2})?)\s*(AM|PM)/gi,
    (_, t1, ap1, t2, ap2) => `${t1.replace(/:00$/, '')} ${ap1} to ${t2.replace(/:00$/, '')} ${ap2}`
  );
  // Strip ":00" from standalone times like "4:00 PM" -> "4 PM"
  out = out.replace(/\b(\d{1,2}):00\s*(AM|PM)\b/gi, '$1 $2');

  // Spell out 4-digit PINs (e.g. "3389" -> "3, 3, 8, 9"), preserving 4-digit years like 2026 unless preceded by PIN/code
  out = out.replace(
    /(PIN|code)(\s+is|\s*[:#-])?\s*(\d)(\d)(\d)(\d)\b/gi,
    (_, label, sep, d1, d2, d3, d4) => `${label}${sep || ' '}${d1}, ${d2}, ${d3}, ${d4}`
  );
  out = out.replace(/\b(\d)(\d)(\d)(\d)\b/g, (match, d1, d2, d3, d4) => {
    if (d1 === '2' && d2 === '0') return match;
    return `${d1}, ${d2}, ${d3}, ${d4}`;
  });

  return out;
}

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
        const spokenText = formatTextForSpeech(text);
        const utter = new SpeechSynthesisUtterance(spokenText);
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
