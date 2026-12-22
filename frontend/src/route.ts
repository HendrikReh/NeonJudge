import type { BenchmarkSummary, ReviewSessionSummary } from './types';

export const PAGES = ['positions', 'prompts', 'experiments', 'review', 'failure-modes', 'results'] as const;
export type Page = (typeof PAGES)[number];

/** What the address bar holds, so a reload, a bookmark and the Back button return to the same place. */
export interface Route {
  page: Page;
  /** Eval set (benchmark) id. */
  set?: number;
  /** Review session id. */
  session?: number;
  /** Position within the session, from 1. */
  pos?: number;
  /** Section of the Results page. */
  view?: string;
}

const positiveInt = (raw: string | null): number | undefined => {
  const n = Number(raw);
  return raw && Number.isInteger(n) && n > 0 ? n : undefined;
};

/** `#/review?set=5&session=21&pos=4`; null when the hash names no page. */
export function parseRoute(hash: string): Route | null {
  const [path, query = ''] = hash.replace(/^#\/?/, '').split('?');
  const page = PAGES.find(p => p === path);
  if (!page) return null;
  const params = new URLSearchParams(query);
  return {
    page,
    set: positiveInt(params.get('set')),
    session: positiveInt(params.get('session')),
    pos: positiveInt(params.get('pos')),
    view: params.get('view') ?? undefined,
  };
}

export function formatRoute({ page, ...rest }: Route): string {
  const params = new URLSearchParams();
  for (const key of ['set', 'session', 'pos', 'view'] as const) {
    if (rest[key] !== undefined) params.set(key, String(rest[key]));
  }
  const query = params.toString();
  return `#/${page}${query ? `?${query}` : ''}`;
}

/**
 * The eval set and session the pages work on. A session decides its eval set, so the two can never disagree;
 * without one in the route, the newest session of the eval set is used.
 */
export function resolveWorkspace(
  route: Pick<Route, 'set' | 'session'>,
  benchmarks: Array<Pick<BenchmarkSummary, 'id'>>,
  sessions: Array<Pick<ReviewSessionSummary, 'id' | 'benchmark_id'>>
): { benchmarkId: number | null; sessionId: number | null } {
  const chosen = sessions.find(s => s.id === route.session);
  if (chosen) return { benchmarkId: chosen.benchmark_id, sessionId: chosen.id };
  const benchmarkId = benchmarks.find(b => b.id === route.set)?.id ?? benchmarks[0]?.id ?? null;
  return { benchmarkId, sessionId: sessions.find(s => s.benchmark_id === benchmarkId)?.id ?? null };
}
