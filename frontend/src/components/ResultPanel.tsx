import React, { useState } from 'react';
import { BarChart3, BookOpen, Clock, Activity, Waves, CheckCircle2 } from 'lucide-react';
import { ExecutionResult, ExplanationByLevel } from '../types';

interface ResultPanelProps {
  result?: ExecutionResult;
  explanation?: ExplanationByLevel;
  /** The code has changed since this result was produced. */
  isStale?: boolean;
  headingRef?: React.Ref<HTMLHeadingElement>;
}

const Explanation: React.FC<{ title: string; explanation: ExplanationByLevel }> = ({ title, explanation }) => {
  const [level, setLevel] = useState<'beginner' | 'intermediate' | 'technical'>('beginner');

  return (
    <div className="explanation">
      <div className="row row-spread">
        <h3 className="panel-title">
          <BookOpen className="icon icon-accent" aria-hidden="true" />
          {title}
        </h3>
        <div className="level-switch">
          {(['beginner', 'intermediate', 'technical'] as const).map((lvl) => (
            <button
              key={lvl}
              type="button"
              aria-pressed={level === lvl}
              onClick={() => setLevel(lvl)}
              className={`level-option ${level === lvl ? 'level-option-active' : ''}`}
            >
              {lvl}
            </button>
          ))}
        </div>
      </div>

      <div className="well">
        {explanation[level]}
      </div>
    </div>
  );
};

const Measurements: React.FC<{ result: ExecutionResult }> = ({ result }) => {
  const rawCounts = result.raw_result ?? {};
  const totalShots = Object.values(rawCounts).reduce((a, b) => a + b, 0);
  const noiseMeta = result.noise_metadata;
  const isNoisy = Boolean(noiseMeta?.enabled || result.backend_metadata?.noise_enabled);
  const noiseSummary =
    noiseMeta?.summary ||
    (isNoisy
      ? 'Local Aer NoiseModel active on this simulation.'
      : 'Ideal noiseless local Aer simulation.');
  const noiseChannels = noiseMeta?.noise_instructions ?? [];
  const seedValue = result.backend_metadata?.seed_simulator;
  const hasSeed = typeof seedValue === 'number';
  const transpiledDepth =
    typeof result.backend_metadata?.transpiled_depth === 'number'
      ? result.backend_metadata.transpiled_depth
      : undefined;

  return (
    <>
      {/* Header with Telemetry */}
      <div className="row row-spread row-ruled">
        <div className="row row-title">
          <BarChart3 className="icon icon-accent" aria-hidden="true" />
          <h3 className="panel-title">Measurement Outcomes (Histogram)</h3>
        </div>
        <div className="row text-small text-muted">
          {result.execution_time_ms !== undefined && (
            <span className="row row-tight">
              <Clock className="icon icon-small" aria-hidden="true" />
              {result.execution_time_ms} ms
            </span>
          )}
          <span className="row row-tight">
            <Activity className="icon icon-small text-success" aria-hidden="true" />
            {totalShots} shots
          </span>
        </div>
      </div>

      {/* Simulation Mode & Noise Telemetry Banner */}
      <div
        className={`notice notice-stack ${
          isNoisy
            ? 'notice-warning'
            : 'notice-success'
        }`}
      >
        <div className="row row-spread">
          <span className="row row-tight text-strong">
            {isNoisy ? (
              <Waves className="icon icon-small" aria-hidden="true" />
            ) : (
              <CheckCircle2 className="icon icon-small text-success" aria-hidden="true" />
            )}
            {isNoisy ? 'Noisy Local Simulator (NoiseModel)' : 'Ideal Local Simulator (Noiseless)'}
          </span>
          <div className="row text-small text-muted">
            {transpiledDepth !== undefined && (
              <span>Transpiled depth: {transpiledDepth}</span>
            )}
            {hasSeed && <span>Seed: {seedValue}</span>}
          </div>
        </div>
        <p className="text-small">{noiseSummary}</p>
        {isNoisy && noiseChannels.length > 0 && (
          <p className="text-small code-font">
            Active noise channels: {noiseChannels.join(', ')}
          </p>
        )}
      </div>

      {/* Visual Histogram Bars */}
      <div className="well well-stack">
        {Object.entries(rawCounts).map(([state, count]) => {
          const pct = ((count / totalShots) * 100).toFixed(1);
          return (
            <div key={state} className="histogram-row">
              <div className="row row-spread text-small code-font">
                <span className="text-accent">|{state}⟩</span>
                <span className="text-muted">{count} shots ({pct}%)</span>
              </div>
              <div className="histogram-track">
                <div
                  className="histogram-bar"
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </>
  );
};

export const ResultPanel: React.FC<ResultPanelProps> = ({
  result,
  explanation,
  isStale = false,
  headingRef
}) => {
  const hasCounts = Boolean(result?.raw_result);
  const failure = !isStale && result?.status === 'Failed' ? result.error_message : undefined;

  return (
    <div className="panel">
      <h3 ref={headingRef} tabIndex={-1} className="panel-title">Results</h3>

      {/* Always on the page, so screen readers announce the notice when it appears. */}
      <div role="status" className={hasCounts && isStale ? 'notice notice-warning' : undefined}>
        {hasCounts && isStale && 'These results are from before your edit. Run again to update them.'}
      </div>

      {failure && (
        <div className="notice notice-danger" role="alert">
          {failure}
        </div>
      )}

      {result && hasCounts && <Measurements result={result} />}

      {!failure && explanation && (
        <Explanation title={hasCounts ? 'What this means' : 'What to expect'} explanation={explanation} />
      )}

      {!hasCounts && !failure && (
        <p className="empty-note">Run the experiment to see its measurement outcomes.</p>
      )}
    </div>
  );
};
