import { describe, expect, it } from 'vitest';
import { formatRoute, parseRoute, resolveWorkspace, type Route } from './route';

describe('parseRoute / formatRoute', () => {
  it.each<Route>([
    { page: 'positions' },
    { page: 'review', set: 5, session: 21, pos: 4 },
    { page: 'results', session: 6, view: 'judges' },
  ])('round-trips %o', route => {
    expect(parseRoute(formatRoute(route))).toEqual({ set: undefined, session: undefined, pos: undefined, view: undefined, ...route });
  });

  it('rejects unknown pages', () => {
    expect(parseRoute('')).toBeNull();
    expect(parseRoute('#/nope?session=1')).toBeNull();
  });

  it('drops ids that are not positive whole numbers', () => {
    expect(parseRoute('#/review?session=abc&pos=-1&set=1.5')).toMatchObject({ page: 'review', session: undefined, pos: undefined, set: undefined });
  });
});

describe('resolveWorkspace', () => {
  const benchmarks = [{ id: 5 }, { id: 2 }, { id: 1 }];
  const sessions = [
    { id: 21, benchmark_id: 5 },
    { id: 20, benchmark_id: 5 },
    { id: 4, benchmark_id: 2 },
  ];

  it('takes the eval set from the session, even when the route names another one', () => {
    expect(resolveWorkspace({ session: 4, set: 5 }, benchmarks, sessions)).toEqual({ benchmarkId: 2, sessionId: 4 });
  });

  it('falls back to the first eval set and its newest session', () => {
    expect(resolveWorkspace({}, benchmarks, sessions)).toEqual({ benchmarkId: 5, sessionId: 21 });
    expect(resolveWorkspace({ session: 99 }, benchmarks, sessions)).toEqual({ benchmarkId: 5, sessionId: 21 });
  });

  it('never borrows a session of another eval set', () => {
    expect(resolveWorkspace({ set: 1 }, benchmarks, sessions)).toEqual({ benchmarkId: 1, sessionId: null });
  });

  it('works without any data', () => {
    expect(resolveWorkspace({ set: 1 }, [], [])).toEqual({ benchmarkId: null, sessionId: null });
  });
});
