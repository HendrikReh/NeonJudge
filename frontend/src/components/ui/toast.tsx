import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { errorText } from '../../utils/errors';
import { RemoveButton, cx } from './primitives';

type ToastTone = 'success' | 'warn' | 'error';
interface Toast {
  id: number;
  tone: ToastTone;
  text: string;
}

interface Notify {
  (text: string, tone?: ToastTone): void;
  /** Show a caught error. */
  error: (err: unknown, prefix?: string) => void;
}

const VISIBLE_MS = 4000;
const TONE: Record<ToastTone, string> = {
  success: 'border-line-strong bg-raised text-ink',
  warn: 'border-warn bg-warn-tint text-warn-ink',
  error: 'border-fail bg-fail-tint text-fail-ink',
};

const noop = Object.assign(() => {}, { error: () => {} });
const ToastContext = createContext<Notify>(noop);

/** `notify("Saved")` from any component. Warnings and errors stay until the user dismisses them. */
export const useNotify = () => useContext(ToastContext);

export const ToastProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const nextId = useRef(1);
  const box = useRef<HTMLDivElement>(null);

  const dismiss = useCallback((id: number) => setToasts(prev => prev.filter(t => t.id !== id)), []);

  const notify = useMemo<Notify>(() => {
    const push = (text: string, tone: ToastTone = 'success') => {
      const id = nextId.current++;
      setToasts(prev => [...prev.filter(t => t.text !== text), { id, tone, text }].slice(-4));
      if (tone === 'success') window.setTimeout(() => dismiss(id), VISIBLE_MS);
    };
    return Object.assign(push, {
      error: (err: unknown, prefix?: string) => push(prefix ? `${prefix}: ${errorText(err)}` : errorText(err), 'error'),
    });
  }, [dismiss]);

  // A popover is drawn in the top layer; opening it again lifts new messages above a dialog opened in between.
  useEffect(() => {
    const el = box.current;
    if (!el?.showPopover) return;
    if (el.matches(':popover-open')) el.hidePopover();
    if (toasts.length) el.showPopover();
  }, [toasts]);

  return (
    <ToastContext.Provider value={notify}>
      {children}
      {/* Bottom left: the verdict bar and the save buttons are at the bottom right. */}
      <div
        ref={box}
        popover="manual"
        role="status"
        aria-live="polite"
        className="fixed inset-auto bottom-4 left-4 m-0 p-0 bg-transparent border-0 overflow-visible w-[min(26rem,calc(100vw-2rem))] text-xs"
      >
        <div className="space-y-2">
          {toasts.map(t => (
            <div key={t.id} className={cx('flex items-start justify-between gap-2 pl-3.5 pr-2 py-2 rounded-lg border shadow-xl', TONE[t.tone])}>
              <span className="min-w-0 break-words py-0.5">{t.text}</span>
              <RemoveButton label="Dismiss message" onClick={() => dismiss(t.id)} />
            </div>
          ))}
        </div>
      </div>
    </ToastContext.Provider>
  );
};
