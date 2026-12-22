import { useCallback, useEffect, useState } from 'react';
import { formatRoute, parseRoute, type Route } from '../route';

/** The current route (null: the address names no page) and a way to change it. */
export function useRoute() {
  const [route, setRoute] = useState(() => parseRoute(window.location.hash));

  useEffect(() => {
    const sync = () => setRoute(parseRoute(window.location.hash));
    window.addEventListener('hashchange', sync);
    window.addEventListener('popstate', sync);
    return () => {
      window.removeEventListener('hashchange', sync);
      window.removeEventListener('popstate', sync);
    };
  }, []);

  /** `replace` leaves no history entry, for small steps such as the next position. */
  const navigate = useCallback((next: Route, { replace = false } = {}) => {
    const url = formatRoute(next);
    if (replace) window.history.replaceState(null, '', url);
    else if (url !== window.location.hash) window.history.pushState(null, '', url);
    setRoute(next);
  }, []);

  return { route, navigate };
}
