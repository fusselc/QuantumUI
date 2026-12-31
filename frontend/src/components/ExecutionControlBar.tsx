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
    <div className="panel run-bar">
      <div className="row row-title">
        <Cpu className="icon icon-accent" />
        <span className="text-strong">Local Qiskit Aer simulator</span>
      </div>

      <div className="row">
        <label htmlFor="shot-count" className="field-label">Shots (Trials):</label>
        <input
          id="shot-count"
          type="number"
          value={config.shots}
          min={1}
          max={100000}
          step={256}
          onChange={(e) => onConfigChange({ ...config, shots: parseInt(e.target.value, 10) || 1024, backend_id: 'aer_simulator' })}
          disabled={isLoading}
          className="input input-number"
        />
      </div>

      <button
        type="button"
        onClick={onExecute}
        disabled={isLoading}
        className="button button-run"
      >
        <Play className={`icon ${isLoading ? 'spin' : ''}`} />
        {isLoading ? 'Running Experiment...' : 'Run on local simulator'}
      </button>
    </div>
  );
};
