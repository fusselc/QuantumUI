import React, { useState } from 'react';
import { GitCompareArrows, Waves, CheckCircle2, AlertCircle } from 'lucide-react';

export interface ComparisonRunOption {
  id: string;
  label: string;
  experimentPrompt: string;
  runNumber: number;
  codeVersion: number;
  author: 'ai' | 'user';
  shots: number;
  seedSimulator?: number | null;
  isNoisy: boolean;
  noiseSummary: string;
  noiseInstructions: string[];
  transpiledDepth?: number;
  rawResult: Record<string, number>;
  completedAt: string;
}

interface ResultComparisonPanelProps {
  runs: ComparisonRunOption[];
}

function formatDelta(deltaPct: number): { text: string; toneClass: string } {
  const rounded = Math.round(deltaPct * 10) / 10;
  if (rounded > 0) {
    return { text: `+${rounded.toFixed(1)}% ↑`, toneClass: 'text-emerald-300' };
  }
  if (rounded < 0) {
    return { text: `${rounded.toFixed(1)}% ↓`, toneClass: 'text-amber-300' };
  }
  return { text: '0.0% =', toneClass: 'text-slate-400' };
}

function renderRunHeaderCard(title: string, run: ComparisonRunOption) {
  const totalShots = Object.values(run.rawResult).reduce((sum, count) => sum + count, 0) || run.shots;
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs flex flex-col gap-1.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold text-slate-200">{title}</span>
        <span
          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium border ${
            run.isNoisy
              ? 'bg-amber-950/60 text-amber-200 border-amber-700/70'
              : 'bg-emerald-950/50 text-emerald-300 border-emerald-800/70'
          }`}
        >
          {run.isNoisy ? (
            <Waves className="w-3 h-3" aria-hidden="true" />
          ) : (
            <CheckCircle2 className="w-3 h-3" aria-hidden="true" />
          )}
          {run.isNoisy ? 'Noisy Simulator' : 'Ideal Simulator'}
        </span>
      </div>
      <p className="text-slate-300 font-medium">
        Run #{run.runNumber} • Code v{run.codeVersion} ({run.author === 'user' ? 'Edited by You' : 'AI Draft'})
      </p>
      <p className="text-[11px] text-slate-400 line-clamp-1" title={run.experimentPrompt}>
        {run.experimentPrompt}
      </p>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-300 pt-1 border-t border-slate-800/80">
        <span>Shots: {totalShots}</span>
        <span>
          Transpiled depth: {run.transpiledDepth !== undefined ? run.transpiledDepth : 'N/A'}
        </span>
        {typeof run.seedSimulator === 'number' && <span>Seed: {run.seedSimulator}</span>}
      </div>
      <p className="text-[11px] text-slate-400">{run.noiseSummary}</p>
    </div>
  );
}

export const ResultComparisonPanel: React.FC<ResultComparisonPanelProps> = ({ runs }) => {
  const [selectedAId, setSelectedAId] = useState<string | null>(null);
  const [selectedBId, setSelectedBId] = useState<string | null>(null);

  if (runs.length < 2) {
    return (
      <section className="glass-panel p-4 flex flex-col gap-2" aria-label="Side-by-side result comparison">
        <div className="flex items-center gap-2">
          <GitCompareArrows className="w-4 h-4 text-cyan-400" aria-hidden="true" />
          <h3 className="text-sm font-semibold text-slate-200">Side-by-Side Result Comparison</h3>
        </div>
        <p className="text-xs text-slate-400 leading-relaxed">
          Complete at least two local simulator runs (for example, re-run after editing noise settings or shots, or run a second template) to compare bitstring histograms and deltas side by side.
        </p>
      </section>
    );
  }

  const defaultRunA = runs[runs.length - 2];
  const defaultRunB = runs[runs.length - 1];
  const runA = runs.find((item) => item.id === selectedAId) ?? defaultRunA;
  const runB = runs.find((item) => item.id === selectedBId) ?? defaultRunB;

  const totalA = Object.values(runA.rawResult).reduce((sum, count) => sum + count, 0);
  const totalB = Object.values(runB.rawResult).reduce((sum, count) => sum + count, 0);

  const statesA = Object.keys(runA.rawResult);
  const statesB = Object.keys(runB.rawResult);
  const allStates = Array.from(new Set([...statesA, ...statesB])).sort();

  const widthsA = new Set(statesA.map((s) => s.length));
  const widthsB = new Set(statesB.map((s) => s.length));
  const differentRegisterWidths =
    statesA.length > 0 &&
    statesB.length > 0 &&
    (widthsA.size !== widthsB.size || Array.from(widthsA).some((w) => !widthsB.has(w)));

  return (
    <section className="glass-panel p-4 flex flex-col gap-4" aria-label="Side-by-side result comparison">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
        <div className="flex items-center gap-2">
          <GitCompareArrows className="w-4 h-4 text-cyan-400" aria-hidden="true" />
          <h3 className="text-sm font-semibold text-slate-200">Side-by-Side Result Comparison</h3>
        </div>
        <span className="text-[11px] text-slate-400">{runs.length} local runs available</span>
      </div>

      {/* Run Selectors */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div className="flex flex-col gap-1">
          <label htmlFor="compare-run-a" className="text-xs font-semibold text-slate-300">
            Run A (Baseline)
          </label>
          <select
            id="compare-run-a"
            value={runA.id}
            onChange={(e) => setSelectedAId(e.target.value)}
            className="bg-slate-900 border border-slate-700 text-slate-200 text-xs rounded-lg px-2.5 py-2 focus:border-cyan-400 focus:outline-none focus:ring-2 focus:ring-cyan-400"
          >
            {runs.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="compare-run-b" className="text-xs font-semibold text-slate-300">
            Run B (Comparison)
          </label>
          <select
            id="compare-run-b"
            value={runB.id}
            onChange={(e) => setSelectedBId(e.target.value)}
            className="bg-slate-900 border border-slate-700 text-slate-200 text-xs rounded-lg px-2.5 py-2 focus:border-cyan-400 focus:outline-none focus:ring-2 focus:ring-cyan-400"
          >
            {runs.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Run A vs Run B Metadata Headers */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {renderRunHeaderCard('Run A (Baseline)', runA)}
        {renderRunHeaderCard('Run B (Comparison)', runB)}
      </div>

      {differentRegisterWidths && (
        <div
          role="note"
          className="rounded-lg border border-amber-700/70 bg-amber-950/30 px-3 py-2 text-xs text-amber-200 flex items-center gap-2"
        >
          <AlertCircle className="w-4 h-4 flex-shrink-0 text-amber-300" aria-hidden="true" />
          <span>Run A and Run B measured different numbers of classical bits; unmatched bitstrings show 0 counts.</span>
        </div>
      )}

      {/* Aligned Bitstring Comparison Table */}
      <div className="overflow-x-auto">
        <table className="w-full text-xs text-left text-slate-200 border border-slate-800 rounded-lg overflow-hidden">
          <caption className="text-left px-3 py-2 text-cyan-300 font-medium bg-slate-950">
            Side-by-side bitstring outcome comparison between Run A and Run B
          </caption>
          <thead className="bg-slate-900 text-slate-300">
            <tr>
              <th scope="col" className="px-3 py-2 font-semibold">Bitstring</th>
              <th scope="col" className="px-3 py-2 font-semibold">Run A Counts (%)</th>
              <th scope="col" className="px-3 py-2 font-semibold">Run B Counts (%)</th>
              <th scope="col" className="px-3 py-2 font-semibold">Delta (B − A)</th>
            </tr>
          </thead>
          <tbody>
            {allStates.map((state) => {
              const countA = runA.rawResult[state] ?? 0;
              const countB = runB.rawResult[state] ?? 0;
              const pctA = totalA > 0 ? (countA / totalA) * 100 : 0;
              const pctB = totalB > 0 ? (countB / totalB) * 100 : 0;
              const delta = formatDelta(pctB - pctA);

              return (
                <tr key={state} className="border-t border-slate-800 bg-slate-950/60">
                  <th scope="row" className="px-3 py-2 font-mono font-bold text-cyan-300">
                    |{state}⟩
                  </th>
                  <td className="px-3 py-2 font-mono text-slate-300">
                    {countA} ({pctA.toFixed(1)}%)
                  </td>
                  <td className="px-3 py-2 font-mono text-slate-300">
                    {countB} ({pctB.toFixed(1)}%)
                  </td>
                  <td className={`px-3 py-2 font-mono font-semibold ${delta.toneClass}`}>
                    {delta.text}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
};
