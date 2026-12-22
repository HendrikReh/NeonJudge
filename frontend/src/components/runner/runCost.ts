import type { ExperimentRunSummary } from '../../types';

/** Providers that run on this machine and cost nothing. */
export const isFreeProvider = (provider: string): boolean => provider === 'omlx' || provider === 'mock';

export interface CostEstimate {
  /** Requests that go to a paid API. */
  paidRequests: number;
  /** Expected cost of the paid models that earlier runs give a price for. */
  usd: number;
  /** Paid models without an earlier run to go by. */
  unknown: string[];
}

/** What a matrix will roughly cost, from what the same models cost per response in earlier runs. */
export function estimateCost(
  models: Array<{ provider: string; model_id: string }>,
  requestsPerModel: number,
  runs: Array<Pick<ExperimentRunSummary, 'model_provider' | 'model_id' | 'response_count' | 'total_cost_usd'>>
): CostEstimate {
  const estimate: CostEstimate = { paidRequests: 0, usd: 0, unknown: [] };
  for (const m of models) {
    if (isFreeProvider(m.provider)) continue;
    estimate.paidRequests += requestsPerModel;
    const earlier = runs.filter(r => r.model_provider === m.provider && r.model_id === m.model_id && r.total_cost_usd > 0);
    const responses = earlier.reduce((sum, r) => sum + r.response_count, 0);
    if (responses === 0) estimate.unknown.push(m.model_id);
    else estimate.usd += (requestsPerModel * earlier.reduce((sum, r) => sum + r.total_cost_usd, 0)) / responses;
  }
  return estimate;
}
