import React from 'react';
import { bookingIcsUrl } from '../api';

const STATUS_STYLES = {
  CONFIRMED: {
    bar: 'bg-sky-400',
    pill: 'bg-sky-500/15 text-sky-300 border border-sky-400/25',
    label: 'Booked',
  },
  AWAITING_CHECKIN: {
    bar: 'bg-amber-400',
    pill: 'bg-amber-500/20 text-amber-300 border border-amber-400/30',
    label: 'Check-In',
  },
  CHECKED_IN: {
    bar: 'bg-rose-500',
    pill: 'bg-rose-500/20 text-rose-300 border border-rose-400/30',
    label: 'Occupied',
  },
};

function nowIstLabel() {
  try {
    return new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
    }).format(new Date());
  } catch {
    return 'Now';
  }
}

export default function ScheduleList({ schedule, onRequestCancel, onOpenTouchPicker }) {
  const nowMs = Date.now();
  const items = schedule || [];

  return (
    <section className="flex h-full flex-col rounded-3xl border border-white/10 bg-slate-900/65 p-5 shadow-2xl backdrop-blur-md">
      <div className="flex items-center justify-between gap-2 pb-4 border-b border-white/10">
        <div>
          <h2 className="text-xs font-extrabold uppercase tracking-widest text-slate-400">
            Today&rsquo;s Timeline
          </h2>
          <p className="mt-0.5 text-xs text-slate-500">
            {items.length === 0 ? 'Clear schedule' : `${items.length} upcoming`}
          </p>
        </div>

        {onOpenTouchPicker && (
          <button
            type="button"
            onClick={onOpenTouchPicker}
            className="inline-flex min-h-[48px] items-center gap-1.5 rounded-xl border border-white/15 bg-white/5 px-3.5 text-xs font-bold text-slate-200 transition hover:bg-white/10 active:scale-95 touch-manipulation"
          >
            <svg className="h-4 w-4 text-emerald-400" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 4v16m8-8H4" />
            </svg>
            Book by touch
          </button>
        )}
      </div>

      {/* Current-time indicator */}
      <div className="my-3 flex items-center gap-2 select-none">
        <span className="h-2 w-2 rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.9)]" />
        <span className="font-mono text-[11px] font-bold uppercase tracking-wider text-emerald-400">
          Now · {nowIstLabel()}
        </span>
        <div className="h-px flex-1 bg-gradient-to-r from-emerald-400/50 to-transparent" />
      </div>

      {/* Scrollable timeline list */}
      <div className="flex-1 overflow-y-auto pr-1">
        {items.length === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-white/10 py-12 text-center">
            <div className="text-sm font-semibold text-slate-300">No bookings yet today</div>
            <p className="mt-1 max-w-[220px] text-xs text-slate-500">
              Tap the microphone or use &ldquo;Book by touch&rdquo; to reserve this room.
            </p>
          </div>
        ) : (
          <ul className="space-y-2.5">
            {items.map((b) => {
              // Corridor privacy: display First Name + Time only
              const firstName = (b.booker_name || 'Guest').split(' ')[0];
              const st = STATUS_STYLES[b.status] || STATUS_STYLES.CONFIRMED;
              const canCancel = b.status === 'CONFIRMED' || b.status === 'AWAITING_CHECKIN';
              const isLive =
                b.status === 'CHECKED_IN' ||
                b.status === 'AWAITING_CHECKIN' ||
                (Date.parse(b.start_ts) <= nowMs && Date.parse(b.end_ts) > nowMs);

              return (
                <li
                  key={b.id}
                  className={`relative flex items-center justify-between gap-3 overflow-hidden rounded-2xl border p-3.5 pl-5 transition ${
                    isLive
                      ? 'border-white/20 bg-white/[0.06]'
                      : 'border-white/5 bg-slate-950/60 hover:border-white/10'
                  }`}
                >
                  <span className={`absolute bottom-0 left-0 top-0 w-1.5 ${st.bar}`} />

                  <div className="min-w-0">
                    <div className="font-mono text-sm font-bold text-white tabular-nums">
                      {b.start_local} – {b.end_local}
                    </div>
                    <div className="mt-1 flex items-center gap-2 text-xs text-slate-400">
                      <span className="truncate font-semibold text-slate-200">{firstName}</span>
                      <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider ${st.pill}`}>
                        {st.label}
                      </span>
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-1.5">
                    <a
                      href={bookingIcsUrl(b.id)}
                      title="Download .ics"
                      className="inline-flex min-h-[44px] items-center rounded-xl border border-white/10 bg-white/5 px-3 text-xs font-bold text-slate-300 hover:bg-white/10"
                    >
                      .ics
                    </a>
                    {canCancel && (
                      <button
                        type="button"
                        onClick={() => onRequestCancel(b)}
                        className="min-h-[44px] rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 text-xs font-bold text-rose-300 transition hover:bg-rose-500/20 active:scale-95 touch-manipulation"
                      >
                        Cancel
                      </button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}
