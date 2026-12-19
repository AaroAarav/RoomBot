import React, { useEffect, useRef } from 'react';

function formatTimer(sec) {
  if (sec === null || sec === undefined) return '--:--';
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export default function CheckInPanel({ roomStatus, countdownSec, busyAction, onCheckIn, onEndEarly }) {
  const current = roomStatus?.current_booking;
  const maxCountdownRef = useRef(null);

  useEffect(() => {
    if (roomStatus?.status === 'AWAITING_CHECKIN' && countdownSec !== null) {
      if (maxCountdownRef.current === null || countdownSec > maxCountdownRef.current) {
        maxCountdownRef.current = Math.max(countdownSec, 60);
      }
    } else if (roomStatus?.status !== 'AWAITING_CHECKIN') {
      maxCountdownRef.current = null;
    }
  }, [roomStatus?.status, countdownSec]);

  if (!current) return null;

  const firstName = (current.booker_name || 'Guest').split(' ')[0];

  if (roomStatus.status === 'AWAITING_CHECKIN') {
    const total = maxCountdownRef.current || 600;
    const pct = countdownSec !== null ? Math.max(0, Math.min(100, (countdownSec / total) * 100)) : 100;

    return (
      <div className="w-full overflow-hidden rounded-2xl border border-amber-400/50 bg-amber-500/15 shadow-2xl select-none">
        <div className="p-5">
          <div className="flex items-center justify-between gap-3">
            <div>
              <div className="text-[11px] font-extrabold uppercase tracking-widest text-amber-300">
                Check-In Required
              </div>
              <div className="mt-0.5 text-base font-bold text-white">
                {firstName}&rsquo;s meeting · {current.start_local} – {current.end_local}
              </div>
            </div>
            <div className="rounded-xl bg-slate-950/70 px-3.5 py-1.5 text-right">
              <div className="text-[10px] font-bold uppercase tracking-widest text-amber-300/80">
                Releases in
              </div>
              <div className="font-mono text-2xl font-black tabular-nums text-amber-300 leading-tight">
                {formatTimer(countdownSec)}
              </div>
            </div>
          </div>

          <button
            type="button"
            disabled={busyAction}
            onClick={() => onCheckIn(current.id)}
            className="mt-4 min-h-[56px] w-full rounded-xl bg-amber-400 px-6 text-lg font-extrabold text-slate-950 shadow-lg shadow-amber-500/25 transition hover:bg-amber-300 active:scale-[0.98] disabled:opacity-60 touch-manipulation"
          >
            {busyAction ? 'Checking in...' : 'Check In Now'}
          </button>
        </div>

        <div className="h-1.5 w-full bg-amber-950/80">
          <div
            className="h-full bg-amber-400 transition-all duration-1000 ease-linear"
            style={{ width: `${pct}%` }}
          />
        </div>
      </div>
    );
  }

  if (roomStatus.status === 'OCCUPIED') {
    return (
      <div className="flex w-full items-center justify-between gap-4 rounded-2xl border border-rose-500/35 bg-rose-950/35 px-5 py-4 shadow-lg select-none">
        <div>
          <div className="text-[11px] font-extrabold uppercase tracking-widest text-rose-300">
            Meeting In Progress
          </div>
          <div className="mt-0.5 text-base font-bold text-white">
            {firstName} · ends {current.end_local}
          </div>
        </div>
        <button
          type="button"
          disabled={busyAction}
          onClick={() => onEndEarly(current.id)}
          className="min-h-[48px] shrink-0 rounded-xl bg-rose-600 px-5 text-sm font-extrabold text-white shadow transition hover:bg-rose-500 active:scale-95 disabled:opacity-60 touch-manipulation"
        >
          {busyAction ? 'Ending...' : 'End Meeting Early'}
        </button>
      </div>
    );
  }

  return null;
}
