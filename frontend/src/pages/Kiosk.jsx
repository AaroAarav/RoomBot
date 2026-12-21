import React, { useCallback, useEffect, useReducer, useRef, useState } from 'react';
import { useParams } from 'react-router-dom';

import {
  cancelBooking,
  checkInBooking,
  confirmBooking,
  endBookingEarly,
  fetchHealth,
  fetchRooms,
  sendAudioTurn,
  sendTextTurn,
} from '../api';
import CancelModal from '../components/CancelModal';
import CheckInPanel from '../components/CheckInPanel';
import OptionsPanel from '../components/OptionsPanel';
import ScheduleList from '../components/ScheduleList';
import StatusBanner from '../components/StatusBanner';
import TalkButton from '../components/TalkButton';
import TimePickerFallback from '../components/TimePickerFallback';
import TranscriptSubtitle from '../components/TranscriptSubtitle';
import { useAudioPlayer } from '../hooks/useAudioPlayer';
import { useRecorder } from '../hooks/useRecorder';
import { useRoomStatus } from '../hooks/useRoomStatus';

// All 8 kiosk UI states from DESIGN.md §13.2:
// IDLE | LISTENING | THINKING | SPEAKING | OPTIONS | CHECKIN | ERROR | FALLBACK
const initialState = {
  uiState: 'IDLE',
  sessionId: null,
  sessionState: null,
  transcript: '',
  replyText: '',
  replyAudioB64: null,
  replyAudioMime: null,
  language: 'hinglish',
  activeBooking: null,
  visibleCancelCode: null,
  options: [],
  errorMsg: '',
  micErrorMsg: '',
};

function reducer(state, action) {
  switch (action.type) {
    case 'RESET_ROOM':
      return { ...initialState };
    case 'START_LISTENING':
      return { ...state, uiState: 'LISTENING', errorMsg: '' };
    case 'STOP_TOO_SHORT':
      return {
        ...state,
        uiState: 'IDLE',
        errorMsg: 'Awaaz nahi aayi — tap, speak for at least 1 second, then tap Stop.',
      };
    case 'START_THINKING':
      return { ...state, uiState: 'THINKING', errorMsg: '' };
    case 'TURN_RESPONSE': {
      const r = action.payload;
      let nextUi = 'SPEAKING';
      if (r.needs_fallback_ui) nextUi = 'FALLBACK';
      else if (r.options && r.options.length > 0) nextUi = 'OPTIONS';
      return {
        ...state,
        uiState: nextUi,
        sessionId: r.session_id,
        sessionState: r.state,
        transcript: r.transcript || state.transcript,
        replyText: r.reply_text || '',
        replyAudioB64: r.reply_audio_b64 || null,
        replyAudioMime: r.reply_audio_mime || null,
        language: r.language || state.language,
        activeBooking: r.booking || null,
        visibleCancelCode: r.booking?.cancel_code || null,
        options: r.options || [],
        errorMsg: '',
      };
    }
    case 'AUDIO_ENDED':
      if (state.uiState === 'SPEAKING' && state.sessionState !== 'CONFIRMING') {
        return { ...state, uiState: 'IDLE' };
      }
      return state;
    case 'TOUCH_CONFIRMED':
      return {
        ...state,
        uiState: 'SPEAKING',
        sessionState: 'DONE',
        activeBooking: action.payload,
        visibleCancelCode: action.payload.cancel_code || null,
        replyText: `${action.payload.room_name} booked ${action.payload.start_local} – ${action.payload.end_local}.`,
        options: [],
        errorMsg: '',
      };
    case 'HIDE_CANCEL_CODE':
      return { ...state, visibleCancelCode: null };
    case 'MIC_ERROR':
      return { ...state, uiState: 'IDLE', micErrorMsg: action.message };
    case 'OPEN_FALLBACK':
      return { ...state, uiState: 'FALLBACK', errorMsg: '' };
    case 'CLOSE_FALLBACK':
      return { ...state, uiState: 'IDLE' };
    case 'SYNC_CHECKIN_STATE':
      if (action.awaiting && state.uiState === 'IDLE') {
        return { ...state, uiState: 'CHECKIN' };
      }
      if (!action.awaiting && state.uiState === 'CHECKIN') {
        return { ...state, uiState: 'IDLE' };
      }
      return state;
    case 'SET_ERROR':
      return { ...state, uiState: 'ERROR', errorMsg: action.message };
    case 'RESET_IDLE':
      return { ...state, uiState: 'IDLE', errorMsg: '' };
    default:
      return state;
  }
}

export default function Kiosk() {
  const { roomId } = useParams();
  const [state, dispatch] = useReducer(reducer, initialState);
  const { roomStatus, countdownSec, error: statusErr, refresh } = useRoomStatus(roomId, 5000);
  const audioPlayer = useAudioPlayer();

  const [rooms, setRooms] = useState([]);
  const [demoTimeScale, setDemoTimeScale] = useState(1);
  const [busyAction, setBusyAction] = useState(false);
  const [cancelTarget, setCancelTarget] = useState(null);
  const [cancelErr, setCancelErr] = useState('');
  const [textDrawerOpen, setTextDrawerOpen] = useState(false);
  const [quickText, setQuickText] = useState('');
  const wakeLockRef = useRef(null);

  // Reset conversation state when switching rooms via header dropdown
  useEffect(() => {
    dispatch({ type: 'RESET_ROOM' });
  }, [roomId]);

  // Fetch room list (for switcher) & health (for DEMO xN badge)
  useEffect(() => {
    fetchRooms()
      .then((d) => setRooms(d.rooms || []))
      .catch(() => {});
    fetchHealth()
      .then((h) => setDemoTimeScale(Number(h.demo_time_scale || 1)))
      .catch(() => {});
  }, []);

  // Screen wake lock (§13.4)
  useEffect(() => {
    let active = true;
    async function requestWake() {
      try {
        if (navigator.wakeLock?.request) {
          const lock = await navigator.wakeLock.request('screen');
          if (active) wakeLockRef.current = lock;
        }
      } catch {
        // Ignore if unsupported
      }
    }
    requestWake();
    return () => {
      active = false;
      wakeLockRef.current?.release?.().catch(() => {});
    };
  }, []);

  // Sync CHECKIN state from 5s room poll
  useEffect(() => {
    dispatch({
      type: 'SYNC_CHECKIN_STATE',
      awaiting: roomStatus?.status === 'AWAITING_CHECKIN',
    });
  }, [roomStatus?.status]);

  // Auto-hide 4-digit cancel_code after 20s for corridor privacy (§11.2)
  useEffect(() => {
    if (!state.visibleCancelCode) return;
    const t = setTimeout(() => dispatch({ type: 'HIDE_CANCEL_CODE' }), 20000);
    return () => clearTimeout(t);
  }, [state.visibleCancelCode]);

  const handleTurnResult = useCallback(
    (res) => {
      dispatch({ type: 'TURN_RESPONSE', payload: res });
      refresh();
      audioPlayer.play({
        text: res.reply_text,
        audioB64: res.reply_audio_b64,
        audioMime: res.reply_audio_mime,
        language: res.language,
        onEnd: () => dispatch({ type: 'AUDIO_ENDED' }),
      });
    },
    [audioPlayer, refresh]
  );

  const handleRecordingComplete = useCallback(
    async (blob, mimeType) => {
      dispatch({ type: 'START_THINKING' });
      try {
        const res = await sendAudioTurn({
          audioBlob: blob,
          mimeType,
          roomId,
          sessionId: state.sessionId,
        });
        handleTurnResult(res);
      } catch (err) {
        dispatch({ type: 'SET_ERROR', message: err.message || 'Voice request failed' });
      }
    },
    [handleTurnResult, roomId, state.sessionId]
  );

  const recorder = useRecorder({
    onComplete: handleRecordingComplete,
    onTooShort: () => dispatch({ type: 'STOP_TOO_SHORT' }),
    onMicError: (msg) => dispatch({ type: 'MIC_ERROR', message: msg }),
  });

  const handleTalkTap = () => {
    // Synchronous audio unlock inside first tap handler (§13.3-13.4)
    audioPlayer.unlock();
    if (recorder.isRecording) {
      recorder.stop();
    } else {
      dispatch({ type: 'START_LISTENING' });
      recorder.start();
    }
  };

  const handleReplay = () => {
    audioPlayer.unlock();
    audioPlayer.play({
      text: state.replyText,
      audioB64: state.replyAudioB64,
      audioMime: state.replyAudioMime,
      language: state.language,
    });
  };

  const handleOptionSelect = async (opt) => {
    audioPlayer.unlock();
    dispatch({ type: 'START_THINKING' });
    try {
      const res = await sendTextTurn({
        roomId,
        text: opt.label,
        sessionId: state.sessionId,
        chosenOption: opt.id,
        languageHint: state.language,
      });
      handleTurnResult(res);
    } catch (err) {
      dispatch({ type: 'SET_ERROR', message: err.message || 'Option selection failed' });
    }
  };

  const handleTouchConfirm = async (bookingId, personName) => {
    audioPlayer.unlock();
    dispatch({ type: 'START_THINKING' });
    try {
      const confirmed = await confirmBooking(bookingId, personName);
      dispatch({ type: 'TOUCH_CONFIRMED', payload: confirmed });
      refresh();
      audioPlayer.play({
        text: `${confirmed.room_name} booked. Cancel PIN ${confirmed.cancel_code}.`,
        language: state.language,
        onEnd: () => dispatch({ type: 'AUDIO_ENDED' }),
      });
    } catch (err) {
      if (err.status === 409 && err.data?.options) {
        dispatch({
          type: 'TURN_RESPONSE',
          payload: {
            session_id: state.sessionId,
            transcript: '',
            reply_text: 'Yeh slot abhi book ho gaya. Doosre options dekhein.',
            language: state.language,
            state: 'COLLECTING',
            options: err.data.options,
          },
        });
      } else {
        dispatch({ type: 'SET_ERROR', message: err.message || 'Could not confirm booking' });
      }
    }
  };

  const handleTouchDeny = async () => {
    if (!state.sessionId) {
      dispatch({ type: 'RESET_IDLE' });
      return;
    }
    dispatch({ type: 'START_THINKING' });
    try {
      const res = await sendTextTurn({
        roomId,
        text: 'nahi cancel karo',
        sessionId: state.sessionId,
        languageHint: state.language,
      });
      handleTurnResult(res);
    } catch {
      dispatch({ type: 'RESET_IDLE' });
    }
  };

  const handleFallbackSubmit = async ({ structuredText, displayLabel }) => {
    dispatch({ type: 'CLOSE_FALLBACK' });
    dispatch({ type: 'START_THINKING' });
    try {
      const res = await sendTextTurn({
        roomId,
        text: structuredText,
        sessionId: state.sessionId,
        languageHint: 'en',
      });
      handleTurnResult({ ...res, transcript: displayLabel });
    } catch (err) {
      dispatch({ type: 'SET_ERROR', message: err.message || 'Booking request failed' });
    }
  };

  const handleCheckIn = async (bookingId) => {
    setBusyAction(true);
    try {
      await checkInBooking(bookingId);
      await refresh();
      dispatch({ type: 'RESET_IDLE' });
    } catch (err) {
      dispatch({ type: 'SET_ERROR', message: err.message || 'Check-in failed' });
    } finally {
      setBusyAction(false);
    }
  };

  const handleEndEarly = async (bookingId) => {
    setBusyAction(true);
    try {
      await endBookingEarly(bookingId);
      await refresh();
      dispatch({ type: 'RESET_IDLE' });
    } catch (err) {
      dispatch({ type: 'SET_ERROR', message: err.message || 'Could not end meeting' });
    } finally {
      setBusyAction(false);
    }
  };

  const handleCancelSubmit = async (bookingId, pin) => {
    setBusyAction(true);
    setCancelErr('');
    try {
      await cancelBooking(bookingId, pin);
      setCancelTarget(null);
      await refresh();
    } catch (err) {
      setCancelErr(err.status === 403 ? 'Wrong 4-digit PIN. Try again.' : err.message);
    } finally {
      setBusyAction(false);
    }
  };

  const handleQuickTextSubmit = async (e) => {
    e.preventDefault();
    if (!quickText.trim()) return;
    audioPlayer.unlock();
    const text = quickText.trim();
    setQuickText('');
    dispatch({ type: 'START_THINKING' });
    try {
      const res = await sendTextTurn({
        roomId,
        text,
        sessionId: state.sessionId,
        languageHint: state.language,
      });
      handleTurnResult(res);
    } catch (err) {
      dispatch({ type: 'SET_ERROR', message: err.message || 'Turn failed' });
    }
  };

  const statusKind = roomStatus?.status || 'FREE';
  const ambientGlow =
    statusKind === 'AWAITING_CHECKIN'
      ? 'from-amber-500/20 via-amber-500/5 to-transparent'
      : statusKind === 'OCCUPIED' || statusKind === 'BOOKED'
      ? 'from-rose-600/20 via-rose-600/5 to-transparent'
      : 'from-emerald-500/20 via-emerald-500/5 to-transparent';

  const heroTitle =
    statusKind === 'AWAITING_CHECKIN'
      ? 'Check In Needed'
      : statusKind === 'OCCUPIED'
      ? 'In Use'
      : statusKind === 'BOOKED'
      ? 'Booked'
      : 'Available Now';

  const heroColor =
    statusKind === 'AWAITING_CHECKIN'
      ? 'text-amber-300'
      : statusKind === 'OCCUPIED' || statusKind === 'BOOKED'
      ? 'text-rose-400'
      : 'text-emerald-400';

  return (
    <div className="relative flex min-h-[100dvh] flex-col bg-[#060a12] text-slate-100 lg:h-[100dvh] lg:overflow-hidden">
      {/* Ambient hallway-readable status glow */}
      <div
        aria-hidden="true"
        className={`pointer-events-none fixed inset-x-0 top-0 h-[420px] bg-gradient-to-b transition-colors duration-500 ${ambientGlow}`}
      />

      <StatusBanner
        roomStatus={roomStatus}
        rooms={rooms}
        countdownSec={countdownSec}
        demoTimeScale={demoTimeScale}
      />

      {/* Responsive two-zone layout: Left 60% hero/voice, Right 40% timeline */}
      <main className="relative z-10 mx-auto grid w-full max-w-7xl flex-1 grid-cols-1 gap-5 p-4 pb-[calc(1.25rem+env(safe-area-inset-bottom))] sm:p-6 lg:grid-cols-12 lg:overflow-hidden">
        {/* Left 60% (7/12 cols) */}
        <div className="flex flex-col items-center justify-center gap-5 lg:col-span-7 lg:overflow-y-auto lg:pr-2">
          {/* Distance-readable hero status */}
          <div className="text-center select-none">
            <div className={`text-3xl font-black tracking-tight sm:text-5xl ${heroColor}`}>
              {heroTitle}
            </div>
            <p className="mt-1 text-sm font-medium text-slate-400">
              {statusKind === 'FREE' && roomStatus?.next_booking
                ? `Free until ${roomStatus.next_booking.start_local}`
                : statusKind === 'FREE'
                ? 'Walk up and speak to reserve instantly'
                : roomStatus?.current_booking
                ? `${roomStatus.current_booking.booker_name.split(' ')[0]} · ${roomStatus.current_booking.start_local} – ${roomStatus.current_booking.end_local}`
                : ''}
            </p>
          </div>

          {statusErr && (
            <div className="w-full rounded-2xl border border-rose-500/40 bg-rose-950/60 px-4 py-3 text-sm text-rose-200">
              {statusErr}
            </div>
          )}

          {/* Mic permission error banner with one-tap Open Touch Picker */}
          {state.micErrorMsg && (
            <div className="flex w-full flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-400/40 bg-amber-500/15 px-4 py-3">
              <span className="text-sm font-semibold text-amber-200">{state.micErrorMsg}</span>
              <button
                type="button"
                onClick={() => dispatch({ type: 'OPEN_FALLBACK' })}
                className="min-h-[48px] rounded-xl bg-amber-400 px-4 text-xs font-extrabold text-slate-950 hover:bg-amber-300 active:scale-95"
              >
                Open Touch Picker
              </button>
            </div>
          )}

          {/* Error toast */}
          {(state.uiState === 'ERROR' || state.errorMsg) && state.errorMsg && (
            <div className="flex w-full flex-wrap items-center justify-between gap-3 rounded-2xl border border-rose-500/50 bg-rose-950/60 px-4 py-3">
              <span className="text-sm font-medium text-rose-200">{state.errorMsg}</span>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => dispatch({ type: 'RESET_IDLE' })}
                  className="min-h-[48px] rounded-xl border border-white/15 bg-white/5 px-3.5 text-xs font-bold text-white hover:bg-white/10"
                >
                  Retry Voice
                </button>
                <button
                  type="button"
                  onClick={() => dispatch({ type: 'OPEN_FALLBACK' })}
                  className="min-h-[48px] rounded-xl bg-sky-500 px-3.5 text-xs font-extrabold text-slate-950 hover:bg-sky-400"
                >
                  Use Touch Picker
                </button>
              </div>
            </div>
          )}

          <CheckInPanel
            roomStatus={roomStatus}
            countdownSec={countdownSec}
            busyAction={busyAction}
            onCheckIn={handleCheckIn}
            onEndEarly={handleEndEarly}
          />

          <div className="py-1">
            <TalkButton
              uiState={state.uiState}
              roomStatusKind={statusKind}
              elapsedSec={recorder.elapsedSec}
              micDisabled={recorder.micDisabled}
              onTap={handleTalkTap}
              onReplay={state.replyText ? handleReplay : null}
            />
          </div>

          <TranscriptSubtitle
            transcript={state.transcript}
            replyText={state.replyText}
            sessionState={state.sessionState}
            activeBooking={state.activeBooking}
            visibleCancelCode={state.visibleCancelCode}
            autoplayBlocked={audioPlayer.autoplayBlocked}
            onReplay={handleReplay}
            onConfirmTouch={handleTouchConfirm}
            onDenyTouch={handleTouchDeny}
          />

          <OptionsPanel options={state.options} onSelect={handleOptionSelect} />
        </div>

        {/* Right 40% (5/12 cols): Today's Timeline */}
        <div className="lg:col-span-5 lg:h-full lg:overflow-hidden">
          <ScheduleList
            schedule={roomStatus?.today_schedule}
            onRequestCancel={(b) => {
              setCancelErr('');
              setCancelTarget(b);
            }}
            onOpenTouchPicker={() => dispatch({ type: 'OPEN_FALLBACK' })}
          />
        </div>
      </main>

      {/* Hidden Demo / Desktop Text Drawer (bottom-right keyboard toggle) */}
      <div className="fixed bottom-4 right-4 z-40 flex items-end gap-2">
        {textDrawerOpen && (
          <form
            onSubmit={handleQuickTextSubmit}
            className="flex items-center gap-2 rounded-2xl border border-white/15 bg-slate-900/95 p-2 shadow-2xl backdrop-blur-md"
          >
            <input
              type="text"
              autoFocus
              value={quickText}
              onChange={(e) => setQuickText(e.target.value)}
              placeholder='Type turn (e.g. "3 pm for 1 hour")'
              className="min-h-[48px] w-60 rounded-xl border border-white/10 bg-slate-950 px-3 text-sm text-white placeholder-slate-500 focus:border-sky-400 focus:outline-none sm:w-72"
            />
            <button
              type="submit"
              className="min-h-[48px] rounded-xl bg-sky-500 px-4 text-xs font-extrabold text-slate-950 hover:bg-sky-400 active:scale-95"
            >
              Send
            </button>
          </form>
        )}
        <button
          type="button"
          aria-label="Toggle text command drawer"
          title="Toggle text input (desktop demo)"
          onClick={() => setTextDrawerOpen((o) => !o)}
          className={`flex h-12 w-12 items-center justify-center rounded-2xl border shadow-xl transition active:scale-95 touch-manipulation ${
            textDrawerOpen
              ? 'border-sky-400/50 bg-sky-500/20 text-sky-300'
              : 'border-white/15 bg-slate-900/90 text-slate-400 hover:bg-slate-800 hover:text-white'
          }`}
        >
          <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M4 7a2 2 0 012-2h12a2 2 0 012 2v10a2 2 0 01-2 2H6a2 2 0 01-2-2V7z" />
            <path strokeLinecap="round" strokeLinejoin="round" d="M8 10h.01M12 10h.01M16 10h.01M8 14h8" />
          </svg>
        </button>
      </div>

      <TimePickerFallback
        isOpen={state.uiState === 'FALLBACK'}
        todaySchedule={roomStatus?.today_schedule}
        onClose={() => dispatch({ type: 'CLOSE_FALLBACK' })}
        onSubmit={handleFallbackSubmit}
      />

      <CancelModal
        booking={cancelTarget}
        errorMsg={cancelErr}
        busy={busyAction}
        onClose={() => setCancelTarget(null)}
        onSubmit={handleCancelSubmit}
      />
    </div>
  );
}
