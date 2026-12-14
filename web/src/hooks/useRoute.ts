import { useCallback, useEffect, useState } from 'react';

import { type Route, buildHash, parseHash } from '../utils/route';

export const useRoute = () => {
  const [route, setRoute] = useState<Route>(() =>
    parseHash(window.location.hash)
  );
  useEffect(() => {
    const on = () => setRoute(parseHash(window.location.hash));
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  const go = useCallback((next: Route) => {
    window.location.hash = buildHash(next).slice(1);
  }, []);
  return { route, go };
};
