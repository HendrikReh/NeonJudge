import React from 'react';
import { formatRoute, type Page, type Route } from '../../route';
import { Button, cx } from '../ui/primitives';

const STEPS: Array<{ page: Page; label: string; title: string }> = [
  { page: 'positions', label: 'Positions', title: 'Import matches and pick the positions to test' },
  { page: 'prompts', label: 'Prompts', title: 'Write and version the prompts' },
  { page: 'experiments', label: 'Experiments', title: 'Run models on an eval set' },
  { page: 'review', label: 'Review', title: 'Grade responses blind (open coding)' },
  { page: 'failure-modes', label: 'Failure modes', title: 'Group what went wrong (axial coding)' },
  { page: 'results', label: 'Results', title: 'Pass rates, evaluator checks and LLM judges' },
];

/** Brand, the six steps of the workflow in order, and help. */
export const AppHeader: React.FC<{ page: Page; linkTo: (page: Page) => Route; onHelp: () => void }> = ({ page, linkTo, onHelp }) => (
  <header className="sticky top-0 z-40 bg-panel border-b border-line">
    <div className="max-w-[1560px] mx-auto px-4 h-14 flex items-center gap-4">
      <a href={formatRoute(linkTo('review'))} className="flex items-center gap-2.5 shrink-0" aria-label="NeonJudge, go to Review">
        <img src="/neonjudge-logo.svg" alt="" className="w-8 h-8 rounded-lg" />
        <span className="hidden xl:block text-sm font-semibold">NeonJudge</span>
      </a>
      <nav aria-label="Workflow" className="flex-1 min-w-0 overflow-x-auto [scrollbar-width:none] h-full">
        <ol className="flex h-full">
          {STEPS.map((s, i) => {
            const on = s.page === page;
            return (
              <li key={s.page} className="h-full">
                <a
                  href={formatRoute(linkTo(s.page))}
                  title={s.title}
                  aria-current={on ? 'page' : undefined}
                  className={cx(
                    'h-full px-3 flex items-center gap-1.5 text-sm font-medium whitespace-nowrap border-b-2 -outline-offset-2',
                    on ? 'border-accent-ink text-ink' : 'border-transparent text-muted hover:text-ink'
                  )}
                >
                  <span className={cx('tabular-nums', on ? 'text-accent-ink' : 'text-muted')}>{i + 1}</span>
                  {s.label}
                </a>
              </li>
            );
          })}
        </ol>
      </nav>
      <Button variant="ghost" onClick={onHelp} title="How it works and keyboard shortcuts (?)">
        Help
      </Button>
    </div>
  </header>
);
