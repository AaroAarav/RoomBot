import { useCallback, useEffect, useState } from 'react';
import { fetchRoomStatus } from '../api';

export function useRoomStatus(roomId, pollIntervalMs = 5000) {
  const [roomStatus, setRoomStatus] = useState(null);
  const [countdownSec, setCountdownSec] = useState(null);
  const [error, setError] = useState(null);

  const refresh = useCallback(async () => {
    if (!roomId) return;
    try {
      const data = await fetchRoomStatus(roomId);
      setRoomStatus(data);
      setCountdownSec(data.checkin_deadline_sec ?? null);
      setError(null);
    } catch (err) {
      setError(err.message || 'Unable to reach RoomBot server');
    }
  }, [roomId]);

  // 5-second status polling (§8.3)
  useEffect(() => {
    refresh();
    const id = setInterval(refresh, pollIntervalMs);
    return () => clearInterval(id);
  }, [refresh, pollIntervalMs]);

  // Server-driven countdown decremented locally every 1s (immune to tablet clock skew, §12 #15)
  useEffect(() => {
    if (countdownSec === null || countdownSec <= 0) return;
    const id = setInterval(() => {
      setCountdownSec((prev) => (prev !== null && prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(id);
  }, [countdownSec !== null && countdownSec > 0]);

  return { roomStatus, countdownSec, error, refresh };
}
