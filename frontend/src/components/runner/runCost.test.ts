import { describe, expect, it } from 'vitest';
import { estimateCost } from './runCost';

const run = (model_provider: string, model_id: string, response_count: number, total_cost_usd: number) => ({
  model_provider,
  model_id,
  response_count,
  total_cost_usd,
});

describe('estimateCost', () => {
  it('treats local and mock models as free', () => {
    const models = [{ provider: 'omlx', model_id: 'a' }, { provider: 'mock', model_id: 'b' }];
    expect(estimateCost(models, 18, [])).toEqual({ paidRequests: 0, usd: 0, unknown: [] });
  });

  it('averages the cost per response over all earlier runs of the model', () => {
    const runs = [run('openai', 'gpt', 10, 0.1), run('openai', 'gpt', 30, 0.7), run('gemini', 'gpt', 10, 9)];
    const { usd, ...rest } = estimateCost([{ provider: 'openai', model_id: 'gpt' }], 20, runs);
    expect(usd).toBeCloseTo(0.4);
    expect(rest).toEqual({ paidRequests: 20, unknown: [] });
  });

  it('names paid models it has no price for instead of calling them free', () => {
    const runs = [run('openai', 'new', 0, 0), run('openai', 'new', 5, 0)];
    expect(estimateCost([{ provider: 'openai', model_id: 'new' }], 18, runs)).toEqual({ paidRequests: 18, usd: 0, unknown: ['new'] });
  });
});
