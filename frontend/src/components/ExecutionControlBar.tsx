import React from 'react';
import { Play, Cpu } from 'lucide-react';
import { ExecutionConfig } from '../types';

interface ExecutionControlBarProps {
  config: ExecutionConfig;
  onConfigChange: (newConfig: ExecutionConfig) => void;
  onExecute: () => void;
  isLoading: boolean;
}

export const ExecutionControlBar: React.FC<ExecutionControlBarProps> = ({
  config,
  onConfigChange,
  onExecute,
  isLoading
}) => {
  return (
    <div className="glass-panel p-4 flex flex-col md:flex-row items-center justify-between gap-4 border-t-2 border-t-cyan-500/60">
      <div className="flex items-center gap-2 w-full md:w-auto text-xs text-slate-300">
        <Cpu className="w-4 h-4 text-cyan-400" />
        <span className="font-semibold">Local Qiskit Aer simulator</span>
      </div>

      <div className="flex items-center gap-3 w-full md:w-auto">
        <label htmlFor="shot-count" className="text-xs font-semibold text-slate-300">Shots (Trials):</label>
        <input
          id="shot-count"
          type="number"
          value={config.shots}
          min={1}
          max={100000}
          step={256}
          onChange={(e) => onConfigChange({ ...config, shots: parseInt(e.target.value, 10) || 1024, backend_id: 'aer_simulator' })}
          disabled={isLoading}
          className="w-24 bg-slate-900 border border-slate-700 text-slate-200 text-xs rounded-lg px-2.5 py-1.5 focus:border-cyan-400 focus:outline-none"
        />
      </div>

      <button
        type="button"
        onClick={onExecute}
        disabled={isLoading}
        className="w-full md:w-auto inline-flex items-center justify-center gap-2 font-bold text-xs px-6 py-2.5 rounded-lg shadow-lg transition-all bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-500 hover:to-teal-500 text-white shadow-emerald-950/40 disabled:opacity-50 disabled:cursor-not-allowed"
      >
        <Play className={`w-4 h-4 fill-current ${isLoading ? 'animate-spin' : ''}`} />
        {isLoading ? 'Running Experiment...' : 'Run on local simulator'}
      </button>
    </div>
  );
};
