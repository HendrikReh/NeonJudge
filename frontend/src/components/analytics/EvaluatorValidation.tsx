import React from 'react';
import type { CodeDisagreement, ConfusionMatrix, SplitKey } from '../../types';
import { CARD, cx } from '../ui/primitives';
import { DisagreementList, StatTile, TnrTile, TprTile } from './stats';

/** TPR / TNR of the code checks against human labels, with the split selector the judge section follows. */
export const EvaluatorValidation: React.FC<{
  matrix: ConfusionMatrix<CodeDisagreement>;
  split: SplitKey;
  onSplit: (split: SplitKey) => void;
}> = ({ matrix, split, onSplit }) => (
  <div className={cx(CARD, 'p-4 space-y-3')}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div>
        <h3 className="text-sm font-semibold">Automated Evaluator Validation — TPR &amp; TNR vs. Human Labels</h3>
        <p className="text-slate-400">
          Positive = Error present (Human FAIL). High <strong className="text-slate-200">TPR</strong> catches failures; high <strong className="text-slate-200">TNR</strong> avoids false alarms.
        </p>
      </div>
      <div className="inline-flex rounded-lg border border-slate-700 bg-slate-950 p-0.5">
        {(['all', 'train', 'dev', 'test'] as const).map(sp => (
          <button
            key={sp}
            onClick={() => onSplit(sp)}
            className={`px-2.5 py-1 rounded-md font-mono uppercase ${
              split === sp ? 'bg-sky-600 text-white' : 'text-slate-400'
            }`}
          >
            {sp}
          </button>
        ))}
      </div>
    </div>

    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
      <TprTile label="TPR (Failure Recall)" m={matrix} valueClass="text-sky-400" />
      <TnrTile label="TNR (Pass Specificity)" m={matrix} valueClass="text-emerald-400" />
      <StatTile label="False Negatives (Missed by Code)" value={matrix.fn} valueClass="text-amber-400" hint="Candidates for LLM-as-Judge" />
      <StatTile label="False Positives (False Alarms)" value={matrix.fp} valueClass="text-rose-400" hint="Tighten code-check rules" />
    </div>

    <DisagreementList
      title="Disagreement Traces"
      rows={matrix.disagreements}
      note={d => ` — ${d.open_coding_note || '(No note)'}`}
      verdicts={d => `Human: ${d.human_verdict} | Code: ${d.code_eval_passed ? 'PASS' : 'FAIL'}`}
    />
  </div>
);
