import React, { useEffect, useState } from 'react';
import { Link, Navigate, Route, Routes } from 'react-router-dom';
import { fetchRooms } from './api';
import Kiosk from './pages/Kiosk';

function RoomSelector() {
  const [rooms, setRooms] = useState([]);
  const [error, setError] = useState('');

  useEffect(() => {
    fetchRooms()
      .then((data) => setRooms(data.rooms || []))
      .catch((err) => setError(err.message || 'Could not load rooms'));
  }, []);

  return (
    <div className="min-h-[100dvh] bg-[#060a12] px-6 py-12 text-slate-100">
      <div className="mx-auto max-w-4xl">
        <div className="inline-flex items-center gap-2 rounded-full border border-emerald-400/30 bg-emerald-500/10 px-3 py-1 text-xs font-bold uppercase tracking-widest text-emerald-300">
          <span className="h-2 w-2 rounded-full bg-emerald-400" />
          RoomBot Kiosk Display
        </div>
        <h1 className="mt-4 text-4xl font-black tracking-tight text-white sm:text-5xl">
          Select a Meeting Room
        </h1>
        <p className="mt-2 text-base text-slate-400">
          Mount any tablet outside a room and open its dedicated voice kiosk.
        </p>

        {error && (
          <div className="mt-6 rounded-2xl border border-rose-500/40 bg-rose-950/50 p-4 text-sm text-rose-200">
            {error}
          </div>
        )}

        <div className="mt-8 grid grid-cols-1 gap-4 sm:grid-cols-3">
          {rooms.map((r) => (
            <Link
              key={r.id}
              to={`/kiosk/${r.id}`}
              className="group flex min-h-[160px] flex-col justify-between rounded-3xl border border-white/10 bg-slate-900/80 p-6 shadow-xl transition hover:border-emerald-400/50 hover:bg-slate-800/80 active:scale-[0.98]"
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div className="text-xl font-extrabold text-white group-hover:text-emerald-300">
                    {r.name}
                  </div>
                  <span className="rounded-full border border-white/10 bg-white/5 px-2.5 py-0.5 text-xs font-semibold text-slate-300">
                    {r.capacity} seats
                  </span>
                </div>
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {(r.features || []).map((f) => (
                    <span
                      key={f}
                      className="rounded-full bg-white/5 px-2.5 py-0.5 text-[11px] font-medium text-slate-400"
                    >
                      {f.replace('_', ' ')}
                    </span>
                  ))}
                </div>
              </div>
              <div className="mt-5 text-xs font-bold uppercase tracking-wider text-emerald-400">
                Open Kiosk →
              </div>
            </Link>
          ))}
        </div>
      </div>
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<RoomSelector />} />
      <Route path="/kiosk/:roomId" element={<Kiosk />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
