import React, { useCallback, useEffect, useState } from 'react';
import { api } from './api/client';
import { AppHeader } from './components/shell/AppHeader';
import { ContextBar } from './components/shell/ContextBar';
import { HelpDialog } from './components/shell/HelpDialog';
import { Button, Card, EmptyState, Notice } from './components/ui/primitives';
import { useNotify } from './components/ui/toast';
import { useRoute } from './hooks/useRoute';
import { AnalyticsDashboardPage } from './pages/AnalyticsDashboardPage';
import { AxialCodingPage } from './pages/AxialCodingPage';
import { ExperimentRunnerPage } from './pages/ExperimentRunnerPage';
import { ExpertReviewPage } from './pages/ExpertReviewPage';
import { ImportPickerPage } from './pages/ImportPickerPage';
import { PromptsPage } from './pages/PromptsPage';
import { resolveWorkspace, type Page, type Route } from './route';
import type { BenchmarkSummary, ReviewSessionSummary } from './types';
import { errorText } from './utils/errors';

const SESSION_PAGES: Page[] = ['review', 'results'];

export const App: React.FC = () => {
  const { route, navigate } = useRoute();
  const notify = useNotify();
  const [benchmarks, setBenchmarks] = useState<BenchmarkSummary[]>([]);
  const [sessions, setSessions] = useState<ReviewSessionSummary[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [showHelp, setShowHelp] = useState(false);
  const [loadingDemo, setLoadingDemo] = useState(false);

  const refresh = useCallback(async () => {
    const [bms, ses] = await Promise.all([api.listBenchmarks(), api.listSessions()]);
    setBenchmarks(bms);
    setSessions(ses);
  }, []);

  const load = useCallback(async () => {
    try {
      await refresh();
      setLoadError('');
      setLoaded(true);
    } catch (err) {
      setLoadError(errorText(err));
    }
  }, [refresh]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement | null)?.closest?.('input, textarea, select');
      if (e.key === '?' && !typing && !document.querySelector('dialog[open]')) setShowHelp(true);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const { benchmarkId, sessionId } = resolveWorkspace(route ?? {}, benchmarks, sessions);
  // Without a page in the address: straight to grading when there is something to grade.
  const page: Page = route?.page ?? (sessions.length > 0 ? 'review' : 'positions');
  const linkTo = (to: Page): Route => ({
    page: to,
    set: benchmarkId ?? undefined,
    session: sessionId ?? undefined,
    pos: route?.pos,
    view: route?.view,
  });
  const selectBenchmark = (id: number) => navigate({ page, set: id, view: route?.view });
  const selectSession = (id: number) => navigate({ page, session: id, view: route?.view });

  const handleLoadDemo = async () => {
    setLoadingDemo(true);
    try {
      const res = await api.seedDemo();
      await refresh();
      setShowHelp(false);
      navigate({ page: 'review', session: res.session_id });
    } catch (err) {
      notify.error(err, 'Could not load the demo');
    } finally {
      setLoadingDemo(false);
    }
  };

  const demoButton = (
    <Button variant="secondary" disabled={loadingDemo} onClick={handleLoadDemo}>
      {loadingDemo ? 'Loading demo…' : 'Load demo workspace'}
    </Button>
  );
  const goTo = (to: Page, label: string) => <Button onClick={() => navigate(linkTo(to))}>{label}</Button>;

  const renderPage = () => {
    if (page === 'positions') {
      return (
        <ImportPickerPage
          benchmarks={benchmarks}
          activeBenchmarkId={benchmarkId}
          onSelectBenchmark={selectBenchmark}
          onRefreshBenchmarks={refresh}
          demoButton={demoButton}
        />
      );
    }
    if (page === 'prompts') return <PromptsPage />;
    if (benchmarkId === null) {
      return (
        <Card>
          <EmptyState title="Start with an eval set" action={<>{goTo('positions', 'Add positions')}{demoButton}</>}>
            An eval set is the list of positions every model is tested on. Build one from your own matches, or load the demo to look around.
          </EmptyState>
        </Card>
      );
    }
    if (page === 'experiments') {
      return (
        <ExperimentRunnerPage
          key={benchmarkId}
          benchmarkId={benchmarkId}
          itemCount={benchmarks.find(b => b.id === benchmarkId)?.item_count ?? 0}
          onSessionCreated={async sid => {
            await refresh();
            navigate({ page: 'review', session: sid });
          }}
        />
      );
    }
    if (page === 'failure-modes') return <AxialCodingPage key={benchmarkId} benchmarkId={benchmarkId} sessions={sessions} />;
    if (sessionId === null) {
      return (
        <Card>
          <EmptyState title="No review session for this eval set yet" action={<>{goTo('experiments', 'Go to Experiments')}{demoButton}</>}>
            Run at least one model on Experiments, then start a review session from the finished runs.
          </EmptyState>
        </Card>
      );
    }
    if (page === 'review') {
      return (
        <ExpertReviewPage
          key={sessionId}
          sessionId={sessionId}
          position={route?.pos ?? null}
          onPosition={pos => navigate({ page: 'review', set: benchmarkId, session: sessionId, pos, view: route?.view }, { replace: true })}
          onOpenPage={to => navigate(linkTo(to))}
          onLabeledChange={(sid, labeled) =>
            setSessions(prev => prev.map(s => (s.id === sid ? { ...s, labeled_traces: labeled } : s)))
          }
          onFinalized={refresh}
        />
      );
    }
    return (
      <AnalyticsDashboardPage
        key={sessionId}
        sessionId={sessionId}
        view={route?.view}
        onView={view => navigate({ ...linkTo('results'), view }, { replace: true })}
        onOpenReview={() => navigate(linkTo('review'))}
      />
    );
  };

  return (
    <div className="min-h-screen bg-canvas text-ink flex flex-col text-xs">
      <AppHeader page={page} linkTo={linkTo} onHelp={() => setShowHelp(true)} />
      <main className="flex-1 max-w-[1560px] w-full mx-auto px-4 py-4 space-y-4">
        {loadError && (
          <Notice
            tone="fail"
            title="NeonJudge can't reach its backend"
            action={<Button variant="secondary" onClick={load}>Try again</Button>}
          >
            Check that the API server is running (by default on port 8001). Details: {loadError || 'no response'}
          </Notice>
        )}
        {loaded ? (
          <>
            {page !== 'prompts' && benchmarks.length > 0 && (
              <ContextBar
                benchmarks={benchmarks}
                benchmarkId={benchmarkId}
                onBenchmark={selectBenchmark}
                sessions={SESSION_PAGES.includes(page) ? sessions : undefined}
                sessionId={sessionId}
                onSession={selectSession}
              />
            )}
            {renderPage()}
          </>
        ) : (
          !loadError && <p className="py-10 text-center text-muted">Loading…</p>
        )}
      </main>
      {showHelp && <HelpDialog onClose={() => setShowHelp(false)} onLoadDemo={handleLoadDemo} loadingDemo={loadingDemo} />}
    </div>
  );
};
