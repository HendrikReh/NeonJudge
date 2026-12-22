import React from 'react';
import type { CodeDisagreement, ConfusionMatrix } from '../../types';
import { Section } from '../ui/primitives';
import { DisagreementList, StatTile, TnrTile, TprTile } from './stats';

/** TPR / TNR of the code checks against human labels. */
export const EvaluatorValidation: React.FC<{ matrix: ConfusionMatrix<CodeDisagreement> }> = ({ matrix }) => (
  <Section title="Do the code checks agree with you?" description="Compared with your pass and fail verdicts. What they miss is work for an LLM judge.">
    <div className="space-y-4">
      <dl className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <TprTile label="Failures caught (TPR)" m={matrix} />
        <TnrTile label="Passes confirmed (TNR)" m={matrix} />
        <StatTile label="Missed failures" value={matrix.fn} hint="You failed it, the checks passed it" />
        <StatTile label="False alarms" value={matrix.fp} hint="You passed it, a check failed it" />
      </dl>
      <DisagreementList matrix={matrix} evaluator="the code checks" />
    </div>
  </Section>
);
