import { useCallback, useEffect, useRef, useState } from 'react';

const MIN_DURATION_MS = 500;
const MAX_DURATION_MS = 15000;

function pickSupportedMimeType() {
  if (typeof window === 'undefined' || typeof window.MediaRecorder === 'undefined') {
    return '';
  }
  const candidates = [
    'audio/webm;codecs=opus',
    'audio/mp4',
    'audio/webm',
  ];
  for (const mime of candidates) {
    if (window.MediaRecorder.isTypeSupported(mime)) {
      return mime;
    }
  }
  return '';
}

export function useRecorder({ onComplete, onTooShort, onMicError }) {
  const [isRecording, setIsRecording] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [micDisabled, setMicDisabled] = useState(false);

  const recorderRef = useRef(null);
  const streamRef = useRef(null);
  const chunksRef = useRef([]);
  const startedAtRef = useRef(0);
  const maxTimerRef = useRef(null);
  const tickTimerRef = useRef(null);

  const cleanupTimers = useCallback(() => {
    if (maxTimerRef.current) {
      clearTimeout(maxTimerRef.current);
      maxTimerRef.current = null;
    }
    if (tickTimerRef.current) {
      clearInterval(tickTimerRef.current);
      tickTimerRef.current = null;
    }
  }, []);

  const stopStream = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
  }, []);

  const stop = useCallback(() => {
    cleanupTimers();
    if (recorderRef.current && recorderRef.current.state !== 'inactive') {
      recorderRef.current.stop();
    }
    setIsRecording(false);
  }, [cleanupTimers]);

  const start = useCallback(async () => {
    if (!navigator.mediaDevices?.getUserMedia || typeof window.MediaRecorder === 'undefined') {
      setMicDisabled(true);
      onMicError?.('Mic unavailable — use the on-screen picker.');
      return false;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      chunksRef.current = [];

      const mimeType = pickSupportedMimeType();
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);

      recorderRef.current = recorder;
      startedAtRef.current = Date.now();
      setElapsedSec(0);
      setIsRecording(true);

      recorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) {
          chunksRef.current.push(e.data);
        }
      };

      recorder.onstop = () => {
        const durationMs = Date.now() - startedAtRef.current;
        const actualMime = recorder.mimeType || mimeType || 'audio/webm';
        const blob = new Blob(chunksRef.current, { type: actualMime });
        cleanupTimers();
        stopStream();
        setIsRecording(false);
        setElapsedSec(0);

        if (durationMs < MIN_DURATION_MS) {
          onTooShort?.();
          return;
        }
        onComplete?.(blob, actualMime);
      };

      recorder.start();

      tickTimerRef.current = setInterval(() => {
        setElapsedSec(Math.min(15, Math.floor((Date.now() - startedAtRef.current) / 1000)));
      }, 250);

      maxTimerRef.current = setTimeout(() => {
        stop();
      }, MAX_DURATION_MS);

      return true;
    } catch (err) {
      stopStream();
      setIsRecording(false);
      if (err?.name === 'NotAllowedError' || err?.name === 'NotFoundError') {
        setMicDisabled(true);
        onMicError?.('Mic access nahi hai — screen se book karein.');
      } else {
        onMicError?.('Mic error — please use the touch picker.');
      }
      return false;
    }
  }, [cleanupTimers, onComplete, onMicError, onTooShort, stop, stopStream]);

  useEffect(() => {
    return () => {
      cleanupTimers();
      stopStream();
    };
  }, [cleanupTimers, stopStream]);

  return { isRecording, elapsedSec, micDisabled, start, stop };
}
