import React, { useState } from 'react';
import { bookingIcsUrl } from '../api';

function spacedPin(code) {
  return String(code || '').split('').join(' ');
}

export default function TranscriptSubtitle({
  transcript,
  replyText,
  sessionState,
  activeBooking,
  visibleCancelCode,
  autoplayBlocked,
  onReplay,
  onConfirmTouch,
  onDenyTouch,
}) {
  const [nameInput, setNameInput] = useState('');

  if (!transcript && !replyText && !visibleCancelCode) {
    return null;
  }

  const showConfirmCard = sessionState === 'CONFIRMING' && activeBooking;

  return (
    <div className="w-full rounded-2xl border border-white/10 bg-slate-900/80 p-5 shadow-2xl backdrop-blur-md">
      {transcript && (
        <div className="mb-2.5 flex items-baseline gap-2 text-sm text-slate-400">
          <span className="shrink-0 text-[11px] font-bold uppercase tracking-wider text-slate-500">
            You
          </span>
          <span className="italic text-slate-300">&ldquo;{transcript}&rdquo;</span>
        </div>
      )}

      {replyText && (
        <div className="flex items-start justify-between gap-3">
          <p className="text-xl font-bold leading-snug tracking-tight text-white sm:text-2xl">
            {replyText}
          </p>
          <button
            type="button"
            onClick={onReplay}
            aria-label="Replay voice reply"
            className="inline-flex min-h-[48px] shrink-0 items-center gap-1.5 rounded-xl border border-white/10 bg-white/5 px-3.5 text-xs font-bold text-slate-200 transition hover:bg-white/10 active:scale-95"
          >
            <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M15.536 8.464a5 5 0 010 7.072M5.586 15H4a1 1 0 01-1-1v-4a1 1 0 011-1h1.586l4.707-4.707C10.923 3.663 12 4.109 12 5v14c0 .891-1.077 1.337-1.707.707L5.586 15z" />
            </svg>
            Replay
          </button>
        </div>
      )}

      {autoplayBlocked && (
        <p className="mt-2 text-xs font-medium text-amber-300">
          Audio autoplay blocked by browser — tap Replay to hear RoomBot.
        </p>
      )}

      {/* Inline Confirmation Card during CONFIRMING */}
      {showConfirmCard && (
        <div className="mt-4 rounded-xl border border-emerald-400/25 bg-emerald-950/25 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
            <div className="font-bold text-white">
              {activeBooking.room_name} · {activeBooking.start_local} – {activeBooking.end_local}
            </div>
            <span className="rounded-full bg-white/10 px-2.5 py-0.5 text-xs font-semibold text-slate-200">
              {activeBooking.booker_name !== 'Guest' ? activeBooking.booker_name : 'Name optional'}
            </span>
          </div>

          <div className="mt-3 flex flex-col gap-2.5 sm:flex-row">
            <input
              type="text"
              value={nameInput}
              onChange={(e) => setNameInput(e.target.value)}
              placeholder="Your name (optional if spoken)"
              className="min-h-[48px] flex-1 rounded-xl border border-white/15 bg-slate-950/90 px-3.5 text-sm text-white placeholder-slate-500 focus:border-emerald-400 focus:outline-none"
            />
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => {
                  onConfirmTouch(activeBooking.id, nameInput.trim());
                  setNameInput('');
                }}
                className="min-h-[48px] flex-1 rounded-xl bg-emerald-500 px-6 text-sm font-extrabold text-slate-950 shadow-lg shadow-emerald-500/20 transition hover:bg-emerald-400 active:scale-95 sm:flex-none"
              >
                Confirm
              </button>
              <button
                type="button"
                onClick={onDenyTouch}
                className="min-h-[48px] rounded-xl border border-white/15 bg-white/5 px-4 text-sm font-bold text-slate-200 transition hover:bg-white/10 active:scale-95"
              >
                Change
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Prominent Confirmed Banner with spaced 4-digit PIN + 20s shrinking bar */}
      {visibleCancelCode && activeBooking && (
        <div
          key={activeBooking.id + visibleCancelCode}
          className="mt-4 overflow-hidden rounded-xl border border-emerald-400/40 bg-emerald-500/15"
        >
          <div className="flex flex-wrap items-center justify-between gap-4 p-4">
            <div>
              <div className="text-[11px] font-bold uppercase tracking-widest text-emerald-300">
                Booking Confirmed · Cancel PIN
              </div>
              <div className="mt-1 font-mono text-3xl font-black tracking-[0.22em] text-white sm:text-4xl">
                {spacedPin(visibleCancelCode)}
              </div>
              <div className="mt-1 text-xs text-emerald-200/80">
                {activeBooking.room_name} · {activeBooking.start_local} – {activeBooking.end_local}
              </div>
            </div>
            <a
              href={bookingIcsUrl(activeBooking.id)}
              className="inline-flex min-h-[48px] items-center rounded-xl bg-emerald-500 px-4 text-xs font-extrabold text-slate-950 shadow transition hover:bg-emerald-400 active:scale-95"
            >
              Download .ics
            </a>
          </div>
          <div className="h-1.5 w-full bg-emerald-950/80">
            <div className="animate-pin-countdown h-full w-full bg-emerald-400" />
          </div>
        </div>
      )}
    </div>
  );
}
