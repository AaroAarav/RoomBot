import React from 'react';

function formatSec(sec) {
  return `0:${String(Math.min(15, Math.max(0, sec))).padStart(2, '0')}`;
}

export default function TalkButton({ uiState, roomStatusKind = 'FREE', elapsedSec, micDisabled, onTap, onReplay }) {
  const isListening = uiState === 'LISTENING';
  const isThinking = uiState === 'THINKING';
  const isSpeaking = uiState === 'SPEAKING';

  const idleAccent =
    roomStatusKind === 'AWAITING_CHECKIN'
      ? 'from-amber-400 to-amber-600 shadow-amber-500/35 text-slate-950'
      : roomStatusKind === 'OCCUPIED' || roomStatusKind === 'BOOKED'
      ? 'from-rose-500 to-rose-700 shadow-rose-600/35 text-white'
      : 'from-emerald-400 to-teal-600 shadow-emerald-500/35 text-slate-950';

  let orbClass = `bg-gradient-to-br ${idleAccent} hover:brightness-110`;
  let primaryHint = 'Tap to Speak · बोलें';
  let subHint = 'Hindi · Hinglish · English';

  if (micDisabled) {
    orbClass = 'bg-slate-800 border border-white/10 text-slate-400 cursor-not-allowed shadow-none';
    primaryHint = 'Microphone Off';
    subHint = 'Use touch picker to book';
  } else if (isListening) {
    orbClass = 'bg-gradient-to-br from-rose-500 to-red-600 text-white shadow-rose-500/50';
    primaryHint = 'Tap to Stop';
    subHint = `${formatSec(elapsedSec)} / 0:15`;
  } else if (isThinking) {
    orbClass = 'bg-gradient-to-br from-indigo-500 to-blue-700 text-white shadow-indigo-500/40 cursor-wait';
    primaryHint = 'Understanding...';
    subHint = 'Samajh raha hoon';
  } else if (isSpeaking) {
    orbClass = 'bg-gradient-to-br from-sky-400 to-blue-600 text-white shadow-sky-500/40 hover:brightness-110';
    primaryHint = 'Tap to Reply';
    subHint = 'RoomBot speaking';
  }

  return (
    <div className="flex flex-col items-center gap-3.5 select-none">
      <div className="relative flex items-center justify-center">
        {isListening && (
          <>
            <span className="animate-orb-ring pointer-events-none absolute inset-0 rounded-full border-2 border-rose-400/70 bg-rose-500/20" />
            <span className="animate-orb-ring-delayed pointer-events-none absolute inset-0 rounded-full border-2 border-rose-400/50" />
          </>
        )}

        <button
          type="button"
          disabled={micDisabled || isThinking}
          aria-label={primaryHint}
          title={micDisabled ? 'Mic unavailable — open touch picker' : primaryHint}
          onClick={onTap}
          className={`relative z-10 flex h-36 w-36 flex-col items-center justify-center rounded-full shadow-2xl transition-all duration-200 touch-manipulation select-none active:scale-95 ${orbClass}`}
        >
          {isThinking ? (
            <div className="h-12 w-12 animate-spin rounded-full border-[4px] border-white/25 border-t-white" />
          ) : isSpeaking ? (
            <div className="flex h-11 items-end gap-1.5" aria-hidden="true">
              <span className="animate-eq-1 h-10 w-2 rounded-full bg-white" />
              <span className="animate-eq-2 h-10 w-2 rounded-full bg-white" />
              <span className="animate-eq-3 h-10 w-2 rounded-full bg-white" />
              <span className="animate-eq-4 h-10 w-2 rounded-full bg-white" />
            </div>
          ) : isListening ? (
            <div className="flex flex-col items-center">
              <span className="h-8 w-8 rounded-lg bg-white shadow" />
              <span className="mt-2 font-mono text-xs font-bold tabular-nums text-white/95">
                {formatSec(elapsedSec)} / 0:15
              </span>
            </div>
          ) : (
            <svg
              className="h-14 w-14"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={2}
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M12 1a3 3 0 00-3 3v8a3 3 0 006 0V4a3 3 0 00-3-3z"
              />
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M19 10v2a7 7 0 01-14 0v-2M12 19v4m-4 0h8"
              />
            </svg>
          )}
        </button>
      </div>

      <div className="text-center">
        <div className="text-base font-bold tracking-tight text-white">{primaryHint}</div>
        <div className="mt-0.5 text-xs font-medium text-slate-400 tabular-nums">{subHint}</div>
      </div>

      {isSpeaking && onReplay && (
        <button
          type="button"
          onClick={onReplay}
          className="inline-flex min-h-[48px] items-center gap-2 rounded-full border border-white/15 bg-white/5 px-5 text-xs font-bold text-slate-200 transition hover:bg-white/10 active:scale-95"
        >
          <svg className="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M15.536 8.464a5 5 0 010 7.072m2.828-9.9a9 9 0 010 12.728M5.586 15H4a1 1 0 01-1-1v-4a1 1 0 011-1h1.586l4.707-4.707C10.923 3.663 12 4.109 12 5v14c0 .891-1.077 1.337-1.707.707L5.586 15z" />
          </svg>
          Replay Audio
        </button>
      )}
    </div>
  );
}
