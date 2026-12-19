import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';

function formatCountdown(sec) {
  if (sec === null || sec === undefined) return '';
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

function getIstClock() {
  try {
    return new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
    }).format(new Date());
  } catch {
    return new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  }
}

export default function StatusBanner({ roomStatus, rooms = [], countdownSec, demoTimeScale = 1 }) {
  const navigate = useNavigate();
  const [clock, setClock] = useState(getIstClock);

  useEffect(() => {
    const id = setInterval(() => setClock(getIstClock()), 15000);
    return () => clearInterval(id);
  }, []);

  const status = roomStatus?.status || 'FREE';

  const themes = {
    FREE: {
      strip: 'border-emerald-500/30 bg-emerald-500/10',
      dot: 'bg-emerald-400 shadow-[0_0_12px_rgba(52,211,153,0.9)]',
      pill: 'bg-emerald-500/20 text-emerald-300 border border-emerald-400/30',
      label: 'FREE NOW',
      sub: roomStatus?.next_booking
        ? `Available until ${roomStatus.next_booking.start_local}`
        : 'Available all day',
    },
    AWAITING_CHECKIN: {
      strip: 'border-amber-400/45 bg-amber-500/15',
      dot: 'bg-amber-400 shadow-[0_0_14px_rgba(251,191,36,0.95)] animate-pulse',
      pill: 'bg-amber-400 text-slate-950 font-extrabold',
      label: 'CHECK-IN NEEDED',
      sub: roomStatus?.current_booking
        ? `${roomStatus.current_booking.booker_name.split(' ')[0]} · ${roomStatus.current_booking.start_local} – ${roomStatus.current_booking.end_local}`
        : 'Confirm presence before release',
    },
    OCCUPIED: {
      strip: 'border-rose-500/35 bg-rose-500/10',
      dot: 'bg-rose-500 shadow-[0_0_12px_rgba(244,63,94,0.9)]',
      pill: 'bg-rose-500/20 text-rose-300 border border-rose-400/30',
      label: 'OCCUPIED',
      sub: roomStatus?.current_booking
        ? `${roomStatus.current_booking.booker_name.split(' ')[0]} · until ${roomStatus.current_booking.end_local}`
        : 'Meeting in progress',
    },
    BOOKED: {
      strip: 'border-rose-500/35 bg-rose-500/10',
      dot: 'bg-rose-500 shadow-[0_0_12px_rgba(244,63,94,0.9)]',
      pill: 'bg-rose-500/20 text-rose-300 border border-rose-400/30',
      label: 'BOOKED',
      sub: roomStatus?.current_booking
        ? `${roomStatus.current_booking.booker_name.split(' ')[0]} · ${roomStatus.current_booking.start_local} – ${roomStatus.current_booking.end_local}`
        : 'Reserved',
    },
  };

  const t = themes[status] || themes.FREE;

  return (
    <header className="sticky top-0 z-30 border-b border-white/10 bg-[#080d18]/90 backdrop-blur-xl select-none">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
        {/* Left: Room identity + switcher + capacity */}
        <div className="flex items-center gap-3 min-w-0">
          <span className={`h-3.5 w-3.5 shrink-0 rounded-full ${t.dot}`} />
          <div className="min-w-0">
            <div className="flex items-center gap-2.5 flex-wrap">
              {rooms.length > 1 ? (
                <div className="relative flex items-center">
                  <select
                    aria-label="Switch meeting room"
                    value={roomStatus?.room_id || ''}
                    onChange={(e) => navigate(`/kiosk/${e.target.value}`)}
                    className="min-h-[48px] cursor-pointer appearance-none rounded-xl bg-transparent pr-7 text-xl font-extrabold tracking-tight text-white focus:outline-none sm:text-2xl"
                  >
                    {rooms.map((r) => (
                      <option key={r.id} value={r.id} className="bg-slate-900 text-white">
                        {r.name}
                      </option>
                    ))}
                  </select>
                  <svg
                    className="pointer-events-none -ml-5 h-4 w-4 text-slate-400"
                    fill="none"
                    viewBox="0 0 24 24"
                    stroke="currentColor"
                    strokeWidth={2.5}
                  >
                    <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
                  </svg>
                </div>
              ) : (
                <h1 className="truncate text-xl font-extrabold tracking-tight text-white sm:text-2xl">
                  {roomStatus?.room_name || 'RoomBot'}
                </h1>
              )}

              {roomStatus?.capacity && (
                <span className="inline-flex items-center gap-1 rounded-full border border-white/10 bg-white/5 px-2.5 py-1 text-xs font-semibold text-slate-300">
                  <svg className="h-3.5 w-3.5 text-slate-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0z" />
                  </svg>
                  {roomStatus.capacity} seats
                </span>
              )}

              {demoTimeScale > 1 && (
                <span className="rounded-full border border-amber-400/40 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-wider text-amber-300">
                  DEMO ×{demoTimeScale}
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Right: Status pill + countdown + live IST clock */}
        <div className="flex items-center gap-3">
          <div className={`hidden items-center gap-2 rounded-xl border px-3 py-1.5 sm:flex ${t.strip}`}>
            <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold tracking-wider ${t.pill}`}>
              {t.label}
            </span>
            <span className="text-xs font-medium text-slate-200">{t.sub}</span>
          </div>

          {status === 'AWAITING_CHECKIN' && countdownSec !== null && (
            <div className="rounded-xl border border-amber-400/40 bg-amber-500/15 px-3 py-1 text-center">
              <div className="font-mono text-lg font-extrabold tabular-nums text-amber-300 leading-tight">
                {formatCountdown(countdownSec)}
              </div>
            </div>
          )}

          <div className="text-right">
            <div className="font-mono text-base font-bold tabular-nums text-white sm:text-lg">
              {clock}
            </div>
            <div className="text-[10px] font-semibold uppercase tracking-widest text-slate-400">
              IST
            </div>
          </div>
        </div>
      </div>

      {/* Mobile compact status sub-strip */}
      <div className={`flex items-center justify-between border-t border-white/5 px-4 py-2 sm:hidden ${t.strip}`}>
        <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold tracking-wider ${t.pill}`}>
          {t.label}
        </span>
        <span className="truncate pl-2 text-xs font-medium text-slate-200">{t.sub}</span>
      </div>
    </header>
  );
}
