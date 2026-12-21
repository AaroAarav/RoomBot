import React, { useMemo, useState } from 'react';

const DURATIONS = [15, 30, 45, 60];
const QUICK_NAMES = ['Priya Sharma', 'Rohan Verma', 'Ananya Iyer', 'Vikram Rao'];

function toLocalIso(date) {
  const pad = (n) => String(n).padStart(2, '0');
  const y = date.getFullYear();
  const mo = pad(date.getMonth() + 1);
  const d = pad(date.getDate());
  const h = pad(date.getHours());
  const mi = pad(date.getMinutes());
  const offsetMin = -date.getTimezoneOffset();
  const sign = offsetMin >= 0 ? '+' : '-';
  const abs = Math.abs(offsetMin);
  return `${y}-${mo}-${d}T${h}:${mi}:00${sign}${pad(Math.floor(abs / 60))}:${pad(abs % 60)}`;
}

function formatChipTime(date) {
  const h = date.getHours() % 12 || 12;
  const m = String(date.getMinutes()).padStart(2, '0');
  const ap = date.getHours() < 12 ? 'AM' : 'PM';
  return `${h}:${m} ${ap}`;
}

function overlapsSchedule(startMs, durMin, schedule) {
  const endMs = startMs + durMin * 60 * 1000;
  return (schedule || []).some((b) => {
    const bs = Date.parse(b.start_ts);
    const be = Date.parse(b.end_ts);
    return startMs < be && endMs > bs;
  });
}

export default function TimePickerFallback({ isOpen, todaySchedule = [], onClose, onSubmit }) {
  const [duration, setDuration] = useState(30);
  const [name, setName] = useState('');

  const slots = useMemo(() => {
    const now = new Date();
    const list = [];

    if (!overlapsSchedule(now.getTime(), duration, todaySchedule) && now.getHours() >= 9 && now.getHours() < 19) {
      list.push({ label: 'Now', iso: toLocalIso(now) });
    }

    const cursor = new Date(now);
    cursor.setSeconds(0, 0);
    const rem = cursor.getMinutes() % 30;
    cursor.setMinutes(cursor.getMinutes() + (rem === 0 ? 30 : 30 - rem));

    let checked = 0;
    while (list.length < 7 && checked < 16) {
      const d = new Date(cursor.getTime() + checked * 30 * 60 * 1000);
      checked += 1;
      const end = new Date(d.getTime() + duration * 60 * 1000);
      if (d.getHours() < 9 || end.getHours() > 19 || (end.getHours() === 19 && end.getMinutes() > 0)) {
        continue;
      }
      if (!overlapsSchedule(d.getTime(), duration, todaySchedule)) {
        list.push({ label: formatChipTime(d), iso: toLocalIso(d) });
      }
    }

    if (list.length === 0) {
      list.push({ label: 'Now', iso: toLocalIso(now) });
    }
    return list;
  }, [isOpen, duration, todaySchedule]);

  const [selectedIso, setSelectedIso] = useState('');

  if (!isOpen) return null;

  const activeSlot = slots.find((s) => s.iso === selectedIso) || slots[0];
  const activeIso = activeSlot?.iso;

  const handleSubmit = (e) => {
    e.preventDefault();
    const trimmedName = name.trim();
    const namePart = trimmedName ? `, ${trimmedName}` : '';
    const structuredText = `Book ${activeIso} for ${duration} min${namePart}`;
    const labelParts = [activeSlot?.label || 'Now', `${duration} min`];
    if (trimmedName) labelParts.push(trimmedName);
    const displayLabel = `Touch booking: ${labelParts.join(' · ')}`;
    onSubmit({ structuredText, displayLabel });
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/75 p-0 backdrop-blur-sm sm:items-center sm:p-4">
      <div className="w-full max-w-lg rounded-t-3xl border border-white/15 bg-slate-900 p-6 pb-[calc(1.5rem+env(safe-area-inset-bottom))] shadow-2xl sm:rounded-3xl sm:pb-6">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-xl font-extrabold text-white">Book by Touch</h3>
            <p className="text-xs text-slate-400">Select an open slot and duration</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="min-h-[48px] rounded-xl border border-white/10 bg-white/5 px-4 text-xs font-bold text-slate-300 hover:bg-white/10"
          >
            Close
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-5 space-y-5">
          <div>
            <label className="block text-[11px] font-extrabold uppercase tracking-widest text-slate-400">
              Free Start Slots
            </label>
            <div className="mt-2 flex flex-wrap gap-2">
              {slots.map((s) => (
                <button
                  key={s.iso}
                  type="button"
                  onClick={() => setSelectedIso(s.iso)}
                  className={`min-h-[48px] rounded-xl px-4 text-sm font-bold transition active:scale-95 touch-manipulation ${
                    activeIso === s.iso
                      ? 'bg-emerald-500 text-slate-950 shadow-lg shadow-emerald-500/20'
                      : 'border border-white/10 bg-slate-800 text-slate-200 hover:bg-slate-700'
                  }`}
                >
                  {s.label}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="block text-[11px] font-extrabold uppercase tracking-widest text-slate-400">
              Duration
            </label>
            <div className="mt-2 grid grid-cols-4 gap-2">
              {DURATIONS.map((d) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => setDuration(d)}
                  className={`min-h-[48px] rounded-xl text-sm font-extrabold transition active:scale-95 touch-manipulation ${
                    duration === d
                      ? 'bg-sky-500 text-slate-950 shadow-lg shadow-sky-500/20'
                      : 'border border-white/10 bg-slate-800 text-slate-200 hover:bg-slate-700'
                  }`}
                >
                  {d}m
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="block text-[11px] font-extrabold uppercase tracking-widest text-slate-400">
              Your Name
            </label>
            <input
              type="text"
              name="roombot-guest-name"
              autoComplete="off"
              autoCorrect="off"
              spellCheck={false}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Enter name or tap quick-pick"
              className="mt-2 min-h-[48px] w-full rounded-xl border border-white/15 bg-slate-950 px-4 text-sm text-white placeholder-slate-500 focus:border-emerald-400 focus:outline-none"
            />
            <div className="mt-2 flex flex-wrap gap-1.5">
              {QUICK_NAMES.map((qn) => (
                <button
                  key={qn}
                  type="button"
                  onClick={() => setName(qn)}
                  className={`min-h-[36px] rounded-full px-3 text-xs font-semibold transition ${
                    name === qn
                      ? 'bg-white text-slate-950'
                      : 'border border-white/10 bg-white/5 text-slate-300 hover:bg-white/10'
                  }`}
                >
                  {qn}
                </button>
              ))}
            </div>
          </div>

          <button
            type="submit"
            className="min-h-[54px] w-full rounded-xl bg-emerald-500 text-base font-extrabold text-slate-950 shadow-lg shadow-emerald-500/25 transition hover:bg-emerald-400 active:scale-[0.98] touch-manipulation"
          >
            Book Room
          </button>
        </form>
      </div>
    </div>
  );
}
