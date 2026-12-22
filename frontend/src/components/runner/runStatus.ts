import type { ExperimentRunStatus, ExperimentRunSummary } from '../../types';
import type { Tone } from '../ui/primitives';

/** The run still has background work to do. */
export const isActive = (run: ExperimentRunSummary): boolean => run.status === 'queued' || run.status === 'running';

export const RUN_STATUS: Record<ExperimentRunStatus, { label: string; tone: Tone }> = {
  queued: { label: 'Queued', tone: 'neutral' },
  running: { label: 'Running', tone: 'accent' },
  completed: { label: 'Completed', tone: 'pass' },
  completed_with_errors: { label: 'Completed with errors', tone: 'warn' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
  interrupted: { label: 'Interrupted', tone: 'warn' },
  failed: { label: 'Failed', tone: 'fail' },
};

/** Statuses a run can be resumed from. */
export const RESUMABLE: ExperimentRunStatus[] = ['cancelled', 'interrupted', 'failed'];
