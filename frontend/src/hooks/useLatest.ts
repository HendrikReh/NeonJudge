import { useEffect, useMemo, useState } from 'react';
import { createLatest } from './latest';

/**
 * `run(request, apply)` for loading data into state without letting a slow, older response overwrite a
 * newer one. A new `scope` (e.g. the session id) starts a fresh guard, so a reload that a handler of the
 * previous scope still triggers is dropped too.
 */
export function useLatest(scope?: unknown) {
  // eslint-disable-next-line react-hooks/exhaustive-deps -- `scope` is the reason to start a new guard
  const guard = useMemo(() => createLatest(), [scope]);
  useEffect(() => {
    guard.open(); // StrictMode runs this effect, its cleanup and the effect again
    return guard.close;
  }, [guard]);
  return guard.run;
}

/** `value` once it has stayed unchanged for `delayMs`. */
export function useDebounced<T>(value: T, delayMs: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(value), delayMs);
    return () => window.clearTimeout(timer);
  }, [value, delayMs]);
  return settled;
}
