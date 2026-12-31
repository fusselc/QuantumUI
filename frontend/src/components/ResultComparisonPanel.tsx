import React, { useState } from 'react';
import { GitCompareArrows, Waves, CheckCircle2, AlertCircle } from 'lucide-react';
import { ScrollRegion } from './ScrollRegion';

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

function formatDelta(deltaPct: number): { text: string; toneClassName: string } {
  const rounded = Math.round(deltaPct * 10) / 10;
  if (rounded > 0) {
    return { text: `+${rounded.toFixed(1)}% ↑`, toneClassName: 'text-success' };
  }
  if (rounded < 0) {
    return { text: `${rounded.toFixed(1)}% ↓`, toneClassName: 'text-warning' };
  }
  return { text: '0.0% =', toneClassName: 'text-muted' };
}

function renderRunHeaderCard(title: string, run: ComparisonRunOption) {
  const totalShots = Object.values(run.rawResult).reduce((sum, count) => sum + count, 0) || run.shots;
  return (
    <div className="well well-stack">
      <div className="row row-spread">
        <span className="text-strong">{title}</span>
        <span
          className={`badge ${
            run.isNoisy
              ? 'badge-warning'
              : 'badge-success'
          }`}
        >
          {run.isNoisy ? (
            <Waves className="icon icon-small" aria-hidden="true" />
          ) : (
            <CheckCircle2 className="icon icon-small" aria-hidden="true" />
          )}
          {run.isNoisy ? 'Noisy Simulator' : 'Ideal Simulator'}
        </span>
      </div>
      <p>
        Run #{run.runNumber} • Code v{run.codeVersion} ({run.author === 'user' ? 'Edited by You' : 'AI Draft'})
      </p>
      <p className="text-small text-muted" title={run.experimentPrompt}>
        {run.experimentPrompt}
      </p>
      <div className="row text-small">
        <span>Shots: {totalShots}</span>
        <span>
          Transpiled depth: {run.transpiledDepth !== undefined ? run.transpiledDepth : 'N/A'}
        </span>
        {typeof run.seedSimulator === 'number' && <span>Seed: {run.seedSimulator}</span>}
      </div>
      <p className="text-small text-muted">{run.noiseSummary}</p>
    </div>
  );
}

export const ResultComparisonPanel: React.FC<ResultComparisonPanelProps> = ({ runs }) => {
  const [selectedAId, setSelectedAId] = useState<string | null>(null);
  const [selectedBId, setSelectedBId] = useState<string | null>(null);

  if (runs.length < 2) {
    return (
      <section className="panel" aria-label="Side-by-side result comparison">
        <div className="row row-title">
          <GitCompareArrows className="icon icon-accent" aria-hidden="true" />
          <h3 className="panel-title">Side-by-Side Result Comparison</h3>
        </div>
        <p className="text-small text-muted">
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
    <section className="panel" aria-label="Side-by-side result comparison">
      <div className="row row-spread row-ruled">
        <div className="row row-title">
          <GitCompareArrows className="icon icon-accent" aria-hidden="true" />
          <h3 className="panel-title">Side-by-Side Result Comparison</h3>
        </div>
        <span className="text-small text-muted">{runs.length} local runs available</span>
      </div>

      {/* Run Selectors */}
      <div className="pair-grid">
        <div className="field">
          <label htmlFor="compare-run-a" className="field-label">
            Run A (Baseline)
          </label>
          <select
            id="compare-run-a"
            value={runA.id}
            onChange={(e) => setSelectedAId(e.target.value)}
            className="input"
          >
            {runs.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
          </select>
        </div>

        <div className="field">
          <label htmlFor="compare-run-b" className="field-label">
            Run B (Comparison)
          </label>
          <select
            id="compare-run-b"
            value={runB.id}
            onChange={(e) => setSelectedBId(e.target.value)}
            className="input"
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
      <div className="pair-grid">
        {renderRunHeaderCard('Run A (Baseline)', runA)}
        {renderRunHeaderCard('Run B (Comparison)', runB)}
      </div>

      {differentRegisterWidths && (
        <div
          role="note"
          className="notice notice-warning"
        >
          <AlertCircle className="icon" aria-hidden="true" />
          <span>Run A and Run B measured different numbers of classical bits; unmatched bitstrings show 0 counts.</span>
        </div>
      )}

      {/* Aligned Bitstring Comparison Table */}
      <ScrollRegion label="Run comparison table" className="table-scroll">
        <table className="data-table">
          <caption>
            Side-by-side bitstring outcome comparison between Run A and Run B
          </caption>
          <thead>
            <tr>
              <th scope="col">Bitstring</th>
              <th scope="col">Run A Counts (%)</th>
              <th scope="col">Run B Counts (%)</th>
              <th scope="col">Delta (B − A)</th>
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
                <tr key={state}>
                  <th scope="row" className="code-font text-accent">
                    |{state}⟩
                  </th>
                  <td className="code-font">
                    {countA} ({pctA.toFixed(1)}%)
                  </td>
                  <td className="code-font">
                    {countB} ({pctB.toFixed(1)}%)
                  </td>
                  <td className={`code-font text-strong ${delta.toneClassName}`}>
                    {delta.text}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </ScrollRegion>
    </section>
  );
};
