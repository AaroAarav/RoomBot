import React from 'react';

const REASON_LABELS = {
  next_slot: 'Same room · Next free',
  shortened: 'Shorter slot',
  other_room: 'Larger room',
};

function splitLabel(label, roomName) {
  if (!label) return { room: roomName || '', time: '' };
  const idx = label.indexOf(',');
  if (idx === -1) return { room: roomName || label, time: '' };
  return {
    room: label.slice(0, idx).trim(),
    time: label.slice(idx + 1).trim(),
  };
}

export default function OptionsPanel({ options, onSelect }) {
  if (!options || options.length === 0) return null;

  return (
    <div className="w-full select-none">
      <div className="mb-2.5 flex items-center justify-between text-xs font-bold uppercase tracking-widest text-slate-400">
        <span>Available Alternatives</span>
        <span className="text-slate-500">Tap or say &ldquo;Option 1 / 2&rdquo;</span>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {options.slice(0, 2).map((opt, idx) => {
          const { room, time } = splitLabel(opt.label, opt.room_name);
          const reason = REASON_LABELS[opt.kind] || opt.kind.replace('_', ' ');

          return (
            <button
              key={opt.id}
              type="button"
              onClick={() => onSelect(opt)}
              className="group flex min-h-[112px] flex-col justify-between rounded-2xl border border-sky-400/35 bg-slate-900/90 p-5 text-left shadow-xl transition hover:border-sky-300 hover:bg-slate-800/90 active:scale-[0.98] touch-manipulation"
            >
              <div className="flex w-full items-center justify-between gap-2">
                <span className="rounded-full bg-sky-500/20 px-3 py-1 text-xs font-extrabold text-sky-300">
                  Option {idx + 1}
                </span>
                <span className="rounded-full border border-white/10 bg-white/5 px-2.5 py-0.5 text-[11px] font-semibold text-slate-300">
                  {reason}
                </span>
              </div>
              <div className="mt-3">
                <div className="text-lg font-extrabold text-white group-hover:text-sky-200">
                  {room}
                </div>
                {time && (
                  <div className="mt-0.5 font-mono text-sm font-semibold text-slate-300">
                    {time}
                  </div>
                )}
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
