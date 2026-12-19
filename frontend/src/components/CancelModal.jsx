import React, { useEffect, useState } from 'react';

const KEYS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', 'Clear', '0', '⌫'];

export default function CancelModal({ booking, errorMsg, busy, onClose, onSubmit }) {
  const [pin, setPin] = useState('');
  const [shakeKey, setShakeKey] = useState(0);

  useEffect(() => {
    setPin('');
  }, [booking?.id]);

  useEffect(() => {
    if (errorMsg) {
      setShakeKey((k) => k + 1);
      setPin('');
    }
  }, [errorMsg]);

  if (!booking) return null;

  const handleKey = (k) => {
    if (k === 'Clear') {
      setPin('');
    } else if (k === '⌫') {
      setPin((p) => p.slice(0, -1));
    } else if (pin.length < 4) {
      setPin((p) => p + k);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm select-none">
      <div className="w-full max-w-sm rounded-3xl border border-white/15 bg-slate-900 p-6 shadow-2xl">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-lg font-extrabold text-white">Cancel Booking</h3>
            <p className="text-xs text-slate-400">
              {booking.start_local} – {booking.end_local}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="min-h-[48px] rounded-xl border border-white/10 bg-white/5 px-3.5 text-xs font-bold text-slate-300 hover:bg-white/10"
          >
            Close
          </button>
        </div>

        <p className="mt-3 text-xs text-slate-400">
          Enter the 4-digit cancel PIN shown at booking confirmation:
        </p>

        {/* 4-box PIN display with shake animation on 403 */}
        <div
          key={shakeKey}
          className={`mt-4 flex justify-center gap-3 ${shakeKey > 0 ? 'animate-shake' : ''}`}
        >
          {[0, 1, 2, 3].map((idx) => {
            const filled = Boolean(pin[idx]);
            return (
              <div
                key={idx}
                className={`flex h-16 w-14 items-center justify-center rounded-2xl border-2 font-mono text-2xl font-black transition ${
                  errorMsg && !filled
                    ? 'border-rose-500/70 bg-rose-950/30 text-white'
                    : filled
                    ? 'border-sky-400 bg-slate-950 text-white'
                    : 'border-white/15 bg-slate-950/80 text-slate-600'
                }`}
              >
                {pin[idx] || '•'}
              </div>
            );
          })}
        </div>

        {errorMsg && (
          <p className="mt-3 text-center text-xs font-bold text-rose-400">{errorMsg}</p>
        )}

        {/* Tablet-friendly 3x4 keypad */}
        <div className="mt-5 grid grid-cols-3 gap-2.5">
          {KEYS.map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => handleKey(k)}
              className="min-h-[56px] rounded-2xl border border-white/10 bg-slate-800 text-lg font-extrabold text-white transition hover:bg-slate-700 active:scale-95 touch-manipulation"
            >
              {k}
            </button>
          ))}
        </div>

        <button
          type="button"
          disabled={pin.length !== 4 || busy}
          onClick={() => onSubmit(booking.id, pin)}
          className="mt-4 min-h-[54px] w-full rounded-2xl bg-rose-600 text-sm font-extrabold text-white shadow-lg shadow-rose-600/25 transition hover:bg-rose-500 active:scale-[0.98] disabled:opacity-40 touch-manipulation"
        >
          {busy ? 'Cancelling...' : 'Confirm Cancellation'}
        </button>
      </div>
    </div>
  );
}
