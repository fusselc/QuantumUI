import React, { useState } from 'react';
import { BarChart3, BookOpen, Clock, Activity, Waves, CheckCircle2 } from 'lucide-react';
import { ExecutionResult, ExplanationByLevel } from '../types';

interface ResultPanelProps {
  result?: ExecutionResult;
  explanation?: ExplanationByLevel;
}

export const ResultPanel: React.FC<ResultPanelProps> = ({
  result,
  explanation
}) => {
  const [level, setLevel] = useState<'beginner' | 'intermediate' | 'technical'>('beginner');

  if (result?.status === 'Failed' && result.error_message) {
    return (
      <div className="glass-panel p-4 text-xs text-rose-200" role="alert">
        {result.error_message}
      </div>
    );
  }

  if (!result || !result.raw_result) {
    return (
      <div className="glass-panel p-6 text-center text-slate-500 text-xs italic">
        Run the experiment to observe measurement outcomes and plain-language quantum explanations.
      </div>
    );
  }

  const rawCounts = result.raw_result;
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
    <div className="glass-panel p-4 flex flex-col gap-4">
      {/* Header with Telemetry */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
        <div className="flex items-center gap-2">
          <BarChart3 className="w-4 h-4 text-cyan-400" aria-hidden="true" />
          <h3 className="text-sm font-semibold text-slate-200">Measurement Outcomes (Histogram)</h3>
        </div>
        <div className="flex items-center gap-3 text-xs text-slate-400">
          {result.execution_time_ms !== undefined && (
            <span className="flex items-center gap-1">
              <Clock className="w-3.5 h-3.5 text-slate-500" aria-hidden="true" />
              {result.execution_time_ms} ms
            </span>
          )}
          <span className="flex items-center gap-1">
            <Activity className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
            {totalShots} shots
          </span>
        </div>
      </div>

      {/* Simulation Mode & Noise Telemetry Banner */}
      <div
        className={`rounded-lg border p-3 text-xs flex flex-col gap-1.5 ${
          isNoisy
            ? 'bg-amber-950/40 border-amber-700/70 text-amber-100'
            : 'bg-emerald-950/30 border-emerald-800/60 text-emerald-100'
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 font-semibold">
            {isNoisy ? (
              <Waves className="w-3.5 h-3.5 text-amber-300" aria-hidden="true" />
            ) : (
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-300" aria-hidden="true" />
            )}
            {isNoisy ? 'Noisy Local Simulator (NoiseModel)' : 'Ideal Local Simulator (Noiseless)'}
          </span>
          <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-300">
            {transpiledDepth !== undefined && (
              <span>Transpiled depth: {transpiledDepth}</span>
            )}
            {hasSeed && <span>Seed: {seedValue}</span>}
          </div>
        </div>
        <p className="text-slate-200/90 leading-relaxed">{noiseSummary}</p>
        {isNoisy && noiseChannels.length > 0 && (
          <p className="text-[11px] font-mono text-amber-200/90">
            Active noise channels: {noiseChannels.join(', ')}
          </p>
        )}
      </div>

      {/* Visual Histogram Bars */}
      <div className="space-y-2 bg-slate-950 p-4 rounded-lg border border-slate-800/80">
        {Object.entries(rawCounts).map(([state, count]) => {
          const pct = ((count / totalShots) * 100).toFixed(1);
          return (
            <div key={state} className="space-y-1">
              <div className="flex justify-between text-xs font-mono">
                <span className="text-cyan-300 font-bold">|{state}⟩</span>
                <span className="text-slate-400">{count} shots ({pct}%)</span>
              </div>
              <div className="w-full h-3 bg-slate-900 rounded-full overflow-hidden border border-slate-800">
                <div
                  className="h-full bg-gradient-to-r from-cyan-500 to-sky-400 transition-all duration-500"
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>

      {/* 3-Level Explanation Engine */}
      {explanation && (
        <div className="flex flex-col gap-2 pt-2 border-t border-slate-800">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-200 flex items-center gap-1.5">
              <BookOpen className="w-4 h-4 text-purple-400" />
              AI Explanation Layer:
            </span>
            <div className="inline-flex rounded-lg bg-slate-900 p-0.5 border border-slate-800">
              {(['beginner', 'intermediate', 'technical'] as const).map((lvl) => (
                <button
                  key={lvl}
                  type="button"
                  aria-pressed={level === lvl}
                  onClick={() => setLevel(lvl)}
                  className={`text-[11px] font-medium px-2.5 py-0.5 rounded capitalize transition-all ${
                    level === lvl
                      ? 'bg-cyan-600 text-white shadow'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {lvl}
                </button>
              ))}
            </div>
          </div>

          <div className="bg-slate-950/80 p-3.5 rounded-lg border border-slate-800/80 text-xs text-slate-300 leading-relaxed">
            {explanation[level]}
          </div>
        </div>
      )}
    </div>
  );
};
