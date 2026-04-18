import { useEffect } from 'react';
import { useNavigate, useParams } from 'react-router';
import { useSession } from '@/api/queries/useSession';

export function useKeyboardShortcuts() {
  const { sessionId, branchId, tick } = useParams<{ sessionId?: string; branchId?: string; tick?: string }>();
  const navigate = useNavigate();
  const { data: session } = useSession(sessionId);

  useEffect(() => {
    if (!sessionId) return;
    const max = session?.total_ticks ?? 1000;
    const goto = (t: number) => {
      const clamped = Math.max(0, Math.min(max, t));
      const b = branchId ?? 'main';
      navigate(`/s/${sessionId}/b/${b}/t/${clamped}`, { replace: true });
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
      const t = Number(tick ?? 0);
      const step = e.shiftKey ? 10 : 1;
      if (e.key === 'ArrowLeft') { e.preventDefault(); goto(t - step); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); goto(t + step); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [sessionId, branchId, tick, session?.total_ticks, navigate]);
}
