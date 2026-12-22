import React from 'react';
import { Button, Kbd, Modal } from '../ui/primitives';

const STEPS: Array<[string, string]> = [
  ['Positions', 'Import matches and add the positions worth testing to an eval set.'],
  ['Prompts', 'Optional. Save prompt versions to compare; without one, runs use the built-in wording.'],
  ['Experiments', 'Run models on the eval set. Code checks catch illegal moves and wrong pip counts automatically.'],
  ['Review', 'Grade each response pass or fail without seeing the model, and note what went wrong. This is open coding.'],
  ['Failure modes', 'Group your notes into named failure modes, each a blocker or tolerable. This is axial coding.'],
  ['Results', 'Compare configurations, see how well the code checks agree with you, and calibrate an LLM judge.'],
];

const SHORTCUTS: Array<[string[], string]> = [
  [['P'], 'Pass (again to clear)'],
  [['F'], 'Fail (again to clear)'],
  [['U'], 'Next ungraded response, in any position'],
  [['N', '→'], 'Next response'],
  [['←'], 'Previous response'],
  [['J'], 'Next position'],
  [['K'], 'Previous position'],
  [['E'], 'Write a note (Esc to leave it)'],
  [['B', 'A'], 'Board before / after the move'],
  [['V'], 'Show or hide the move arrows'],
  [['O'], 'Flip the board'],
  [['R'], 'Rank and reveal'],
  [['?'], 'This help'],
];

const TERMS: Array<[string, string]> = [
  ['Blocker pass-all', 'You graded it pass, every code check passed, and it has no blocker failure mode.'],
  ['Full pass-all', 'The same, with no failure mode of any kind.'],
  ['TPR', 'Of the responses you failed, the share the evaluator also failed. High means few missed errors.'],
  ['TNR', 'Of the responses you passed, the share the evaluator also passed. High means few false alarms.'],
  ['Train / dev / test', 'Judges learn from train, you tune on dev, and test stays untouched for the final check.'],
];

/** The workflow in six lines, the review shortcuts, the vocabulary, and the demo data. */
export const HelpDialog: React.FC<{ onClose: () => void; onLoadDemo: () => void; loadingDemo: boolean }> = ({ onClose, onLoadDemo, loadingDemo }) => (
  <Modal title="How NeonJudge works" onClose={onClose}>
    <ol className="space-y-1.5">
      {STEPS.map(([name, text], i) => (
        <li key={name} className="grid grid-cols-[1.25rem_7rem_1fr] gap-x-2">
          <span className="text-muted tabular-nums">{i + 1}</span>
          <span className="font-semibold">{name}</span>
          <span className="text-soft">{text}</span>
        </li>
      ))}
    </ol>
    <h3 className="text-sm font-semibold pt-3 border-t border-line">Shortcuts on the Review page</h3>
    <dl className="grid sm:grid-cols-2 gap-x-6 gap-y-1.5">
      {SHORTCUTS.map(([keys, text]) => (
        <div key={text} className="grid grid-cols-[4rem_1fr] gap-2">
          <dt className="flex items-start gap-1">
            {keys.map(k => (
              <Kbd key={k}>{k}</Kbd>
            ))}
          </dt>
          <dd className="text-soft">{text}</dd>
        </div>
      ))}
    </dl>
    <h3 className="text-sm font-semibold pt-3 border-t border-line">Terms</h3>
    <dl className="space-y-1.5">
      {TERMS.map(([term, text]) => (
        <div key={term} className="grid grid-cols-[8.5rem_1fr] gap-2">
          <dt className="font-semibold">{term}</dt>
          <dd className="text-soft">{text}</dd>
        </div>
      ))}
    </dl>
    <div className="pt-3 border-t border-line flex flex-wrap items-center justify-between gap-3">
      <span className="text-muted max-w-[46ch]">Want to try it first? The demo adds a small eval set with offline sample responses, ready to grade.</span>
      <Button variant="secondary" disabled={loadingDemo} onClick={onLoadDemo}>
        {loadingDemo ? 'Loading demo…' : 'Load demo workspace'}
      </Button>
    </div>
  </Modal>
);
