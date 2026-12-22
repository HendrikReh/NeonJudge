import { useEffect, useRef } from 'react';
import type { ResponseReviewData } from '../../types';

interface Handlers {
  activeReview: ResponseReviewData | null;
  queue: ResponseReviewData[];
  onVerdict: (rev: ResponseReviewData, verdict: 'pass' | 'fail') => void;
  onActivate: (reviewId: number) => void;
  onNextUngraded: () => void;
  onPositionStep: (delta: 1 | -1) => void;
  onBoardView: (view: 'before' | 'after') => void;
  onToggleArrows: () => void;
  onToggleHome: () => void;
  onOpenRank: () => void;
  onEscape: () => void;
  focusNote: (reviewId: number) => void;
}

/** True for a plain key press outside form fields; Cmd/Ctrl/Alt combinations (Cmd+F, Cmd+P) belong to the browser. */
export function isShortcutEvent(e: Pick<KeyboardEvent, 'target' | 'metaKey' | 'ctrlKey' | 'altKey'>): boolean {
  if (e.metaKey || e.ctrlKey || e.altKey) return false;
  const tag = (e.target as HTMLElement | null)?.tagName || '';
  return tag !== 'INPUT' && tag !== 'TEXTAREA' && tag !== 'SELECT';
}

/**
 * Keyboard-first grading flow (Hamel: P/F/N/E keep the reviewer in flow). HelpDialog lists the keys for the user.
 * P/F verdict · U next ungraded · N/→ next · ← previous · J/K position · E note · B/A board view · V arrows ·
 * O orientation · R rank · Esc close.
 */
export function useReviewShortcuts(handlers: Handlers) {
  // The listeners are attached once and read the handlers of the latest render, so none can be stale.
  const latest = useRef(handlers);
  useEffect(() => {
    latest.current = handlers;
  });
  const pendingFocusNoteId = useRef<number | null>(null);

  useEffect(() => {
    const step = (delta: number) => {
      const h = latest.current;
      if (!h.queue.length) return;
      const idx = h.queue.findIndex(r => r.review_id === h.activeReview?.review_id);
      h.onActivate(h.queue[(idx + delta + h.queue.length) % h.queue.length].review_id);
    };
    const onKey = (e: KeyboardEvent) => {
      // An open dialog covers the response, so a key press there must not grade it.
      if (!isShortcutEvent(e) || document.querySelector('dialog[open]')) return;
      const h = latest.current;
      const k = e.key.toLowerCase();
      if (k === 'p' || k === 'f') {
        // A held key repeats, which would switch the verdict on and off.
        if (h.activeReview && !e.repeat) h.onVerdict(h.activeReview, k === 'p' ? 'pass' : 'fail');
      } else if (k === 'u') h.onNextUngraded();
      else if (k === 'j') h.onPositionStep(1);
      else if (k === 'k') h.onPositionStep(-1);
      else if (k === 'b') h.onBoardView('before');
      else if (k === 'a') h.onBoardView('after');
      else if (k === 'v') h.onToggleArrows();
      else if (k === 'o') h.onToggleHome();
      else if (k === 'r') h.onOpenRank();
      else if (k === 'n' || e.key === 'ArrowRight') step(1);
      else if (e.key === 'ArrowLeft') step(-1);
      else if (k === 'e' && h.activeReview) {
        // Focus on keyup so the "e" itself is not typed into the journal.
        e.preventDefault();
        e.stopPropagation();
        pendingFocusNoteId.current = h.activeReview.review_id;
      } else if (e.key === 'Escape') h.onEscape();
    };
    const onKeyUp = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === 'e' && pendingFocusNoteId.current !== null) {
        const targetId = pendingFocusNoteId.current;
        pendingFocusNoteId.current = null;
        latest.current.focusNote(targetId);
      }
    };
    window.addEventListener('keydown', onKey);
    window.addEventListener('keyup', onKeyUp);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('keyup', onKeyUp);
    };
  }, []);
}
