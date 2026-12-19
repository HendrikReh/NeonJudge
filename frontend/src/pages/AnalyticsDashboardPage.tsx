import React, { useEffect, useState } from 'react';
import { api } from '../api/client';

interface Props {
  sessionId: number | null;
}

export const AnalyticsDashboardPage: React.FC<Props> = ({ sessionId }) => {
  const [data, setData] = useState<any>(null);
  const [splitTab, setSplitTab] = useState<'all' | 'train' | 'dev' | 'test'>('all');

  useEffect(() => {
    if (!sessionId) return;
    api.getSessionAnalytics(sessionId).then(setData).catch(() => {});
  }, [sessionId]);

  if (!sessionId || !data) {
    return (
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-10 text-center text-xs text-slate-400">
        Select or seed a review session to view Pass-All metrics, Failure Mode Pareto, and TPR/TNR validation.
      </div>
    );
  }

  const val = data.evaluator_validation[splitTab];

  return (
    <div className="space-y-4 text-xs">
      {/* Header + Hamel Narrative / Portable Exports */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">5. Pass-All Analytics, TPR / TNR Validation &amp; Narrative Export</h2>
          <p className="text-slate-400">
            Session: <span className="text-slate-200 font-medium">{data.session_name}</span> · Labeled {data.labeled_traces}/{data.total_traces} traces · Non-Model Issues: {data.non_model_issue_count}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a href={`/api/export/session/${sessionId}/narrative.md`} download={`error_analysis_report_${sessionId}.md`} className="px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white font-medium">
            Export Narrative Report (.md)
          </a>
          <a href={`/api/export/session/${sessionId}/json`} download={`eval_bundle_${sessionId}.json`} className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700">
            JSON Bundle
          </a>
          <a href={`/api/export/session/${sessionId}/csv`} download={`eval_traces_${sessionId}.csv`} className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700">
            CSV Traces
          </a>
        </div>
      </div>

      {/* 1. Pass-All Leaderboard */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
        <div className="px-4 py-2.5 border-b border-slate-800 flex justify-between items-center">
          <h3 className="text-sm font-semibold">Pass-All Leaderboard (Binary Outcomes — No Likert Composites)</h3>
          <span className="text-slate-400">Blocker Pass-All = Human PASS + All Code Evals PASS + 0 Blocker Failure Modes</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="bg-slate-950/70 border-b border-slate-800 text-slate-400">
                <th className="py-2 px-3">Model / Provider</th>
                <th className="py-2 px-2">Prompt / Rep</th>
                <th className="py-2 px-2 text-right">Human Pass %</th>
                <th className="py-2 px-2 text-right">Blocker Pass-All %</th>
                <th className="py-2 px-2 text-right">Full Pass-All %</th>
                <th className="py-2 px-2 text-right">Code Evals %</th>
                <th className="py-2 px-2 text-right">Concepts Hit %</th>
                <th className="py-2 px-3 text-right">Speed / Cost per 100</th>
              </tr>
            </thead>
            <tbody>
              {data.leaderboard.map((row: any, i: number) => (
                <tr key={i} className="border-b border-slate-800/70">
                  <td className="py-2.5 px-3">
                    <div className="font-mono font-semibold text-slate-100">{row.model_id}</div>
                    <div className="text-slate-400">{row.provider} · {row.labeled}/{row.total} labeled</div>
                  </td>
                  <td className="py-2.5 px-2 font-mono text-slate-300">
                    <div>{row.prompt_mode}</div>
                    <div className="text-slate-500">{row.board_rep}</div>
                  </td>
                  <td className="py-2.5 px-2 text-right font-mono">{row.human_pass_rate}%</td>
                  <td className="py-2.5 px-2 text-right font-mono font-bold text-emerald-400">{row.blocker_pass_all_rate}%</td>
                  <td className="py-2.5 px-2 text-right font-mono">{row.full_pass_all_rate}%</td>
                  <td className="py-2.5 px-2 text-right font-mono">{row.code_eval_pass_rate}%</td>
                  <td className="py-2.5 px-2 text-right font-mono">{row.concepts_hit_pct}%</td>
                  <td className="py-2.5 px-3 text-right font-mono text-slate-300">
                    {row.avg_tps} tok/s
                    <div className="text-slate-500">${row.cost_per_100_usd.toFixed(2)} / 100</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* 2. Failure Mode Pareto & Code-Eval Drilldown */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-6 bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2.5">
          <h3 className="text-sm font-semibold">Emergent Failure Mode Pareto (Axial Coding Counts)</h3>
          {data.failure_pareto.length === 0 ? (
            <div className="text-slate-500">No failure modes defined yet.</div>
          ) : (
            data.failure_pareto.map((fm: any) => (
              <div key={fm.id} className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 flex items-center justify-between gap-2">
                <div>
                  <span className="font-semibold">{fm.name}</span>
                  <span className={`ml-2 px-1.5 py-0.5 rounded font-mono ${fm.severity === 'blocker' ? 'bg-rose-950 text-rose-300' : 'bg-amber-950 text-amber-300'}`}>
                    {fm.severity}
                  </span>
                </div>
                <span className="font-mono font-bold text-sm">{fm.count}</span>
              </div>
            ))
          )}
        </div>

        <div className="lg:col-span-6 bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2.5">
          <h3 className="text-sm font-semibold">Deterministic Code-Based Checks Drilldown</h3>
          {data.code_check_breakdown.map((chk: any) => (
            <div key={chk.id} className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 flex items-center justify-between gap-2">
              <div>
                <div className="font-mono font-semibold text-slate-200">{chk.id}</div>
                <div className="text-slate-400">{chk.name}</div>
              </div>
              <div className="text-right font-mono">
                <span className={chk.pass_rate === 100 ? 'text-emerald-400 font-bold' : 'text-rose-400 font-bold'}>
                  {chk.pass_rate}%
                </span>
                <div className="text-slate-500">{chk.passed}/{chk.total}</div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 3. Hamel Evaluator Validation: TPR / TNR by Train/Dev/Test Split */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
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
                onClick={() => setSplitTab(sp)}
                className={`px-2.5 py-1 rounded-md font-mono uppercase ${
                  splitTab === sp ? 'bg-sky-600 text-white' : 'text-slate-400'
                }`}
              >
                {sp}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
            <div className="text-slate-400">TPR (Failure Recall)</div>
            <div className="text-lg font-mono font-bold text-sky-400">{val.tpr !== null ? `${val.tpr}%` : 'N/A'}</div>
            <div className="text-slate-500 font-mono">TP={val.tp} / FN={val.fn}</div>
          </div>
          <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
            <div className="text-slate-400">TNR (Pass Specificity)</div>
            <div className="text-lg font-mono font-bold text-emerald-400">{val.tnr !== null ? `${val.tnr}%` : 'N/A'}</div>
            <div className="text-slate-500 font-mono">TN={val.tn} / FP={val.fp}</div>
          </div>
          <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
            <div className="text-slate-400">False Negatives (Missed by Code)</div>
            <div className="text-lg font-mono font-bold text-amber-400">{val.fn}</div>
            <div className="text-slate-500">Candidates for LLM-as-Judge</div>
          </div>
          <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
            <div className="text-slate-400">False Positives (False Alarms)</div>
            <div className="text-lg font-mono font-bold text-rose-400">{val.fp}</div>
            <div className="text-slate-500">Tighten code-check rules</div>
          </div>
        </div>

        {val.disagreements.length > 0 && (
          <div className="space-y-1.5 pt-2 border-t border-slate-800">
            <div className="font-semibold text-slate-300">Disagreement Traces ({val.disagreements.length})</div>
            {val.disagreements.map((d: any, idx: number) => (
              <div key={idx} className="p-2 rounded bg-slate-950 border border-slate-800 flex flex-wrap justify-between gap-2">
                <span>
                  <span className={`px-1.5 py-0.5 rounded font-mono font-bold mr-2 ${d.type === 'FN' ? 'bg-amber-950 text-amber-300' : 'bg-rose-950 text-rose-300'}`}>
                    {d.type}
                  </span>
                  <span className="font-mono">{d.model_id}</span> [{d.dataset_split}] — {d.open_coding_note || '(No note)'}
                </span>
                <span className="font-mono text-slate-400">Human: {d.human_verdict} | Code: {d.code_eval_passed ? 'PASS' : 'FAIL'}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* 4. Board Representation & Prompt Mode Ablations */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2">
          <h3 className="text-sm font-semibold">Board Representation Ablation</h3>
          {data.representation_ablation.map((r: any) => (
            <div key={r.board_rep} className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 flex justify-between font-mono">
              <span>{r.board_rep}</span>
              <span>Blocker Pass-All: <strong className="text-emerald-400">{r.blocker_pass_all_rate}%</strong> · Code: {r.code_eval_pass_rate}%</span>
            </div>
          ))}
        </div>
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2">
          <h3 className="text-sm font-semibold">Prompt Mode Ablation (Position-Only vs. Engine-Grounded)</h3>
          {data.prompt_mode_ablation.map((p: any) => (
            <div key={p.prompt_mode} className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 flex justify-between font-mono">
              <span>{p.prompt_mode}</span>
              <span>Blocker Pass-All: <strong className="text-emerald-400">{p.blocker_pass_all_rate}%</strong> · Human: {p.human_pass_rate}%</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
