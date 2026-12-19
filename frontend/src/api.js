const API_BASE = '/api';

async function handleJson(res) {
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.detail || `Request failed (${res.status})`);
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}

export async function fetchRooms() {
  const res = await fetch(`${API_BASE}/rooms`);
  return handleJson(res);
}

export async function fetchHealth() {
  const res = await fetch(`${API_BASE}/health`);
  return handleJson(res);
}

export async function fetchRoomStatus(roomId) {
  const res = await fetch(`${API_BASE}/rooms/${encodeURIComponent(roomId)}/status`);
  return handleJson(res);
}

export async function sendAudioTurn({ audioBlob, mimeType, roomId, sessionId }) {
  const form = new FormData();
  const ext = mimeType?.includes('mp4') ? 'mp4' : 'webm';
  form.append('audio', audioBlob, `turn.${ext}`);
  form.append('room_id', roomId);
  if (sessionId) form.append('session_id', sessionId);
  const res = await fetch(`${API_BASE}/turn`, { method: 'POST', body: form });
  return handleJson(res);
}

export async function sendTextTurn({ roomId, text, sessionId, chosenOption, languageHint }) {
  const res = await fetch(`${API_BASE}/turn/text`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      room_id: roomId,
      text,
      session_id: sessionId || null,
      chosen_option: chosenOption || null,
      language_hint: languageHint || null,
    }),
  });
  return handleJson(res);
}

export async function confirmBooking(bookingId, personName) {
  const res = await fetch(`${API_BASE}/bookings/${encodeURIComponent(bookingId)}/confirm`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(personName ? { person_name: personName } : {}),
  });
  return handleJson(res);
}

export async function checkInBooking(bookingId) {
  const res = await fetch(`${API_BASE}/bookings/${encodeURIComponent(bookingId)}/check-in`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({}),
  });
  return handleJson(res);
}

export async function endBookingEarly(bookingId) {
  const res = await fetch(`${API_BASE}/bookings/${encodeURIComponent(bookingId)}/end`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({}),
  });
  return handleJson(res);
}

export async function cancelBooking(bookingId, cancelCode) {
  const res = await fetch(`${API_BASE}/bookings/${encodeURIComponent(bookingId)}/cancel`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ cancel_code: cancelCode }),
  });
  return handleJson(res);
}

export function bookingIcsUrl(bookingId) {
  return `${API_BASE}/bookings/${encodeURIComponent(bookingId)}/ics`;
}
