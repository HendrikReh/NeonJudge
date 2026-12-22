import type { ExperimentRunSummary } from '../../types';

/** The run still has background work to do. */
export const isActive = (run: ExperimentRunSummary): boolean => run.status === 'queued' || run.status === 'running';
